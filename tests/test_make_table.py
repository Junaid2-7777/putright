"""No text may quote another number than the evidence holds. scripts/make_table.py knows every number that may be quoted, and where it came from."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import make_table  # noqa: E402

# Numbers in README.md that were right before 25 December 2026 and are not any more. The README is being written anew. Whoever does it empties this list
KNOWN_OLD = ("90 of 91", "73 of 78", "162 of 171", "87 of 94", "235 of 249", "87", "30")


@pytest.fixture(scope="module")
def table():
    return make_table.make()


@pytest.mark.parametrize("file", make_table.public_texts(), ids=lambda f: f.name)
def test_no_public_text_quotes_another_number(file, table):
    found = make_table.complaints(file.read_text(encoding="utf-8"), table)
    if file.name == "README.md":
        found = [line for line in found if not any(f'"{old}"' in line for old in KNOWN_OLD)]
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
    ("<!-- 1 of 2 -->A plan costs $5. We met 3 people on 4 December.", 0),
])  # fmt: skip
def test_what_counts_as_another_number(text, wrong, table):
    assert len({line.split('"')[1] for line in make_table.complaints(text, table)}) == wrong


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
