"""Faults that a second reader found in the desk, the letters and what a bot collects. No model and no network."""
import importlib.util
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, rows  # noqa: F401
from test_lessons import advised  # noqa: F401
from test_objections import letters, told  # noqa: F401
from test_questions import ask, nobody_knows  # noqa: F401

from putright import engine, facts
from putright.decide import QUIET, TELL, decide
from putright.forget import forget
from putright.libraries import LIBRARIES, from_pages
from putright.outbox import clean, for_somebody_else, without_salutation
from putright.questions import REPLACED, STAYS_AS_IT_IS
from putright.store import today

FIVE = "The Free plan allows 5 exports per day."
HOW, ALIKE = "How many exports does the Free plan allow?", "What does the Free plan allow in exports?"
OPENING = "On 6 January 2026 I gave you an answer that is out of date.\n\n"


def two(client, **more):
    """Two customers with the same outdated answer, and the one card for both."""
    client.post("/api/answers", json=[given(10, "ann", "2026-01-06", **more), given(10, "bob", "2026-02-17", **more)]).raise_for_status()
    (card,) = quiet(client)["repairs"]
    return card


def approve_all(client):
    for r in client.store.rows("select id from repairs where approval='waiting'"):
        client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()


# Whoever is greeted is one person


@pytest.mark.parametrize("greeting", ["Hi Ann,\n\n", "Hello there,\n\n", "Dear Ms. Lopez,\n", "Hey! ", "Hi Élodie,\n\n", "Ann,\n\n", "Good morning Ann Lee,\n\n", "Dear Sir or Madam,\n\n", "Hi Ann - ", "Hello,\r\n\r\n", "Hi, Ann!\n\n", "Dear Customer: "])
def test_a_greeting_is_no_part_of_an_answer(greeting):
    assert without_salutation(greeting + FIVE) == FIVE
    assert clean(greeting + OPENING + FIVE, "", True, "2026-01-06") == FIVE


@pytest.mark.parametrize("text", ["Hi-res exports are limited.\n\nMore.", "Hello World is what it prints.", "Yes,\n\nyou can.", "No,\nyou cannot.", "Dear customers pay more than others.", "Hierarchies are allowed.", "Hey apps are fine",
                                  "Docker Personal, Pro and Team have it.", "High limits,\nlow prices", "Free, Pro\nand Team", "Hello,", "Hi Ann,", "Hello 5 exports a day are free,\n\nMore", OPENING + FIVE])  # fmt: skip
def test_what_only_begins_like_a_greeting_stays(text):
    assert without_salutation(text) == text


@pytest.mark.parametrize("greeting", ["Hi Ann,\n\n", "Ann,\n\n", "Good morning Ann Lee,\n\n"])
def test_another_person_is_not_greeted_by_the_first_ones_name(greeting):
    assert for_somebody_else(greeting + FIVE) == f"Hello,\n\n{FIVE}"


@pytest.mark.parametrize("greeting", ["Hello,\n\n", "Hello there!\n", "Hi all, ", "Dear Sir or Madam,\n\n", "Dear customers,\n", "Hi Team,\n", ""])
def test_a_greeting_for_anybody_stays(greeting):
    assert for_somebody_else(greeting + FIVE) == greeting + FIVE


@pytest.mark.parametrize("opening", ["On 6 January 2026 we told you an old figure, sorry.\n\n", "Sorry, on 6 January 2026 we gave you a wrong figure. ", "We made a mistake.\n\n" + OPENING, "Hello there, on 6 January 2026 I gave you an answer that is out of date.\n\n"])
def test_a_first_sentence_in_other_words_does_not_reach_the_bot(opening):
    assert clean(opening + FIVE + "\n\nWhat changed: It is 5 now.\n\nThe page, as it stood on 1 June 2026, says:\n\n> Five.\n\nA person changed the wording of this message.", "", True, "2026-01-06") == FIVE


def test_the_name_in_an_edited_letter_reaches_one_person(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        card = two(client)
        shown = client.store.one("select a.person, r.message from repairs r join answers a on a.id=r.answer where r.id=?", card["id"])
        client.post(f"/api/approve/{card['id']}", json={"message": f"Hi {shown['person'].title()},\n\n{shown['message']}"}).raise_for_status()
        found = {r["person"]: r for r in rows(client)}
        assert found[shown["person"]]["message"].startswith(f"Hi {shown['person'].title()},")
        (other,) = found.keys() - {shown["person"]}
        assert found[other]["message"].startswith("Hello,\n\nOn ") and shown["person"].title() not in found[other]["message"]
        assert {r["new_answer"] for r in found.values()} == {FIVE}


def test_the_name_in_a_persons_own_answer_reaches_nobody_else(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        card = two(client)
        assert client.post(f"/api/write/{card['answer']}", json={"text": f"Hi Ann,\n\n{FIVE}"}).json()["answers"] == 2, "and a name is no reason to warn"
        assert not any("Ann" in r["message"] + r["new_answer"] for r in rows(client)) and {r["new_answer"] for r in rows(client)} == {FIVE}


# What a customer reads is true, and nothing goes out that no longer holds


def test_a_letter_that_a_newer_page_overtook_is_not_handed_to_a_channel(desk, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk(on="2026.6.1") as client:
        two(client)
        approve_all(client)
        numbers = [r["number"] for r in rows(client)]
        assert client.post("/api/sent", json={"numbers": numbers[:1], "channel": "bot"}).json() == {"yours": numbers[:1], "others": [], "outdated": []}
        load(client, "2026.9.1")
        assert client.post("/api/sent", json={"numbers": numbers, "channel": "bot"}).json() == {"yours": [], "others": [], "outdated": numbers}
        assert client.post("/api/sent", json={"numbers": numbers[:1], "channel": "bot", "sent": False}).json() == {"yours": [], "others": [], "outdated": []}, "one that failed is given back all the same"


def test_a_letter_held_back_at_the_last_moment_is_handed_out_later(desk, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(5) + "\nSupport answers by e-mail.\n"), ("2026-10-01", page(4)))
    with desk(on="2026.6.1") as client:
        two(client)
        approve_all(client)
        numbers = [r["number"] for r in rows(client)]
        client.store.put("found", "2026.10.1")
        assert client.post("/api/sent", json={"numbers": numbers, "channel": "bot"}).json()["outdated"] == numbers
        client.store.put("found", "2026.9.1")
        again = client.get("/api/corrections", params={"after": max(numbers)}).json()
        assert {r["person"] for r in again} == {"ann", "bob"} and min(r["number"] for r in again) > max(numbers)
        assert client.post("/api/sent", json={"numbers": [r["number"] for r in again], "channel": "bot"}).json()["outdated"] == []


def test_a_withdrawal_waits_when_the_page_says_the_old_thing_again(desk, folder, monkeypatch):  # noqa: F811
    async def silent(answer, check, gone, after, on, published, *_, **__):
        proof = {"kind": "pages", "release": after.version, "lines": [], "taken_back": True, "was": check["lines"]}
        return {"method": "agent", "status": "taken back", "code": "", "message": facts.withdrawn(answer["body"], gone, on, published), "reason": "", "steps": [], "proof": proof}

    monkeypatch.setattr(engine, "correct", silent)
    more_versions(folder, ("2026-06-01", "# Prices\n\nThe Pro plan costs $12 per month.\n"), ("2026-09-01", page(10)))
    with desk(on="2026.1.5") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        approve_all(client)
        client.store.put("found", "2026.9.1")
        assert rows(client) == [], "found, and not tested yet"
        client.store.put("found", "")
        assert [r["kind"] for r in rows(client)] == ["taken back"]
        client.store.write("update deliveries set collected=null")
        load(client, "2026.9.1")
        assert rows(client) == [], "tested"


def test_the_old_answer_given_once_more_after_the_letter_is_told_too(desk):  # noqa: F811
    day = lambda n: str(today() - timedelta(days=n))  # noqa: E731
    with desk(on="2026.6.1") as client:
        for answered, gone, action in ((9, None, TELL), (7, 5, QUIET), (2, 5, TELL)):
            client.post("/api/answers", json=[given(10, "ann", day(answered))]).raise_for_status()
            quiet(client)
            last = client.store.one("select id, action from repairs order by id desc")
            assert last["action"] == action, f"answered {answered} days ago"
            if gone is None:
                client.post(f"/api/approve/{last['id']}", json={}).raise_for_status()
                rows(client)
                client.store.write("update deliveries set sent=?, collected=?", day(5), day(5))


@pytest.mark.parametrize("thread_open,says", [(None, False), (False, True)])
def test_nobody_is_told_that_a_conversation_is_closed_if_nobody_said_so(thread_open, says):
    choice = decide(status="broken", repaired=False, answered=today() - timedelta(days=400), today=today(), thread_open=thread_open, told_before=False)
    assert ("closed" in choice.reason) == says and "can wait" in choice.reason


# One decision is about everybody with the same answer


# Who may read what, and what an address may hold


# The agent and the bot
