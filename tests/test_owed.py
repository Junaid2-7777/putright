"""Whoever was told "I have no better answer" is owed one, and that stays on the desk until they have it. No model and no network."""
import asyncio
import json

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from test_facts import pages  # noqa: F401
from test_handover import (  # noqa: F401
    asked,
    desk,
    example_bot,
    folder,
    given,
    load,
    mine,
    more_versions,
    page,
    quiet,
    rows,
)
from test_keep import on, people  # noqa: F401

from putright import engine, facts, web
from putright.libraries import LIBRARIES
from putright.store import replaces

SILENT = "# Prices\n\nThe Pro plan costs $12 per month.\n\nAsk us how many exports your plan has.\n"
TEN = "The Free plan allows 10 exports per day."


@pytest.fixture
def taken(folder, desk, monkeypatch):  # noqa: F811
    """The number of exports leaves the page on 2 June, and the agent finds no other. begin(...) hands answers over and stops before the approval."""
    more_versions(folder, ("2026-06-02", SILENT))

    async def state(question, there, watch=None, old="", *_, **__):
        line = next((s for s in there.statements() if "allows" in s.text), None)
        if not line:
            return facts.Said(facts.CannotSay(off_topic=False, reason="The pages do not say how many exports a plan has."), [], None, [], 1, 1, settled=True, why="silent")
        return facts.Said(facts.Stated(answer=line.text, because=[1], still_true=line.text == old, changed="The number is on the page again."), [{"page": line.page, "under": line.under, "text": line.text}], None, [], 1, 1)

    async def in_other_words(*_):
        return [], None, []

    monkeypatch.setattr(engine, "correct", facts.correct)
    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "_look_again", in_other_words)

    begun = []

    def begin(*answers, then=(), collected=True):
        more_versions(folder, *then)
        begun.append(client := desk())
        client.__enter__()
        client.post("/api/answers", json=list(answers) or [given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.2")
        assert client.get("/api/desk").json()["owed"] == [], "nobody has been told anything yet"
        card = next(r for r in client.get("/api/desk").json()["repairs"] if r["approval"] == "waiting")
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        if collected:
            rows(client)
        return client

    yield begin
    for client in begun:
        client.__exit__(None, None, None)


def owed(client):
    return client.get("/api/desk").json()["owed"]


def last(client, person="ann"):
    return client.store.one("select r.*, a.status as now from repairs r join answers a on a.id=r.answer where a.person=? order by r.id desc", person)


def test_an_answer_that_was_taken_back_stays_open_on_the_desk(taken):
    client = taken()
    (one,) = owed(client)
    assert "no other figure for it" in last(client)["message"] and (one["person"], one["question"], one["answered"], one["people"], one["answers"]) == ("ann", "How many exports?", "2026-01-06", 1, 1)
    assert one["told"] and one["nearby"][0] == {"page": "Prices", "under": "Prices", "text": "Ask us how many exports your plan has."}
    del client.headers["x-desk-key"]
    assert "ann" not in client.get("/api/desk").text or owed(client)[0]["person"] == "Somebody"


def test_it_is_closed_when_a_person_writes_the_answer_however_old_it_is(taken, on):  # noqa: F811
    client = taken()
    client.post("/api/answers", json=[given(10, open=False)]).raise_for_status()  # the conversation was closed since
    on("2027-12-01")
    assert client.get(f"/api/answer/{owed(client)[0]['answer']}").json()["own"]["action"] == "tell", "said before the button is pressed"
    sent = client.post(f"/api/write/{owed(client)[0]['answer']}", json={"text": "Every plan has 7 exports per day.", "anyway": True, "by": "Kim"}).raise_for_status().json()
    assert sent["action"] == "tell" and last(client)["action_reason"] == "The last letter about this said that we have no better answer. Now there is one, so this person hears it."
    assert owed(client) == [] and "Every plan has 7 exports per day." in rows(client)[-1]["message"]
    client.post(f"/api/undo/{sent['repair']}", json={}).status_code == 409 or pytest.fail("the bot has it already")


def test_an_answer_that_was_written_by_mistake_opens_it_again(taken):
    client = taken()
    sent = client.post(f"/api/write/{owed(client)[0]['answer']}", json={"text": "Every plan has 7 exports per day.", "anyway": True}).raise_for_status().json()
    assert owed(client) == []
    client.post(f"/api/undo/{sent['repair']}", json={}).raise_for_status()
    client.post(f"/api/decline/{sent['repair']}", json={}).raise_for_status()
    assert len(owed(client)) == 1


def test_a_person_can_mark_it_as_done_and_open_it_again(taken):
    client = taken()
    number = owed(client)[0]["repair"]
    assert client.post(f"/api/owed/{number}/done", json={"by": "Kim"}).raise_for_status().json() == {"ok": True, "done": True, "answers": 1}
    assert owed(client) == [] and client.get("/api/desk").json()["events"][0]["text"].startswith("Kim marked it as done")
    client.post(f"/api/owed/{number}/done", json={"done": False}).raise_for_status()
    assert owed(client)[0]["repair"] == number
    assert client.post(f"/api/owed/{number + 1}/done", json={}).status_code == 409


def test_a_later_version_brings_the_answer(taken):
    client = taken(then=[("2026-09-01", page(6))])
    load(client, "2026.9.1")
    card = last(client)
    assert (card["status"], card["action"], card["approval"]) == ("repaired", "tell", "waiting")
    assert card["message"].startswith(f'On 6 January 2026 I told you: "{TEN}" Later I took that back and had no better answer. The pages give one now.\n\nThe Free plan allows 6 exports per day.')
    assert facts.answer_in(card["message"]) == "The Free plan allows 6 exports per day." and "Please do not rely on" not in card["message"]
    assert owed(client) == [], "it waits for a decision, so it is not on the desk twice"
    client.post(f"/api/decline/{card['id']}", json={}).raise_for_status()
    assert len(owed(client)) == 1
    client.post(f"/api/undo/{card['id']}", json={}).raise_for_status()
    client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
    assert owed(client) == [] and rows(client)[-1]["new_answer"] == "The Free plan allows 6 exports per day."


def test_the_page_says_again_what_it_had_dropped(taken):
    """They were told not to rely on it, so that it is right again is news to them."""
    client = taken(then=[("2026-09-01", page(10))])
    load(client, "2026.9.1")
    card = last(client)
    assert (card["status"], card["action"], json.loads(card["proof"])["still_true"]) == ("repaired", "tell", False)
    assert f"The pages give one now.\n\n{TEN}" in card["message"]


def test_whoever_never_got_the_letter_does_not_get_it_after_the_page_says_it_again(taken):
    client = taken(then=[("2026-09-01", page(10))], collected=False)
    load(client, "2026.9.1")
    card = last(client)
    assert (card["action"], card["approval"], json.loads(card["proof"])["still_true"]) == ("correct quietly", "approved", True)
    assert rows(client) == [] and owed(client) == []


def test_new_pages_without_an_answer_leave_it_open_and_make_no_card(taken):
    client = taken(then=[("2026-09-01", SILENT.replace("$12", "$15"))])
    before = last(client)["id"]
    load(client, "2026.9.1")
    assert (last(client)["id"], last(client)["now"], len(owed(client))) == (before, "corrected", 1)
    assert client.get("/api/desk").json()["pending"] == [] and rows(client), "the letter that took it back still holds"
    assert any(e["text"].startswith("The agent looked on the pages of 2026.9.1 for a better answer") for e in client.get("/api/desk").json()["events"])
    assert [r["verdict"] for r in client.store.rows("select verdict from results order by id desc limit 1")] == ["fine"]


def test_everybody_who_got_the_same_answer_is_on_one_line(taken):
    client = taken(given(10, "ann"), given(10, "bob"), given(10, "cat", open=False))
    (one,) = owed(client)
    assert (one["people"], one["answers"]) == (2, 3), "cat was never written to, so cat waits for nothing"
    client.post(f"/api/write/{one['answer']}", json={"text": "Every plan has 7 exports per day.", "anyway": True}).raise_for_status()
    assert {p: last(client, p)["action"] for p in ("ann", "bob", "cat")} == {"ann": "tell", "bob": "tell", "cat": "correct quietly"} and owed(client) == []


def test_an_answer_that_is_owed_is_not_deleted_for_its_age(taken, desk, on):  # noqa: F811
    client = taken()
    client.post("/api/answers", json=[given(10, open=False)]).raise_for_status()
    number = owed(client)[0]["repair"]
    on("2030-01-01", 30)
    with desk() as again:
        assert people(again) == {"ann"}
        again.post(f"/api/owed/{number}/done", json={}).raise_for_status()
    with desk() as again:
        assert people(again) == set()


def nothing(why, reason="The pages do not say how many exports a plan has."):
    async def state(*_, **__):
        return facts.Said(facts.CannotSay(off_topic=False, reason=reason), [], None, [], 1, 1, settled=why == "silent", why=why)
    return state


def test_the_model_is_back_and_there_is_no_better_answer(taken, monkeypatch):
    """The card that said "The AI model could not be reached" stayed for good, and each Carry on asked the model again."""
    client, state = taken(then=[("2026-09-01", SILENT.replace("$12", "$15"))]), facts.state
    monkeypatch.setattr(facts, "state", nothing("no model", "The AI model could not be reached."))
    load(client, "2026.9.1")
    assert last(client)["status"] == "needs a person" and client.get("/api/desk").json()["can_carry_on"]
    monkeypatch.setattr(facts, "state", state)
    client.post("/api/carry-on").raise_for_status()
    seen = quiet(client)
    assert (last(client)["status"], last(client)["now"], len(owed(client))) == ("taken back", "corrected", 1) and not seen["can_carry_on"]
    assert seen["events"][0]["text"].endswith("for a better answer than the one that was taken back, and found none.")


def test_a_better_answer_is_sent_back_and_nothing_takes_its_place(taken, monkeypatch):
    """The proposal that a person had called wrong stayed on the desk as if nothing had happened."""
    client = taken(then=[("2026-09-01", page(6))])
    load(client, "2026.9.1")
    monkeypatch.setattr(facts, "state", nothing("silent"))
    client.post(f"/api/again/{last(client)['id']}", json={"note": "That is about another plan."}).raise_for_status()
    seen = quiet(client)
    assert (last(client)["approval"], last(client)["now"], len(owed(client))) == ("declined", "corrected", 1) and not seen["can_carry_on"]
    assert seen["events"][0]["text"].endswith("and found none. The proposal that you sent back is closed.") and rows(client)


@pytest.mark.parametrize("collected", [False, True])
def test_a_better_answer_is_declined_and_the_letter_before_it_still_goes_out(taken, collected):
    client = taken(then=[("2026-09-01", page(6))], collected=collected)
    load(client, "2026.9.1")
    client.post(f"/api/decline/{last(client)['id']}", json={}).raise_for_status()
    assert last(client)["now"] == "corrected" and [(r["kind"], r["send"]) for r in rows(client)] == [("taken back", True)] and len(owed(client)) == 1


def test_nobody_is_owed_for_a_letter_that_never_reached_them(taken):
    """"The last letter about this said that we have no better answer" was not so, and it went to people however long ago they had asked."""
    client = taken(then=[("2026-09-01", page(6))], collected=False)
    assert owed(client)[0]["told"] == "", "no bot has taken it along yet"
    client.post("/api/answers", json=[given(10, open=False)]).raise_for_status()
    load(client, "2026.9.1")
    assert last(client)["action"] == "correct quietly" and "last letter" not in last(client)["action_reason"]


def test_the_bot_says_again_what_was_taken_back_and_is_right_again(taken):
    """cat got no letter, so the page confirms the answer by itself. The bot had dropped it, and was never told."""
    client = taken(given(10, "ann"), given(10, "cat", day="2026-01-07", open=False), then=[("2026-09-01", page(10))])
    seen = max(r["number"] for r in rows(client))
    load(client, "2026.9.1")
    assert [(r["person"], r["kind"], r["send"], r["new_answer"]) for r in rows(client, seen)] == [("cat", "corrected", False, TEN)]


def test_a_correction_that_was_taken_back_is_quoted_as_a_correction(taken):
    """The letter said "On 6 January 2026 I told you: 6 exports". It was the correction of June that said so."""
    client = taken(then=[("2026-09-01", page(6)), ("2026-10-01", SILENT), ("2026-11-01", page(8))])
    for version in ("2026.9.1", "2026.10.1", "2026.11.1"):
        load(client, version)
        client.post(f"/api/approve/{last(client)['id']}", json={}).raise_for_status()
        rows(client)
    assert last(client)["message"].startswith('On 6 January 2026 I answered you. My correction said: "The Free plan allows 6 exports per day." Later I took that back and had no better answer. The pages give one now.\n\nThe Free plan allows 8')


def test_the_agent_knows_that_the_answer_was_taken_back(monkeypatch, pages):  # noqa: F811
    """It was told that a person calls the answer wrong, and nobody had."""
    told = []

    def respond(messages, info):
        told.append(info.instructions)
        return ModelResponse(parts=[ToolCallPart("cannot_say", {"off_topic": False, "reason": "The pages do not say it."})])

    monkeypatch.setattr(facts, "PAUSE", 0)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    asyncio.run(facts.state("How many images may I keep?", pages[0], old="You may keep 10 images.", owed=True))
    assert facts.OWED in told[0] and facts.DOUBTED not in told[0]


PRO, PRO_NOW = "The Pro plan costs $12 per month.", "The Pro plan costs $15 per month."


@pytest.fixture
def long_answer(taken, folder, desk, monkeypatch):  # noqa: F811
    """ann got an answer of two parts. The number of exports leaves the page, later the price changes, and then the number of exports is back."""
    more_versions(folder, ("2026-09-01", SILENT.replace("$12", "$15")), ("2026-10-01", page(6).replace("$12", "$15")))
    line = lambda text: {"page": "Prices", "under": "Prices", "text": text}  # noqa: E731
    state = facts.state

    async def of_this_part(question, there, watch=None, old="", *more, **others):
        if PRO not in old:
            return await state(question, there, watch, old, *more, **others)
        return facts.Said(facts.Stated(answer=PRO_NOW, because=[1], changed="It costs more."), [line(PRO_NOW)], None, [], 1, 1)

    monkeypatch.setattr(facts, "state", of_this_part)
    with desk() as client:
        parts = [{"said": x, "standing": "fine", "lines": [line(x)]} for x in (TEN, PRO)]
        client.store.add_answer(id="ann", source="file", person="ann", question="How many exports, and what does Pro cost?", body=f"{TEN} {PRO}", answered="2026-01-06", release="2026.1.5", check_kind="pages",
                                check={"lines": [line(TEN), line(PRO)], "parts": parts}, thread_open=True, status="fine")  # fmt: skip
        yield client


def approve_last(client):
    client.post(f"/api/approve/{last(client)['id']}", json={}).raise_for_status()


def bot_after(client, said):
    """What the example bot says to the next person who asks the same."""
    bot = example_bot()
    bot.answers = {"How many exports, and what does Pro cost?": said}
    for r in rows(client):
        bot.replace(r["question"], r["old_answer"], r["new_answer"], r["part"])
    return next(iter(bot.answers.values()))


@pytest.mark.parametrize("collected", [False, True])
def test_a_part_that_was_taken_back_stays_open_when_another_part_is_corrected(long_answer, collected):
    """The letter about the exports was dropped if no bot had taken it along, and the line on the desk went away although nobody had given them a number."""
    client = long_answer
    load(client, "2026.6.2")
    approve_last(client)
    assert json.loads(last(client)["proof"])["part"] == TEN and bot_after(client, f"{TEN} {PRO}") == PRO, "the bot keeps the part that is right"
    client.store.write("update deliveries set collected=null") if not collected else None
    client.store.write("update answers set thread_open=0")
    load(client, "2026.9.1")
    assert last(client)["action"] == "correct quietly" and "last letter" not in last(client)["action_reason"], "this is about the price, and nobody waits for that"
    approve_last(client)
    assert [(r["kind"], r["part"], r["send"]) for r in rows(client)] == [("taken back", TEN, True), ("corrected", PRO, False)] and len(owed(client)) == 1


def test_the_better_answer_for_a_part_leaves_the_other_parts_alone(long_answer, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(6)), ("2026-10-01", page(6).replace("$12", "$15")))
    client = long_answer
    load(client, "2026.6.2")
    approve_last(client)
    rows(client)
    load(client, "2026.9.1")
    card = last(client)
    assert card["action"] == "tell" and card["message"].startswith(f'On 6 January 2026 I told you, in part: "{TEN}" Later I took that back and had no better answer. The pages give one now.')
    approve_last(client)
    assert owed(client) == [] and [(r["kind"], r["part"]) for r in rows(client)] == [("corrected", TEN)]
    load(client, "2026.10.1")
    assert last(client)["id"] != card["id"] and PRO_NOW in last(client)["message"], "the price is still watched"


def test_the_example_bot_puts_the_new_words_where_a_part_was_taken_back():
    bot = example_bot()
    bot.answers = {"?": f"{TEN} {PRO}", "Another one": "Something newer."}
    bot.replace("?", f"{TEN} {PRO}", "", TEN)
    bot.replace("?", f"{TEN} {PRO}", "The Free plan allows 6 exports per day.", TEN)
    assert bot.answers == {"?": f"The Free plan allows 6 exports per day. {PRO}", "Another one": "Something newer."}


@pytest.mark.parametrize(("later", "gone"), [({"still_true": True}, True), ({"same_for_them": "It does not matter."}, True), ({"parts": []}, True)])
def test_a_letter_that_takes_back_what_is_right_again_does_not_go_out(later, gone):
    assert replaces(later, {"taken_back": True}) is gone
    assert replaces({"still_true": True}, {}) is False


def test_a_letter_about_code_names_a_person_if_the_operator_says_how_to_reach_one(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setenv("PUTRIGHT_CONTACT", "help@service.example")
    from putright.letters import ask
    from putright.shared import Shared

    here = Shared(None, web.create(tmp_path / "code.db", library="llama-index").state.store, "llama-index", tmp_path / "traces.jsonl", False, True)
    assert ask(here.lab("0.13.0"), instead=True) == ["Please ask a person instead: help@service.example"] and LIBRARIES["llama-index"].contact == ""
