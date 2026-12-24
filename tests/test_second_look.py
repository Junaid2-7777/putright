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


# One decision is about everybody with the same answer


# Who may read what, and what an address may hold


# The agent and the bot
