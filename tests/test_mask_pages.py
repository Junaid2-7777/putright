"""The lines of a public page reach the agent, the second model, an evaluation and the trace as they stand there. What people wrote beside them does not. The service, its page and the people here are made up."""
import asyncio
import json
from pathlib import Path

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from putright import cloud, facts, mask, pages, tracing

PAGE = """# Settings

- `UPLOAD_MAX_BYTES` is 209715200 by default, which is 200 MB for each file.
- `MAX_ITEMS_IN_A_LIST` may be 999999999 at most.
- To make a key, run `SECRET_KEY=python3 -c "import secrets"` in "any" shell.
- Write to help@kite.example if a file is larger.

## Numbers

| Name | Example |
|---|---|
| Order number | 48213377 |
| 123456789 | |
"""


@pytest.fixture
def kite(tmp_path, monkeypatch) -> pages.Pages:
    monkeypatch.setattr(mask, "WRITTEN", type(mask.WRITTEN)(maxlen=5))
    (tmp_path / "2026-01-05").mkdir()
    (tmp_path / "2026-01-05" / "settings.md").write_text(PAGE, encoding="utf-8")
    made = pages.Pages("kite", tmp_path, "2026.1.5")
    yield made if made.statements() else None
    pages.READ.pop(Path(tmp_path / "2026-01-05"), None)


def all_lines(kite: pages.Pages) -> str:
    return facts.shown(kite, list(range(len(kite.statements()))))


def test_every_line_of_a_page_stays_and_would_not_without_the_page(kite, monkeypatch):
    told = all_lines(kite)
    assert mask.hide(told) == told
    monkeypatch.setattr(mask, "READ", {})
    for value in ("209715200", "999999999", "python3", "help@kite.example"):
        assert value in told and value not in mask.hide(told)


def test_a_value_that_no_page_holds_is_not_searched_for_line_by_line(monkeypatch):
    """A message may hold hundreds of numbers, and a service may have many versions of its pages."""

    class Page(str):
        def find(self, *_):
            pytest.fail("the whole page was searched")

    monkeypatch.setattr(mask, "READ", {1: Page("The limit is 482133770 for each file.\n")})
    assert mask.hide("My order number is 48213377.") == "My order number is [number]."


def test_the_same_value_in_the_words_of_a_person_is_masked(kite):
    asked = "My order number is 48213377, my mail is ann@example.com. Is 209715200 or 123456789 mine? See help@kite.example."
    hidden = mask.hide(asked)
    assert not any(value in hidden for value in ("48213377", "ann@example.com", "209715200", "123456789", "help@kite.example"))


def test_a_question_beside_the_lines_of_a_page_is_masked_and_the_lines_are_not(kite):
    prompt = f"<question>\nMy phone is 5552671044 and my order number is 77120934. How large may a file be?\n</question>\n\n<statements>\n{all_lines(kite)}\n</statements>"
    hidden = mask.hide(prompt)
    assert "5552671044" not in hidden and "77120934" not in hidden and all_lines(kite) in hidden


def test_a_value_that_a_person_gave_too_gets_the_same_word_on_the_page(kite):
    """Else a model that compares the two would see [number] on one side and the figure on the other."""
    question, lines = "Is it still 209715200?", all_lines(kite)
    m = mask.Mask([question, lines])
    assert m.hide(question) == "Is it still [number]?" and "`UPLOAD_MAX_BYTES`".strip("`") + " is [number] by default" in m.hide(lines) and "999999999" in m.hide(lines)


def test_a_short_number_of_a_person_says_nothing_about_the_same_number_on_the_page(monkeypatch):
    """A ticket may have the number of a port. With four digits that is chance, and the page has to stay true."""
    line = "The database listens on port 5432 by default."
    monkeypatch.setattr(mask, "READ", {1: f"{line}\n"})
    assert line in mask.hide(f"My ticket 5432 is open.\n\n[1] (Settings) {line}")


def test_a_trace_and_an_evaluation_hold_the_line_and_not_the_person(kite, monkeypatch):
    line = next(s for s in kite.statements() if "python3" in s.text)
    told = tracing.text({"question": "I am ann@example.com", "lines": [{"under": line.under, "text": line.text}], "seen": all_lines(kite)})
    assert "ann@example.com" not in told and json.loads(told)["lines"][0]["text"] == line.text and json.loads(told)["seen"] == all_lines(kite)
    sent = []
    monkeypatch.setenv("FI_API_KEY", "x")
    monkeypatch.setenv("FI_SECRET_KEY", "x")
    monkeypatch.setattr(cloud, "_rest", {"until": 0.0, "why": ""})
    monkeypatch.setattr(cloud, "_post", lambda address, body, keys, limit: sent.append(body) or cloud.httpx.Response(200, json={"result": [{"evaluations": [{"output": 1.0, "reason": "It says so."}]}]}))
    cloud.ask("groundedness", input="I am ann@example.com", output="A file may have 200 MB.", context=all_lines(kite))
    assert sent[0]["inputs"]["context"] == all_lines(kite) and sent[0]["inputs"]["input"] == "I am [email]"


def test_a_short_value_that_a_person_gave_too_gets_the_same_word_on_the_page(kite):
    """python3 has seven letters, so it is not looked for wherever it stands. On the line where the rule finds it, it is."""
    typed, line = 'I ran SECRET_KEY=python3 and it failed.', next(str(s) for s in kite.statements() if "python3" in s.text)
    m = mask.Mask([line, typed])
    assert m.hide(typed) == "I ran SECRET_KEY=[key] and it failed." and "SECRET_KEY=[key] -c" in m.hide(line)
    assert "SECRET_KEY=python3 -c" in mask.hide(line)


def answered(kite: pages.Pages, question: str, answer: str) -> list[str]:
    """Asks a model, which answers with these words, and returns what it was sent."""
    seen: list[str] = []

    def reply(messages, info):
        seen.extend(str(part.content) for m in messages for part in m.parts if hasattr(part, "content"))
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"answer": answer})])

    agent = Agent(mask.MaskedModel(FunctionModel(reply)), output_type=facts.ToolOutput(Said, name="said"))
    assert asyncio.run(agent.run(f"<question>\n{question}\n</question>\n\n{all_lines(kite)}")).output.answer
    return seen


class Said(facts.BaseModel):
    answer: str


def test_an_answer_made_of_the_lines_of_a_page_is_read_as_they_are(kite):
    """The second model, the evaluation and the trace get it beside those lines."""
    answer = "The size of a file may be 209715200."
    assert mask.hide(answer) == "The size of a file may be [number]."
    seen = answered(kite, "I am ann@example.com. How large may a file be?", answer)
    assert "209715200" in seen[0] and "ann@example.com" not in seen[0]
    assert mask.hide(f"They were told: {answer}") == f"They were told: {answer}" and json.loads(tracing.text({"answer": answer}))["answer"] == answer
    assert mask.hide("Mine is 209715200.") == "Mine is [number]."


@pytest.mark.parametrize("answer", ["The size may be 209715200 in your order 77120934.", "Write to ann@example.com, a file may have 200 MB."])
def test_an_answer_that_repeats_what_a_person_gave_stays_masked(kite, answer):
    answered(kite, "My order number is 77120934 and I am ann@example.com. How large may a file be?", answer)
    assert not any(value in mask.hide(answer) for value in ("77120934", "ann@example.com"))


def test_the_answer_to_somebody_who_gave_the_figure_themselves_stays_masked(kite):
    answer = "Yes, it is 209715200."
    answered(kite, "Is it 209715200?", answer)
    assert mask.hide(answer) == "Yes, it is [number]."


@pytest.mark.parametrize("value", ["209715200", "help@kite.example", "48213377"])
def test_a_value_alone_in_a_field_of_the_model_opens_no_door_for_the_words_of_a_person(kite, value):
    """A model may search the pages for a bare figure. Anybody's order number could be the same."""
    answered(kite, "How large may a file be?", value)
    assert not mask.WRITTEN and value not in mask.hide(f"My order number is {value}, so please look at it.")


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("My phone is 482 133 7700.", "Call 482-133-7700 on weekdays, or 209715200."),  # the page has it in another spelling
        ("My phone is +1 482 133 7700.", "You can call 482-133-7700 on weekdays."),
        ("My order number is 48213. How large may a file be?", "48213 is on its way, and a file may have 209715200."),  # no rule finds 48213 in the answer alone
    ],
)
def test_an_answer_with_a_given_value_in_another_form_is_no_answer_made_of_page_lines(kite, monkeypatch, question, answer):
    monkeypatch.setitem(pages.READ, "another page", "Call 482-133-7700 on weekdays.\n")
    answered(kite, question, answer)
    assert not mask.WRITTEN
    answered(kite, "How large may a file be?", answer)
    assert mask.WRITTEN
