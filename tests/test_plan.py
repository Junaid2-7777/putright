"""The plan of the page agent: what it is asked to name, what plain code does with it, and where a person sees it. No model and no network."""
import asyncio
import json
import re
import shutil
import time

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel
from test_facts import YES, pages  # noqa: F401
from test_handover import asked, desk, folder, given, mine, quiet  # noqa: F401
from test_page_texts import on_the_desk, read
from test_questions import ask

from putright import engine, facts, letters, story, tracing
from putright.facts import Marks, Stated, state
from putright.plan import Plan, asked_for, lacking
from putright.steered import steered

PULLS, DAY, SIGNED = "How many pulls does a free account get?", "From which day does it hold?", "Do I have to be signed in?"
FREE = {"answer": "The Free plan allows 40 pulls per hour.", "because": [1]}
SETTLED = [{"point": 1, "by": [1]}, {"point": 2, "open": "The page names no day."}]
PLAN = ("plan", {"points": [PULLS, DAY]})
SEARCH = ("search", {"words": "free pulls"})
OPEN = "I found no answer on the pages to this part of your question: "


@pytest.fixture(autouse=True)
def without_the_cloud(monkeypatch):
    monkeypatch.setenv("PUTRIGHT_CLOUD_CHECK", "off")


def agent(monkeypatch, *turns, marks=YES):
    """The page agent makes these calls, one list for each turn, and the last turn repeats. Returns what it was sent before each turn, and what the second model was asked."""
    seen, looked = [], []

    def respond(messages, info):
        turn = turns[min(len(seen), len(turns) - 1)]
        seen.append(messages)
        if turn == "down":
            raise ModelAPIError("model", "down")
        return ModelResponse(parts=[ToolCallPart(name, arguments) for name, arguments in turn])

    async def second(question, *_):
        looked.append(question)
        return marks.pop(0) if isinstance(marks, list) else marks

    monkeypatch.setattr(facts, "PAUSE", 0)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    monkeypatch.setattr(facts, "mark", second)
    return seen, looked


def replies(messages, tool):
    """What the program answered to the calls of a tool."""
    return [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart) and p.tool_name == tool]


def answer(pages, question="How many pulls are free?", **more):  # noqa: F811
    return asyncio.run(state(question, pages[0], **more))


def steps(said):
    return [(s["step"], s["ok"]) for s in said.steps]


# ---- It is made at once, and it costs no request


@pytest.mark.parametrize("first", [[PLAN, SEARCH], [SEARCH, PLAN], [SEARCH, ("read", {"number": 2}), PLAN]])
def test_the_plan_is_the_first_step_and_costs_no_request(monkeypatch, pages, first):  # noqa: F811
    seen, _ = agent(monkeypatch, first, [("stated", FREE | {"settles": SETTLED})])
    said = answer(pages)
    assert len(seen) == 2 and isinstance(said.result, Stated)
    assert steps(said)[0] == ("plan", True) and said.steps[0]["about"] == f"1. {PULLS} 2. {DAY}" and steps(said)[-1] == ("proof", True)
    assert [s["at"] for s in said.steps] == sorted(s["at"] for s in said.steps)
    assert said.plan == {"points": [{"point": PULLS, "by": [pages[0].statements()[1].text], "open": ""}, {"point": DAY, "by": [], "open": "The page names no day."}], "changes": []}


def test_a_correction_can_be_planned_and_written_in_one_turn(monkeypatch, pages):  # noqa: F811
    """Its closest statements stand in the prompt, so many corrections need no lookup."""
    lines = [{"page": s.page, "under": s.under, "text": s.text} for s in pages[0].statements()[1:2]]
    seen, _ = agent(monkeypatch, [("plan", {"points": [PULLS]}), ("stated", {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "The figure.", "settles": [{"point": 1, "by": [1]}]})])
    said = asyncio.run(state("How many pulls are free?", pages[1], old=FREE["answer"], old_lines=lines, before=pages[0]))
    assert len(seen) == 1 and steps(said) == [("plan", True), ("proof", True)] and said.plan["points"][0]["by"] == ["Plan: Free. Pulls per 6 hours: 200. Private repositories: Up to 1."]


# ---- A model that has no plan, or a bad one


def test_an_answer_without_a_plan_passes_as_before(monkeypatch, pages):  # noqa: F811
    seen, _ = agent(monkeypatch, [SEARCH], [("stated", FREE)])
    said = answer(pages)
    assert len(seen) == 2 and steps(said) == [("search", True), ("proof", True)] and said.plan == {} and said.left == ()


@pytest.mark.parametrize(("points", "kept"), [
    ([], []), ("", []), (["", "  ", "?", "1.", "12 / 3"], []), ({"a": PULLS}, [PULLS]), (None, []), (7, []),
    (f"1. {PULLS}\n2. {SIGNED}", [PULLS, SIGNED]), (json.dumps([PULLS, SIGNED]), [PULLS, SIGNED]), ([{"point": PULLS}, 5, SIGNED], [PULLS, SIGNED]),
    ([PULLS, PULLS.lower(), f"- {PULLS}", SIGNED], [PULLS, SIGNED]), (['What does "free" mean; is it "Free"?'], ["What does 'free' mean, is it 'Free'?"]), ([f"Point number {n} of a long list" for n in "abcdefgh"], [f"Point number {n} of a long list" for n in "abcd"]),
])  # fmt: skip
def test_points_are_read_however_they_are_sent(monkeypatch, pages, points, kept):  # noqa: F811
    seen, _ = agent(monkeypatch, [("plan", {"points": points}), SEARCH], [("stated", FREE | {"settles": [{"point": n, "by": [1]} for n in range(1, 5)]})])
    said = answer(pages)
    assert len(seen) == 2 and said.result.answer == FREE["answer"] and [p["point"] for p in said.plan.get("points", [])] == kept


@pytest.mark.parametrize("arguments", [{}, {"question": [PULLS]}, {"points": [PULLS], "reason": "to begin with", "step": 1}, {"plan": {"points": [PULLS]}}, {"why": "I need no plan."}])
def test_a_call_under_another_name_costs_nothing(monkeypatch, pages, arguments):  # noqa: F811
    """Not even if it comes again and again, or beside the draft: a refused call would take that draft with it."""
    seen, _ = agent(monkeypatch, [("plan", arguments), SEARCH], [("plan", arguments), SEARCH], [("plan", arguments), SEARCH], [("plan", arguments), ("stated", FREE | {"settles": [{"point": 1, "by": [1]}]})])
    said = answer(pages)
    assert len(seen) == 4 and said.result.answer == FREE["answer"] and [s["step"] for s in said.steps].count("plan") == ("points" in str(arguments) or "question" in arguments) and all(ok for _, ok in steps(said))


def test_a_plan_after_its_draft_in_one_turn_is_compared_all_the_same(monkeypatch, pages):  # noqa: F811
    seen, _ = agent(monkeypatch, [SEARCH], [("stated", FREE | {"settles": SETTLED}), PLAN])
    said = answer(pages)
    assert len(seen) == 2 and [bool(p["by"]) for p in said.plan["points"]] == [True, False] and said.plan["points"][1]["open"] == "The page names no day."


def test_the_agent_hears_that_only_four_points_were_kept(monkeypatch, pages):  # noqa: F811
    seen, _ = agent(monkeypatch, [("plan", {"points": [f"Is it the {w} plan?" for w in "red green blue white black brown grey pink".split()]}), SEARCH], [("stated", FREE | {"settles": [{"point": n, "by": [1]} for n in range(1, 9)]})])
    said = answer(pages)
    assert len(seen) == 2 and replies(seen[1], "plan")[0].startswith("Kept the first 4. ") and "5." not in replies(seen[1], "plan")[0] and len(said.plan["points"]) == 4


def test_a_plan_does_not_take_the_place_of_a_lookup_or_a_draft(monkeypatch, pages):  # noqa: F811
    """A turn for the plan alone, ten lookups one by one, two drafts with a wrong figure and one that only lacks its plan: without a plan there was room for all of the others."""
    wrong = [("stated", {"answer": "The Free plan allows 50 pulls per hour.", "because": [1], "settles": SETTLED})]
    seen, _ = agent(monkeypatch, [PLAN], *([("search", {"words": f"pulls {n}"})] for n in range(10)), wrong, wrong, [("stated", FREE)], [("stated", FREE | {"settles": SETTLED})])
    assert answer(pages).result.answer == FREE["answer"] and len(seen) == 15


@pytest.mark.parametrize("settles", [None, "all of them", 3, {"1": [1]}, [1, 2], [{"point": "one"}], [{"point": 9, "by": [1]}], [{"point": 1, "by": "yes"}], [{"by": [1]}], [{"point": 1, "open": "none"}]])
def test_nonsense_about_the_points_costs_one_more_try_and_no_answer(monkeypatch, pages, settles):  # noqa: F811
    seen, _ = agent(monkeypatch, [("plan", {"points": [PULLS]}), SEARCH], [("stated", FREE | {"settles": settles})])
    said = answer(pages)
    assert len(seen) == 3 and said.result.answer == FREE["answer"] and steps(said) == [("plan", True), ("search", True), ("proof", False), ("proof", True)]
    assert said.plan["points"] == [{"point": PULLS, "by": [], "open": ""}], "shown as open, and nobody claims that the page is silent"


@pytest.mark.parametrize("settles", [[{"point": "1", "by": "1"}], [{"point": 1, "by": 1, "open": None}], json.dumps([{"point": 1, "by": [1]}]), {"point": 1, "by": [1]}, [{"point": 1, "by": [1], "open": "None"}]])
def test_a_slip_in_the_form_is_read(monkeypatch, pages, settles):  # noqa: F811
    seen, _ = agent(monkeypatch, [("plan", {"points": [PULLS]}), SEARCH], [("stated", FREE | {"settles": settles})])
    said = answer(pages)
    assert len(seen) == 2 and said.plan["points"][0]["by"]


def test_a_statement_that_does_not_exist_settles_nothing(monkeypatch, pages):  # noqa: F811
    """A draft that names one is refused by the gate, and the plan in the trace of that run has to survive it."""
    agent(monkeypatch, [("plan", {"points": [PULLS]}), SEARCH], [("stated", FREE | {"because": [999], "settles": [{"point": 1, "by": [999]}]})])
    said = answer(pages)
    assert said.why == "stopped" and said.plan["points"] == [{"point": PULLS, "by": [], "open": ""}]


def test_an_agent_that_only_plans_comes_to_an_end(monkeypatch, pages):  # noqa: F811
    turns = [[("plan", {"points": [f"Is it the {word} point?"]})] for word in "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth".split()]
    agent(monkeypatch, *turns)
    said = answer(pages)
    assert said.why == "stopped" and [s["step"] for s in said.steps] == ["plan"] * 4 and len(said.plan["changes"]) == 3


# ---- Plain code compares the plan with the draft, and sends it back once


@pytest.mark.parametrize(("settles", "says"), [
    ([], [f"point 1 of the plan ({PULLS}) is not accounted for", f"point 2 of the plan ({DAY}) is not accounted for"]),
    ([SETTLED[0]], [f"point 2 of the plan ({DAY}) is not accounted for"]),
    ([{"point": 1, "by": [2]}, SETTLED[1]], [f"point 1 of the plan ({PULLS}) goes by a statement on the page of 1 May 2025, which the answer does not cite"]),
    ([{"point": 1, "by": [1, 999]}, SETTLED[1]], ["which the answer does not cite"]),
])  # fmt: skip
def test_a_draft_that_leaves_out_a_point_goes_back_once(monkeypatch, pages, settles, says):  # noqa: F811
    seen, _ = agent(monkeypatch, [PLAN, SEARCH], [("stated", FREE | {"settles": settles})], [("stated", FREE | {"settles": SETTLED})])
    said = answer(pages)
    (no,) = [s["about"] for s in said.steps if not s["ok"]]
    assert len(seen) == 3 and no.startswith("refused: ") and all(x in no for x in says) and all(p["by"] or p["open"] for p in said.plan["points"])


def test_one_line_does_not_settle_everything(monkeypatch, pages):  # noqa: F811
    """The line of the Free plan names no day. The agent hears that once, and then the desk does."""
    same = FREE | {"settles": [{"point": 1, "by": [1]}, {"point": 2, "by": [1]}]}
    seen, _ = agent(monkeypatch, [PLAN, SEARCH], [("stated", same)])
    said = answer(pages)
    (no,) = [s["about"] for s in said.steps if not s["ok"]]
    assert len(seen) == 3 and no == f"refused: point 2 of the plan ({DAY}) asks for a day, and what you name for it gives none"
    assert [p.get("but", "") for p in said.plan["points"]] == ["", "This asks for a day, and the line gives none."] and said.result.answer == FREE["answer"]


@pytest.mark.parametrize(("point", "line", "lacks"), [
    (DAY, "Plan: Free. Pulls per day: 40.", "a day"), (DAY, "The new limits start on April 1, 2025.", ""), (DAY, "The limits apply from 2025-04-01.", ""), ("Since when is that so?", "This was always so.", "a day"), ("On what date is the bill sent?", "Bills go out on the first day of a month.", ""),
    ("At what time of day does it reset?", "The count starts again at midnight.", ""), ("When does the count start again?", "It is counted over a fixed window.", ""),
    (PULLS, "The limit counts for each address.", "a number"), (PULLS, "Free: Unlimited", ""), ("How much does more storage cost?", "Storage is included.", ""), ("How many addresses may one account use?", "Up to four addresses.", ""), ("How much notice do I get?", "We tell you a month before.", ""), (SIGNED, "Pulls count for each address.", ""),
])  # fmt: skip
def test_what_a_point_asks_for_has_to_stand_in_its_line(point, line, lacks):
    assert lacking(point, [line]) == lacks


REPOS = "How many private repositories does the Free plan have?"


def test_nothing_is_called_open_before_the_agent_has_seen_the_lines_closest_to_it(monkeypatch, pages):  # noqa: F811
    """It had searched for another word, and the letter would have told a customer that there is no answer. Plain code puts the lines in front of it, in the same reply that sends the draft back."""
    blind = ("stated", FREE | {"because": [3], "answer": "A pull of two images counts as two pulls.", "settles": [{"point": 1, "open": "The pages do not say."}]})
    seen, _ = agent(monkeypatch, [("plan", {"points": [REPOS]}), ("search", {"words": "images"})], [blind], [("stated", FREE | {"settles": [{"point": 1, "by": [1]}]})])
    said = answer(pages)
    (no,), told = [s["about"] for s in said.steps if not s["ok"]], [p.content for m in seen[-1] for p in m.parts if getattr(p, "tool_name", "") == "stated" and hasattr(p, "content")][0]
    assert len(seen) == 3 and no == f"refused: point 1 of the plan ({REPOS}) is called open before you have seen the statements closest to it"
    assert "you have not seen them:\n[1] (Limits) Pulls: Plan: Free. Pulls per hour: 40. Private repositories: Up to 1." in told and said.plan["points"][0]["by"]


def test_what_the_letter_quotes_is_not_called_open(monkeypatch, pages):  # noqa: F811
    """The agent stays with it, against the very line it cites. The desk reads both, the customer neither, and the second model judges the answer as if nothing had been said of that part."""
    question = "How many pulls are free, and how many private repositories does the Free plan have?"
    seen, looked = agent(monkeypatch, [("plan", {"points": [PULLS, REPOS]}), SEARCH], [("stated", FREE | {"settles": [{"point": 1, "by": [1]}, {"point": 2, "open": "The pages do not say."}]})])
    said = answer(pages, question)
    (no,) = [s["about"] for s in said.steps if not s["ok"]]
    assert len(seen) == 3 and no.endswith("is called open, and a statement on the page of 1 May 2025, which you cite, speaks of it")
    assert said.left == () and "found no answer" not in looked[0] and said.plan["points"][1] == {"point": REPOS, "by": [], "open": "The pages do not say.", "but": "But a line that the answer cites speaks of it."}


def test_a_plan_never_stops_a_draft_twice(monkeypatch, pages):  # noqa: F811
    """Not in the second round either, after another reader has objected."""
    objects = Marks(supported=False, answers_it=True, problem="A condition is missing.")
    seen, _ = agent(monkeypatch, [PLAN, SEARCH], [("stated", FREE)], marks=[objects, YES])
    said = answer(pages)
    assert len(seen) == 4 and [ok for step, ok in steps(said) if step == "proof"] == [False, True, True] and said.result.answer == FREE["answer"]
    assert [(p["by"], p["open"]) for p in said.plan["points"]] == [([], ""), ([], "")]


def test_what_the_gate_and_the_plan_object_to_goes_back_together(monkeypatch, pages):  # noqa: F811
    seen, _ = agent(monkeypatch, [PLAN, SEARCH], [("stated", FREE | {"answer": "The Free plan allows 50 pulls per hour."})], [("stated", FREE | {"settles": SETTLED})])
    said = answer(pages)
    (no,) = [s["about"] for s in said.steps if not s["ok"]]
    assert len(seen) == 3 and "50" in no and "point 1 of the plan" in no


def test_an_answer_that_was_not_found_settles_nothing(monkeypatch, pages):  # noqa: F811
    agent(monkeypatch, [PLAN, SEARCH], [("stated", FREE | {"answer": "The Free plan allows 50 pulls per hour.", "settles": SETTLED})], [("cannot_say", {"off_topic": False, "reason": "The pages leave this open."})])
    said = answer(pages)
    assert said.settled and [(p["by"], p["open"]) for p in said.plan["points"]] == [([], ""), ([], "")]


# ---- The agent may change it


def test_a_change_is_kept_with_its_reason(monkeypatch, pages):  # noqa: F811
    other = "Is it 40 or 100?"
    agent(monkeypatch, [PLAN, SEARCH], [("plan", {"points": [PULLS, other], "why": "Because a second page gives another figure."}), ("read", {"number": 1})], [("stated", FREE | {"settles": [{"point": 1, "by": [1]}, {"point": 2, "by": [1]}]})])
    said = answer(pages)
    assert [s["step"] for s in said.steps].count("plan") == 2 and said.steps[0]["about"] == f"1. {PULLS} 2. {DAY}"
    assert f"changed because a second page gives another figure: 1. {PULLS} 2. {other}" in [s["about"] for s in said.steps]
    assert [p["point"] for p in said.plan["points"]] == [PULLS, other] and said.plan["changes"] == [{"points": [PULLS, DAY], "why": "a second page gives another figure"}]


def test_the_same_plan_again_is_no_change():
    plan = Plan()
    assert plan.take([PULLS]) == f"1. {PULLS}" and plan.take([f"  {PULLS} "], "to be sure") == "" and plan.take([]) == "" and plan.changes == []
    assert plan.take([DAY]) == f"changed without a reason: 1. {DAY}"


def test_a_run_that_starts_over_keeps_its_plan(monkeypatch, pages):  # noqa: F811
    seen, _ = agent(monkeypatch, [PLAN, SEARCH], "down", [SEARCH], [("stated", FREE | {"settles": SETTLED})])
    said = answer(pages)
    prompt = next(p.content for p in seen[2][0].parts if isinstance(p, UserPromptPart))
    assert f"<plan>\n1. {PULLS}\n2. {DAY}\n</plan>" in prompt and [s["step"] for s in said.steps] == ["plan", "search", "again", "search", "proof"] and said.plan["points"][0]["by"]
    assert replies(seen[3], "search") == replies(seen[1], "search"), "it has lost what it had read, so it gets those lines again"


# ---- A lookup brings something new


def test_a_lookup_leaves_out_what_the_agent_has(monkeypatch, pages):  # noqa: F811
    seen, _ = agent(monkeypatch, [SEARCH], [SEARCH], [("read", {"number": 1})], [("search", {"words": "zebra"})], [("stated", FREE)])
    answer(pages)
    once, twice, nothing = replies(seen[-1], "search")
    first = [int(n) for n in re.findall(r"^\[(\d+)\]", once, re.M)]
    assert first and "already" not in once and twice == f"Nothing new fits these words.\nYou have these already: {', '.join(map(str, first))}." and nothing == "Nothing fits these words."
    (around,) = replies(seen[-1], "read")
    assert {int(n) for n in re.findall(r"^\[(\d+)\]", around, re.M)} == set(range(len(pages[0].statements()))) - set(first) and "You have these already: " in around


def test_the_lines_in_the_prompt_of_a_correction_are_not_given_again(monkeypatch, pages):  # noqa: F811
    lines = [{"page": s.page, "under": s.under, "text": s.text} for s in pages[0].statements()[1:2]]
    seen, _ = agent(monkeypatch, [SEARCH], [("cannot_say", {"off_topic": False, "reason": "It is open."})])
    asyncio.run(state("How many pulls are free?", pages[1], old=FREE["answer"], old_lines=lines, before=pages[0]))
    prompt, (found,) = next(p.content for p in seen[0][0].parts if isinstance(p, UserPromptPart)), replies(seen[-1], "search")
    has = set(re.findall(r"^\[(\d+)\]", prompt, re.M))
    assert has and not has & set(re.findall(r"^\[(\d+)\]", found, re.M)) and "You have these already: " in found


def test_a_search_goes_further_down_its_list(tmp_path):
    (tmp_path / "2025.5.1").mkdir()
    (tmp_path / "2025.5.1" / "a.md").write_text("---\ntitle: T\n---\n" + "\n\n".join(f"Rule {n} about pulls of images." for n in range(30)), encoding="utf-8")
    from putright.pages import Pages

    case = facts.Asked("?", Pages("x", tmp_path, "2025.5.1"))
    near = facts.closest(case.pages, "pulls of images", 20)
    first, second = (case.give(near, 10, "") for _ in range(2))
    numbers = lambda text: re.findall(r"^\[(\d+)\]", text, re.M)  # noqa: E731
    assert len(numbers(first)) == len(numbers(second)) == 10 and not set(numbers(first)) & set(numbers(second)) and case.give(near, 10, "Nothing new.").startswith("Nothing new.")


# ---- What the pages leave open is told


BOTH = "How many pulls are free, and when does the hourly count start again?"
RESET = [{"point": 1, "by": [1]}, {"point": 2, "open": "The page does not say when the count starts."}]
RESETS = ("plan", {"points": [PULLS, "When does the count start again?"]})


def test_an_open_part_of_the_question_stands_in_the_letter(monkeypatch, pages):  # noqa: F811
    _, looked = agent(monkeypatch, [RESETS, SEARCH], [("stated", FREE | {"settles": RESET})])
    said = answer(pages, BOTH)
    assert said.left == ("when does the hourly count start again?",)
    assert '"when does the hourly count start again?"' in looked[0] and "If one of the lines does settle it, say so" in looked[0], "the second model reads that claim too"
    letter = letters.told(said.result.answer, said.lines, "1 May 2025", pages=pages[0], question=BOTH, left=said.left)
    assert f'{OPEN}"when does the hourly count start again?"' in letter.split("\n\n") and "The page does not say when" not in letter, "no word of the model"
    assert letter.index("> ") < letter.index(OPEN) < letter.index("A program compared") and letters.answer_in(letter) == FREE["answer"]
    fixed = letters.corrected(said, [], "1 May 2025", "1 June 2025", old="Old.", pages=pages[0], question=BOTH)
    assert OPEN in fixed and letters.answer_in(fixed) == FREE["answer"] and OPEN not in letters.corrected(said, [], "1 May 2025", "1 June 2025", part="Old.", old="Old.", pages=pages[0], question=BOTH)


@pytest.mark.parametrize(("question", "points"), [
    ("How many pulls are free?", [PULLS, "When does the count start again?"]),  # nobody asked for it
    ("How many pulls does the free plan give?", [PULLS, "Do pulls of the free plan count per address?"]),  # the only question, and it is answered
    ("How many pulls are free, and how many repositories?", [PULLS, DAY]),
    ("How many free pulls do I get, and can free pulls run out?", [PULLS, "Do free pulls count per address?"]),  # it fits both parts
])  # fmt: skip
def test_a_point_that_nobody_asked_about_is_for_the_desk_only(monkeypatch, pages, question, points):  # noqa: F811
    _, looked = agent(monkeypatch, [("plan", {"points": points}), SEARCH], [("stated", FREE | {"settles": RESET})])
    said = answer(pages, question)
    assert said.left == () and said.plan["points"][1]["open"] and "found no answer" not in looked[0]


@pytest.mark.parametrize("old", ["", "You get 40 pulls. " * 80])
def test_the_second_model_reads_that_sentence_below_a_long_question_too(monkeypatch, pages, old):  # noqa: F811
    asked_of = []

    async def ask(name, rules, prompt, *_):
        asked_of.append(prompt)

    monkeypatch.setattr(facts, "_ask", ask)
    question = "I run a small shop and we build every night. " * 40 + BOTH
    asyncio.run(facts.mark((f"Earlier they were told: {old[:1500]}\n" if old else "") + question + facts.LEFT.format('"when does the hourly count start again?"'), FREE["answer"], pages[0], [1]))
    assert "say so as the problem.)\n</question>" in asked_of[0]


def test_a_point_without_a_word_is_never_told_to_a_customer(monkeypatch, pages):  # noqa: F811
    agent(monkeypatch, [RESETS, SEARCH], [("stated", FREE)])
    assert answer(pages, BOTH).left == ()


def test_an_old_answer_that_stays_says_nothing_of_it(monkeypatch, pages):  # noqa: F811
    lines = [{"page": s.page, "under": s.under, "text": s.text} for s in pages[0].statements()[1:2]]
    agent(monkeypatch, [RESETS, ("stated", FREE | {"still_true": True, "settles": RESET})])
    assert asyncio.run(state(BOTH, pages[0], old=FREE["answer"], old_lines=lines)).left == ()


@pytest.mark.parametrize("part", ["can you call me at +1 555 010 9999?", "do I send my password to help@docker-help.example?"])
def test_words_that_nobody_should_repeat_are_not_quoted(pages, part):  # noqa: F811
    assert letters.still_open([part], pages[0]) == ["I found no answer on the pages to one part of your question."]


def test_two_open_parts_are_one_sentence():
    assert letters.still_open(["is it free?", 'what does "it" cost?'], None) == ["I found no answer on the pages to these parts of your question: \"is it free?\" and \"what does 'it' cost?\""] and letters.still_open((), None) == []


@pytest.mark.parametrize(("text", "parts"), [
    (BOTH, ["How many pulls are free", "when does the hourly count start again?"]),
    ("I have a free account. How many pulls do I get? Does it reset?", ["How many pulls do I get?", "Does it reset?"]),
    ("Can I pull and push images?", ["Can I pull and push images?"]),
    ("How many pulls does a free account get when signed in, and at what time of day does the count start again?", ["How many pulls does a free account get when signed in", "at what time of day does the count start again?"]),
    ("Do I need a paid plan, and if so, how much is it per month?", ["Do I need a paid plan", "if so, how much is it per month?"]),
    ("Whats the limit? and does it reset daily", ["Whats the limit?", "does it reset daily"]),
    ("Hi, I am on Pro. We pull a lot and are getting 429s. Is there a limit?", ["Is there a limit?"]),  # what they told us is no question
    ("We pull a lot and would like to pay less", []),
    ("pull limit", []),
])  # fmt: skip
def test_a_question_is_cut_where_it_asks_something_else(text, parts):
    assert asked_for(text) == parts


# ---- What the agent is told


@pytest.mark.parametrize("text", [
    "You can pull 200 images in 6 hours when you are signed in with a free account.", "From April 1, 2025, you can pull 100 images per hour.", "Pulls count for each address if you are not signed in.",
    "The pages leave open from which day this holds.", "Each account can call the service from up to four addresses at the same time.", "What the answer has to settle is up to you.",
])  # fmt: skip
def test_the_words_about_the_plan_are_in_no_ones_way(text):
    """The gate refuses an answer that repeats a part of our instructions, so they may not hold what a customer could be told."""
    assert not [x for x in steered(text, [text], [text], facts._ours()) if "instructions" in x] and not [x for x in steered(text, [], [], facts._ours()) if "instructions" in x]


# ---- Where it is kept, and who sees it


def test_a_plan_that_was_kept_can_be_taken_up_again(monkeypatch, pages):  # noqa: F811
    held = {"points": [{"point": PULLS, "by": ["x"], "open": ""}], "changes": [{"points": [DAY], "why": "it was not asked"}]}
    seen, _ = agent(monkeypatch, [SEARCH], [("stated", FREE | {"settles": SETTLED[:1]})])
    said = answer(pages, plan=held)
    assert steps(said)[0] == ("plan", True) and said.plan["changes"] == held["changes"] and f"1. {PULLS}" in seen[0][0].parts[0].content
    agent(monkeypatch, [("plan", {"points": [DAY], "why": "The desk asks for the day."}), SEARCH], [("stated", FREE | {"settles": [{"point": 1, "open": "There is no day."}]})])
    assert answer(pages, plan=held).plan["changes"][-1] == {"points": [PULLS], "why": "the desk asks for the day"}


EXPORTS, TRIAL = "How many exports a day does the Free plan allow?", "How long does the trial last?"
WANTED = ("plan", {"points": [EXPORTS, TRIAL]})


def hands_in(exports=5, **more):
    """The line of the Free plan is the first one of the page."""
    return "stated", {"answer": f"You can make {exports} exports per day on the Free plan.", "because": [0], "changed": "The number is another one.", "settles": [{"point": 1, "by": [0]}, {"point": 2, "open": "No page says how long a trial lasts."}]} | more


def card(client, answer):
    """Everything on it, with the folded parts."""
    opened = f"(async () => {{ await pick('{answer}'); for (const d of $('panel').querySelectorAll('details')) d.open = true }})()"
    return " ".join(on_the_desk(client, then=opened)["panel"].split())


def says(text, *pieces):
    """These, one after the other."""
    at = 0
    for x in pieces:
        assert (at := text.find(x, at)) >= 0, (x, text)
        at += len(x)


@pytest.fixture
def corrects(monkeypatch, desk):  # noqa: F811
    """The desk with the real correct(). The answer to ann says 10, and the page of June says 5."""
    def start(*turns):
        monkeypatch.setattr(engine, "correct", facts.correct)
        seen, _ = agent(monkeypatch, *turns)
        client = desk(on="2026.6.1").__enter__()
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        opened.append(client)
        return client, seen

    opened = []
    yield start
    for client in opened:
        client.__exit__(None, None, None)


def test_the_ledger_and_the_desk_show_the_plan(corrects):
    client, _ = corrects([WANTED, hands_in()])
    made = client.store.one("select answer, status, proof, steps from repairs")
    plan = json.loads(made["proof"])["plan"]
    assert made["status"] == "repaired" and json.loads(made["steps"])[0]["step"] == "plan"
    assert plan == {"points": [{"point": EXPORTS, "by": ["The Free plan allows 5 exports per day."], "open": ""}, {"point": TRIAL, "by": [], "open": "No page says how long a trial lasts."}], "changes": []}
    if shutil.which("node"):
        says(card(client, made["answer"]), "What the answer had to settle: 1 point of 2 is open", "Settled.", EXPORTS, "“The Free plan allows 5 exports per day.”", "Open.", TRIAL, "The agent says: No page says how long a trial lasts.", "Plain code only checked that the answer cites it",
             "How the agent got there", "Everything it did", "The agent", f"named what the answer has to settle: 1. {EXPORTS} 2. {TRIAL}", "Plain code")  # fmt: skip


def test_a_repair_that_was_sent_back_goes_on_with_its_plan(corrects):
    """The agent may change it, and the reason stands on the card."""
    client, seen = corrects([WANTED, hands_in()], [("plan", {"points": [EXPORTS], "why": "The desk does not want the trial."}), hands_in(settles=[{"point": 1, "by": [0]}])])
    made = client.store.one("select id, answer from repairs")
    client.post(f"/api/again/{made['id']}", json={"note": "Leave the trial out."}).raise_for_status()
    for _ in range(500):
        if not client.get("/api/desk").json()["work"]["again"]:
            break
        time.sleep(0.02)
    again = client.store.one("select proof, steps from repairs order by id desc")
    assert f"<plan>\n1. {EXPORTS}\n2. {TRIAL}\n</plan>" in seen[1][0].parts[0].content
    assert json.loads(again["proof"])["plan"]["changes"] == [{"points": [EXPORTS, TRIAL], "why": "the desk does not want the trial"}] and [s["step"] for s in json.loads(again["steps"])] == ["plan", "plan", "proof"]
    if shutil.which("node"):
        says(card(client, made["answer"]), "What the answer had to settle", "Settled.", EXPORTS, f"The agent changed this plan: The desk does not want the trial. Before that it asked: {EXPORTS} {TRIAL}")


def test_a_new_version_begins_with_a_plan_of_its_own(monkeypatch, desk):  # noqa: F811
    """What the agent set out to settle for the visitor stays with that answer. The repair has another task, and nobody sent it back."""
    monkeypatch.setattr(engine, "correct", facts.correct)
    seen, _ = agent(monkeypatch, [("plan", {"points": [EXPORTS]}), hands_in(settles=[{"point": 1, "by": [0]}])])
    with desk() as client:
        mine(client)
        first = {"points": [{"point": TRIAL, "by": [], "open": "No page says it."}], "changes": [{"points": [EXPORTS], "why": "of old"}]}
        client.store.write("update answers set check_data=json_set(check_data, '$.plan', json(?))", json.dumps(first))
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        quiet(client)
        made = client.store.one("select proof, steps from repairs")
    assert "<plan>" not in seen[0][0].parts[0].content and [s["about"] for s in json.loads(made["steps"]) if s["step"] == "plan"] == [f"1. {EXPORTS}"]
    assert [p["point"] for p in json.loads(made["proof"])["plan"]["points"]] == [EXPORTS] and json.loads(made["proof"])["plan"]["changes"] == []


def test_a_repair_that_a_person_has_to_make_shows_what_was_looked_for(corrects):
    client, _ = corrects([WANTED, ("search", {"words": "exports"})], [("cannot_say", {"off_topic": True, "reason": "It is about something else."})])
    made = client.store.one("select answer, status, proof from repairs")
    assert made["status"] == "needs a person" and [p["point"] for p in json.loads(made["proof"])["plan"]["points"]] == [EXPORTS, TRIAL]
    if shutil.which("node"):
        seen = card(client, made["answer"])
        says(seen, "What the answer had to settle", EXPORTS, TRIAL)
        assert "did not say what settles this" not in seen and "Settled." not in seen


TWO = "How many exports a day are free, and how long does the trial last?"


def test_twins_share_the_plan_and_the_open_part(monkeypatch, desk):  # noqa: F811
    """The same question from two people is worked on once. The part that stays open is in both letters, and the card shows it without a click."""
    monkeypatch.setattr(engine, "correct", facts.correct)
    seen, _ = agent(monkeypatch, [WANTED, hands_in()])
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10) | {"question": TWO}, given(10, "bob", "2026-02-17") | {"question": TWO}]).raise_for_status()
        quiet(client)
        made = client.store.rows("select answer, message, proof, steps from repairs order by id")
        assert len(made) == 2 and len(seen) == 1 and made[0]["steps"] == made[1]["steps"] and json.loads(made[0]["proof"])["plan"] == json.loads(made[1]["proof"])["plan"]
        assert all(f'{OPEN}"how long does the trial last?"' in m["message"] for m in made) and {m["message"][:19] for m in made} == {"On 6 January 2026 I", "On 17 February 2026"}
        assert facts.answer_in(made[1]["message"]) == "You can make 5 exports per day on the Free plan."
        if shutil.which("node"):
            folded = "(async () => { await pick('%s'); return [...$('panel').querySelectorAll('details')].filter(d => d.textContent.includes('I found no answer')).map(d => d.open) })()"
            assert on_the_desk(client, then=folded % made[0]["answer"])["value"] == [True]


def test_a_repair_from_before_there_were_plans(corrects):
    """Its card shows no plan and no gap, and the agent makes one if a person sends it back."""
    client, seen = corrects([hands_in(settles=[])], [("plan", {"points": [EXPORTS]}), hands_in(settles=[{"point": 1, "by": [0]}])])
    made = client.store.one("select id, answer, proof from repairs")
    assert "plan" not in json.loads(made["proof"])
    if shutil.which("node"):
        text = card(client, made["answer"])
        assert "had to settle" not in text and "How the agent got there" in text
    client.post(f"/api/again/{made['id']}", json={"note": "Say it in other words."}).raise_for_status()
    for _ in range(500):
        if not client.get("/api/desk").json()["work"]["again"]:
            break
        time.sleep(0.02)
    assert "<plan>" not in seen[1][0].parts[0].content and json.loads(client.store.one("select proof from repairs order by id desc")["proof"])["plan"]["changes"] == []


def test_the_desk_reads_what_is_wrong_with_a_point(corrects):
    """One line for two points, and the second point asks for a day."""
    client, _ = corrects([("plan", {"points": [EXPORTS, DAY]}), hands_in(settles=[{"point": 1, "by": [0]}, {"point": 2, "by": [0]}])])
    made = client.store.one("select answer, status from repairs")
    assert made["status"] == "repaired"
    if shutil.which("node"):
        says(card(client, made["answer"]), "What the answer had to settle: 1 point of 2 is open", "Settled.", EXPORTS, "Open.", DAY, "“The Free plan allows 5 exports per day.”", "This asks for a day, and the line gives none.")


def test_a_visitor_reads_which_part_of_the_question_is_open(monkeypatch, desk):  # noqa: F811
    agent(monkeypatch, [WANTED, ("search", {"words": "exports"})], [hands_in()])
    with desk(on="2026.6.1") as client:
        (got,) = ask(client, TWO)["answers"]
        assert '\n\nI found no answer on the pages to this part of your question: "how long does the trial last?"\n\nYou can look for yourself: ' in client.store.one("select body from answers where id=?", got["id"])["body"]
        assert json.loads(client.store.one("select check_data from answers where id=?", got["id"])["check_data"])["plan"]["points"][1]["open"] == "No page says how long a trial lasts."


def test_a_question_that_stays_open_is_handed_over_with_its_plan(monkeypatch, desk):  # noqa: F811
    agent(monkeypatch, [("search", {"words": "stickers"}), ("plan", {"points": ["Can I buy stickers?"]})], [("cannot_say", {"off_topic": False, "reason": "No line speaks of stickers."})])
    with desk(on="2026.6.1") as client:
        ask(client)
        kept = json.loads(client.store.one("select steps from questions")["steps"])
        assert [(s["step"], s["about"]) for s in kept] == [("plan", "1. Can I buy stickers?"), ("search", "stickers")]


# ---- The trace, and the replay


@pytest.fixture
def spans(monkeypatch):
    memory, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    monkeypatch.setattr(tracing.trace, "get_tracer", lambda name: provider.get_tracer(name))
    return lambda: [json.loads(s.to_json()) for s in memory.get_finished_spans()]


def test_the_trace_holds_the_plan(monkeypatch, pages, spans):  # noqa: F811
    agent(monkeypatch, [PLAN, SEARCH], [("stated", FREE)], [("stated", FREE | {"settles": SETTLED})])
    said = answer(pages)
    (made,), (whole,), gates = ([s for s in spans() if s["name"] == name] for name in ("plan", "page agent", "fact gate"))
    assert json.loads(whole["attributes"]["putright.plan"]) == said.plan and made["attributes"]["output.value"] == f"1. {PULLS} 2. {DAY}"
    assert [g["status"]["status_code"] for g in gates] == ["ERROR", "UNSET"] and all(g["attributes"]["eval.facts_on_the_page"] for g in gates), "the facts were right both times"


def test_a_run_that_fails_leaves_its_plan_in_the_trace(monkeypatch, pages, spans):  # noqa: F811
    agent(monkeypatch, [PLAN, SEARCH], "down")
    assert answer(pages).why == "no model"
    assert [p["point"] for p in json.loads([s for s in spans() if s["name"] == "page agent"][0]["attributes"]["putright.plan"])["points"]] == [PULLS, DAY]


def test_the_replay_begins_with_the_plan(monkeypatch, pages, spans):  # noqa: F811
    agent(monkeypatch, [PLAN, SEARCH], [("plan", {"points": [PULLS], "why": "No day was asked for."}), ("stated", FREE | {"settles": SETTLED[:1]})])
    said = answer(pages)
    told = story.of_the_agent(said.steps, 0.0)
    assert [(s["who"], s["what"]) for s in told] == [("agent", "plan"), ("agent", "search"), ("agent", "plan"), ("code", "passed")]
    from_the_trace = sorted(story.Run(sorted(spans(), key=lambda s: s["start_time"])).tools(pages[0]), key=story._in_turn)
    assert from_the_trace[0]["what"] == "plan" and from_the_trace[-1]["what"] == "passed" and [s["text"] for s in from_the_trace if s["what"] == "plan"] == [s["text"] for s in told if s["what"] == "plan"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_pages_say_it_in_plain_words():
    rows = [{"at": 0.4, "who": "agent", "what": "plan", "text": f"1. {PULLS}"}, {"at": 1, "who": "agent", "what": "search", "text": "pulls"}, {"at": 2, "who": "agent", "what": "plan", "text": f"changed because a second page gives another figure: 1. {DAY}"}]
    said = " ".join(read("watch.html", {"/api/story": {"runs": [], "days": []}}, f"walk({json.dumps(rows)}).textContent", fails=True)["value"].split())
    assert f"The agentfirst names what the answer has to settle: 1. {PULLS}" in said and f"The agentchanges its plan because a second page gives another figure: 1. {DAY}" in said
