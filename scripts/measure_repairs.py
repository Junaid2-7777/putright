"""Run the real repair path on real broken answers and record what happened.

  python scripts/measure_repairs.py 0.12.52 0.13.0 dev            development cases, may be looked at while building
  python scripts/measure_repairs.py 0.12.52 0.13.0 locked         held-back cases, run after the code is frozen
  options: --only 17739 18394   --model NAME   --no-agent   --tag NAME
"""
import argparse
import asyncio
import collections
import json
import logging
import sys
import time
from datetime import date
from pathlib import Path

from putright import settings
from putright.engine import Release, import_threads, mend
from putright.lab import Lab
from putright.store import Store
from putright.tracing import start

EXTRAS = ("llama-index-llms-openai", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")
PUBLISHED = {"0.11.0": "2024-08-22", "0.12.52": "2025-07-22", "0.13.0": "2025-07-30", "0.14.26": "2026-11-13"}

parser = argparse.ArgumentParser()
parser.add_argument("before")
parser.add_argument("after")
parser.add_argument("split", choices=["dev", "locked"])
parser.add_argument("--only", nargs="*", default=[])
parser.add_argument("--model", default="")
parser.add_argument("--tag", default="")
parser.add_argument("--no-agent", action="store_true")
args = parser.parse_args()
if args.model:
    settings.MODEL = args.model


async def main() -> None:
    logging.basicConfig(filename=".cache/pace.log", format="%(asctime)s %(message)s")
    logging.getLogger("putright").setLevel(logging.DEBUG)
    start()
    rows = [a for a in json.loads(Path(f"evidence/replay-{args.after}.json").read_text(encoding="utf-8"))["broke"] if a["locked"] == (args.split == "locked")]
    rows = [a for a in rows if not args.only or any(f"/{n}#" in a["url"] for n in args.only)]
    threads = [t for name in ("year-2024", "answers") for t in json.loads(Path(f".cache/{name}.json").read_text(encoding="utf-8"))]
    today = date.fromisoformat(PUBLISHED[args.after])
    before, after = (Lab("llama-index-core", "llama_index.core", v, EXTRAS) for v in (args.before, args.after))
    await asyncio.gather(*(asyncio.to_thread(lambda x: x.ready().index(), x) for x in (before, after)))
    release, store, known, slots = Release(before, after, PUBLISHED[args.after], today), Store(), {}, asyncio.Semaphore(4)
    import_threads(store, rows, threads, args.before, today)
    began, finished = time.time(), []
    path = Path(f".cache/runs/{args.after}-{args.split}-{args.tag or time.strftime('%d%H%M')}.json")
    path.parent.mkdir(parents=True, exist_ok=True)

    def save(cases: list) -> None:
        path.write_text(json.dumps({"model": settings.MODEL, "before": args.before, "after": args.after, "split": args.split, "cases": cases}, indent=1), encoding="utf-8")

    async def one(row: dict) -> dict:
        async with slots:
            number, t = row["url"].split("/issues/")[1].split("#")[0], time.time()
            out = await mend(store, store.one("select * from answers where id=?", row["id"]), {"gone": row["gone"]}, release, known, use_agent=not args.no_agent)
            result = {"thread": number, "id": row["id"], "url": row["url"], "gone": row["gone"], "seconds": round(time.time() - t, 1)} | {k: out[k] for k in ("status", "method", "action", "reason", "code", "proof", "steps", "message")}
            finished.append(result)
            save(finished)
            print(f"{time.time() - began:5.0f}s {number} {out['status']:14} {out['method']:6} {result['seconds']:5}s {len(out['steps'])} steps  {out['reason'][:170]}", flush=True)
            return result

    done = await asyncio.gather(*(one(r) for r in rows), return_exceptions=True)
    for problem in (d for d in done if isinstance(d, BaseException)):
        print("ERROR", type(problem).__name__, str(problem)[:300])
    good = [d for d in done if isinstance(d, dict)]
    save(good)
    print(dict(collections.Counter(f"{d['status']} by {d['method']}" for d in good)), f"{len(done) - len(good)} errors, {time.time() - began:.0f} s, saved {path}")


sys.stdout.reconfigure(line_buffering=True)
asyncio.run(main())
