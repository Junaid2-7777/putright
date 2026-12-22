"""Two pages: / where people ask and receive corrections, and /desk where an operator approves them."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import BROKEN, Release, import_threads, mend, retest
from .lab import Lab, LabDown
from .repair import Answered, answer
from .replay import load
from .settings import ROOT
from .store import Store, now

PAGES = Path(__file__).parent / "pages"
EXTRAS = ("llama-index-llms-openai", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")
RELEASES = {"0.12.52": "2025-07-29", "0.13.0": "2025-07-30", "0.14.26": "2026-12-01"}
QUESTIONS_PER_HOUR = 8


def lab(version: str) -> Lab:
    return Lab("llama-index-core", "llama_index.core", version, EXTRAS)


class Ask(BaseModel):
    question: str = Field(min_length=8, max_length=2000)


class Version(BaseModel):
    version: str


class Approval(BaseModel):
    message: str | None = Field(default=None, max_length=12000)


def create(db: Path | str, history: bool = True, start: str = "0.12.52") -> FastAPI:
    app, store = FastAPI(title="Putright", docs_url=None, redoc_url=None), Store(db)
    jobs: dict[str, dict] = {}
    work = {"running": "", "checked": {}, "steps": {}}
    keep: set[asyncio.Task] = set()
    slots = asyncio.Semaphore(3)
    app.state.store = store
    if not store.get("release"):
        store.put("release", start)
        cache = ROOT / ".cache" / "answers.json"
        if history and cache.exists():
            rows = [r for r in load(ROOT / "data" / "answers.jsonl") if r["date"] <= RELEASES[start]]
            count = import_threads(store, rows, json.loads(cache.read_text(encoding="utf-8")), start, date.fromisoformat(RELEASES[start]))
            store.event("imported", f"Loaded {count} past answers from the bot's public history.")

    def background(coroutine) -> None:
        task = asyncio.create_task(coroutine)
        keep.add(task)
        task.add_done_callback(keep.discard)

    def person(response: Response, putright: str | None = Cookie(default=None)) -> str:
        if putright and putright.startswith("visitor-") and len(putright) == 40:
            return putright
        fresh = f"visitor-{secrets.token_hex(16)}"
        response.set_cookie("putright", fresh, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 60)
        return fresh

    def operator(request: Request) -> None:
        """Only this computer may use the desk, unless a key is set and given."""
        key = os.getenv("PUTRIGHT_DESK_KEY", "")
        given = request.headers.get("x-desk-key") or request.query_params.get("key") or request.cookies.get("desk") or ""
        local = request.client is not None and request.client.host in ("127.0.0.1", "::1", "testclient") and not request.headers.get("x-forwarded-for")
        if not (secrets.compare_digest(given, key) if key else local):
            raise HTTPException(403, "The desk is for the operator.")

    @app.get("/")
    def ask_page() -> FileResponse:
        return FileResponse(PAGES / "ask.html")

    app.mount("/pages", StaticFiles(directory=PAGES), name="pages")

    @app.get("/desk", dependencies=[Depends(operator)])
    def desk_page(request: Request) -> FileResponse:
        page = FileResponse(PAGES / "desk.html")
        if key := request.query_params.get("key"):
            page.set_cookie("desk", key, httponly=True, samesite="strict")
        return page

    @app.post("/api/ask")
    async def ask(body: Ask, who: str = Depends(person)) -> dict:
        recent = [j for j in jobs.values() if j["person"] == who and time.time() - j["began"] < 3600]
        if len(recent) >= QUESTIONS_PER_HOUR:
            raise HTTPException(429, "That is a lot of questions for one hour. Please try again later.")
        job = {"id": uuid.uuid4().hex[:10], "person": who, "question": body.question, "began": time.time(), "steps": [], "state": "working", "reason": ""}
        jobs[job["id"]] = job
        background(run_question(job))
        return {"id": job["id"]}

    async def run_question(job: dict) -> None:
        version = store.get("release")
        async with slots:
            try:
                out = await answer(job["question"], lab(version), watch=job["steps"].append)
            except LabDown:
                job.update(state="failed", reason="The test lab is down, so I cannot check an answer. I would rather not guess.")
                return
            except Exception as error:
                store.event("error", f"{type(error).__name__}: {str(error)[:200]}")
                job.update(state="failed", reason="Something went wrong on our side. Your question was not answered.")
                return
        if not isinstance(out.result, Answered) or out.proof is None:
            job.update(state="failed", reason=out.result.reason)
            store.event("declined", "A question was declined because no answer could be proven.")
            return
        r = out.result
        store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body=f"{r.explanation}\n\n```python\n{r.code}\n```", answered=now()[:10], release=version,
                         check_kind="proof", check={"code": r.code, "setup": r.setup, "check": r.check, "evidence": r.evidence, "seconds": out.seconds}, thread_open=True)  # fmt: skip
        store.event("answered", f"Answered a live question; the code ran on {version}.", job["id"])
        job["state"] = "answered"

    @app.get("/api/me")
    def me(who: str = Depends(person)) -> dict:
        mine = store.rows("select id,question,coalesce(original_body,body) as body,answered,release,stays_on_old from answers where person=? and source='live' order by rowid", who)
        for a in mine:
            a["corrections"] = [d for d in store.inbox(who) if d["answer"] == a["id"]]
            for d in a["corrections"]:
                store.seen(d["id"], who)
        waiting = [{k: j[k] for k in ("id", "question", "state", "reason")} | {"steps": [s["step"] for s in j["steps"]], "seconds": round(time.time() - j["began"])} for j in jobs.values() if j["person"] == who and j["state"] != "answered"]
        return {"answers": mine, "waiting": waiting, "release": store.get("release")}

    @app.post("/api/stay/{answer_id}")
    def stay(answer_id: str, who: str = Depends(person)) -> dict:
        store.write("update answers set stays_on_old = 1 - stays_on_old where id=? and person=?", answer_id, who)
        return {"ok": True}

    @app.get("/api/desk", dependencies=[Depends(operator)])
    def desk() -> dict:
        repairs = store.rows("""select r.id,r.answer,r.method,r.status,r.action,r.action_reason,r.approval,r.reason,r.after_release,a.person,a.source,a.answered,substr(a.question,1,140) as question,
          (select seen from deliveries d where d.repair=r.id) as seen, (select sent from deliveries d where d.repair=r.id) as sent from repairs r join answers a on a.id=r.answer order by a.source desc, r.id""")  # fmt: skip
        return {"release": store.get("release"), "releases": list(RELEASES), "work": work, "repairs": repairs,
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
        if body.version not in RELEASES or list(RELEASES).index(body.version) <= list(RELEASES).index(current):
            raise HTTPException(400, "Choose a later release.")
        work.update(running=f"Re-testing on {body.version}", checked={}, steps={})
        background(run_release(current, body.version))
        return {"ok": True}

    async def run_release(old: str, new: str) -> None:
        try:
            before, after = lab(old), lab(new)
            await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
            store.event("release", f"Release {new} arrived.")
            today = date.fromisoformat(RELEASES[new])
            release = Release(before, after, RELEASES[new], today)
            await asyncio.to_thread(retest, store, release, lambda a, v: work["checked"].__setitem__(a["id"], v))
            store.put("release", new)
            broken = store.rows("select a.* from answers a where a.status=? order by a.source desc, a.answered desc", BROKEN)
            work["running"] = f"Repairing {len(broken)} answers"
            known: dict = {}

            async def one(row: dict) -> None:
                async with slots:
                    steps = work["steps"].setdefault(row["id"], [])
                    last = store.one("select detail from results where answer=? order by id desc", row["id"])
                    # Live answers were given on the real calendar, history on the replay's calendar.
                    when = release if row["source"] == "history" else Release(before, after, release.published, datetime.now().date())
                    await mend(store, row, json.loads(last["detail"]), when, known, watch=steps.append)

            for result in await asyncio.gather(*(one(b) for b in broken), return_exceptions=True):
                if isinstance(result, BaseException):
                    store.event("error", f"{type(result).__name__}: {str(result)[:200]}")
        except Exception as error:
            store.event("error", f"The re-test stopped: {type(error).__name__}: {str(error)[:200]}")
        finally:
            work["running"] = ""

    @app.post("/api/approve/{repair_id}", dependencies=[Depends(operator)])
    def approve(repair_id: int, body: Approval) -> dict:
        try:
            return {"approval": store.approve(repair_id, body.message)["approval"]}
        except (KeyError, ValueError) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/decline/{repair_id}", dependencies=[Depends(operator)])
    def decline(repair_id: int) -> dict:
        store.decline(repair_id)
        return {"ok": True}

    return app
