"""The desk's decisions come back as advice when the agent answers something alike. No model and no network."""
import asyncio
import importlib.util
import json
import re
import time
from pathlib import Path

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.models.function import FunctionModel
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, rows  # noqa: F401

from putright import engine, facts, lessons, questions
from putright.pages import Pages
from putright.store import Store


@pytest.fixture
def advised(folder, monkeypatch):  # noqa: F811
    """What the agent was told about earlier decisions, once for each correction it wrote."""
    told, write = [], engine.correct

    async def correct(*args, lessons=(), **more):
        told.append(lessons)
        return await write(*args, **more)

    monkeypatch.setattr(engine, "correct", correct)
    return told


def one_broken(client, *answers):
    client.post("/api/answers", json=[*answers]).raise_for_status()
    quiet(client)
    return load(client, "2026.6.1")["repairs"]


def later(client, question, who="zoe"):
    """Somebody else asks something and got the old figure."""
    client.post("/api/answers", json=[given(10, who, question=question)]).raise_for_status()
    return next(r for r in quiet(client)["repairs"] if r["person"] == who)


def proof(client, repair):
    return json.loads(client.store.one("select proof from repairs where id=?", repair)["proof"])


def test_a_reason_for_declining_reaches_the_next_repair(desk, advised):  # noqa: F811
    with desk() as client:
        (card,) = one_broken(client, given(10, "ann", question="How many exports does the Free plan allow?"))
        assert advised == [()]
        client.post(f"/api/decline/{card['id']}", json={"reason": "Always say when the count resets."}).raise_for_status()
        assert client.store.one("select text from events where kind='decided'")["text"] == "A person declined a repair: Always say when the count resets."
        other = later(client, "What does the Free plan allow in exports?")
        assert len(advised[1]) == 1 and "they declined this answer" in advised[1][0] and "Always say when the count resets." in advised[1][0] and "allows 5 exports" in advised[1][0]
        assert "How many exports does" not in advised[1][0] and "ann" not in advised[1][0] and "On 6 January" not in advised[1][0]
        (kept,) = proof(client, other["id"])["lessons"]
        assert (kept["kind"], kept["said"]) == ("declined", "Always say when the count resets.")
        later(client, "Do you sell stickers?", "tom")
        assert advised[2] == ()


def test_a_decline_without_a_reason_teaches_nothing(desk, advised):  # noqa: F811
    with desk() as client:
        (card,) = one_broken(client, given(10, "ann"))
        client.post(f"/api/decline/{card['id']}").raise_for_status()
        assert client.store.rows("select 1 from lessons") == [] and client.store.one("select text from events where kind='decided'")["text"] == "A person declined a repair."


def test_changed_words_are_a_lesson_until_the_approval_is_undone(desk, advised):  # noqa: F811
    with desk() as client:
        (card,) = one_broken(client, given(10, "ann", question="How many exports does the Free plan allow?"))
        words = client.get(f"/api/answer/{card['answer']}").json()["repairs"][0]["message"]
        client.post(f"/api/approve/{card['id']}", json={"message": "Hi Ann,\n\n" + words.replace("allows 5 exports per day.", "gives you 5 exports per day.", 1)}).raise_for_status()
        (kept,) = client.get("/api/lessons").json()
        assert (kept["kind"], kept["given"], kept["said"]) == ("reworded", "The Free plan allows 5 exports per day.", "The Free plan gives you 5 exports per day.")
        client.post(f"/api/undo/{card['id']}").raise_for_status()
        assert client.get("/api/lessons").json() == []


def test_only_the_day_or_a_greeting_changed_is_no_lesson(desk, advised):  # noqa: F811
    with desk() as client:
        (card,) = one_broken(client, given(10, "ann"))
        words = client.get(f"/api/answer/{card['answer']}").json()["repairs"][0]["message"]
        client.post(f"/api/approve/{card['id']}", json={"message": "Hi Ann,\n\n" + words}).raise_for_status()
        assert client.get("/api/lessons").json() == []


def test_a_note_an_own_answer_and_a_doubt_are_kept_once_for_all_twins(desk, advised):  # noqa: F811
    with desk() as client:
        cards = one_broken(client, *(given(10, who, question="How many exports are there?") for who in ("ann", "bob")), given(10, "cat", question="How many for me?"))
        two, one = sorted(cards, key=lambda r: -r["people"])
        client.post(f"/api/again/{two['id']}", json={"note": "Say it shorter."}).raise_for_status()
        for _ in range(300):
            if not client.get("/api/desk").json()["work"]["again"]:
                break
            time.sleep(0.02)
        assert advised[-1] == (), "the note itself is given to the agent another way"
        client.post(f"/api/write/{one['answer']}", json={"text": "The Free plan allows 5 exports per day."}).raise_for_status()
        assert [(r["kind"], r["said"]) for r in client.get("/api/lessons").json()] == [("written", "The Free plan allows 5 exports per day."), ("sent back", "Say it shorter.")]
        client.post("/api/lessons/1/forget").raise_for_status()
        assert [r["kind"] for r in client.get("/api/lessons").json()] == ["written"]


def test_what_was_decided_about_the_same_answer_comes_first_and_two_are_enough():
    store = Store()
    for n, (answer, question) in enumerate([("a", "What about refunds?"), ("b", "How many exports on the Free plan?"), ("c", "Exports of the Free plan per day?"), ("d", "Free plan exports"), ("e", "Where do I log in?")]):
        lessons.learn(store, lessons.DECLINED, answer, question, "Five.", f"Reason {n}.", n)
    found = lessons.closest(store, "How many exports does the Free plan have?", "a")
    assert [r["said"] for r in found if r["said"] == "Reason 0."] and len(found) == 2 and "Reason 4." not in str(found)
    assert [r["said"] for r in lessons.closest(store, "How many exports does the Free plan have?", note="Reason 3.")] and "Reason 3." not in str(lessons.closest(store, "How many exports does the Free plan have?", note="Reason 3."))


def test_everyday_words_do_not_make_two_questions_alike():
    store = Store()
    lessons.learn(store, lessons.DECLINED, "a", "How much does it cost and what do I get for that?", "Five.", "Name the price.")
    assert lessons.closest(store, "How much memory does that Worker have, and what can I do with it?") == []


def test_only_the_changed_sentences_are_kept():
    before, after = "You get 5 a day. The count resets at midnight. Unused ones are lost.", "You get 5 a day. It starts again at midnight UTC. Unused ones are lost."
    assert lessons.what_changed(before, after) == ("The count resets at midnight.", "It starts again at midnight UTC.")


def test_a_long_lesson_is_cut_and_quotes_stay_whole():
    (text,) = lessons.for_the_agent([{"at": "2026-12-24T10:00:00+00:00", "kind": "declined", "given": 'He said "no". ' * 100, "said": "Shorter."}])
    assert text.startswith("On 24 December 2026 they declined this answer: ") and len(text) < 700 and text.count('"') == 4


def test_a_first_answer_gets_them_too_and_says_which(desk, monkeypatch):  # noqa: F811
    told = []

    async def state(question, pages, watch=None, lessons=(), **_):
        told.append(lessons)
        (number,) = [i for i, s in enumerate(pages.statements()) if "exports" in s.text]
        line = pages.statements()[number]
        return facts.Said(facts.Stated(answer=line.text, because=[number]), [{"page": line.page, "under": line.under, "text": line.text}], None, [], 1, 1)

    monkeypatch.setattr(questions, "state", state)
    with desk(on="2026.6.1") as client:
        lessons.learn(client.store, lessons.CALLED_WRONG, "x", "How many exports on the Free plan?", "Ten.", "Say that it is per day.")
        client.get("/api/me")
        client.post("/api/ask", json={"question": "How many exports are on the Free plan?"}).raise_for_status()
        for _ in range(300):
            if found := client.get("/api/me").json()["answers"]:
                break
            time.sleep(0.02)
        assert "Say that it is per day." in told[0][0]
        kept = json.loads(client.store.one("select check_data from answers where id=?", found[0]["id"])["check_data"])["lessons"]
        assert [k["said"] for k in kept] == ["Say that it is per day."]


def test_they_reach_the_prompt_of_the_page_agent(folder, monkeypatch):  # noqa: F811
    seen = []

    def respond(messages, info):
        seen.append(str(messages))
        raise ModelHTTPError(500, "none")

    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(respond))
    asyncio.run(facts.state("How many exports?", Pages("Svc", folder, "2026.6.1"), lessons=("On 1 May 2026 they said: Name the plan.",)))
    assert "On 1 May 2026 they said: Name the plan." in seen[0] and "It is no source for a fact" in seen[0]


@pytest.fixture
def script():
    found = importlib.util.spec_from_file_location("measure_lessons", Path(__file__).parents[1] / "scripts/measure_lessons.py")
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    return module


def test_the_measurement_asks_for_what_the_pages_say(script, monkeypatch):
    """Without a model: each lesson is found by its question, and what a right answer has to say stands on the page."""
    monkeypatch.chdir(Path(__file__).parents[1])
    for case in script.CASES:
        assert [r["said"] for r in script.lesson_for(case)] == [case["said"]], case["ask"]
        text = "\n".join(s.text for s in script.newest(case["pages"]).statements())
        assert re.search(case["right"], text) and re.search(case.get("followed", "."), text, re.I), case["ask"]


def test_the_measurement_says_that_it_needs_a_key(script, monkeypatch):
    monkeypatch.delenv("ADAPTION_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="no key is set"):
        asyncio.run(script.main())
