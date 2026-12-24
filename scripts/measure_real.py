"""Real answers that people and bots gave in public about one service, held against its pages of that day and of today.

  uv run python scripts/measure_real.py read      reads each answer on the page of its own day, then checks it on the newest page
  uv run python scripts/measure_real.py repair    lets the agent correct those the newest page no longer supports. Nothing is sent to anyone
  uv run python scripts/measure_real.py score     counts again what the ledger holds. No model is asked
  ... read --repeat 3, then repair --repeat 3     a ledger for each run: ledger.db, ledger-2.db, ledger-3.db

The answers stay in .cache/real-answers, because most of their authors gave no licence to copy them. The result, evidence/real-answers-<day>.json, holds verdicts and counts, without links.
SET=.cache/real-answers-4 names another set, OUT=real-answers-fly-io the name of its result, and LEDGER=second.db another ledger.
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
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import measuring

from putright.engine import Release, first_reading, hand_over, mend
from putright.libraries import from_pages
from putright.store import Store
from putright.tie import read

HERE, OUT = Path(os.getenv("SET", ".cache/real-answers")), Path(os.getenv("OUT", "real-answers")).stem
THEN = {"still true": "stands", "was true, no longer": "stands", "was true, page no longer says": "stands", "page no longer says": "stands", "not on the page then": "not settled", "wrong from the start": "wrong"}
WORDS = {"stands": "stands", "fine": "stands", "broken": "stands", "unknown": "not settled", "already broken": "wrong"}


def ledger_of(run: int, given) -> Path:
    """A rehearsal has ledgers of its own, so it cannot use up the first run of a set."""
    first = Path(os.getenv("LEDGER", "ledger.db"))
    return (measuring.REHEARSALS if given.stand_in else HERE) / f"{HERE.name + '-' if given.stand_in else ''}{first.stem}{f'-{run + 1}' if run else ''}{first.suffix}"


async def one_run(step: str, ledger: Path) -> dict:
    about, began = from_pages(next(p for p in (HERE / "pages").iterdir() if p.is_dir())), time.time()
    before, last = list(about.releases)[-2:]
    if step == "read":
        store = Store(ledger)
        if store.get("release"):
            sys.exit(f"This set was read before, into {ledger}. A first run happens once. Name another ledger with LEDGER=... to read it again.")
        store.put("library", about.name)
        hand_over(store, read(HERE / "answers.csv"), about.releases)
        store.put("release", last)
        _, unread = await first_reading(store, about.lab, about.releases, last, lambda a, v: print(f"{time.time() - began:5.0f}s {a['person']:11} {a['release']:11} {v}", flush=True))
        for _ in range(3):  # no reply is not a verdict
            if unread:
                _, unread = await first_reading(store, about.lab, about.releases, last)
        print(len(unread), "without a reply")
    elif step == "score":  # what stands in the ledger, counted again. No model is asked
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
        rows.append({"kind": given[a["person"], a["question"], a["original_body"] or a["body"]]["kind"], "date": a["answered"][:7], "page": a["release"], "own_day": WORDS.get(then, then), "own_day_expected": should, "today": did, "page_of_today": page, "sure": want[link]["sure"], "result": result})
        tally[f"own day: {should}, found {WORDS.get(then, then)}"] += 1
        tally[f"today: page {page}, {did}"] += 1
        tally[f"result: {result}"] += 1
    for name, n in sorted(tally.items()):
        print(f"{n:4} {name}")
    return {"date": time.strftime("%Y-%m-%d"), "seconds": round(time.time() - began), "counts": dict(sorted(tally.items())), "answers": rows}


def requests(step: str, ledgers: list[Path]) -> float:
    """About how many this step takes. For the repairs the ledgers know it."""
    if step == "read":
        return len(ledgers) * measuring.EACH["reading"] * sum(1 for _ in csv.DictReader((HERE / "answers.csv").open(encoding="utf-8-sig")))
    broken = "select count(*) as n from answers where status='broken' and id not in (select answer from repairs)"
    return measuring.EACH["repair"] * sum(Store(ledger).one(broken)["n"] for ledger in ledgers)


async def main() -> None:
    ask = measuring.parser(__doc__)
    ask.add_argument("step", choices=["read", "repair", "score"])
    given = ask.parse_args()
    if not (HERE / "answers.csv").exists():
        sys.exit(f"There is no {HERE.as_posix()}/answers.csv. The texts of these public answers have no licence to be copied, so they do not come with the code.")
    if given.step == "score" and not given.stand_in:
        sys.stdout.reconfigure(encoding="utf-8")
    else:
        measuring.ready(given)
    ledgers = [ledger_of(n, given) for n in range(given.repeat)]
    if given.step != "read" and (lacking := [str(ledger) for ledger in ledgers if not ledger.exists()]):
        sys.exit(f"Not read yet: {', '.join(lacking)}. Start with the step read.")
    ledgers[0].parent.mkdir(parents=True, exist_ok=True)
    out, about = measuring.result_file(given, OUT), measuring.made_with(given) | {"command": measuring.command("measure_real")}
    if given.step != "score":
        measuring.announce(requests(given.step, ledgers), f"{given.step}, {measuring.times(given.repeat)}")
    runs = [await one_run(given.step, ledger) for ledger in ledgers]
    if given.repeat > 1:
        spread = {name: measuring.spread([r["counts"].get(name, 0) for r in runs]) for name in sorted({k for r in runs for k in r["counts"] if k.startswith("result: ")})}
        print("\n".join(f"{name}: {measuring.in_words(found)}" for name, found in spread.items()))
        about["spread"] = spread
    # The first run stands under the name of its step, as in the older results
    measuring.save(out, about | {given.step: runs[0], "runs_after_the_first": runs[1:]})


if __name__ == "__main__":
    asyncio.run(main())
