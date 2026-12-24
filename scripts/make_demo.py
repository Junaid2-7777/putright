"""Record the run that `putright demo` opens: the made-up Docker Hub answers, read, corrected where they were wrong, then met by the pages as they stand today.

  uv run python scripts/make_demo.py      asks the models, about ten minutes; writes data/demo.db and data/demo-traces.jsonl
"""
import asyncio
import json
import re
import shutil
import sqlite3
import time
from datetime import date
from pathlib import Path

from putright.engine import Release, first_reading, hand_over, mend, retest
from putright.libraries import LIBRARIES
from putright.store import SCRIPT, Store
from putright.tie import read
from putright.tracing import start

ROOT = Path(__file__).resolve().parents[1]
LEDGER, TRACES = ROOT / ".cache" / "make-demo.db", ROOT / ".cache" / "make-demo-traces.jsonl"


async def record() -> None:
    about = LIBRARIES["demo"]
    (old, _), (new, day) = about.releases.items()
    for file in (LEDGER, TRACES):
        file.unlink(missing_ok=True)
    start(TRACES)
    store, today, began = Store(LEDGER), date.fromisoformat(day), time.time()
    store.put("library", "demo")
    took = hand_over(store, read(LIBRARIES["docker-hub"].pages / "past-answers.csv"), about.releases)
    store.event("imported", f"Loaded {took['taken']} past answers from past-answers.csv.")
    store.put("release", old)
    turns = asyncio.Semaphore(4)

    async def one(answer: dict, release: Release) -> None:
        async with turns:
            row = await mend(store, answer, json.loads(store.one("select detail from results where answer=? order by id desc", answer["id"])["detail"]), release)
            print(f"{time.time() - began:5.0f}s {answer['person']} {row['status']} {row['action']}", flush=True)

    async def every_broken_one(release: Release) -> None:
        await asyncio.gather(*(one(a, release) for a in store.rows("select * from answers where status='broken'")))

    _, unread = await first_reading(store, about.lab, about.releases, old, lambda a, v: print(f"{time.time() - began:5.0f}s {a['person']} {v}", flush=True))
    if unread:
        raise SystemExit("The model gave no reply for some answers. Run this again.")
    await every_broken_one(Release(about.lab(old), about.lab(old), about.releases[old], today))
    for row in store.rows("select id from repairs where status in ('repaired', 'taken back')"):
        store.approve(row["id"], by=SCRIPT)
    store.hand_out()  # the helpdesk of this made-up service collects them, as it would with the CSV from the desk
    release = Release(about.lab(old), about.lab(new), day, today)
    store.event("release", f"Release {new} arrived.")
    retest(store, release)
    store.put("release_before", old)
    store.put("release", new)
    await first_reading(store, about.lab, about.releases, new)  # those that had been wrong and got no correction are read again on the new page
    await every_broken_one(release)


def keep() -> None:
    """The ledger without its keys, and only the traces of these answers, without paths or names of this computer."""
    (ROOT / "data" / "demo.db").unlink(missing_ok=True)
    with sqlite3.connect(LEDGER) as made, sqlite3.connect(ROOT / "data" / "demo.db") as copy:
        made.backup(copy)
    copy = sqlite3.connect(ROOT / "data" / "demo.db")
    copy.execute("delete from settings where key in ('desk_key', 'bot_key')")
    copy.commit()
    copy.execute("vacuum")
    copy.close()
    spans = [json.loads(line) for line in TRACES.read_text(encoding="utf-8").splitlines()]
    for span in spans:
        span.pop("resource", None)
        span["attributes"] = {k: v for k, v in span["attributes"].items() if re.fullmatch(r"gen_ai\.(span\.kind|request\.model|usage\.\w+)|(input|output)\.value|session\.id", k)}
        for k in ("input.value", "output.value"):
            span["attributes"][k] = str(span["attributes"].get(k, ""))[:400]
    (ROOT / "data" / "demo-traces.jsonl").write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in spans), encoding="utf-8", newline="\n")


asyncio.run(record())
keep()
shutil.rmtree(ROOT / ".cache" / "demo", ignore_errors=True)
