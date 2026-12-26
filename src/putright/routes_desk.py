"""What the operator can see and decide. Every address here needs the key of the desk.
With --open-desk anybody may look without it. A guest sees no names, gets no file with letters, and can decide nothing."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import re
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, BeforeValidator, Field

from . import lessons, levels
from .by_person import check, doubts, line_that_decides, warning
from .decide import QUIET, TELL, decide
from .decide import turned as as_chosen
from .edited import answer as answer_within
from .edited import moved, signed, turned
from .engine import Release, doubted_by_hand, in_words, read_by_hand, still_taken_back, written_by_hand
from .fact_gate import loose
from .jumps import looked_at
from .letters import by_script
from .outbox import COLUMNS, TO_ANYBODY, for_somebody_else, without_salutation
from .owed import DONE, is_owed, mark, still_owed
from .pace import pause
from .pages import Statement
from .questions import CLOSED, REPLACED, STAYS_AS_IT_IS, WITH_A_PERSON
from .routes_visitor import Typed
from .shared import Number, Shared, Text, nameless, with_jump
from .store import OVERTAKEN, PROGRAM, SCRIPT, how_many, now, told
from .tie import FINE as STANDS
from .twins import for_day
from .watch import NoPage
from .waterfall import waterfall
from .work import (
    ask_again,
    asks_first,
    go_on,
    held_up,
    look_now,
    new_release,
    only_a_yes_is_missing,
    something_is_left,
    start_again,
    to_ask_again,
)


class Version(BaseModel):
    version: str


def a_name(text: object) -> object:
    """Nobody signs as the program."""
    name = " ".join(text.split()) if isinstance(text, str) else text
    return "" if isinstance(name, str) and name.casefold() in (PROGRAM.casefold(), SCRIPT) else name


class Signed(BaseModel):
    """Any decision may say whose it is. The name stays with the repair and in the log, and no customer and no guest reads it."""

    by: Annotated[Text, BeforeValidator(a_name)] = Field(default="", max_length=80)


class Together(Signed):
    repairs: list[int] | None = Field(default=None, max_length=10_000)


class SentBack(Signed):
    note: Typed = Field(min_length=3, max_length=600)


class Declined(Signed):
    reason: Typed = Field(default="", max_length=600)


class ByHand(Signed):
    right: bool
    note: Typed = Field(default="", max_length=600)


class Written(Signed):
    """What a person at the desk writes themselves."""

    text: Typed = Field(min_length=3, max_length=8000)
    anyway: bool = False  # they have read the warning


class Went(Signed):
    """Are the letters of a file sent, or was that a mistake?"""

    sent: bool = True


class Settled(Signed):
    """Is it done, or open again?"""

    done: bool = True


class Hears(Signed):
    """Do the people behind a card get a letter about it?"""

    tell: bool


class GoOn(BaseModel):
    """more: the desk asked whether the agent may work on more answers than it may alone, and this is the yes."""

    more: bool = False


class Shorter(BaseModel):
    accept: list[str] = Field(default_factory=list, max_length=50)  # pages that got much shorter, and a person says that is right


class Approval(Signed):
    message: Text | None = Field(default=None, max_length=40_000)
    letters: int | None = Field(default=None, ge=0)  # how many people get a letter, as it stands on the screen. Another window may have chosen otherwise since


def signed_for_all(by: str) -> str:
    """Who decided, as a guest may read it: the program or the recording script, and no person."""
    return by if by in (PROGRAM, SCRIPT) else ""


def ago(at: str) -> str:
    """How long ago something was decided. No hour is named, because the person may live in another time zone than this computer."""
    minutes = int((datetime.fromisoformat(now()) - (then := datetime.fromisoformat(at))).total_seconds()) // 60
    return "a moment ago" if minutes < 1 else f"{how_many(minutes, 'minute')} ago" if minutes < 60 else f"{how_many(minutes // 60, 'hour')} ago" if minutes < 1440 else f"on {in_words(then.date())}"


def greeting_nobody(found: dict) -> dict:
    """An answer and its letters, for a guest. "Hi Ann Miller," is a name too, and it stands again wherever a letter quotes the old answer."""
    texts = (found["body"], found["original_body"] or "", *(r["message"] for r in found["repairs"]))
    greetings = {text[: len(text) - len(without_salutation(text))].strip() for text in texts} - {""}
    every = json.dumps(found)
    for greeting in sorted((g for g in greetings if not TO_ANYBODY.fullmatch(g)), key=len, reverse=True):
        every = re.sub(re.escape(json.dumps(greeting)[1:-1]) + r"(?: |\\n)*", "", every)
    return json.loads(every)


def for_a_sheet(value: object) -> object:
    """A spreadsheet would run a cell that starts like a formula. A phone number starts like one too, and is left as it is."""
    text = str(value).replace("\0", "")
    return f"'{text}" if text.lstrip()[:1] in tuple("=+-@\uff1d\uff0b\uff0d\uff20") and not re.fullmatch(r"[+\d][\d ()-]{4,30}", text) else value


def routes(here: Shared) -> APIRouter:
    api, store, about, work, recorded = APIRouter(dependencies=[Depends(here.operator)]), here.store, here.about, here.work, here.recorded
    live = [Depends(here.live_run)]

    def learned(kind: str, row: dict, given: str, said: str, by: str) -> None:
        """What the desk decided about a repair, for the next answer like it."""
        lessons.learn(store, kind, row["answer"], store.one("select question from answers where id=?", row["answer"])["question"], given, said, row["id"], by)

    def log(most: int, guest: bool, before: int = 0) -> list[dict]:
        """The newest lines of the log, each with the person and the question it is about. before: only lines older than this one."""
        rows = store.rows("""select e.*, coalesce(a.person, q.person) as person, substr(coalesce(a.question, q.question), 1, 140) as question, a.source from events e left join answers a on a.id=e.answer
          left join questions q on q.id=e.answer where e.id<? or ?=0 order by e.id desc limit ?""", before, before, most)  # fmt: skip
        if guest:  # an error may quote what a provider or a file said, and a bot may know people by a name
            rows = [e | {"by": "", "person": "Somebody" if e["source"] == "file" else e["person"], "text": e["text"].split(":")[0] if e["kind"] == "error" else e["text"]} for e in rows]
        return [{k: v for k, v in told(e).items() if k != "source"} for e in rows]

    def own_answer_goes(row: dict) -> dict:
        """Whether this person would be written to if somebody at the desk answered now, by the contact rules. The desk says it before the button is pressed."""
        if row["source"] == "history":
            return {"action": QUIET, "reason": "This person is from public history, and nothing is posted to GitHub."}
        is_open = True if here.objected_to(row["id"]) else bool(row["thread_open"]) if row["open_known"] else None  # somebody who has just complained is there
        last = store.one("select proof, approval from repairs where answer=? and after_release=? order by round desc", row["id"], store.get("release"))
        proof = json.loads(last["proof"]) if last else {}
        found = decide(status="broken", repaired=True, answered=date.fromisoformat(row["answered"][:10]), today=here.calendar(row["source"], store.get("release"), arriving=False), thread_open=is_open, stays_on_old=bool(row["stays_on_old"]),
                       days=about.days, weighs=proof.get("weighs", ""), owed=is_owed(store, row["id"]))  # fmt: skip
        if last and last["approval"] == "waiting" and (chosen := proof.get("chosen")) and not found.final and found.action != chosen["action"]:
            found = as_chosen(found, chosen["action"])  # what a person chose on the card holds for the answer they write over it
        return {"action": found.action, "reason": found.reason.removesuffix(" The stored answer is corrected, and nobody is messaged.")}

    # Reading

    @api.get("/api/desk")
    def desk(request: Request) -> dict:
        guest, release = not here.holds_key(request), store.get("release")
        doing = work | {"again": list(work["again"]), "checked": dict(work["checked"]), "steps": {k: list(v) for k, v in dict(work["steps"]).items()}, "provider_pause": pause()}  # read first, so the desk is never shown as idle beside answers that look untested
        (repairs, spoken_for), approved = here.one_of_each(here.repairs_shown()), store.outbox(holds=here.newest_says_so)
        read, pending = here.read_together(), here.broken_together()  # one of each is shown, and speaks for the others
        for same in (*read, *pending):
            spoken_for |= {a["id"]: same[0]["id"] for a in same[1:]}
        read, pending = ([same[0] | {"answers": len(same), "people": len({a["person"] for a in same})} for same in groups] for groups in (read, pending))
        itself = held_up(here) if here.next_try else set()  # what the next try takes up. The rest waits for a person, and the desk may not say otherwise
        other_way = {a["id"]: json.loads(a["check_data"]) for a in read}  # so that the list can begin with an answer that does harm
        file = [row for row in approved if row["holds"]]
        events = log(12, guest)
        numbers: dict[str, int] = {}
        repairs = [r | {"who": numbers.setdefault(r["person"], len(numbers))} for r in repairs]  # a guest sees no names, and one person may have several answers
        if guest:
            repairs, read, pending = ([r | {"person": "Somebody"} if r["source"] == "file" else r for r in rows] for rows in (repairs, read, pending))
            repairs = [r | {"decided_by": signed_for_all(r["decided_by"])} for r in repairs]
        return {"package": about.package, "pages": bool(about.pages), "live": about.live and not recorded, "recorded": recorded, "own_copy": getattr(here.app.state, "own_copy", False), "looking_only": guest, "unread": len(here.unreadable), "why_unread": here.why_unread, "unread_by_itself": len(here.unreadable & itself), "can_carry_on": not guest and not recorded and (something_is_left(here) and not only_a_yes_is_missing(here) or bool(to_ask_again(here))), "asks_first": None if guest or recorded else asks_first(here), "next_try": (here.next_try or {}).get("at", ""), "no_key": not recorded and not os.getenv("ADAPTION_API_KEY"), "why_empty": here.why_empty(), "release": release, "releases": list(here.releases), "tested": [r["release"] for r in store.rows("select distinct release from results")], "addresses": here.where_to_read(release), "work": doing, "repairs": repairs,
                "pending": [{k: b[k] for k in ("id", "person", "source", "answered", "verdict", "tested_on", "answers", "people")} | {"question": b["question"][:140], "by_itself": b["id"] in itself} for b in pending],
                "to_read": [{"answer": a["id"], "partly": a["status"] == "fine", "against": bool(other_way[a["id"]].get("against")), "harm": bool(other_way[a["id"]].get("harm"))} | {k: a[k] for k in ("person", "source", "answered", "answers", "people")} | {"question": a["question"][:140]} for a in read],
                "file": len(file), "file_new": sum(row["collected"] is None for row in file), "files": [] if recorded else store.files(), "questions": here.open_questions(guest), "owed": [] if recorded else here.owed(guest), "held_back": len(approved) - len(file),  # approved, but the newest pages say something else
                "learns": bool(about.pages), "cells": [c | {"same_as": spoken_for[c["id"]]} if c["id"] in spoken_for else c for c in store.rows("select id,status,source,answered,json_extract(check_data,'$.by_hand') is null and coalesce(json_array_length(check_data,'$.unchecked'),0) as partly,json_extract(check_data,'$.by_hand') is not null as by_hand, (select case when r.status='taken back' then 'taken' when json_extract(r.proof,'$.still_true') then 'kept' else 'done' end from repairs r where r.answer=answers.id and r.approval='approved' order by r.id desc limit 1) as decided from answers order by answered,rowid")], "events": events}  # fmt: skip

    @api.get("/api/answer/{answer_id}")
    def detail(request: Request, answer_id: str) -> dict:
        found = store.one("select * from answers where id=?", answer_id)
        if not found:
            raise HTTPException(404)
        if not here.holds_key(request) and found["source"] == "file":
            found["person"] = "Somebody"  # a bot may know people by a name or an address
        found["check_data"] = json.loads(found["check_data"])
        found["results"] = store.rows("select release,verdict,detail,at from results where answer=? order by id", answer_id)
        free = store.undoable()
        now_on = {"now_on": found["release"], "mended": found["original_body"] is not None}
        found["own"] = own_answer_goes(found)
        found["repairs"] = [r | {"proof": json.loads(r["proof"]), "steps": json.loads(r["steps"]), "blocked": here.too_late(r | now_on), "undo": r["id"] in free, "flags": levels.flags_of(store, r["id"]).get(r["id"], [])} for r in store.rows("select r.*, d.seen, case when d.send then d.sent end as sent, d.collected, d.unsent, exists (select 1 from before_approval b where b.repair=r.id) as kept from repairs r left join deliveries d on d.repair=r.id where r.answer=? order by r.id", answer_id)]
        if recorded:
            found["repairs"] = [r | {"message": by_script(r["message"])} if r["decided_by"] == SCRIPT else r for r in found["repairs"]]
        if not here.holds_key(request):
            found = greeting_nobody(found)
            found["repairs"] = [r | {"decided_by": signed_for_all(r["decided_by"])} for r in found["repairs"]]
            for holds_lessons in (found["check_data"], *(r["proof"] for r in found["repairs"])):
                if holds_lessons.get("lessons"):
                    holds_lessons["lessons"] = nameless(holds_lessons["lessons"])
        return found

    @api.get("/api/log")
    def older(request: Request, before: Annotated[int, Query(ge=0, le=2**53)] = 0) -> list[dict]:
        return log(50, not here.holds_key(request), before)

    @api.get("/api/log.csv")
    def whole_log(request: Request) -> Response:
        """Everything that happened, oldest first, for whoever has to say later who approved what."""
        text = io.StringIO(newline="")
        rows = csv.DictWriter(text, ("at", "kind", "person", "question", "text", "answer"), extrasaction="ignore")
        rows.writeheader()
        rows.writerows({k: for_a_sheet(v if v is not None else "") for k, v in e.items()} for e in reversed(log(-1, not here.holds_key(request))))
        return Response("\ufeff" + text.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="log.csv"'})

    @api.get("/api/earlier")
    def decided_earlier(request: Request) -> list[dict]:
        """What was decided on versions before the one in use, newest first. The desk itself lists the version in use only."""
        rows = store.rows("""select r.id, r.answer, r.status, r.method, r.approval, r.action, r.decided_by, r.after_release, json_extract(r.proof, '$.still_true') as still_true, a.person, a.source, a.answered, substr(a.question, 1, 140) as question,
          d.seen, case when d.send then d.sent end as sent, d.collected, d.unsent from repairs r join answers a on a.id=r.answer left join deliveries d on d.repair=r.id
          where r.after_release!=? and r.method!='none' and r.approval in ('approved', 'declined') and coalesce(r.same_as, r.id)=r.id order by r.id desc limit 500""", store.get("release"))  # fmt: skip
        return rows if here.holds_key(request) else [r | {"decided_by": signed_for_all(r["decided_by"]), "person": "Somebody" if r["source"] == "file" else r["person"]} for r in rows]

    @api.get("/api/twins/{repair_id}")
    def twins(request: Request, repair_id: Number) -> list[dict]:
        """Everybody whom one card is about, with the day of each answer and whether they get a letter. The words of each letter stand in /api/answer."""
        same = store.twins(repair_id)
        if not same:
            raise HTTPException(404)
        hide = not here.holds_key(request) and same[0]["source"] == "file"
        return [{k: r[k] for k in ("id", "answer", "person", "answered", "action", "action_reason")} | ({"person": "Somebody"} if hide else {}) for r in same[:1000]]

    @api.get("/api/lessons")
    def what_it_learned(request: Request) -> list[dict]:
        """What the desk decided before, newest first, as the agent may read it."""
        return store.rows("select id, at, kind, answer, given, said, by from lessons order by id desc limit 500") if here.holds_key(request) else []

    @api.post("/api/lessons/{lesson_id}/forget")
    def unlearn(lesson_id: Number) -> dict:
        store.write("delete from lessons where id=?", lesson_id)
        return {"ok": True}

    @api.get("/api/question/{question_id}")
    def question(request: Request, question_id: str) -> dict:
        if not (found := store.one("select * from questions where id=?", question_id)):
            raise HTTPException(404)
        found = with_jump(found)
        return (found if here.holds_key(request) else here.for_a_guest(found)) | {"steps": json.loads(found["steps"])}

    @api.get("/api/trace/{answer_id}")
    def trace(answer_id: str) -> list[dict]:
        if not (found := store.one("select json_extract(check_data, '$.read_with') as read_with from answers where id=?", answer_id)):  # the file is long, so it is read only for an answer that is there
            raise HTTPException(404)
        copied = store.one("select first.answer from repairs r join repairs first on first.id=r.same_as where r.answer=? order by r.id desc", answer_id)
        with_it = dict.fromkeys(filter(None, (found["read_with"], copied and copied["answer"])))  # the work was done on the same answer to somebody else
        return sorted([*waterfall(answer_id, here.traces), *(run for other in with_it for run in waterfall(other, here.traces))], key=lambda run: run["began"])

    @api.get("/api/outbox.csv")
    def outbox(confirmed: bool = False, new: bool = False) -> Response:
        """Approved changes that still hold as a file, for the helpdesk that the past answers came from: the same rows as a bot gets. Every file begins with the first one, and collected says which rows were taken along before.
        new: only the rows that nobody has taken along yet.
        Downloading it claims no letter, because an operator may only want to read it. Whoever has sent the letters in it says so with POST /api/file/{id}/sent, and then no bot gets them. /api/desk lists the files."""
        text = io.StringIO(newline="")
        rows = csv.DictWriter(text, COLUMNS)
        rows.writeheader()
        scripts = {r["id"] for r in store.rows("select id from repairs where decided_by=?", SCRIPT)} if recorded else ()
        taken = [row for row in store.hand_out(confirmed=confirmed, holds=here.newest_says_so) if not (new and row["collected"] is not None)]
        if (letters := [row["repair"] for row in taken if row["send"]]) and not recorded:
            store.into_file(letters)
        for row in taken:
            row["message"] = by_script(row["message"]) if row["repair"] in scripts else row["message"]
            rows.writerow({k: for_a_sheet(v) for k, v in row.items()} | {"send": "yes" if row["send"] else "no", "lines": for_a_sheet("\n".join(row["lines"]))})
        return Response("\ufeff" + text.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="corrections.csv"'})

    @api.post("/api/file/{file_id}/sent", dependencies=live)
    def sent_from_file(file_id: Number, body: Went | None = None) -> dict:
        """The operator has sent the letters in a file they downloaded, so no bot sends them again. sent: false if that was a mistake.
        others went out through another channel before, so these people may have got the letter twice."""
        body = body or Went()
        if (done := store.sent_from_file(file_id, body.sent)) is None:
            raise HTTPException(404, "There is no file with this number, or it is too old.")
        numbers, others = done
        if numbers:
            store.event("sent", f"A person says that {how_many(len(numbers), 'letter')} from the file {'is' if len(numbers) == 1 else 'are'} {'sent. No bot gets' if body.sent else 'not sent after all. A bot may send'} {'it' if len(numbers) == 1 else 'them'}{' any more' if body.sent else ''}.", None, body.by)
        return {"letters": len(numbers), "others": others}

    # Starting work

    @api.post("/api/look", dependencies=live)
    async def look_at_the_pages(body: Shorter | None = None) -> dict:
        if not about.live:
            raise HTTPException(400, "service.json does not say where the live pages are.")
        try:
            return await look_now(here, tuple(body.accept) if body else ())
        except NoPage as why:
            raise HTTPException(409, str(why)) from why

    @api.post("/api/release", dependencies=live)
    async def load_release(body: Version) -> dict:
        new_release(here, body.version)
        return {"ok": True}

    @api.post("/api/carry-on", dependencies=live)
    async def carry_on_now(body: GoOn | None = None) -> dict:
        """Take up repairs that stopped, for example because the model provider was down. Questions that were left open for that reason are asked again, whatever else is running.
        Only with more: true does the agent go on after it has worked on as many answers as it may alone, and then on as many again."""
        if not go_on(here, more=bool(body and body.more)):
            raise HTTPException(409, "The agent has worked on as many answers as it may without asking. Load the desk again. It asks there whether to go on." if asks_first(here) else "There is nothing to carry on with, or work is already running.")
        return {"ok": True}

    # Deciding

    def not_while_testing() -> None:
        if work["running"].startswith("Re-testing"):  # whatever is decided now would be about the old version only
            raise HTTPException(409, "The answers are being tested on a newer version. Decide when that is done.")

    def not_sent_back(repair_id: Number) -> list[dict]:
        """The repair and its twins, about which one decision is made."""
        if not (same := store.twins(repair_id)):
            raise HTTPException(404, "There is no repair with this number.")
        if any(r["answer"] in work["again"] for r in same):
            raise HTTPException(409, "The agent is still working on your note for this one.")
        not_while_testing()
        return same

    def decided_already(found: dict, instead: str) -> JSONResponse:
        """Two windows, or two people. Whoever comes second reads what was decided and when, and that their own click did nothing. instead: the sentence on that."""
        (when, by), what = store.decided(found["id"]), found["approval"]
        verb = "closed" if found["method"] == "none" else what
        said = f"{here.too_late(found)} The answer was tested again." if what == OVERTAKEN else f"{by[:1].upper() + by[1:] or 'Somebody'} {verb} this {ago(when) if when else 'already'}{instead}"
        return JSONResponse({"detail": said, "decided": what, "at": when, "by": by}, 409)

    @api.post("/api/approve/{repair_id}", response_model=None)
    def approve(repair_id: Number, body: Approval) -> dict | JSONResponse:
        """One click is about this repair and its twins. A changed wording goes to all of them, each with their own day."""
        same = not_sent_back(repair_id)
        undo_first, other_words = ", so nothing goes out. If that was a mistake, undo it first.", ", with other words than those on your screen. The approved words stay."
        if same[0]["approval"] == "approved":  # the same button pressed twice is no second decision
            mine, edited = (body.message or "").replace("\r\n", "\n"), json.loads(same[0]["proof"]).get("edited")
            return {"approval": "approved", "answers": len(same)} if (not edited if body.message is None else same[0]["message"] in (mine, signed(mine))) else decided_already(same[0], other_words)
        if same[0]["approval"] != "waiting":
            return decided_already(same[0], undo_first)
        if recorded and len(body.message or "") > 6000:
            raise HTTPException(400, "Please keep it under 6,000 letters.")
        found = same[0]
        if why := here.too_late(found):
            raise HTTPException(400, f"{why} So it can only be declined.")
        if body.message and about.pages and not recorded and (lines := json.loads(found["proof"]).get("lines")):
            # Words can be wrong without a new figure: another plan, another day. So the gate reads them too, and says only what it did not say before the change.
            asked, names = store.one("select question from answers where id=?", found["answer"])["question"], here.lab(found["after_release"]).names
            wrong = [loose(answer_within(text), [str(Statement(x["page"], x["under"], x["text"])) for x in lines], asked, names) for text in (found["message"], body.message.replace("\r\n", "\n"))]
            if new := [w for w in wrong[1] if w not in wrong[0]]:
                raise HTTPException(400, f"The check says about your wording: {'. '.join(new)}.")
        if body.letters is not None and body.letters != (n := len({r["person"] for r in same if r["action"] == TELL and r["source"] != "history"})):
            raise HTTPException(409, f"Who hears of this has changed since you opened the card. {f'{how_many(n, "letter")} would go' if n else 'No letter would go'} out now, so nothing was approved. Load the card again.")
        changed = body.message is not None and body.message.replace("\r\n", "\n") != found["message"].replace("\r\n", "\n")
        if changed and about.pages and (why := moved(found["message"], text := body.message.replace("\r\n", "\n")) or turned(found["message"], text, here.lab(found["after_release"]).names)):
            raise HTTPException(400, why)  # a few words can turn a sentence round without giving the gate anything to object to
        words = {r["id"]: body.message if r["person"] == found["person"] else for_somebody_else(body.message) for r in same} if changed else {}
        letters = [(r["id"], for_day(words[r["id"]], found["message"], found["answered"], r["answered"]) if changed else None) for r in same if not here.too_late(r)]
        try:
            done = store.approve_all(letters or [(repair_id, body.message)], body.by)[0]
        except (KeyError, ValueError) as error:
            if (by_now := here.one_repair(repair_id)) and by_now["approval"] != "waiting":  # in this very moment
                return decided_already(by_now, other_words if by_now["approval"] == "approved" else undo_first)
            raise HTTPException(400, str(error)) from error
        if changed and about.pages:
            took_out, put_in = lessons.what_changed(lessons.bare_answer(found["message"]), lessons.bare_answer(body.message, found["answered"]))
            learned(lessons.REWORDED, found, took_out, put_in, body.by)
        return {"approval": done["approval"], "answers": len(letters)}

    @api.post("/api/who/{repair_id}", dependencies=live)
    def who(repair_id: Number, body: Hears) -> dict:
        """Before the approval: tell them anyway, or correct it without a letter. It holds for the repair and its twins, and undo goes back to what the contact rules say."""
        same = not_sent_back(repair_id)
        if same[0]["approval"] != "waiting" or same[0]["status"] not in ("repaired", "taken back") or here.too_late(same[0]):
            raise HTTPException(409, "This card is not waiting for a decision, so nobody can choose any more who hears of it.")
        if same[0]["source"] == "history":
            raise HTTPException(409, "These answers were given in public, long ago. Putright writes to nobody about them.")
        try:
            here.choose_who_hears(same, TELL if body.tell else QUIET, body.by)
        except ValueError as why:
            raise HTTPException(409, str(why)) from why
        now_so = store.twins(repair_id)
        one = next((r for r in now_so if "chosen" in json.loads(r["proof"])), now_so[0])  # the rules may have said the same about the first of them, and then its reason names no choice
        return {"action": one["action"], "action_reason": one["action_reason"], "answers": len(now_so), "letters": len({r["person"] for r in now_so if r["action"] == TELL})}

    @api.post("/api/approve-quiet")
    def approve_quiet(body: Together | None = None) -> dict:
        """Approve in one go the corrections that message nobody and have nothing a person should look at first. Everything else is decided one at a time.
        repairs: the cards that the person has seen. One that has come since waits for the next time."""
        not_while_testing()
        done, seen = 0, body.repairs if body else None
        for card in [c for c in here.one_of_each(here.repairs_shown())[0] if c["together"] and (seen is None or c["id"] in seen)]:
            same = store.twins(card["id"])
            if not any(r["answer"] in work["again"] or here.too_late(r) for r in same):  # asked one by one, because each approval may overtake another
                with contextlib.suppress(ValueError):  # somebody declined it in this very moment. The others go on
                    store.approve_all([(r["id"], None) for r in same], body.by if body else "")
                    done += len(same)
        return {"approved": done}

    @api.post("/api/again/{repair_id}", dependencies=live)
    async def again(repair_id: Number, body: SentBack) -> dict:
        """The operator says what is wrong with a repair, and the agent tries once more through the same gate."""
        if not (found := here.waiting_repair(repair_id)):
            raise HTTPException(409, "This repair is not open for another try.")
        if found["method"] == "person":
            raise HTTPException(409, "You wrote this one yourself. Write it anew, or decline it.")
        if any(r["answer"] in work["again"] or r["answer"] in here.reporting for r in store.twins(repair_id)):
            raise HTTPException(409, "The agent is already working on this one.")
        if work["running"].startswith("Re-testing"):
            raise HTTPException(409, "The answers are being tested on a newer version. Look at this one again when that is done.")
        learned(lessons.SENT_BACK, found, lessons.bare_answer(found["message"]), body.note, body.by)
        store.put(f"again {repair_id}", body.note)  # so a restart does not lose it
        store.event("sent back", f"The operator sent a repair back: {body.note}", found["answer"], body.by)
        start_again(here, found, body.note)
        return {"ok": True}

    @api.post("/api/by-hand/{answer_id}")
    async def by_hand(answer_id: str, body: ByHand) -> dict:
        """The operator read an answer that no line of the pages settles, or only in part, and says whether it is right. That holds for everybody who got the same answer."""
        same, version = next((same for same in here.read_together() if any(a["id"] == answer_id for a in same)), []), store.get("release")
        if not same:
            raise HTTPException(409, "This answer is not waiting for you to read it.")
        if work["running"].startswith("Re-testing"):
            raise HTTPException(409, "The answers are being tested on a newer version. Read it again when that is done.")
        if body.right:
            kept = {row["id"]: json.dumps({"status": row["status"], "check": json.loads(row["check_data"])}) for row in same}
            read_by_hand(store, [row | {"check_data": json.dumps({"standing": STANDS} | json.loads(row["check_data"]))} for row in same], version, body.by)  # an answer of our own keeps no standing: it was given from the page
            for answer, was in kept.items():
                store.write("update answers set check_data=json_set(check_data, '$.before_by_hand', json(?)) where id=?", was, answer)
            return {"ok": True, "answers": len(same)}
        here.live_run()
        if len(body.note) < 3:
            raise HTTPException(422, "Write what is wrong with it, so the agent knows what to look for.")
        repair = doubted_by_hand(store, same, version, body.note, body.by)
        learned(lessons.CALLED_WRONG, {"id": repair, "answer": answer_id}, lessons.bare_answer(same[0]["body"]), body.note, body.by)
        store.put(f"again {repair}", body.note)  # so a restart does not lose it
        start_again(here, here.waiting_repair(repair), body.note)
        return {"ok": True, "answers": len(same)}

    @api.post("/api/by-hand/{answer_id}/undo")
    def not_read(answer_id: str, body: Signed | None = None) -> dict:
        """"It is right" was pressed by mistake. Possible until the answers were tested on a newer version."""
        version = store.get("release")
        said = store.one("select json_extract(check_data, '$.before_by_hand') as was, check_data from answers where id=? and json_extract(check_data, '$.by_hand')=?", answer_id, version)
        if work["running"].startswith("Re-testing") or not said or not said["was"] or here.decision(answer_id):
            raise HTTPException(409, "This can no longer be undone.")
        same = [a for a in store.rows("select id, check_data from answers where json_extract(check_data, '$.by_hand')=? and json_extract(check_data, '$.before_by_hand') is not null and (body, question)=(select body, question from answers where id=?)", version, answer_id)]
        for a in same:
            was = json.loads(a["check_data"])["before_by_hand"]
            store.write("update answers set status=?, check_data=? where id=?", was["status"], json.dumps(was["check"]), a["id"])
            store.write("delete from results where id=(select max(id) from results where answer=? and release=? and verdict='fine')", a["id"], version)
        store.event("undone", "A person took this decision back.", answer_id, body.by if body else "")
        return {"ok": True, "answers": len(same)}

    def against(text: str, question: str, version: str, answer: str | None = None) -> list[str]:
        """What stands against a text that a person wrote. answer: the one it is about, because the line that decided that one goes before every other line."""
        decides = line_that_decides(store, answer, question, here.lab(version)) if answer and not here.roots else []
        return doubts(without_salutation(text), question, here.lab(version), here.roots, decides)  # the name of the customer is on no page

    def look_again(*about: str) -> JSONResponse | None:
        """They may send it all the same."""
        found = against(*about)
        return JSONResponse({"detail": warning(found), "warnings": found}, 409) if found else None

    @api.post("/api/write/{answer_id}", response_model=None)
    def write(answer_id: str, body: Written) -> dict | JSONResponse:
        """The operator gives the right answer themselves, for anything that is open about an answer. Writing it is the decision, so nothing waits after it. It can be undone like any other approval.
        Everybody whom the card is about gets it. If a customer had objected, only that one."""
        row, version, order = store.one("select * from answers where id=?", answer_id), store.get("release"), list(here.releases)
        if not row:
            raise HTTPException(404)
        waits = store.one("select id, after_release from repairs where answer=? and approval='waiting' order by id desc", answer_id)
        alike = [r["answer"] for r in store.twins(waits["id"])] if waits else next(([a["id"] for a in same] for same in (*here.read_together(), *here.broken_together()) if any(a["id"] == answer_id for a in same)), [])
        alike = alike or next(([r["answer"] for r in same] for same in still_owed(store) if any(r["answer"] == answer_id for r in same)), [])  # it was taken back, and nobody has given them a better one
        if not (alike or here.objected_to(answer_id)):
            raise HTTPException(409, "Nothing is open about this answer.")
        same = [row, *(store.one("select * from answers where id=?", i) for i in alike if i != answer_id)]
        if any(a["id"] in some for a in same for some in (work["again"], here.reporting, work["steps"])):
            raise HTTPException(409, "The agent is working on this one. Write your answer when it is done.")
        not_while_testing()
        if waits and order.index(version) < (order.index(waits["after_release"]) if waits["after_release"] in order else -1):
            version = waits["after_release"]  # this person reported a break on a release that the desk has not loaded
        if not body.anyway and (stop := look_again(body.text, row["question"], version, answer_id)):
            return stop
        if here.objected_to(answer_id):
            store.write("update answers set thread_open=1, open_known=1 where id=?", answer_id)  # somebody who has just complained is there, however long ago they asked
        found, repairs = against(body.text, row["question"], version, answer_id) if body.anyway else [], []
        for a in same:
            when = Release(here.lab(a["release"]), here.lab(version), here.releases[version], here.calendar(a["source"], version, arriving=False))
            repairs.append(written_by_hand(store, a, body.text, when, here.roots, found, same_as=repairs[0] if repairs else None))
            here.mind_who_stays(a["id"])
        store.approve_all([(r, None) for r in repairs], body.by)
        for r in repairs:
            store.settles(r)
        learned(lessons.WRITTEN, {"id": repairs[0], "answer": answer_id}, "", body.text, body.by)
        store.event("written", "A person wrote the answer themselves.", answer_id, body.by)
        return {"ok": True, "repair": repairs[0], "answers": len(same), "action": store.one("select action from repairs where id=?", repairs[0])["action"]}

    @api.post("/api/owed/{repair_id}/done")
    def nothing_more_to_do(repair_id: Number, body: Settled | None = None) -> dict:
        """An answer was taken back, and the customer was told that there is no better one. The operator says that nothing more is to do about it, for example because they called them. done: false opens it again."""
        body, same = body or Settled(), [r for r in store.twins(repair_id) if r["status"] == "taken back" and r["approval"] == "approved"]
        if not any(r["action"] == TELL for r in same) or same[0]["source"] == "history":
            raise HTTPException(409, "Nobody waits for a better answer here.")
        if any((DONE in json.loads(r["proof"])) != body.done for r in same):
            mark(store, same, body.done, body.by)
        return {"ok": True, "done": body.done, "answers": len(same)}

    @api.post("/api/reply/{question_id}", response_model=None)
    def reply(question_id: str, body: Written) -> dict | JSONResponse:
        """The operator answers a question that the program left open. The visitor reads it on their page, and that a person wrote it."""
        found, version = store.one("select * from questions where id=?", question_id), store.get("release")
        if not found or found["state"] != "open":
            raise HTTPException(409, "This question is not waiting for an answer.")
        if not body.anyway and (stop := look_again(body.text, found["question"], version, found["answer"])):
            return stop
        if found["kind"] == "objection":  # a few words to one customer about a correction. To change the answer, the operator writes a new one
            store.write("update questions set state='replied', reply=?, replied=?, said='' where id=? and state='open'", body.text, now(), question_id)
            store.event("replied", "A person replied to an objection.", found["answer"], body.by)
            return {"ok": True}
        not_while_testing()
        if not store.reply(question_id, body.text, *check(body.text, version, here.roots), version, body.by):
            raise HTTPException(409, "This question is not waiting for an answer.")
        lessons.learn(store, lessons.WRITTEN, question_id, found["question"], "", body.text, by=body.by)
        return {"ok": True}

    @api.post("/api/page-right/{question_id}", dependencies=live)
    async def page_right(question_id: str, body: Signed | None = None) -> dict:
        """A figure on the page had changed by a lot, and the operator looked: the page is right. From now on first answers may stand on that line, and whoever waited for this gets an answer."""
        found = store.one("select * from questions where id=? and state='open' and why='jumped'", question_id)
        if not found:
            raise HTTPException(409, "This question does not wait for somebody to look at the page.")
        leap = json.loads(found["jump"])
        looked_at(store, leap["line"])
        store.event("read", f"A person looked at the page and says that it is right: it was {leap['from']}, and it is {leap['to']} now.", question_id, body.by if body else "")
        return {"ok": True, "asked": ask_again(here)}

    @api.post("/api/close/{question_id}")
    def close(question_id: str, body: Signed | None = None) -> dict:
        """The operator has read it and leaves it without an answer. The visitor is told so."""
        if not (found := store.one("select * from questions where id=? and state='open'", question_id)):
            raise HTTPException(409, "This is not open any more.")
        replaced = found["kind"] == "objection" and store.replaced(found["repair"])
        said = (REPLACED if replaced else STAYS_AS_IT_IS) if found["kind"] == "objection" else found["said"].replace(WITH_A_PERSON, CLOSED)
        store.write("update questions set state='closed', said=? where id=? and state='open'", said, question_id)
        store.event("closed", f"A person read an objection, and {'nothing was left to change, because the correction had been replaced' if replaced else 'the correction stays'}." if found["kind"] == "objection" else "A person closed a question without an answer.", found["answer"], body.by if body else "")
        return {"ok": True}

    @api.post("/api/undo/{repair_id}")
    async def undo(repair_id: Number, body: Signed | None = None) -> dict:
        """Declined or approved by mistake. An approval can be undone until the message was taken along.
        For a visitor of our own page only a confirmation can, because a correction can be read there at once."""
        same = store.twins(repair_id)
        if same and (work["running"].startswith("Re-testing") or any(r["answer"] in work["again"] or r["answer"] in here.reporting for r in same)):
            raise HTTPException(409, "This answer is being tested right now. Try again when that is done.")
        if same and same[0]["approval"] == "waiting" and any("chosen" in json.loads(r["proof"]) for r in same):
            with contextlib.suppress(ValueError):  # somebody approved it in this very moment
                if n := len(here.choose_who_hears(same, "", body.by if body else "")):
                    return {"approval": "waiting", "answers": n}
        free = [r for r in same if not here.decision(r["answer"])]
        if free and free[0]["approval"] == "approved" and (n := store.take_back(*(r["id"] for r in free), by=body.by if body else "")):
            lessons.forget(store, [r["id"] for r in free])
            return {"approval": "waiting", "answers": n}
        n = sum(store.wait_again(r["id"]) for r in free if r["approval"] == "declined" and not here.too_late(r | {"approval": "waiting"}))
        if not n:
            raise HTTPException(409, "This can no longer be undone.")
        lessons.forget(store, [r["id"] for r in free])
        for r in free:  # they may have ticked or cleared the box since, or closed the conversation
            here.mind_who_stays(r["answer"])
        return {"approval": "waiting", "answers": n}

    @api.post("/api/decline/{repair_id}", response_model=None)
    def decline(repair_id: Number, body: Declined | None = None) -> dict | JSONResponse:
        """reason: why, in a few words. The agent reads it before it answers something alike."""
        same, reason, by = not_sent_back(repair_id), body.reason if body else "", body.by if body else ""
        n = store.decline(*(r["id"] for r in same), by=by)
        if not n:
            found = here.one_repair(repair_id)
            if found["approval"] != "declined":
                return decided_already(found, ", so it was not declined. If the approval was a mistake, the card shows whether it can still be undone.")
            if reason and reason not in [json.loads(r["proof"]).get("declined_because") for r in same]:  # it is kept with one of the twins
                return decided_already(found, ", and your reason was not kept.")
            return {"ok": True, "answers": 0}  # the same button pressed twice
        if reason:
            store.write("update repairs set proof=json_set(proof, '$.declined_because', ?) where id=?", reason, repair_id)
            learned(lessons.DECLINED, same[0], lessons.bare_answer(same[0]["message"]), reason, by)
        if same[0]["method"] != "none":
            store.event("decided", f"A person declined a repair{f': {reason}' if reason else '.'}", same[0]["answer"], by)
        for r in same if about.pages else []:  # it may have been about other pages than those in use, which still say what the answer says
            store.write("update answers set status='fine' where id=? and status='broken' and (select verdict from results where answer=answers.id and release=? order by id desc limit 1)='fine'", r["answer"], store.get("release"))
            still_taken_back(store, r["answer"], r["after_release"])  # it was a better answer for somebody who is owed one
        for r in same:
            if r["source"] == "file":
                here.who_hears_now(r["answer"])  # another letter to this person may have waited behind this one
        return {"ok": True, "answers": n}

    return api
