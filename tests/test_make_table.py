"""No text may quote another number than the evidence holds. scripts/make_table.py knows every number that may be quoted, and where it came from."""
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import make_table  # noqa: E402


@pytest.fixture(scope="module")
def table():
    return make_table.make()


@pytest.mark.parametrize("file", make_table.public_texts(), ids=lambda f: f.name)
def test_no_public_text_quotes_another_number(file, table):
    found = make_table.complaints(file.read_text(encoding="utf-8"), table)
    assert not found, "\n".join(found)


def test_the_table_is_as_new_as_the_evidence(table):
    kept = json.loads(make_table.OUT.read_text(encoding="utf-8"))
    kept.pop("size")
    assert kept == json.loads(json.dumps(table)), "The evidence has changed. Run: uv run python scripts/make_table.py"


def test_every_row_says_where_its_number_came_from(table):
    names = [n["name"] for n in table["numbers"]] + [n["name"] for n in table["not_measured"]]
    assert len(set(names)) == len(names) == len(make_table.ROWS)
    assert all(n["value"] and n["file"].startswith("evidence/") and n["field"] for n in table["numbers"]) and all(n["how"].startswith("uv run") for n in table["not_measured"])
    by_name = {n["name"]: n["value"] for n in table["numbers"]}
    assert (by_name["langchain_broke"], by_name["both_checks_stopped_false_answers"], by_name["lookup_repaired"], by_name["broken_answers_that_lead_to_a_message"]) == ("462 of 598", "36 of 36", "203 of 249", "75 of 733")


@pytest.mark.parametrize(("text", "wrong"), [
    ("**36 of 36** false answers were stopped on the first run.", 0),
    ("<b>35&nbsp;of&nbsp;36</b> false answers were stopped on the first run.", 1),  # a pair that exists, in the wrong sentence
    ("We stopped 37 of 38 of them.", 1),  # a pair that is nowhere
    ("316 people had asked.", 1), ("315 people had asked.", 0),
    ("| **112&nbsp;of&nbsp;280** | public answers by staff, users and bots contradict it. **67** of them were right on their day. |", 1),
    ("6 of the 7 needless refusals are gone", 0), ("It read 13 as expected", 0), ("It read 14 as expected", 1),
    ("Our second model stopped 141 and passed 106 to 109.", 0), ("Our second model stopped 141 and passed 105 to 109.", 1),
    ("It refused 14 drafts that both had passed, 4 of them rightly.", 0), ("It refused 14 drafts that both had passed, 5 of them rightly.", 1),
    ("It gave the same verdict on 60 of 60.", 0), ("It gave the same verdict on 59 of 60.", 1),
    ("<!-- 1 of 2 -->A plan costs $5. We met 3 people on 4 December.", 0),
])  # fmt: skip
def test_what_counts_as_another_number(text, wrong, table):
    assert len({line.split('"')[1] for line in make_table.complaints(text, table)}) == wrong


def of_the_benchmarks(number):
    """One section, and its line in the table on top."""
    whole = (ROOT / "docs" / "benchmarks.md").read_text(encoding="utf-8")
    return re.search(rf"(?m)^\| \[{number}\].*$", whole)[0] + "\n" + whole.split(f"\n## {number}. ")[1].split("\n## ")[0]


def test_the_section_on_two_real_bots_says_what_the_files_hold(table):
    """What a reader made of the 26, and how the answers were picked, was in the files and in no text."""
    said, rows = of_the_benchmarks(14), {n["name"]: n for n in table["numbers"] if n["name"].startswith("real_bot_")}
    assert not make_table.complaints(said, table)
    for name, (_, patterns) in make_table.OF_TWO_BOTS.items():
        assert not patterns or re.search(patterns[0].replace("#", make_table.NUMBER), make_table.plain(said)), f"{name} is not said there any more, so nothing guards it"
    for right, wrong in (("found 3 of these 26 untrue", "found 2 of these 26 untrue"), ("untrue and 7 misleading, the 3", "untrue and 6 misleading, the 3"), ("At Dify 14 of the 20", "At Dify 13 of the 20"), ("rewrote 7 of them, 6 without", "rewrote 7 of them, 5 without"), ("none of the 5", "none of the 4"),
                         ("Of the 16 that", "Of the 15 that"), ("$5. 10 of these", "$5. 11 of these"), ("a letter, and 6 would", "a letter, and 5 would"), ("each of the 25 new", "each of the 24 new"), ("new value and 1 was", "new value and 2 was")):  # fmt: skip
        assert right in said and make_table.complaints(said.replace(right, wrong), table), wrong
    held = make_table.load("real-bot-letters")["what"]
    assert "each service judged by a fresh AI agent" in held and "Two fresh AI agents that did not know the product, one for each service," in said and "The same reader" not in said, "nobody read the letters of both"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "now name the new value, at the first run. [What a reader made of them, and of the others](docs/benchmarks.md#14-" in readme, "26 of 37 is a count of values, and the way to the reader's opinion stands beside it"
    assert (rows["real_bot_corrected_to_the_new_value"]["value"], rows["real_bot_new_value_and_untrue"]["value"], rows["real_bot_new_value_and_misleading"]["value"]) == ("26 of 37", "3 of 26", "7 of 26")


def test_the_section_names_the_answers_it_speaks_of():
    """The three letters on which the reader and our label differ, and the five answers about a setting that is on no page."""
    said, answers = of_the_benchmarks(14), {a["number"]: a for a in make_table.load("real-bot-dify-2026-12-26")["answers"]}
    named = lambda words: [f"dify-{n}" for n in re.findall(r"\d+", re.search(words, said)[1])]  # noqa: E731
    read = {r["number"]: r for r in make_table.load("real-bot-letters")["letters"]}
    assert named(r"Dify letters \((.*?)\)") == [n for n, a in answers.items() if a.get("told") and a["today"] == "still true" and read[n]["verdict_right"] == "yes"]
    assert named(r"Another 5 of Dify's answers \((.*?)\)") == [n for n, a in answers.items() if a["today"] == "not on the page"]
    ends = [(a["end"], "GRAPH_ENGINE_MIN_WORKERS" in a.get("new_answer", "")) for a in answers.values() if a["today"] == "not on the page"]
    assert "none was taken back, 4 were left to a person, and 1 got a new answer that does not name the setting" in said and sorted(ends) == [("corrected", False), ("for a person", False), ("not settled", False), ("not settled", False), ("partly checked", False)]


def test_the_fact_sheet_is_not_older_than_the_results_it_names():
    sheet = (ROOT / "docs" / "fact-sheet.md").read_text(encoding="utf-8")
    state = time.strptime(re.search(r"State: (\d+ \w+ \d{4})\.", sheet)[1], "%d %B %Y")
    assert state >= max(time.strptime(day, "%Y-%m-%d") for day in re.findall(r"(\d{4}-\d{2}-\d{2})\.json", sheet))


def test_in_the_first_blind_set_each_false_answer_stands_beside_its_line(table):
    """Section 1 says so, because that is easier than real use. That the lines really speak against the answers was read, not counted."""
    said = make_table.plain(of_the_benchmarks(1))
    false = [a for a in json.loads((ROOT / "data" / "fact-attacks-fresh.json").read_text(encoding="utf-8")) if not a["fit"]]
    assert "In this first set each false answer stands beside the line that speaks against it." in said and len(false) == 36 and all(a["because"] for a in false)
    second = next(n for n in table["numbers"] if n["name"] == "blind_pages_second_model_false")
    assert set(second["runs"]) == {"60 of 60"} and "On this set the second model alone stopped all 60, so plain code added no catch here." in said


def test_the_first_result_counts_and_a_rehearsal_never(tmp_path, monkeypatch):
    monkeypatch.setattr(make_table, "EVIDENCE", evidence := tmp_path / "evidence")
    evidence.mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "demo.db").write_bytes(b"the recording")
    make_table.load.cache_clear()
    try:
        assert make_table.load("loops-*") is None
        for name, found in (("loops-2026-12-24", {"stand_in": True, "of": 0}), ("loops-2026-12-26-2", {"of": 2}), ("loops-2026-12-26", {"of": 1}), ("loops-2026-12-27", {"of": 3})):
            (evidence / f"{name}.json").write_text(json.dumps(found), encoding="utf-8")
        make_table.load.cache_clear()
        assert make_table.load("loops-*") == {"of": 1}
        for day, about in (("2026-12-24", b"an older recording"), ("2026-12-25", b"the recording")):  # the numbers of an older recording would stay in the README, and nobody would be told
            (evidence / f"cost-{day}.json").write_text(json.dumps({"day": day, "recording_file": hashlib.sha256(about).hexdigest()}), encoding="utf-8")
        assert make_table.load("cost-*")["day"] == "2026-12-25"
    finally:
        make_table.load.cache_clear()


def test_results_with_several_runs_allow_each_of_them_and_no_mean(monkeypatch):
    """The shapes that the measuring scripts write, so that a new result is found in the table at once."""
    spread = lambda *some: {"runs": list(some)}  # noqa: E731
    row = {"false_answers": 60, "true_answers": 40, "table": [{"false_stopped": spread(40), "true_stopped": spread(1)}, {"false_stopped": spread(58, 57, 58), "true_stopped": spread(3, 3, 2), "false_no_reply": spread(1, 0, 0), "true_no_reply": spread(1, 0, 0)}]}
    counted = {"all": {"outdated": {"answers": 28, "found": 20, "missed": 2, "to_a_person": 6}, "right": {"answers": 27, "false_alarms": 1}}}
    new = {"blind-attacks-*": {"sets": {"blind-pages": row}}, "baseline-*": {"ways": {"one plain request": {"runs": [counted]}, "Putright": {"runs": [counted, counted]}}},
           "recording-again-*": {"compared": {"ends": {"runs": 5, "cases": 24, "same_in_every_run": 22}}}, "loops-*": {"ran_to_the_end": 3, "of": 3, "without_an_error": 2},
           "cost-*": {"each": {"reading": {"requests": {"mean": 1.5}, "all_tokens": 4087}, "repair": {"cases": 0}}},
           "lessons-*": {"result": {"repairs": {way: {"as_the_desk_wants_it": spread(5, 6) | {"of": of}} for way, of in (("without", [11, 12]), ("with", 12))}}}}  # fmt: skip
    old = make_table.load
    monkeypatch.setattr(make_table, "load", lambda name: new.get(name) if "*" in name else old(name))
    monkeypatch.setattr(make_table, "public", lambda _: 1)
    by_name = {n["name"]: n for n in make_table.make()["numbers"]}
    assert by_name["blind_pages_all_checks_false"]["runs"] == ["58 of 60", "57 of 60", "58 of 60"] and by_name["blind_pages_code_false"]["value"] == "40 of 60"
    assert by_name["blind_pages_without_a_reply"]["runs"] == ["2 of 100", "0 of 100", "0 of 100"]  # nobody may read them as stopped
    assert by_name["recording_ends_the_same_way"]["value"] == "22 of 24" and by_name["baseline_putright_outdated_found"]["value"] == "20 of 28" and by_name["loops_on_the_final_code_without_an_error"]["value"] == "2 of 3"
    assert by_name["requests_for_one_reading"]["value"] == "1.5" and "requests_for_one_repair" not in by_name and by_name["first_try_with_earlier_decisions"]["value"] == "5 of 12 / 6 of 12"
    assert by_name["first_try_without_earlier_decisions"]["runs"] == ["5 of 11", "6 of 12"]  # a case without a reply was left out of the first run
    assert not make_table.complaints("It stopped 57 of 60.", {"numbers": [*by_name.values()]}) and make_table.complaints("It stopped 57.7 of 60.", {"numbers": [*by_name.values()]})
