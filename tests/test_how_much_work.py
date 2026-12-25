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


def test_twice_the_answers_are_twice_the_work_and_the_range_is_from_low_to_high():
    counted = json.loads((ROOT / "evidence/how-much-work.json").read_text(encoding="utf-8"))["counted"]
    one, two = work.estimate(counted, 20, 200_000), work.estimate(counted, 40, 400_000)
    for key in ("changes_of_a_number_a_year", f"of_these_given_in_the_last_{work.RECENT_DAYS}_days"):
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
