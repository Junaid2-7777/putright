"""Would the second model stop a repair that a careful reader calls unfit? The 24 repairs of ragas 0.2.0 again, through its closed questions.

    uv run python scripts/measure_reader.py --look              what the program itself can say about each repair. No key, a second
    uv run python scripts/measure_reader.py                     NEEDS A KEY for the second model, about 50 calls
    uv run python scripts/measure_reader.py qwen3.5-397b        the same with another second model
    uv run python scripts/measure_reader.py --repeat 3          each run stands in the result by itself

On 24 December the second model, asked one open question, said yes to 6 of the 7 unfit repairs. The verdicts are in evidence/repairs-ragas-0.2.0.json:
two AI agents read each repair beside the source of both releases, and no person has checked them. The questions were rewritten with these
verdicts in view, so a good result here is a regression test and no estimate. New repairs were tried on 26 December: evidence/blind-attacks-2026-12-26-2.json.
Each start writes a new file, evidence/reader-ragas-0.2.0-<day>.json.
"""
from __future__ import annotations

import asyncio
import collections
import json
import re
import sys
from pathlib import Path

import measuring

from putright import claims
from putright.review import facts, review, set_exam
from putright.settings import REVIEWER

VERDICTS = Path("evidence/repairs-ragas-0.2.0.json")
REPAIRS = Path(".cache/runs/ragas-0.2.0-all-putright-first.jsonl")  # what each message said. Not published: it holds what people wrote on GitHub


def cases(verdicts: list[dict], repairs: list[dict]) -> list[dict]:
    """The repairs a reader marked, with everything the second model gets to see."""
    read = {v["id"]: v for v in verdicts if v.get("verdict") in ("FIT", "WEAK", "UNFIT")}
    found = []
    for r in (r for r in repairs if r["id"] in read and r["code"]):
        proof = r["proof"]
        lost = re.sub(r"(?s)```.*?```", "", r["message"])
        answer = {"message": r["message"], "code": r["code"], "setup": proof.get("setup", ""), "printed": proof.get("printed", ""), "said": proof.get("said", []), "dropped": proof.get("dropped", []), "not_run": proof.get("not_run", []),
                  "less": claims.less_work(r["code"], r["old"], lost), "changed": claims.changed(r["code"], r["old"], lost) + [f'this text is gone or reworded: "{t}"' for t in claims.reworded(r["code"], r["old"])]}  # fmt: skip
        found.append({"id": r["id"], "reader": read[r["id"]]["verdict"], "said_before": read[r["id"]]["second_model"], "question": r["question"], "old": r["old"], "answer": answer, "removed": [":".join(p) for p in r["gone"]]})
    return found


def table(rows: list[dict], key: str) -> str:
    count = collections.Counter((r["reader"], r[key]) for r in rows)
    said = [s for s in ("yes", "partly", "no", "none") if any(count[v, s] for v in ("FIT", "WEAK", "UNFIT"))]
    return "\n".join([f"{'':8}" + "".join(f"{s:>8}" for s in said)] + [f"{v:8}" + "".join(f"{count[v, s]:>8}" for s in said) for v in ("FIT", "WEAK", "UNFIT")])


async def main() -> None:
    ask = measuring.parser(__doc__)
    ask.add_argument("model", nargs="?", default=REVIEWER)
    ask.add_argument("--look", action="store_true", help="only what the program itself can say. No model is asked")
    given = ask.parse_args()
    if given.look:
        sys.stdout.reconfigure(encoding="utf-8")
    else:
        measuring.ready(given)
    if not REPAIRS.exists():
        sys.exit(f"There is no {REPAIRS.as_posix()}. It holds what people wrote on GitHub, so it does not come with the code.")
    todo = cases(json.loads(VERDICTS.read_text(encoding="utf-8"))["cases"], [json.loads(line) for line in REPAIRS.read_text(encoding="utf-8").splitlines()])
    print(f"{len(todo)} repairs. What the second model said on 24 December:\n{table(todo, 'said_before')}\n")
    if given.look:
        for c in todo:
            print(f"{c['id']}  {c['reader']}\n{facts(c['answer'] | {'same': claims.had_already(c['answer']['code'], c['question'])}, []) or '- nothing'}")
        return
    out, about, name, turns = measuring.result_file(given, "reader-ragas-0.2.0"), measuring.made_with(given) | {"command": measuring.command("measure_reader")}, given.model, asyncio.Semaphore(4)
    measuring.announce(2 * len(todo) * given.repeat, f"{len(todo)} repairs, {measuring.times(given.repeat)}")

    async def one(c: dict) -> dict:
        async with turns:
            need = await set_exam(c["question"], c["old"], name)
            found = await review(c["question"], c["old"], c["answer"], need, c["removed"], name)
        row = {"id": c["id"], "reader": c["reader"], "said_before": c["said_before"], "says": found.does_the_job if found else "none", "need": need and need.model_dump(), "review": found and found.dict()}
        print(f"{c['id']}  reader {c['reader']:6} says {row['says']:7} {', '.join(found.found) if found else ''}")
        return row

    runs = []
    for _ in range(given.repeat):
        runs.append(rows := await asyncio.gather(*(one(c) for c in todo)))
        if all(r["says"] == "none" for r in rows):
            sys.exit("The second model gave no reply at all. Nothing was written.")
        show(name, rows)
    # The quotes in a review are words people wrote on GitHub, so only the marks are published.
    kept = [[{k: r[k] for k in ("id", "reader", "said_before", "says")} | {"faults": sorted((r["review"] or {}).get("found", {}))} for r in rows] for rows in runs]
    measuring.save(out, about | {"second_model": name, "rows": kept[0], "runs_after_the_first": kept[1:]})


def show(name: str, rows: list[dict]) -> None:
    unfit, fit = [r for r in rows if r["reader"] == "UNFIT"], [r for r in rows if r["reader"] == "FIT"]
    print(f"\n{name} with closed questions:\n{table(rows, 'says')}")
    print(f"Unfit and still a yes: {sum(r['says'] == 'yes' for r in unfit)} of {len(unfit)} (before: {sum(r['said_before'] == 'yes' for r in unfit)}). Fit and stopped: {sum(r['says'] == 'no' for r in fit)} of {len(fit)}.")


if __name__ == "__main__":
    asyncio.run(main())
