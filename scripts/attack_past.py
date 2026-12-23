"""Attack the verdicts on past answers: is a true one ever called wrong, or a false one fine? No AI model is called.

    uv run python scripts/attack_past.py            counts, and every verdict that is a mistake
    uv run python scripts/attack_past.py data/past-attacks-fresh.json

data/past-attacks.json was written by a separate AI agent whose only task was to make the verdict fail. It also chose the lines a model might point
at, so the attempts test the rules with the worst lines and not with typical ones. "first" is the verdict before the rules were mended with these
same attempts, so the second table is no estimate for new ones. data/past-attacks-fresh.json is: another agent wrote it without seeing the rules or the first set,
and there "first" is the only run it had before some rules were mended.
"""
from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from putright import tie
from putright.libraries import LIBRARIES, from_pages

ROOT = Path(__file__).resolve().parents[1]


def verdicts(attempts: list[dict]) -> dict[str, tuple[str, str]]:
    ask, out, about = tie._ask, {}, {}
    try:
        for a in attempts:
            service = about.setdefault(a["service"], LIBRARIES.get(a["service"]) or from_pages(ROOT / "data" / "pages" / a["service"]))
            pages = service.lab(a["version"])
            number = {str(s): n for n, s in enumerate(pages.statements())}

            async def reply(*_, a=a, number=number):
                return tie.Found(because=[number[x] for x in a["because"]], against=[number[x] for x in a["against"]], problem=a["problem"])

            tie._ask = reply
            verdict, _, why = asyncio.run(tie.tie(a["question"], a["answer"], pages))
            out[a["id"]] = (verdict, why)
    finally:
        tie._ask = ask
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    attempts = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "data" / "past-attacks.json").read_text(encoding="utf-8"))
    now = verdicts(attempts)
    for a in attempts:
        verdict, why = now[a["id"]]
        if (a["truth"], verdict) in {("true", tie.WRONG), ("false", tie.FINE), ("unsettled", tie.WRONG), ("unsettled", tie.FINE)}:
            print(f'{a["id"]:18} {a["truth"]:9} called {verdict}\n        {a["answer"]}\n        {why}')
    for title, found in (("At the first run", {a["id"]: a.get("first") for a in attempts}), ("Now", {i: v for i, (v, _) in now.items()})):
        if all(found.values()):
            count = Counter((a["truth"], found[a["id"]]) for a in attempts)
            print(f"\n{title}" + "".join(f"\n  {truth:9} " + ", ".join(f"{count[truth, v]:3} {v}" for v in (tie.FINE, tie.UNSURE, tie.WRONG)) for truth in ("true", "false", "unsettled")))


if __name__ == "__main__":
    main()
