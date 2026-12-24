"""Repair real broken answers and keep everything a careful reader needs to judge the result.

    uv run python scripts/measure.py llama-index 0.13.0 dev putright            what Putright does. Needs a key and Docker
    uv run python scripts/measure.py ragas 0.2.0 all alone --tag first          the same model alone: one try, no tools, no gate, no examiner
    options: --tag NAME (the same tag goes on where it stopped)   --most N   --only THREAD ...   --hard (only answers the lookup cannot repair)
             --repeat N (each run has a file of its own: NAME, NAME-2, NAME-3)

"dev" answers may be read while building. "locked" ones are kept aside and run once, after the code is frozen.
Each case is written to .cache/runs/ as it finishes. Those files hold text from public threads, so they are never published.
"""
import argparse
import asyncio
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import measuring
from pydantic_ai import Agent, ToolOutput

from putright import settings
from putright.engine import Release, import_threads, look_up_moves, mend
from putright.libraries import LIBRARIES
from putright.message import around, rewritten
from putright.proof import Proof, Rejected, prove
from putright.repair import HOW_IT_RUNS, Outcome, Repaired
from putright.store import Store
from putright.tracing import start

REPLAYS = {"llama-index": "replay-{}", "llama-index-2024": "replay-{}", "langchain": "langchain-{}", "ragas": "ragas-{}"}
ALONE = """You repair one answer that a support bot gave in the past. A new release of the library broke it. Return corrected code for the new release:
short, complete, runnable as pasted, and it does what the person needs. `setup` creates only the stand-ins their own project would supply and
runs before the code. `check` runs after it and tests the content they need. Keep their model provider, model name, address and settings.

HOW_IT_RUNS"""

AT_ONCE, SECONDS = 3, {"putright": 1040, "alone": 60}  # for one answer. Putright: the mean of 59 repairs on 23 and 24 December 2026, most of it waiting for the model and for runs in the sealed container
parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("library", choices=list(REPLAYS))
parser.add_argument("after")
parser.add_argument("split", choices=["dev", "locked", "all"])
parser.add_argument("way", choices=["putright", "alone"])
parser.add_argument("--tag", default="")
parser.add_argument("--most", type=int, default=10_000)
parser.add_argument("--only", nargs="*", default=[])
parser.add_argument("--hard", action="store_true")
parser.add_argument("--repeat", type=int, default=1)


async def alone(answer: dict, gone: list, release: Release, about) -> dict:
    """One reply from memory. Its code then goes through the same gate, only to be scored."""
    agent = Agent(settings.model(), instructions=ALONE.replace("HOW_IT_RUNS", HOW_IT_RUNS).replace("use MODEL", f"use {about.model}"), output_type=ToolOutput(Repaired, name="repaired"), retries=2, model_settings={"temperature": 0.2, "max_tokens": 24000})
    prompt = f"Library: {about.package}. Old release: {release.before.version}. New release: {release.after.version}.\nImports the new release removed: {', '.join(':'.join(p) for p in gone)}\n\n<question>\n{answer['question'][:5000]}\n</question>\n\n<old_answer>\n{answer['body'][:6000]}\n</old_answer>"
    try:
        run = await agent.run(prompt)
    except Exception as error:
        return {"status": "no usable reply", "method": "alone", "reason": type(error).__name__, "code": "", "message": "", "proof": {}, "steps": []}
    r, why, proof = run.output, "", None
    try:
        proof = await asyncio.to_thread(prove, r.code, r.setup, r.check, release.after, gone, answer["body"], False)
    except Rejected as no:
        why = str(no)
    day = date.fromisoformat(answer["answered"][:10])
    message = rewritten(about.package, release.after.version, r.explanation, r.lost, r.code, f"{day.day} {day:%B %Y}", around(Outcome("", r, proof or Proof("not proven", release.after.version, 0, 0, [], "", [s.name for s in r.supply]), [], 0, 0)))
    return {"status": "ran" if not why else "failed", "method": "alone", "reason": why[-700:], "code": r.code, "message": message, "steps": [],
            "proof": (proof.dict() if proof else {}) | {"setup": r.setup, "check": r.check, "tokens": run.usage.total_tokens}}  # fmt: skip


def tags(name: str, repeat: int) -> list[str]:
    """The first run keeps the bare name, so an older run goes on where it stopped."""
    return [name if n == 1 else f"{name}-{n}".lstrip("-") for n in range(1, repeat + 1)]


async def main() -> None:
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    if not os.getenv("ADAPTION_API_KEY"):
        sys.exit(measuring.NO_KEY.replace(", or add --stand-in to rehearse it without one", ""))
    start()
    for tag in tags(args.tag, args.repeat):
        await one_run(args, tag)


async def one_run(args: argparse.Namespace, tag: str) -> None:
    about, began = LIBRARIES[args.library], time.time()
    versions = list(about.releases)
    old = versions[versions.index(args.after) - 1]
    rows = json.loads(Path(f"evidence/{REPLAYS[args.library].format(args.after)}.json").read_text(encoding="utf-8"))["broke"]
    rows = [a for a in rows if args.split == "all" or a["locked"] == (args.split == "locked")]
    rows = [a for a in rows if not args.only or any(f"/{n}#" in a["url"] for n in args.only)]
    threads = [t for name in about.history for t in json.loads(Path(f".cache/{name}.json").read_text(encoding="utf-8"))]
    before, after = about.lab(old), about.lab(args.after)
    await asyncio.gather(*(asyncio.to_thread(lambda x: x.ready().names(), x) for x in (before, after)))
    release = Release(before, after, about.releases[args.after], date.fromisoformat(about.releases[args.after]))
    store, known = Store(), {}
    import_threads(store, rows, threads, old, release.today)
    await asyncio.to_thread(look_up_moves, sorted({tuple(p) for a in rows for p in a["gone"]}), release, known)
    if args.hard:
        rows = [a for a in rows if not all(known.get(tuple(p)) for p in a["gone"])]
    path = Path(f".cache/runs/{args.library}-{args.after}-{args.split}-{args.way}{'-' + tag if tag else ''}.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines()} if path.exists() else set()
    rows, slots = [a for a in rows if a["id"] not in done][: args.most], asyncio.Semaphore(3)
    print(f"{len(rows)} to do, {len(done)} done before, saving to {path}. That takes about {len(rows) * SECONDS[args.way] / AT_ONCE / 3600:.1f} hours if they are like the last ones.")

    async def one(row: dict) -> None:
        async with slots:
            t, answer, gone = time.time(), store.one("select * from answers where id=?", row["id"]), [tuple(p) for p in row["gone"]]
            out = await mend(store, answer, {"gone": gone}, release, known) if args.way == "putright" else await alone(answer, gone, release, about)
            seconds = round(time.time() - t, 1)
            case = {"id": row["id"], "url": row["url"], "gone": gone, "question": answer["question"], "old": answer["body"], "seconds": seconds} | {k: out[k] for k in ("status", "method", "reason", "code", "message", "proof", "steps")}
            case["proof"].pop("tape", None)
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(case) + "\n")
            marks = (case["proof"].get("review") or {}).get("does_the_job", "")
            print(f"{time.time() - began:5.0f}s {row['url'].split('/')[-1].split('#')[0]:6} {out['status']:15} {out['method']:7} {marks:7} {seconds:6}s  {out['reason'][:200]}")

    for problem in await asyncio.gather(*(one(r) for r in rows), return_exceptions=True):
        if isinstance(problem, BaseException):
            print("ERROR", type(problem).__name__, str(problem)[:300])


if __name__ == "__main__":
    asyncio.run(main())
