"""How long answers are kept. PUTRIGHT_KEEP_DAYS in .env is a number of days. What is closed and older than that is deleted with everything that belongs to it, at the start and once a day. Empty means for ever."""
from __future__ import annotations

import asyncio
import os
import re
from datetime import timedelta

from .forget import forget, forget_runs
from .owed import still_owed
from .shared import Shared
from .store import how_many, today
from .work import next_job

DAY = 24 * 60 * 60
SOMEBODY = "somebody whose answers were too old"  # forget() goes by a name, so what leaves gets this one first. If the program stops in between, the next time finishes it


def days() -> int:
    """0 stands for: for ever. Anything that is no number of days stops the program, because it would keep what somebody wants gone."""
    said = os.getenv("PUTRIGHT_KEEP_DAYS", "").strip()
    if said and not re.fullmatch(r"[1-9][0-9]{0,4}", said):
        raise SystemExit(f"PUTRIGHT_KEEP_DAYS is {said!r}. It has to be a whole number of days, at least 1. Leave it empty to keep every answer.")
    return int(said or 0)


def _first_day_kept(limit: int) -> str:
    return (today() - timedelta(days=limit)).isoformat()


def _still_open(here: Shared) -> set[str]:
    """Answers and questions about which somebody still has to do something: the operator, the bot, or this program."""
    store, work = here.store, here.work
    waiting = {r["answer"] for r in here.repairs_shown() if r["approval"] == "waiting" and not r["blocked"]}
    asked = {i for q in store.rows("select id, answer from questions where state in ('open', 'working')") for i in (q["id"], q["answer"]) if i}
    letters = {letter["answer"] for letter in store.outbox() if letter["collected"] is None}
    reports = {r["key"].split(" ", 1)[1] for r in store.rows("select key from settings where key like 'report %' and value!=''")}
    talking = {a["id"] for a in store.rows("select id from answers where source!='live' and thread_open and open_known")}  # nothing ever closes an answer on our own page, so there only its age counts
    owed = {r["answer"] for same in still_owed(store) for r in same}
    return waiting | asked | letters | reports | talking | owed | {a["id"] for a in (*here.to_read(), *here.unfinished())} | here.reporting | {*work["again"], *work["steps"], *here.jobs}


def too_old(here: Shared, limit: int) -> tuple[list[str], list[str], int]:
    """The closed answers, the closed questions that nobody answered, and how many are as old and still open. The age counts from the last thing that happened between the person and us: an answer, a letter, an objection or our reply to it."""
    old = here.store.rows("""select * from (
        select id, 1 as answer, max(substr(answered, 1, 10),
          coalesce((select max(substr(max(d.sent, coalesce(d.seen, ''), coalesce(d.collected, '')), 1, 10)) from deliveries d join repairs r on r.id=d.repair where r.answer=a.id), ''),
          coalesce((select max(substr(max(q.asked, coalesce(q.replied, '')), 1, 10)) from questions q where q.answer=a.id or q.id=a.id), '')) as last from answers a
        union all select id, 0, substr(max(asked, coalesce(replied, '')), 1, 10) from questions where kind='question' and id not in (select id from answers)) where last<?""", _first_day_kept(limit))  # fmt: skip
    still = _still_open(here) if old else set()
    closed = [row for row in old if row["id"] not in still]
    return [r["id"] for r in closed if r["answer"]], [r["id"] for r in closed if not r["answer"]], len(old) - len(closed)


def delete_old(here: Shared, limit: int) -> None:
    store = here.store
    answers, questions, _ = too_old(here, limit)
    if not answers and not questions:
        return
    forget_runs(here.traces, [*answers, *questions])  # first, because afterwards nobody knows which runs were theirs
    with store.lock:
        now_old = too_old(here, limit)  # somebody may have come back to one of them meanwhile
        answers, questions = ([i for i in before if i in {*now}] for before, now in zip((answers, questions), now_old[:2], strict=True))
        with store.db as db:
            db.executemany("update answers set person=? where id=?", [(SOMEBODY, i) for i in answers])
            db.executemany("update questions set person=? where id=?", [(SOMEBODY, i) for i in questions])
        forget(store, SOMEBODY)
    for i in (*answers, *questions):
        here.work["checked"].pop(i, None)
        here.unreadable.discard(i)
    if gone := " and ".join(how_many(len(some), what) for some, what in ((answers, "closed answer"), (questions, "closed question")) if some):
        left = now_old[2]
        store.event("deleted", f"Deleted {gone} older than {how_many(limit, 'day')}, as PUTRIGHT_KEEP_DAYS says."
                    + (f" {left} as old {'stays' if left == 1 else 'stay'}, because something about {'it' if left == 1 else 'them'} is still open." if left else ""))  # fmt: skip


def tidy(here: Shared, limit: int) -> None:
    """A file that another program holds open is no reason not to start. It is said, and tried again the next day."""
    try:
        delete_old(here, limit)
    except Exception as error:
        here.store.event("error", f"Old answers could not be deleted: {type(error).__name__}: {str(error)[:200]}")


async def every_day(here: Shared, limit: int) -> None:
    while True:
        await asyncio.sleep(DAY)
        while here.work["running"] or here.work["again"] or here.work["looking"] or here.reporting or here.jobs:
            await asyncio.sleep(1)
        here.work["running"] = "Deleting old answers"
        await asyncio.to_thread(tidy, here, limit)
        next_job(here)  # what came in meanwhile


def without_old(here: Shared, rows: list[dict]) -> list[dict]:
    """Past answers as a file or a bot hands them over. One that would be deleted at once is not taken in, else the same file would bring it back at every start, and a model would read it each time.
    One that the ledger holds passes, because the bot may be saying that its conversation is over."""
    limit = 0 if here.recorded else days()
    if not limit or not (old := [r for r in rows if r["date"][:10] < _first_day_kept(limit) and not r.get("open")]):
        return rows
    known = {tuple(r.values()) for r in here.store.rows("select person, answered, question, coalesce(original_body, body) as first from answers where source='file'")}
    leave = {id(r) for r in old if (r["person"], r["date"], r["question"], r["answer"]) not in known}
    return [r for r in rows if id(r) not in leave]
