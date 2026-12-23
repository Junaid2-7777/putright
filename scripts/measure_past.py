"""Go over a made-up helpdesk export (data/pages/<service>/past-answers.csv) and compare with what was written down beforehand.

  uv run python scripts/measure_past.py docker-hub     writes evidence/past-docker-hub.json, keeps its ledger in .cache/past-docker-hub.db
"""
import asyncio
import json
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

from putright.engine import Release, first_reading, hand_over, mend, retest
from putright.libraries import LIBRARIES, from_pages
from putright.store import Store
from putright.tie import read

NAME = sys.argv[1]
HERE, WORDS = Path("data/pages") / NAME, {"fine": "fine", "already broken": "wrong", "unknown": "unsettled"}


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    about = LIBRARIES.get(NAME) or from_pages(HERE)
    (first, _), (second, day) = list(about.releases.items())[:2]
    path = Path(f".cache/past-{NAME}.db")
    path.unlink(missing_ok=True)
    store, began = Store(path), time.time()
    store.put("library", NAME)
    hand_over(store, read(HERE / "past-answers.csv"), about.releases)
    store.put("release", first)
    today = date.fromisoformat(day)
    _, unread = await first_reading(store, about.lab, about.releases, first, lambda a, v: print(f"{time.time() - began:5.0f}s {a['person']:11} {v}", flush=True))
    if unread:
        raise SystemExit(f"{len(unread)} answers could not be read, because the model gave no reply.")
    turns, at_once = asyncio.Semaphore(4), Release(about.lab(first), about.lab(first), about.releases[first], today)
    detail_of = lambda answer: json.loads(store.one("select detail from results where answer=? order by id desc", answer["id"])["detail"])  # noqa: E731

    async def right_away(answer: dict) -> None:
        async with turns:
            await mend(store, answer, detail_of(answer), at_once)

    await asyncio.gather(*(right_away(a) for a in store.rows("select * from answers where status='broken'")))
    first_took = time.time() - began
    with sqlite3.connect(f".cache/past-{NAME}-read.db") as copy, sqlite3.connect(path) as now:
        now.backup(copy)  # the state in which an operator would find the desk after the first reading
    table = {r["person"]: {"question": r["question"], "answer": r["body"], "january": WORDS[r["verdict"]], "why": json.loads(r["detail"]).get("error", "")} for r in store.rows("select a.person, a.question, coalesce(a.original_body, a.body) as body, r.verdict, r.detail from answers a join results r on r.answer=a.id")}
    for r in store.rows("select a.person, r.id, r.status, r.message, r.reason, r.action from repairs r join answers a on a.id=r.answer"):
        table[r["person"]]["first_correction"] = r["message"] or r["reason"]
        store.decline(r["id"])  # left alone here, so that the next step shows only what the page change did

    release = Release(about.lab(first), about.lab(second), day, today)
    retest(store, release)
    store.put("release", second)
    broken = [a for a in store.rows("select * from answers where status='broken'") if not store.one("select 1 from repairs where answer=?", a["id"])]

    async def one(answer: dict) -> None:
        async with turns:
            row = await mend(store, answer, detail_of(answer), release)
            now = "person" if row["status"] != "repaired" else "still true" if row["proof"].get("still_true") or row["proof"].get("same_for_them") else "corrected"
            table[answer["person"]] |= {"february": now, "action": row["action"], "then": row["message"] or row["reason"], "seconds": row["proof"].get("seconds")}
            print(f"{time.time() - began:5.0f}s {answer['person']:11} {now:10} {row['action']:15} {(row['message'] or row['reason'])[:260]!r}", flush=True)

    await asyncio.gather(*(one(a) for a in broken))
    right = [0, 0]
    for want in json.loads((HERE / "past-answers.expected.json").read_text(encoding="utf-8"))["rows"]:
        row = table[want["person"]]
        row.setdefault("february", "untouched")
        row |= {"expected": [want["january"], want["february"]], "as_expected": [row["january"] == want["january"], row["february"] in want["february"]]}
        right = [n + ok for n, ok in zip(right, row["as_expected"], strict=True)]
        if not all(row["as_expected"]):
            print("NOT AS EXPECTED", json.dumps(row, ensure_ascii=False)[:900])
    n = len(table)
    print(f"First reading: {right[0]} of {n} as written down, in {first_took:.0f} s. After the page changed: {right[1]} of {n}, all done after {time.time() - began:.0f} s.")
    Path(f"evidence/past-{NAME}.json").write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "note": "Made-up answers, people and dates. Expected outcomes were written before the first run.", "seconds": {"first_reading": round(first_took), "all": round(time.time() - began)}, "answers": table}, indent=1, ensure_ascii=False), encoding="utf-8")


asyncio.run(main())
