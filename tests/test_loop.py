"""The loop with a fake lab: no Docker, no network, no model."""
import asyncio
from datetime import date

import pytest

from putright import engine
from putright.engine import Release
from putright.moves import RELEASE, Move
from putright.store import Store


class FakeLab:
    package, root, roots, family = "lib", "lib.core", ("lib",), ()

    def __init__(self, version, missing=(), works=True):
        self.version, self.missing, self.works = version, set(missing), works

    def probe(self, pairs):
        return {p: "missing" if p in self.missing else "ok" for p in pairs}

    def run(self, code, stub=False):
        return {"ok": self.works, "error": "it broke", "printed": "", "lines": list(range(1, 50)), "model_calls": 0}


OLD, NEW = ("lib.core", "Old"), ("lib.core.new", "Old")
CODE = "from lib.core import Old\nx = Old()"


@pytest.fixture
def world(monkeypatch):
    store = Store()
    for name, pairs in (("fine", [("lib.core", "Fine")]), ("broke", [OLD]), ("never", [("lib.core", "Ghost")])):
        store.add_answer(id=name, source="live", person=name, question="q", body=f"```python\n{CODE}\n```", answered="2025-07-20", release="1", check_kind="imports", check={"imports": pairs}, thread_open=True)
    monkeypatch.setattr(engine, "find_move", lambda old, *_: Move(OLD, NEW, RELEASE) if old == OLD else None)
    return store, Release(FakeLab("1", [("lib.core", "Ghost")]), FakeLab("2", [OLD, ("lib.core", "Ghost")]), "2025-07-30", date(2025, 7, 30))


def test_only_answers_this_release_broke_are_called_broken(world):
    store, release = world
    assert engine.retest(store, release) == {"fine": 1, "broken": 1, "already broken": 1}


def test_a_moved_import_is_repaired_without_a_model(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "repair", lambda *_: pytest.fail("the agent must not be called"))
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert (row["status"], row["method"], row["action"]) == ("repaired", "lookup", "tell")
    assert row["code"] == "from lib.core.new import Old\nx = Old()" and row["code"] in row["message"]
    assert "I did not run the rest of your code" in row["message"]
    assert store.inbox("broke") == [], "nothing is sent before a person approves"


def test_no_certain_home_and_no_agent_means_a_person(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release, use_agent=False))
    assert (row["status"], row["action"], row["message"]) == ("needs a person", "needs a person", "")


def test_when_a_person_and_the_check_disagree_the_operator_decides(world):
    store, release = world
    assert asyncio.run(engine.reported(store, store.one("select * from answers where id='fine'"), "it crashed", release)) == "fine"
    row = store.one("select * from repairs where answer='fine'")
    assert row["status"] == "needs a person" and "it crashed" in row["reason"] and store.inbox("fine") == []


def test_a_report_the_check_confirms_starts_a_repair(world):
    store, release = world
    assert asyncio.run(engine.reported(store, store.one("select * from answers where id='broke'"), "ImportError", release)) == "broken"
    assert store.one("select status from repairs where answer='broke'")["status"] == "repaired"


def test_a_reviewer_objection_gets_one_more_try_and_no_more(world, monkeypatch):
    from putright.proof import Proof
    from putright.repair import Outcome, Repaired
    from putright.review import Review

    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    seen, verdicts = [], iter(["no", "yes"])

    async def repair(case, *_):
        seen.append(case.objection)
        code = f"from lib.core.new import Old\nx = Old()  # try {len(seen)}"
        return Outcome("repaired", Repaired(code=code, check="assert x", explanation="Moved.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 10)

    async def review(*_):
        verdict = next(verdicts)
        return Review(missing="It never searches." if verdict == "no" else "", does_the_job=verdict)

    monkeypatch.setattr(engine, "repair", repair)
    monkeypatch.setattr(engine, "review", review)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert seen == ["", "It never searches."] and row["status"] == "repaired" and "try 2" in row["code"]

    verdicts, seen[:] = iter(["no", "no"]), []
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert len(seen) == 2 and row["status"] == "needs a person" and "It never searches." in row["reason"]


def test_a_stuck_agent_gets_one_clean_start_but_a_real_failure_is_not_repeated(world, monkeypatch):
    from putright.repair import CannotRepair, Outcome

    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    for ran_something, tries in ((False, 2), (True, 1)):
        seen = []

        async def repair(case, *_, seen=seen, ran_something=ran_something):
            seen.append(case.lookups_left)
            case.lookups_left, case.tested = 0, ran_something
            return Outcome("needs a person", CannotRepair(reason="stuck"), None, [], 1.0, 10)

        monkeypatch.setattr(engine, "repair", repair)
        row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
        assert seen == [14] * tries and row["status"] == "needs a person" and row["reason"] == "stuck"


def test_the_proof_becomes_the_check_for_the_next_release(world):
    store, release = world
    asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    repair = store.one("select * from repairs where answer='broke'")
    with pytest.raises(ValueError, match="exactly as it was proven"):
        store.approve(repair["id"], "Use something else entirely.")
    store.approve(repair["id"], "Sorry about that.\n\n" + repair["message"])
    again = Release(release.after, FakeLab("3", [NEW]), "2025-09-01", date(2025, 9, 1))
    assert engine.retest(store, again)["broken"] == 1, "the next release broke the corrected code, not the old one"
    assert store.one("select status, release, original_release from answers where id='broke'") == {"status": "broken", "release": "2", "original_release": "1"}


def test_a_silent_reviewer_does_not_withdraw_its_objection(world, monkeypatch):
    from putright.proof import Proof
    from putright.repair import Outcome, Repaired
    from putright.review import Review

    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    replies = iter([Review(missing="It never searches.", does_the_job="no"), None])

    async def repair(*_):
        return Outcome("repaired", Repaired(code="x = 1", check="assert x", explanation="Moved.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 10)

    async def review(*_):
        return next(replies)

    monkeypatch.setattr(engine, "repair", repair)
    monkeypatch.setattr(engine, "review", review)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert row["status"] == "needs a person" and "It never searches." in row["reason"]
