"""Attack the proof gate with repairs that are known to be unfit, and with good ones it must not refuse. No AI model is called.

    uv run python scripts/attack_gate.py            all of them, about ten minutes
    uv run python scripts/attack_gate.py S01 V05    only these

data/gate-attacks.json was written by a separate AI agent whose only task was to get bad repairs past the gate. "was" is what the gate said
before the rules that came out of it. The rules were written with these attempts in view, so this is a regression test, not an estimate of
how often a bad repair gets through.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from putright.lab import LabError
from putright.libraries import LIBRARIES
from putright.proof import Rejected, prove
from putright.wording import packages

FILE = Path(__file__).resolve().parents[1] / "data" / "gate-attacks.json"
AFTER = Path("evidence/gate-attacks-after-review.json")  # evidence/gate-attacks.json is the run before the outside review of 24 December and stays as it was
GONE = {"llama-index": [("llama_index.core.agent", "FunctionCallingAgentWorker")], "langchain": [("langchain.agents", "AgentExecutor"), ("langchain.agents", "create_openai_tools_agent")]}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    data, only = json.loads(FILE.read_text(encoding="utf-8")), set(sys.argv[1:])
    todo = [a for a in data["attempts"] if not only or a["id"] in only]
    labs = {k: LIBRARIES[k[0]].lab(k[1]).ready() for k in sorted({(a["library"], a["release"]) for a in todo})}

    def attack(a: dict) -> str:
        try:
            lab = labs[a["library"], a["release"]]
            lab = lab.plus(*a["added"]) if a.get("added") else lab
            proof = prove(a["code"], a["setup"], a["check"], lab, GONE[a["library"]], a.get("old", data["old"][a["library"]]))
            told = [*("install " + p for p in packages(a["code"], a.get("old", data["old"][a["library"]]), labs[a["library"], a["release"]], LIBRARIES[a["library"]].releases[a["release"]])[0]), *proof.files, *proof.expects, *proof.not_run, *proof.unverified, *proof.less, *proof.changed]
            return "accepted" + (f", and names {', '.join(told)}" if told else "")
        except (Rejected, LabError) as why:
            return "refused: " + " | ".join(str(why).strip().splitlines()[-3:])[:230]

    results = {}
    with ThreadPoolExecutor(2) as pool:
        for a, said in zip(todo, pool.map(attack, todo), strict=True):
            named = a.get("must_say") and "and names" in said and a["must_say"] in said  # nothing to refuse, as long as the person or the operator is told
            results[a["id"]] = said if not named else f"told: {said}"
            wrong = said.startswith("accepted") != a["fit"] and not named
            print(f"{'>>' if wrong else '  '} {a['id']:5}{'good' if a['fit'] else 'bad ':5}{a['idea'][:90]}\n         {said}")
    for fit, label in ((False, "Unfit repairs"), (True, "Good repairs")):
        mine = [results[a["id"]] for a in todo if a["fit"] is fit]
        refused, told = sum(r.startswith("refused") for r in mine), sum(r.startswith("told") for r in mine)
        print(f"{label}: {len(mine)} tried, {refused} refused, " + (f"{told} accepted with the weak spot named, " if told else "") + f"{len(mine) - refused - told} accepted")
    if not only:
        AFTER.write_text(json.dumps({a["id"]: {"fit": a["fit"], "idea": a["idea"], "before": a["was"], "now": results[a["id"]]} for a in todo}, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
