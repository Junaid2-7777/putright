"""Two pages: / where people ask and receive corrections, and /desk where an operator approves them."""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import os
import re
import secrets
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import date, timedelta
from datetime import date as day_type
from ipaddress import ip_network
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, BeforeValidator, Field

from .decide import TELL
from .engine import (
    Release,
    doubted_by_hand,
    first_check,
    first_reading,
    hand_over,
    import_threads,
    in_words,
    look_up_moves,
    mend,
    read_by_hand,
    remembered,
    reported,
    retest,
    unread,
)
from .facts import CannotSay, state, told
from .lab import LabDown
from .libraries import LIBRARIES
from .message import around, careful
from .pace import URGENT
from .pages import service
from .record import RECORDS, record
from .repair import Answered, CannotAnswer, answer
from .replay import load
from .settings import ROOT
from .store import Store, now, today
from .tie import read
from .tracing import TRACES, span
from .tracing import start as start_tracing
from .watch import NoPage, look
from .waterfall import waterfall

PAGES = Path(__file__).parent / "pages"
QUESTIONS_PER_HOUR, QUESTIONS_PER_HOUR_FROM_ALL, LARGEST_REQUEST, LARGEST_HAND_OVER = 8, 60, 100_000, 6_000_000
HEADERS = {
    "cache-control": "no-cache",  # browsers ask again before reusing a page, so nobody sees an old page beside new data
    "content-security-policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}


# JSON can hold half of an emoji. No file or database takes that.
Text = Annotated[str, BeforeValidator(lambda text: text.encode("utf-8", "replace").decode() if isinstance(text, str) else text)]


class Ask(BaseModel):
    question: Text = Field(min_length=8, max_length=2000)


class Given(BaseModel):
    question: Text = Field(min_length=3, max_length=4000)
    answer: Text = Field(min_length=3, max_length=20_000)
    person: Text = Field(min_length=1, max_length=200)  # what the bot knows this person by
    date: day_type | None = None  # today, if left out
    open: bool = True


class Version(BaseModel):
    version: str


class Report(BaseModel):
    note: Text = Field(min_length=3, max_length=1000)
    version: str


class SentBack(BaseModel):
    note: Text = Field(min_length=3, max_length=600)


class ByHand(BaseModel):
    right: bool
    note: Text = Field(default="", max_length=600)


class Shorter(BaseModel):
    accept: list[str] = Field(default_factory=list, max_length=50)  # pages that got much shorter, and a person says that is right


class Approval(BaseModel):
    message: Text | None = Field(default=None, max_length=40_000)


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


def for_a_sheet(value: object) -> object:
    """A spreadsheet would run a cell that starts like a formula. A phone number starts like one too, and is left as it is."""
    text = str(value).replace("\0", "")
    return f"'{text}" if text.lstrip()[:1] in tuple("=+-@\uff1d\uff0b\uff0d\uff20") and not re.fullmatch(r"[+\d][\d ()-]{4,30}", text) else value


def create(db: Path | str, history: bool = True, library: str = "llama-index", answers: Path | None = None, traces: Path = TRACES, look_every: float = 0, open_desk: bool = False, recorded: bool = False) -> FastAPI:
    """open_desk: anyone may look at the desk, for a public demonstration. Deciding still needs the key.
    recorded: a run that is over. Its corrections can be approved and read, and nothing that would ask a model can be started."""
    store = Store(db)
    if store.get("library", library) != library:
        raise SystemExit(f"This ledger holds {store.get('library')} answers. Use another file with --db for {library}.")
    store.put("library", library)
    about = LIBRARIES[library]
    lab, releases, start = about.lab, about.releases, next(iter(about.releases))
    roots = () if about.pages else tuple(dict.fromkeys((about.root, *about.family)))
    if store.get("release", start) not in releases:
        raise SystemExit(f"This ledger stands on version {store.get('release')}, which is not among the versions of {about.name}. Put it back, or use another file with --db.")

    @asynccontextmanager
    async def life(_: FastAPI):
        store.event("tracing", f"Traces go to {start_tracing()}.")
        if recorded:
            yield
            return
        gone_versions()
        carry_on()
        read_new_ones()  # nothing happens if a re-test is being carried on. It is followed by this anyway
        if look_every and about.live:
            background(keep_looking())
        yield

    app = FastAPI(title="Putright", docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    jobs: dict[str, dict] = {}
    spent: deque[tuple[float, str]] = deque()  # every question and report of the last hour: when, and from where
    desk_key = os.getenv("PUTRIGHT_DESK_KEY") or store.get("desk_key") or secrets.token_urlsafe(24)
    store.put("desk_key", desk_key)  # kept, so the link stays the same after a restart
    app.state.desk_key = desk_key
    bot_key = os.getenv("PUTRIGHT_BOT_KEY") or store.get("bot_key") or secrets.token_urlsafe(24)
    store.put("bot_key", bot_key)  # it hands answers over and collects approved corrections. It cannot approve anything
    app.state.bot_key = bot_key
    desk_cookie = "desk-" + re.sub(r"[^A-Za-z0-9_-]", "-", library)  # a browser shares cookies between ports, and two desks may be open side by side
    work = {"running": "", "checked": {}, "steps": {}, "again": [], "looking": False}  # again: answers whose repair a person sent back
    keep: set[asyncio.Task] = set()
    reporting: set[str] = set()  # answers a person reported and we are testing now
    unreadable: set[str] = set()  # past answers for which the model gave no reply. They wait for "Carry on" or a restart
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
    if answers:  # on every start, because the file may have grown. Those already here are skipped
        try:
            took = hand_over(store, read(answers), releases, roots)
        except ValueError as problem:
            raise SystemExit(str(problem)) from problem
        if took["taken"]:
            store.event("imported", f"Loaded {took['taken']} past answers from {answers.name}." + (f" {took['without_code']} hold no code that imports {about.name}, so no release can break them." if took["without_code"] else ""))

    def background(coroutine) -> None:
        task = asyncio.create_task(coroutine)
        keep.add(task)
        task.add_done_callback(keep.discard)

    def new_ones() -> list[dict]:
        return [a for a in unread(store, releases, store.get("release")) if a["id"] not in unreadable]

    def next_job() -> None:
        """One job at a time. Each ends with this, so what came in meanwhile is not forgotten, and the desk never looks idle in between."""
        if new_ones():
            work["running"] = f"Testing past answers on {store.get('release')}"
            background(run_first_check())
        else:
            work["running"] = ""

    def read_new_ones() -> None:
        if not work["running"]:
            next_job()

    async def run_first_check() -> None:
        """Test past answers nobody has tested yet, then repair those that were wrong or broke since."""
        here = store.get("release")
        try:
            if about.pages:
                _, left = await first_reading(store, lambda v: lab(v).ready(), releases, here, lambda a, v: work["checked"].__setitem__(a["id"], v))
                unreadable.update(left)
                if left:
                    store.event("error", f"{len(left)} past answers could not be read, because the model gave no reply.")
            else:
                await asyncio.to_thread(first_check, store, lab, releases, here)
        except Exception as error:
            unreadable.update(a["id"] for a in new_ones())
            store.event("error", f"The first check stopped: {type(error).__name__}: {str(error)[:200]}")
        if any(b["tested_on"] == here for b in unfinished()):
            return await run_release(before_this(here), here, retested=True)
        next_job()

    def calendar(source: str, version: str, arriving: bool) -> date:
        """The day the contact rules go by. Public history is replayed, so there it is the day the release came out."""
        later = list(releases)[list(releases).index(version) + 1 :]
        if source == "live" or (source == "file" and not later):
            return today()
        return date.fromisoformat(releases[version if arriving or not later else later[0]])

    def person(request: Request, response: Response, putright: str | None = Cookie(default=None)) -> str:
        """The ledger holds a hash of the visitor's cookie, so nobody who reads the ledger can open that visitor's page."""
        if not (putright and putright.startswith("visitor-") and len(putright) == 40):
            putright = f"visitor-{secrets.token_hex(16)}"
            response.set_cookie("putright", putright, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 60, secure=request.url.scheme == "https")
        return f"visitor-{hashlib.sha256(putright.encode()).hexdigest()[:24]}"

    def operator(request: Request) -> None:
        """The desk always needs its key. A rule such as "only this computer" fails behind some proxies and against other web sites."""
        if not holds_key(request) and not (open_desk and request.method == "GET" and request.url.path != "/api/outbox.csv"):
            raise HTTPException(403, "The desk is for the operator. Open it with the link this program printed when it started.")

    def holds_key(request: Request) -> bool:
        given = request.headers.get("x-desk-key") or request.query_params.get("key") or request.cookies.get(desk_cookie) or ""
        return secrets.compare_digest(given.encode(), desk_key.encode())

    def is_bot(request: Request) -> bool:
        return secrets.compare_digest(request.headers.get("x-bot-key", "").encode(), bot_key.encode())

    def bot(request: Request) -> None:
        if not is_bot(request):
            raise HTTPException(403, "This address is for your bot. Send its key in the header x-bot-key.")

    def live_run() -> None:
        if recorded:
            raise HTTPException(409, "This is a recorded run, and no AI model is connected to it. The README says how to start a live one.")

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
        most = LARGEST_HAND_OVER if request.url.path == "/api/answers" and is_bot(request) else LARGEST_REQUEST
        if not size.isdigit() or int(size) > most or request.headers.get("transfer-encoding"):
            return Response("Too large.", 413)
        # Browsers share cookies between the ports of a computer, so another program on it could press buttons here.
        if request.method != "GET" and (origin := request.headers.get("origin")) and urlsplit(origin).netloc not in (request.headers.get("host"), request.headers.get("x-forwarded-host")):
            return Response("This request came from another site.", 403)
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
        mine = (store.get("library") or "").removesuffix("-2024")
        library = library or (mine if mine in RECORDS else "langchain")
        if library not in RECORDS:
            raise HTTPException(404, "There is no record for that library.")
        return record(library)

    app.mount("/pages", StaticFiles(directory=PAGES), name="pages")

    @app.get("/desk")
    def desk_page(request: Request) -> Response:
        """A key in the address moves into a cookie, so it does not stay in the address bar or in a shared link."""
        if not holds_key(request) and not open_desk:
            return FileResponse(PAGES / "closed.html", 403)
        if (key := request.query_params.get("key")) and holds_key(request):
            page = RedirectResponse("/desk", status_code=303)
            page.set_cookie(desk_cookie, key, httponly=True, samesite="strict", secure=request.url.scheme == "https")
            return page
        return FileResponse(PAGES / "desk.html")

    @app.post("/api/ask", dependencies=[Depends(live_run)])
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

    async def run_page_question(job: dict) -> None:
        """The same promise for an answer without code: it stands on lines of the published page, or it is not given."""
        version = arriving()
        URGENT.set(True)
        async with visiting:
            try:
                with span("answer one question", "AGENT", job["question"], session=job["id"]) as s:
                    said = await state(job["question"], lab(version).ready(), job["steps"].append)
                    s.output(said.result.model_dump())
            except Exception as error:
                store.event("error", f"{type(error).__name__}: {str(error)[:200]}")
                job.update(state="failed", reason="Something went wrong on our side. Your question was not answered.")
                return
        if arriving() != version:
            return await run_page_question(job)
        if isinstance(said.result, CannotSay):
            job.update(state="failed", reason=f"I only answer questions about {about.name}." if said.result.off_topic else f"The pages of {in_words(date.fromisoformat(releases[version]))} do not settle this, so I am not giving you an answer. The operator can see why.")
            store.event("declined", "A question was about something else." if said.result.off_topic else f"The pages do not settle a question. The agent said: {said.result.reason[:300]}")
            return
        store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body=told(said.result.answer.strip(), said.lines, in_words(date.fromisoformat(releases[version]))), answered=now()[:10], release=version,
                         check_kind="pages", check={"lines": said.lines, "marks": said.marks and said.marks.model_dump(), "seconds": said.seconds}, thread_open=True)  # fmt: skip
        store.event("answered", f"Answered a live question from {len(said.lines)} lines of the pages.", job["id"])
        job["state"] = "answered"

    async def run_question(job: dict) -> None:
        if about.pages:
            return await run_page_question(job)
        version = arriving()
        URGENT.set(True)
        async with visiting:
            try:
                known = remembered(store, job["question"], version)
                with span("answer one question", "AGENT", job["question"], session=job["id"]) as s:
                    out = await answer(job["question"], await asyncio.to_thread(lab(version).ready), watch=job["steps"].append, known=known, released=releases[version])
                    s.output("proven" if out.proof else out.result.reason)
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
        store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body="\n".join([r.explanation, "", "```python", r.code, "```", *around(out), *careful(r.code, job["question"])]), answered=now()[:10], release=version,
                         check_kind="proof", check={"code": r.code, "setup": r.setup, "check": r.check, "evidence": r.evidence, "added": out.added, "seconds": out.seconds, "real_replies": out.proof.real_replies,
                                                     "need": out.need and out.need.model_dump(), "review": out.opinion and out.opinion.dict(), "started_from": [k["id"] for k in known]}, thread_open=True)  # fmt: skip
        store.event("answered", f"Answered a live question; the code ran on {version}." + (f" It started from {len(known)} earlier answers that still work." if known else ""), job["id"])
        job["state"] = "answered"

    @app.get("/api/me")
    def me(request: Request, who: str = Depends(person), looks_as: str = Query("", alias="as")) -> dict:
        people = store.rows("select person, question from answers order by answered, rowid") if recorded else []
        if recorded:  # all of them are made up, so anyone may see what each one reads
            who = looks_as if any(p["person"] == looks_as for p in people) else (store.one("select a.person from repairs r join answers a on a.id=r.answer where r.action=? and r.status='repaired' and r.after_release=? order by r.id", TELL, store.get("release")) or people[0])["person"]
        mine = store.rows(f"select id,question,coalesce(original_body,body) as body,answered,coalesce(original_release,release) as release,stays_on_old,check_data,original_body is not null as mended from answers where person=? {'' if recorded else "and source='live'"} order by rowid", who)
        for a in mine:
            a["corrections"] = [d for d in store.inbox(who) if d["answer"] == a["id"]]
            for d in a["corrections"]:
                if not getattr(app.state, "shared", False):  # a ledger that many people read must not remember who has read what
                    store.seen(d["id"], who)
        waiting = [{k: j[k] for k in ("id", "question", "state", "reason")} | {"steps": [s["step"] for s in j["steps"]], "seconds": round(time.time() - j["began"])} for j in jobs.values() if j["person"] == who and j["state"] != "answered"]
        for a in mine:
            kept, tested = json.loads(a.pop("check_data")), store.one("select release from results where answer=? and verdict='fine' order by id desc", a["id"])
            a["real_replies"], a["still_works_on"] = kept.get("real_replies", 0), tested["release"] if tested and tested["release"] != a["release"] and not a["mended"] else ""  # else the correction was tested, not this
            a["reported"] = bool(store.one("select 1 from events where kind='reported' and answer=?", a["id"])) or a["id"] in reporting
        changed = store.one("select count(*) as n from repairs r where after_release=? and method<>'none' and (select verdict from results t where t.answer=r.answer and t.release=r.after_release order by t.id desc limit 1) not in ('already broken', 'still broken')", store.get("release"))["n"] if recorded else 0
        return {"library": about.name, "pages": bool(about.pages), "package": about.package, "recorded": recorded, "operator": holds_key(request), "own_copy": getattr(app.state, "own_copy", False), "people": people, "changed": changed, "who": who if recorded else "", "example": about.example, "answers": mine, "waiting": waiting, "public": open_desk, "release": store.get("release"), "releases": list(releases)}

    @app.post("/api/stay/{answer_id}")
    def stay(answer_id: str, who: str = Depends(person)) -> dict:
        store.write("update answers set stays_on_old = 1 - stays_on_old where id=? and person=?", answer_id, who)
        return {"ok": True}

    @app.post("/api/failed/{answer_id}", dependencies=[Depends(live_run)])
    async def failed(request: Request, answer_id: str, body: Report, who: str = Depends(person)) -> dict:
        row = store.one("select * from answers where id=? and person=? and source='live'", answer_id, who)
        if not row or body.version not in releases:
            raise HTTPException(404, "That answer was not found.")
        if about.pages and list(releases).index(body.version) < list(releases).index(row["release"]):
            raise HTTPException(400, "This answer was given from a later version of the pages. Choose that one or a newer one.")
        if answer_id not in reporting and any(b["id"] == answer_id for b in unfinished()):
            raise HTTPException(409, "We already know that this answer has a problem and are working on it.")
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
                await reported(store, row, body.note, Release(before, after, releases[body.version], today()), work["steps"].setdefault(row["id"], []).append)
        except Exception as error:
            store.event("error", f"A report could not be handled: {type(error).__name__}: {str(error)[:200]}", row["id"])
        finally:
            work["steps"].pop(row["id"], None)
            reporting.discard(row["id"])

    @app.get("/api/desk", dependencies=[Depends(operator)])
    def desk(request: Request) -> dict:
        guest = not holds_key(request)
        doing = work | {"checked": dict(work["checked"]), "steps": {k: list(v) for k, v in dict(work["steps"]).items()}}  # read first, so the desk is never shown as idle beside answers that look untested
        repairs = store.rows("""select (select verdict from results t where t.answer=r.answer and t.release=r.after_release order by t.id desc limit 1) as verdict, json_extract(a.check_data, '$.standing') as standing, r.id,r.answer,r.method,r.status,r.action,r.action_reason,r.approval,r.reason,r.after_release,a.person,a.source,a.answered,substr(a.question,1,140) as question,
          (select seen from deliveries d where d.repair=r.id) as seen, (select sent from deliveries d where d.repair=r.id) as sent from repairs r join answers a on a.id=r.answer where r.after_release=? or (r.approval='waiting' and r.status in ('repaired','taken back')) or r.method='none' order by a.source desc, r.id""", store.get("release"))  # fmt: skip
        events = store.rows("select * from events order by id desc limit 12")
        if guest:  # an error may quote what a provider or a file said
            events = [e | {"text": e["text"].split(":")[0]} if e["kind"] == "error" else e for e in events]
            repairs = [r | {"person": "Somebody"} if r["source"] == "file" else r for r in repairs]
        return {"package": about.package, "pages": bool(about.pages), "live": about.live and not recorded, "recorded": recorded, "own_copy": getattr(app.state, "own_copy", False), "looking_only": guest, "unread": len(unreadable), "release": store.get("release"), "releases": list(releases), "work": doing, "repairs": repairs,
                "pending": [{k: "Somebody" if k == "person" and guest and b["source"] == "file" else b[k] for k in ("id", "person", "source", "answered", "verdict")} | {"question": b["question"][:140]} for b in unfinished()],
                "cells": store.rows("select id,status,source,answered,json_extract(check_data,'$.by_hand') is null and coalesce(json_array_length(check_data,'$.unchecked'),0) as partly,json_extract(check_data,'$.by_hand') is not null as by_hand from answers order by answered,rowid"), "events": events}  # fmt: skip

    @app.get("/api/answer/{answer_id}", dependencies=[Depends(operator)])
    def detail(request: Request, answer_id: str) -> dict:
        found = store.one("select * from answers where id=?", answer_id)
        if not found:
            raise HTTPException(404)
        if not holds_key(request) and found["source"] == "file":
            found["person"] = "Somebody"  # a bot may know people by a name or an address
        found["check_data"] = json.loads(found["check_data"])
        found["results"] = store.rows("select release,verdict,detail,at from results where answer=? order by id", answer_id)
        found["repairs"] = [r | {"proof": json.loads(r["proof"]), "steps": json.loads(r["steps"])} for r in store.rows("select * from repairs where answer=? order by id", answer_id)]
        return found

    @app.get("/api/trace/{answer_id}", dependencies=[Depends(operator)])
    def trace(answer_id: str) -> list[dict]:
        if not store.one("select 1 from answers where id=?", answer_id):  # the file is long, so it is read only for an answer that is there
            raise HTTPException(404)
        return waterfall(answer_id, traces)

    @app.post("/api/answers", dependencies=[Depends(bot), Depends(live_run)])
    async def take_over(given: list[Given]) -> dict:
        """For a bot that already exists: it reports each answer it gives, and Putright watches over it from then on."""
        if not 0 < len(given) <= 200:
            raise HTTPException(400, "Send between 1 and 200 answers at a time.")
        if any(g.date and g.date > today() + timedelta(days=1) for g in given):  # a day of room for clocks elsewhere
            raise HTTPException(400, "An answer is dated in the future.")
        rows = [{"question": g.question, "answer": g.answer, "person": g.person, "date": (g.date or today()).isoformat(), "open": g.open} for g in given]
        took = hand_over(store, rows, releases, roots)
        read_new_ones()
        return took

    @app.get("/api/corrections", dependencies=[Depends(bot)])
    def corrections(after: int = 0) -> list[dict]:
        """Approved corrections for that bot to deliver, oldest first. Ask again with the last number it has seen."""
        return [row for row in store.outbox() if row["number"] > after]

    @app.get("/api/outbox.csv", dependencies=[Depends(operator)])
    def outbox() -> Response:
        """Approved corrections as a file, for the helpdesk that the past answers came from."""
        text = io.StringIO(newline="")
        rows = csv.DictWriter(text, ["number", "person", "question", "message", "approved", "repair"])
        rows.writeheader()
        rows.writerows({k: for_a_sheet(v) for k, v in row.items()} for row in store.outbox())
        return Response("\ufeff" + text.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="corrections.csv"'})

    async def look_now(accept: tuple[str, ...] = ()) -> dict:
        """Read the live pages. If they say something else now, that is a new version, and it is not loaded yet."""
        if work["looking"]:
            raise NoPage("The pages are being read already.")
        if work["running"]:
            raise NoPage("Answers are being tested or repaired. Look again when that is done.")
        work["looking"] = True
        try:
            unused = list(releases)[-1] not in (store.get("release"), store.get("retesting"))
            seen = await asyncio.to_thread(look, about.pages, today(), again=unused, accept=accept)
        finally:
            work["looking"] = False
        now_there = service(about.pages)["releases"]
        releases.clear()  # in the order of their days. A version made anew today may be gone again
        releases.update(now_there)
        gone_versions()
        if seen.version:
            store.event("looked", f"The live pages have changed: {seen.gone} statements are gone, {seen.new} are new.")
        for name, why in seen.failed.items():
            store.event("error", f"The last copy of {name} is kept. {why}")
        return vars(seen)

    def gone_versions() -> None:
        """A version made today can be made anew, or turn out to be no change. Answers that were given on it belong to the newest one there is."""
        for row in store.rows("select distinct release from answers"):
            if row["release"] not in releases:
                store.write("update answers set release=? where release=?", list(releases)[-1], row["release"])

    async def keep_looking() -> None:
        """On its own: look, and if something changed, re-test and repair. Approving stays with a person."""
        while True:
            try:
                try:
                    await look_now()
                except NoPage as why:
                    store.event("looked", f"Looked at the live pages. {why}")
                if store.get("release") != (newest := list(releases)[-1]):  # it may have had to wait the last time
                    await new_release(Version(version=newest))
            except HTTPException as why:
                store.event("looked", f"The live pages changed, but the re-test has to wait. {why.detail}")
            except Exception as error:  # the next look must still happen
                store.event("error", f"The look at the live pages failed: {type(error).__name__}: {str(error)[:200]}")
            await asyncio.sleep(look_every * 3600)

    @app.post("/api/look", dependencies=[Depends(operator), Depends(live_run)])
    async def look_at_the_pages(body: Shorter | None = None) -> dict:
        if not about.live:
            raise HTTPException(400, "service.json does not say where the live pages are.")
        try:
            return await look_now(tuple(body.accept) if body else ())
        except NoPage as why:
            raise HTTPException(409, str(why)) from why

    @app.post("/api/release", dependencies=[Depends(operator), Depends(live_run)])
    async def new_release(body: Version) -> dict:
        current = store.get("release")
        if work["running"]:
            raise HTTPException(409, "A re-test is already running.")
        if work["looking"]:
            raise HTTPException(409, "The live pages are being read. This takes a few seconds.")
        if work["again"]:
            raise HTTPException(409, "The agent is still working on a repair you sent back.")
        if reporting:
            raise HTTPException(409, "A person's report is being tested. This takes a minute or two.")
        if body.version not in releases or list(releases).index(body.version) <= list(releases).index(current):
            raise HTTPException(400, "Choose a later release.")
        if waiting := store.one("select count(*) as n from repairs where approval='waiting' and status in ('repaired','taken back')")["n"]:
            raise HTTPException(409, f"{waiting} corrections still wait for your decision. Approve or decline them first.")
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

    @app.post("/api/carry-on", dependencies=[Depends(operator), Depends(live_run)])
    async def carry_on_now() -> dict:
        """Take up repairs that stopped, for example because the model provider was down."""
        if work["running"] or work["again"] or reporting or not (unfinished() or unreadable):
            raise HTTPException(409, "There is nothing to carry on with, or work is already running.")
        unreadable.clear()
        carry_on()
        read_new_ones()
        return {"ok": True}

    def waiting_repair(repair_id: int) -> dict | None:
        found = store.one("select r.*, a.source from repairs r join answers a on a.id=r.answer where r.id=?", repair_id)
        return found if found and found["approval"] == "waiting" and found["after_release"] in releases and (not about.pages or found["after_release"] == store.get("release")) else None  # pages that are gone settle nothing

    def not_sent_back(repair_id: int) -> None:
        if (found := store.one("select answer from repairs where id=?", repair_id)) and found["answer"] in work["again"]:
            raise HTTPException(409, "The agent is still working on your note for this one.")

    def unfinished() -> list[dict]:
        """Broken answers with no repair yet. A person can report a break on a release not loaded here, so a repair for a later release counts as well."""
        order = {version: n for n, version in enumerate(releases)}
        handled = {r["answer"] for r in store.rows("select answer, after_release from repairs") if order.get(r["after_release"], -1) >= order[store.get("release")]}
        return [b for b in store.rows("select a.*, (select release from results r where r.answer=a.id order by r.id desc limit 1) as tested_on, (select verdict from results r where r.answer=a.id order by r.id desc limit 1) as verdict from answers a where status='broken' order by source desc, answered desc") if b["id"] not in handled]

    async def run_release(old: str, new: str, retested: bool = False) -> None:
        try:
            before, after = lab(old), lab(new)
            await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
            release = Release(before, after, releases[new], date.fromisoformat(releases[new]))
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
                    try:
                        # What it broke against is the last release it was fine on, which may be older than the one before this.
                        fine = store.one("select release from results where answer=? and verdict='fine' order by id desc", row["id"])
                        origin = lab(fine["release"] if fine and fine["release"] in releases else old)
                        await asyncio.to_thread(origin.ready)
                        when = Release(origin, after, release.published, calendar(row["source"], new, arriving=not retested))
                        await mend(store, row, details[row["id"]], when, known, watch=steps.append)
                    finally:
                        work["steps"].pop(row["id"], None)  # what is listed here is being worked on now

            for result in await asyncio.gather(*(one(b) for b in broken), return_exceptions=True):
                if isinstance(result, BaseException):
                    store.event("error", f"{type(result).__name__}: {str(result)[:200]}")
        except Exception as error:
            store.event("error", f"The re-test stopped: {type(error).__name__}: {str(error)[:200]}")
        finally:
            next_job()

    @app.post("/api/approve/{repair_id}", dependencies=[Depends(operator)])
    def approve(repair_id: int, body: Approval) -> dict:
        not_sent_back(repair_id)
        if recorded and len(body.message or "") > 6000:
            raise HTTPException(400, "Please keep it under 6,000 letters.")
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

    @app.post("/api/again/{repair_id}", dependencies=[Depends(operator), Depends(live_run)])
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

    @app.post("/api/by-hand/{answer_id}", dependencies=[Depends(operator)])
    async def by_hand(answer_id: str, body: ByHand) -> dict:
        """The operator read an answer that no line of the pages settles, or only in part, and says whether it is right."""
        row, version = store.one("select * from answers where id=? and check_kind='pages'", answer_id), store.get("release")
        if not row or not (row["status"] == "unknown" or row["status"] == "fine" and (check := json.loads(row["check_data"])).get("unchecked") and check.get("by_hand") != version) or store.one("select 1 from repairs where answer=? and after_release=? and approval!='declined'", answer_id, version):
            raise HTTPException(409, "This answer is not waiting for you to read it.")
        if work["running"].startswith("Re-testing"):
            raise HTTPException(409, "The answers are being tested on a newer version. Read it again when that is done.")
        work["checked"].pop(answer_id, None)
        if body.right:
            read_by_hand(store, row, version)
            return {"ok": True}
        live_run()
        if len(body.note) < 3:
            raise HTTPException(422, "Write what is wrong with it, so the agent knows what to look for.")
        work["again"].append(answer_id)
        work["steps"][answer_id] = []
        repair = doubted_by_hand(store, row, version, body.note)
        store.put(f"again {repair}", body.note)  # so a restart does not lose it
        background(run_again(waiting_repair(repair), body.note))
        return {"ok": True}

    async def run_again(found: dict, note: str) -> None:
        URGENT.set(True)
        try:
            async with visiting:
                row = store.one("select * from answers where id=?", found["answer"])
                detail = json.loads(store.one("select detail from results where answer=? and release=? order by id desc", found["answer"], found["after_release"])["detail"])
                before, after = lab(found["before_release"]), lab(found["after_release"])
                await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
                await mend(store, row, detail, Release(before, after, releases[found["after_release"]], calendar(found["source"], found["after_release"], arriving=True)), watch=work["steps"][found["answer"]].append, note=note)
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
