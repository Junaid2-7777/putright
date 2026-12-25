"""Of the public answers whose imports all survive a release, how many hold a call that the release refuses? No model is asked and no answer is run.

  uv run python scripts/measure_calls_history.py

The re-test once looked at imports alone and called these answers fine. Now their calls are held against the release as well, by the same two functions the re-test uses.
Needs Docker and the threads in .cache (not part of this repository). Writes evidence/calls-history.json.
"""
import json
import re
import subprocess
import time
import warnings
from collections import Counter
from pathlib import Path

from putright.engine import clean, hold_calls, with_calls
from putright.libraries import LIBRARIES

STEPS = [("llama-index", "0.12.52", "0.13.0", "replay-0.13.0"), ("llama-index", "0.13.0", "0.14.26", "replay-0.14.26"), ("langchain", "0.3.27", "1.0.0", "langchain-1.0.0"), ("ragas", "0.1.21", "0.2.0", "ragas-0.2.0")]


def fine_by_import(about, replay: str, day: str) -> list[dict]:
    """The answers given before the release came out whose every import worked before it and after it."""
    found = json.loads(Path(f"evidence/{replay}.json").read_text(encoding="utf-8"))
    not_fine = {a["id"] for k in ("broke", "already_bad", "could_not_check") for a in found[k]}
    texts = {c["url"]: clean(c["body"]) for f in about.history for t in json.loads(Path(f".cache/{f}.json").read_text(encoding="utf-8")) for c in t["comments"]["nodes"]}
    rows = [json.loads(line) for f in about.history for line in Path(f"data/{f}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return [{"id": r["id"], "body": texts[r["url"]], "check_kind": "imports", "check_data": json.dumps({"imports": r["imports"]})} for r in rows if r["id"] not in not_fine and r["url"] in texts and r["date"] < day]


def main() -> None:
    warnings.simplefilter("ignore", SyntaxWarning)  # an answer may hold odd escapes
    out = {"commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()}
    for name, old, new, replay in STEPS:
        about = LIBRARIES[name]
        before, after, answers = about.lab(old).ready(), about.lab(new).ready(), fine_by_import(about, replay, about.releases[new])
        containers, began = Counter(), time.time()
        for lab in (before, after):
            run = lab.run
            object.__setattr__(lab, "run", lambda *a, run=run, count=containers, v=lab.version, **k: count.update([v]) or run(*a, **k))
        held = hold_calls(answers, before, after)
        says = {a["id"]: with_calls({}, a, held[a["id"]], new) for a in answers}
        broke = {i: d["calls"] for i, (v, d) in says.items() if v == "broken"}
        out[f"{name} {new}"] = {
            "fine_by_their_imports": len(answers), "verdicts": dict(Counter(v if v != "fine" else d["checked"] for v, d in says.values()).most_common()),
            "seconds": round(time.time() - began, 1), "containers": sum(containers.values()),
            "what_broke": dict(Counter(re.sub(r"^`[^`]*` on line \d+:? ?", "", c) or c for calls in broke.values() for c in calls).most_common(15)),
            "broken_by_their_calls": broke, "failed_before_too": {i: d["calls"] for i, (v, d) in says.items() if v == "already broken"},
        }  # fmt: skip
        print(name, new, json.dumps({k: v for k, v in out[f"{name} {new}"].items() if k not in ("broken_by_their_calls", "failed_before_too")}, indent=1), flush=True)
    Path("evidence/calls-history.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
