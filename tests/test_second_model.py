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


LEGACY = "The answer omits the legacy-plan condition, so a reader on a legacy Pro plan may not get this."


@pytest.mark.parametrize("remark", [{"problem": LEGACY}, {"contradiction": "Another line says 50."}])
def test_a_written_remark_is_an_objection_whatever_is_ticked(monkeypatch, pages, remark):  # noqa: F811
    """In the recorded run it wrote this, ticked "supported" beside it, and the answer went on its way."""
    ticked = Marks(supported=True, answers_it=True, **remark)
    asked = script(monkeypatch, LOOK, ("stated", FREE), marks=ticked)
    said = ask(pages)
    assert isinstance(said.result, CannotSay) and said.why == "disputed" and next(iter(remark.values())).rstrip(".") in said.result.reason
    assert asked.count("stated") == 2, "the agent got one chance to put it right"
    script(monkeypatch, LOOK, ("stated", FREE), marks=[ticked, YES])
    assert ask(pages).result.answer == FREE["answer"]


@pytest.mark.parametrize("remark", [
    "None. The answer matches the statements.", "No objections. All good.", "All good.", "Looks good.", "The answer matches the page.", "The statements support the answer.", "I found no problem.", "I see no contradiction.", "I do not see any problem.",
    "Every sentence of the answer follows from statement 3.", "It answers the question.", "The answer settles the question.", "No sentence is unsupported.", "Everything checks out.",
    "None", "none.", "N/A", "No problem.", "No problems found.", "no", "-", "Nothing.", "Nothing is missing.", "There is no contradiction.", "No contradictions found among the lines.", "No missing conditions.", "No condition is missing.",
    "The answer is supported.", "The answer is fully supported by the statements.", "Every sentence of the answer is supported by statement 5. No issue found.", "Everything follows from the statements.",
    "The other lines do not disagree with the answer.", "None of the other lines contradict it", "No other line disagrees with the answer.", "(none)",
])  # fmt: skip
def test_a_remark_that_finds_no_fault_is_no_objection(monkeypatch, pages, remark):  # noqa: F811
    marks = Marks(supported=True, answers_it=True, problem=remark, contradiction=remark)
    assert (marks.problem, marks.contradiction) == ("", "")
    script(monkeypatch, LOOK, ("stated", FREE), marks=marks)
    assert ask(pages).result.answer == FREE["answer"]


@pytest.mark.parametrize("remark", [
    LEGACY, "The answer is supported, but the start date is missing.", "No statement supports the second sentence.", "No line says that it counts per address.", "None of the statements mention a trial.", "It is only true for paid plans.",
    "The limit is not per user.", "Nothing in the statements says that it is free.", "Not supported.", "No. The page says 50.", "The answer is correct. The per-address condition is missing.", "Missing condition: per IP address.",
    "The answer is supported by a line about another plan.", "No issue with the number, the unit is wrong.", "The answer matches the wrong plan.", "The statements support a different number.", "It answers another question.", "I found no line that says so.",
    "The answer is supported by an outdated line.", "All sentences are supported by the old page.", "The answer matches statement 3, which is about teams.", "Looks good for paid plans.", "I see no support for the second sentence.",
    "The answer is supported by statement 5 and leaves out the start date.", "No condition for legacy plans is mentioned.", "Statement 3 disagrees with the answer.", "The answer is incorrect.",
])  # fmt: skip
def test_a_remark_that_names_a_fault_is_kept(remark):
    assert Marks(supported=True, answers_it=True, problem=remark).problem == remark
