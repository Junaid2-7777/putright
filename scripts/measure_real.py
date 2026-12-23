"""Real answers that people and bots gave in public about one service, held against its pages of that day and of today.

  uv run python scripts/measure_real.py read      reads each answer on the page of its own day, then checks it on the newest page
  uv run python scripts/measure_real.py score     counts again what the ledger holds
  uv run python scripts/measure_real.py repair    lets the agent correct those the newest page no longer supports. Nothing is sent to anyone

The answers stay in .cache/real-answers, because most of their authors gave no licence to copy them. evidence/real-answers.json holds links, verdicts and counts.
What each verdict should be was written down (expected.csv) by an agent that never saw Putright run. The scoring below was written before the first run:

  own day    "still true" and "was true" should stand, "not on the page then" should be not settled, "wrong from the start" should be wrong
  today      the page agrees: leave it, or confirm it. The page contradicts it: correct it. The page is silent: take it back, or leave it to a person
  A miss is an outdated answer left alone. An answer marked "not settled" goes to a person, so it is counted apart from misses.
  A false alarm is a correction or a take-back for an answer that the newest page still supports. One that says the same in the page's new words, and changes nothing
  for the person, is stored without telling anybody. It counts as "same for them", which is as good as confirmed. (Added on 23 December, after the first set and before the next ones were read.)
"""
import asyncio
import csv
import json
import os
import subprocess
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

from putright.engine import Release, first_reading, hand_over, mend
from putright.libraries import from_pages
from putright.store import Store
from putright.tie import read

HERE, OUT = Path(os.getenv("SET", ".cache/real-answers")), Path(os.getenv("OUT", "evidence/real-answers.json"))
THEN = {"still true": "stands", "was true, no longer": "stands", "was true, page no longer says": "stands", "page no longer says": "stands", "not on the page then": "not settled", "wrong from the start": "wrong"}
WORDS = {"stands": "stands", "fine": "stands", "broken": "stands", "unknown": "not settled", "already broken": "wrong"}


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    about, ledger, began = from_pages(next(p for p in (HERE / "pages").iterdir() if p.is_dir())), HERE / os.getenv("LEDGER", "ledger.db"), time.time()
    before, last = list(about.releases)[-2:]
    if sys.argv[1] == "read":
        store = Store(ledger)
        if store.get("release"):
            raise SystemExit("This set was read before. A first run happens once. Move the ledger away to read it again.")
        store.put("library", about.name)
        hand_over(store, read(HERE / "answers.csv"), about.releases)
        store.put("release", last)
        _, unread = await first_reading(store, about.lab, about.releases, last, lambda a, v: print(f"{time.time() - began:5.0f}s {a['person']:11} {a['release']:11} {v}", flush=True))
        for _ in range(3):  # no reply is not a verdict
            if unread:
                _, unread = await first_reading(store, about.lab, about.releases, last)
        print(len(unread), "without a reply")
    elif sys.argv[1] == "score":  # what stands in the ledger, counted again. No model is asked
        store = Store(ledger)
    else:
        store = Store(ledger)
        turns, release = asyncio.Semaphore(6), Release(about.lab(before), about.lab(last), about.releases[last], date.fromisoformat(about.releases[last]))

        async def one(answer: dict) -> None:
            async with turns:
                detail = json.loads(store.one("select detail from results where answer=? order by id desc", answer["id"])["detail"])
                row = await mend(store, answer, detail, release)
                print(f"{time.time() - began:5.0f}s {answer['person']:11} {row['status']:14} {(row['message'] or row['reason'])[:200]!r}", flush=True)

        done = {r["answer"] for r in store.rows("select answer from repairs")}
        await asyncio.gather(*(one(a) for a in store.rows("select * from answers where status='broken'") if a["id"] not in done))

    want = {r["url"]: r for r in csv.DictReader((HERE / "expected.csv").open(encoding="utf-8-sig"))}
    given = {(r["person"], r["question"], r["answer"]): r for r in csv.DictReader((HERE / "answers.csv").open(encoding="utf-8-sig"))}
    rows, tally = [], Counter()
    for a in store.rows("select * from answers order by answered, rowid"):
        link = given[a["person"], a["question"], a["original_body"] or a["body"]]["url"]
        verdicts, fix = store.rows("select release, verdict from results where answer=? order by id", a["id"]), store.one("select * from repairs where answer=? order by id desc", a["id"])
        then, now = (lambda c: c.get("own_day") or c.get("standing", ""))(json.loads(a["check_data"])), verdicts[-1]["verdict"] if verdicts else "no reply"
        proof = json.loads(fix["proof"]) if fix else {}
        did = "left alone" if now == "fine" else "not settled" if now == "unknown" else now if not fix else "confirmed" if proof.get("still_true") else "same for them" if proof.get("same_for_them") else {"repaired": "corrected", "taken back": "taken back"}.get(fix["status"], "for a person")
        if did in ("left alone", "confirmed", "same for them") and json.loads(a["check_data"]).get("unchecked"):
            did = "partly checked"  # the desk names the amounts nobody could check, so a person looks at them
        should, page = THEN[want[link]["verdict"]], want[link]["today"]
        kept = did in ("left alone", "confirmed", "same for them")
        result = "open" if did in ("partly checked", "not settled", "for a person", "no reply") else "right" if kept == (page == "agrees") else "false alarm" if page == "agrees" else "miss"
        rows.append({"url": link, "kind": given[a["person"], a["question"], a["original_body"] or a["body"]]["kind"], "date": a["answered"], "page": a["release"], "own_day": WORDS.get(then, then), "own_day_expected": should, "today": did, "page_of_today": page, "sure": want[link]["sure"], "result": result})
        tally[f"own day: {should}, found {WORDS.get(then, then)}"] += 1
        tally[f"today: page {page}, {did}"] += 1
        tally[f"result: {result}"] += 1
    for name, n in sorted(tally.items()):
        print(f"{n:4} {name}")
    commit = os.getenv("COMMIT") or subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    kept = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    kept[sys.argv[1]] = {"date": time.strftime("%Y-%m-%d"), "commit": commit, "seconds": round(time.time() - began), "counts": dict(sorted(tally.items())), "answers": rows}
    OUT.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")


asyncio.run(main())
