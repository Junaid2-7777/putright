"""Repair stored answers that a release broke, and save every step.

  python scripts/try_repair.py 17739 18394     (thread numbers; needs .cache/answers.json from import_history.py)
"""
import asyncio
import json
import re
import sys
import time
from dataclasses import asdict
from pathlib import Path

from putright.lab import Lab
from putright.repair import Case, repair

MODEL = next((a for a in sys.argv[1:] if not a.isdigit()), "")
EXTRAS = ("llama-index-llms-openai", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")
BEFORE, AFTER = (Lab("llama-index-core", "llama_index.core", v, EXTRAS) for v in ("0.12.52", "0.13.0"))


def clean(text: str) -> str:
    text = re.sub(r"(?s)<!--.*?-->|<details>.*?</details>|<sup>.*?</sup>", "", text)
    return re.split(r"\n\*To (?:continue|reply)", text)[0].strip()


async def main(numbers: list[str]) -> None:
    shift = json.loads(Path("evidence/replay-0.13.0.json").read_text(encoding="utf-8"))
    threads = {t["number"]: t for t in json.loads(Path(".cache/answers.json").read_text(encoding="utf-8"))}
    BEFORE.ready().index(), AFTER.ready().index()

    async def one(number: str):
        row = next(a for a in shift["broke"] + shift["already_bad"] if a["gone"] and f"/{number}#" in a["url"])
        thread = threads[int(number)]
        answer = next(c["body"] for c in thread["comments"]["nodes"] if c["url"] == row["url"])
        case = Case(f"{thread['title']}\n\n{clean(thread['body'] or '')}", clean(answer), [tuple(p) for p in row["gone"] + row.get("never_worked", [])], BEFORE, AFTER)
        case.watch = lambda e: print(f"{number} {e['at']:6}s turn {e['model_turn']:2} {e['tokens']:7} tok {e['step']:7} {'ok ' if e['ok'] else 'BAD'} {e['about'][:110]!r}", file=sys.stderr, flush=True)
        out = await repair(case, MODEL)
        result = {"thread": number, "url": row["url"], "status": out.status, "result": out.result.model_dump(), "proof": out.proof and asdict(out.proof), "steps": out.steps, "model": MODEL or "default", "seconds": out.seconds, "tokens": out.tokens}
        Path(".cache/repairs").mkdir(parents=True, exist_ok=True)
        Path(f".cache/repairs/{number}-{MODEL or 'default'}-{int(time.time())}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"\n##### {number}: {out.status}, {out.proof.label() if out.proof else '-'}, {out.seconds} s, {out.tokens} tokens")
        print("steps:", " > ".join(f"{s['step']}{'' if s['ok'] else ' FAILED'}" for s in out.steps))
        print(out.result.code if out.status == "repaired" else out.result.reason)
        if out.status == "repaired":
            print("--", out.result.explanation, "| lost:", out.result.lost or "nothing stated")

    for done in await asyncio.gather(*(one(n) for n in numbers), return_exceptions=True):
        if isinstance(done, BaseException):
            print("ERROR", type(done).__name__, str(done)[:600])


asyncio.run(main([a for a in sys.argv[1:] if a.isdigit()]))
