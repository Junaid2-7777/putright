"""How far can the examiner be trusted? Compare its marks with the verdicts of a careful reader on the same repairs.

    uv run python scripts/check_examiner.py verdicts.json glm-5.3-flash qwen3.5-397b
    uv run python scripts/check_examiner.py verdicts.json glm-5.3-flash --repeat 3      each run stands by itself

Every mark is kept in .cache/runs/examiner.json, so a run that was stopped goes on, and a run that is there is not done again.
The reader was another AI agent that read each repair next to the library's source. No person has checked those verdicts, and the file is not published.
"""
import asyncio
import collections
import json
import sqlite3
import time
from pathlib import Path

import measuring

from putright.engine import asked
from putright.review import review, set_exam


def public_threads() -> dict[str, tuple[dict, dict]]:
    """{link of a comment: its thread and itself}"""
    return {c["url"]: (t, c) for name in ("year-2024", "answers", "langchain") for t in json.loads(Path(f".cache/{name}.json").read_text(encoding="utf-8")) for c in t["comments"]["nodes"]}


def case(label: dict, threads: dict[str, tuple[dict, dict]]) -> dict:
    db = sqlite3.connect(f"file:.cache/{'langchain' if 'chain' in label['ledger'] else 'dev'}.db?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    row = dict(db.execute("select r.*, a.question, a.url, coalesce(a.original_body, a.body) as old from repairs r join answers a on a.id=r.answer where r.id=?", (label["repair"],)).fetchone())
    proof = json.loads(row["proof"])
    question = asked(*threads[row["url"]]) if row["url"] in threads else row["question"]
    return label | {"question": question, "old": row["old"], "answer": {"message": row["message"], "setup": proof.get("setup", ""), "printed": proof.get("printed", "")}, "removed": [":".join(p) for p in proof.get("removed", [])]}


async def main() -> None:
    ask = measuring.parser(__doc__)
    ask.add_argument("verdicts", type=Path)
    ask.add_argument("models", nargs="+")
    given = ask.parse_args()
    measuring.ready(given)
    labels, threads = [v for v in json.loads(given.verdicts.read_text(encoding="utf-8")) if v["verdict"] in ("FIT", "WEAK", "UNFIT")], public_threads()
    cases, slots = [case(v, threads) for v in labels], asyncio.Semaphore(6)
    names = [model if run == 1 else f"{model}, run {run}" for run in range(1, given.repeat + 1) for model in given.models]
    measuring.announce(2 * len(cases) * len(names), f"{len(cases)} repairs, {measuring.times(len(names))}")
    kept = (measuring.REHEARSALS if given.stand_in else Path(".cache/runs")) / "examiner.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    done = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    for name in names:
        began, model = time.time(), name.partition(", run ")[0]

        before = {(r["ledger"], r["repair"]): r for r in done.get(name, []) if r["review"]}

        async def one(c: dict, name: str = name, model: str = model, before: dict = before, began: float = began) -> dict:
            if (c["ledger"], c["repair"]) in before:
                return before[c["ledger"], c["repair"]]
            async with slots:
                need = await set_exam(c["question"], c["old"], model)
                found = await review(c["question"], c["old"], c["answer"], need, c["removed"], model)
            row = {"ledger": c["ledger"], "repair": c["repair"], "reader": c["verdict"], "says": found.does_the_job if found else "none", "need": need and need.model_dump(), "review": found and found.dict()}
            done.setdefault(name, []).append(row)
            kept.write_text(json.dumps(done, indent=1), encoding="utf-8")
            print(f"{time.time() - began:5.0f} s  {name}  {c['ledger']} {c['repair']}  reader {c['verdict']}, examiner {row['says']}", flush=True)
            return row

        rows = await asyncio.gather(*(one(c) for c in cases))
        table = collections.Counter((r["reader"], r["says"]) for r in rows)
        print(f"\n{name}, {time.time() - began:.0f} s\n{'':8}" + "".join(f"{s:>8}" for s in ("yes", "partly", "no", "none")))
        for reader in ("FIT", "WEAK", "UNFIT"):
            print(f"{reader:8}" + "".join(f"{table[reader, s]:>8}" for s in ("yes", "partly", "no", "none")))
        yes = [r for r in rows if r["says"] == "yes"]
        print(f"of its {len(yes)} yes, {sum(r['reader'] == 'FIT' for r in yes)} were fit; it warned on {sum(r['says'] in ('partly', 'no') for r in rows if r['reader'] != 'FIT')} of {sum(r['reader'] != 'FIT' for r in rows)} that were not")
        done[name] = rows
        kept.write_text(json.dumps(done, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
