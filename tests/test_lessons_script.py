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

from putright import lessons  # noqa: E402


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
