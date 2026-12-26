"""Traces that Future AGI's tracer wrote to a file on this computer, made fit to publish: what ran, when, on which model and with how many tokens. No text of a question, an answer or a page.

    uv run python scripts/share_traces.py .cache/traces.jsonl --trace 0f1bc29f...          prints these traces
    uv run python scripts/share_traces.py .cache/traces*.jsonl --step "mark the repair"    prints how each step of that name ended, and how long the model thought in it

evidence/traces-no-opinion.json was made with it, and the steps in evidence/trace-future-agi-objected.json.
"""
import argparse
import json
import sys
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path

NUMBERS = {"model": "gen_ai.request.model", "input_tokens": "gen_ai.usage.input_tokens", "output_tokens": "gen_ai.usage.output_tokens", "of_which_thinking": "gen_ai.usage.output_tokens.reasoning"}
SAFE = ("Model token limit (", "Request timed out.")  # of the errors only these are printed. Others may quote a text


def spans(files: Iterable[Path]) -> Iterator[dict]:
    """Every step once, also if it stands in two files."""
    seen = set()
    for file in files:
        with file.open(encoding="utf-8") as lines:
            for line in lines:
                step = json.loads(line)
                if (key := (step["context"]["trace_id"], step["context"]["span_id"])) not in seen:
                    seen.add(key)
                    yield step


def bare(step: dict, n: int, parent: int | None) -> dict:
    """One step with the fields that hold no text. What is not named here is left out, so a new field of the tracer stays private."""
    status, about = step["status"], step["attributes"]
    found = {"n": n, "parent": parent, "name": step["name"], "kind": about.get("gen_ai.span.kind"), "start": step["start_time"], "end": step["end_time"], "status": status["status_code"]}
    if status.get("description", "").startswith(SAFE):
        found["error"] = status["description"]
    return found | {name: about[field] for name, field in NUMBERS.items() if field in about}


def without_texts(steps: list[dict]) -> dict:
    """One trace, its steps in the order in which they began, each with the number of the step it belongs to."""
    steps = sorted(steps, key=lambda s: (s["start_time"], s["parent_id"] is not None))
    number = {s["context"]["span_id"]: n for n, s in enumerate(steps, 1)}
    return {"trace_id": steps[0]["context"]["trace_id"].removeprefix("0x"), "spans": [bare(s, number[s["context"]["span_id"]], number.get(s["parent_id"])) for s in steps]}


def ends(steps: Iterable[dict], name: str) -> list[dict]:
    """Every step of this name: when it began, how long it took, whether it ended well, and the tokens of thinking in each request below it."""
    mine, thought = [], {}
    for s in steps:
        if s["name"] == name:
            mine.append(s)
        elif NUMBERS["output_tokens"] in s["attributes"]:
            thought.setdefault(s["parent_id"], []).append((s["start_time"], s["attributes"].get(NUMBERS["of_which_thinking"], 0)))
    took = lambda s: (datetime.fromisoformat(s["end_time"]) - datetime.fromisoformat(s["start_time"])).total_seconds()  # noqa: E731
    return [{"trace_id": s["context"]["trace_id"].removeprefix("0x"), "start": s["start_time"], "seconds": round(took(s)), "ok": s["status"]["status_code"] == "OK",
             "thinking": [tokens for _, tokens in sorted(thought.get(s["context"]["span_id"], []))]} for s in sorted(mine, key=lambda s: s["start_time"])]  # fmt: skip


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("files", nargs="+", type=Path)
    what = ask.add_mutually_exclusive_group(required=True)
    what.add_argument("--trace", nargs="+", metavar="ID")
    what.add_argument("--step", metavar="NAME")
    given = ask.parse_args()
    if given.step:
        found = ends(spans(given.files), given.step)
    else:
        kept = {trace.removeprefix("0x"): [] for trace in given.trace}
        for s in spans(given.files):
            kept.get(s["context"]["trace_id"].removeprefix("0x"), []).append(s)
        found = [without_texts(steps) for steps in kept.values() if steps]
    print(json.dumps(found, indent=1))


if __name__ == "__main__":
    main()
