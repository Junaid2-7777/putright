"""What a visitor of our own page can do: ask, read, stay on an old release, and say that an answer did not work."""
from __future__ import annotations

import json
import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, BeforeValidator, Field

from .by_person import signed
from .decide import QUIET, TELL
from .pace import pause
from .questions import start_question
from .shared import Number, Shared, Text
from .store import SCRIPT, now
from .work import Report, start_report

OBJECTED = "A person at the desk will read your note. The note alone does not change the correction."

# What a person typed. Blanks around it do not count, so blanks alone are no text
Typed = Annotated[Text, BeforeValidator(lambda text: text.strip() if isinstance(text, str) else text)]


def by_the_script(message: str) -> str:
    """A letter that the recording script approved. The program closes every letter with a line that a person approved it, because outside a recording only a person can."""
    return message.replace("and a person approved this message.", "and the script that made this recording approved it.").replace("A person approved this message.", "The script that made this recording approved this message.")


class Objection(BaseModel):
    note: Typed = Field(min_length=3, max_length=1000)


class Failed(Report):
    note: Typed = Field(min_length=3, max_length=1000)  # not asked of Report itself, which also reads back what an older ledger holds


class Ask(BaseModel):
    question: Typed = Field(min_length=8, max_length=2000)


def routes(here: Shared) -> APIRouter:
    api, store, about, recorded = APIRouter(), here.store, here.about, here.recorded

    @api.post("/api/ask", dependencies=[Depends(here.live_run)])
    async def ask(request: Request, body: Ask, who: str = Depends(here.person)) -> dict:
        here.take_a_turn(request)
        key = uuid.uuid4().hex[:10]
        store.write("insert into questions(id,person,question,asked,version) values(?,?,?,?,?)", key, who, body.question, now(), here.arriving())  # first of all, so a restart does not lose it
        start_question(here, key, who, body.question)
        return {"id": key}

    @api.get("/api/me")
    def me(request: Request, who: str = Depends(here.person), looks_as: str = Query("", alias="as")) -> dict:
        flags, release = here.app.state, store.get("release")
        people = store.rows("select person, question from answers order by answered, rowid") if recorded else []
        if recorded:  # all of them are made up, so anyone may see what each one reads
            who = looks_as if any(p["person"] == looks_as for p in people) else (store.one("select a.person from repairs r join answers a on a.id=r.answer where r.action=? and r.status='repaired' and r.after_release=? order by r.id", TELL, release) or people[0])["person"]
        mine = store.rows(f"select id,question,coalesce(original_body,body) as body,answered,coalesce(original_release,release) as release,stays_on_old,check_data,original_body is not null as mended from answers where person=? {'' if recorded else "and source='live'"} order by rowid", who)
        for a in mine:
            a["corrections"] = [d for d in store.inbox(who) if d["answer"] == a["id"]]
            if recorded:  # what a person approved without telling them, and which approvals were the recording script's
                a["quiet"] = store.one("select id, status, json_extract(proof, '$.still_true') as still_true, message, action_reason as why from repairs where answer=? and approval='approved' and action=? order by id desc", a["id"], QUIET)
                for d in a["corrections"]:
                    d["by_script"] = bool(store.one("select 1 from repairs where id=? and (decided_by=? or before_release=after_release)", d["repair"], SCRIPT))
                    if d["by_script"]:
                        d["message"] = by_the_script(d["message"])
            for d in a["corrections"]:
                d["lines"] = [x["text"] for x in json.loads(store.one("select proof from repairs where id=?", d["repair"])["proof"]).get("lines") or []]  # the letter quotes one or two of them. The marks on the old answer need all
                d["objection"] = store.one("select reason as note, asked, state, said, reply, replied from questions where kind='objection' and repair=? order by rowid desc", d["repair"])
                if not getattr(flags, "shared", False):  # a ledger that many people read must not remember who has read what
                    store.seen(d["id"], who)
        waiting = [{"id": q["id"], "question": q["question"], "state": "failed", "reason": q["said"], "why": q["why"], "with_a_person": q["state"] == "open", "steps": [s["step"] for s in json.loads(q["steps"])], "seconds": 0}
                   for q in store.rows("select * from questions where person=? and kind='question' and state in ('open', 'closed') order by rowid", who)]  # fmt: skip
        waiting += [{"id": j["id"], "question": j["question"], "state": "working", "reason": "", "why": "", "with_a_person": False, "steps": [s["step"] for s in j["steps"]], "seconds": round(time.time() - j["began"]), "provider_pause": pause()} for j in list(here.jobs.values()) if j["person"] == who]
        for a in mine:
            kept, tested = json.loads(a.pop("check_data")), store.one("select release from results where answer=? and verdict='fine' order by id desc", a["id"])
            a["real_replies"], a["still_works_on"] = kept.get("real_replies", 0), tested["release"] if tested and tested["release"] != a["release"] and not a["mended"] else ""  # else the correction was tested, not this
            a["by_person"] = bool(kept.get("by_person")) and not a["mended"]
            if a["by_person"]:
                a["body"], a["still_works_on"] = signed(a["body"]), ""  # no page and no run bears it out, today or on the day it was written
            a["testing"] = a["id"] in here.reporting
            a["reported"] = a["testing"] or bool(store.one("select 1 from events where kind='reported' and answer=?", a["id"]))
            a["looked_into"] = bool(about.pages and store.one("select 1 from repairs where answer=? and after_release=? and approval!='waiting'", a["id"], release))
        changed = store.one("select count(distinct answer) as n from results where release=? and verdict='broken'", release)["n"] if recorded else 0
        wrong = store.one("select count(*) as n from answers a where (select verdict from results where answer=a.id order by id limit 1)='already broken'")["n"] if recorded else 0
        return {"library": about.name, "pages": bool(about.pages), "package": about.package, "recorded": recorded, "operator": here.holds_key(request), "own_copy": getattr(flags, "own_copy", False), "people": people, "changed": changed, "wrong": wrong, "who": who if recorded else "", "example": about.example, "answers": mine, "waiting": waiting, "public": here.open_desk, "release": release, "releases": list(here.releases)}

    @api.post("/api/stay/{answer_id}")
    def stay(answer_id: str, who: str = Depends(here.person)) -> dict:
        store.write("update answers set stays_on_old = 1 - stays_on_old where id=? and person=?", answer_id, who)
        here.mind_who_stays(answer_id)
        return {"ok": True}

    @api.post("/api/object/{repair_id}", dependencies=[Depends(here.live_run)])
    async def object_to(request: Request, repair_id: Number, body: Objection, who: str = Depends(here.person)) -> dict:
        """This person does not agree with a correction they were sent. A person at the desk reads why. The correction stays as it is until then."""
        if not (sent := store.one("select * from deliveries where repair=? and person=? and send=1", repair_id, who)):
            raise HTTPException(404, "That correction was not found.")
        here.take_a_turn(request)
        if not store.object_to(sent, body.note, OBJECTED):
            raise HTTPException(409, "A person at the desk already has your note on this correction.")
        return {"ok": True}

    @api.post("/api/failed/{answer_id}", dependencies=[Depends(here.live_run)])
    async def failed(request: Request, answer_id: str, body: Failed, who: str = Depends(here.person)) -> dict:
        row, order = store.one("select * from answers where id=? and person=? and source='live'", answer_id, who), list(here.releases)
        if about.pages:
            body.version = store.get("release")
        if not row or body.version not in here.releases:
            raise HTTPException(404, "That answer was not found.")
        if (about.pages or row["original_body"] is not None) and order.index(body.version) < order.index(row["release"]):
            raise HTTPException(400, f"The answer we keep now is for {here.in_name(row['release'])}, so a report cannot be tested on anything older.")
        if answer_id in here.reporting:
            raise HTTPException(409, "We already have a report on this answer and are testing it.")
        if here.work["running"].startswith("Re-testing"):  # this answer as well, and two agents on one answer could swap the text an operator is reading
            raise HTTPException(409, "Every answer is being tested on a newer version right now. Please try again in a few minutes.")
        if any(r["answer"] == answer_id and r["approval"] == "waiting" for r in here.repairs_shown()):  # one answer has one decision waiting at most
            raise HTTPException(409, "This answer is already waiting for a person's decision.")
        if any(b["id"] == answer_id for b in here.unfinished()):
            raise HTTPException(409, "We already know that this answer has a problem.")
        if store.one("select 1 from repairs where answer=? and after_release=?", answer_id, body.version):
            raise HTTPException(409, f"We have already looked into this answer on {here.in_name(body.version)}.")
        here.take_a_turn(request)
        store.put(f"report {answer_id}", body.model_dump_json())  # so a restart does not lose it
        start_report(here, row, body)
        return {"ok": True}

    return api
