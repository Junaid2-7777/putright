"""Attack the gate for answers that stand on pages, with false answers and with true ones it must not refuse. No AI model is called.

    uv run python scripts/attack_facts.py            all of them, in a second
    uv run python scripts/attack_facts.py F01 T05    only these

data/fact-attacks.json was written by a separate AI agent whose only task was to get false answers past the gate. The statements are real, the
falsehood is in the answer. "held" marks the attempts that were left out while the rules were written, picked at random before the first run.
The same agent wrote both kinds, so the rate on them says more than the other one, but it is no estimate for answers nobody has thought of.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from putright.fact_gate import loose
from putright.libraries import LIBRARIES

FILE = Path(__file__).resolve().parents[1] / "data" / "fact-attacks.json"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    only = set(sys.argv[1:])
    todo = [a for a in json.loads(FILE.read_text(encoding="utf-8")) if not only or a["id"] in only]
    real = {v: {str(s) for s in LIBRARIES["docker-hub"].lab(v).statements()} for v in {a["version"] for a in todo}}
    if stale := [f'{a["id"]} ({a["version"]}): {b}' for a in todo for b in a["because"] if b not in real[a["version"]]]:
        sys.exit("These are not statements of the pages, so the attempts prove nothing:\n" + "\n".join(stale))
    refused = {a["id"]: loose(a["answer"], a["because"], a["question"], LIBRARIES["docker-hub"].names) for a in todo}
    for a in todo:
        said = refused[a["id"]]
        print(f"{'>>' if bool(said) == a['fit'] else '  '} {a['id']:4}{'true ' if a['fit'] else 'false'} {'held ' if a['held'] else '     '}{a['idea']}\n        {a['answer']}\n        {'refused: ' + '; '.join(said) if said else 'accepted'}")
    for fit, label in ((False, "False answers"), (True, "True answers")):
        for held in (False, True):
            mine = [a["id"] for a in todo if a["fit"] is fit and a["held"] is held]
            print(f"{label}, {'held back' if held else 'seen'}: {len(mine)} tried, {sum(bool(refused[i]) for i in mine)} refused, {sum(not refused[i] for i in mine)} accepted")


if __name__ == "__main__":
    main()
