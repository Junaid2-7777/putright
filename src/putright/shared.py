"""What the pages, the desk, the bot's addresses and the background work share: one ledger, one library or service, the keys, and what is running now."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from collections import deque
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from functools import lru_cache
from ipaddress import ip_network
from pathlib import Path
from typing import Annotated

from fastapi import Cookie, FastAPI, HTTPException, Request, Response
from fastapi import Path as InPath
from pydantic import BeforeValidator

from . import levels, who
from .decide import QUIET, TELL, Decision
from .engine import CALLED_WRONG, decide_again, in_words, who_hears
from .facts import closest
from .libraries import LIBRARIES
from .owed import still_owed
from .pages import addresses, day_of, time_of
from .releases import with_found
from .store import DOWN, HELD_UP, NEVER_SENT, OVERTAKEN, STAYS, Store, overtaken, today
from .twins import grouped, said, state

QUESTIONS_PER_HOUR, QUESTIONS_PER_HOUR_FROM_ALL = 8, 60

# JSON can hold half of an emoji. No file or database takes that.
Text = Annotated[str, BeforeValidator(lambda text: text.encode("utf-8", "replace").decode() if isinstance(text, str) else text)]


# The number of a repair in an address. SQLite takes no larger one, and would answer with a crash
Number = Annotated[int, InPath(ge=0, le=2**53)]


def nameless(lessons: list[dict]) -> list[dict]:
    """What the desk decided before, for a guest: without who decided it."""
    return [{k: v for k, v in lesson.items() if k != "by"} for lesson in lessons]


def place(request: Request) -> str:
    """Where a request comes from. One IPv6 customer has a whole /64.
    PUTRIGHT_PROXIES says how many proxies stand in front. Each adds the address it saw at the end, and what stands before those a visitor can invent."""
    host, sent = request.client.host if request.client else "unknown", [a.strip() for a in ",".join(request.headers.getlist("x-forwarded-for")).split(",") if a.strip()]
    if 0 < (hops := int(os.getenv("PUTRIGHT_PROXIES") or os.getenv("FORWARDED_ALLOW_IPS") == "*")) <= len(sent):
        host = re.sub(r"^([\d.]+):\d+$", r"\1", sent[-hops])  # some proxies add the port
    try:
        return str(ip_network(f"{host}/64", strict=False)) if ":" in host else host[:60]
    except ValueError:
        return host[:60]


def with_jump(question: dict) -> dict:
    """A question that waits because a figure on the page changed by a lot says which: {"from", "to", "line"}. No other one speaks of it."""
    return {k: json.loads(v) if k == "jump" else v for k, v in question.items() if k != "jump" or v}


class Shared:
    """One of these for each program. Every address and every background job gets it as `here`."""

    def __init__(self, app: FastAPI, store: Store, library: str, traces: Path, open_desk: bool, recorded: bool):
        self.app, self.store, self.library, self.traces, self.open_desk, self.recorded = app, store, library, traces, open_desk, recorded
        if not recorded:  # there nobody closes a conversation any more, and today is long after the last card
            store.reopened = self.who_hears_after_all
        self.about = with_found(LIBRARIES[library], store)
        if not self.about.pages and (contact := os.getenv("PUTRIGHT_CONTACT", "").strip()):  # a service with pages says it in its service.json
            self.about = replace(self.about, contact=contact)
        self.lab, self.releases = self.about.lab, self.about.releases
        if recorded and (last := store.get("release")) in self.releases:  # nothing came after a run that is over. A later version in its folder is there for the check at the end of the story
            self.releases = dict(list(self.releases.items())[: list(self.releases).index(last) + 1])
        self.roots = () if self.about.pages else tuple(dict.fromkeys((self.about.root, *self.about.family)))
        self.desk_key = self._key("desk_key", "PUTRIGHT_DESK_KEY")
        self.bot_key = self._key("bot_key", "PUTRIGHT_BOT_KEY")  # it hands answers over and collects approved corrections. It cannot approve anything
        self.desk_cookie = "desk-" + hashlib.sha256(self.desk_key.encode()).hexdigest()[:12]  # a browser shares cookies between ports, and two desks may be open side by side, even two of the same kind
        self.jobs: dict[str, dict] = {}
        self.spent: deque[tuple[float, str]] = deque()  # every question and report of the last hour: when, and from where
        self.work = {"running": "", "checked": {}, "steps": {}, "again": [], "looking": False}  # again: answers whose repair a person sent back
        self.tasks: set[asyncio.Task] = set()
        self.after_work: Callable[[], None] = lambda: None  # called whenever a piece of background work has ended, see plan_a_try() in work.py
        self.nearby: dict[tuple[str, str], list[dict]] = {}  # see near()
        self.reporting: set[str] = set()  # answers a person reported and we are testing now
        self.unreadable: set[str] = set()  # past answers for which the model gave no reply. They wait for the next try, for "Carry on" or for a restart
        self.why_unread = ""  # what the desk says of them. Kept from that moment, because a later request may go well, or fail in another way
        self.down: set[str] = set()  # what an outage stopped and no row of the ledger says so: numbers of answers, "again 12" for a repair that was sent back, "retesting" for a re-test. A restart takes all of it up
        self.next_try: dict[str, str] | None = None  # {"at"}: when the program takes up by itself what an outage stopped
        self.tries_are_over = False  # whether the log has said so since a person pressed Carry on
        self.loading = False  # it looks for a newer release by itself, and may load one in the next moment
        self.unreadable_pages = 0  # how many live pages the last look could not read
        self.said_again = lru_cache(maxsize=10_000)(self._said_again)  # the desk asks for every letter each time it is read, and a stored version never changes
        # People who are waiting on the page never queue behind a long run of repairs.
        self.repairing, self.visiting = asyncio.Semaphore(3), asyncio.Semaphore(2)
        self.where_to_read = lru_cache(maxsize=8)(lambda version: addresses(self.about.pages, version) if self.about.pages else {})

    def why_empty(self) -> str:
        """Why a desk that should show a bot's public history shows nothing. The texts belong to the people who wrote them, so they do not come with the code."""
        if self.recorded or not self.about.history or not self.store.get("without_history") or self.store.one("select 1 from answers"):
            return ""
        return f"The public answers about {self.about.name} do not come with the code. data/ holds their links, dates and imports, without the texts. scripts/import_history.py fetches the texts with your own GitHub account. After that, start with a new ledger."

    def _key(self, name: str, setting: str) -> str:
        """Kept, so the links stay the same after a restart."""
        key = os.getenv(setting) or self.store.get(name) or secrets.token_urlsafe(24)
        self.store.put(name, key)
        return key

    def background(self, coroutine) -> None:
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self._ended)

    def _ended(self, task: asyncio.Task) -> None:
        self.tasks.discard(task)
        if not task.cancelled():  # else the program is being stopped
            self.after_work()

    # Who is asking

    def person(self, request: Request, response: Response, putright: str | None = Cookie(default=None)) -> str:
        """The ledger holds a hash of the visitor's cookie, so nobody who reads the ledger can open that visitor's page."""
        if not (putright and putright.startswith("visitor-") and len(putright) == 40):
            putright = f"visitor-{secrets.token_hex(16)}"
            response.set_cookie("putright", putright, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 60, secure=request.url.scheme == "https")
        return f"visitor-{hashlib.sha256(putright.encode()).hexdigest()[:24]}"

    def operator(self, request: Request) -> None:
        """The desk needs its key on this computer too. A rule such as "only this computer" fails behind some proxies and against other web sites.
        With --open-desk anybody may look, but not take the file with the letters. To decide always needs the key."""
        if not self.holds_key(request) and not (self.open_desk and request.method == "GET" and request.url.path != "/api/outbox.csv"):
            raise HTTPException(403, "The desk is for the operator. Open it with the link this program printed when it started.")

    def holds_key(self, request: Request) -> bool:
        given = request.headers.get("x-desk-key") or request.query_params.get("key") or request.cookies.get(self.desk_cookie) or ""
        return secrets.compare_digest(given.encode(), self.desk_key.encode())

    def is_bot(self, request: Request) -> bool:
        return secrets.compare_digest(request.headers.get("x-bot-key", "").encode(), self.bot_key.encode())

    def bot(self, request: Request) -> None:
        if not self.is_bot(request):
            raise HTTPException(403, "This address is for your bot. Send its key in the header x-bot-key.")

    def bot_or_desk(self, request: Request) -> None:
        if not self.is_bot(request) and not self.holds_key(request):
            raise HTTPException(403, "This address is for your bot or your helpdesk. Send the key in the header x-bot-key.")

    def live_run(self) -> None:
        if self.recorded:
            raise HTTPException(409, "This is a recorded run, and no AI model is connected to it. The README says how to start a live one.")

    def take_a_turn(self, request: Request) -> None:
        """Questions and reports cost model calls and lab time, so both count, by address. A visitor can throw a cookie away."""
        while self.spent and time.time() - self.spent[0][0] > 3600:
            self.spent.popleft()
        if len(self.spent) >= QUESTIONS_PER_HOUR_FROM_ALL:
            raise HTTPException(429, "Many people are asking right now. Please try again in a while.")
        if sum(where == place(request) for _, where in self.spent) >= QUESTIONS_PER_HOUR:
            raise HTTPException(429, "That is a lot of questions for one hour. Please try again later.")
        self.spent.append((time.time(), place(request)))

    # Versions and days

    def arriving(self) -> str:
        """The release in use, or the one being tested right now."""
        return self.store.get("retesting") or self.store.get("release")

    def before_this(self, version: str) -> str:
        return list(self.releases)[max(list(self.releases).index(version) - 1, 0)]

    def since_we_began(self, version: str) -> list[str]:
        """The versions that came while this ledger was in use, up to this one, with the one it began on in front. What the pages did before that was over when the first answer was given."""
        order, began = list(self.releases), self.store.get("began_with") or self.store.get("release_before")
        return order[order.index(began) : order.index(version) + 1] if began in order else [version]

    def in_name(self, version: str) -> str:
        return f"the pages of {in_words(date.fromisoformat(day_of(version)))}{f', {at} UTC' if (at := time_of(version)) else ''}" if self.about.pages else version

    def calendar(self, source: str, version: str, arriving: bool) -> date:
        """The day the contact rules go by. Public history is replayed, so there it is the day the release came out.
        If later versions are known, time has gone on since, up to the next one. Not on a ledger that was taken through old versions one by one: there it stays the day on which this one arrived,
        so that a card says the same after somebody wrote an answer, closed a conversation or started the program again."""
        later = list(self.releases)[list(self.releases).index(version) + 1 :]
        if source == "live" or (source == "file" and not later):
            return today()
        return date.fromisoformat(self.releases[version if arriving or not later or version == self.store.get("replayed") else later[0]])

    # What the ledger says about answers and their repairs

    def one_repair(self, repair_id: int) -> dict | None:
        return self.store.one("select r.*, a.source, a.release as now_on, a.original_body is not null as mended from repairs r join answers a on a.id=r.answer where r.id=?", repair_id)

    def too_late(self, repair: dict, release: str = "") -> str:
        """Why a waiting repair can neither be approved nor tried again, or nothing. release: the one in use, for whoever asks about thousands."""
        release = release or self.store.get("release")
        if repair["approval"] == OVERTAKEN:
            newer = self.in_name(release)
            return f"{newer[0].upper()}{newer[1:]} came before anybody decided on this one."
        if repair["approval"] != "waiting":
            return ""
        if self.about.pages and repair["after_release"] != release:
            return f"This is about {self.in_name(repair['after_release'])}, and the desk works with {self.in_name(release)}."
        return overtaken(repair)

    def coming(self) -> str:
        """A version that is known to be out and not in use yet: one that a look at the live pages found, or the one being tested now. One that merely lies in the folder is for the operator to load."""
        order, found = list(self.releases), self.store.get("found")
        return found if found in order and order.index(found) > order.index(self.store.get("release")) else self.store.get("retesting")

    def _said_again(self, before: str, now: str, lines: str) -> bool:
        """Has a page dropped these lines in one version, and does it hold all of them in a later one? Then an answer that was taken back for that reason is right again."""
        return {before, now} <= self.releases.keys() and bool(self.lab(before).missing(json.loads(lines))) and not self.lab(now).missing(json.loads(lines))

    def newest_says_so(self, row: dict) -> bool:
        """May this approved correction go out? Nobody should be sent what a version that is out already contradicts, even if the re-test on it has not begun or not ended."""
        coming, proof = self.coming(), json.loads(row["proof"])
        if self.about.pages and proof.get("taken_back") and self.said_again(row["after_release"], coming or row["in_use"], json.dumps(proof.get("was") or [])):
            return False
        if not coming:
            return True
        if self.about.pages:
            stored = json.loads(row["check_data"])
            return not self.lab(coming).missing([*proof.get("watched", proof.get("lines", [])), *stored.get("lines", [])])
        return bool(self.store.one("select 1 from results where answer=? and release=? and verdict='fine'", row["answer"], coming))

    def note_left(self, answer_id: str) -> tuple[int, str]:
        """What the operator wrote about the last repair of this answer, if a newer version came before the decision, or if it has to be written again. The next repair is made with it. Also the number of that repair.
        An outage takes no note away: it stays with the repair that came to nothing, or with the answer that the operator called wrong."""
        last = self.store.one("""select id, coalesce(same_as, id) as first, method, approval, json_extract(proof, '$.note') as note, json_extract(proof, '$.why') as why from repairs r where answer=?
          and (method!='none' or approval='waiting' and exists (select 1 from settings where key='again ' || coalesce(r.same_as, r.id) and value!='')) order by id desc""", answer_id)  # fmt: skip
        return (last["id"], self.store.get(f"again {last['id']}") or self.store.get(f"again {last['first']}") or last["note"] or "") if last and (last["method"] == "none" or last["approval"] == OVERTAKEN or last["why"] in (*DOWN, NEVER_SENT)) else (0, "")

    def note_went_along(self, answer_id: str, last: int) -> None:
        """The repair on a newer version has the note now. If the operator had called the answer wrong and the agent never came to an end with it, that card is over as well."""
        self.store.put(f"again {last}", "")
        self.store.write("update repairs set approval=? where answer=? and method='none' and action_reason=? and approval='waiting' and exists (select 1 from repairs later where later.answer=repairs.answer and later.id>repairs.id)", OVERTAKEN, answer_id, CALLED_WRONG)

    def decision(self, answer_id: str, but_not: int = 0) -> bool:
        """Does a finished repair of this answer wait for a decision? A second one beside it would stand in its way."""
        return bool(self.store.one("select 1 from repairs where answer=? and id!=? and approval='waiting' and status in ('repaired', 'taken back')", answer_id, but_not))

    def waiting_repair(self, repair_id: int) -> dict | None:
        found = self.one_repair(repair_id)
        return found if found and found["approval"] == "waiting" and found["after_release"] in self.releases and not self.too_late(found) and not self.decision(found["answer"], repair_id) else None

    def repairs_shown(self) -> list[dict]:
        """What the desk lists: the repairs for the release in use, those for the release an answer was last tested on, and whatever waits for a decision or came from a person."""
        found = self.store.rows(f"""select (select verdict from results t where t.answer=r.answer and t.release=r.after_release order by t.id desc limit 1) as verdict, json_extract(a.check_data, '$.standing') as standing, json_extract(r.proof, '$.still_true') as still_true, coalesce(json_extract(r.proof, '$.changed'), '') as changed,
          coalesce(json_extract(r.proof, '$.same_for_them'), '') as same_for_them, coalesce(json_extract(r.proof, '$.chosen.action'), '') as chosen, a.stays_on_old,
          r.id,coalesce(r.same_as, r.id) as same_as,r.alike,r.answer,r.method,r.status,r.action,r.action_reason,r.approval,r.decided_by,r.reason,r.after_release,a.person,a.source,a.answered,substr(a.question,1,140) as question,a.release as now_on,a.original_body is not null as mended, d.seen, case when d.send then d.sent end as sent, case when d.unsent then null else d.collected end as collected, d.unsent
          from repairs r join answers a on a.id=r.answer left join deliveries d on d.repair=r.id where not {HELD_UP} and (r.after_release=? or r.method='none' and r.approval!='{OVERTAKEN}'
          or r.approval='waiting' and (r.status in ('repaired','taken back') or r.after_release=(select release from results t where t.answer=r.answer order by t.id desc limit 1))) order by a.source desc, r.id""", release := self.store.get("release"))  # fmt: skip
        return [r | {"blocked": self.too_late(r, release)} for r in found]

    def one_of_each(self, repairs: list[dict]) -> tuple[list[dict], dict[str, str]]:
        """Of a repair and its twins, one that somebody will hear about, with the number of answers and people it stands for and of letters that go out,
        what a person should look at first, and whether it can be approved together with others. Also, for every answer that is not shown, the one that speaks for it."""
        out, spoken_for = [], {}
        flags = levels.flags_of(self.store)
        for same in grouped(repairs, lambda r: (r["same_as"], r["approval"], r["after_release"])):
            shown = next((r for r in same if r["action"] == TELL), same[0])
            letters = {r["person"] for r in same if r["action"] == TELL} if shown["source"] != "history" else ()
            about = {"flags": list(dict.fromkeys(f for r in same for f in flags.get(r["id"], [])))}
            about["together"] = shown["approval"] == "waiting" and all(levels.level(r["status"], r["action"], bool(r["still_true"]), bool(about["flags"])) != levels.ALONE and not r["blocked"] for r in same)
            about["chosen"] = next((r["chosen"] for r in same if r["chosen"]), "")  # whoever the rules treat like that anyway carries no choice, and the one that is shown may be such a person
            about["may"] = [] if self.recorded else sorted(set().union(*(who.possible(r) for r in same)))
            out.append({k: v for k, v in shown.items() if k not in ("same_as", "alike", "same_for_them", "stays_on_old")} | {"answers": len(same), "people": len({r["person"] for r in same}), "letters": len(letters)} | about)
            spoken_for |= {r["answer"]: shown["answer"] for r in same if r is not shown}
        return out, spoken_for

    def read_together(self) -> list[list[dict]]:
        """What to_read() lists, with twins together. Whoever reads one of them has read them all."""
        return grouped(self.to_read(), state)

    def to_read(self) -> list[dict]:
        """Answers that no line of the pages settles, or only in part, and nobody has read since the pages said something new about them. The operator says whether they are right."""
        return self.store.rows("""select * from answers a where check_kind='pages' and (status='unknown' or status='fine' and json_array_length(check_data, '$.unchecked')>0 and json_extract(check_data, '$.by_hand') is null)
          and not exists (select 1 from repairs r where r.answer=a.id and (r.after_release=? and r.approval!='declined' or r.approval='waiting' and r.status in ('repaired','taken back'))) order by answered, rowid""", self.store.get("release"))  # fmt: skip

    def open_questions(self, guest: bool) -> list[dict]:
        """What no program could answer, and what customers object to. Oldest first, because the person who asked is waiting."""
        found = self.store.rows("select id, kind, person, question, asked, version, why, reason, json_array_length(steps) as steps, answer, repair, jump from questions where state='open' order by asked, rowid")
        found = [with_jump(q) for q in found]
        return [self.for_a_guest(q) for q in found] if guest else found

    def owed(self, guest: bool) -> list[dict]:
        """Customers whose answer was taken back, and who were told that we have no better one. One of each group of twins, unless a better answer waits for a decision already. nearby: what the pages in use say closest to the question."""
        out, version = [], self.store.get("release")
        for same in still_owed(self.store):
            if any(r["waits"] for r in same):
                continue
            told = [r for r in same if r["action"] == TELL]
            out.append({"repair": told[0]["id"], "person": "Somebody" if guest and told[0]["source"] == "file" else told[0]["person"], "question": told[0]["question"][:140], "nearby": self.near(told[0]["question"], version)}
                       | {k: told[0][k] for k in ("answer", "source", "answered", "told", "after_release")} | {"answers": len(same), "people": len({r["person"] for r in told})})  # fmt: skip
        return out

    def near(self, question: str, version: str) -> list[dict]:
        """The three lines of the pages that are closest to a question. The desk asks every few seconds, so they are looked up once for each version."""
        if not self.about.pages:
            return []
        if (key := (question, version)) not in self.nearby:
            every = (pages := self.lab(version)).statements()
            self.nearby[key] = [every[i].line() for i in closest(pages, question, 3)]
        return self.nearby[key]

    @staticmethod
    def for_a_guest(question: dict) -> dict:
        """An error may quote what a file said, and a bot may know people by an address."""
        reason, who = question["reason"], question["person"]
        return question | {"reason": reason.split(":")[0] if question["why"] in ("lab", "error") else reason, "person": who if who.startswith("visitor-") else "Somebody"}

    def broken_together(self) -> list[list[dict]]:
        """What unfinished() lists, with twins together. Whoever writes an answer for one of them has written it for all."""
        return grouped(self.unfinished(), lambda a: (said(a), a["tested_on"], a["verdict"]))

    def objected_to(self, answer_id: str) -> bool:
        return bool(self.store.one("select 1 from questions where kind='objection' and answer=? and state='open'", answer_id))

    def unfinished(self) -> list[dict]:
        """Broken answers with no repair yet, also if the model or the lab was down when it was to be made. A person can report a break on a release not loaded here, so a repair for a later release counts as well, and so does one for the release on which it was found broken."""
        order, repairs = {version: n for n, version in enumerate(self.releases)}, self.store.rows(f"select answer, after_release from repairs r where not {HELD_UP}")
        handled = {r["answer"] for r in repairs if order.get(r["after_release"], -1) >= order[self.store.get("release")]} | {(r["answer"], r["after_release"]) for r in repairs}
        held = f"exists (select 1 from repairs r where r.answer=a.id and {HELD_UP} and json_extract(r.proof, '$.why')!='{NEVER_SENT}')"
        return [b for b in self.store.rows(f"select a.*, (select release from results r where r.answer=a.id order by r.id desc limit 1) as tested_on, (select verdict from results r where r.answer=a.id order by r.id desc limit 1) as verdict, {held} as held_up from answers a where status='broken' order by source desc, answered desc") if b["id"] not in handled and (b["id"], b["tested_on"]) not in handled]

    def mind_who_stays(self, answer_id: str) -> None:
        """The desk says before the decision who will be told. Asked again after each repair, because somebody may tick the box while the agent works."""
        if (row := self.store.one("select stays_on_old from answers where id=? and source='live'", answer_id)) is None:
            return
        action, why, was = (QUIET, STAYS, TELL) if row["stays_on_old"] else (TELL, "The conversation is still open.", QUIET)
        self.store.write("update repairs set action=?, action_reason=? where answer=? and approval='waiting' and action=? and (action='tell' or action_reason=?)", action, why, answer_id, was, STAYS)

    def who_hears_now(self, answer_id: str) -> None:
        """A bot or a file says that a conversation was closed, or is open again."""
        decide_again(self.store, answer_id, self.releases, lambda version: self.calendar("file", version, arriving=False), self.about.days)

    def choose_who_hears(self, same: list[dict], action: str, by: str) -> list[str]:
        """A person at the desk turns the rules round for a repair and its twins, or goes back to them. A letter to one of these people about another answer may depend on it, so that is asked about as well.
        Returns the answers for which something is different now. A ValueError says why that cannot be chosen."""
        def rules(r: dict, proof: dict) -> Decision:
            answer, version = self.store.one("select * from answers where id=?", r["answer"]), r["after_release"]
            return who_hears(self.store, answer, r | {"proof": proof}, version, self.releases[version], self.calendar(r["source"], version, arriving=False), bool(proof.get("lines_gone")), r["round"], self.about.days)

        def turn(action: str) -> tuple[list[str], list[dict]]:
            changed = who.choose(self.store, same[0]["id"], action, rules)
            for r in self.store.twins(same[0]["id"]) if changed else []:
                if r["source"] == "file":
                    self.who_hears_now(r["answer"])
            return changed, self.store.twins(same[0]["id"])

        changed, now_so = turn(action)
        if now_so[0]["approval"] != "waiting":
            raise ValueError("Somebody decided about this card in this very moment, so nobody can choose any more who hears of it.")
        if action == QUIET and same[0]["source"] == "live" and any(r["action"] == TELL for r in now_so):
            raise ValueError(who.ON_THEIR_PAGE)
        if action == TELL and not any(r["action"] == TELL for r in now_so):  # nothing changed for them, or a letter about another answer tells them the same
            if changed:
                turn("")
            raise ValueError(f"Nobody can be told about this one. {now_so[0]['action_reason']}")
        if changed:
            one = next((r for r in now_so if r["answer"] in changed and r["action"] == action), now_so[0])
            self.store.event("chosen", who.logged(one["action_reason"], action, len(changed)), changed[0], by)
        return changed

    def who_hears_after_all(self, answer_id: str) -> None:
        """A decision was undone, and the card waits again. Since it was written the conversation may have been closed, or the letter has moved on to another answer to the same person."""
        if self.store.one("select 1 from answers where id=? and source='file'", answer_id):
            self.who_hears_now(answer_id)

    def last_detail(self, answer_id: str, release: str = "") -> dict:
        """What the last test of an answer found, on this release or on any."""
        return json.loads(self.store.one("select detail from results where answer=? and (release=? or ?='') order by id desc", answer_id, release, release)["detail"])
