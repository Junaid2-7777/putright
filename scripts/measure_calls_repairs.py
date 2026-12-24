"""How many of the import-only repairs really leave no failing call behind? No model is asked and no answer is run.

  python scripts/measure_calls_repairs.py

The lookup finds a new home for every removed name of 235 of the 249 answers that were held back while it was written. That alone was once counted as
"repaired". Here each of those answers is also held to its calls: if the new release refuses one, the answer is not repaired by lookup, whoever broke it.
Such an answer goes to the agent, or to a person with the failing line named. Needs Docker and the threads in .cache (not part of this repository).
Writes evidence/lookup-held-to-calls.json, beside the older files and over none of them.
"""
import concurrent.futures as cf
import json
import subprocess
import warnings
from pathlib import Path

from putright.calls import calls, compare, verdicts
from putright.engine import _parses, calls_a_stranger, clean
from putright.lab import Lab
from putright.libraries import LIBRARIES
from putright.moves import find_move
from putright.rewrite import apply
from putright.snippets import code_blocks

warnings.simplefilter("ignore", SyntaxWarning)  # an answer may hold odd escapes
SETS = [("llama-index 0.10.1", "replay-0.10.1", LIBRARIES["llama-index-2024"], "0.9.48", "0.10.1", "2024-02-12"), ("langchain 1.0.0", "langchain-1.0.0", LIBRARIES["langchain"], "0.3.27", "1.0.0", "2025-10-17")]


def texts(about) -> dict[str, str]:
    threads = [t for file in about.history for t in json.loads(Path(f".cache/{file}.json").read_text(encoding="utf-8"))]
    return {c["url"]: clean(c["body"]) for t in threads for c in t["comments"]["nodes"]}


def measure(replay: str, about, old: str, new: str, day: str) -> dict:
    before, after = about.lab(old).ready(), about.lab(new).ready()
    # The moves are looked up in the labs they were measured in, so that the old number comes out again.
    plain = (Lab("llama-index", "llama_index", old), Lab("llama-index", "llama_index", new)) if replay == "replay-0.10.1" else (before, after)
    broke = json.loads(Path(f"evidence/{replay}.json").read_text(encoding="utf-8"))["broke"]
    gone = sorted({tuple(p) for a in broke for p in a["gone"]})
    with cf.ThreadPoolExecutor(3) as pool:
        moves = dict(zip(gone, pool.map(lambda p: find_move(p, *plain, day), gone), strict=True))
    said, moved = texts(about), {}
    for a in broke:
        if all(moves[tuple(p)] for p in a["gone"]):
            blocks = code_blocks(said[a["url"]])
            code = "\n\n".join(b for b in blocks if _parses(b))
            moved[a["id"]] = code, apply(code, {tuple(p): moves[tuple(p)] for p in a["gone"]}), sum(not _parses(b) for b in blocks)
    verdicts([c for _, code, _ in moved.values() for c in calls(code, after.roots)], after)  # asked together, and kept
    found = {i: compare(was, now, before, after) for i, (was, now, _) in moved.items()}
    out = {}
    for half, mine in (("held_back", [a for a in broke if a["locked"]]), ("used_to_write_it", [a for a in broke if not a["locked"]])):
        ids = [a["id"] for a in mine if a["id"] in moved]
        fails = {i: found[i] for i in ids if found[i].fails}
        clean_ones = [i for i in ids if i not in fails]
        open_ends = {i for i in clean_ones if found[i].unread or moved[i][2] or calls_a_stranger(moved[i][1])}  # a call on a name the answer never defines may be the library's too
        out[half] = {
            "answers": len(mine), "every_import_has_a_new_home": len(ids), "of_those_a_call_still_fails": len(fails), "repaired_by_lookup": len(clean_ones),
            "of_the_repaired": {"every_call_read_and_fits": sum(found[i].fit > 0 and i not in open_ends for i in clean_ones), "some_calls_could_not_be_read": len(open_ends),
                                "no_call_to_the_library_found": sum(not found[i].fit and i not in open_ends for i in clean_ones)},
            "newly_broken_calls": {i: list(c.broke) for i, c in fails.items() if c.broke}, "calls_that_failed_before_too": {i: list(c.never) for i, c in fails.items() if c.never and not c.broke},
        }  # fmt: skip
    return out


def main() -> None:
    report = {"commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()}
    for name, *rest in SETS:
        report[name] = measure(*rest)
        print(name, json.dumps({h: {k: v if not isinstance(v, dict) or k == "of_the_repaired" else len(v) for k, v in r.items()} for h, r in report[name].items()}, indent=1), flush=True)
    held = [report[name]["held_back"] for name, *_ in SETS]
    report["held_back_together"] = {k: sum(h[k] for h in held) for k in ("answers", "every_import_has_a_new_home", "of_those_a_call_still_fails", "repaired_by_lookup")} | {"every_call_read_and_fits": sum(h["of_the_repaired"]["every_call_read_and_fits"] for h in held)}
    print(report["held_back_together"])
    Path("evidence/lookup-held-to-calls.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
