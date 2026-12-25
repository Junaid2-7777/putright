"""What an answer costs is counted from traces, and a gap in the price table never looks like a low price."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measure_cost  # noqa: E402

PRICES = {"currency": "USD", "per_million_tokens": {"a": {"input": 1.0, "cached_input": 0.1, "output": 10.0}, "b": {"input": 2.0, "cached_input": None, "output": 2.0}}, "per_evaluation_in_the_cloud": None}


def span(number: int, name: str, parent: int | None = None, begin: int = 0, end: int = 1, **said) -> dict:
    clock = lambda s: f"2026-12-25T00:00:{s:02d}.000000Z"  # noqa: E731
    return {"name": name, "context": {"span_id": str(number)}, "parent_id": parent and str(parent), "start_time": clock(begin), "end_time": clock(end), "attributes": said}


def request(number: int, parent: int, model: str, given: int, cached: int, written: int) -> dict:
    return span(number, "ChatCompletion", parent, **{"gen_ai.request.model": model, "gen_ai.usage.input_tokens": given, "gen_ai.usage.input_tokens.cache_read": cached, "gen_ai.usage.output_tokens": written})


RUN = [
    span(1, "read a past answer", end=10),
    request(2, 1, "a", 1000, 400, 50),
    span(3, "put right one answer", end=30),
    span(4, "page agent", 3),
    request(5, 4, "a", 2000, 0, 100),  # under a step under the repair
    request(6, 3, "b", 500, 100, 10),
    span(7, "ChatCompletion", 3, **{"gen_ai.request.model": "b"}),  # no reply came
    request(8, 99, "a", 10, 0, 1),  # under a step that no file holds
]


def test_every_request_is_counted_for_the_case_it_stands_under():
    found = measure_cost.measure(RUN, PRICES)["each"]
    assert found["reading"]["requests"]["mean"] == 1 and found["reading"]["tokens"]["a"] == {"input": 600, "cached_input": 400, "output": 50}
    assert found["repair"]["requests"]["mean"] == 3 and found["repair"]["failed_requests"] == 1 and found["repair"]["seconds"]["mean"] == 30
    assert found["other"]["cases"] == 1  # nothing is dropped without a word


def test_the_price_comes_from_the_table_and_cached_input_without_a_price_counts_as_input():
    found = measure_cost.measure(RUN, PRICES)["each"]
    assert found["reading"]["price"] == pytest.approx((600 * 1 + 400 * 0.1 + 50 * 10) / 1e6)
    assert found["repair"]["price"] == pytest.approx((2000 * 1 + 100 * 10 + 500 * 2 + 10 * 2) / 1e6)


def test_a_missing_price_gives_no_sum_at_all():
    empty = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))
    assert measure_cost.measure(RUN, empty)["of_1000_past_answers"]["price"] is None
    judged = [*RUN, span(9, "eval.groundedness", 3)]
    assert measure_cost.measure(judged, PRICES)["each"]["repair"]["price"] is None  # the evaluation has none in this table


def test_a_thousand_answers_are_all_read_and_a_share_of_them_is_put_right():
    found = measure_cost.measure(RUN, PRICES, broken=0.5)["of_1000_past_answers"]
    assert found["requests"] == 1000 * (1 + 0.5 * 3)
    assert found["share_that_needs_a_repair"] == 0.5


def test_an_answer_that_is_repaired_after_every_change_is_one_answer():
    """Counted as repairs for each reading, the forecast said that 138 of 100 answers need a repair."""
    of = lambda number, name, answer: span(number, name, **{"session.id": answer})  # noqa: E731
    traces = [of(1, "read a past answer", "a"), of(2, "read a past answer", "b"), *(of(n, "put right one answer", "a") for n in range(3, 8))]
    assert measure_cost.measure(traces, PRICES)["of_1000_past_answers"]["share_that_needs_a_repair"] == 0.5


def test_of_the_recording_the_share_is_for_one_change_and_the_result_names_its_recording(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["measure_cost.py", "--out", str(tmp_path / "cost.json")])
    measure_cost.main()
    found = json.loads((tmp_path / "cost.json").read_text(encoding="utf-8"))
    each = [n / found["answers_and_repairs"]["answers"] for n in found["answers_and_repairs"]["repaired"].values()]
    assert each and max(each) <= 1 and found["of_1000_past_answers"]["share_that_needs_a_repair"] == pytest.approx(sum(each) / len(each), abs=0.001)
    assert found["recording_file"] == measure_cost.digest(measure_cost.RECORDING)
    monkeypatch.setattr(sys, "argv", ["measure_cost.py", str(tmp_path / "other.jsonl"), "--out", str(tmp_path / "other.json")])
    (tmp_path / "other.jsonl").write_text("\n".join(json.dumps(s) for s in RUN), encoding="utf-8")
    measure_cost.main()
    assert "recording_file" not in json.loads((tmp_path / "other.json").read_text(encoding="utf-8"))  # so it can never stand for the recording


def test_a_half_written_line_does_not_stop_it(tmp_path):
    file = tmp_path / "traces.jsonl"
    file.write_text("\n".join(json.dumps(s) for s in RUN) + '\n{"name": "ChatCom', encoding="utf-8")
    assert len(measure_cost.spans([file])) == len(RUN)


def test_the_traces_of_the_recording_can_be_counted():
    found = measure_cost.measure(measure_cost.spans([ROOT / "data" / "demo-traces.jsonl"]), PRICES)["each"]
    assert found["reading"]["cases"] and found["repair"]["cases"] and found["reading"]["all_tokens"] > 1000
