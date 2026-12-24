"""Is the conversation still going on? A bot may say so, say so later, or not at all. No model and no network."""
import asyncio
import threading
from datetime import date, timedelta

import pytest
from test_handover import asked, desk, folder, given, quiet, rows  # noqa: F401

from putright import engine
from putright.decide import QUIET, TELL, decide
from putright.store import Store, today
from putright.tie import read

LONG_AGO, LATELY = (today() - timedelta(days=681)).isoformat(), (today() - timedelta(days=3)).isoformat()


def unknown(person, day):
    row = given(77, person, day)
    del row["open"]
    return row


def cards(client):
    return {r["person"]: (r["action"], r["action_reason"]) for r in client.store.rows("select a.person, r.action, r.action_reason from repairs r join answers a on a.id=r.answer")}


def test_if_nobody_says_whether_it_is_open_only_the_age_counts(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[unknown("long ago", LONG_AGO), unknown("lately", LATELY)]).raise_for_status()
        quiet(client)
        found = cards(client)
        assert {who: action for who, (action, _) in found.items()} == {"long ago": QUIET, "lately": TELL}
        assert "nobody said whether the conversation is still open" in found["long ago"][1] and "closed" not in found["long ago"][1]


@pytest.mark.parametrize(("first", "then", "expected"), [(True, False, QUIET), (False, True, TELL), (None, True, TELL), (True, None, TELL)])
def test_a_second_report_changes_who_will_hear(desk, first, then, expected):  # noqa: F811
    """The card waits already. A report that says nothing about it changes nothing."""
    body = given(77, "ann", LONG_AGO)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[body | {"open": first}]).raise_for_status()
        quiet(client)
        said = client.post("/api/answers", json=[body | {"open": then}]).json()
        assert said == {"taken": 0, "known": 1, "without_code": 0, "updated": int(then is not None)}
        assert cards(client)["ann"][0] == expected and len(client.store.rows("select 1 from answers")) == 1
        for r in client.store.rows("select id from repairs"):
            client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
        assert [r["send"] for r in rows(client)] == [expected == TELL]


def test_a_report_that_comes_while_the_agent_works_counts_too(desk, monkeypatch):  # noqa: F811
    go, begun, write = threading.Event(), threading.Event(), engine.correct

    async def correct(*args):
        begun.set()
        await asyncio.to_thread(go.wait, 10)
        return await write(*args)

    monkeypatch.setattr(engine, "correct", correct)
    body = given(77, "ann", LONG_AGO)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[body]).raise_for_status()
        assert begun.wait(10)
        client.post("/api/answers", json=[body | {"open": False}]).raise_for_status()
        go.set()
        quiet(client)
        assert cards(client)["ann"][0] == QUIET


def test_a_conversation_can_be_closed_weeks_later_without_naming_the_day(desk):  # noqa: F811
    """The example bot reports an answer when it gives it, and once more when the conversation is over. It never sends a day."""
    said = given(77, "ann", LONG_AGO)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[said]).raise_for_status()
        quiet(client)
        closing = {k: v for k, v in said.items() if k != "date"} | {"open": False}
        assert client.post("/api/answers", json=[closing]).json()["updated"] == 1
        assert cards(client) == {"ann": (QUIET, cards(client)["ann"][1])} and client.store.rows("select answered from answers") == [{"answered": LONG_AGO}]


def test_the_same_report_twice_updates_nothing(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        for _ in range(2):
            said = client.post("/api/answers", json=[given(77, "ann", LONG_AGO)]).json()
        assert said["updated"] == 0


def test_a_file_may_leave_the_column_out_or_empty(tmp_path):
    file = tmp_path / "a.csv"
    file.write_text("question,answer,date\nHow many?,Five a day.,2026-01-06\n", encoding="utf-8")
    assert [r["open"] for r in read(file)] == [None]
    file.write_text("question,answer,date,open\nHow many?,Five a day.,2026-01-06,\nHow much?,Six a day.,2026-01-06,yes\nHow long?,A day at most.,2026-01-06,no\n", encoding="utf-8")
    assert [r["open"] for r in read(file)] == [None, True, False]


def test_a_word_for_the_state_that_nobody_knows_is_named_and_not_taken_for_closed(tmp_path):
    file = tmp_path / "a.csv"
    file.write_text("question,answer,date,status\nHow many?,Five a day.,2026-01-06,Awaiting reply\nHow much?,Six a day.,2026-01-06,in_progress\nHow long?,A day at most.,2026-01-06,Resolved\n", encoding="utf-8")
    found = read(file)
    assert [r["open"] for r in found] == [None, True, False] and any("'Awaiting reply' (1 row)" in note for note in found.told())


def test_a_file_that_says_so_later_closes_the_conversation(desk, tmp_path):  # noqa: F811
    file = tmp_path / "past.csv"
    for word, expected in (("yes", TELL), ("no", QUIET)):
        file.write_text(f"question,answer,date,person,open\nHow many exports?,The Free plan allows 77 exports per day.,{LONG_AGO},ann,{word}\n", encoding="utf-8")
        with desk(on="2026.6.1", answers=file) as client:
            quiet(client)
            assert cards(client)["ann"][0] == expected


def test_the_rules_say_why():
    about = {"status": "broken", "repaired": True, "answered": date(2025, 1, 1), "today": date(2026, 12, 1)}
    assert "and closed." in decide(**about, thread_open=False).reason and "nobody said whether" in decide(**about, thread_open=None).reason


def test_answers_of_an_old_ledger_keep_what_they_said(tmp_path):
    old = Store(tmp_path / "old.db")
    old.add_answer(id="a", source="file", person="p", question="How?", body="So.", answered="2026-01-06", release="1", check_kind="pages", check={}, thread_open=False)
    with old.lock, old.db:
        old.db.execute("alter table answers drop column open_known")
    old.db.close()
    assert Store(tmp_path / "old.db").one("select thread_open, open_known from answers") == {"thread_open": 0, "open_known": 1}
