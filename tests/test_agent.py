"""The agent's rules with a scripted model and a fake lab: no network, no key, no Docker."""
import asyncio
import time

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from putright import repair
from putright.proof import Proof, Rejected
from putright.review import Review


class FakeLab:
    package, root, roots, family, version, model, embedder, added = "lib", "lib.core", ("lib",), (), "1", 'Model("x")', "Embedder()", ()


GOOD = {"code": "from lib.core import A\na = A()", "check": "assert a", "explanation": "Use A.", "evidence": []}


def marks(*verdicts):
    """A second model that says these, in order, and stays with the last one. "" is no reply."""
    left = list(verdicts)

    async def review(*_, **__):
        said = left.pop(0) if len(left) > 1 else left[0]
        return Review(points=[], found={}, unproven=[], verdict=said) if said else None

    return review


def script(monkeypatch, *calls):
    """Make the model reply with these tool calls, in order. The last one repeats."""
    asked, offered = [], []

    def respond(messages, info):
        offered.append({t.name for t in info.output_tools})
        call = calls[min(len(asked), len(calls) - 1)]
        together = call if isinstance(call, list) else [call]  # a list is several calls in one reply
        asked.append(together[0][0])
        return ModelResponse(parts=[ToolCallPart(name, arguments) for name, arguments in together])

    monkeypatch.setattr(repair, "model", lambda _="": FunctionModel(respond))
    async def nothing(*_):
        return None

    monkeypatch.setattr(repair, "prove", lambda *_, **__: Proof("ran", "1", 2, 0, []))
    monkeypatch.setattr(repair, "read_the_words", lambda *_: None)
    monkeypatch.setattr(repair, "set_exam", nothing)
    monkeypatch.setattr(repair, "review", marks("send"))
    monkeypatch.setattr(repair, "PAUSE", 0)
    asked_and_offered[id(asked)] = offered
    return asked


asked_and_offered = {}
JUNK = ("cannot_answer", {"off_topic": False, "reason": "placeholder"})


def test_giving_up_before_trying_is_refused(monkeypatch):
    asked = script(monkeypatch, JUNK, JUNK, ("answered", GOOD))
    out = asyncio.run(repair.answer("How do I use A?", FakeLab()))
    assert out.status == "answered" and out.proof and asked == ["cannot_answer", "cannot_answer", "answered"]


def test_a_stuck_model_gets_one_clean_start_and_no_more(monkeypatch):
    asked = script(monkeypatch, JUNK, JUNK, JUNK, JUNK, ("answered", GOOD))
    assert asyncio.run(repair.answer("How do I use A?", FakeLab())).status == "answered" and len(asked) == 5
    asked = script(monkeypatch, JUNK)
    assert asyncio.run(repair.answer("How do I use A?", FakeLab())).status == "not answered" and len(asked) == 8


@pytest.mark.parametrize("reason", ["This is about the weather.", "placeholder"])
def test_a_question_about_something_else_is_declined_at_once(monkeypatch, reason):
    asked = script(monkeypatch, ("cannot_answer", {"off_topic": True, "reason": reason}))
    out = asyncio.run(repair.answer("What is the weather?", FakeLab()))
    assert out.status == "not answered" and out.result.off_topic and len(asked) == 1


@pytest.mark.parametrize(("said", "status", "times"), [
    (["send"], "answered", 1), (["improve"], "answered", 1), (["", "send"], "answered", 1), (["do not send", "send"], "answered", 2),
    ([""], "unchecked", 1), (["do not send", ""], "unchecked", 2), (["do not send"], "not answered", 2),
])  # fmt: skip
def test_code_that_nobody_checked_is_no_answer(monkeypatch, said, status, times):
    """It ran, and a silent second model was taken for a yes. An answer from a page was held back in the same case."""
    asked, seen = script(monkeypatch, ("answered", GOOD)), []
    monkeypatch.setattr(repair, "review", marks(*said))
    out = asyncio.run(repair.answer("How do I use A?", FakeLab(), watch=seen.append))
    assert (out.status, out.unchecked, len(asked)) == ("not answered" if status == "unchecked" else status, status == "unchecked", times)
    assert bool(out.proof) is (status == "answered")
    if out.unchecked:
        assert "gave no reply, twice" in out.result.reason and "a = A()" in out.result.reason, "the operator sees what was held back"
        assert seen[-1]["step"] == out.steps[-1]["step"] == "second model"


class ReadableLab(FakeLab):
    def names(self):
        return {}


def test_giving_up_is_not_on_offer_once_the_lookups_are_spent(monkeypatch):
    asked = script(monkeypatch, *[("search", {"word": "A"})] * 14, ("answered", GOOD))
    assert asyncio.run(repair.answer("How do I use A?", ReadableLab())).status == "answered"
    offered = asked_and_offered[id(asked)]
    assert offered[0] == {"answered", "cannot_answer"} and offered[-1] == {"answered"}


EMPTY = ("answered", {**GOOD, "code": "x"})


def test_empty_submissions_end_the_conversation_and_a_clean_one_begins(monkeypatch):
    asked = script(monkeypatch, EMPTY, EMPTY, ("answered", GOOD))
    out = asyncio.run(repair.answer("How do I use A?", FakeLab()))
    assert out.status == "answered" and len(asked) == 3
    asked = script(monkeypatch, EMPTY)
    assert asyncio.run(repair.answer("How do I use A?", FakeLab())).status == "not answered" and len(asked) == 4


def test_a_repair_gets_the_same_clean_start(monkeypatch):
    done = {**GOOD, "code": "from lib.core import B\nb = B()  # B replaces the class that was removed", "check": "assert b"}
    script(monkeypatch, ("repaired", {**done, "code": "x"}), ("repaired", {**done, "code": "x"}), ("repaired", done))
    monkeypatch.setattr(repair, "briefing", lambda case: "")
    out = asyncio.run(repair.repair(repair.Case("q", "a", [("lib.core", "A")], FakeLab(), FakeLab())))
    assert out.status == "repaired" and [s["ok"] for s in out.steps] == [False, False, True]


def test_after_an_empty_submission_the_agent_may_say_the_feature_is_gone(monkeypatch):
    why = "Release 2 has no question generator any more. I searched for question, dataset and pairs."
    asked = script(monkeypatch, ("repaired", {**GOOD, "code": "x"}), ("cannot_repair", {"reason": "placeholder"}), ("cannot_repair", {"reason": why}), ("repaired", {**GOOD, "code": "x"}))
    monkeypatch.setattr(repair, "briefing", lambda case: "")
    out = asyncio.run(repair.repair(repair.Case("q", "a", [("lib.core", "A")], FakeLab(), FakeLab())))
    offered = asked_and_offered[id(asked)]
    assert offered[0] == {"repaired"} and offered[1] == {"repaired", "cannot_repair"}
    assert out.status == "needs a person" and out.result.reason == why and len(asked) == 5  # the clean start got stuck, so the first reason stands


def test_a_real_failure_is_not_repeated(monkeypatch):
    done = {**GOOD, "code": "from lib.core import B\nb = B()  # B replaces the class that was removed", "check": "assert b"}
    asked = script(monkeypatch, ("repaired", done), ("cannot_repair", {"reason": "B needs a key that nobody has."}))

    def failed(*_, **__):
        raise Rejected("it failed on 1", tested=True)

    monkeypatch.setattr(repair, "prove", failed)
    monkeypatch.setattr(repair, "briefing", lambda case: "")
    out = asyncio.run(repair.repair(repair.Case("q", "a", [("lib.core", "A")], FakeLab(), FakeLab())))
    assert out.status == "needs a person" and out.result.reason.startswith("B needs") and asked == ["repaired", "cannot_repair"]


def test_two_packages_asked_for_at_once_are_both_there(monkeypatch):
    """Both calls run at the same time. The slower one used to put back a lab without the other's package."""

    class Growing(FakeLab):
        def __init__(self, added=()):
            self.added = added

        def plus(self, package):
            time.sleep(0.05)
            return Growing((*self.added, package))

    done = {**GOOD, "code": "from lib.core import B\nb = B()  # B replaces the class that was removed", "check": "assert b"}
    script(monkeypatch, [("add_package", {"package": "lib-one"}), ("add_package", {"package": "lib-two"})], ("repaired", done))
    monkeypatch.setattr(repair, "briefing", lambda case: "")
    monkeypatch.setattr(repair, "names_in", lambda package, day: ("1.0", {package: ["Thing"]}))
    case = repair.Case("q", "a", [("lib.core", "A")], FakeLab(), Growing())
    assert asyncio.run(repair.repair(case)).status == "repaired" and set(case.after.added) == {"lib-one", "lib-two"}
