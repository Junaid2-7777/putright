"""Two pages: / where people ask and receive corrections, and /desk where an operator approves them."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from ipaddress import ip_network
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import Release, first_check, import_threads, look_up_moves, mend, remembered, reported, retest
from .lab import LabDown
from .libraries import LIBRARIES
from .message import around
from .pace import URGENT
from .record import RECORDS, record
from .repair import Answered, CannotAnswer, answer
from .replay import load
from .settings import ROOT
from .store import Store, now
from .tracing import start as start_tracing

PAGES = Path(__file__).parent / "pages"
QUESTIONS_PER_HOUR, QUESTIONS_PER_HOUR_FROM_ALL, LARGEST_REQUEST = 8, 60, 100_000
HEADERS = {
    "cache-control": "no-cache",  # browsers ask again before reusing a page, so nobody sees an old page beside new data
    "content-security-policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}


class Ask(BaseModel):
    question: str = Field(min_length=8, max_length=2000)


class Version(BaseModel):
    version: str


class Report(BaseModel):
    note: str = Field(min_length=3, max_length=1000)
    version: str


class SentBack(BaseModel):
    note: str = Field(min_length=3, max_length=600)


class Approval(BaseModel):
    message: str | None = Field(default=None, max_length=12000)


def place(request: Request) -> str:
    """Where a request comes from. One IPv6 customer has a whole /64."""
    host = request.client.host if request.client else "unknown"
    return str(ip_network(f"{host}/64", strict=False)) if ":" in host else host


def create(db: Path | str, history: bool = True, library: str = "llama-index") -> FastAPI:
    store = Store(db)
    if store.get("library", library) != library:
        raise SystemExit(f"This ledger holds {store.get('library')} answers. Use another file with --db for {library}.")
    store.put("library", library)
    about = LIBRARIES[library]
    lab, releases, start = about.lab, about.releases, next(iter(about.releases))

    @asynccontextmanager
    async def life(_: FastAPI):
        store.event("tracing", f"Traces go to {start_tracing()}.")
        if store.one("select 1 from answers where status='unchecked'"):
            background(run_first_check())
        carry_on()
        yield

    app = FastAPI(title="Putright", docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    jobs: dict[str, dict] = {}
    spent: deque[tuple[float, str]] = deque()  # every question and report of the last hour: when, and from where
    desk_key = os.getenv("PUTRIGHT_DESK_KEY") or store.get("desk_key") or secrets.token_urlsafe(24)
    store.put("desk_key", desk_key)  # kept, so the link stays the same after a restart
    app.state.desk_key = desk_key
    work = {"running": "", "checked": {}, "steps": {}, "again": []}  # again: answers whose repair a person sent back
    keep: set[asyncio.Task] = set()
    reporting: set[str] = set()  # answers a person reported and we are testing now
    # People who are waiting on the page never queue behind a long run of repairs.
    repairing, visiting = asyncio.Semaphore(3), asyncio.Semaphore(2)
    app.state.store = store
    if not store.get("release"):
        years = [name for name in about.history if (ROOT / ".cache" / f"{name}.json").exists()]
        if history and years:
            until = [*releases.values(), "9999"][1]  # everything the bot said before the next release
            rows = [r for name in years for r in load(ROOT / "data" / f"{name}.jsonl") if r["date"] < until]
            threads = [t for name in years for t in json.loads((ROOT / ".cache" / f"{name}.json").read_text(encoding="utf-8"))]
            count = import_threads(store, rows, threads, start, date.fromisoformat(releases[start]))
            store.event("imported", f"Loaded {count} past answers from the bot's public history.")
        store.put("release", start)  # last, so a first start that was cut short begins again

    def background(coroutine) -> None:
        task = asyncio.create_task(coroutine)
        keep.add(task)
        task.add_done_callback(keep.discard)

    async def run_first_check() -> None:
        work["running"] = f"Testing past answers on {store.get('release')}"
        try:
            await asyncio.to_thread(lambda: first_check(store, lab(store.get("release")).ready()))
        except Exception as error:
            store.event("error", f"The first check stopped: {type(error).__name__}: {str(error)[:200]}")
        finally:
            work["running"] = ""

    def person(request: Request, response: Response, putright: str | None = Cookie(default=None)) -> str:
        """The ledger holds a hash of the visitor's cookie, so nobody who reads the ledger can open that visitor's page."""
        if not (putright and putright.startswith("visitor-") and len(putright) == 40):
            putright = f"visitor-{secrets.token_hex(16)}"
            response.set_cookie("putright", putright, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 60, secure=request.url.scheme == "https")
        return f"visitor-{hashlib.sha256(putright.encode()).hexdigest()[:24]}"

    def operator(request: Request) -> None:
        """The desk always needs its key. A rule such as "only this computer" fails behind some proxies and against other web sites."""
        given = request.headers.get("x-desk-key") or request.query_params.get("key") or request.cookies.get("desk") or ""
        if not secrets.compare_digest(given.encode(), desk_key.encode()):
            raise HTTPException(403, "The desk is for the operator. Open it with the link this program printed when it started.")

    def take_a_turn(request: Request) -> None:
        """Questions and reports cost model calls and lab time, so both count, by address. A visitor can throw a cookie away."""
        while spent and time.time() - spent[0][0] > 3600:
            spent.popleft()
        if len(spent) >= QUESTIONS_PER_HOUR_FROM_ALL:
            raise HTTPException(429, "Many people are asking right now. Please try again in a while.")
        if sum(where == place(request) for _, where in spent) >= QUESTIONS_PER_HOUR:
            raise HTTPException(429, "That is a lot of questions for one hour. Please try again later.")
        spent.append((time.time(), place(request)))

    @app.middleware("http")
    async def every_request(request: Request, call_next) -> Response:
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or int(size) > LARGEST_REQUEST or request.headers.get("transfer-encoding"):
            return Response("Too large.", 413)
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.get("/")
    def ask_page() -> FileResponse:
        return FileResponse(PAGES / "ask.html")

    @app.get("/record")
    def record_page() -> FileResponse:
        return FileResponse(PAGES / "record.html")

    @app.get("/api/record")
    def the_record(library: str = "") -> dict:
        library = library or store.get("library")
        if library not in RECORDS:
            raise HTTPException(404, "There is no record for that library.")
        return record(library)

    app.mount("/pages", StaticFiles(directory=PAGES), name="pages")

    @app.get("/desk", dependencies=[Depends(operator)])
    def desk_page(request: Request) -> Response:
        """A key in the address moves into a cookie, so it does not stay in the address bar or in a shared link."""
        if key := request.query_params.get("key"):
            page = RedirectResponse("/desk", status_code=303)
            page.set_cookie("desk", key, httponly=True, samesite="strict", secure=request.url.scheme == "https")
            return page
        return FileResponse(PAGES / "desk.html")

    @app.post("/api/ask")
    async def ask(request: Request, body: Ask, who: str = Depends(person)) -> dict:
        for old in [k for k, j in jobs.items() if time.time() - j["began"] > 3600 and j["state"] != "working"]:
            del jobs[old]
        take_a_turn(request)
        job = {"id": uuid.uuid4().hex[:10], "person": who, "question": body.question, "began": time.time(), "steps": [], "state": "working", "reason": ""}
        jobs[job["id"]] = job
        background(run_question(job))
        return {"id": job["id"]}

    def arriving() -> str:
        """The release in use, or the one being tested right now."""
        return store.get("retesting") or store.get("release")

    async def run_question(job: dict) -> None:
        version = arriving()
        URGENT.set(True)
        async with visiting:
            try:
                known = remembered(store, job["question"], version)
                out = await answer(job["question"], await asyncio.to_thread(lab(version).ready), watch=job["steps"].append, known=known, released=releases[version])
            except LabDown:
                job.update(state="failed", reason="The test lab is down, so I cannot check an answer. I would rather not guess.")
                return
            except Exception as error:
                store.event("error", f"{type(error).__name__}: {str(error)[:200]}")
                job.update(state="failed", reason="Something went wrong on our side. Your question was not answered.")
                return
        if arriving() != version:  # a release was loaded meanwhile and its re-test did not see this answer
            return await run_question(job)
        if not isinstance(out.result, Answered) or out.proof is None:
            off_topic = isinstance(out.result, CannotAnswer) and out.result.off_topic
            # Fixed words only. What the model says about its own failure is for the operator, not for the person.
            job.update(state="failed", reason=f"I only answer questions about using {LIBRARIES[library].name}." if off_topic else f"I could not prove an answer on {version}, so I am not giving you one.")
            store.event("declined", "A question was not about this library." if off_topic else f"No answer could be proven for a question. The agent said: {out.result.reason[:200]}")
            return
        r = out.result
        store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body="\n".join([r.explanation, "", "```python", r.code, "```", *around(out)]), answered=now()[:10], release=version,
                         check_kind="proof", check={"code": r.code, "setup": r.setup, "check": r.check, "evidence": r.evidence, "added": out.added, "seconds": out.seconds, "real_replies": out.proof.real_replies,
                                                     "need": out.need and out.need.model_dump(), "review": out.opinion and out.opinion.dict(), "started_from": [k["id"] for k in known]}, thread_open=True)  # fmt: skip
        store.event("answered", f"Answered a live question; the code ran on {version}." + (f" It started from {len(known)} earlier answers that still work." if known else ""), job["id"])
        job["state"] = "answered"

    @app.get("/api/me")
    def me(who: str = Depends(person)) -> dict:
        mine = store.rows("select id,question,coalesce(original_body,body) as body,answered,coalesce(original_release,release) as release,stays_on_old,check_data from answers where person=? and source='live' order by rowid", who)
        for a in mine:
            a["corrections"] = [d for d in store.inbox(who) if d["answer"] == a["id"]]
            for d in a["corrections"]:
                store.seen(d["id"], who)
        waiting = [{k: j[k] for k in ("id", "question", "state", "reason")} | {"steps": [s["step"] for s in j["steps"]], "seconds": round(time.time() - j["began"])} for j in jobs.values() if j["person"] == who and j["state"] != "answered"]
        for a in mine:
            told, tested = json.loads(a.pop("check_data")), store.one("select release from results where answer=? and verdict='fine' order by id desc", a["id"])
            a["real_replies"], a["still_works_on"] = told.get("real_replies", 0), tested["release"] if tested and tested["release"] != a["release"] else ""
            a["reported"] = bool(store.one("select 1 from events where kind='reported' and answer=?", a["id"])) or a["id"] in reporting
        return {"library": about.name, "package": about.package, "example": about.example, "answers": mine, "waiting": waiting, "release": store.get("release"), "releases": list(releases)}

    @app.post("/api/stay/{answer_id}")
    def stay(answer_id: str, who: str = Depends(person)) -> dict:
        store.write("update answers set stays_on_old = 1 - stays_on_old where id=? and person=?", answer_id, who)
        return {"ok": True}

    @app.post("/api/failed/{answer_id}")
    async def failed(request: Request, answer_id: str, body: Report, who: str = Depends(person)) -> dict:
        row = store.one("select * from answers where id=? and person=? and source='live'", answer_id, who)
        if not row or body.version not in releases:
            raise HTTPException(404, "That answer was not found.")
        if answer_id in reporting:
            raise HTTPException(409, "We already have your report for this release and are working on it.")
        if store.one("select 1 from repairs where answer=? and after_release=?", answer_id, body.version):
            raise HTTPException(409, f"We already know that this answer has a problem on {body.version}. A person decides what to send you.")
        take_a_turn(request)
        reporting.add(answer_id)
        work["steps"][answer_id] = []
        background(run_report(row, body))
        return {"ok": True}

    async def run_report(row: dict, body: Report) -> None:
        URGENT.set(True)
        try:
            async with visiting:
                before, after = lab(row["release"]), lab(body.version)
                await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
                await reported(store, row, body.note, Release(before, after, releases[body.version], datetime.now(UTC).date()), work["steps"].setdefault(row["id"], []).append)
        except Exception as error:
            store.event("error", f"A report could not be handled: {type(error).__name__}: {str(error)[:200]}", row["id"])
        finally:
            work["steps"].pop(row["id"], None)
            reporting.discard(row["id"])

    @app.get("/api/desk", dependencies=[Depends(operator)])
    def desk() -> dict:
        repairs = store.rows("""select r.id,r.answer,r.method,r.status,r.action,r.action_reason,r.approval,r.reason,r.after_release,a.person,a.source,a.answered,substr(a.question,1,140) as question,
          (select seen from deliveries d where d.repair=r.id) as seen, (select sent from deliveries d where d.repair=r.id) as sent from repairs r join answers a on a.id=r.answer where r.after_release=? or (r.approval='waiting' and r.status='repaired') or r.method='none' order by a.source desc, r.id""", store.get("release"))  # fmt: skip
        return {"package": about.package, "release": store.get("release"), "releases": list(releases), "work": work, "repairs": repairs,
                "pending": [{k: b[k] for k in ("id", "person", "source", "answered")} | {"question": b["question"][:140]} for b in unfinished()],
                "cells": store.rows("select id,status,source,answered from answers order by answered,rowid"), "events": store.rows("select * from events order by id desc limit 12")}  # fmt: skip

    @app.get("/api/answer/{answer_id}", dependencies=[Depends(operator)])
    def detail(answer_id: str) -> dict:
        found = store.one("select * from answers where id=?", answer_id)
        if not found:
            raise HTTPException(404)
        found["check_data"] = json.loads(found["check_data"])
        found["results"] = store.rows("select release,verdict,detail,at from results where answer=? order by id", answer_id)
        found["repairs"] = [r | {"proof": json.loads(r["proof"]), "steps": json.loads(r["steps"])} for r in store.rows("select * from repairs where answer=? order by id", answer_id)]
        return found

    @app.post("/api/release", dependencies=[Depends(operator)])
    async def new_release(body: Version) -> dict:
        current = store.get("release")
        if work["running"]:
            raise HTTPException(409, "A re-test is already running.")
        if work["again"]:
            raise HTTPException(409, "The agent is still working on a repair you sent back.")
        if reporting:
            raise HTTPException(409, "A person's report is being tested. This takes a minute or two.")
        if body.version not in releases or list(releases).index(body.version) <= list(releases).index(current):
            raise HTTPException(400, "Choose a later release.")
        if waiting := store.one("select count(*) as n from repairs where approval='waiting' and status='repaired'")["n"]:
            raise HTTPException(409, f"{waiting} proven repairs still wait for your decision. Approve or decline them first.")
        work.update(running=f"Re-testing on {body.version}", checked={}, steps={})
        background(run_release(current, body.version))
        return {"ok": True}

    def before_this(version: str) -> str:
        return list(releases)[max(list(releases).index(version) - 1, 0)]

    def carry_on() -> None:
        """Pick up what a restart cut short: a re-test, the repairs after it, or a person's report."""
        here, left = store.get("release"), unfinished()
        if (cut := store.get("retesting")) == here:  # stopped between the last two writes of a re-test
            store.put("retesting", cut := "")
        if cut:
            work["running"] = f"Re-testing on {cut}"
            background(run_release(here, cut))
        elif any(b["tested_on"] == here for b in left):
            store.event("resumed", f"Some repairs for {here} were not finished. Carrying on.")
            work["running"] = "Carrying on with the repairs"
            background(run_release(store.get("release_before") or before_this(here), here, retested=True))
        for note in store.rows("select key, value from settings where key like 'again %' and value!=''"):
            if (found := waiting_repair(int(note["key"].split()[1]))) and not cut:
                work["again"].append(found["answer"])
                work["steps"][found["answer"]] = []
                background(run_again(found, note["value"]))
        for b in left:
            if b["source"] == "live" and b["tested_on"] != here and not cut:
                work["steps"][b["id"]] = []
                reporting.add(b["id"])
                background(run_report(b, Report(note="(sent before a restart)", version=b["tested_on"])))

    @app.post("/api/carry-on", dependencies=[Depends(operator)])
    async def carry_on_now() -> dict:
        """Take up repairs that stopped, for example because the model provider was down."""
        if work["running"] or work["again"] or reporting or not unfinished():
            raise HTTPException(409, "There is nothing to carry on with, or work is already running.")
        carry_on()
        return {"ok": True}

    def waiting_repair(repair_id: int) -> dict | None:
        found = store.one("select r.*, a.source from repairs r join answers a on a.id=r.answer where r.id=?", repair_id)
        return found if found and found["approval"] == "waiting" and found["after_release"] in releases else None

    def not_sent_back(repair_id: int) -> None:
        if (found := store.one("select answer from repairs where id=?", repair_id)) and found["answer"] in work["again"]:
            raise HTTPException(409, "The agent is still working on your note for this one.")

    def unfinished() -> list[dict]:
        """Broken answers with no repair yet. A person can report a break on a release not loaded here, so a repair for a later release counts as well."""
        order = list(releases)
        handled = {r["answer"] for r in store.rows("select answer, after_release from repairs") if order.index(r["after_release"]) >= order.index(store.get("release"))}
        return [b for b in store.rows("select a.*, (select release from results r where r.answer=a.id order by r.id desc limit 1) as tested_on from answers a where status='broken' order by source desc, answered desc") if b["id"] not in handled]

    async def run_release(old: str, new: str, retested: bool = False) -> None:
        try:
            before, after = lab(old), lab(new)
            await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
            today = date.fromisoformat(releases[new])
            release = Release(before, after, releases[new], today)
            if not retested:
                store.event("release", f"Release {new} arrived.")
                store.put("retesting", new)
                await asyncio.to_thread(retest, store, release, lambda a, v: work["checked"].__setitem__(a["id"], v))
                store.put("release_before", old)
                store.put("release", new)
                store.put("retesting", "")
            broken = [b for b in unfinished() if b["tested_on"] == new]
            known: dict = {}
            details = {b["id"]: json.loads(store.one("select detail from results where answer=? order by id desc", b["id"])["detail"]) for b in broken}
            if names := sorted({tuple(p) for d in details.values() for p in d["gone"]}):
                work["running"] = f"Looking up where {len(names)} names went"
                await asyncio.to_thread(look_up_moves, names, release, known)
                # Visitors who are here now come first, then repairs that need no AI, which take a moment each.
                broken.sort(key=lambda b: (b["source"] != "live", not all(known.get(tuple(p)) for p in details[b["id"]]["gone"])))
            work["running"] = f"Repairing {len(broken)} answers"

            async def one(row: dict) -> None:
                async with repairing:
                    URGENT.set(row["source"] == "live")
                    steps = work["steps"].setdefault(row["id"], [])
                    # Live answers were given on the real calendar, history on the replay's calendar.
                    when = release if row["source"] == "history" else Release(before, after, release.published, datetime.now(UTC).date())
                    try:
                        await mend(store, row, details[row["id"]], when, known, watch=steps.append)
                    finally:
                        work["steps"].pop(row["id"], None)  # what is listed here is being worked on now

            for result in await asyncio.gather(*(one(b) for b in broken), return_exceptions=True):
                if isinstance(result, BaseException):
                    store.event("error", f"{type(result).__name__}: {str(result)[:200]}")
        except Exception as error:
            store.event("error", f"The re-test stopped: {type(error).__name__}: {str(error)[:200]}")
        finally:
            work["running"] = ""

    @app.post("/api/approve/{repair_id}", dependencies=[Depends(operator)])
    def approve(repair_id: int, body: Approval) -> dict:
        not_sent_back(repair_id)
        try:
            return {"approval": store.approve(repair_id, body.message)["approval"]}
        except (KeyError, ValueError) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/approve-quiet", dependencies=[Depends(operator)])
    def approve_quiet() -> dict:
        """Approve in one go the corrections that message nobody and used no AI. Everything else is decided one at a time."""
        ready = [r for r in store.rows("select id, answer from repairs where approval='waiting' and status='repaired' and method='lookup' and action='correct quietly'") if r["answer"] not in work["again"]]
        for row in ready:
            store.approve(row["id"])
        return {"approved": len(ready)}

    @app.post("/api/again/{repair_id}", dependencies=[Depends(operator)])
    async def again(repair_id: int, body: SentBack) -> dict:
        """The operator says what is wrong with a repair, and the agent tries once more through the same gate."""
        if not (found := waiting_repair(repair_id)):
            raise HTTPException(409, "This repair is not waiting for a decision.")
        if found["answer"] in work["again"]:
            raise HTTPException(409, "The agent is already working on this one.")
        work["again"].append(found["answer"])
        work["steps"][found["answer"]] = []
        store.put(f"again {repair_id}", body.note)  # so a restart does not lose it
        store.event("sent back", f"The operator sent a repair back: {body.note}", found["answer"])
        background(run_again(found, body.note))
        return {"ok": True}

    async def run_again(found: dict, note: str) -> None:
        URGENT.set(True)
        try:
            async with visiting:
                row = store.one("select * from answers where id=?", found["answer"])
                detail = json.loads(store.one("select detail from results where answer=? and release=? order by id desc", found["answer"], found["after_release"])["detail"])
                before, after = lab(found["before_release"]), lab(found["after_release"])
                await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
                today = date.fromisoformat(releases[found["after_release"]]) if found["source"] == "history" else datetime.now(UTC).date()
                await mend(store, row, detail, Release(before, after, releases[found["after_release"]], today), watch=work["steps"][found["answer"]].append, note=note)
                store.put(f"again {found['id']}", "")
        except Exception as error:
            store.event("error", f"The second try stopped: {type(error).__name__}: {str(error)[:200]}", found["answer"])
        finally:
            work["again"].remove(found["answer"])

    @app.post("/api/decline/{repair_id}", dependencies=[Depends(operator)])
    def decline(repair_id: int) -> dict:
        not_sent_back(repair_id)
        store.decline(repair_id)
        return {"ok": True}

    return app
