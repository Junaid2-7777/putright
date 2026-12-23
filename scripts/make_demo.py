"""Record the run that `putright demo` opens: the made-up Docker Hub answers, read, corrected where they were wrong, then met by the pages of February 2025.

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
from putright.store import Store
from putright.tie import read
from putright.tracing import start

ROOT = Path(__file__).resolve().parents[1]
LEDGER, TRACES = ROOT / ".cache" / "make-demo.db", ROOT / ".cache" / "make-demo-traces.jsonl"


async def record() -> None:
    about = LIBRARIES["docker-hub"]
    (old, _), (new, day) = list(about.releases.items())[:2]
    for file in (LEDGER, TRACES):
        file.unlink(missing_ok=True)
    start(TRACES)
    store, today, began = Store(LEDGER), date.fromisoformat(day), time.time()
    store.put("library", "docker-hub")
    took = hand_over(store, read(about.pages / "past-answers.csv"), old)
    store.event("imported", f"Loaded {took['taken']} past answers from past-answers.csv.")
    store.put("release", old)
    await first_reading(store, about.lab(old), about.releases[old], today, lambda a, v: print(f"{time.time() - began:5.0f}s {a['person']} {v}", flush=True))
    for row in store.rows("select id from repairs where status='repaired'"):
        store.approve(row["id"])
    release = Release(about.lab(old), about.lab(new), day, today)
    store.event("release", f"Release {new} arrived.")
    retest(store, release)
    store.put("release_before", old)
    store.put("release", new)
    turns = asyncio.Semaphore(3)

    async def one(answer: dict) -> None:
        async with turns:
            row = await mend(store, answer, json.loads(store.one("select detail from results where answer=? order by id desc", answer["id"])["detail"]), release)
            print(f"{time.time() - began:5.0f}s {answer['person']} {row['status']} {row['action']}", flush=True)

    await asyncio.gather(*(one(a) for a in store.rows("select * from answers where status='broken'")))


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
