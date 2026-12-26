"""Move stored answers from one release to the next and see which ones break."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .lab import Lab


@dataclass
class Shift:
    before: str
    after: str
    broke: list[dict]  # no import was missing before, and at least one that worked is gone now
    still_fine: int
    already_bad: list[dict]  # at least one import was already missing before the release
    could_not_check: list[dict]


def load(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        row["imports"] = [tuple(p) for p in row["imports"]]
    return rows


def replay(answers: list[dict], before: Lab, after: Lab) -> Shift:
    pairs = sorted({p for a in answers for p in a["imports"]})
    then, now = before.probe(pairs), after.probe(pairs)
    shift = Shift(before.version, after.version, [], 0, [], [])
    for answer in answers:
        old, new = [then[p] for p in answer["imports"]], [now[p] for p in answer["imports"]]
        gone = [p for p in answer["imports"] if then[p] == "ok" and now[p] == "missing"]
        if "missing" in old:
            shift.already_bad.append({**answer, "gone": gone, "never_worked": [p for p in answer["imports"] if then[p] == "missing"]})
        elif gone:
            shift.broke.append({**answer, "gone": gone})
        elif "unknown" in old + new:
            shift.could_not_check.append(answer)
        else:
            shift.still_fine += 1
    return shift
