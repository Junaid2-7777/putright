"""Answers without code: pages cut into statements, the gate that holds no model, and the loop from question to correction."""
import asyncio
import json
import sys
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from putright import facts, tie, web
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


def test_a_second_correction_does_not_blame_the_first_answer():
    lines = [{"page": "Limits", "under": "Limits", "text": ROW}]
    said = facts.Said(facts.Stated(answer="The limit is 200 per 6 hours.", because=[1], changed="It was 40 per hour."), lines, None, [], 1, 1)
    told_before = facts.corrected(said, lines, "1 May 2025", "1 June 2025", earlier="told")
    assert told_before.startswith("On 1 May 2025 I gave you an answer, and later I corrected it. That correction is out of date.") and "When I corrected it, it said:" in told_before
    assert "When I answered" not in facts.corrected(said, lines, "1 May 2025", "1 June 2025", earlier="quiet")
    assert "later I corrected it" in facts.withdrawn("Old.", lines, "1 May 2025", "1 June 2025", earlier="told") and "It stood on this" not in facts.withdrawn("Old.", lines, "1 May 2025", "1 June 2025", earlier="quiet")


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
    assert not facts.names_only_past_days("The new limits take effect on March 1, 2027.", on) and not facts.names_only_past_days("Docker Pro includes 200 minutes.", on)
    assert not facts.names_only_past_days("From March 1, 2025 you can pull 40 images per hour.", on)


def test_a_note_on_what_changed_never_holds_up_a_good_answer(monkeypatch, pages):
    """Refused once, then left out: the message shows the old lines and the new ones anyway."""
    good = {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "It was 70 pulls per hour."}
    asked = script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", good), marks=Marks(supported=True, answers_it=True))
    gone = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025"))
    assert row["status"] == "repaired" and len(asked) == 3 and "70" not in row["message"] and "What changed" not in row["message"]
    assert answer_in(row["message"]) == good["answer"] and [s["step"] for s in row["steps"]] == ["search", "proof", "left out", "proof"]


def test_a_line_from_a_page_without_a_name_starts_with_its_heading():
    assert facts.quoted([{"page": "", "under": "Pulls", "text": "Ten."}, {"page": "", "under": "", "text": "Two."}]) == "> Pulls: Ten.\n>\n> Two."


def script(monkeypatch, *calls, marks=None):
    """The page agent replies with these calls, in order, and the last one repeats. The second model gives these marks, or in order if it is a list."""
    asked = []

    def respond(messages, info):
        name, arguments = calls[min(len(asked), len(calls) - 1)]
        asked.append(name)
        if name == "down":
            raise ModelAPIError("model", "down")
        return ModelResponse(parts=[ToolCallPart(name, arguments)])

    async def second(*_):
        return marks.pop(0) if isinstance(marks, list) else marks

    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    monkeypatch.setattr(facts, "mark", second)
    return asked


FREE = {"answer": "The Free plan allows 40 pulls per hour.", "because": [1]}


def test_a_made_up_number_never_leaves(monkeypatch, pages):
    asked = script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE | {"answer": "The Free plan allows 50 pulls per hour."}), ("stated", FREE))
    said = asyncio.run(state("How many pulls are free?", pages[0]))
    assert said.result.answer == FREE["answer"] and len(asked) == 3 and [s["ok"] for s in said.steps] == [True, False, True]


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
    began = time.time()
    facts.loose("Free " + "the " * 40 + "zebra Pro plan allows 10 pulls per hour.", [ROW], "", Names(plans=("Free", "Pro")))
    assert time.time() - began < 2


def test_a_message_only_speaks_of_what_the_person_received(monkeypatch, pages):
    gone = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
    row = {"question": "How many pulls are free?", "body": "The Free plan allows 40 pulls per hour.", "original_body": "The Free plan allows 9 pulls per hour."}

    def fix(told):
        script(monkeypatch, ("search", {"words": "free pulls"}), ("cannot_say", {"off_topic": False, "reason": "Gone."}))
        return asyncio.run(facts.correct(row, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025", last_told=told))["message"]

    assert "later I corrected it" not in fix("") and "> The Free plan allows 9 pulls" in fix(""), "nothing had reached them, so they still hold the first answer"
    assert "> The Free plan allows 20 pulls" in fix("On 1 May 2025 I gave you an answer that is out of date.\n\nThe Free plan allows 20 pulls per hour.\n\nThe page, as it stood on 1 May 2025, says:\n\n> x")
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
    assert "> The Free plan allows 40 pulls per hour." in row["message"] and "I have no better answer" in row["message"] and "unicorn" not in row["message"]
    assert "You can look for yourself" not in row["message"], "service.json names no address here"
    assert facts.withdrawn("Old.", gone, "1 May 2025", "1 June 2025", where=("https://a.example/b/",)).endswith("You can look for yourself: https://a.example/b/")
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
    with TestClient(web.create(tmp_path / "ledger.db", library="docker-hub"), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key

        def until(ready):
            for _ in range(600):  # the first use of Future AGI's kit takes a while to load on a busy computer
                if found := ready():
                    return found
                time.sleep(0.05)
            raise AssertionError("it never came")

        client.post("/api/ask", json={"question": "How many pulls does the Free plan allow?"}).raise_for_status()
        first = until(lambda: client.get("/api/me").json()["answers"])[0]
        assert "40 pulls per hour" in first["body"] and "> Limits, Pulls: Plan: Free." in first["body"]
        client.post("/api/release", json={"version": "2025.6.1"}).raise_for_status()
        fixed = until(lambda: client.get("/api/desk").json()["repairs"])[0]
        repair = client.get(f"/api/answer/{fixed['answer']}").json()["repairs"][0]
        assert repair["status"] == "repaired" and repair["action"] == "tell" and "It was 40 pulls per hour." in repair["message"]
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
    with TestClient(web.create(tmp_path / "ledger.db", library="docker-hub", answers=file), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        for _ in range(100):
            desk = client.get("/api/desk").json()
            if desk["repairs"] and not desk["work"]["running"]:
                break
            time.sleep(0.05)
        ann, bo, cy = (c["id"] for c in desk["cells"])  # oldest first
        assert {c["id"]: c["status"] for c in desk["cells"]} == {ann: "fine", bo: "broken", cy: "unknown"}
        repair = client.get(f"/api/answer/{bo}").json()["repairs"][0]
        assert repair["action"] == "tell" and "was wrong." in repair["message"] and "When I answered" not in repair["message"]
        assert answer_in(repair["message"]) == "The Free plan allows 40 pulls per hour."
        assert client.get("/api/outbox.csv").text.count("\n") == 1, "nothing leaves before a person approves"
        client.post(f"/api/approve/{repair['id']}", json={}).raise_for_status()
        out = client.get("/api/outbox.csv").text
        assert "bo," in out and "was wrong." in out and "ann," not in out
        client.post("/api/release", json={"version": "2025.6.1"}).raise_for_status()
        for _ in range(100):
            desk = client.get("/api/desk").json()
            if desk["release"] == "2025.6.1" and not desk["work"]["running"]:
                break
            time.sleep(0.05)
        assert next(c["status"] for c in desk["cells"] if c["id"] == cy) == "unknown", "it never stood on the page, so a new page does not clear it"


def test_a_file_with_a_wrong_column_or_date_is_refused(tmp_path):
    file = tmp_path / "past.csv"
    for text, said in (("question,answer\na,b\n", "date"), ("question,answer,date\na,b,21/05/2025\n", "line 2"), ("question,answer,date\n", "empty")):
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
