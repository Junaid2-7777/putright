"""The number of a conversation in a helpdesk goes from the answer to the letter, and a program can look at the letters before it takes one. No model and no network."""
import pytest
from test_for_the_bot import approve_all
from test_handover import asked, desk, folder, given, quiet, rows  # noqa: F401

from putright.store import Store


@pytest.fixture
def client(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        yield client


def letters(client, *answers):
    client.post("/api/answers", json=[*answers]).raise_for_status()
    quiet(client)
    approve_all(client)


def test_the_number_comes_back_with_the_letter_and_in_the_file(client):
    letters(client, given(10, ticket=" 41 "), given(10, "bob", ticket="help 17.2"), given(10, "eve"))
    assert [(r["person"], r["ticket"]) for r in rows(client)] == [("ann", "41"), ("bob", "help 17.2"), ("eve", "")], "the same answer on two tickets makes a letter for each"
    lines = client.get("/api/outbox.csv").text.splitlines()
    assert lines[0].endswith(",sent_by,ticket") and any(line.endswith(",41") for line in lines)


def test_a_number_that_comes_later_is_added_and_not_forgotten_again(client):
    for more in ({}, {"ticket": "41"}, {}, {"ticket": "42"}):
        client.post("/api/answers", json=[given(10, **more)]).raise_for_status()
    assert [a["ticket"] for a in client.store.rows("select ticket from answers")] == ["41"]


def test_the_number_may_come_as_a_number(client):
    letters(client, given(10, ticket=4711), given(10, "bob", ticket=None))
    assert [(r["person"], r["ticket"]) for r in rows(client)] == [("ann", "4711"), ("bob", "")]
    assert client.post("/api/answers", json=[given(10, ticket=True)]).status_code == client.post("/api/answers", json=[given(10, ticket=4.5)]).status_code == 422


def test_an_old_ledger_gets_room_for_the_number(tmp_path):
    old = Store(tmp_path / "old.db")
    with old.lock, old.db:
        old.db.execute("alter table answers drop column ticket")
    old.db.close()
    assert "ticket" in {c["name"] for c in Store(tmp_path / "old.db").db.execute("pragma table_info(answers)")}


def test_whoever_only_looks_takes_nothing_along(client):
    letters(client, given(10))
    (seen,), row = client.get("/api/corrections", params={"look": True}).json(), lambda: client.store.one("select * from deliveries")
    assert seen["message"] and seen["collected"] is None and row()["collected"] is None
    client.post(f"/api/undo/{seen['repair']}").raise_for_status()
    client.post(f"/api/approve/{seen['repair']}", json={}).raise_for_status()
    ask = lambda **more: client.post("/api/sent", json={"numbers": [row()["id"]], "channel": "zendesk"} | more).json()  # noqa: E731
    assert ask(sent=False) == {"yours": [], "others": [], "outdated": []} and row()["collected"] is None and not row()["unsent"], "what nobody had cannot be given back"
    assert ask()["yours"] == [row()["id"]] and row()["collected"], "a letter that was claimed is on its way"
    assert client.post(f"/api/undo/{seen['repair']}").status_code == 409
