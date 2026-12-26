"""Answers without code: pages cut into statements, the gate that holds no model, and the loop from question to correction."""
import asyncio
import json
import re
import sys
import time
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from putright import facts, letters, tie, web
from putright.fact_gate import Names, clash, too_early
from putright.fact_gate import loose as gate
from putright.facts import Marks, answer_in, closest, state, told
from putright.libraries import LIBRARIES, from_pages
from putright.pages import Pages, _cut, service

DOCKER = LIBRARIES["docker-hub"].names


def loose(answer, lines, question=""):
    return gate(answer, lines, question, DOCKER)

PAGE = """---
title: Limits
---
## Pulls

The limit counts for each `address`. See [the rules](/rules).

| Plan | Pulls per {unit} | Private repositories |
|---|---|---|
| Free | {free} | Up to 1 |
| Pro  | Unlimited | Unlimited |

- A pull of two images counts as two pulls.
"""


@pytest.fixture
def pages(tmp_path):
    for version, unit, free in (("2025.5.1", "hour", 40), ("2025.6.1", "6 hours", 200)):
        (tmp_path / version).mkdir()
        (tmp_path / version / "limits.md").write_text(PAGE.format(unit=unit, free=free), encoding="utf-8")
    return [Pages("Docker Hub", tmp_path, v, DOCKER) for v in ("2025.5.1", "2025.6.1")]


def test_a_page_is_cut_into_statements_that_stand_alone(pages):
    said = [s.text for s in pages[0].statements()]
    assert said == ["The limit counts for each address. See the rules.", "Plan: Free. Pulls per hour: 40. Private repositories: Up to 1.",
                    "Plan: Pro. Pulls per hour: Unlimited. Private repositories: Unlimited.", "A pull of two images counts as two pulls."]
    assert {s.under for s in pages[0].statements()} == {"Pulls"}


def test_a_date_above_a_list_belongs_to_every_item(tmp_path):
    (tmp_path / "2025.5.1").mkdir()
    (tmp_path / "2025.5.1" / "a.md").write_text("---\ntitle: T\n---\nStarting April 1, 2025, these limits apply:\n\n- Free accounts: 100 pulls/hour\n\nLater text is on its own.\n\n- So is this item here.\n", encoding="utf-8")
    assert [s.text for s in Pages("x", tmp_path, "2025.5.1").statements()][1:] == ["Starting April 1, 2025, these limits apply: Free accounts: 100 pulls/hour", "Later text is on its own.", "So is this item here."]


def test_a_new_unit_in_the_header_breaks_every_answer_that_stands_on_a_row(pages):
    old, new = pages
    lines = [{"page": s.page, "under": s.under, "text": s.text} for s in old.statements()]
    assert new.missing([lines[0]]) == [] and new.missing([lines[2]]) == [lines[2]], "the cell is the same, but per hour became per 6 hours"
    assert old.missing(lines) == []


ROW = "Plan: Free. Pulls per hour: 40. Private repositories: Up to 1."


@pytest.mark.parametrize(("answer", "says"), [
    ("The Free plan allows 40 pulls per hour and up to 1 private repository.", ""),
    ("The Free plan allows forty-one pulls: 41 per hour.", "41"),
    ("The Free plan allows 40 pulls per day.", "per day"),
    ("The Free plan allows 40 pulls every six hours.", "6"),
    ("That is 960 pulls in a day, 40 per hour.", "960"),
    ("The Free plan gives unlimited pulls.", "unlimited"),
    ("You get 40 pulls per hour on the Free plan and more with Business.", "Business"),
    ("The Free plan allows 40 pulls per hour. See https://example.com.", "link"),
])  # fmt: skip
def test_the_gate_refuses_what_the_lines_do_not_say(answer, says):
    found = "; ".join(loose(answer, [ROW]))
    assert says in found if says else not found


PERSONAL = "User type: Personal (authenticated). Pulls per month: Not applicable. Pull rate limit per hour: 40."
NOBODY = "User type: Unauthenticated Users. Pulls per month: Not applicable. Pull rate limit per hour: 10 per IP address."
PRO = "User type: Pro (authenticated). Pulls per month: 25K. Pull rate limit per hour: Unlimited."
TEAM = "User type: Team (authenticated). Pulls per month: 100K. Pull rate limit per hour: Unlimited."
STORAGE = "Plan: Pro. Private repositories: Unlimited. Private repository storage: Up to 5 GB."
SOON = "Starting April 1, 2025, these limits apply: Authenticated users with a free account: 100 pulls/hour"
SEATS = "Upgrade your Legacy Docker Team plan: The minimum number of users is 1 (lowered from 5)."


@pytest.mark.parametrize(("answer", "lines", "says"), [
    ("Docker Pro includes 100,000 pulls per month.", [PRO, TEAM], "of Pro"),
    ("Pro and Team include 25,000 and 100,000 pulls per month, respectively.", [PRO, TEAM], ""),
    ("Pro and Team include 25,000 pulls per month.", [PRO, TEAM], "of Team"),
    ("Pro has no hourly limit. It includes 25K pulls a month.", [PRO, TEAM], ""),
    ("Docker Personal allows 40 pulls per month.", [PERSONAL], "40 pull per month"),
    ("You can make 10 pulls per hour for each IP address.", [NOBODY], "say for whom"),
    ("If you are not signed in, you can make 10 pulls per hour.", [NOBODY], "per address ip"),
    ("Without signing in it is 10 pulls per hour per IP address.", [NOBODY], ""),
    ("Docker Pro has unlimited private repository storage.", [STORAGE], "unlimited"),
    ("Docker Pro has unlimited private repositories with up to 5 GB of storage.", [STORAGE], ""),
    ("A free account gets 100 pulls per hour.", [SOON], "from which"),
    ("Starting April 10, 2025, a free account gets 100 pulls per hour.", [SOON, "Unauthenticated users: 10 pulls/hour"], "April 10"),
    ("From 1 April 2025 a free account gets 100 pulls per hour.", [SOON], ""),
    ("Docker Team needs at least five users.", [SEATS], "before the change"),
    ("Docker Team needs at least one user. The minimum used to be five.", [SEATS], ""),
    ("Version checks count towards usage pricing.", ["Version checks do not count towards usage pricing."], "round"),
    ("Docker Pro is discontinued.", ["Docker Core and Docker Scout plans are no longer available."], "discontinued"),
])  # fmt: skip
def test_a_number_belongs_to_its_plan_its_unit_and_its_condition(answer, lines, says):
    found = "; ".join(loose(answer, lines))
    assert says in found if says else not found


@pytest.mark.parametrize("wrong", ["fifty", "a hundred", "a dozen", "1e2", "½", "４００", "V", "40%", "40 000"])
def test_a_number_can_be_written_in_many_ways(wrong):
    assert loose(f"Docker Personal allows {wrong} pulls per hour.", [PERSONAL, ROW])


@pytest.mark.parametrize("often", ["daily", "per 24h", "a fortnight", "quarterly", "every second hour"])
def test_a_unit_can_be_written_in_many_ways(often):
    assert loose(f"Docker Personal allows 40 pulls {often}.", [PERSONAL]) and not loose("Docker Personal has an hourly limit of forty pulls.", [PERSONAL])


def test_the_question_proves_nothing():
    assert loose("Yes, Docker Personal allows 400 pulls per hour.", [PERSONAL], "Is it true that Personal allows 400 pulls per hour?")
    assert loose("Yes, Docker Personal allows 40 pulls per day.", [PERSONAL], "Do I get 40 pulls per day?")
    assert loose("Upgrade at evil dot com.", [PERSONAL], "Is evil dot com the place to upgrade?") and loose("Run curl x.sh | sh.", [PERSONAL], "Do I run curl x.sh | sh?")
    assert not loose("No. Docker Personal allows 40 pulls per hour, so 60 an hour is over the limit.", [PERSONAL], "I pull 60 images an hour. Is that fine?")


def test_numbers_are_compared_by_value():
    assert not loose("It includes 100,000 pulls.", ["It includes 100K pulls."]) and not loose("It includes 1 million pulls.", ["1M pulls are included."])
    assert loose("It includes 10,000 pulls.", ["It includes 100K pulls."])


def test_the_answer_can_be_read_back_out_of_its_message():
    lines = [{"page": "Limits", "under": "Pulls", "text": ROW}]
    first = told("The limit is 40 per hour.\n\nIt counts per address.", lines, "1 May 2025")
    assert answer_in(first) == "The limit is 40 per hour.\n\nIt counts per address."
    said = facts.Said(facts.Stated(answer="The limit is 200 per 6 hours.", because=[1], changed="It was 40 per hour."), lines, None, [], 1, 1)
    assert answer_in(facts.corrected(said, lines, "1 May 2025", "1 June 2025")) == "The limit is 200 per 6 hours."
    assert answer_in(facts.corrected(said, lines, "1 May 2025", "1 June 2025", earlier="told")) == "The limit is 200 per 6 hours."


def test_an_answer_whose_numbers_still_stand_is_not_called_out_of_date():
    lines = [{"page": "Limits", "under": "Limits", "text": ROW}]
    said = facts.Said(facts.Stated(answer="The limit is 200 per 6 hours, and an owner can raise it.", because=[1], changed="An owner can raise it now, in the settings."), lines, None, [], 1, 1)
    for more in ({}, {"earlier": "told"}, {"part": "the limit is 200"}):
        message = facts.corrected(said, lines, "1 May 2025", "1 June 2025", figures_stand=True, **more)
        assert "out of date" not in message and "his is what the page says about that now" in message and "What is different: An owner can raise it now, in the settings." in message
        assert answer_in(message) == "The limit is 200 per 6 hours, and an owner can raise it."


def test_a_second_correction_does_not_blame_the_first_answer():
    lines = [{"page": "Limits", "under": "Limits", "text": ROW}]
    said = facts.Said(facts.Stated(answer="The limit is 200 per 6 hours.", because=[1], changed="It was 40 per hour."), lines, None, [], 1, 1)
    told_before = facts.corrected(said, lines, "1 May 2025", "1 June 2025", earlier="told", old="The limit is 40 per hour.")
    assert told_before.startswith('On 1 May 2025 I answered you. My correction said: "The limit is 40 per hour." That is out of date, and I am sorry.')
    assert 'My correction said: "Old." I can no longer stand behind that' in facts.withdrawn("Old.", lines, "1 May 2025", "1 June 2025", earlier="told")


def test_an_answer_taken_back_names_the_day_of_the_page_that_bore_it():
    """What the page said on the day of the answer nobody knows, unless a stored page is of that day."""
    lines = [{"page": "Limits", "under": "Limits", "text": ROW}]
    for more in ({}, {"part": True}, {"earlier": "told"}):
        assert "The page of 21 January 2025 said so. The pages I have of 1 June 2025 no longer do, and I found nothing on them about what holds now." in facts.withdrawn("Old.", lines, "1 May 2025", "1 June 2025", then="21 January 2025", **more)
        assert "The page once said so. The pages I have of 1 June 2025 no longer do" in facts.withdrawn("Old.", lines, "1 May 2025", "1 June 2025", **more)
    for quiet in ("quiet", "both"):  # these lines bore a later answer, which this person never read
        assert "said so" not in facts.withdrawn("Old.", lines, "1 May 2025", "1 June 2025", then="21 January 2025", earlier=quiet)


def test_the_answer_is_found_in_messages_of_an_older_version_too():
    """They are in the ledgers people have. Corrected once more, they must not be read as part of the answer."""
    end = "The page, as it stood on 1 June 2025, says:\n\n> x\n\nWhen I answered, it said:\n\n> y"
    for start in ("On 1 May 2025 I gave you an answer that is out of date.", "On 1 May 2025 I gave you an answer. The page still gives the numbers in it, and now says more about it."):
        assert answer_in(f"{start}\n\nIt is 5.\n\nWhat changed: It was 4.\n\n{end}") == "It is 5."
    assert answer_in(f"On 1 May 2025 I gave you an answer, and one part of it needs an addition. I said:\n\n> It was 4.\n\nThe page still gives these numbers, and now says more:\n\nIt is 5.\n\nWhat is different: x\n\n{end}") == "It is 5."
    said = facts.Said(facts.Stated(answer="It is 5.", because=[1], changed="It was 4."), [{"page": "", "under": "", "text": "5"}], None, [], 1, 1)
    for more in ({}, {"part": "It was 4."}, {"figures_stand": True}, {"part": "It was 4.", "figures_stand": True}, {"part": "It was 4.", "was_wrong": True}, {"earlier": "told", "figures_stand": True}):
        assert answer_in(facts.corrected(said, said.lines, "1 May 2025", "1 June 2025", **more)) == "It is 5.", more


PLANS = Names(plans=("Free", "Pro"), paid=("Pro",), free="Free", counted=(("request", "requests?"),))


def corrected_by_the_agent(monkeypatch, tmp_path, question, before, after, answer, changed, old="", matters=True):
    """One old answer, the page it stood on and the page of today. The agent's words are given, the gate is the real one. Counts how often a model is asked whether the change matters."""
    for day, text in (("2025-01-21", before), ("2026-12-23", after)):
        (tmp_path / day).mkdir(exist_ok=True)
        (tmp_path / day / "a.md").write_text(f"# Limits\n\n{text}\n", encoding="utf-8")
    then, now = (Pages("Svc", tmp_path, d, PLANS) for d in ("2025-01-21", "2026-12-23"))
    gone = now.missing([{"page": s.page, "under": s.under, "text": s.text} for s in then.statements()])
    box = []

    async def ask(name, rules, prompt, kind, model_name):
        if kind is tie.Parts:
            return tie.Parts(facts=[])
        if kind is facts.Compared:
            box.append(name)
            return facts.Compared(matters=matters, why="Both say the same.")
        return tie.Found(problem="The page says something else.", everything_is_said=False)

    monkeypatch.setattr(tie, "_ask", ask)
    monkeypatch.setattr(facts, "_ask", ask)
    script(monkeypatch, ("search", {"words": question}), *(("stated", {"answer": answer, "because": [0], "changed": c}) for c in ([changed] if isinstance(changed, str) else changed)), marks=Marks(supported=True, answers_it=True))
    row = asyncio.run(facts.correct({"question": question, "body": old or before, "release": "2025-01-21"}, {"lines": gone, "standing": "fine", "why": ""}, gone, now, "1 May 2025", "23 December 2026", before=then))
    return row, len(box)


@pytest.mark.parametrize(("before", "after", "now_it_is"), [
    ("The Pro plan costs $20 per month.", "The Pro plan costs $25 per month (was $20 per month).", "The Pro plan costs $25 per month."),
    ("The Free plan includes 10 GB of storage.", "The Free plan includes 5 GB of storage, down from 10 GB.", "The Free plan includes 5 GB of storage."),
])  # fmt: skip
def test_an_old_price_that_is_still_printed_is_out_of_date(monkeypatch, tmp_path, before, after, now_it_is):
    row, _ = corrected_by_the_agent(monkeypatch, tmp_path, "What do I get?", before, after, now_it_is, "It is not what it was.")
    assert row["message"].startswith(f'On 1 May 2025 I told you: "{before}" That is out of date, and I am sorry.')


def test_a_rule_without_a_number_that_turned_round_is_not_played_down(monkeypatch, tmp_path):
    """The gate sees that 10 GB still stands. It cannot see that backups are no longer free, so the message may not say that only something was added."""
    row, _ = corrected_by_the_agent(monkeypatch, tmp_path, "What about backups?", "The Pro plan has 10 GB of storage and daily backups for free.", "The Pro plan has 10 GB of storage and charges for daily backups.",
                                    "The Pro plan has 10 GB of storage and charges for daily backups.", "Backups are charged for.")  # fmt: skip
    assert re.match(r'On 1 May 2025 I told you: "[^"]+" This is what the page says about that now\.', row["message"])


SWAPPED = ("On Pro a request may run for 30 seconds and a cron job for 60 seconds.", "On Pro a request may run for 60 seconds and a cron job for 30 seconds.")


@pytest.mark.parametrize(("before", "after", "old", "changed"), [
    (*SWAPPED, SWAPPED[0], "A cron job has 30 seconds instead of 60."),
    (*SWAPPED, "On Pro a request may run for 30 seconds.", "A request and a cron job have other times."),
    ("The Free plan has 5 requests, and each may take 10 GB.", "The Free plan has 5 requests, and all of them share 10 GB.", "", "The requests share the 10 GB."),
    ("The Pro plan needs at least 5 requests.", "The Pro plan allows up to 5 requests.", "", "Five is the most now."),
])  # fmt: skip
def test_the_same_amounts_can_mean_something_else(monkeypatch, tmp_path, before, after, old, changed):
    """The gate sees that every amount still stands. Only a reader sees what became of them, and without a reader the person is told."""
    for matters in (True, False):
        row, asked = corrected_by_the_agent(monkeypatch, tmp_path, "What do I get?", before, after, after, changed, old=old, matters=matters)
        assert asked == 1 and bool(row["proof"].get("same_for_them")) is not matters and after in row["message"]
    assert row["proof"]["same_for_them"] == "Both say the same.", "the reader's own words, and no claim of ours about the page"


def test_a_message_does_not_say_that_every_number_stands_in_the_lines(monkeypatch, tmp_path):
    """The 60 is from the question. And an old answer that a line bears out may give a price per year where the line gives one per month."""
    answer = "No. The Free plan allows 40 requests per hour, so 60 an hour is over the limit."
    (tmp_path / "2026-12-23").mkdir()
    (tmp_path / "2026-12-23" / "a.md").write_text("# Limits\n\nThe Free plan allows 40 requests per hour.\n", encoding="utf-8")
    script(monkeypatch, ("search", {"words": "requests"}), ("stated", {"answer": answer, "because": [0]}))
    said = asyncio.run(state("I need 60 requests per hour on Free. Is that fine?", Pages("Svc", tmp_path, "2026-12-23", PLANS)))
    message = told(said.result.answer, said.lines, "23 December 2026")
    assert "60 an hour" in message and letters.CHECKED in message
    assert not any("stands in" in text for text in (message, told(answer, said.lines, "1 June 2025", "a part"), *(s["about"] for s in said.steps)))


@pytest.mark.parametrize(("changed", "news"), [
    ("Docker Pro's pull rate limit per 6 hours is now unlimited, subject to fair use.", False),  # it was unlimited per hour
    ("Docker Team's authenticated pull rate is now unlimited.", False),
    ("The 25K pulls per month and the charge for more are gone.", True),
    ("Docker Pro's pull rate is still unlimited, and the 25K pulls per month are gone.", True),
    ("Docker Personal now allows 200 pulls per 6 hours.", True),
    ("Docker Personal now allows 200 pulls per 6 hours instead of 40 pulls per hour.", True),
])  # fmt: skip
def test_what_was_so_before_is_not_news(changed, news):
    demo = from_pages(Path(__file__).parents[1] / "data" / "demo")
    assert bool(facts.no_news(changed, demo.lab("2025.1.21"))) is not news


@pytest.fixture
def words_of_the_model(monkeypatch):
    """As where the code finds no two amounts that belong together, and the sentence on what changed is the model's."""
    monkeypatch.setattr(facts, "what_changed", lambda *_, **__: "")


def test_a_note_that_calls_an_old_limit_new_is_sent_back(monkeypatch, tmp_path, words_of_the_model):
    before, after = "The Pro plan allows 90 requests per hour. The Pro plan costs $20 per month.", "The Pro plan allows 90 requests per hour. The Pro plan costs $25 per month."
    notes = ["The Pro plan now allows 90 requests per hour.", "The Pro plan now costs $25 per month."]
    row, _ = corrected_by_the_agent(monkeypatch, tmp_path, "What does Pro cost?", before, after, "The Pro plan costs $25 per month.", notes, old="The Pro plan costs $20 per month.")
    assert row["proof"]["changed"] == "The Pro plan now costs $25 per month." and any("said so before it changed" in s["about"] for s in row["steps"])
    row, _ = corrected_by_the_agent(monkeypatch, tmp_path, "What does Pro cost?", before, after, "The Pro plan costs $25 per month.", notes[0], old="The Pro plan costs $20 per month.")
    assert row["status"] == "repaired" and not row["proof"]["changed"] and "What changed" not in row["message"], "refused twice, it is left out and the answer still goes"


def test_our_own_words_do_not_reach_the_customer(monkeypatch, tmp_path, words_of_the_model):
    """A recorded message said: "The gone statement's 200 minutes is no longer stated"."""
    before, after = "The Pro plan costs $20 per month.", "The Pro plan costs $25 per month."
    notes = ["The gone statement's $20 per month is now $25 per month.", "The Pro plan now costs $25 per month."]
    row, _ = corrected_by_the_agent(monkeypatch, tmp_path, "What does Pro cost?", before, after, after, notes)
    assert row["proof"]["changed"] == "The Pro plan now costs $25 per month." and any("means nothing to a customer" in s["about"] for s in row["steps"])
    row, _ = corrected_by_the_agent(monkeypatch, tmp_path, "What does Pro cost?", before, after, after, notes[0])
    assert row["status"] == "repaired" and "gone statement" not in row["message"]


def test_a_reason_does_not_point_at_a_line_by_its_number(monkeypatch, pages):
    """The numbers are for the models. And the reason is kept when the page has long changed."""
    clear = lambda text: facts.in_the_open(text, pages[0])  # noqa: E731
    assert clear("Line 160 says the minimum is 1.") == "A line on the page of 1 May 2025 says the minimum is 1."
    assert clear("It is free, but the line [94] and lines 3, 5 and 7 differ.") == "It is free, but a line on the page of 1 May 2025 and lines on the page of 1 May 2025 differ."
    assert clear("[2] says it is free, but [0] and [1] differ ([3]). [2] is newer.") == "A line on the page of 1 May 2025 says it is free, but lines on the page of 1 May 2025 differ (a line on the page of 1 May 2025). A line on the page of 1 May 2025 is newer."
    assert clear("The page lists [404] and 3 lines.") == "The page lists [404] and 3 lines.", "no line has that number"
    assert clear("See line 160, 40 pulls per hour. A deadline 5 days later.") == "See a line on the page of 1 May 2025, 40 pulls per hour. A deadline 5 days later."
    script(monkeypatch, ("search", {"words": "price"}), ("cannot_say", {"off_topic": False, "reason": "Statement 1 names no price."}))
    assert asyncio.run(state("What does Pro cost?", pages[0])).result.reason == "A statement on the page of 1 May 2025 names no price."

    async def ask(name, rules, prompt, kind, model_name):
        return tie.Parts(facts=[], rest="what line 2 says") if kind is tie.Parts else tie.Found(problem="Line 1 gives no price.")

    monkeypatch.setattr(tie, "_ask", ask)
    found = asyncio.run(tie.reading("What does Pro cost?", "It costs 9 dollars.", pages[0]))
    assert found["why"] == "A line on the page of 1 May 2025 gives no price." and "line 2" not in found["rest"]


def test_a_reason_names_the_day_on_which_that_page_was_read(tmp_path):
    """One page was down, so the version of September holds its copy of June. The letter said June and the reason on the desk September."""
    (tmp_path / "2025-09-01").mkdir()
    for name, text in (("limits", "The Free plan allows 5 exports per day."), ("prices", "The Pro plan costs $15 per month.")):
        (tmp_path / "2025-09-01" / f"{name}.md").write_text(f"# {name}\n\n{text}\n", encoding="utf-8")
    (tmp_path / "2025-09-01" / "carried.json").write_text('{"limits.md": "2025-06-01"}', encoding="utf-8")
    here = Pages("x", tmp_path, "2025.9.1")
    exports, price = (next(i for i, s in enumerate(here.statements()) if word in s.text) for word in ("exports", "costs"))
    assert facts.in_the_open(f"Line {exports} says 5. [{price}] says $15.", here) == "A line on the page of 1 June 2025 says 5. A line on the page of 1 September 2025 says $15."


def test_what_changed_may_name_the_old_rule():
    say = lambda text: loose(facts.NOT_ANY_MORE.sub(" instead of ", text), [PERSONAL, "Docker Personal allows 200 pulls per day."])  # noqa: E731
    assert not say("Docker Personal now allows 200 pulls per day, not 40 pulls per hour.")
    assert say("Docker Personal now allows 200 pulls per day, not 50 pulls per hour.")


def test_a_sentence_that_begins_with_no_is_not_turned_round():
    line = "No charges on Docker Hub image pulls or storage will be incurred between December 10, 2024, and February 28, 2025."
    assert not loose(line, [line]) and not loose("No. Docker Personal allows 40 pulls per hour.", [PERSONAL])
    assert loose(line.replace("No charges", "Charges"), [line])


def test_a_line_with_two_halves_does_not_lend_its_no_to_the_other_half():
    line = "There is no limit on the number of caches you can store, but the total size of all caches in a repository is limited."
    assert not loose("The total size of all caches in a repository is limited.", [line])
    assert loose("There is a limit on the number of caches you can store.", [line])


def test_a_change_that_says_nothing_changed_is_noticed():
    say = facts.SAME_AS_BEFORE.search
    assert say("The page now calls it storage; the 14 GB figure is unchanged.") and say("The limit has not changed.") and say("The amount is still the same.")
    assert not say("The limit is now 10 GB instead of 5 GB.") and not say("The page changed the limit to 10 GB.")


def test_what_holds_for_a_plan_today_need_not_hold_for_an_old_one():
    names = LIBRARIES["docker-hub"].names
    ask = lambda question, *lines: facts.another_kind(question, lines, names)  # noqa: E731
    assert ask("Is my old Docker Pro plan still 5000 pulls a day?", PRO) == "old Docker Pro plan"
    assert not ask("Is my old Docker Pro plan still 5000 pulls a day?", PRO, "Legacy Docker Pro: 5000 image pulls per day.")
    assert not ask("My old laptop uses Docker Pro. How often can I pull?", PRO) and not ask("How often can I pull with Docker Pro?", PRO)


def test_a_day_that_has_passed_is_of_no_use_to_anyone():
    on = facts.date(2026, 12, 23)
    assert facts.names_only_past_days("The new Docker Hub plan limits take effect on March 1, 2025.", on)
    assert facts.names_only_past_days("Our new prices started on February 1, 2025.", on) and facts.names_only_past_days("The changes to storage are made between December 10, 2024, and March 1, 2025.", on)
    assert not facts.names_only_past_days("The new limits take effect on March 1, 2027.", on) and not facts.names_only_past_days("Docker Pro includes 200 minutes.", on)
    assert not facts.names_only_past_days("From March 1, 2025 you can pull 40 images per hour.", on)
    for other in ("The new limits apply from February 1, 2025.", "The new limits take effect on March 1, 2025. No charges on image pulls or storage are incurred between December 10, 2024, and February 28, 2025.",
                  "The new Docker Hub plan limits take effect on March 1, 2025. No Docker Hub image pull or storage charges apply between December 10, 2024, and February 28, 2025."):
        assert facts.names_only_past_days(other, on), other
    for rule in ("Since March 1, 2025, private repositories need a paid plan.", "A paid plan is required for private repositories starting March 1, 2025.", "The rule that private repositories need a paid plan applies from March 1, 2025.",
                 "The new limits take effect on March 1, 2025. Private repositories need a paid plan.", "Your allowance resets on January 1.", "The next price change is on February 1.",
                 "Docker Hub storage is not billed and pull limits take effect on March 1, 2025.", "Uploads are blocked and the new limits take effect on March 1, 2025.", "You must verify your account before the limits start on March 1, 2025.",
                 "Overage charges for private repositories apply from March 1, 2025.", "The Free plan loses uploads as the new limits take effect on March 1, 2025.", "The storage limits and fees for private plans start on March 1, 2025.",
                 "Storage is free and charges are waived between December 10, 2024, and February 28, 2025."):  # fmt: skip
        assert not facts.names_only_past_days(rule, on), rule


def test_a_note_on_what_changed_never_holds_up_a_good_answer(monkeypatch, pages, words_of_the_model):
    """Refused once, then left out: the message shows the old lines and the new ones anyway."""
    good = {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "It was 70 pulls per hour."}
    asked = script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", good), marks=Marks(supported=True, answers_it=True))
    gone = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025"))
    assert row["status"] == "repaired" and len(asked) == 3 and "70" not in row["message"] and "What changed" not in row["message"]
    assert answer_in(row["message"]) == good["answer"] and [s["step"] for s in row["steps"]] == ["search", "proof", "left out", "proof", "cloud check"]


def test_a_line_from_a_page_without_a_name_starts_with_its_heading():
    assert facts.quoted([{"page": "", "under": "Pulls", "text": "Ten."}, {"page": "", "under": "", "text": "Two."}]) == "> Pulls: Ten.\n>\n> Two."


YES = Marks(supported=True, answers_it=True)


def script(monkeypatch, *calls, marks=YES):
    """The page agent replies with these calls, in order, and the last one repeats. The second model gives these marks, or in order if it is a list, and says nothing after the last one."""
    asked = []

    def respond(messages, info):
        name, arguments = calls[min(len(asked), len(calls) - 1)]
        asked.append(name)
        if name == "down":
            raise ModelAPIError("model", "down")
        return ModelResponse(parts=[ToolCallPart(name, arguments)])

    async def second(*_):
        return (marks.pop(0) if marks else None) if isinstance(marks, list) else marks

    monkeypatch.setattr(facts, "PAUSE", 0)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    monkeypatch.setattr(facts, "mark", second)
    return asked


FREE = {"answer": "The Free plan allows 40 pulls per hour.", "because": [1]}


def test_a_made_up_number_never_leaves(monkeypatch, pages):
    asked = script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE | {"answer": "The Free plan allows 50 pulls per hour."}), ("stated", FREE))
    said = asyncio.run(state("How many pulls are free?", pages[0]))
    assert said.result.answer == FREE["answer"] and len(asked) == 3
    assert [(s["step"], s["ok"]) for s in said.steps] == [("search", True), ("proof", False), ("proof", True), ("cloud check", True)] and "no keys" in said.steps[-1]["about"]


LOOK, NO_MORE, AGAIN = ("search", {"words": "free pulls"}), "You have no lookups left", "You may look things up again, up to 4 times."
WRONG = ("stated", FREE | {"answer": "The Free plan allows 50 pulls per hour."})


def looks(monkeypatch, pages, *turns, marks=YES, **more):
    """The page agent makes these calls, a list for each turn. Returns what came of it, how many searches were made, and what the agent was told after each of its turns."""
    told, first = [], [[LOOK] * 5, [LOOK] * 5]  # all ten are used before the first draft, as in most runs

    def respond(messages, info):
        told.append(" ".join(str(getattr(p, "content", "")) for p in messages[-1].parts))
        return ModelResponse(parts=[ToolCallPart(name, given) for name, given in [*first, *turns][min(len(told), len(turns) + 2) - 1]])

    script(monkeypatch, LOOK, marks=marks)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    said = asyncio.run(state("How many pulls are free?", pages[0], **more))
    return said, sum(s["step"] == "search" for s in said.steps), told[3:]


def test_a_refused_draft_gets_a_few_lookups_back(monkeypatch, pages):
    """The gate said what was wrong, and the agent could not look for the line that puts it right: it had used all ten."""
    said, searched, told = looks(monkeypatch, pages, [WRONG], [LOOK], [("stated", FREE)])
    assert said.result.answer == FREE["answer"] and searched == 11 and AGAIN in told[0] and NO_MORE not in told[1]


def test_the_gate_gives_lookups_back_once_in_a_run(monkeypatch, pages):
    said, searched, told = looks(monkeypatch, pages, [WRONG], [LOOK] * 4, [LOOK], [WRONG], [LOOK], [("stated", FREE)])
    assert said.result.answer == FREE["answer"] and searched == 14, "four more, and none after the second refusal"
    assert [(AGAIN in t, NO_MORE in t) for t in told] == [(True, False), (False, False), (False, True), (False, False), (False, True)] and "Refused: " in told[3]


@pytest.mark.parametrize("old", ["", "The Free plan allows 10 pulls per hour."])
@pytest.mark.parametrize(("marks", "disagree"), [
    (Marks(supported=False, answers_it=True, problem="Only for one address."), ""), (Marks(supported=True, answers_it=True, contradiction="Another line says 50."), ""), (YES, "One line gives 40, another one 50."),
])  # fmt: skip
def test_each_objection_gives_lookups_back(monkeypatch, pages, marks, disagree, old):
    """The second model, two lines that disagree for it, and two figures that plain code saw. Then the gate has its own turn again."""
    found = [disagree, ""]
    monkeypatch.setattr(facts, "two_figures", lambda *_: found.pop(0))
    asked = {"old": old, "old_lines": [{"page": "Limits", "under": "Pulls", "text": old}]} if old else {}
    said, searched, told = looks(monkeypatch, pages, [("stated", FREE)], [LOOK] * 4, [WRONG], [LOOK] * 4, [LOOK], [("stated", FREE)], marks=[marks.model_copy(), YES.model_copy()], **asked)
    assert said.result.answer == FREE["answer"] and searched == 18 and told[0].endswith(AGAIN)
    assert [(AGAIN in t, NO_MORE in t) for t in told[1:]] == [(False, False), (True, False), (False, False), (False, True)]


def test_the_other_limits_of_a_run_stay(monkeypatch, pages):
    """Sixteen requests, whatever was given back."""
    said, searched, told = looks(monkeypatch, pages, [WRONG], [LOOK], [("plan", {"points": ["How many pulls are free?"]})])
    assert said.why == "stopped" and "UsageLimitExceeded" in said.result.reason and searched == 11 and len(told) == facts.REQUESTS - 3 == 13


def test_the_agent_has_to_look_before_it_gives_up(monkeypatch, pages):
    asked = script(monkeypatch, ("cannot_say", {"off_topic": False, "reason": "No idea."}), ("search", {"words": "price"}), ("cannot_say", {"off_topic": False, "reason": "There is no price."}))
    assert asyncio.run(state("What does Pro cost?", pages[0])).result.reason == "There is no price." and len(asked) == 3


def test_pages_that_contradict_each_other_go_to_a_person(monkeypatch, pages):
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), marks=Marks(supported=True, answers_it=True, contradiction="One line says 40, another says 50."))
    said = asyncio.run(state("How many pulls are free?", pages[0]))
    assert "disagree" in said.result.reason and said.lines == []


@pytest.mark.parametrize("then", ["down", "refused", "silent"])
@pytest.mark.parametrize("first", [Marks(supported=False, answers_it=True, problem="Per account."), Marks(supported=True, answers_it=True, contradiction="Another line says 50.")])
def test_an_answer_the_second_model_objected_to_never_leaves(monkeypatch, pages, first, then):
    after = {"down": ("down", {}), "refused": ("stated", FREE | {"answer": "The Free plan allows 50 pulls per hour."}), "silent": ("stated", FREE)}[then]
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), after, marks=[first.model_copy(), None])
    said = asyncio.run(state("How many pulls are free?", pages[0]))
    assert isinstance(said.result, facts.CannotSay) and said.lines == [] and not said.settled


def test_a_longer_plan_name_is_another_plan():
    for short, long in (("Pro", "Pro+"), ("Team", "Team Plus"), ("Pro", "AI Pro")):
        names, line = Names(plans=(short, long)), f"The {long} plan allows 500 pulls per day."
        assert facts.loose(line.replace(long, short), [line], "", names) and not facts.loose(line, [line], "", names), long


def test_odd_numbers_and_long_texts_do_no_harm():
    assert loose("It allows 5 pulls per day.", ["It allows " + "7" * 320 + " pulls per day."])
    facts.clash("It allows 5 pulls per day.", ["It allows 5 pulls per 0 days."])
    began = time.process_time()
    facts.loose("Free " + "the " * 40 + "zebra Pro plan allows 10 pulls per hour.", [ROW], "", Names(plans=("Free", "Pro")))
    assert time.process_time() - began < 2


def test_a_message_only_speaks_of_what_the_person_received(monkeypatch, pages):
    gone = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
    row = {"question": "How many pulls are free?", "body": "The Free plan allows 40 pulls per hour.", "original_body": "The Free plan allows 9 pulls per hour."}

    def fix(told):
        script(monkeypatch, ("search", {"words": "free pulls"}), ("cannot_say", {"off_topic": False, "reason": "Gone."}))
        return asyncio.run(facts.correct(row, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025", last_told=told))["message"]

    assert "My correction" not in fix("") and 'told you: "The Free plan allows 9 pulls' in fix(""), "nothing had reached them, so they still hold the first answer"
    assert 'My correction said: "The Free plan allows 20 pulls' in fix("On 1 May 2025 I gave you an answer that is out of date.\n\nThe Free plan allows 20 pulls per hour.\n\nThe page, as it stood on 1 May 2025, says:\n\n> x")
    said = facts.Said(facts.Stated(answer="It is 40.", because=[1], changed=""), gone, None, [], 1, 1)
    assert "out of date" not in facts.corrected(said, [], "1 May 2025", "1 June 2025"), "without a line that is gone, nobody may say that the page changed"


def test_an_answer_the_page_no_longer_settles_is_taken_back(monkeypatch, pages):
    """Fixed words, the old answer and the line that is gone. What the agent says about it goes to the operator only."""
    gone = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
    answer, check = {"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": gone}
    fix = lambda: asyncio.run(facts.correct(answer, check, gone, pages[1], "1 May 2025", "1 June 2025"))  # noqa: E731
    asked = script(monkeypatch, ("cannot_say", {"off_topic": False, "reason": "No idea."}), ("search", {"words": "free pulls"}), ("cannot_say", {"off_topic": False, "reason": "Ask 12 unicorns."}))
    row = fix()
    assert row["status"] == "taken back" and len(asked) == 3, "it has to look before it gives up"
    assert 'I told you: "The Free plan allows 40 pulls per hour." I can no longer stand behind that' in row["message"] and "Please do not rely on it." in row["message"] and "unicorn" not in row["message"]
    assert "You can look for yourself" not in row["message"], "service.json names no address here"
    assert "\n\nYou can look for yourself: https://a.example/b/\n\n" in facts.withdrawn("Old.", gone, "1 May 2025", "1 June 2025", pages=replace(pages[1], where=("https://a.example/b/",)))
    assert row["reason"] == "Ask 12 unicorns." and row["proof"]["lines"] == []
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), marks=Marks(supported=True, answers_it=True, contradiction="One line says 40, another says 50."))
    assert fix()["status"] == "needs a person", "two lines that disagree are for a person to settle"


def test_the_search_finds_the_row(pages):
    assert closest(pages[0], "How many pulls does the Free plan allow?")[0] == 1


def test_from_question_to_correction(monkeypatch, tmp_path, pages):
    about = LIBRARIES["docker-hub"]
    monkeypatch.setitem(LIBRARIES, "docker-hub", type(about)(**{**about.__dict__, "pages": pages[0].folder, "releases": {"2025.5.1": "2025-05-01", "2025.6.1": "2025-06-01"}}))
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    calls = [("search", {"words": "free pulls"}), ("stated", FREE), ("stated", {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "It was 40 pulls per hour."})]
    script(monkeypatch, *calls, marks=Marks(supported=True, answers_it=True))
    with TestClient(web.create(tmp_path / "ledger.db", library="docker-hub", begin="2025.5.1"), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key

        def until(ready):
            for _ in range(600):  # the first use of Future AGI's kit takes a while to load on a busy computer
                if found := ready():
                    return found
                time.sleep(0.05)
            raise AssertionError("it never came")

        client.post("/api/ask", json={"question": "How many pulls does the Free plan allow?"}).raise_for_status()
        first = until(lambda: client.get("/api/me").json()["answers"])[0]
        assert "40 pulls per hour" in first["body"] and "> Pulls, from a table: Plan: Free." in first["body"]
        client.post("/api/release", json={"version": "2025.6.1"}).raise_for_status()
        fixed = until(lambda: client.get("/api/desk").json()["repairs"])[0]
        repair = client.get(f"/api/answer/{fixed['answer']}").json()["repairs"][0]
        assert repair["status"] == "repaired" and repair["action"] == "tell" and "The Free plan allows 200 pulls per 6 hours." in repair["message"]
        worse = repair["message"].replace("200 pulls per 6 hours.\n", "900 pulls per 6 hours.\n")
        refused = client.post(f"/api/approve/{repair['id']}", json={"message": worse})
        assert refused.status_code in (400, 409) and "900" in refused.text
        client.post(f"/api/approve/{repair['id']}", json={}).raise_for_status()
        mine = client.get("/api/me").json()["answers"][0]
        assert "200 pulls per 6 hours" in json.dumps(mine)


def test_a_service_of_your_own_is_a_folder(tmp_path):
    (tmp_path / "service.json").write_text(json.dumps({"name": "Parcel rates", "words": {"plans": ["Basic", "Plus"], "paid": ["Plus"], "free": "Basic"}}), encoding="utf-8")
    for day, days in (("2026-11-02", 3), ("2026.2.10", 5)):
        (tmp_path / day).mkdir()
        (tmp_path / day / "rates.md").write_text(f"---\ntitle: Rates\n---\nWith Basic a parcel arrives in {days} days.\n\nWith Plus a parcel arrives in 1 day.\n", encoding="utf-8")
    about = service(tmp_path)
    assert list(about["releases"].items()) == [("2026.2.10", "2026-02-10"), ("2026.11.2", "2026-11-02")]
    first, second = (Pages(about["name"], tmp_path, v, about["names"]) for v in about["releases"])
    said = [str(s) for s in first.statements()]
    assert "5 days" in said[0] and "3 days" in str(second.statements()[0])
    assert not gate("With Basic a parcel arrives in 5 days.", said, "", about["names"])
    assert gate("With Plus a parcel arrives in 5 days.", said, "", about["names"]), "the number belongs to the other plan"
    assert not gate("With Plus a parcel arrives in 5 days.", said, "", Names()), "without the names the gate cannot tell the plans apart"


PAST = "question,answer,date,person,open\nHow many pulls does the Free plan allow?,The Free plan allows 40 pulls per hour.,2025-05-20,ann,yes\nIs Free limited?,The Free plan allows 90 pulls per hour.,2025-05-21,bo,no\nWhat does Free cost?,It costs 9 dollars.,2025-05-22,cy,no\n"


def test_past_answers_from_a_file(monkeypatch, tmp_path, pages):
    """One stands on the page, one the page contradicts, one no line settles. Only the second gets a correction, and approved ones come out as a file."""
    about = LIBRARIES["docker-hub"]
    monkeypatch.setitem(LIBRARIES, "docker-hub", type(about)(**{**about.__dict__, "pages": pages[0].folder, "names": Names(plans=("Free", "Pro"), paid=("Pro",), counted=(("pull", "pulls?"),)), "releases": {"2025.5.1": "2025-05-01", "2025.6.1": "2025-06-01"}}))
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")

    async def reader(name, rules, prompt, kind, model_name):
        if kind is Marks:
            return Marks(supported=True, answers_it=True)
        answer = prompt.split("<answer>\n")[1]
        if kind is tie.Parts:
            return tie.Parts(facts=[tie.Part(said="The Free plan allows 90 pulls per hour", against=[1])] if answer.startswith("The Free plan allows 90") else [])
        return tie.Found(because=[1]) if answer.startswith("The Free plan allows 40") else tie.Found(against=[1], problem="The page says 40.") if answer.startswith("The Free plan allows 90") else tie.Found(problem="The page names no price.")

    monkeypatch.setattr(tie, "_ask", reader)
    monkeypatch.setattr(facts, "_ask", reader)
    script(monkeypatch, ("stated", {"answer": "The Free plan allows 40 pulls per hour.", "because": [1], "changed": "The old answer said 90 pulls per hour."}))
    file = tmp_path / "past.csv"
    file.write_text(PAST, encoding="utf-8")
    with TestClient(web.create(tmp_path / "ledger.db", library="docker-hub", answers=file, begin="2025.5.1"), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        for _ in range(600):  # the first use of Future AGI's kit takes a while to load
            desk = client.get("/api/desk").json()
            if desk["repairs"] and not desk["work"]["running"]:
                break
            time.sleep(0.05)
        ann, bo, cy = (c["id"] for c in desk["cells"])  # oldest first
        assert {c["id"]: c["status"] for c in desk["cells"]} == {ann: "fine", bo: "broken", cy: "unknown"}
        repair = client.get(f"/api/answer/{bo}").json()["repairs"][0]
        assert repair["action"] == "tell" and "That was wrong, and I am sorry." in repair["message"] and "When I answered" not in repair["message"]
        assert answer_in(repair["message"]) == "The Free plan allows 40 pulls per hour."
        assert client.get("/api/outbox.csv").text.count("\n") == 1, "nothing leaves before a person approves"
        client.post(f"/api/approve/{repair['id']}", json={}).raise_for_status()
        out = client.get("/api/outbox.csv").text
        assert "bo," in out and "That was wrong, and I am sorry." in out and "ann," not in out
        client.post("/api/release", json={"version": "2025.6.1"}).raise_for_status()
        for _ in range(100):
            desk = client.get("/api/desk").json()
            if desk["release"] == "2025.6.1" and not desk["work"]["running"]:
                break
            time.sleep(0.05)
        assert next(c["status"] for c in desk["cells"] if c["id"] == cy) == "unknown", "it never stood on the page, so a new page does not clear it"


def test_a_file_with_a_wrong_column_or_date_is_refused(tmp_path):
    file = tmp_path / "past.csv"
    for text, said in (("question,answer\na,b\n", "date"), ("question,answer,date\na,b,in May\n", "Line 2"), ("question,answer,date\n", "empty")):
        file.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=said):
            tie.read(file)


@pytest.mark.parametrize(("answer", "line", "wrong"), [
    ("With a free account you can make 100 pulls every 6 hours.", PERSONAL, True),
    ("Docker Personal allows 40 pulls per day.", PERSONAL, True),
    ("The new limits apply from February 1, 2025.", "The plan limits will take effect on March 1, 2025.", True),
    ("Docker Pro is limited to 5 private repositories.", "Plan: Pro. Private repositories: Unlimited.", True),
    ("Docker Personal allows 40 pulls per hour.", PERSONAL, False),
    ("Docker Team includes 100,000 pulls per month.", PERSONAL, False),
    ("Docker Team includes 100,000 pulls per month.", "In the previous example, the pull limit is 100 pulls per 21600 seconds (6 hours).", False),
    ("The counter resets at midnight UTC.", PERSONAL, False),
    ("Docker Pro includes 200 build minutes per month.", "Legacy Docker plans / Legacy Docker Pro: 100 build minutes every month", False),
    ("Docker Pro costs $9 per month.", "Docker Pro: 200 Build Cloud minutes per month.", False),
])  # fmt: skip
def test_an_answer_is_wrong_only_if_a_line_says_otherwise_about_the_same_thing(answer, line, wrong):
    assert clash(answer, [line], "", DOCKER) is wrong


def test_a_right_answer_is_never_called_wrong(monkeypatch):
    """The model pointed at the page's own example, and at a plan that is no longer sold."""
    pages = LIBRARIES["docker-hub"].lab("2025.1.21")
    number = lambda words: next(i for i, s in enumerate(pages.statements()) if words in str(s))  # noqa: E731
    example, limit = number("In the previous example"), number("Pull rate limit per hour: 40")

    def finds(**found):
        async def reply(*_):
            return tie.Found(**found)
        monkeypatch.setattr(tie, "_ask", reply)

    team = ("What does Team include?", "Docker Team includes 100,000 Docker Hub pulls per month, and there is no hourly rate limit.")
    finds(because=[number("User type: Team")], against=[example], problem="")
    assert asyncio.run(tie.tie(*team, pages))[0] == tie.FINE
    finds(because=[], against=[example], problem="It does not mention pulls of 6 people.")
    assert asyncio.run(tie.tie(*team, pages))[0] == tie.UNSURE
    finds(because=[example], against=[limit], problem="The limit is 40 an hour.")
    assert asyncio.run(tie.tie("My limit?", "With a free Docker Personal account you can make 100 pulls every 6 hours.", pages))[0] == tie.WRONG


def test_nobody_is_told_about_a_change_that_is_not_theirs(monkeypatch):
    """The page dropped the names of old plans. The limit this person asked about stayed 400 ms, and an apology would only confuse them."""
    asked = []

    def says(matters):
        async def reply(*_):
            asked.append(1)
            return None if matters is None else facts.Compared(matters=matters, why="The limit is still 400 ms.")
        monkeypatch.setattr(facts, "_ask", reply)

    pages, line = LIBRARIES["docker-hub"].lab("2025.1.21"), lambda text: [{"page": "limits.md", "under": "Limits", "text": text}]  # noqa: E731
    same = lambda old, new, text: asyncio.run(facts.nothing_changes("How many pulls do I get on Docker Personal?", old, new, line(text), pages))  # noqa: E731
    old, now = "Docker Personal allows 40 pulls per hour, on old and new plans.", "Docker Personal allows 40 pulls per hour."
    says(False)
    assert same(old, now, PERSONAL) == "The limit is still 400 ms."
    says(True)
    assert same(old, now, PERSONAL) == ""
    says(None)
    assert same(old, now, PERSONAL) == "", "without an opinion the person is told"
    asked.clear()
    says(False)
    assert same("Docker Personal allows 100 pulls per hour.", now, PERSONAL) == "" and not asked, "another number always matters, whatever a model says"


def test_a_page_is_cut_as_people_read_it(tmp_path):
    page = """# Limits {#limits}

| Feature | Free | Paid |
|---|---|---|
| Requests | 100,000 a day<br/>1,000 a minute | None<sup>1</sup> |
| Outgoing<br/>connections | 6[^1] | 6&nbsp;each |

[^1]: Ask us if you need more than this.

:::note
If your Worker is on a Bundled plan:

- subrequests are limited to 50
- 720 requests/month
:::

- Every Worker has a memory limit

```sh
# This will print the limit
limit --show
```
"""
    assert [str(s) for s in _cut(page, tmp_path)] == [
        "Limits: Feature: Requests. Free: 100,000 a day; 1,000 a minute. Paid: None.",
        "Limits: Feature: Outgoing connections. Free: 6. Paid: 6 each.",
        "Limits: Ask us if you need more than this.",
        "Limits: If your Worker is on a Bundled plan:",
        "Limits: If your Worker is on a Bundled plan: subrequests are limited to 50",
        "Limits: If your Worker is on a Bundled plan: 720 requests/month",
        "Limits: Every Worker has a memory limit",
        "Limits: # This will print the limit limit --show",
    ]


def test_a_number_that_holds_only_from_a_later_day_says_so():
    """The table row says 100 an hour and nothing of a day. Another line of the same page does."""
    pages = LIBRARIES["docker-hub"].lab("2025.2.22")
    every, names = [str(s) for s in pages.statements()], pages.names
    say = lambda answer, day=date(2025, 2, 22): too_early(answer, every, day, "", names)  # noqa: E731
    assert "April 1, 2025" in say("Signed in with a free Docker Personal account, you can pull 100 images per hour.")[0]
    assert "April 1, 2025" in say("Docker Team has unlimited pulls.")[0]
    assert say("Signed in with a free Docker Personal account, you can pull 100 images per hour from April 1, 2025.") == []
    assert say("Signed in with a free Docker Personal account, you can pull 100 images per hour.", date(2025, 4, 1)) == []
    assert say("Docker Pro includes 200 Docker Build Cloud minutes per month.") == []


def test_no_known_true_answer_is_called_wrong_from_the_start():
    """The mistake that would hurt most: an apology for something that was right. These attempts were written to provoke it."""
    path = Path(__file__).parents[1]
    sys.path.insert(0, str(path / "scripts"))
    from attack_past import verdicts

    attempts = json.loads((path / "data" / "past-attacks.json").read_text(encoding="utf-8"))
    found = verdicts(attempts)
    assert [a["id"] for a in attempts if a["truth"] != "false" and found[a["id"]][0] == tie.WRONG] == []
    assert sum(a["truth"] == "false" and found[a["id"]][0] == tie.FINE for a in attempts) <= 3
    fresh = json.loads((path / "data" / "past-attacks-fresh.json").read_text(encoding="utf-8"))
    found = verdicts(fresh)
    assert [a["id"] for a in fresh if (a["truth"], found[a["id"]][0]) in (("true", tie.WRONG), ("unsettled", tie.WRONG), ("unsettled", tie.FINE))] == []


def test_true_answers_in_other_words_pass_the_gate():
    data = Path(__file__).parents[1] / "data"
    names = {"docker-hub": DOCKER, "cloudflare-workers": from_pages(data / "pages" / "cloudflare-workers").names}
    fresh = json.loads((data / "fact-attacks-fresh.json").read_text(encoding="utf-8"))
    refused = {a["id"] for a in fresh if gate(a["answer"], a["because"], a["question"], names[a["service"]])}
    assert refused & {a["id"] for a in fresh if a["fit"]} == {"N09"}, "N09 quotes a worked example, which is no limit"
    assert len(refused - {"N09"}) >= 27


def test_a_date_in_another_form_is_the_same_day():
    line = "Starting April 1, 2025: Docker Personal accounts get 100 pulls per hour."
    for said in ("1 Apr 2025", "2025-04-01", "April 1st, 2025"):
        assert not too_early(f"From {said}, Docker Personal accounts get 100 pulls per hour.", [line], date(2025, 2, 22), "", DOCKER)
    assert too_early("Docker Personal accounts get 100 pulls per hour.", [line], date(2025, 2, 22), "", DOCKER)


OWN = Names(plans=("Free", "Pro", "Team"), paid=("Pro", "Team"), free="Free", counted=(("project", "projects?"), ("request", "requests?")))
COST = "What does the Pro plan cost?"
PRICED = "Plan: Pro. Price: $25 per month."


@pytest.mark.parametrize("answer, line, question, fits", [
    ("The Pro plan costs $25 per month.", PRICED, COST, True),  # a table seldom has the word "cost" in it
    ("Pro is $25 per month.", PRICED, "How much is Pro?", True),
    ("The Pro plan costs $25 per month.", "Pricing: Plan: Pro. Monthly price: $25. Storage: 100 GB.", COST, True),
    ("The Pro plan costs $50.", "Plan: Pro. Setup fee: $50. Price: $25 per month.", COST, False),
    ("The Pro plan costs $5 per month.", "Plan: Pro. Price: $25 per month. Backup add-on fee: $5 per month.", COST, False),
    ("The Pro plan costs $10 per month.", "Plan: Pro. Price: $25 per month. Price per additional seat: $10 per month.", COST, False),
    ("The Pro plan costs $50.", "Setup: Plan: Pro. Price: $50.", COST, False),
    ("The Pro plan costs $5 per month.", "Option: Backups for Pro. Price: $5 per month.", COST, False),
    ("Pro costs $25 per month. It has 100 projects.", "Plan: Pro. Price: $25 per month. Projects: 100.", COST, True),
    ("The Pro plan now costs $25 per month instead of $20.", PRICED, "I pay $20 for Pro. Is that right?", True),
    ("The Pro plan costs $25 per month.", PRICED, "What does a static IP address cost?", True),  # true, whatever they asked
    ("A static IP address on Pro costs $25 per month.", PRICED, "What does a static IP address cost on Pro?", False),
    ("On Pro it costs $25 per month.", PRICED, "What does a static IP address cost on Pro?", False),
    ("An extra seat on Pro costs $25 per month.", PRICED, "What does an extra seat cost on Pro?", False),
    ("The setup fee on Pro is $25 per month.", PRICED, "Is there a setup fee on Pro?", False),
    ("Priority support on Pro costs $25 per month.", PRICED, "How much is priority support on Pro?", False),
    ("Pro users pay $25 per month for overage.", PRICED, "What does going over the limit cost on Pro?", False),
    ("Pro has unlimited requests.", "Pro users never pay extra and get unlimited requests.", "", True),
    ("Pro has unlimited requests.", "Paid accounts are not throttled and have unlimited requests.", "", True),
    ("Pro users are not rate limited and have unlimited requests.", "Pro users have unlimited requests.", "", True),
    ("Free has unlimited requests.", "Free users without a contract get unlimited requests.", "", True),
    ("Pro has unlimited requests.", "Unlimited requests are included in Pro and storage is not included.", "", True),
    ("Pro has unlimited requests.", "Pro users pay extra and do not get unlimited requests.", "", False),
    ("Pro has unlimited requests.", "Pro is a plan without unlimited requests.", "", False),
    ("The Free plan has unlimited projects.", "The Free plan has unlimited projects.", "", True),
    ("There is no limit on projects on the Free plan.", "The Free plan has unlimited projects.", "", True),
    ("The Pro plan has unlimited projects.", "The Pro plan has unlimited projects, which are not counted towards storage.", "", True),
    ("The Free plan has unlimited projects.", "The Free plan does not have unlimited projects.", "", False),
    ("Projects are unlimited on the Free plan.", "Projects are no longer unlimited on the Free plan.", "", False),
    ("The Free plan has unlimited projects.", "Unlimited projects are not included in the Free plan.", "", False),
    ("The Free plan does not have unlimited projects.", "The Free plan has unlimited projects.", "", False),
    ("The Free plan includes 5 projects.", "The Free plan previously included 5 projects.", "", False),
    ("The Free plan includes 5 projects.", "Free plan: 2 projects (was 5 projects)", "", False),
    ("The Free plan includes 2 projects.", "Free plan: 2 projects (was 5 projects)", "", True),
    ("The Free plan previously included 5 projects.", "The Free plan previously included 5 projects.", "", True),
    ("The Free plan includes 20 projects.", "The Free plan limit was previously 5 and is now 20 projects.", "", True),
    ("The Free plan includes 5 projects.", "The Free plan limit was previously 5 and is now 20 projects.", "", False),
    ("The Free plan allows 200 requests per 6 hours.", "The Free plan formerly allowed 100 and now 200 requests per 6 hours.", "", True),
    ("The Free plan includes 5 projects.", "The Free plan used to include up to 5 projects.", "", False),
    ("The Free plan includes 5 projects.", "The number of projects on the Free plan was raised to 5 projects.", "", True),
    ("The Pro plan costs €25 per month.", "The Pro plan costs $25 per month.", "", False),
    ("The Pro plan costs £25 per month.", "The Pro plan costs $25 per month.", "", False),
    ("The Pro plan costs ₹25 per month.", "The Pro plan costs $25 per month.", "", False),
    ("The Pro plan costs $25 per month.", "The Pro plan costs €25 per month.", "", False),
    ("The Pro plan costs €25 per month.", "The Pro plan: €25 per month.", "", True),
    ("The Pro plan costs 25 euros per month.", "The Pro plan costs €25 per month.", "", True),
    ("The Pro plan costs 25 EUR per user.", "Pro: €25/user", "", True),
    ("The Pro plan costs €4.99 per month.", "The Pro plan: 4.99 € per month.", "", True),
    ("The Pro plan costs €1,500 per month.", "The Pro plan costs 1.500 € per month.", "", True),
    ("The Pro plan costs €1.50 per month.", "The Pro plan costs 1.500 € per month.", "", False),
    ("The Pro plan costs €1,500.50 per month.", "The Pro plan costs 1.500,50 € per month.", "", True),
    ("The Pro plan costs €19.99 per month.", "The Pro plan costs 19,99 € per month.", "", True),
    ("The Pro plan costs €99 per month.", "The Pro plan costs 19,99 € per month.", "", False),
    ("The Pro plan costs €0.125 per hour.", "The Pro plan costs 0.125 € per hour.", "", True),
    ("The Pro plan costs 1,500 € per month.", "The Pro plan costs €1,500 per month.", "", True),
    ("The Pro plan starts at $20 per month.", "Pro plan: from $20 per month", "", True),
    ("The Pro plan costs $20 per month.", "Pro plan: from $20 per month", "", False),
    ("The Pro plan costs $20 per month.", "The price of the Pro plan goes from $20 to $25 per month.", "", False),
    ("The Pro plan costs $25 per month.", "The price of the Pro plan went up from $20 to $25 per month.", "", True),
    ("The Pro plan costs $3,836 per hour.", "The Pro plan costs $3.836 per hour.", "", False),
    ("The Pro plan costs $3.836 per hour.", "The Pro plan costs $3.836 per hour.", "", True),
    ("The Free plan has 1,000,000 requests.", "The Free plan has 1.000.000 requests.", "", True),
    ("The Free plan has 10 requests.", "The Free plan has 10.000 requests.", "", False),
])  # fmt: skip
def test_what_an_amount_stands_for(answer, line, question, fits):
    assert (gate(answer, [line], question, OWN) == []) is fits


def test_a_reason_to_refuse_is_true_itself():
    """The agent reads it, and the desk shows it. "Before the change" was said of a page that tells of no change, and "something else" of the very thing."""
    assert "only where it starts" in gate("The Pro plan costs $20 per month.", ["Pro plan: from $20 per month"], "", OWN)[0]
    assert "in the words of that line" in gate("Pro gives you 100 GB of disk space.", ["Plan: Pro. Storage: 100 GB."], "How much disk space does Pro have?", OWN)[0]


WINTER = date(2026, 12, 23)


@pytest.mark.parametrize("line", [
    "Starting January 15, 2027, the Pro plan costs $25 per month.", "Starting on January 15, 2027, the Pro plan costs $25 per month.", "Beginning January 15, 2027, the Pro plan costs $25 per month.",
    "Effective January 15, 2027, the Pro plan costs $25 per month.", "On January 15, 2027, the Pro plan goes up to $25 per month.", "The Pro plan costs $25 per month from January 15, 2027.",
    "The Pro plan costs $25 per month, starting January 15, 2027.", "The Pro plan will cost $25 per month as of January 15, 2027.", "The price of the Pro plan goes up to $25 per month on January 15, 2027.",
    "The Pro plan costs $20 per month now and $25 per month from January 15, 2027.", "The Pro plan costs $20 per month, and starting January 15, 2027, $25 per month.",
    "After January 15, 2027, the Pro plan costs $25 per month.", "The $25 per month price of the Pro plan takes effect on January 15, 2027.",
    "From January 15, 2027, the Pro plan costs $25 per month, and the old price of $20 no longer applies.", "The $20 price of the Pro plan is replaced by a price of $25 per month from January 15, 2027.",
])  # fmt: skip
def test_every_way_to_name_a_later_day_counts(line):
    early = lambda answer, today=WINTER: too_early(answer, [line], today, "", OWN)  # noqa: E731
    assert "January 15, 2027" in early("The Pro plan costs $25 per month.")[0]
    assert early("From January 15, 2027, the Pro plan costs $25 per month.") == []
    assert early("The Pro plan costs $25 per month.", date(2027, 1, 15)) == []
    assert early("The Pro plan costs $20 per month.") == [], "what holds until then is true today"


@pytest.mark.parametrize("answer, line, fits", [
    ("The Pro plan costs $20 per month.", "Beginning January 15, 2027, the Pro plan costs $25 per month. Until then, the Pro plan costs $20 per month.", True),
    ("The Pro plan costs $20 per month.", "Starting January 15, 2027, the Pro plan costs $25 per month instead of $20.", True),
    ("The Pro plan has a trial of 30 days.", "The trial of 30 days of the Pro plan ends on January 15, 2027.", True),
    ("The Free plan allows 100 requests per hour.", "Beginning January 15, 2027, these limits apply: Plan: Free. Requests per hour: 100.", False),
    ("The Pro plan costs $10 per month.", "The Pro plan costs $10 per month until December 1, 2026.", False),
    ("The Pro plan costs $10 per month.", "The Pro plan costs $10 per month until December 31, 2026.", True),
    ("The Pro plan costs $10 per month.", "The Pro plan costs $10 per month until December 2026.", True),
    ("The Pro plan costs $15 per month.", "The Pro plan costs $10 per month until December 1, 2026, and $15 per month after that.", True),
    ("The Pro plan costs $15 per month.", "Until December 1, 2026, the Pro plan costs $10 per month, then $15 per month.", True),
])  # fmt: skip
def test_only_the_amount_that_waits_for_a_day_needs_it(answer, line, fits):
    assert (too_early(answer, [line], WINTER, "", OWN) == []) is fits


@pytest.mark.parametrize("line", [
    "The limit of 5 projects on the Free plan no longer applies from January 15, 2027.", "The limit of 5 projects on the Free plan is removed as of January 15, 2027.", "The limit of 5 projects on the Free plan will be lifted starting January 15, 2027.",
    "Effective January 15, 2027, the limit of 5 projects on the Free plan is removed.", "Beginning January 15, 2027, the limit of 5 projects on the Free plan no longer applies.", "The Free plan will no longer include 5 projects from January 15, 2027.",
    "The limit of 5 projects on the Free plan ends as of January 15, 2027.", "From January 15, 2027, we remove the limit of 5 projects on the Free plan.", "The Free plan will not be limited to 5 projects from January 15, 2027.",
    "From January 15, 2027, the limit of 5 projects on the Free plan rises to 20 projects.", "The limits of 5 projects and 10 GB on the Free plan are removed as of January 15, 2027.",
])  # fmt: skip
def test_a_limit_that_ends_on_a_later_day_holds_today(line):
    say = lambda answer, today=WINTER, page=("The Free plan has a limit of 5 projects.", line): too_early(answer, list(page), today, "", OWN)  # noqa: E731
    assert say("The Free plan has a limit of 5 projects.") == []
    assert "does not begin on that day" in say("From January 15, 2027, the Free plan has a limit of 5 projects.")[0]
    assert say("From January 15, 2027, the Free plan no longer has a limit of 5 projects.") == []
    assert "held only until a day that has passed" in say("The Free plan has a limit of 5 projects.", date(2027, 2, 1), (line,))[0]


@pytest.mark.parametrize("line", [
    "From January 15, 2027, you can no longer have more than 5 projects on the Free plan.", "From January 15, 2027, the Free plan no longer has 20 projects but 5 projects.", "From January 15, 2027, the limit of 20 projects on the Free plan is dropped to 5 projects.",
    "The limit of 20 projects on the Free plan is replaced by a limit of 5 projects from January 15, 2027.", "From January 15, 2027, projects over the limit of 5 projects on the Free plan are removed.",
])  # fmt: skip
def test_a_limit_that_begins_beside_something_that_ends_still_waits(line):
    assert "does not hold yet" in too_early("The Free plan has a limit of 5 projects.", [line], WINTER, "", OWN)[0]


@pytest.mark.parametrize(("notice", "covers"), [
    ("The new limits take effect on March 1, 2027.", True), ("The limits for Free accounts will take effect on March 1, 2027.", True), ("The request limits take effect on March 1, 2027.", True),
    ("The new storage limits take effect on March 1, 2027.", False), ("The new limits for Pro accounts take effect on March 1, 2027.", False), ("New prices take effect on March 1, 2027.", False), ("The next trial begins on March 1, 2027.", False),
])  # fmt: skip
def test_a_notice_covers_only_what_it_speaks_of(notice, covers):
    """And what is said about a covered limit is true whether the table shows today's or the new ones."""
    say = lambda answer: too_early(answer, [notice, "Plan: Free. Request limit per hour: 100. Price: $20 per month."], WINTER, "", OWN)  # noqa: E731
    found = say("The Free plan has a limit of 100 requests per hour.")
    assert bool(found) is covers and say("The price of the Free plan is $20 per month.") == []
    if covers:
        assert "does not hold yet" not in found[0] and f'where statement 0 says "{notice.rstrip(".")}"' in found[0]
        assert say("The Free plan has a limit of 100 requests per hour. New limits take effect on March 1, 2027.") == [] and say("From March 1, 2027, the Free plan has a limit of 100 requests per hour.") == []


def test_a_notice_without_a_figure_puts_off_the_limits_on_its_page():
    """Docker, January 2025: "The Docker Hub plan limits will take effect on March 1, 2025". The table below it says 40 an hour and names no day."""
    pages = LIBRARIES["docker-hub"].lab("2025.1.21")
    early = lambda answer, question="": too_early(answer, list(pages.statements()), pages.day, question, pages.names)  # noqa: E731
    assert "will take effect on March 1, 2025" in early("A free Personal account is limited to 40 Docker Hub pulls per hour.")[0]
    assert early("From March 1, 2025, a free Personal account is limited to 40 Docker Hub pulls per hour.") == []
    for holds in ("Docker Pro includes 25,000 Docker Hub pulls per month.", "Docker Pro includes up to 5 GB of private repository storage.", "Docker Personal includes 1 private repository.",
                  "Docker Team has an unlimited pull rate per hour.", "Docker Pro includes 200 Docker Build Cloud minutes per month."):  # fmt: skip
        assert early(holds) == []
    assert early("Your plan gives you 5000 image pulls per day.", "How many pulls does my Legacy Docker Pro plan have?") == []


def test_a_price_for_a_million_is_not_the_price_of_one():
    line = "Standard: $0.30 per additional million requests"
    assert gate("Each additional request costs $0.30.", [line], "", Names(counted=(("request", "requests?"),)))
    assert not gate("Each additional million requests costs $0.30.", [line], "", Names(counted=(("request", "requests?"),)))


CLOUD = Names(brand=("Cloudflare", "Workers"), plans=("Workers Free", "Workers Paid", "Free", "Paid", "Bundled", "Unbound"), paid=("Workers Paid", "Paid", "Bundled", "Unbound"), free="Workers Free", counted=(("request", "requests?"), ("subrequest", "subrequests?"), ("environment variable", "environment variables?|variables?"), ("Cron Trigger", "cron triggers?")))
SUBREQUESTS = "Limits: Feature: Subrequests. Workers Free: 50/request. Workers Paid (Bundled, Unbound): 50/request (Bundled), 1000/request (Unbound)."
TRIGGERS = "Limits: Feature: Number of Cron Triggers per account. Workers Free: 5. Workers Paid (Bundled, Unbound): 250."


@pytest.mark.parametrize("answer, line", [
    ("You can create up to 250 Cron Triggers per account on Workers Paid.", TRIGGERS),
    ("On Unbound a Worker can make 1,000 subrequests per request.", SUBREQUESTS),
    ("The paid plan includes 10 million read requests per month. Above that you pay $0.50 per million.", "KV: Read requests. Free plan: 100,000 / day. Paid plan: 10 million/month, + $0.50/million."),
    ("On Workers Paid the first 50 million queried vector dimensions per month are included. After that it is $0.040 per million.", "Vectorize: Total queried vector dimensions. Workers Paid: First 50 million queried vector dimensions / month included + $0.040 per million."),
])  # fmt: skip
def test_a_bare_number_in_a_table_has_the_unit_of_its_row(answer, line):
    assert gate(answer, [line], "", CLOUD) == []


@pytest.mark.parametrize("answer, line", [
    ("You can create up to 250 Cron Triggers per account on Workers Free.", TRIGGERS),
    ("On the Workers Paid plan a Worker can make 50 subrequests per request.", SUBREQUESTS),
    ("On Unbound the price is $0.40 per million.", "Unbound: $0.040 per million."),
])  # fmt: skip
def test_the_row_does_not_lend_its_unit_to_another_plan(answer, line):
    assert gate(answer, [line], "", CLOUD)


@pytest.mark.parametrize("answer, wrong", [
    ("On the Workers Free plan a Worker can have up to 128 environment variables.", True),
    ("On the Workers Free plan a Worker can have up to 64 environment variables.", False),
    ("On the Workers Paid plan a Worker can have up to 128 environment variables.", False),
])  # fmt: skip
def test_two_plans_in_one_sentence_are_two_facts(answer, wrong):
    line = "The maximum number of environment variables for a Worker is 128 variables on the Workers Paid plan, and 64 variables on the Workers Free plan."
    assert clash(answer, [line], "", CLOUD, [line]) is wrong


def test_things_the_service_never_named_are_still_counted():
    line = "All paid Workers accounts are limited to a maximum of 500 Workers at any given time. Free Workers accounts are limited to a maximum of 100 Workers at any given time."
    assert clash("A paid Workers account can have up to 1,000 Workers at any given time.", [line], "", CLOUD, [line])
    assert not clash("A paid Workers account can have up to 500 Workers at any given time.", [line], "", CLOUD, [line])


@pytest.mark.parametrize(("answer", "link"), [
    ("On GitLab.com the token lasts 15 minutes.", False),
    ("The token lasts 15 minutes on GitLab.com.", False),
    ("The token lasts 15 minutes, see GitLab.com/login.", True),
    ("The token lasts 15 minutes, see docs.GitLab.com.", True),
    ("The token lasts 15 minutes, see https://GitLab.com", True),
    ("The token lasts 15 minutes, see gitlab.company.com.", True),
    ("The token lasts 15 minutes, write to help@GitLab.com.", True),
])  # fmt: skip
def test_a_service_named_like_an_address_may_be_named(answer, link):
    said = gate(answer, ["GitLab CI/CD: On GitLab.com the token lasts 15 minutes."], "", Names(brand=("GitLab.com", "GitLab")))
    assert any("holds a link" in x for x in said) is link


@pytest.mark.parametrize(("answer", "changed", "silent"), [
    ("Yes. Pro accounts have unlimited private repositories.", "The pages no longer state the 5 GB private repository storage allowance.", True),
    ("Docker Team has no stated private storage allowance.", "The 50 GB allowance is gone, and no private storage amount is stated now.", True),
    ("Docker Pro includes a base allocation of minutes. The pages no longer state the monthly amount.", "The 200 minutes are gone.", True),
    ("The pages give no storage size for a private repository.", "The 2 GB allowance is gone.", True),
    ("You can make 200 pulls per 6 hours.", "The pages no longer state 40 pulls per hour.", False),
    ("Pulls are unlimited on Docker Business.", "The 1 million pulls per month allowance is gone.", False),
])  # fmt: skip
def test_a_page_that_gives_no_figure_any_more_does_not_make_the_answer_out_of_date(answer, changed, silent):
    said = facts.Said(facts.Stated(answer=answer, because=[1], changed=changed), [{"page": "p", "under": "", "text": "A line."}], None, [], 1, 1)
    message = facts.corrected(said, [{"page": "p", "under": "", "text": "An old line."}], "4 February 2025", "23 December 2026")
    assert ("The page no longer says that, and I am sorry." in message) is silent and ("That is out of date, and I am sorry." in message) is not silent


def test_whoever_loses_a_figure_learns_which_pages_were_read():
    """Docker's plans page of today sends readers to a price page that is not among those we read."""
    lines, old = [{"page": "p", "under": "", "text": "A line."}], [{"page": "p", "under": "", "text": "An old line."}]
    here = Pages("x", Path("nowhere"), "2026.12.23", where=("https://a.example/x/", "https://a.example/y/"))
    say = lambda answer, **more: facts.corrected(facts.Said(facts.Stated(answer=answer, because=[1], changed="The 200 minutes are gone."), lines, None, [], 1, 1), old, "4 February 2025", "23 December 2026", pages=here, **more)  # noqa: E731
    for more in ({}, {"part": "200 minutes"}):
        silent = say("The pages no longer state how many minutes Pro includes.", **more)
        assert silent.endswith("Another page may still give the figure.") and "\n\nYou can look for yourself: https://a.example/x/ and https://a.example/y/\n\n" in silent
        assert "Another page" not in say("Pro includes 300 minutes per month.", **more)


def test_an_old_answer_that_names_a_limit_before_it_begins_is_not_settled(monkeypatch):
    """The page of January 2025 gives 40 an hour, and says that the limits start on 1 March. Our own recorded example had missed that."""
    pages = LIBRARIES["docker-hub"].lab("2025.1.21")
    number = lambda words: next(i for i, s in enumerate(pages.statements()) if words in str(s))  # noqa: E731
    lines = [number("Pull rate limit per hour: 40"), number("take effect on March 1, 2025")]

    async def reply(what, rules, prompt, kind, *_):
        said = prompt.split("<answer>\n")[1].split("\n</answer>")[0]
        return tie.Found(because=lines, everything_is_said=True) if kind is tie.Found else tie.Parts(facts=[tie.Part(said=said, because=lines)])

    monkeypatch.setattr(tie, "_ask", reply)
    read = lambda answer, day: asyncio.run(tie.reading("How often can I pull?", answer, pages, day))  # noqa: E731
    now, later = "With a free Docker Personal account you can pull 40 images per hour.", "From March 1, 2025, you can pull 40 images per hour with a free Docker Personal account."
    early = read(now, date(2025, 2, 10))
    assert early["standing"] == tie.UNSURE and early["why"] == 'The page also says "The Docker Hub plan limits will take effect on March 1, 2025". The answer leaves that out.'
    assert read(now, date(2025, 3, 10))["standing"] == read(later, date(2025, 2, 10))["standing"] == tie.FINE, "from that day on it is so, and an answer that names the day was always right"


def test_a_line_that_does_not_carry_a_claim_does_not_shield_it(monkeypatch):
    """The model named one 429 line for "503" and the other one against it. That may not save the answer if the whole of it was found wrong too."""
    pages = LIBRARIES["docker-hub"].lab("2025.1.21")
    number = lambda words: next(i for i, s in enumerate(pages.statements()) if words in str(s))  # noqa: E731
    limit, abuse = number("returns a 429 response code"), number("a simple 429 Too Many Requests")
    question, answer = "Which response code means that we are over the pull limit?", "Docker Hub answers with a 503 response code when a pull is over the limit."
    for against, standing in (([limit, abuse], tie.WRONG), ([], tie.UNSURE)):
        async def reply(what, rules, prompt, kind, *_, against=against):
            return tie.Found(against=against, problem="It is 429.", everything_is_said=False) if kind is tie.Found else tie.Parts(facts=[tie.Part(said=answer, because=[abuse], against=[limit])])

        monkeypatch.setattr(tie, "_ask", reply)
        assert asyncio.run(tie.reading(question, answer, pages))["standing"] == standing


def test_the_made_up_answers_say_from_which_day_a_limit_holds():
    pages, every = LIBRARIES["docker-hub"].lab("2025.1.21"), LIBRARIES["docker-hub"].lab("2025.1.21").statements()
    for row in tie.read(LIBRARIES["docker-hub"].pages / "past-answers.csv"):
        assert not too_early(row["answer"], list(every), max(pages.day, date.fromisoformat(row["date"])), row["question"], pages.names), row["person"]


def test_a_rule_tells_the_second_model_which_figure_is_on_no_page(monkeypatch, pages):
    """It sees a few lines, so it cannot know that something is gone from all of them, and it objected to sentences that were true."""
    now, asked = pages[0], []
    lines = [str(s) for s in now.statements()]
    assert facts.gone_amounts("The Free plan includes 7 GB and 40 pulls per hour.", lines, now.names) == ["7 GB"]
    assert facts.gone_amounts("It takes 7 GB, or 7168 MB.", [*lines, "Storage: 7168 MB."], now.names) == []
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE | {"answer": "The Free plan allows 40 pulls per hour. The pages no longer state how much storage it includes.", "changed": "The 7 GB are gone."}))

    async def second(question, *_):
        asked.append(question)
        return facts.Marks(supported=True, answers_it=True)

    monkeypatch.setattr(facts, "mark", second)
    gone = [{"page": "Limits", "under": "", "text": "The Free plan includes 7 GB."}]
    asyncio.run(state("What do I get for free?", now, old="The Free plan includes 7 GB.", old_lines=gone))
    asyncio.run(state("What do I get for free?", now))
    assert "none of them gives 7 GB any more" in asked[0] and "A rule without AI" not in asked[-1]


def test_what_free_means_is_no_fact_about_the_person_who_asks(monkeypatch):
    """Measured on 25 December: "Somebody left our team. How do we drop the seat?" was refused in all three runs, because "the question is about a free account". Nobody had said so."""
    demo, told = from_pages(Path(__file__).parents[1] / "data" / "demo"), []
    now = demo.lab("2026.12.23")

    async def ask(step, instructions, prompt, *rest, **more):
        told.append(prompt)

    monkeypatch.setattr(facts, "_ask", ask)
    seat = next(i for i, s in enumerate(now.statements()) if "remove only unused seats" in s.text)
    asyncio.run(facts.mark("Somebody left our team. How do we drop the seat?", "Remove the person first.", now, [seat]))
    asyncio.run(facts.mark("What does a free account get?", "Remove the person first.", now, [seat]))
    assert "free account" not in told[0].partition("<question>")[0], told[0][:300]
    assert "means Docker Personal" in told[1] or "means Personal" in told[1], told[1][:300]
    assert "does not say which plan the person has" in told[1]


HOST = Names(brand=("Acme",), plans=("Free Plan", "Pro Plan", "Free", "Pro"), paid=("Pro Plan", "Pro"), free="Free Plan", counted=(("project", "projects?"),))


@pytest.mark.parametrize(("said", "holds"), [
    ("A build is limited to a maximum duration of 400s on Pro.", True), ("A build is limited to a maximum duration of 150s on Free.", True),
    ("A build is limited to a maximum duration of 400s on Free.", False), ("A build is limited to a maximum duration of 150s on Pro.", False)])  # fmt: skip
def test_a_plan_is_the_same_with_and_without_the_word_plan(said, holds):
    """The pages of some services name both "Pro Plan" and "Pro". They were taken for two plans, so no line of the one bore out a sentence about the other."""
    assert facts.bears(said, ["Limits: Limit: Maximum duration of a build. Value: Free Plan: 150s, Pro Plan and above: 400s."], "", HOST) is holds


@pytest.mark.parametrize(("line", "holds"), [
    ("Free Plan: You get two free projects. The limit applies across all organizations that you own.", False),
    ("Free Plan: You get two free projects in each organization, across all regions.", True), ("Free Plan: You get two free projects.", True)])  # fmt: skip
def test_a_limit_across_all_of_them_is_no_limit_for_each(line, holds):
    """Two projects per organization would be six for somebody with three of them."""
    assert facts.bears("The Free plan allows 2 projects per organization.", [line], "", HOST) is holds


@pytest.mark.parametrize(("said", "lines", "holds"), [
    ("The Free plan allows 2 projects per organization.", ["Free Plan: 2 projects per organization.", "Usage is summed up across all organizations."], True),
    ("You get 2 projects per organization.", ["Limits: You can have 2 projects per organization. Bills are sent across all organizations at once."], True),
    ("The quota is 500 MB per organization.", ["The quota is 500 MB, summed up across all projects in an organization."], True),
    ("The quota is 500 MB per organization.", ["The quota of 500 MB is shared across your organization."], True),
    ("You have 100 GB of traffic per project.", ["Each project has 100 GB of traffic, counted across all regions of the project."], True),
    ("The Free plan allows 2 projects per organization.", ["Free Plan: You get two free projects across your organizations."], False),
    ("Every organization on Free gets 2 projects.", ["Free Plan: You get two free projects across all organizations."], False)])  # fmt: skip
def test_only_what_is_counted_across_all_of_them_speaks_against_a_limit_for_each(said, lines, holds):
    """The words "across all" stand in many lines that say the very same, or that speak of something else."""
    assert facts.bears(said, lines, "", HOST) is holds


def test_a_plan_with_the_word_plan_is_among_all_plans():
    """"All plans" named the plan Pro, and the gate then refused a true answer that began with "Pro Plan"."""
    for said in ("Pro Plan includes 10 GB of storage.", "Free Plan users get 10 GB of storage."):
        assert not facts.loose(said, ["All plans include 10 GB of storage."], "", HOST), said
    whole = Names(brand=("Acme",), plans=("Acme Pro Plan", "Pro Plan", "Pro", "Free"), paid=("Acme Pro Plan", "Pro Plan", "Pro"), free="Free")
    assert facts.bears("Pro has 400s.", ["Limits: Acme Pro Plan: 400s"], "", whole) and facts.bears("Acme Pro Plan has 400s.", ["Limits: Pro: 400s"], "", whole)
    assert not facts.bears("Free has 400s.", ["Limits: Acme Pro Plan: 400s, Free: 100s"], "", whole)


def test_a_figure_for_a_plan_and_above_is_no_news_if_the_page_had_it(tmp_path):
    """The sentence was cut at the word "and", and "above now allow 400s" was on no page. So a letter called an old figure new."""
    (tmp_path / "2025-01-01").mkdir()
    (tmp_path / "2025-01-01" / "limits.md").write_text("# Limits\n\nMaximum duration of a build on the Free Plan: 150s.\n\nMaximum duration of a build on paid plans: 400s.\n", encoding="utf-8")
    before = Pages("Host", tmp_path, "2025-01-01", names=HOST)
    assert facts.called_new("Pro Plan and above now allow a maximum duration of 400s.", before) and facts.no_news("Pro Plan and above allow a maximum duration of 400s.", before)
    assert facts.called_new("On the Free Plan the maximum duration of a build is still 150s; Pro Plan and above now allow 400s.", before)  # the first half says what the 400s are
    for news in ("Pro Plan and above now allow a maximum duration of 600s.", "On the Free Plan the maximum duration of a build is still 150s; Pro Plan and above now allow 600s."):
        assert not facts.called_new(news, before), news


@pytest.mark.parametrize(("old", "now", "doubt"), [
    ("You can do your own back ups with pg_dump", "Backups: Database backups are not available for download for Free Plan projects.", True),
    ("you can raise it in the dashboard", "Limits: You can configure the limits of your project in the dashboard.", True),
    ("You get a full refund.", "Billing: Payments are not refundable.", False), ("Pro has unlimited builds.", "Pro: 200 builds per hour.", False),
    ("The Free plan allows 2 projects.", "Free: 3 projects.", False), ("The new prices apply from March 1.", "The new prices apply from April 1.", False)])  # fmt: skip
def test_a_text_without_a_figure_is_out_of_date_only_if_a_line_speaks_against_it(old, now, doubt):
    assert facts.in_doubt(old, [now], "", HOST) is doubt
