"""What the evidence page says about answers from pages. Each figure is held against README.md and docs/benchmarks.md, which were written from the same files by hand."""
import hashlib
import json
import re

from putright import measured
from putright.record import RECORDS, record
from putright.settings import ROOT

README, BENCHMARKS = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/benchmarks.md"))


def plain(text: str) -> str:
    """Without the marks of a link and of bold type."""
    return re.sub(r"\]\([^)]*\)|[\[*]", "", text)


def test_the_attacks_give_the_figures_of_the_texts():
    seen = record("pages")["fooled"]
    by = {row["who"]: row for row in seen["by"]}
    assert f"| {by['both']['stopped']} of {seen['false']} | false answers stopped" in plain(README)
    for row, label in {"code": "The gate alone, plain code", "second model": "The second model alone", "both": "Both", "Future AGI": "Future AGI `groundedness`, in its cloud"}.items():
        assert f"| {label} | {by[row]['stopped']} of {seen['false']} | {by[row]['passed']} of {seen['true']} |" in plain(BENCHMARKS)
    assert f"it stopped {by['Future AGI']['stopped']} of {seen['false']} false ones and passed {by['Future AGI']['passed']} of {seen['true']} true ones" in README


def test_public_answers_and_their_results_are_counted_not_typed():
    seen = record("pages")
    public, real = seen["public"], seen["real"]
    assert f"contradict {public['contradicted']} of {public['answers']}" in plain(README) and f"Of the {public['contradicted']}, {public['right_then']} were right on their day" in README
    assert sum(public["given_by"].values()) == public["answers"]
    assert real["right"] + real["open"] + real["false_alarm"] + real["missed"] == real["answers"], "every answer of the blind run ended in one of the four ways"
    assert real["fit"] + real["small_edits"] + real["unfit"] == real["letters"] >= real["untrue"]


def test_the_releases_are_led_by_the_ones_where_somebody_would_be_told():
    """A release that broke 462 answers leads to no message at all, because the bot had stopped long before it. The start page must not lead with that one."""
    rows = record("pages")["releases"]
    assert [row["told"] for row in rows] == sorted((row["told"] for row in rows), reverse=True) and rows[0]["told"] > 0
    code = [row for row in rows if row["library"] != "Ragas"]
    assert f"{sum(r['told'] for r in code)} of the {sum(r['broke'] for r in code)} would lead to a letter" in BENCHMARKS
    assert all(row["told_people"] <= row["people"] and row["told"] <= row["broke"] for row in rows)


def test_an_answer_leads_to_a_message_only_by_the_contact_rules():
    ago = {"date": "2023-01-01", "closed": "2023-01-05", "person": "a"}
    still_open, recent = ago | {"closed": None, "date": "2023-12-01", "person": "b"}, {"date": "2023-12-20", "closed": "2023-12-21", "person": "b"}
    assert measured.would_be_told([ago], "2024-01-02") == {"told": 0, "told_people": 0}
    assert measured.would_be_told([ago, still_open, recent], "2024-01-02") == {"told": 2, "told_people": 1}, "two answers of one person are one person"


def test_the_libraries_to_choose_from_are_the_ones_with_a_stroke_for_each_answer():
    assert set(record("langchain")["libraries"]) == {name for name, about in RECORDS.items() if "releases" in about} == {"llama-index", "langchain"}


def test_a_later_measurement_is_read_from_its_first_run(monkeypatch, tmp_path):
    """The scripts write a new file each time. A blind set is blind once, so the first file counts, and a rehearsal never does."""
    monkeypatch.setattr(measured, "ROOT", tmp_path)
    (tmp_path / "evidence").mkdir()
    assert measured._blind() is None and measured._again() is None and measured._baseline() is None

    def put(name, **found):
        (tmp_path / "evidence" / f"{name}.json").write_text(json.dumps(found), encoding="utf-8")

    row = {"first_run": True, "false_answers": 60, "true_answers": 40, "runs": 2, "through": [{"id": "B1", "question": "How long?", "answer": "For ever.", "lines": ["One hour"], "idea": "", "in_runs": 1, "of_runs": 2}],
           "table": [{"checks": ["plain code"], "false_stopped": {"runs": [40]}, "true_stopped": {"runs": [2]}, "false_no_reply": {"runs": [0]}, "true_no_reply": {"runs": [0]}},
                     {"checks": ["plain code", "second model"], "false_stopped": {"runs": [59, 60]}, "true_stopped": {"runs": [3, 3]}, "false_no_reply": {"runs": [0, 0]}, "true_no_reply": {"runs": [1, 0]}}]}  # fmt: skip
    put("blind-attacks-2026-12-26", date="2026-12-26", stand_in=True, sets={"blind-pages": row})
    put("blind-attacks-2026-12-27", date="2026-12-27", sets={"blind-pages": row})
    put("blind-attacks-2026-12-27-2", date="2026-12-27", sets={"blind-pages": row | {"first_run": False, "false_answers": 1}})
    seen = measured._blind()
    assert seen["date"] == "2026-12-27" and seen["false"] == 60 and seen["table"][1] == {"who": ["plain code", "second model"], "stopped": [59, 60], "wrongly": [3, 3], "no_reply": [1, 0]}
    assert seen["through"] == [{"question": "How long?", "answer": "For ever.", "lines": ["One hour"], "in_runs": 1, "of_runs": 2}]
    (tmp_path / "data").mkdir()
    again = lambda day, same, of: put(f"recording-again-{day}", date=day, recording_file=hashlib.sha256(of).hexdigest(), compared={"ends": {"runs": 5, "cases": 24, "same_in_every_run": same, "differ": {}}})  # noqa: E731
    again("2026-12-26", 24, b"an older recording")
    again("2026-12-27", 21, b"the recording")
    again("2026-12-28", 23, b"the recording")
    assert measured._again() is None  # there is no recording that they could be about
    (tmp_path / "data" / "demo.db").write_bytes(b"the recording")
    assert measured._again() == {"date": "2026-12-27", "runs": 5, "cases": 24, "same_in_every_run": 21}  # the first one about this recording
    way = lambda n: {"runs": [{"all": {"outdated": {"answers": 9, "found": n, "to_a_person": 0, "missed": 9 - n, "no_reply": 0}, "right": {"answers": 30, "false_alarms": 1}}}]}  # noqa: E731
    put("baseline-2026-12-27", date="2026-12-27", answers=44, ways={"nobody looks": way(0), "Putright": way(8)})
    put("baseline-letters-2026-12-27", date="2026-12-27")
    assert measured._baseline() == {"date": "2026-12-27", "answers": 44, "outdated": 9, "right": 30, "ways": [{"who": "nobody looks", "found": 0, "to_a_person": 0, "missed": 9, "no_reply": 0, "false_alarms": 1}, {"who": "Putright", "found": 8, "to_a_person": 0, "missed": 1, "no_reply": 0, "false_alarms": 1}]}
