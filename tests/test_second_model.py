"""The second model may stop an answer and never approve one. So silence is no yes, a written remark is an objection, and a reason says which of them it was."""
import asyncio

import httpx
import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from test_facts import FREE, YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import facts, settings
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


LOOK = ("search", {"words": "free pulls"})
WRONG = FREE | {"answer": "The Free plan allows 50 pulls per hour."}
NO = Marks(supported=False, answers_it=True, problem="The start date is missing.")
TWO_LINES = Marks(supported=True, answers_it=True, contradiction="One line says 40, another says 50.")
SILENT, ELSEWHERE = ({"off_topic": off, "reason": "Nothing there."} for off in (False, True))


@pytest.mark.parametrize(("calls", "marks", "why"), [
    ([LOOK, ("stated", FREE)], YES, ""),
    ([LOOK, ("cannot_say", SILENT)], YES, "silent"),
    ([("cannot_say", ELSEWHERE)], YES, "off topic"),
    ([LOOK, ("stated", FREE)], TWO_LINES, "disputed"),
    ([LOOK, ("stated", FREE), ("cannot_say", SILENT)], TWO_LINES, "disputed"),
    ([LOOK, ("stated", FREE)], NO, "disputed"),
    ([LOOK, ("stated", FREE)], None, "unchecked"),
    ([LOOK, ("stated", FREE)], [NO, None], "unchecked"),
    ([("down", {})], YES, "no model"),
    ([LOOK, ("stated", WRONG)], YES, "stopped"),  # refused by the gate until it had no tries left
    ([LOOK], YES, "stopped"),  # it never answers, so its limit of requests ends it
])  # fmt: skip
def test_a_question_without_an_answer_says_why(monkeypatch, pages, calls, marks, why):  # noqa: F811
    script(monkeypatch, *calls, marks=list(marks) if isinstance(marks, list) else marks)
    said = ask(pages)
    assert said.why == why and said.settled is (why == "silent"), said.result
    assert isinstance(said.result, Stated) is (why == "")


def refuses(code):
    return lambda: ModelHTTPError(code, "model", {"message": "Incorrect key provided: sk-1234"})


@pytest.mark.parametrize(("problem", "says"), [
    (refuses(401), "does not accept the key (status 401)"), (refuses(429), "limit is used up"), (refuses(500), "its server failed"),
    (lambda: httpx.ConnectError("no route"), "no connection"), (lambda: ConnectionResetError("reset"), "no connection"), (lambda: settings.NoKey("No model key."), "no key is set"),
])  # fmt: skip
def test_a_provider_that_fails_is_no_page_that_is_silent(monkeypatch, pages, problem, says):  # noqa: F811
    """The visitor read that the page does not settle the question, which was untrue."""
    def respond(*_):
        raise problem()

    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    said = ask(pages)
    assert said.why == "no model" and says in said.result.reason and "sk-" not in said.result.reason and "the page supports" not in said.result.reason
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": GONE}, GONE, pages[1], "1 May 2025", "1 June 2025"))
    assert row["status"] == "needs a person" and row["proof"]["why"] == "no model", "an answer is not taken back because a server is down"


def test_a_key_that_is_missing_from_the_start(monkeypatch, pages):  # noqa: F811
    def model(_=""):
        raise settings.NoKey("No model key.")

    monkeypatch.setattr(facts, "model", model)
    assert ask(pages).why == "no model"


def test_a_provider_that_is_back_at_the_second_try_answers(monkeypatch, pages):  # noqa: F811
    asked = []

    def respond(messages, info):
        asked.append(1)
        if len(asked) == 1:
            raise ModelHTTPError(503, "model")
        name, given = LOOK if len(asked) == 2 else ("stated", FREE)
        return ModelResponse(parts=[ToolCallPart(name, given)])

    script(monkeypatch)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    assert ask(pages).result.answer == FREE["answer"]
