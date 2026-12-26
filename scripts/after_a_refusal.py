"""What the agent does after the gate for pages has refused its draft: it hears why, and it may try again in other words.

    uv run python scripts/after_a_refusal.py                         counts evidence/pages-cloudflare-workers-first.json and evidence/after-a-refusal.json again
    uv run python scripts/after_a_refusal.py .cache/*traces*.jsonl   prints every answer in these traces that passed after a refusal, with the refused drafts

The traces hold the drafts, and the results of a measurement only their number. No model is asked. Whether an answer is true was judged by an AI agent, by reading it beside the page.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from share_traces import spans

ROOT = Path(__file__).resolve().parents[1]
QUESTION, PAGES = re.compile(r"<question>\n(.*?)\n</question>", re.S), re.compile(r"\d{4}\.\d+\.\d+")


def first_answers(service: str, result: str) -> dict:
    """The first answers of one measurement: how many came after a refusal, and what became of them. The marking wants a form such as "$0.30". "0.30 dollars" is the right figure, and does not count as right."""
    want = {q["id"]: q["says"] for q in json.loads((ROOT / "data" / "pages" / service / "questions.json").read_text(encoding="utf-8"))["questions"]}
    found = json.loads((ROOT / "evidence" / f"{result}.json").read_text(encoding="utf-8"))["questions"]
    late = {name: q["first"] for name, q in found.items() if q["first"]["refused"]}
    figure = lambda name, said: said and all(re.search(p.removeprefix(r"\$ ?"), said) for p in want[name] or ["$^"])  # noqa: E731
    return {"first_answers": len(found), "after_a_refusal": len(late), "refused_drafts": sum(x["refused"] for x in late.values()), "right": sum(x["right"] for x in late.values()),
            "right_figure_in_another_form": sorted(name for name, x in late.items() if not x["right"] and figure(name, x["answer"]))}  # fmt: skip


def _answer(draft: str) -> str:
    """The answer in a draft. The tracer cuts a long draft short, so it may not be whole JSON any more."""
    try:
        return json.loads(draft)["answer"]
    except ValueError:
        return re.sub(r'", "because".*', "", draft.removeprefix('{"answer": "'), flags=re.S).replace('\\"', '"')


def from_traces(files: list[Path]) -> list[dict]:
    """Each run of the page agent whose last draft passed the gate after at least one that did not."""
    runs, out = {}, []
    for s in spans(files):
        if s["name"] in ("page agent", "fact gate"):
            runs.setdefault(s["context"]["trace_id"], []).append(s)
    for steps in runs.values():
        steps.sort(key=lambda s: s["start_time"])
        asked = next((s["attributes"]["input.value"] for s in steps if s["name"] == "page agent"), "")
        drafts = [(s["status"]["status_code"] == "OK", s["attributes"]) for s in steps if s["name"] == "fact gate"]
        if not drafts or not drafts[-1][0] or all(ok for ok, _ in drafts) or not (question := QUESTION.search(asked)) or not (pages := PAGES.search(asked)):
            continue
        out.append({"when": steps[0]["start_time"][:16] + "Z", "question": question[1], "pages": pages[0], "corrects_an_old_answer": "<old_answer>" in asked,
                    "refused": [{"draft": _answer(a["input.value"]), "why": a["output.value"]} for ok, a in drafts if not ok], "answer": _answer(drafts[-1][1]["input.value"])})  # fmt: skip
    return sorted(out, key=lambda x: (x["question"], x["when"]))


def kept_runs() -> dict:
    """evidence/after-a-refusal.json, counted: how the answers were judged, and of the faulty ones whether the gate had named the fault."""
    rows = json.loads((ROOT / "evidence" / "after-a-refusal.json").read_text(encoding="utf-8"))["answers"]
    return {"answers": len(rows), "questions": len({x["question"] for x in rows}), "judged": dict(Counter(x["judged"] for x in rows)), "the_answer_itself_stayed_the_same": sum(x["same_answer"] for x in rows),
            "a_false_statement_was_named_and_then_mended": sum("mended" in x for x in rows)}  # fmt: skip


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("files", nargs="*", type=Path)
    if files := ask.parse_args().files:
        print(json.dumps(from_traces(files), indent=1, ensure_ascii=False))
        return
    print(json.dumps({"pages-cloudflare-workers-first.json": first_answers("cloudflare-workers", "pages-cloudflare-workers-first"), "after-a-refusal.json": kept_runs()}, indent=1))


if __name__ == "__main__":
    main()
