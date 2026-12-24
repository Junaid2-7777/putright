"""The recorded run, done again several times: what counts as the same end, and that nothing touches the recording itself."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measure_recording as script  # noqa: E402

from putright.libraries import LIBRARIES  # noqa: E402
from putright.store import SCRIPT, Store  # noqa: E402


def repair(status: str, approval: str = "waiting", still_true: bool = False) -> dict:
    return {"status": status, "approval": approval, "proof": json.dumps({"still_true": still_true})}


def answer(status: str, unchecked: bool = False) -> dict:
    return {"status": status, "check_data": json.dumps({"unchecked": ["5 GB"] if unchecked else []})}


def test_the_versions_and_the_approvals_come_from_the_recording(tmp_path):
    before = hashlib.sha256(script.RECORDING.read_bytes()).hexdigest()
    found = script.rounds()
    assert found[0][0] == "2025.1.21" and found[0][2] and not found[-1][2]  # the last one is for the visitor to decide
    assert len(script.ends(script.RECORDING)) == 24 and script.requests_of_the_recording() > 100
    assert hashlib.sha256(script.RECORDING.read_bytes()).hexdigest() == before
    store = Store(tmp_path / "another.db")
    store.put("release", found[-1][0])
    store.event("imported", "Loaded 1 past answer.")
    store.add_answer(id="a", source="file", person="p", question="q", body="b", answered="2025-01-01", release=found[-1][0], check_kind="pages", check={}, thread_open=None)
    columns = "answer, before_release, after_release, status, method, message, reason, action, proof, approval, decided_by, at"
    for version, by in ((found[0][0], "Putright"), (found[-1][0], SCRIPT)):
        known = [c["name"] for c in store.rows("pragma table_info(repairs)")]
        row = {"answer": "a", "before_release": version, "after_release": version, "status": "repaired", "method": "agent", "message": "", "reason": "", "action": "tell", "proof": "{}", "approval": "approved", "decided_by": by, "at": "2025-01-01"}
        use = [c for c in columns.split(", ") if c in known]
        store.write(f"insert into repairs({','.join(use)}) values({','.join('?' * len(use))})", *(row[c] for c in use))
    assert [approves for *_, approves in script.rounds(tmp_path / "another.db")] == [False] * (len(found) - 1) + [True]  # what the program closed by itself is no decision of the script


@pytest.mark.parametrize(("said", "repairs", "end"), [
    (answer("broken"), [repair("repaired")], "corrected"),
    (answer("broken"), [repair("taken back")], "taken back"),
    (answer("broken"), [repair("needs a person")], "left to a person"),
    (answer("corrected"), [repair("repaired", "approved"), repair("repaired", "approved", still_true=True)], "corrected"),  # confirmed after a correction
    (answer("corrected"), [repair("repaired", "approved", still_true=True)], "confirmed"),
    (answer("broken"), [repair("repaired", "overtaken"), repair("needs a person")], "left to a person"),
    (answer("fine"), [], "confirmed"), (answer("fine", unchecked=True), [], "left to a person"), (answer("unknown"), [], "left to a person"),
])  # fmt: skip
def test_how_an_answer_ended(said, repairs, end):
    assert script.in_the_end(said, repairs) == end


def test_the_story_of_the_recorded_run_uses_the_same_words():
    story = pytest.importorskip("putright.story", reason="the story of the recorded run is not in this branch yet")
    assert story.ENDS == script.ENDS
    repairs: dict[str, list[dict]] = {}
    for r in script.rows(script.RECORDING, "select * from repairs order by id"):
        repairs.setdefault(r["answer"], []).append(r)
    for a in script.rows(script.RECORDING, "select * from answers"):
        assert story._in_the_end(a, repairs.get(a["id"], [])) == script.in_the_end(a, repairs.get(a["id"], []))


def test_what_is_compared():
    one = lambda end, letter="": {"end": end, "letter": letter, "way": []}  # noqa: E731
    runs = [{"a": one("corrected", "200 per 6 hours."), "b": one("corrected", "It is 100."), "c": one("taken back"), "d": one("confirmed")},
            {"a": one("corrected", "In 6 hours 200."), "b": one("corrected", "It is 200."), "c": one("corrected", "New."), "d": one("confirmed")}]  # fmt: skip
    found = script.compared(runs, {"a": one("corrected"), "b": one("corrected"), "c": one("corrected"), "d": one("confirmed")})
    assert found["ends"]["same_in_every_run"] == 3 and found["ends"]["differ"] == {"c": ["taken back", "corrected"]}
    assert found["as_in_the_recording"] == [3, 4]
    assert (found["corrected_in_every_run"], found["with_the_same_figures"]) == (2, 1) and list(found["other_figures"]) == ["b"]  # the same end with another figure is not the same answer
    assert script.in_one_sentence(found) == "In 2 runs 3 of 4 answers ended the same way every time."


def test_later_versions_are_hidden_for_a_round_only():
    every = dict(LIBRARIES["demo"].releases)
    with script.pages_until("2025.1.21"):
        assert list(LIBRARIES["demo"].releases) == ["2025.1.21"]
    assert LIBRARIES["demo"].releases == every


def test_work_that_stopped_is_taken_up_again_and_not_for_ever():
    states = [{"work": {"running": "", "again": []}, "can_carry_on": n < 2} for n in range(3)]
    taken = []
    assert not script.until_quiet(lambda: states.pop(0), lambda: taken.append(1), 0)["can_carry_on"] and len(taken) == 2
    with pytest.raises(SystemExit, match="start the same command again"):
        script.until_quiet(lambda: {"work": {"running": "", "again": []}, "can_carry_on": True}, lambda: None, 0)


def test_the_clock_of_each_round_comes_from_the_recording(tmp_path):
    store, versions = Store(tmp_path / "a.db"), list(LIBRARIES["demo"].releases)
    store.put("release", versions[-1])
    for at, kind, text in (("2025-02-21T09:00:00+00:00", "imported", "Loaded 24 past answers."), ("2025-03-27T09:00:00+00:00", "release", f"Release {versions[1]} arrived.")):
        store.write("insert into events(at,kind,text) values(?,?,?)", at, kind, text)
    assert [(version, day) for version, day, _ in script.rounds(tmp_path / "a.db")][:2] == [(versions[0], "2025-02-21"), (versions[1], "2025-03-27")]
