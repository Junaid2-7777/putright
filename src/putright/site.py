"""The recorded run as plain files, for any web host: the same pages, and the decisions stay in the visitor's browser.

What the program would answer after each possible decision is worked out here, by the program itself, on copies of the ledger.
pages/recording.js picks the right one, and puts in what the visitor typed and when. It has no gate behind it:
it looks over their words by the rules of edited.py and by_person.py, some of which are written there a second time.
A state of an answer is the way that led there: "waiting", "approved", "approved/written", "again:0/declined". Each is kept as what differs from the one before it, because most of an answer stays the same.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from . import levels, questions, try_it
from .by_person import for_the_browser, line_that_decides
from .facts import closest
from .letters import answer_in, by_script, in_words
from .libraries import LIBRARIES
from .record import RECORDS
from .routes_visitor import OBJECTED
from .settings import ROOT
from .store import SCRIPT, calendar
from .store import told as as_told
from .story import Run, load, one_question, one_run, tell
from .tie import around
from .waterfall import waterfall
from .web import HEADERS, PAGES, create
from .work import first_again, nothing_better

LEDGER, TRACES, PREPARED, CODE = (ROOT / "data" / name for name in ("demo.db", "demo-traces.jsonl", "demo-prepared.json", "demo-code.json"))
NAMES = {"/": "index", "/desk": "desk", "/record": "record", "/connect": "connect", "/read": "read", "/watch": "watch", "/try": "try"}
LATER = "2026.12.23"  # the live pages, read again after the last round, for the check at the end of the story
TYPED = {"reason": "@reason", "text": "@text"}  # stand where the words of the visitor would. The time of the first decision is @0, of the second @1, and the numbers of the letters they sent are @n0 and @n1
TABLES = ("answers", "results", "repairs", "events", "questions", "lessons")  # where a note or a question leaves something, see scripts/make_demo.py


class Copy:
    """The program on a copy of the ledger of its own. Its clock stands on the last day of the recording and moves with each decision."""

    def __init__(self, client, app, day: str):
        self.client, self.store, self.day, self.decisions = client, app.state.store, day, 0
        self.first_repair, self.first_letter = (self.store.one(f"select coalesce(max(id), 0) as id from {table}")["id"] for table in ("repairs", "deliveries"))
        self.place = {a["id"]: n for n, a in enumerate(self.store.rows("select id from answers order by answered, rowid"))}
        self.log_from_here()

    def clock(self) -> datetime:
        return datetime.fromisoformat(f"{self.day}T23:59:5{self.decisions}").replace(tzinfo=UTC)

    def log_from_here(self) -> None:
        self.events, self.learned = (self.store.one(f"select coalesce(max(id), 0) as id from {table}")["id"] for table in ("events", "lessons"))

    def ask(self, path: str) -> object:
        return self.client.get(path).raise_for_status().json()

    def post(self, path: str, **body: object) -> bool:
        return self.client.post(path, json=body).is_success

    def number(self, answer: str) -> int:
        """For the next new repair of this answer. Here every answer is decided in its own copy or beside all the others, and in the browser no two repairs may have the same number."""
        return self.first_repair + (self.place[answer] + 1) * 10 + self.decisions

    def merge(self, changes: dict) -> None:
        """What a prepared note or question did to its own copy of the ledger, row by row."""
        first = {r["id"]: self.store.one("select * from repairs where id=?", r["id"]) for r in changes.get("repairs", [])}
        new = {r["id"]: self.number(r["answer"]) for r in changes.get("repairs", []) if r["id"] > self.first_repair}
        for table, rows in changes.items():
            assert table in TABLES
            for row in rows:
                row = row | {k: new.get(row[k], row[k]) for k in ({"repairs": ("id",), "lessons": ("repair",)}.get(table, ()))}
                self.store.write(f"insert or replace into {table}({', '.join(row)}) values({', '.join('?' * len(row))})", *row.values())
        for number, was in first.items():  # an older recording let a second try that found nothing take the place of the first correction
            if was and nothing_better(was, tried := self.store.one("select * from repairs where id=?", number)):
                first_again(self.store, was, tried)

    def filled(self, value: object) -> object:
        """The times and the numbers of letters that come from a decision made here, as marks that recording.js fills in."""
        text = json.dumps(value, ensure_ascii=False)
        for n in range(self.decisions):
            text = text.replace(json.dumps(f"{self.day}T23:59:5{n}+00:00"), f'"@{n}"')
        return json.loads(text)

    def look(self, answers: Iterable[str]) -> dict[str, dict]:
        """{answer: everything the pages can ask about it now}"""
        desk, out = self.ask("/api/desk"), {}
        scripts = {r["id"] for r in self.store.rows("select id from repairs where decided_by=?", SCRIPT)}
        rows = [r | {"message": by_script(r["message"])} if r["repair"] in scripts else r for r in self.store.outbox()]
        sent = {d["id"]: f"@n{d['sent'][-7]}" for d in self.store.rows("select id, sent from deliveries where id>?", self.first_letter)}  # the seconds name the decision
        for answer in answers:
            detail = self.ask(f"/api/answer/{answer}")
            mine = self.ask(f"/api/me?as={detail['person']}")["answers"]
            for letter in (d for a in mine for d in a["corrections"]):
                letter |= {"id": sent.get(letter["id"], letter["id"]), "objection": None}  # what the visitor objects to is known to their browser only
            log = [as_told(e) for e in self.store.rows("select * from events where answer=? and id>? and kind!='objection' order by id", answer, self.events)]
            out[answer] = self.filled({
                "cell": next(c for c in desk["cells"] if c["id"] == answer), "rows": [{k: v for k, v in r.items() if k != "who"} for r in desk["repairs"] if r["answer"] == answer],
                "read": [r for r in desk["to_read"] if r["answer"] == answer], "pending": [r for r in desk["pending"] if r["id"] == answer],
                "file": [{k: sent.get(v, v) if k == "number" else v for k, v in r.items() if k != "proof"} for r in rows if r["answer"] == answer], "log": log,
                "learned": self.store.rows("select kind, given, said from lessons where answer=? and id>?", answer, self.learned), "detail": detail, "mine": mine,
            })  # fmt: skip
        self.log_from_here()
        return out


@contextmanager
def copy_of(ledger: Path, traces: Path, name: str = "copy", changes: dict | None = None) -> Iterator[Copy]:
    from fastapi.testclient import TestClient

    with tempfile.TemporaryDirectory(prefix="putright-site-", ignore_cleanup_errors=True) as folder:
        shutil.copyfile(ledger, Path(folder) / f"{name}.db")
        app = create(Path(folder) / f"{name}.db", library="demo", traces=traces, recorded=True)
        app.state.own_copy = app.state.shared = True  # one browser decides here, and what is asked here must not count as read by a customer
        here: list[Copy] = []
        day = LIBRARIES["demo"].releases[app.state.store.get("release")]
        with calendar(lambda: here[0].clock() if here else datetime.fromisoformat(f"{day}T23:59:59+00:00")), TestClient(app) as client:
            client.headers["x-desk-key"] = app.state.desk_key
            here.append(copy := Copy(client, app, day))
            if changes:
                copy.merge(changes)
                copy.decisions = 1
            yield copy
        app.state.store.db.close()


# What a visitor can do. Each does it to every answer that allows it, and gives those answers


def _waiting(copy: Copy, answers: Iterable[str]) -> dict[str, int]:
    """{answer: the number of its card, if one waits}"""
    return {r["answer"]: r["id"] for a in answers for r in copy.store.rows("select id, answer from repairs where answer=? and approval='waiting' order by id", a)}


def approve(copy: Copy, answers: list[str]) -> list[str]:
    return [a for a, repair in _waiting(copy, answers).items() if copy.post(f"/api/approve/{repair}")]  # one that needs a person is refused


def decline(copy: Copy, answers: list[str]) -> list[str]:
    return [a for a, repair in _waiting(copy, answers).items() if copy.post(f"/api/decline/{repair}", reason=TYPED["reason"])]


def right(copy: Copy, answers: list[str]) -> list[str]:
    return [a for a in answers if copy.post(f"/api/by-hand/{a}", right=True)]


def write(copy: Copy, answers: list[str]) -> list[str]:
    """Something has to be open about an answer. If nothing is, a customer who objects to the last letter opens it."""
    done = []
    for answer in answers:
        copy.store.write("insert or ignore into repairs(id,answer,before_release,after_release,method,status,at) select ?,id,'','','none','','' from answers where id!=? limit 1", copy.number(answer) - 1, answer)  # for a moment, so the next new one gets the number after it
        wrote = copy.post(f"/api/write/{answer}", text=TYPED["text"], anyway=True)
        if not wrote and (letter := copy.store.one("select d.* from deliveries d join repairs r on r.id=d.repair where r.answer=? and d.send=1 order by d.id desc", answer)):
            copy.store.object_to(letter, "@note", OBJECTED)
            wrote = copy.post(f"/api/write/{answer}", text=TYPED["text"], anyway=True)
        copy.store.write("delete from repairs where at=''")
        done += [answer] if wrote else []
    return done


WAYS = {"approved": approve, "declined": decline, "right": right, "written": write}
AFTER = (("approved", "written"), ("declined", "written"), ("right",), ("written",))  # one copy for each. What a person wrote may follow another decision, because the customer objects or the card is open again


def walk(ledger: Path, traces: Path, answers: list[str], begins: str = "", changes: dict | None = None) -> Iterator[tuple[str, dict[str, dict]]]:
    """(state, {answer: what the program says}) for all that can happen from here. begins: the state that the changes led to."""
    if begins:
        with copy_of(ledger, traces, changes=changes) as copy:
            yield begins, copy.look(answers)
    for way in AFTER:
        with copy_of(ledger, traces, changes=changes) as copy:
            state, left = begins, answers
            if begins:
                copy.log_from_here()
            for what in way:
                left = WAYS[what](copy, left)
                copy.decisions += 1
                state = f"{state}/{what}".strip("/")
                if left:
                    yield state, copy.look(left)


def change(old: object, new: object) -> dict | None:
    """What makes the new value out of the old one, for changed() in recording.js. None if they are the same."""
    if old == new:
        return None
    if isinstance(old, dict) and isinstance(new, dict):
        return {"at": {k: change(old[k], v) if k in old else {"=": v} for k, v in new.items() if k not in old or old[k] != v}} | ({"out": gone} if (gone := [k for k in old if k not in new]) else {})
    if isinstance(old, list) and isinstance(new, list) and old and new:
        return {"at": {str(i): change(old[i], v) if i < len(old) else {"=": v} for i, v in enumerate(new) if i >= len(old) or old[i] != v}, "n": len(new)}
    return {"=": new}


def before(state: str) -> str:
    return state.rpartition("/")[0] or "waiting"


def questions_of(ledger: Path, traces: Path, runs: dict[str, Run], prepared: list[dict]) -> list[dict]:
    """The questions a visitor can ask: what they read then, what the desk reads, and what a reply or a closed question looks like. As the program tells each of them."""
    out = []
    for asked in prepared:
        made, key = {k: asked[k] for k in ("question", "seconds", "kind")}, asked["key"]

        def reads(copy: Copy, key: str = key) -> dict:
            person = copy.store.one("select person from answers order by answered, rowid")["person"]  # the page of a recorded run shows people who are in it
            for table in ("answers", "questions"):
                copy.store.write(f"update {table} set person=? where id=?", person, key)
            mine = copy.ask(f"/api/me?as={person}")
            return copy.filled({of: next((r for r in mine[many] if r["id"] == key), None) for of, many in (("answer", "answers"), ("waiting", "waiting"))})

        with copy_of(ledger, traces, changes=asked["changes"]) as copy:
            made |= {"id": key, "steps": one_question(copy.store, LIBRARIES["demo"], runs, key)} | reads(copy)
            made |= {"log": copy.filled([as_told(e) for e in copy.store.rows("select * from events where answer=? order by id", key)]), "desk": next((q for q in copy.ask("/api/desk")["questions"] if q["id"] == key), None)}
            if made["desk"]:
                made |= {"desk": copy.filled(made["desk"]), "whole": copy.filled(copy.ask(f"/api/question/{key}")), "near": near(copy, asked["question"], "")}
                copy.post(f"/api/reply/{key}", text=TYPED["text"], anyway=True)
                copy.decisions += 1
                made["replied"] = reads(copy)["answer"]
        if made["desk"]:
            with copy_of(ledger, traces, changes=asked["changes"]) as copy:
                copy.post(f"/api/close/{key}")
                copy.decisions += 1
                made["closed"] = reads(copy)["waiting"]
        out.append(made)
    return out


def trace_of_the_note(repair: dict) -> str:
    proof = json.loads(repair["proof"])
    return proof.get("tried", proof)["trace"]


def notes_of(ledger: Path, traces: Path, runs: dict[str, Run], prepared: list[dict]) -> dict[str, list[dict]]:
    """{answer: the notes that can be sent about it, each with what the agent did then}"""
    out: dict[str, list[dict]] = {}
    for sent in prepared:
        with copy_of(ledger, traces, changes=sent["changes"]) as copy:
            made = copy.store.one("select * from repairs where answer=? order by id desc", sent["answer"])
            if tried := json.loads(made["proof"]).get("tried"):  # what the note led to, and not the first correction, which stands again
                made |= {"status": "needs a person", "reason": tried["reason"], "steps": json.dumps(tried["steps"]), "proof": json.dumps({"trace": tried["trace"]})}
            out.setdefault(sent["answer"], []).append({"note": sent["note"], "seconds": sent["seconds"], "steps": one_run(copy.store, LIBRARIES["demo"], runs, made)["steps"]})
    return out


def near(copy: Copy, question: str, answer: str) -> list[str]:
    """The lines of the day's pages that a text about this is held against, before it is sent."""
    pages = LIBRARIES["demo"].lab(copy.store.get("release"))
    every = pages.statements()
    return [str(every[i]) for i in dict.fromkeys([*around(question, answer, pages)[:12], *closest(pages, f"{question} {answer}", 12)])]


def about(copy: Copy, answers: list[str]) -> dict[str, dict]:
    """{answer: what recording.js needs to look over a text that a visitor writes: the lines near it, and the one that decides}"""
    pages, out = LIBRARIES["demo"].lab(copy.store.get("release")), {}
    for a in answers:
        row, last = copy.store.one("select * from answers where id=?", a), copy.store.one("select message from repairs where answer=? and status='repaired' order by id desc", a)
        now, decides = answer_in(last["message"]) if last else row["body"], line_that_decides(copy.store, a, row["question"], pages)
        out[a] = {"near": list(dict.fromkeys([*decides, *near(copy, row["question"], now)])), "decides": decides}
    return out


def says() -> dict[str, str]:
    """Sentences of the program that depend on what a visitor does, so recording.js puts them in. The last six stand in the log, and tests/test_site.py holds them against the program."""
    return {
        "undone": levels.flags({"undone": True}, {})[-1], "objected": levels.flags({}, {}, objected=True)[-1], "note": OBJECTED, "stays": questions.STAYS_AS_IT_IS, "replaced": questions.REPLACED,
        "objection": "A customer objects to a correction. It waits on the desk.", "replied_objection": "A person replied to an objection.", "closed_objection": "A person read an objection, and the correction stays.",
        "closed_replaced": "A person read an objection, and nothing was left to change, because the correction had been replaced.",
        "replied_question": "A person answered a question that had been left open.", "closed_question": "A person closed a question without an answer.",
    }  # fmt: skip


def without(traces: Path, runs: Iterable[str], to: Path) -> Path:
    """The traces without these runs. What a prepared note did is no part of the recording until a visitor sends that note."""
    if traces.is_file():
        with traces.open(encoding="utf-8") as every, to.open("w", encoding="utf-8", newline="\n") as kept:
            kept.writelines(line for line in every if not any(run in line for run in runs))
    return to


def in_short(folder: Path) -> str:
    """What the recording in this folder is, for whoever starts it. Read from its story, because the next recording has other days."""
    told = json.loads((folder / "data" / "story.json").read_text(encoding="utf-8"))
    days = [date.fromisoformat(d["day"]) for d in told["days"] if not d.get("check")]
    names = [f"{d.day} {d:%B}" if later and later.year == d.year else in_words(d) for d, later in zip(days, [*days[1:], None], strict=True)]
    return f"{len(told['answers'])} made-up answers met Docker's own pages of {' and '.join(filter(None, [', '.join(names[:-1]), names[-1]]))}."


def export(to: Path, ledger: Path = LEDGER, traces: Path = TRACES, address: str = "", prepared: Path = PREPARED, code: Path = CODE) -> int:
    """Write the site into an empty or an older folder of this kind. Gives the number of files."""
    if to.exists() and any(to.iterdir()) and not (to / "data" / "desk.json").is_file():
        raise SystemExit(f"{to} holds something else. Name a new folder.")
    ready = json.loads(prepared.read_text(encoding="utf-8")) if prepared.is_file() else {"notes": [], "wrong": [], "questions": []}
    states: dict[str, dict[str, dict]] = {}
    sent = {trace_of_the_note(r): s["answer"] for kind in ("notes", "wrong") for s in ready[kind] for r in s["changes"].get("repairs", [])}  # {run: its answer}, for the notes a visitor may send
    with tempfile.TemporaryDirectory(prefix="putright-site-", ignore_cleanup_errors=True) as folder, copy_of(ledger, without(traces, sent, Path(folder) / "traces.jsonl")) as copy:
        desk, me = copy.ask("/api/desk"), copy.ask("/api/me")
        order, log = [c["id"] for c in desk["cells"]], copy.ask("/api/log")
        while older := copy.ask(f"/api/log?before={log[-1]['id']}") if log else []:
            log += older
        earlier = copy.ask("/api/earlier")
        first, texts, known = copy.look(order), about(copy, order), copy.ask("/api/lessons")
        records, waterfalls = {name: copy.ask(f"/api/record?library={name}") for name in RECORDS}, {a: [r | {"prepared": False} for r in copy.ask(f"/api/trace/{a}")] + [r | {"prepared": True} for r in (waterfall(a, traces, 99) if a in sent.values() else []) if r["id"] in sent] for a in order}
        pages = {name: found.text for path, name in NAMES.items() if (found := copy.client.get(path)).is_success}
        if (lost := copy.client.get("/no-such-page", headers={"accept": "text/html"})).headers["content-type"].startswith("text/html"):
            pages["404"] = lost.text
        letters, last_repair, day = copy.first_letter, copy.first_repair, copy.day
        runs = load(traces)
        asked, played = questions_of(ledger, traces, runs, ready["questions"]), {kind: notes_of(ledger, traces, runs, ready[kind]) for kind in ("notes", "wrong")}
        story = tell(copy.store, runs, LIBRARIES["demo"], played | {"questions": [{k: q[k] for k in ("question", "seconds", "kind", "steps", "answer", "waiting")} for q in asked]}, json.loads(code.read_text(encoding="utf-8")) if code.is_file() else [])
    for state, found in walk(ledger, traces, order):
        for answer, said in found.items():
            states.setdefault(answer, {})[state] = said
    for kind, word in (("notes", "again"), ("wrong", "wrong")):
        for answer in played[kind]:
            for n, note in enumerate(x for x in ready[kind] if x["answer"] == answer):
                for state, found in walk(ledger, traces, [answer], f"{word}:{n}", note["changes"]):
                    states.setdefault(answer, {})[state] = found[answer]

    shutil.rmtree(to, ignore_errors=True)
    shutil.copytree(PAGES, to / "pages", ignore=shutil.ignore_patterns("*.html", "llms.txt"))
    shutil.copyfile(PAGES / "llms.txt", to / "llms.txt")
    (to / try_it.FOLDER).mkdir()
    for name, inside in try_it.files().items():
        (to / try_it.FOLDER / name).write_bytes(inside)
    data = to / "data"
    data.mkdir()

    def put(name: str, value: object) -> None:
        (data / name).write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")

    def kept(answer: str, *parts: str) -> dict:
        """The states of an answer, each as what differs from the one before."""
        every = {"waiting": first[answer]} | states.get(answer, {})
        cut = lambda state: {k: v for k, v in every[state].items() if k in parts}  # noqa: E731
        return {"waiting": cut("waiting")} | {state: change(cut(before(state)), cut(state)) for state in every if state != "waiting"}

    own = {k: v for k, v in desk.items() if k not in ("cells", "repairs", "to_read", "pending")} | {"day": day}
    seen = json.dumps([first, states, ready], sort_keys=True)
    put("desk.json", {"of": hashlib.sha256(seen.encode()).hexdigest()[:12], "desk": own, "me": {k: v for k, v in me.items() if k not in ("answers", "who")}, "first": me["who"], "order": order, "people": {first[a]["detail"]["person"]: a for a in order},
                      "questions": {a: first[a]["detail"]["question"] for a in order},
                      "states": {a: kept(a, "cell", "rows", "read", "pending", "file", "log", "learned") for a in order}, "reading": [r["answer"] for r in desk["to_read"]], "letters": letters, "repairs": last_repair, "lessons": known, "says": says(),
                      "names": {"plans": LIBRARIES["demo"].names.plans, "counted": dict(LIBRARIES["demo"].names.counted)}, "own_answers": for_the_browser(LIBRARIES["demo"].lab(desk["release"])), "notes": played["notes"], "wrong": played["wrong"]})  # fmt: skip
    for answer in order:
        put(f"{answer}.json", {"states": kept(answer, "detail", "mine")} | texts[answer])
        put(f"{answer}-trace.json", waterfalls[answer])
    put("asked.json", asked)
    put("log.json", log)
    put("earlier.json", earlier)
    put("story.json", story | {name: True for name, file in (("video", "putright.mp4"), ("dashboard", "dashboard.jpg")) if (PAGES / file).is_file()})
    for name, found in records.items():
        put(f"record-{name}.json", found)
    for name, text in pages.items():
        text = text.replace('<script src="/pages/common.js"></script>', '<script src="/pages/common.js"></script>\n<script src="/pages/recording.js"></script>')
        if address:
            text = re.sub(r'(<meta property="og:image" content=")', rf"\g<1>{address.rstrip('/')}", text)
        (to / f"{name}.html").write_text(text, encoding="utf-8", newline="\n")
    headers = [{"key": k, "value": v} for k, v in HEADERS.items() if k != "cache-control"]
    (to / "vercel.json").write_text(json.dumps({"cleanUrls": True, "trailingSlash": False, "headers": [{"source": "/(.*)", "headers": headers}]}, indent=1), encoding="utf-8", newline="\n")
    return sum(f.is_file() for f in to.rglob("*"))
