"""Go over a made-up helpdesk export (data/pages/<service>/past-answers.csv) and compare with what was written down beforehand.

    uv run python scripts/measure_past.py docker-hub               a new file evidence/past-docker-hub-<day>.json. The ledger of each run stays in .cache/past-docker-hub-1.db
    uv run python scripts/measure_past.py docker-hub --repeat 3    each run stands in the result by itself
"""
import asyncio
import json
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

import measuring

from putright.engine import Release, first_reading, hand_over, mend, retest
from putright.libraries import LIBRARIES, from_pages
from putright.store import Store
from putright.tie import read

PAGES, WORDS = Path("data/pages"), {"fine": "fine", "already broken": "wrong", "unknown": "unsettled"}


async def one_run(name: str, path: Path) -> dict:
    """path: the ledger of this run. It begins empty."""
    here = PAGES / name
    about = LIBRARIES.get(name) or from_pages(here)
    (first, _), (second, day) = list(about.releases.items())[:2]
    path.unlink(missing_ok=True)
    store, began = Store(path), time.time()
    store.put("library", name)
    hand_over(store, read(here / "past-answers.csv"), about.releases)
    store.put("release", first)
    today = date.fromisoformat(day)
    _, unread = await first_reading(store, about.lab, about.releases, first, lambda a, v: print(f"{time.time() - began:5.0f}s {a['person']:11} {v}", flush=True))
    if unread:
        sys.exit(f"{len(unread)} answers could not be read, because the model gave no reply.")
    turns, at_once = asyncio.Semaphore(4), Release(about.lab(first), about.lab(first), about.releases[first], today)
    detail_of = lambda answer: json.loads(store.one("select detail from results where answer=? order by id desc", answer["id"])["detail"])  # noqa: E731

    async def right_away(answer: dict) -> None:
        async with turns:
            await mend(store, answer, detail_of(answer), at_once)

    await asyncio.gather(*(right_away(a) for a in store.rows("select * from answers where status='broken'")))
    first_took = time.time() - began
    with sqlite3.connect(path.with_name(f"{path.stem}-read.db")) as copy, sqlite3.connect(path) as now:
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
    for want in json.loads((here / "past-answers.expected.json").read_text(encoding="utf-8"))["rows"]:
        row = table[want["person"]]
        row.setdefault("february", "untouched")
        row |= {"expected": [want["january"], want["february"]], "as_expected": [row["january"] == want["january"], row["february"] in want["february"]]}
        right = [n + ok for n, ok in zip(right, row["as_expected"], strict=True)]
        if not all(row["as_expected"]):
            print("NOT AS EXPECTED", json.dumps(row, ensure_ascii=False)[:900])
    n = len(table)
    print(f"First reading: {right[0]} of {n} as written down, in {first_took:.0f} s. After the page changed: {right[1]} of {n}, all done after {time.time() - began:.0f} s.")
    return {"seconds": {"first_reading": round(first_took), "all": round(time.time() - began)}, "as_expected": {"first_reading": right[0], "after_the_change": right[1], "of": n}, "answers": table}


async def main() -> None:
    ask = measuring.parser(__doc__)
    ask.add_argument("service", choices=sorted(p.parent.name for p in PAGES.glob("*/past-answers.expected.json")))
    given = ask.parse_args()
    measuring.ready(given)
    out, about = measuring.result_file(given, f"past-{given.service}"), measuring.made_with(given) | {"command": measuring.command("measure_past")}
    many = len(read(PAGES / given.service / "past-answers.csv"))
    # When the outcomes were written, and which answers were changed since, differs from service to service
    written = json.loads((PAGES / given.service / "past-answers.expected.json").read_text(encoding="utf-8"))["about"]
    # Almost every answer gets one repair in the whole run: it was wrong from the start, or the new page breaks it
    measuring.announce(given.repeat * many * (measuring.EACH["reading"] + measuring.EACH["repair"]), f"{many} past answers, {measuring.times(given.repeat)}")
    ledgers = measuring.REHEARSALS if given.stand_in else Path(".cache")
    ledgers.mkdir(parents=True, exist_ok=True)
    runs = [await one_run(given.service, ledgers / f"past-{given.service}-{n + 1}.db") for n in range(given.repeat)]
    spread = {k: measuring.spread([r["as_expected"][k] for r in runs]) | {"of": runs[0]["as_expected"]["of"]} for k in ("first_reading", "after_the_change")}
    print(f"\nFirst reading as written down: {measuring.in_words(spread['first_reading'])} of {many}. After the page changed: {measuring.in_words(spread['after_the_change'])} of {many}.")
    # The first run stands where the only one stood in older results
    measuring.save(out, about | {"note": "Made-up answers, people and dates.", "about_the_answers": written, "spread": spread, **runs[0], "runs_after_the_first": runs[1:]})


if __name__ == "__main__":
    asyncio.run(main())
