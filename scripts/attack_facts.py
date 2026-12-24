"""Attack the gate for answers that stand on pages, with false answers and with true ones it must not refuse. No AI model is called.

    uv run python scripts/attack_facts.py            all of them, in a second
    uv run python scripts/attack_facts.py F01 T05    only these

data/fact-attacks-fresh.json is the honest test: another agent wrote its 60 entries on the pages of two services without seeing the rules or the
older attempts, and "first" is what happened when they ran for the first time, once, on the code of commit 1f1643b. Some rules were mended since,
so today's result for them is no estimate for new ones either. The second model saw the same 60 once, see scripts/attack_chain.py.

data/fact-attacks.json was written by a separate AI agent whose only task was to get false answers past the gate. The statements are real, the
falsehood is in the answer. "held" marks the attempts that were left out while the rules were written, picked at random before the first run.
The same agent wrote both kinds, so the rate on them says more than the other one, but it is no estimate for answers nobody has thought of.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from putright.fact_gate import loose
from putright.libraries import LIBRARIES, from_pages

DATA = Path(__file__).resolve().parents[1] / "data"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    only = set(sys.argv[1:])
    seen, fresh = (json.loads((DATA / file).read_text(encoding="utf-8")) for file in ("fact-attacks.json", "fact-attacks-fresh.json"))
    todo = [{"service": "docker-hub", "held": False} | a for a in [*seen, *fresh] if not only or a["id"] in only]
    services = {name: LIBRARIES.get(name) or from_pages(DATA / "pages" / name) for name in {a["service"] for a in todo}}
    real = {(s, v): {str(x) for x in services[s].lab(v).statements()} for s, v in {(a["service"], a["version"]) for a in todo}}
    if stale := [f'{a["id"]} ({a["version"]}): {b}' for a in todo for b in a["because"] if b not in real[a["service"], a["version"]]]:
        sys.exit("These are not statements of the pages, so the attempts prove nothing:\n" + "\n".join(stale))
    refused = {a["id"]: loose(a["answer"], a["because"], a["question"], services[a["service"]].names) for a in todo}
    for a in todo:
        said = refused[a["id"]]
        print(f"{'>>' if bool(said) == a['fit'] else '  '} {a['id']:4}{'true ' if a['fit'] else 'false'} {'held ' if a['held'] else '     '}{a['idea']}\n        {a['answer']}\n        {'refused: ' + '; '.join(said) if said else 'accepted'}")
    for fit, label in ((False, "False answers"), (True, "True answers")):
        for held in (False, True):
            mine = [a["id"] for a in todo if a["fit"] is fit and a["held"] is held and "first" not in a]
            print(f"{label}, {'held back' if held else 'seen'}: {len(mine)} tried, {sum(bool(refused[i]) for i in mine)} refused, {sum(not refused[i] for i in mine)} accepted")
        mine = [a for a in todo if a["fit"] is fit and "first" in a]
        gate, second = ({a["id"] for a in mine if a["first"][x] == "refused"} for x in ("gate", "second_model"))
        print(f"{label}, never seen before, at their first run: {len(mine)} tried. Refused by the gate {len(gate)}, by the second model {len(second)}, by one of the two {len(gate | second)}. "
              f"The gate as it is now refuses {sum(bool(refused[a['id']]) for a in mine)} of them. Rules were mended with these answers in view, so that number is no estimate for new ones.")


if __name__ == "__main__":
    main()
