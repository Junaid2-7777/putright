"""Traces are published without the texts in them. The words of customers and of public threads stand in the fields that the tracer calls input and output."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import share_traces  # noqa: E402

FIELDS = {"n", "parent", "name", "kind", "start", "end", "status", "error", "model", "input_tokens", "output_tokens", "of_which_thinking"}


def step(span: str, name: str, parent: str | None, second: int, status: dict, **attributes) -> dict:
    return {"name": name, "context": {"trace_id": "0xaa", "span_id": span}, "parent_id": parent, "start_time": f"2026-12-23T01:00:{second:02}.000000Z", "end_time": f"2026-12-23T01:00:{second + 5:02}.000000Z", "status": status, "attributes": attributes}


STEPS = [
    step("3", "ChatCompletion", "2", 2, {"status_code": "OK"}, **{"gen_ai.span.kind": "LLM", "gen_ai.request.model": "a-model", "gen_ai.usage.output_tokens": 90, "gen_ai.usage.output_tokens.reasoning": 40, "gen_ai.input.messages": "SECRET WORDS"}),
    step("2", "mark the repair", "1", 1, {"status_code": "ERROR", "description": "SECRET WORDS could not be read"}, **{"gen_ai.span.kind": "EVALUATOR", "input.value": "SECRET WORDS"}),
    step("1", "put right one answer", None, 1, {"status_code": "OK"}, **{"gen_ai.span.kind": "AGENT", "output.value": "SECRET WORDS", "session.id": "SECRET WORDS", "eval.reason": "SECRET WORDS"}),
]  # fmt: skip


def test_no_text_leaves_with_a_trace(tmp_path):
    for name in ("one", "two"):  # the same steps in two files count once
        (tmp_path / name).write_text("\n".join(json.dumps(s) for s in STEPS), encoding="utf-8")
    found = share_traces.without_texts(list(share_traces.spans([tmp_path / "one", tmp_path / "two"])))
    assert "SECRET" not in json.dumps(found) and found["trace_id"] == "aa"
    assert [(s["n"], s["parent"], s["name"], s["status"]) for s in found["spans"]] == [(1, None, "put right one answer", "OK"), (2, 1, "mark the repair", "ERROR"), (3, 2, "ChatCompletion", "OK")]
    assert found["spans"][2]["of_which_thinking"] == 40 and all(set(s) <= FIELDS for s in found["spans"])


def test_it_counts_how_a_step_ended_and_how_long_the_model_thought():
    assert share_traces.ends(STEPS, "mark the repair") == [{"trace_id": "aa", "start": "2026-12-23T01:00:01.000000Z", "seconds": 5, "ok": False, "thinking": [40]}]


def test_the_published_traces_hold_no_text_and_say_what_the_texts_quote():
    kept = json.loads((ROOT / "evidence" / "traces-no-opinion.json").read_text(encoding="utf-8"))
    before, after = kept["the_repair_before"]["trace"], kept["after_the_change"]
    marks = lambda trace: [s["status"] for s in trace["spans"] if s["name"] == "mark the repair"]  # noqa: E731
    assert [marks(t) for t in kept["traces"]] == [["ERROR"]] * 3 and marks(before) == ["OK"] and all(set(marks(t)) == {"OK"} for t in after["traces"]) and len(after["traces"]) == 3
    assert all(set(s) <= FIELDS for t in (*kept["traces"], before, *after["traces"]) for s in t["spans"])
    every = after["every_time"]
    assert (every["steps"], every["with_an_opinion"], every["most_tokens_of_thinking"]) == (len(every["each"]), 78, max(tokens for _, _, tokens in every["each"])) == (78, 78, 887)
    assert "78 of 78" in (ROOT / "docs" / "details.md").read_text(encoding="utf-8")
