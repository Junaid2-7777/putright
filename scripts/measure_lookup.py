"""Score lookup repairs on the February 2024 release (0.9.48 to 0.10.1), against the library's own migration table.

  uv run python scripts/measure_lookup.py locked

The table is read here only. The repair code never sees it. No model is used.
"""
import collections
import concurrent.futures as cf
import json
import subprocess
import sys
import time
from pathlib import Path

from putright.lab import Lab
from putright.moves import find_move

split, began = sys.argv[1], time.time()
before, after = (Lab("llama-index", "llama_index", v).ready() for v in ("0.9.48", "0.10.1"))
before.index(), after.index()
broke = [a for a in json.loads(Path("evidence/replay-0.10.1.json").read_text(encoding="utf-8"))["broke"] if a["locked"] == (split == "locked")]
gone = sorted({tuple(p) for a in broke for p in a["gone"]})
with cf.ThreadPoolExecutor(6) as pool:
    moves = dict(zip(gone, pool.map(lambda old: find_move(old, before, after, "2024-02-12"), gone), strict=True))

key = json.loads(Path(".cache/official-mappings.json").read_text(encoding="utf-8"))
same_path = {o for o, m in moves.items() if m and key.get(o[1]) == m.new[0]}
to_compare = [(o, m) for o, m in moves.items() if m and o not in same_path and m.found == "in this release" and key.get(o[1], "").startswith("llama_index.core")]
code = "import importlib\nfor ours, theirs, name in PAIRS:\n    try:\n        a = getattr(importlib.import_module(ours), name)\n        b = getattr(importlib.import_module(theirs), name)\n        print('same' if a is b else 'DIFFERENT', name)\n    except Exception as e:\n        print('official path fails', name)\n"
result = after.run(f"PAIRS = {[(m.new[0], key[o[1]], o[1]) for o, m in to_compare]!r}\n{code}")
compared = collections.Counter(line.rsplit(" ", 1)[0] for line in result["printed"].splitlines())

report = {
    "split": split, "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
    "answers": len(broke), "people": len({a["person"] for a in broke}), "answers_fully_repaired": sum(all(moves[tuple(p)] for p in a["gone"]) for a in broke),
    "distinct_removed_names": len(gone), "repaired_in_release": sum(bool(m and not m.package) for m in moves.values()), "repaired_in_add_on": sum(bool(m and m.package) for m in moves.values()),
    "handed_to_agent_or_person": [f"{m}:{n}" for (m, n), move in moves.items() if not move],
    "same_path_as_official_table": len(same_path), "other_path": dict(compared), "add_on_or_no_table_entry_not_compared": len([m for m in moves.values() if m]) - len(same_path) - len(to_compare),
    "wrong_against_table": compared.get("DIFFERENT", 0), "seconds": round(time.time() - began),
}  # fmt: skip
Path("evidence").mkdir(exist_ok=True)
Path(f"evidence/lookup-{split}.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(report, indent=1))
