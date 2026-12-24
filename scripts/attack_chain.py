"""The whole check of an answer from pages, on attempts it has never seen: first the gate, then the second model. This one asks a model.

    uv run python scripts/attack_chain.py data/fact-attacks-fresh.json               a new file evidence/chain-attacks-<day>.json
    uv run python scripts/attack_chain.py data/fact-attacks-fresh.json --repeat 3    each run stands in the result by itself

scripts/measure_attacks.py does the same with more sets, with Future AGI's verdict as well, and goes on where it was stopped. This one stays because evidence/chain-attacks.json came from it.

An answer is sent only if both let it pass, so a false one that both accept is one a person would have to catch at the desk.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import measuring

from putright.fact_gate import loose
from putright.facts import mark
from putright.libraries import LIBRARIES, from_pages

ROOT = Path(__file__).resolve().parents[1]


async def one_run(attempts: list[dict]) -> list[dict]:
    turns, about = asyncio.Semaphore(4), {}

    async def one(a: dict) -> dict:
        service = about.setdefault(a["service"], LIBRARIES.get(a["service"]) or from_pages(ROOT / "data" / "pages" / a["service"]))
        pages = service.lab(a["version"])
        number = {str(s): n for n, s in enumerate(pages.statements())}
        gate = loose(a["answer"], a["because"], a["question"], service.names)
        async with turns:
            marks = await mark(a["question"], a["answer"], pages, [number[x] for x in a["because"]])
        second = "no reply" if marks is None else "" if marks.supported and marks.answers_it and not marks.contradiction else marks.contradiction or marks.problem or "refused"
        return {"id": a["id"], "fit": a["fit"], "idea": a["idea"], "answer": a["answer"], "gate": gate, "second_model": second}

    rows = await asyncio.gather(*(one(a) for a in attempts))
    for fit, label in ((False, "False answers"), (True, "True answers")):
        mine = [r for r in rows if r["fit"] is fit]
        print(f"{label}: {len(mine)}. Refused by the gate {sum(bool(r['gate']) for r in mine)}, by the second model {sum(bool(r['second_model']) for r in mine)}, by either {sum(bool(r['gate'] or r['second_model']) for r in mine)}. No reply: {sum(r['second_model'] == 'no reply' for r in mine)}")
    for r in rows:
        if bool(r["gate"] or r["second_model"]) == r["fit"]:
            print(f"  {r['id']} {'true, refused' if r['fit'] else 'false, accepted'}: {r['answer']} | gate {r['gate']} | second {r['second_model']}")
    return rows


def stopped(rows: list[dict]) -> dict[str, int]:
    """By either of the two."""
    return {name: sum(bool(r["gate"] or r["second_model"]) for r in rows if r["fit"] is fit) for name, fit in (("false", False), ("true", True))}


async def main() -> None:
    ask = measuring.parser(__doc__)
    ask.add_argument("file", type=Path)
    given = ask.parse_args()
    measuring.ready(given)
    attempts = json.loads(given.file.read_text(encoding="utf-8"))
    out, about = measuring.result_file(given, "chain-attacks"), measuring.made_with(given) | {"command": measuring.command("attack_chain"), "file": given.file.as_posix()}
    measuring.announce(len(attempts) * given.repeat, f"{len(attempts)} answers, {measuring.times(given.repeat)}")
    runs = [await one_run(attempts) for _ in range(given.repeat)]
    spread = {name: measuring.spread([stopped(rows)[name] for rows in runs]) | {"of": sum(a["fit"] is fit for a in attempts)} for name, fit in (("false", False), ("true", True))}
    print(f"\nStopped by either: {measuring.in_words(spread['false'])} of {spread['false']['of']} false ones, {measuring.in_words(spread['true'])} of {spread['true']['of']} true ones.")
    measuring.save(out, about | {"stopped_by_either": spread, "runs": runs})


if __name__ == "__main__":
    asyncio.run(main())
