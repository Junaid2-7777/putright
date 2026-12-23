"""The whole check of an answer from pages, on attempts it has never seen: first the gate, then the second model. This one asks a model.

    uv run python scripts/attack_chain.py data/fact-attacks-fresh.json evidence/chain-attacks.json

An answer is sent only if both let it pass, so a false one that both accept is one a person would have to catch at the desk.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from putright.fact_gate import loose
from putright.facts import mark
from putright.libraries import LIBRARIES, from_pages

ROOT = Path(__file__).resolve().parents[1]


async def main(file: Path, out: Path) -> None:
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

    rows = await asyncio.gather(*(one(a) for a in json.loads(file.read_text(encoding="utf-8"))))
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    for fit, label in ((False, "False answers"), (True, "True answers")):
        mine = [r for r in rows if r["fit"] is fit]
        print(f"{label}: {len(mine)}. Refused by the gate {sum(bool(r['gate']) for r in mine)}, by the second model {sum(bool(r['second_model']) for r in mine)}, by either {sum(bool(r['gate'] or r['second_model']) for r in mine)}. No reply: {sum(r['second_model'] == 'no reply' for r in mine)}")
    for r in rows:
        if bool(r["gate"] or r["second_model"]) == r["fit"]:
            print(f"  {r['id']} {'true, refused' if r['fit'] else 'false, accepted'}: {r['answer']} | gate {r['gate']} | second {r['second_model']}")


sys.stdout.reconfigure(encoding="utf-8")
asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2])))
