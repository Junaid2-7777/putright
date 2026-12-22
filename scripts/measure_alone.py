"""The comparison: the same model repairs the same answers from memory, in one try, with no tools and no gate.
Its code then goes through the same proof, only to be scored.

  python scripts/measure_alone.py 0.12.52 0.13.0 dev [--model NAME]
"""
import argparse
import asyncio
import collections
import json
import re
import time
from pathlib import Path

from pydantic_ai import Agent, ToolOutput

from putright import settings
from putright.engine import clean
from putright.lab import Lab
from putright.proof import Rejected, prove
from putright.repair import Repaired
from putright.rewrite import tidy

EXTRAS = ("llama-index-llms-openai", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")
ASK = """You repair one answer that a support bot gave in the past. A new release of the library broke it. Return corrected code for the
new release. `code` is short, complete and runnable. `setup` creates stand-ins for the person's own data and runs before the code.
`check` runs after it and holds at least one assert about an object the code created. When a model is needed, use OpenAI(model="gpt-4o")
from llama_index.llms.openai. Put awaits inside `async def main()` that returns what matters, and end the code
with `result = asyncio.run(main())`. `check` sees only top-level names such as `result`. Calls to OpenAI reach a stand-in that asks for each
tool once and then replies "stub reply". Every line of `code` must really run. No try/except, no patching, no faking of library classes."""

parser = argparse.ArgumentParser()
parser.add_argument("before")
parser.add_argument("after")
parser.add_argument("split", choices=["dev", "locked"])
parser.add_argument("--model", default="")
args = parser.parse_args()


async def main() -> None:
    broke = json.loads(Path(f"evidence/replay-{args.after}.json").read_text(encoding="utf-8"))["broke"]
    rows = [a for a in broke if a["locked"] == (args.split == "locked")]
    comments = {c["url"]: (t, c) for name in ("year-2024", "answers") for t in json.loads(Path(f".cache/{name}.json").read_text(encoding="utf-8")) for c in t["comments"]["nodes"]}
    after, slots, began = Lab("llama-index-core", "llama_index.core", args.after, EXTRAS).ready(), asyncio.Semaphore(5), time.time()
    agent = Agent(settings.model(args.model), instructions=ASK, output_type=ToolOutput(Repaired, name="repaired"), retries=2, model_settings={"temperature": 0.2, "max_tokens": 24000})

    async def one(row: dict) -> dict:
        thread, comment = comments[row["url"]]
        prompt = (f"Library: llama-index-core. Old release: {args.before}. New release: {args.after}.\nImports the new release removed: {', '.join(':'.join(p) for p in row['gone'])}\n\n"
                  f"<question>\n{thread['title']}\n\n{clean(thread['body'])[:3000]}\n</question>\n\n<old_answer>\n{clean(comment['body'])[:6000]}\n</old_answer>")  # fmt: skip
        async with slots:
            try:
                out = (await agent.run(prompt)).output
            except Exception as error:
                return {"thread": thread["number"], "ran": False, "why": f"no usable reply: {type(error).__name__}"}
            out.code = tidy(out.code, out.check)
            try:
                await asyncio.to_thread(prove, out.code, out.setup, out.check, after, [tuple(p) for p in row["gone"]])
                why = ""
            except Rejected as no:
                why = str(no)
            return {"thread": thread["number"], "ran": not why, "why": why[-700:], "code": out.code}

    done = await asyncio.gather(*(one(r) for r in rows))

    def kind(d: dict) -> str:
        if d["ran"]:
            return "ran"
        return "import does not exist" if re.search(r"do not work on|still imports|ImportError|ModuleNotFound", d["why"]) else "other refusal or crash"

    counts = dict(collections.Counter(kind(d) for d in done))
    path = Path(f".cache/runs/alone-{args.after}-{args.split}-{(args.model or settings.MODEL).split('-')[0]}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": args.model or settings.MODEL, "counts": counts, "cases": done}, indent=1), encoding="utf-8")
    for d in done:
        print(d["thread"], kind(d), "|", re.sub(r"\s+", " ", d["why"])[-170:])
    print(args.model or settings.MODEL, counts, f"{time.time() - began:.0f} s")


asyncio.run(main())
