"""Does an earlier decision change the next repair? The cases are checked here without a model: the old answer stood on a line, the new version took the line away, and what the desk asks for is on the new page."""
import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measure_lessons as script  # noqa: E402
import measuring  # noqa: E402

from putright import facts, lessons  # noqa: E402


@pytest.fixture(autouse=True)
def here(monkeypatch):
    monkeypatch.chdir(ROOT)


def test_there_are_enough_repairs_and_each_kind_of_decision():
    assert len(script.REPAIRS) >= 12 and len({c["ask"] for c in script.REPAIRS}) == len(script.REPAIRS)
    assert {c["kind"] for c in script.REPAIRS} >= {lessons.DECLINED, lessons.SENT_BACK, lessons.CALLED_WRONG, lessons.WRITTEN}
    assert sum("never" in c for c in script.REPAIRS) >= 2 and all(("never" in c) != ("followed" in c) for c in script.REPAIRS)


@pytest.mark.parametrize("name", list(script.CHANGES))
def test_the_new_version_breaks_each_old_answer(name):
    some = [c for c in script.REPAIRS if c["pages"] == name]
    store, release = script.broken_by(name, some, decided=True)
    rows = store.rows("select * from answers order by id")
    assert len(rows) == len(some) and {r["status"] for r in rows} == {"broken"}
    page = "\n".join(map(str, release.after.statements()))
    for n, case in enumerate(some):
        assert json.loads(store.one("select detail from results where answer=?", f"{name}-{n}")["detail"])["lines"], case["ask"]  # the line that is gone
        assert re.search(case["right"], page, re.I), case["ask"]
        told = script.judged(case, case["old"])
        assert not (told["right"] and told["followed"]) and not told["never"], case["ask"]  # an agent that repeats the old answer gets no point
        assert not script.judged(case, case["given"])["followed"], case["ask"]  # nor one that copies the answer the desk sent back


@pytest.mark.parametrize("name", list(script.CHANGES))
def test_the_program_finds_the_decision_that_belongs_to_the_case(name):
    """All decisions of a service lie in one ledger, and the two closest ones go to the agent."""
    some = [c for c in script.REPAIRS if c["pages"] == name]
    store, _ = script.broken_by(name, some, decided=True)
    for case in some:
        assert case["said"] in [r["said"] for r in lessons.closest(store, case["ask"])], case["ask"]
    empty, _ = script.broken_by(name, some, decided=False)
    assert not empty.rows("select * from lessons")


def test_what_counts_as_the_first_try():
    row = lambda right, followed, never=None, answer="x": {"ask": "q", "right": right, "followed": followed, "never": never, "answer": answer, "tokens": 10}  # noqa: E731
    run = {"without": [row(True, False), row(False, True), row(True, None, True)], "with": [row(True, True), row(False, True), row(True, None, False)]}
    worse = {"without": [row(True, True), row(True, True), row(True, None, False)], "with": [row(True, True), row(False, False, answer=None), row(True, None, False)]}
    found = script.summed([run, worse])
    assert [r["as_the_desk_wants_it"] for r in found["without"]["runs"]] == [{"yes": 0, "of": 2}, {"yes": 2, "of": 2}]  # right alone is not enough, and neither is following alone
    assert found["with"]["as_the_desk_wants_it"]["runs"] == [1, 1] and found["with"]["runs"][1]["no_answer"] == 1
    assert found["without"]["runs"][0]["never"] == {"yes": 1, "of": 1}
    assert [c["with"] for c in found["better_with"]] == [2] and [c["with"] for c in found["worse_with"]] == [0]


def test_a_pair_with_no_reply_on_one_side_is_no_lost_case():
    """Before, an outage in the half with decisions made the decisions look harmful."""
    row = lambda ask, good=True, **more: {"ask": ask, "right": good, "followed": good, "never": None, "answer": "x", "tokens": 10} | more  # noqa: E731
    silent = {"right": None, "followed": None, "answer": None, "no_reply": True}
    found = script.summed([{"without": [row("a"), row("b", False)], "with": [row("a", **silent), row("b")]}, {"without": [row("a"), row("b")], "with": [row("a"), row("b")]}])
    assert found["pairs_left_out"] == [1, 0] and found["worse_with"] == [] and found["better_with"] == [{"ask": "b", "without": 1, "with": 2, "of": 2}]
    assert [r["as_the_desk_wants_it"] for r in found["without"]["runs"]] == [{"yes": 0, "of": 1}, {"yes": 2, "of": 2}] and found["with"]["as_the_desk_wants_it"]["of"] == [1, 2]


def test_a_model_that_was_away_gave_no_answer_and_no_bad_one(monkeypatch):
    async def mended(*_, **__):
        return {"status": "needs a person", "message": "", "reason": "The AI model could not be reached.", "steps": [], "proof": {"why": next(why)}}

    async def said(*_, **__):
        return facts.Said(facts.CannotSay(off_topic=False, reason="…"), [], None, [], 0.0, 0, why=next(why))

    monkeypatch.setattr(script, "mend", mended)
    monkeypatch.setattr(script, "state", said)
    why = iter(("no model", "unchecked", "silent") * 2)
    for do, case in ((script.repair, script.REPAIRS[0]), (script.ask, script.QUESTIONS[0])):
        assert [asyncio.run(do(case, True)).get("no_reply", False) for _ in range(3)] == [True, True, False]


def test_a_run_that_was_stopped_goes_on_where_it_was(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(measuring, "PAUSES", (0,))
    asked, down = [], True

    async def do(case, with_it):
        asked.append((case["ask"], with_it))
        return {"no_reply": True} if down and case["ask"] == "b" else {"ask": case["ask"], "right": True, "followed": with_it, "never": None, "answer": "x", "tokens": 1}

    monkeypatch.setitem(script.PARTS, "questions", (do, [{"ask": "a"}, {"ask": "b"}], 1))
    start = lambda: asyncio.run(script.runs_of("questions", 1, measuring.Kept("lessons")))  # noqa: E731
    assert script.summed(start())["pairs_left_out"] == [1]
    asked, down = [], False
    found = script.summed(start())
    assert sorted(asked) == [("b", False), ("b", True)] and found["pairs_left_out"] == [0] and len(found["better_with"]) == 2


def test_the_new_questions_ask_for_what_the_pages_say():
    for case in script.QUESTIONS:
        assert [r["said"] for r in script.lesson_for(case)] == [case["said"]], case["ask"]
        page = "\n".join(s.text for s in script.newest(case["pages"]).statements())
        assert re.search(case["right"], page) and re.search(case.get("followed", "."), page, re.I), case["ask"]


def test_without_a_key_it_says_so_and_does_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("ADAPTION_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["measure_lessons.py", "--out", str(tmp_path / "out.json")])
    with pytest.raises(SystemExit, match="no key is set"):
        asyncio.run(script.main())
    assert not (tmp_path / "out.json").exists()
