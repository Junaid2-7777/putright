"""The second model may stop an answer and never approve one. So silence is no yes, a written remark is an objection, and a reason says which of them it was."""
import asyncio

import pytest
from test_facts import FREE, YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import facts
from putright.facts import CannotSay, Marks, Stated, state

GONE = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
NOW = {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "It was 40 pulls per hour."}


def ask(pages, **more):  # noqa: F811
    return asyncio.run(state("How many pulls are free?", pages[0], **more))


def test_a_silent_second_model_is_no_yes(monkeypatch, pages):  # noqa: F811
    """With the gate alone, a false sentence without a number reached the visitor in two seconds."""
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), marks=None)
    said = ask(pages)
    assert isinstance(said.result, CannotSay) and said.lines == [] and not said.settled
    assert "gave no reply" in said.result.reason and FREE["answer"] in said.result.reason, "the operator sees what was held back"


def test_it_is_asked_once_more(monkeypatch, pages):  # noqa: F811
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), marks=[None, YES])
    assert ask(pages).result.answer == FREE["answer"]


def test_no_correction_leaves_on_the_gate_alone(monkeypatch, pages):  # noqa: F811
    answer = {"question": "How many pulls are free?", "body": FREE["answer"]}
    for marks, status in ((None, "needs a person"), (YES, "repaired")):
        script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", NOW), marks=marks)
        row = asyncio.run(facts.correct(answer, {"lines": GONE}, GONE, pages[1], "1 May 2025", "1 June 2025"))
        assert row["status"] == status and bool(row["message"]) is (marks is YES), "nothing is written that nobody checked"
