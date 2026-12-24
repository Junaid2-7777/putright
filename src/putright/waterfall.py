"""The recorded trace of one answer, for the desk: every model call, tool call, gate decision and score, as Future AGI's tracer wrote it down."""
from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

NAMES = {"ChatCompletion": "Model call", "AsyncChatCompletion": "Model call"}


def _spans(files: list[Path], words: list[str]) -> Iterator[dict]:
    for path in files:
        with path.open(encoding="utf-8", errors="replace") as file:
            for line in file:
                if any(w in line for w in words):
                    with contextlib.suppress(ValueError):  # a line may be half written, because the power went or because it is being written now
                        yield json.loads(line)


def _seconds(moment: str) -> float:
    return datetime.fromisoformat(moment.replace("Z", "+00:00")).timestamp()


def _about(span: dict) -> str:
    a = span["attributes"]
    text = str(a.get("output.value", "")) if a.get("gen_ai.span.kind") in ("GUARDRAIL", "EVALUATOR", "CHAIN") else str(a.get("input.value", ""))
    if span["name"] in NAMES:
        text = str(a.get("output.value", ""))
    return re.sub(r"\s+", " ", text)[:240]


def waterfall(answer: str, traces: Path, most: int = 6) -> list[dict]:
    """The runs that worked on this answer, oldest first. Empty if none was recorded."""
    if not re.fullmatch(r"[\w-]{1,64}", answer):
        return []
    files = [f for f in [*sorted(traces.parent.glob(f"{traces.stem}-[0-9]*{traces.suffix}"))[-2:], traces] if f.exists()]
    runs: dict[str, list[dict]] = {}
    for span in _spans(files, [f'"session.id": "{answer}"']):
        if span["attributes"].get("session.id") == answer:
            runs.setdefault(span["context"]["trace_id"], [])
    runs = dict(list(runs.items())[-most:])
    for span in _spans(files, list(runs)) if runs else ():
        if span["context"]["trace_id"] in runs:
            runs[span["context"]["trace_id"]].append(span)
    return [_run(spans) for spans in sorted(runs.values(), key=lambda spans: min(s["start_time"] for s in spans))]


def _run(spans: list[dict]) -> dict:
    spans.sort(key=lambda s: s["start_time"])
    by_id, began = {s["context"]["span_id"]: s for s in spans}, _seconds(spans[0]["start_time"])

    def depth(span: dict) -> int:
        n = 0
        while (span := by_id.get(span.get("parent_id"))) and n < 9:
            n += 1
        return n

    spans.sort(key=lambda s: (s["start_time"], depth(s)))  # a step may begin in the same instant as the one it belongs to

    steps = []
    for s in spans:
        a = s["attributes"]
        steps.append({
            "name": NAMES.get(s["name"], s["name"]), "kind": a.get("gen_ai.span.kind", "CHAIN"), "depth": depth(s), "ok": s["status"]["status_code"] != "ERROR",
            "at": round(_seconds(s["start_time"]) - began, 2), "seconds": round(_seconds(s["end_time"]) - _seconds(s["start_time"]), 2),
            "model": a.get("gen_ai.request.model", ""), "tokens": (a.get("gen_ai.usage.input_tokens") or 0) + (a.get("gen_ai.usage.output_tokens") or 0), "about": _about(s),
            "scores": [{"name": e["attributes"].get("gen_ai.evaluation.name", ""), "passed": e["attributes"].get("gen_ai.evaluation.score.label") == "pass", "why": e["attributes"].get("gen_ai.evaluation.explanation", "")}
                       for e in s.get("events", []) if e["name"] == "gen_ai.evaluation.result"],
        })  # fmt: skip
    made_by = {name: spans[0]["attributes"][f"putright.{name}"] for name in ("version", "rules", "commit") if f"putright.{name}" in spans[0]["attributes"]}
    return {"id": spans[0]["context"]["trace_id"].removeprefix("0x"), "made_by": made_by, "began": spans[0]["start_time"], "seconds": round(max(s["at"] + s["seconds"] for s in steps), 1),
            "model_calls": sum(s["name"] == "Model call" for s in steps), "tokens": sum(s["tokens"] for s in steps), "steps": steps}  # fmt: skip
