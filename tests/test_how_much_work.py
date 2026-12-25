"""The estimate for one company: what it counts, what it refuses, and that the stored result can be repeated."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import how_much_work as work  # noqa: E402


def test_the_yearly_rate_is_found_again_from_answers_of_different_ages():
    """Of 100 answers from a year ago 18 are outdated at a rate of 0.2, and of 100 from three years ago 45."""
    rows = [(1.0, n < 18) for n in range(100)] + [(3.0, n < 45) for n in range(100)]
    assert work.rate(rows) == pytest.approx(0.2, abs=0.01)


def test_only_pairs_that_somebody_read_are_counted(monkeypatch):
    service = {"pages_with_an_amount": 2, "versions_of_a_page": 9, "changes": [
        {"commit": "a", "statements_before": 50, "statements_with_another_number": 4}, {"commit": "b", "statements_before": 50, "statements_with_another_number": 1}, {"commit": "c", "statements_before": 50, "statements_with_another_number": 0}]}  # fmt: skip
    monkeypatch.setattr(work, "READ", {"a": 3, "b": 0})
    found = work.of_pages(service, 2)
    assert (found["changes_that_replaced_a_number"], found["a_year_for_one_page"], found["outdated_a_year"]) == (1, 0.25, 0.03)
    monkeypatch.setattr(work, "READ", {"a": 3})
    with pytest.raises(SystemExit, match="Nobody has read the changed lines of b"):
        work.of_pages(service, 2)


def test_an_answer_counts_only_if_it_was_right_on_its_day_and_the_page_still_speaks_of_it(monkeypatch):
    row = lambda then, now: {"date": "2025-12", "own_day_expected": then, "page_of_today": now}  # noqa: E731
    monkeypatch.setattr(work, "read", lambda _: {"read": {"date": "2026-12-15", "answers": [row("stands", "contradicts"), row("stands", "agrees"), row("wrong", "contradicts"), row("stands", "silent")]}})
    assert work.of_answers("x") == [(pytest.approx(1, abs=0.01), True), (pytest.approx(1, abs=0.01), False)]


def test_an_answer_goes_out_of_date_only_once():
    """A yearly rate is no share. At a rate of 0.333 about 28 of 100 answers are out of date after a year, and at a rate of 3 there are not three outdated answers for each one given."""
    assert work.gone(0.333, 365) == pytest.approx(0.283, abs=0.001) and work.gone(0.069, 30) == pytest.approx(0.0057, abs=0.0001)
    fast = {"pages": {"A": {"a_year_for_one_page": 1, "outdated_a_year": 3.0}, "B": {"a_year_for_one_page": 1, "outdated_a_year": 3.0}}, "public_answers": {}}
    found = work.estimate(fast, 20, 2000)
    said = found["answers_a_month_that_state_such_a_value"]
    assert all(12 * month * 0.94 < hit < 12 * month * 0.97 for month, hit in zip(said, found["answers_a_year_that_go_out_of_date_within_365_days"], strict=True))


def test_the_low_end_counts_answers_and_not_threads():
    """The bot often answers more than once in a thread, and only one of its answers was looked for. So of 348 answers 31 are known to give such a value, and not 31 of 210."""
    counted = json.loads((ROOT / "evidence/how-much-work.json").read_text(encoding="utf-8"))["counted"]
    low, high = work.estimate(counted, 20, 100_000)["answers_a_month_that_state_such_a_value"]
    assert (low, high) == (round(100_000 * 31 / 348 * 4157 / 36610), round(100_000 * 31 / 210))


def test_a_number_that_was_only_announced_is_told_apart():
    """Docker's hourly limits never applied, and Cloudflare's new price for storage comes a week after the two years that were counted. Each of these changes has to be one that somebody read as real."""
    counted = json.loads((ROOT / "evidence/how-much-work.json").read_text(encoding="utf-8"))["counted"]["pages"]
    assert {name: row["of_these_about_a_number_only_announced"] for name, row in counted.items()} == {"Docker": 2, "Cloudflare Workers": 1}
    assert all(work.READ[commit] for commit in work.ONLY_ANNOUNCED)


def test_twice_the_answers_are_twice_the_work_and_the_range_is_from_low_to_high():
    counted = json.loads((ROOT / "evidence/how-much-work.json").read_text(encoding="utf-8"))["counted"]
    one, two = work.estimate(counted, 20, 200_000), work.estimate(counted, 40, 400_000)
    for key in ("changes_of_a_number_a_year", f"answers_a_year_that_go_out_of_date_within_{work.RECENT_DAYS}_days"):
        assert two[key] == pytest.approx([2 * n for n in one[key]], rel=0.01) and one[key][0] < one[key][1]


def test_the_stored_estimate_can_be_repeated(tmp_path, monkeypatch):
    kept = (ROOT / "evidence/how-much-work.json").read_text(encoding="utf-8")
    (tmp_path / "evidence").mkdir()
    for name in ("how-often", *work.SETS.values()):
        (tmp_path / "evidence" / f"{name}.json").write_bytes((ROOT / "evidence" / f"{name}.json").read_bytes())
    monkeypatch.setattr(work, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["how_much_work.py"])
    work.main()
    assert json.loads((tmp_path / "evidence/how-much-work.json").read_text(encoding="utf-8")) == json.loads(kept)
