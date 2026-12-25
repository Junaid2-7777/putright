"""List which broken answers the lookup repairs, release by release, for the history page. No model is used.

  uv run python scripts/repaired_by_lookup.py

This repeats the frozen lookup over all broken answers, both halves. The fair score is the held-back half alone:
see evidence/lookup-locked.json and evidence/langchain-lookup-locked.json.
"""
import concurrent.futures as cf
import json
import time
from pathlib import Path

from putright.cli import lab
from putright.moves import find_move

STEPS = [("llama-index", "replay-0.10.1", "llama-index", "0.9.48", "0.10.1", "2024-02-12"),
         ("llama-index", "replay-0.11.0", "llama-index-core", "0.10.68", "0.11.0", "2024-08-22"),
         ("llama-index", "replay-0.12.52", "llama-index-core", "0.12.0", "0.12.52", "2025-07-22"),
         ("llama-index", "replay-0.13.0", "llama-index-core", "0.12.52", "0.13.0", "2025-07-30"),
         ("llama-index", "replay-0.14.26", "llama-index-core", "0.13.0", "0.14.26", "2026-11-13"),
         ("langchain", "langchain-1.0.0", "langchain", "0.3.27", "1.0.0", "2025-10-17")]  # fmt: skip
out: dict[str, dict] = {}
for library, replay, package, old, new, day in STEPS:
    began = time.time()
    broke = json.loads(Path(f"evidence/{replay}.json").read_text(encoding="utf-8"))["broke"]
    before, after = lab(package, old), lab(package, new)
    before.index(), after.index()
    gone = sorted({tuple(p) for a in broke for p in a["gone"]})
    with cf.ThreadPoolExecutor(5) as pool:
        moves = dict(zip(gone, pool.map(lambda pair, b=before, a=after, d=day: find_move(pair, b, a, d), gone), strict=True))
    ids = [a["id"] for a in broke if all(moves[tuple(p)] for p in a["gone"])]
    out.setdefault(library, {})[new] = {"broken": len(broke), "names": len(gone), "repaired": ids, "seconds": round(time.time() - began)}
    print(f"{package} {new}: {len(ids)} of {len(broke)} answers, {len(gone)} names, {time.time() - began:.0f} s", flush=True)
    Path("evidence/repaired-by-lookup.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
