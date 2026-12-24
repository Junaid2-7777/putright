"""What the operator can see and decide. Every address here needs the key of the desk."""
from __future__ import annotations

import csv
import io
import json
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .by_person import check, doubts, warning
from .edited import answer as answer_within
from .engine import Release, doubted_by_hand, read_by_hand, written_by_hand
from .fact_gate import loose
from .outbox import COLUMNS
from .pages import Statement
from .questions import CLOSED, STAYS_AS_IT_IS, WITH_A_PERSON
from .shared import Shared, Text
from .store import OVERTAKEN, now
from .tie import FINE as STANDS
from .watch import NoPage
from .waterfall import waterfall
from .work import ask_again, carry_on, look_now, new_release, read_new_ones, start_again


class Version(BaseModel):
    version: str


class SentBack(BaseModel):
    note: Text = Field(min_length=3, max_length=600)


class ByHand(BaseModel):
    right: bool
    note: Text = Field(default="", max_length=600)


class Written(BaseModel):
    """What a person at the desk writes themselves."""

    text: Text = Field(min_length=3, max_length=8000)
    anyway: bool = False  # they have read the warning


class Shorter(BaseModel):
    accept: list[str] = Field(default_factory=list, max_length=50)  # pages that got much shorter, and a person says that is right


class Approval(BaseModel):
    message: Text | None = Field(default=None, max_length=40_000)


def for_a_sheet(value: object) -> object:
    """A spreadsheet would run a cell that starts like a formula. A phone number starts like one too, and is left as it is."""
    text = str(value).replace("\0", "")
    return f"'{text}" if text.lstrip()[:1] in tuple("=+-@\uff1d\uff0b\uff0d\uff20") and not re.fullmatch(r"[+\d][\d ()-]{4,30}", text) else value


def routes(here: Shared) -> APIRouter:
    api, store, about, work, recorded = APIRouter(dependencies=[Depends(here.operator)]), here.store, here.about, here.work, here.recorded
    live = [Depends(here.live_run)]

    # Reading

    @api.get("/api/desk")
    def desk(request: Request) -> dict:
        guest, release = not here.holds_key(request), store.get("release")
        doing = work | {"checked": dict(work["checked"]), "steps": {k: list(v) for k, v in dict(work["steps"]).items()}}  # read first, so the desk is never shown as idle beside answers that look untested
        repairs, read, pending, approved = here.repairs_shown(), here.to_read(), here.unfinished(), store.outbox(holds=here.newest_says_so)
        file = [row for row in approved if row["holds"]]
        events = store.rows("select * from events order by id desc limit 12")
        numbers: dict[str, int] = {}
        repairs = [r | {"who": numbers.setdefault(r["person"], len(numbers))} for r in repairs]  # a guest sees no names, and one person may have several answers
        if guest:  # an error may quote what a provider or a file said
            events = [e | {"text": e["text"].split(":")[0]} if e["kind"] == "error" else e for e in events]
            repairs, read, pending = ([r | {"person": "Somebody"} if r["source"] == "file" else r for r in rows] for rows in (repairs, read, pending))
        return {"package": about.package, "pages": bool(about.pages), "live": about.live and not recorded, "recorded": recorded, "own_copy": getattr(here.app.state, "own_copy", False), "looking_only": guest, "unread": len(here.unreadable), "no_key": bool(here.unreadable) and not os.getenv("ADAPTION_API_KEY"), "release": release, "releases": list(here.releases), "addresses": here.where_to_read(release), "work": doing, "repairs": repairs,
                "pending": [{k: b[k] for k in ("id", "person", "source", "answered", "verdict", "tested_on")} | {"question": b["question"][:140]} for b in pending],
                "to_read": [{"answer": a["id"], "partly": a["status"] == "fine"} | {k: a[k] for k in ("person", "source", "answered")} | {"question": a["question"][:140]} for a in read],
                "file": len(file), "file_new": sum(row["collected"] is None for row in file), "questions": here.open_questions(guest), "held_back": len(approved) - len(file),  # approved, but the newest pages say something else
                "cells": store.rows("select id,status,source,answered,json_extract(check_data,'$.by_hand') is null and coalesce(json_array_length(check_data,'$.unchecked'),0) as partly,json_extract(check_data,'$.by_hand') is not null as by_hand, (select case when r.status='taken back' then 'taken' when json_extract(r.proof,'$.still_true') then 'kept' else 'done' end from repairs r where r.answer=answers.id and r.approval='approved' order by r.id desc limit 1) as decided from answers order by answered,rowid"), "events": events}  # fmt: skip

    @api.get("/api/answer/{answer_id}")
    def detail(request: Request, answer_id: str) -> dict:
        found = store.one("select * from answers where id=?", answer_id)
        if not found:
            raise HTTPException(404)
        if not here.holds_key(request) and found["source"] == "file":
            found["person"] = "Somebody"  # a bot may know people by a name or an address
        found["check_data"] = json.loads(found["check_data"])
        found["results"] = store.rows("select release,verdict,detail,at from results where answer=? order by id", answer_id)
        now_on = {"now_on": found["release"], "mended": found["original_body"] is not None}
        found["repairs"] = [r | {"proof": json.loads(r["proof"]), "steps": json.loads(r["steps"]), "blocked": here.too_late(r | now_on)} for r in store.rows("select r.*, d.seen, case when d.send then d.sent end as sent, d.collected, exists (select 1 from before_approval b where b.repair=r.id) as kept from repairs r left join deliveries d on d.repair=r.id where r.answer=? order by r.id", answer_id)]
        return found

    @api.get("/api/question/{question_id}")
    def question(question_id: str) -> dict:
        if not (found := store.one("select * from questions where id=?", question_id)):
            raise HTTPException(404)
        return found | {"steps": json.loads(found["steps"])}

    @api.get("/api/trace/{answer_id}")
    def trace(answer_id: str) -> list[dict]:
        if not store.one("select 1 from answers where id=?", answer_id):  # the file is long, so it is read only for an answer that is there
            raise HTTPException(404)
        return waterfall(answer_id, here.traces)

    @api.get("/api/outbox.csv")
    def outbox(confirmed: bool = False) -> Response:
        """Approved changes that still hold as a file, for the helpdesk that the past answers came from: the same rows as a bot gets. Every file begins with the first one, and collected says which rows were taken along before."""
        text = io.StringIO(newline="")
        rows = csv.DictWriter(text, COLUMNS)
        rows.writeheader()
        for row in store.hand_out(confirmed=confirmed, holds=here.newest_says_so):
            rows.writerow({k: for_a_sheet(v) for k, v in row.items()} | {"send": "yes" if row["send"] else "no", "lines": for_a_sheet("\n".join(row["lines"]))})
        return Response("\ufeff" + text.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="corrections.csv"'})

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
    async def carry_on_now() -> dict:
        """Take up repairs that stopped, for example because the model provider was down. Questions that were left open for that reason are asked again, whatever else is running."""
        asked = ask_again(here)
        if work["running"] or work["again"] or here.reporting or not (here.unfinished() or here.unreadable or store.get("retesting")):
            if asked:
                return {"ok": True}
            raise HTTPException(409, "There is nothing to carry on with, or work is already running.")
        here.unreadable.clear()
        carry_on(here)
        read_new_ones(here)
        return {"ok": True}

    # Deciding

    def not_while_testing() -> None:
        if work["running"].startswith("Re-testing"):  # whatever is decided now would be about the old version only
            raise HTTPException(409, "The answers are being tested on a newer version. Decide when that is done.")

    def not_sent_back(repair_id: int) -> None:
        if (found := store.one("select answer from repairs where id=?", repair_id)) and found["answer"] in work["again"]:
            raise HTTPException(409, "The agent is still working on your note for this one.")
        not_while_testing()

    @api.post("/api/approve/{repair_id}")
    def approve(repair_id: int, body: Approval) -> dict:
        not_sent_back(repair_id)
        if recorded and len(body.message or "") > 6000:
            raise HTTPException(400, "Please keep it under 6,000 letters.")
        if (found := here.one_repair(repair_id)) and found["approval"] == OVERTAKEN:
            raise HTTPException(409, f"{here.too_late(found)} The answer was tested again.")
        if found and (why := here.too_late(found)):
            raise HTTPException(400, f"{why} So it can only be declined.")
        if body.message and found and about.pages and not recorded and (lines := json.loads(found["proof"]).get("lines")):
            # Words can be wrong without a new figure: another plan, another day. So the gate reads them too, and says only what it did not say before the change.
            asked, names = store.one("select question from answers where id=?", found["answer"])["question"], here.lab(found["after_release"]).names
            wrong = [loose(answer_within(text), [str(Statement(x["page"], x["under"], x["text"])) for x in lines], asked, names) for text in (found["message"], body.message.replace("\r\n", "\n"))]
            if new := [w for w in wrong[1] if w not in wrong[0]]:
                raise HTTPException(400, f"The check says about your wording: {'. '.join(new)}.")
        try:
            return {"approval": store.approve(repair_id, body.message)["approval"]}
        except (KeyError, ValueError) as error:
            raise HTTPException(400, str(error)) from error

    @api.post("/api/approve-quiet")
    def approve_quiet() -> dict:
        """Approve in one go the corrections that message nobody and used no AI. Everything else is decided one at a time."""
        not_while_testing()
        ready, done = [r for r in store.rows("select id, answer from repairs where approval='waiting' and status='repaired' and method='lookup' and action='correct quietly'") if r["answer"] not in work["again"]], 0
        for row in ready:
            if not here.too_late(here.one_repair(row["id"])):  # asked one by one, because each approval may overtake another
                store.approve(row["id"])
                done += 1
        return {"approved": done}

    @api.post("/api/again/{repair_id}", dependencies=live)
    async def again(repair_id: int, body: SentBack) -> dict:
        """The operator says what is wrong with a repair, and the agent tries once more through the same gate."""
        if not (found := here.waiting_repair(repair_id)):
            raise HTTPException(409, "This repair is not open for another try.")
        if found["method"] == "person":
            raise HTTPException(409, "You wrote this one yourself. Write it anew, or decline it.")
        if found["answer"] in work["again"] or found["answer"] in here.reporting:
            raise HTTPException(409, "The agent is already working on this one.")
        if work["running"].startswith("Re-testing"):
            raise HTTPException(409, "The answers are being tested on a newer version. Look at this one again when that is done.")
        store.put(f"again {repair_id}", body.note)  # so a restart does not lose it
        store.event("sent back", f"The operator sent a repair back: {body.note}", found["answer"])
        start_again(here, found, body.note)
        return {"ok": True}

    @api.post("/api/by-hand/{answer_id}")
    async def by_hand(answer_id: str, body: ByHand) -> dict:
        """The operator read an answer that no line of the pages settles, or only in part, and says whether it is right."""
        row, version = next((a for a in here.to_read() if a["id"] == answer_id), None), store.get("release")
        if not row:
            raise HTTPException(409, "This answer is not waiting for you to read it.")
        if work["running"].startswith("Re-testing"):
            raise HTTPException(409, "The answers are being tested on a newer version. Read it again when that is done.")
        if body.right:
            read_by_hand(store, row | {"check_data": json.dumps({"standing": STANDS} | json.loads(row["check_data"]))}, version)  # an answer of our own keeps no standing: it was given from the page
            return {"ok": True}
        here.live_run()
        if len(body.note) < 3:
            raise HTTPException(422, "Write what is wrong with it, so the agent knows what to look for.")
        repair = doubted_by_hand(store, row, version, body.note)
        store.put(f"again {repair}", body.note)  # so a restart does not lose it
        start_again(here, here.waiting_repair(repair), body.note)
        return {"ok": True}

    def look_again(text: str, question: str, version: str) -> JSONResponse | None:
        """What stands against a text that a person wrote. They may send it all the same."""
        found = doubts(text, question, here.lab(version), here.roots)
        return JSONResponse({"detail": warning(found), "warnings": found}, 409) if found else None

    @api.post("/api/write/{answer_id}", response_model=None)
    def write(answer_id: str, body: Written) -> dict | JSONResponse:
        """The operator gives the right answer themselves, for anything that is open about an answer. Writing it is the decision, so nothing waits after it. It can be undone like any other approval."""
        row, version, order = store.one("select * from answers where id=?", answer_id), store.get("release"), list(here.releases)
        if not row:
            raise HTTPException(404)
        waits = store.one("select id, after_release from repairs where answer=? and approval='waiting' order by id desc", answer_id)
        if not (waits or any(a["id"] == answer_id for a in [*here.to_read(), *here.unfinished()]) or here.objected_to(answer_id)):
            raise HTTPException(409, "Nothing is open about this answer.")
        if answer_id in work["again"] or answer_id in here.reporting or answer_id in work["steps"]:
            raise HTTPException(409, "The agent is working on this one. Write your answer when it is done.")
        not_while_testing()
        if waits and order.index(version) < (order.index(waits["after_release"]) if waits["after_release"] in order else -1):
            version = waits["after_release"]  # this person reported a break on a release that the desk has not loaded
        if not body.anyway and (stop := look_again(body.text, row["question"], version)):
            return stop
        if here.objected_to(answer_id):
            store.write("update answers set thread_open=1, open_known=1 where id=?", answer_id)  # somebody who has just complained is there, however long ago they asked
        found = doubts(body.text, row["question"], here.lab(version), here.roots) if body.anyway else []
        when = Release(here.lab(row["release"]), here.lab(version), here.releases[version], here.calendar(row["source"], version, arriving=False))
        repair = written_by_hand(store, row, body.text, when, here.roots, found)
        here.mind_who_stays(answer_id)
        store.approve(repair)
        store.write("update repairs set approval=? where answer=? and approval='waiting' and method='none'", OVERTAKEN, answer_id)  # what a person had reported about an earlier version is settled by this
        store.write("update questions set state='corrected', replied=?, said='' where kind='objection' and answer=? and state='open'", now(), answer_id)
        store.event("written", "A person wrote the answer themselves.", answer_id)
        return {"ok": True, "repair": repair, "action": store.one("select action from repairs where id=?", repair)["action"]}

    @api.post("/api/reply/{question_id}", response_model=None)
    def reply(question_id: str, body: Written) -> dict | JSONResponse:
        """The operator answers a question that the program left open. The visitor reads it on their page, and that a person wrote it."""
        found, version = store.one("select * from questions where id=?", question_id), store.get("release")
        if not found or found["state"] != "open":
            raise HTTPException(409, "This question is not waiting for an answer.")
        if found["kind"] == "objection":  # a few words to one customer about a correction. To change the answer, the operator writes a new one
            store.write("update questions set state='replied', reply=?, replied=?, said='' where id=? and state='open'", body.text.strip(), now(), question_id)
            store.event("replied", "A person replied to an objection.", found["answer"])
            return {"ok": True}
        not_while_testing()
        if not body.anyway and (stop := look_again(body.text, found["question"], version)):
            return stop
        if not store.reply(question_id, body.text.strip(), *check(body.text, version, here.roots), version):
            raise HTTPException(409, "This question is not waiting for an answer.")
        return {"ok": True}

    @api.post("/api/close/{question_id}")
    def close(question_id: str) -> dict:
        """The operator has read it and leaves it without an answer. The visitor is told so."""
        if not (found := store.one("select * from questions where id=? and state='open'", question_id)):
            raise HTTPException(409, "This is not open any more.")
        store.write("update questions set state='closed', said=? where id=? and state='open'", STAYS_AS_IT_IS if found["kind"] == "objection" else found["said"].replace(WITH_A_PERSON, CLOSED), question_id)
        store.event("closed", "A person read an objection, and the correction stays." if found["kind"] == "objection" else "A person closed a question without an answer.", found["answer"])
        return {"ok": True}

    @api.post("/api/undo/{repair_id}")
    async def undo(repair_id: int) -> dict:
        """Declined or approved by mistake. An approval can be undone until the message was taken along. One for a visitor of our own page is final, because it can be read at once."""
        found = here.one_repair(repair_id)
        if found and (work["running"].startswith("Re-testing") or found["answer"] in work["again"] or found["answer"] in here.reporting):
            raise HTTPException(409, "This answer is being tested right now. Try again when that is done.")
        if found and found["approval"] == "approved" and not here.decision(found["answer"]) and store.take_back(repair_id):
            return {"approval": "waiting"}
        if not found or found["approval"] != "declined" or here.too_late(found | {"approval": "waiting"}) or here.decision(found["answer"]) or not store.wait_again(repair_id):
            raise HTTPException(409, "This can no longer be undone.")
        here.mind_who_stays(found["answer"])  # they may have ticked or cleared the box since
        return {"approval": "waiting"}

    @api.post("/api/decline/{repair_id}")
    def decline(repair_id: int) -> dict:
        not_sent_back(repair_id)
        store.decline(repair_id)
        if about.pages and (found := here.one_repair(repair_id)):  # it may have been about other pages than those in use, which still say what the answer says
            store.write("update answers set status='fine' where id=? and status='broken' and (select verdict from results where answer=answers.id and release=? order by id desc limit 1)='fine'", found["answer"], store.get("release"))
        return {"ok": True}

    return api
