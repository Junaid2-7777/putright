"""The ledger: every answer, the check that proves it, and everything that happened to it afterwards."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from packaging.version import Version

from . import outbox as taken
from .decide import QUIET
from .edited import moved, signed
from .letters import by_script

CLOSED_ITSELF = "Putright confirmed an answer by itself. What was checked in it still stands, so nothing changed and nobody was messaged."
STAYS = "This person said they stay on the old release."  # the same words as in decide.py
PROGRAM = "Putright"  # stands where the name of a person would, for what the program decided itself
FROM_FILE = "the file from the desk"  # in sent_by, for letters that a person sent by hand
SCRIPT = "the recording script"  # approved the first corrections of a recorded run, so that there was something for the next version to meet
OVERTAKEN = "overtaken"  # a repair that nobody had decided on when a newer version came. It stays in the history
CHANGES = ("body", "release", "status", "check_kind", "check_data", "original_body", "original_release")  # what an approval changes in an answer

# round: 1, and one more each time a person writes an answer of their own after a decision about the same version
# same_as: the repair this one is a copy of, for another person who had got the same answer. alike: a key of all that it was made from
# decided_by: who approved or declined it, if they gave a name
# jump: for a question whose answer stands on a figure that nobody has looked at yet, see jumps.py
# files: which letters stood in a file that somebody downloaded, so that they can say later that all of them are sent
# In deliveries, unsent: the bot took it along and has the new answer, but the letter did not go out. Sending failed, or the bot asked just before and heard that it must not go out any more
REPAIRS = """
  id integer primary key, answer text not null references answers(id), before_release text not null, after_release text not null,
  method text not null, status text not null, code text not null default '', message text not null default '', reason text not null default '',
  proof text not null default '{}', steps text not null default '[]', action text not null default '', action_reason text not null default '',
  approval text not null default 'waiting', at text not null, round integer not null default 1,
  same_as integer, alike text not null default '', decided_by text not null default '', unique(answer, after_release, round)"""
SCHEMA = f"""
create table if not exists answers(
  id text primary key, source text not null, person text not null, question text not null, body text not null, answered text not null,
  release text not null, check_kind text not null, check_data text not null, thread_open integer not null, url text,
  stays_on_old integer not null default 0, status text not null default 'confirmed', original_body text, original_release text, closed text, open_known integer not null default 1, ticket text not null default '');
create table if not exists results(
  id integer primary key, answer text not null references answers(id), release text not null, verdict text not null, detail text not null, at text not null);
create table if not exists repairs({REPAIRS});
create table if not exists deliveries(
  id integer primary key, repair integer not null unique references repairs(id), person text not null, message text not null, sent text not null, seen text, reply text, collected text, send integer not null default 1, sent_by text not null default '', unsent integer not null default 0);
create table if not exists events(id integer primary key, at text not null, kind text not null, answer text, text text not null, by text not null default '');
create table if not exists settings(key text primary key, value text not null);
create table if not exists questions(
  id text primary key, kind text not null default 'question', person text not null, question text not null, asked text not null, version text not null, why text not null default '', reason text not null default '',
  said text not null default '', steps text not null default '[]', state text not null default 'working', reply text, replied text, answer text, repair integer, jump text not null default '');
create table if not exists lessons(
  id integer primary key, at text not null, kind text not null, answer text not null, repair integer, question text not null, given text not null, said text not null, by text not null default '');
create table if not exists readings(key text primary key, answer text not null, found text not null);
create table if not exists before_approval(repair integer primary key references repairs(id), kept text not null);
create table if not exists files(file integer not null, repair integer not null references repairs(id), at text not null, went integer not null default 0, primary key(file, repair));
"""
# An approval that nobody has acted on yet
CAN_BE_TAKEN_BACK = """before_approval b join repairs r on r.id=b.repair join answers a on a.id=r.answer left join deliveries d on d.repair=r.id
  where r.approval='approved' and (a.source='file' and d.collected is null or a.source!='file' and d.id is null and json_extract(r.proof, '$.still_true'))
    and r.after_release=(select value from settings where key='release') and not exists (select 1 from repairs later where later.answer=r.answer and later.id>r.id)"""
# A result that says nothing about the answer, because the model or the lab was down. The answer still waits for its repair
DOWN = ("no model", "lab")
NEVER_SENT = "never sent"  # nor does a repair that speaks of an earlier letter as if it had arrived. It is made again
SPOKE_OF_IT = "It speaks of an earlier letter that was collected and never sent."
HELD_UP = f"(r.approval='waiting' and r.status='needs a person' and coalesce(json_extract(r.proof, '$.why'), '') in {(*DOWN, NEVER_SENT)})"
INDEXES = """
create index if not exists answers_person on answers(person);
create index if not exists results_answer on results(answer, release);
create index if not exists questions_answer on questions(answer);
create index if not exists repairs_same_as on repairs(same_as);
create index if not exists repairs_alike on repairs(alike) where alike!='';
"""


_clock: list[Callable[[], datetime]] = [lambda: datetime.now(UTC)]


@contextmanager
def calendar(clock: Callable[[], datetime]) -> Iterator[None]:
    """The recorded run lives on the days of its pages: scripts/make_demo.py and site.py put their clock here. How long something took is measured elsewhere and stays as it was."""
    _clock.append(clock)
    try:
        yield
    finally:
        _clock.remove(clock)


def today() -> date:
    return _clock[-1]().date()


def now() -> str:
    return _clock[-1]().isoformat(timespec="seconds")


def how_many(count: int, what: str) -> str:
    """ "1 answer", "2 answers"."""
    return f"{count} {what}{'' if count == 1 else 's'}"


def replaces(later: dict, earlier: dict, had: bool = True) -> bool:
    """The proofs of two repairs of one answer. After a confirmation the earlier message is still right, unless it took the answer back, and after a correction of another part of a long answer as well.
    A part that was taken back stays so, whatever happens to the others, until the agent finds an answer for this very part or a person writes one.
    had: whether the later one was written for a person who had got the earlier message. "Nothing changes for them" speaks of what they hold, and not of a message that never reached them."""
    if earlier.get("taken_back") and (earlier.get("part") or earlier.get("parts")):
        return bool(later.get("by_person") or later.get("owed") and earlier.get("part") in (None, later.get("part")))  # None: from a ledger that did not keep which part it was
    if later.get("still_true") or later.get("same_for_them") and had:
        return bool(earlier.get("taken_back"))  # nobody is told any more not to rely on what is right again
    if not later.get("parts") or not earlier.get("parts"):
        return True
    return earlier["parts"][-1]["said"] not in [p["said"] for p in later["parts"]]


def overtaken(repair: dict | sqlite3.Row) -> str:
    """Why a repair comes too late, or nothing. now_on and mended say what its answer stands on."""
    if repair["mended"] and Version(repair["after_release"]) < Version(repair["now_on"]):
        return f"A person has already approved a repair of this answer for a later release, {repair['now_on']}."
    return ""


def told(event: dict) -> dict:
    """An event for somebody who may read who did it."""
    by = event["by"]
    text = re.sub(r"^(?:A person|The operator)\b", lambda _: by[0].upper() + by[1:], event["text"]) if by and by != PROGRAM else event["text"]
    return {k: v for k, v in event.items() if k != "by"} | {"text": text}


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self.lock = threading.RLock()
        self.reopened: Callable[[str], None] = lambda answer: None  # called with each answer whose card waits again because a decision was undone. shared.py asks the contact rules once more
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma foreign_keys = on")
        self.db.executescript(SCHEMA)
        if "closed" not in {c["name"] for c in self.db.execute("pragma table_info(answers)")}:  # a ledger from before this was kept
            self.db.execute("alter table answers add column closed text")
        if "open_known" not in {c["name"] for c in self.db.execute("pragma table_info(answers)")}:
            self.db.execute("alter table answers add column open_known integer not null default 1")
        if "ticket" not in {c["name"] for c in self.db.execute("pragma table_info(answers)")}:
            self.db.execute("alter table answers add column ticket text not null default ''")
        if "collected" not in {c["name"] for c in self.db.execute("pragma table_info(deliveries)")}:
            with self.db:
                self.db.execute("alter table deliveries add column collected text")
                self.db.execute("update deliveries set collected=''")  # nobody wrote down whether these were
        if "round" not in {c["name"] for c in self.db.execute("pragma table_info(repairs)")}:
            self._allow_a_second_round()
        if "same_as" not in {c["name"] for c in self.db.execute("pragma table_info(repairs)")}:
            with self.db:
                self.db.execute("alter table repairs add column same_as integer")
                self.db.execute("alter table repairs add column alike text not null default ''")
        if "by" not in {c["name"] for c in self.db.execute("pragma table_info(events)")}:
            self.db.execute("alter table events add column by text not null default ''")
        if "decided_by" not in {c["name"] for c in self.db.execute("pragma table_info(repairs)")}:
            self.db.execute("alter table repairs add column decided_by text not null default ''")
        if "sent_by" not in {c["name"] for c in self.db.execute("pragma table_info(deliveries)")}:
            self.db.execute("alter table deliveries add column sent_by text not null default ''")
        if "unsent" not in {c["name"] for c in self.db.execute("pragma table_info(deliveries)")}:
            self.db.execute("alter table deliveries add column unsent integer not null default 0")
        if "jump" not in {c["name"] for c in self.db.execute("pragma table_info(questions)")}:
            self.db.execute("alter table questions add column jump text not null default ''")
        if "went" not in {c["name"] for c in self.db.execute("pragma table_info(files)")}:
            with self.db:
                self.db.execute("alter table files add column went integer not null default 0")
                self.db.execute("update files set went=1 where repair in (select repair from deliveries where sent_by=?)", (FROM_FILE,))
        self.db.executescript(INDEXES)  # after the columns of an old ledger are there
        if "send" not in {c["name"] for c in self.db.execute("pragma table_info(deliveries)")}:
            with self.db:
                self.db.execute("alter table deliveries add column send integer not null default 1")
                self.db.execute("""insert into deliveries(repair,person,message,sent,send) select r.id, a.person, r.message, r.at, 0 from repairs r join answers a on a.id=r.answer
                  where a.source='file' and r.approval='approved' and r.id not in (select repair from deliveries) order by r.id""")  # the bot was never told of these

    def _allow_a_second_round(self) -> None:
        """A ledger from before this holds one repair for each answer and version at most. SQLite cannot change such a rule, so the table is copied. All of it happens, or nothing."""
        names = ", ".join(c["name"] for c in self.db.execute("pragma table_info(repairs)"))
        self.db.execute("pragma foreign_keys = off")
        try:
            self.db.executescript(f"begin; create table repairs_anew({REPAIRS}); insert into repairs_anew({names}) select {names} from repairs; drop table repairs; alter table repairs_anew rename to repairs; commit;")
        finally:
            if self.db.in_transaction:
                self.db.rollback()
            self.db.execute("pragma foreign_keys = on")

    def write(self, sql: str, *args) -> int:
        with self.lock, self.db:
            return self.db.execute(sql, args).lastrowid or 0

    def rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        return next(iter(self.rows(sql, *args)), None)

    def event(self, kind: str, text: str, answer: str | None = None, by: str = "") -> None:
        """by: the name of the person, if they gave one. The text says "A person", and whoever may see names reads the name instead: see told()."""
        self.write("insert into events(at,kind,answer,text,by) values(?,?,?,?,?)", now(), kind, answer, text, by)

    def get(self, key: str, default: str | None = "") -> str | None:
        row = self.one("select value from settings where key=?", key)
        return row["value"] if row else default

    def put(self, key: str, value: str) -> None:
        self.write("insert into settings values(?,?) on conflict(key) do update set value=excluded.value", key, value)

    def add_answer(self, *, id: str, source: str, person: str, question: str, body: str, answered: str, release: str, check_kind: str,
                   check: dict, thread_open: bool | None, url: str | None = None, status: str = "confirmed", closed: str | None = None, ticket: str = "") -> None:  # fmt: skip
        self.write("insert or replace into answers(id,source,person,question,body,answered,release,check_kind,check_data,thread_open,url,status,closed,open_known,ticket) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   id, source, person, question, body, answered, release, check_kind, json.dumps(check), int(bool(thread_open)), url, status, closed, int(thread_open is not None), ticket)  # fmt: skip

    def approve(self, repair: int, message: str | None = None, by: str = "") -> dict:
        return self.approve_all([(repair, message)], by)[0]

    def approve_all(self, letters: list[tuple[int, str | None]], by: str = "", told: bool = True) -> list[dict]:
        """One decision about a repair and its twins, each with the words of its own letter, or None if nobody changed them. All of it happens, or nothing. by: who decided. told: whether the log names it."""
        with self.lock, self.db:
            done = [self._approve(repair, message, by) for repair, message in letters]
            if told and (said := [(r["answer"], text) for r, text in done if text]):
                many = f" It holds for {len(said)} answers with the same words." if len(said) > 1 else ""
                kind, text = ("confirmed", CLOSED_ITSELF) if by == PROGRAM else ("approved", said[0][1])
                self.db.execute("insert into events(at,kind,answer,text,by) values(?,?,?,?,?)", (now(), kind, said[0][0], text + many, by))
            return [r for r, _ in done]

    def _approve(self, repair: int, message: str | None, by: str) -> tuple[dict, str]:
        """The only way anything reaches a person or a bot. One delivery per repair, however often the button is pressed. send says whether a person gets the letter, or only the bot learns of it.
        Returns the repair, and what to write down about it. Nothing if it was decided before."""
        row = self.db.execute("select r.*, a.person, a.source, a.stays_on_old, a.release as now_on, a.original_body is not null as mended from repairs r join answers a on a.id=r.answer where r.id=?", (repair,)).fetchone()
        if row is None:
            raise KeyError(repair)
        if row["status"] not in ("repaired", "taken back"):
            raise ValueError("There is nothing to approve here yet. Write the answer yourself, or send this back with a note.")
        if row["approval"] == OVERTAKEN:
            raise ValueError("A newer version came before anybody decided on this one, and the answer was tested again on it")
        if row["approval"] == "waiting" and (why := overtaken(row)):
            raise ValueError(why)
        proof, text = json.loads(row["proof"]), (message if message is not None else row["message"]).replace("\r\n", "\n")
        if row["approval"] == "declined":
            raise ValueError("This was declined meanwhile, maybe in another window. Nothing goes out. Undo that first, if it was a mistake.")
        if row["approval"] != "waiting":
            if row["message"] not in (text, signed(text)):
                raise ValueError("This was approved meanwhile, maybe in another window, and your own words were not used.")
            return dict(row), ""
        edited = text != row["message"].replace("\r\n", "\n")
        if "lines" not in proof and row["code"] not in text:  # a letter shows only the lines that decide it, and moved() holds on to those
            raise ValueError("The wording may be changed, but the code must stay exactly as it was tested.")
        if edited and "lines" in proof:
            if why := moved(row["message"], text):
                raise ValueError(why)
        if edited:
            text, proof["edited"] = signed(text), True
        if by == SCRIPT:
            text = by_script(text)  # the letter names a person, because outside a recording nobody else can approve one
        stood = dict(self.db.execute(f"select {', '.join(CHANGES)} from answers where id=?", (row["answer"],)).fetchone())
        self.db.execute("insert or replace into before_approval values(?,?)", (repair, json.dumps({"answer": stood, "repair": {k: row[k] for k in ("message", "proof", "action", "action_reason")}})))
        self.db.execute("update repairs set approval='approved', message=?, proof=?, decided_by=? where id=?", (text, json.dumps(proof), by, repair))
        self.db.execute("update answers set status='corrected', original_body=coalesce(original_body, body), original_release=coalesce(original_release, release), body=?, release=? where id=?", (text, row["after_release"], row["answer"]))
        # The proof becomes the answer's new check, so the next release tests the correction and not the answer it replaced.
        if "check" in proof:
            self.db.execute("update answers set check_kind='proof', check_data=? where id=?", (json.dumps({"code": row["code"], "setup": proof["setup"], "check": proof["check"], "added": proof.get("added") or []}), row["answer"]))
        elif "lines" in proof:
            self.db.execute("update answers set check_kind='pages', check_data=? where id=?", (json.dumps({"lines": proof.get("watched", proof["lines"])} | {k: proof[k] for k in ("taken_back", "parts", "unchecked", "standing", "by_hand", "by_person") if proof.get(k)} | ({"why": ""} if proof.get("by_person") else {})), row["answer"]))
        elif "imports" in proof:
            self.db.execute("update answers set check_kind='imports', check_data=? where id=?", (json.dumps({"imports": proof["imports"]} | ({"by_person": True} if proof.get("by_person") else {})), row["answer"]))
        if row["action"] == "tell" and row["source"] != "history" and row["stays_on_old"]:  # they said so after this was written
            self.db.execute("update repairs set action=?, action_reason=? where id=?", (QUIET, STAYS, repair))
        elif row["source"] == "file" or row["action"] == "tell" and row["source"] != "history":
            self.db.execute("insert or ignore into deliveries(repair,person,message,sent,send) values(?,?,?,?,?)", (repair, row["person"], text, now(), int(row["action"] == "tell")))
        said = "A person approved taking an answer back." if row["status"] == "taken back" else "A person confirmed an answer." if proof.get("still_true") else "A person approved the correction."
        return dict(self.db.execute("select * from repairs where id=?", (repair,)).fetchone()), said

    def decline(self, *repairs: int, by: str = "") -> int:
        """How many of them had still been waiting."""
        with self.lock, self.db:
            return self.db.executemany("update repairs set approval='declined', decided_by=? where id=? and approval='waiting'", [(by, r) for r in repairs]).rowcount

    def decided(self, repair: int) -> tuple[str, str]:
        """When a repair or its twins were approved or declined, as the log has it, and who did, if they gave a name. "" for what nobody wrote down: a card without a proposal is closed without a line in the log."""
        this = self.one("select coalesce(same_as, id) as first, approval, decided_by, at from repairs where id=?", repair)
        kinds = ("approved", "confirmed") if this["approval"] == "approved" else ("decided", "")
        line = self.one("select at from events where kind in (?,?) and at>=? and answer in (select answer from repairs where id=? or same_as=?) order by id desc", *kinds, this["at"], this["first"], this["first"])
        return line["at"] if line else "", this["decided_by"]

    def twins(self, repair: int) -> list[dict]:
        """A repair and its copies for other people, as long as they are in the same state. One decision is about all of them. The one asked for comes first."""
        if not (this := self.one("select id, coalesce(same_as, id) as first, approval, after_release from repairs where id=?", repair)):
            return []
        return self.rows("""select r.*, a.person, a.source, a.answered, a.release as now_on, a.original_body is not null as mended from repairs r join answers a on a.id=r.answer
          where (r.id=? or r.same_as=?) and r.approval=? and r.after_release=? order by r.id!=?, r.id""", this["first"], this["first"], this["approval"], this["after_release"], repair)  # fmt: skip

    def take_back(self, *repairs: int, by: str = "") -> int:
        """After an approval by mistake, as long as neither the bot nor the file has taken the message along. A visitor of our own page may have read it, so theirs stays, unless it only confirmed
        what they had read before. Returns how many could be undone."""
        with self.lock, self.db:
            done = [answer for repair in repairs if (answer := self._take_back(repair))]
            if done:
                self.db.execute("insert into events(at,kind,answer,text,by) values(?,?,?,?,?)", (now(), "undone", done[0], "A person took an approval back. No bot and no file had collected it." + (f" It was about {len(done)} answers with the same words." if len(done) > 1 else ""), by))
        for answer in done:
            self.reopened(answer)
        return len(done)

    def _take_back(self, repair: int) -> str:
        """The answer that stands as it did before, or nothing."""
        row = self.db.execute(f"select b.kept, r.answer from {CAN_BE_TAKEN_BACK} and r.id=?", (repair,)).fetchone()
        if row is None:
            return ""
        kept = json.loads(row["kept"])
        self.db.execute(f"update answers set {', '.join(f'{k}=?' for k in CHANGES)} where id=?", (*(kept["answer"][k] for k in CHANGES), row["answer"]))
        proof = json.dumps(json.loads(kept["repair"]["proof"]) | {"undone": True})  # so it is not approved with many others the next time
        self.db.execute("update repairs set approval='waiting', message=?, proof=?, action=?, action_reason=?, decided_by='' where id=?", (kept["repair"]["message"], proof, kept["repair"]["action"], kept["repair"]["action_reason"], repair))
        self.db.execute("delete from deliveries where repair=?", (repair,))
        self.db.execute("delete from before_approval where repair=?", (repair,))
        self.db.execute("delete from files where repair=?", (repair,))
        settled = kept.get("settled") or {"questions": {}, "reports": []}  # nothing has answered them now
        self.db.executemany("update questions set state='open', replied=null, said=? where id=? and state='corrected'", [(said, q) for q, said in settled["questions"].items()])
        self.db.executemany("update repairs set approval='waiting' where id=? and approval=?", [(r, OVERTAKEN) for r in settled["reports"]])
        return row["answer"]

    def settles(self, repair: int) -> None:
        """An answer that a person wrote themselves also settles what the customer had objected to, and what they had reported about an earlier version. It is written down, because the answer may be taken back."""
        with self.lock, self.db:
            answer = self.db.execute("select answer from repairs where id=?", (repair,)).fetchone()["answer"]
            questions = {q["id"]: q["said"] for q in self.db.execute("select id, said from questions where kind='objection' and answer=? and state='open'", (answer,))}
            reports = [r["id"] for r in self.db.execute("select id from repairs where answer=? and approval='waiting' and method='none'", (answer,))]
            self.db.executemany("update questions set state='corrected', replied=?, said='' where id=?", [(now(), q) for q in questions])
            self.db.executemany("update repairs set approval=? where id=?", [(OVERTAKEN, r) for r in reports])
            self.db.execute("update before_approval set kept=json_set(kept, '$.settled', json(?)) where repair=?", (json.dumps({"questions": questions, "reports": reports}), repair))

    def replaced(self, repair: int) -> bool:
        """Does another approved message say something else than this one by now?"""
        this = self.one("select answer, proof from repairs where id=?", repair)
        return any(replaces(json.loads(r["proof"]), json.loads(this["proof"])) for r in self.rows("select proof from repairs where answer=? and id>? and approval='approved'", this["answer"], repair))

    def undoable(self) -> set[int]:
        """The approvals that can still be undone."""
        return {r["id"] for r in self.rows(f"select r.id from {CAN_BE_TAKEN_BACK}")}

    def wait_again(self, repair: int) -> bool:
        """After a decline by mistake. Only the last thing that happened to an answer can wait again, and a person may have read the answer and called it right since."""
        with self.lock, self.db:
            again = self.db.execute("update repairs set approval='waiting', decided_by='', proof=json_remove(proof, '$.declined_because') where id=? and approval='declined' and method!='none' and not exists (select 1 from repairs later where later.answer=repairs.answer and later.id>repairs.id) and not exists (select 1 from answers a where a.id=repairs.answer and json_extract(a.check_data, '$.by_hand')=(select value from settings where key='release'))", (repair,)).rowcount == 1
        if again:
            self.reopened(self.one("select answer from repairs where id=?", repair)["answer"])
        return again

    def next_version(self, old: str, new: str, later: list[str], still_right: list[int]) -> int:
        """The re-test on a new version is over. later: the versions after it. A person's report may have led to a repair for one of those.
        still_right: undecided corrections that hold on it as they are. Any other undecided one is overtaken. All in one go, so a crash leaves either the old state or the new one.
        Returns how many of those a person could have decided about. An answer that got no repair because the model was down is none."""
        with self.lock, self.db:
            self.db.executemany("update repairs set after_release=? where id=?", [(new, r) for r in still_right])
            beyond = [new, *later]
            these = f"r.approval='waiting' and r.method!='none' and r.after_release not in ({', '.join('?' * len(beyond))})"
            gone = self.db.execute(f"select count(*) from repairs r where {these} and not {HELD_UP}", beyond).fetchone()[0]
            self.db.execute(f"update repairs as r set approval=? where {these}", (OVERTAKEN, *beyond))
            self.db.executemany("insert into settings values(?,?) on conflict(key) do update set value=excluded.value", [("release_before", old), ("release", new), ("retesting", "")])
            return gone

    def outbox(self, confirmed: bool = False, holds: Callable[[dict], bool] = lambda row: True, numbers: list[int] | None = None) -> list[dict]:
        """Approved changes for people this program has no page for, as long as they hold. One that a later page broke waits for the next decision, and one that was replaced or taken back is gone.
        collected: when the bot or the file first took it along. None if neither did yet. confirmed: also list answers that were only confirmed, which changes nothing for the bot.
        holds: what the caller knows about versions that were not tested yet. Its reply stands in the row. numbers: only these."""
        some, these = ("", ()) if numbers is None else (f" and {{}} in ({', '.join('?' * len(numbers))})", tuple(numbers))
        rows, here = self.rows(f"""select d.id as number, d.person, a.ticket, d.send, d.sent_by, a.question, a.answered, d.message, d.sent as approved, r.id as repair, case when d.unsent then null when d.collected='' then 'unknown' else d.collected end as collected,
          r.answer, r.status, r.code, r.proof, r.after_release, a.check_data, coalesce(a.original_body, a.body) as first, (select value from settings where key='release') as in_use from deliveries d join repairs r on r.id=d.repair join answers a on a.id=r.answer
          where a.source='file' and a.status not in ('broken', 'already broken'){some.format('d.id')} order by d.id""", *these), self.get("release")  # fmt: skip
        out: list[dict] = []
        gets: set[int] = set()
        repairs: dict[str, list[dict]] = {}
        for r in self.rows("select r.id, r.answer, r.status, r.approval, r.after_release, r.message, r.code, r.proof, d.collected from repairs r left join deliveries d on d.repair=r.id join answers a on a.id=r.answer where a.source='file'" + (f" and a.id in (select x.answer from repairs x join deliveries y on y.repair=x.id where true{some.format('y.id')})" if some else "") + " order by r.id", *these) if rows else []:
            repairs.setdefault(r["answer"], []).append(r)
        for row in rows:
            every = repairs[row["answer"]]
            later = [json.loads(r["proof"]) for r in every if r["id"] > row["repair"] and (r["approval"] == "approved" or r["approval"] == "waiting" and r["after_release"] == here)]
            read = row["repair"] if row["collected"] else 0  # for a repair of an older ledger, which does not say after which letter it was written
            if any(replaces(proof, json.loads(row["proof"]), proof.get("after_letter", read) >= row["repair"]) for proof in later):
                continue
            approved = [r for r in every if r["approval"] == "approved"]
            goes = holds(row)
            out.append(taken.row(row, approved, [r for r in approved if r["id"] < row["repair"] and (r["collected"] or r["id"] in gets)]) | {"holds": goes})
            if goes:
                gets.add(row["repair"])
        return [row for row in out if confirmed or row["kind"] != taken.CONFIRMED]

    def hand_out(self, after: int = 0, confirmed: bool = False, holds: Callable[[dict], bool] = lambda row: True, look: bool = False) -> list[dict]:
        """What a bot or a helpdesk takes along. It is written down, because only then may a later message say "later I corrected it".
        In what it returns, collected is from before this call: None says that a row goes out for the first time. look: nothing is taken along, so nothing is written down."""
        with self.lock, self.db:
            for row in [] if look else self.outbox(confirmed, holds):  # one that was held back while the bot moved on. The bot asks for higher numbers only, so it gets one
                if row["holds"] and row["collected"] is None and row["number"] <= after:
                    self.db.execute("update deliveries set id=(select max(max(id), ?)+1 from deliveries) where id=?", (after, row["number"]))
            rows = [row for row in self.outbox(confirmed, holds) if row["holds"] and row["number"] > after]
            self.db.executemany("update deliveries set collected=?, unsent=0 where id=? and (coalesce(collected, '')='' or unsent)", [(now(), row["number"]) for row in rows if not look])
        return [{k: row[k] for k in taken.COLUMNS} for row in rows]

    def into_file(self, repairs: list[int]) -> None:
        """Somebody downloads a file with these letters. The last twenty files are kept."""
        with self.lock, self.db:
            this = self.db.execute("select coalesce(max(file), 0) + 1 as n from files").fetchone()["n"]
            self.db.executemany("insert into files(file, repair, at) values(?,?,?)", [(this, r, now()) for r in repairs])
            self.db.execute("delete from files where file<=?", (this - 20,))

    def files(self, most: int = 5) -> list[dict]:
        """The files that were downloaded, newest first. letters: how many in it nobody has sent yet, as far as we were told. sent: how many somebody has sent from this very file."""
        return self.rows("select f.file as id, f.at, sum(d.sent_by='') as letters, sum(d.sent_by=? and f.went) as sent from files f join deliveries d on d.repair=f.repair group by f.file order by f.file desc limit ?", FROM_FILE, most)

    def sent_from_file(self, file: int, sent: bool = True) -> tuple[list[int], list[dict]] | None:
        """All letters of this file are sent, so nobody else gets them. sent=False: that was a mistake. Returns the numbers of those it is about, and those that another channel or another file had sent already.
        The same letter may stand in two files: it is free again only if neither of them went out. None if there is no such file."""
        with self.lock:
            rows = self.rows("select d.id, d.sent_by, f.went, exists (select 1 from files x where x.repair=f.repair and x.file!=f.file and x.went) as before from files f join deliveries d on d.repair=f.repair where f.file=? order by d.id", file)
            if not rows:
                return None
            twice = [r["id"] for r in rows if sent and r["before"] and r["sent_by"] == FROM_FILE]
            numbers = [r["id"] for r in rows if (r["id"] not in twice if sent else r["went"] and not r["before"] and r["sent_by"] == FROM_FILE)]
            yours, others, _ = self.claim(numbers, FROM_FILE, sent, went=True)
            self.write("update files set went=? where file=?", int(sent), file)
            return yours if sent else numbers, others + [{"number": n, "sent_by": FROM_FILE} for n in twice]

    def claim(self, numbers: list[int], channel: str, sent: bool = True, holds: Callable[[dict], bool] = lambda row: True, went: bool = False) -> tuple[list[int], list[dict], list[int]]:
        """A channel takes letters before it sends them, and the first one gets them. Returns those that are its own now, those that another channel has, and those that must not go out any more,
        because the page changed or a later correction came after the letter was collected. sent=False gives them back, because sending failed. holds: see outbox(). went: they are with the people already, so it is too late to call one outdated.
        A letter that was only looked at so far counts as collected once it is claimed."""
        yours, others, outdated = [], [], []
        with self.lock, self.db:
            still = {row["number"]: row["holds"] for row in self.outbox(holds=holds, numbers=numbers)} if sent and not went else {}
            for number in dict.fromkeys(numbers):
                row = self.db.execute("select d.sent_by, d.collected from deliveries d join repairs r on r.id=d.repair join answers a on a.id=r.answer where d.id=? and d.send=1 and a.source='file'", (number,)).fetchone()
                if row is None or row["collected"] is None and not sent:
                    continue
                if row["sent_by"] not in ("", channel):
                    others.append({"number": number, "sent_by": row["sent_by"]})
                elif sent and not went and not still.get(number):
                    outdated.append(number)
                    if not row["sent_by"] and row["collected"] is not None:  # it may turn out to hold after all, and then it is handed out anew
                        self._not_sent(number)
                else:
                    self.db.execute("update deliveries set sent_by=?, unsent=0 where id=?", (channel if sent else "", number))
                    if sent:
                        self.db.execute("update deliveries set collected=? where id=? and coalesce(collected, '')=''", (now(), number))
                        yours.append(number)
                    else:
                        self._not_sent(number)
        return yours, others, outdated

    def _not_sent(self, number: int) -> None:
        """A letter was collected, and the person has not got it. A correction that was written since, and that speaks of it, is written again before it goes anywhere."""
        self.db.execute("update deliveries set unsent=1 where id=?", (number,))
        letter = self.db.execute("select repair from deliveries where id=?", (number,)).fetchone()["repair"]
        speaks = f"json_extract(proof, '$.after_letter')={letter} and coalesce(json_extract(proof, '$.still_true'), 0)=0 and method!='person'"
        for later in self.db.execute(f"select id from repairs where approval='approved' and {speaks}").fetchall():
            self._take_back(later["id"])  # only if nobody has collected it
        again = self.db.execute(f"""update repairs set status='needs a person', reason=?, proof=json_set(proof, '$.why', '{NEVER_SENT}') where approval='waiting' and status in ('repaired', 'taken back')
          and coalesce(same_as, id) in (select coalesce(same_as, id) from repairs where approval='waiting' and {speaks}) returning answer""", (SPOKE_OF_IT,)).fetchall()  # fmt: skip
        if again:  # with its twins, because they may have been told something else
            self.db.execute("insert into events(at,kind,answer,text) values(?,'error',?,?)", (now(), again[0]["answer"], f"{how_many(len(again), 'correction')} must be written again. {SPOKE_OF_IT} Press Carry on."))

    def reply(self, question: str, text: str, kind: str, check: dict, version: str, by: str = "") -> bool:
        """A person answers a question that the program left open. From then on it is an answer like any other, and it is watched."""
        with self.lock, self.db:
            row = self.db.execute("select * from questions where id=? and kind='question' and state='open'", (question,)).fetchone()
            if row is None:
                return False
            self.db.execute("update questions set state='replied', reply=?, replied=? where id=?", (text, now(), question))
            self.db.execute("insert into answers(id,source,person,question,body,answered,release,check_kind,check_data,thread_open) values(?,'live',?,?,?,?,?,?,?,1)", (question, row["person"], row["question"], text, now()[:10], version, kind, json.dumps(check)))
            self.db.execute("insert into events(at,kind,answer,text,by) values(?,'replied',?,'A person answered a question that had been left open.',?)", (now(), question, by))
            return True

    def object_to(self, delivery: dict, note: str, said: str) -> str:
        """A customer does not agree with a correction. It is kept for a person to read, and nothing else changes. Returns its number, or nothing if one is open already."""
        with self.lock, self.db:
            if self.db.execute("select 1 from questions where kind='objection' and repair=? and state='open'", (delivery["repair"],)).fetchone():
                return ""
            row = self.db.execute("select r.answer, r.after_release, a.question from repairs r join answers a on a.id=r.answer where r.id=?", (delivery["repair"],)).fetchone()
            key = uuid.uuid4().hex[:10]
            self.db.execute("insert into questions(id,kind,person,question,asked,version,reason,said,state,answer,repair) values(?,'objection',?,?,?,?,?,?,'open',?,?)", (key, delivery["person"], row["question"], now(), row["after_release"], note, said, row["answer"], delivery["repair"]))
            self.db.execute("insert into events(at,kind,answer,text) values(?,'objection',?,'A customer objects to a correction. It waits on the desk.')", (now(), row["answer"]))
            return key

    def inbox(self, person: str) -> list[dict]:
        return self.rows("select d.*, r.answer, r.status from deliveries d join repairs r on r.id=d.repair where d.person=? and d.send=1 order by d.sent, d.id", person)

    def seen(self, delivery: int, person: str) -> None:
        self.write("update deliveries set seen=? where id=? and person=? and seen is null", now(), delivery, person)
