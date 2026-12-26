"""PUTRIGHT_KEEP_DAYS: closed answers that are too old are deleted with everything that belongs to them, and whatever somebody still has to do stays. No model and no network."""
import asyncio
import csv
import inspect
import json
from datetime import UTC, datetime, timedelta

import pytest
from test_handover import asked, desk, folder, given, load, mine, page, quiet, rows  # noqa: F401
from test_questions import ASKED, ask, nobody_knows  # noqa: F401
from test_smaller import everything

from putright import keep, web
from putright.settings import ROOT
from putright.store import calendar


@pytest.fixture
def on(monkeypatch):
    """Lets the program live on a day, and keep answers for so many days."""
    clocks = []

    def begin(day, keep_days=""):
        monkeypatch.setenv("PUTRIGHT_KEEP_DAYS", str(keep_days))
        clocks.append(calendar(lambda: datetime.fromisoformat(f"{day}T12:00:00+00:00")))
        clocks[-1].__enter__()

    yield begin
    for clock in reversed(clocks):
        clock.__exit__(None, None, None)


def people(client):
    return {r["person"] for r in client.store.rows("select person from answers")}


def log(client, kind="deleted"):
    return [e["text"] for e in client.store.rows("select text from events where kind=? order by id", kind)]


@pytest.mark.parametrize("said", ["0", "-3", "ten", "1.5", "90 days", "999999"])
def test_a_wrong_number_of_days_stops_the_program(desk, monkeypatch, said):  # noqa: F811
    monkeypatch.setenv("PUTRIGHT_KEEP_DAYS", said)
    with pytest.raises(SystemExit, match="has to be a whole number of days, at least 1"):
        desk()


def test_without_the_setting_nothing_goes(desk, on):  # noqa: F811
    on("2026-01-10")
    with desk() as client:
        client.post("/api/answers", json=[given(10, open=False)]).raise_for_status()
        quiet(client)
    on("2036-01-10")
    with desk() as client:
        assert people(client) == {"ann"} and not log(client)


def test_a_closed_answer_goes_at_the_start_with_all_that_belongs_to_it(desk, on, tmp_path):  # noqa: F811
    on("2026-01-10")
    runs = tmp_path / "traces.jsonl"
    with desk(traces=runs) as client:
        client.post("/api/answers", json=[given(10, "ann", open=False), given(10, "bob"), given(10, "cat", "2026-01-09", open=False)]).raise_for_status()
        quiet(client)
        number = {r["person"]: r["id"] for r in client.store.rows("select id, person from answers")}
    runs.write_text("".join(json.dumps({"context": {"trace_id": who}, "attributes": {"session.id": key}}) + "\n" for who, key in number.items()), encoding="utf-8")
    on("2026-02-07", 30)  # ann's answer is 32 days old and cat's 29
    with desk(traces=runs) as client:
        assert people(client) == {"bob", "cat"} and log(client) == ["Deleted 1 closed answer older than 30 days, as PUTRIGHT_KEEP_DAYS says. 1 as old stays, because something about it is still open."]
        left = everything(client.store)
        assert '"ann"' not in left and number["ann"] not in left and keep.SOMEBODY not in left
        assert [json.loads(line)["context"]["trace_id"] for line in runs.read_text(encoding="utf-8").splitlines()] == ["bob", "cat"]
    with desk(traces=runs) as client:
        assert len(log(client)) == 1, "a start that deletes nothing says nothing"


def test_a_correction_that_nobody_decided_on_or_collected_keeps_its_answer(desk, on):  # noqa: F811
    on("2026-01-10")
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", open=False), given(77, "bob", open=False)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
    on("2026-08-01", 30)
    with desk() as client:
        assert people(client) == {"ann", "bob"}, "both wait for a decision"
        for card in client.get("/api/desk").json()["repairs"]:
            client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
    on("2026-10-01", 30)
    with desk() as client:
        assert people(client) == {"ann", "bob"}, "no bot has collected the letters"
        assert len(client.get("/api/corrections").json()) == 2
    on("2026-10-20", 30)
    with desk() as client:
        assert people(client) == {"ann", "bob"}, "the letters are 19 days old"
    on("2026-11-20", 30)
    with desk() as client:
        assert not people(client) and not client.store.rows("select * from repairs") and not client.store.rows("select * from deliveries")
        assert client.get("/api/desk").json()["repairs"] == [] and client.get("/api/corrections").json() == []


def test_an_objection_counts_as_something_new(desk, on):  # noqa: F811
    on("2026-06-02")
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann")]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        (letter,) = client.get("/api/corrections").json()
        client.post("/api/answers", json=[given(10, "ann", open=False)]).raise_for_status()
    on("2026-08-01")
    with desk() as client:
        client.post("/api/objections", json={"number": letter["number"], "note": "I have an old contract."}).raise_for_status()
    on("2026-12-01", 30)
    with desk() as client:
        assert people(client) == {"ann"}
        (objection,) = client.get("/api/desk").json()["questions"]
        client.post(f"/api/close/{objection['id']}", json={}).raise_for_status()
    with desk() as client:
        assert not people(client) and not client.store.rows("select * from questions")


def test_questions_go_when_a_person_has_closed_them(desk, on, nobody_knows):  # noqa: F811
    on("2026-06-02")
    with desk(on="2026.6.1") as client:
        ask(client)
        ask(client, "And how many LION stickers come with it?")
        client.post(f"/api/close/{client.get('/api/desk').json()['questions'][0]['id']}", json={}).raise_for_status()
    on("2026-08-01", 30)
    with desk() as client:
        assert ASKED not in everything(client.store) and [q["question"] for q in client.get("/api/desk").json()["questions"]] == ["And how many LION stickers come with it?"]
        assert log(client) == ["Deleted 1 closed question older than 30 days, as PUTRIGHT_KEEP_DAYS says. 1 as old stays, because something about it is still open."]


def test_an_answer_on_our_own_page_goes_by_its_age(desk, on):  # noqa: F811
    on("2026-01-10")
    with desk() as client:
        mine(client)
    on("2026-03-10", 30)
    with desk() as client:
        assert not people(client)


def test_an_old_file_does_not_bring_them_back(desk, on, asked, tmp_path):  # noqa: F811
    file = tmp_path / "past.csv"
    with file.open("w", encoding="utf-8", newline="") as out:
        table = csv.writer(out)
        table.writerow(["question", "answer", "date", "person", "open"])
        for person, day, is_open in (("ann", "2026-01-06", "no"), ("bob", "2026-01-06", "yes"), ("cat", "2026-01-09", "no")):
            table.writerow(["How many exports?", "The Free plan allows 10 exports per day.", day, person, is_open])
    on("2026-01-10")
    with desk(answers=file) as client:
        quiet(client)
        assert people(client) == {"ann", "bob", "cat"}
    on("2026-02-07", 30)
    with desk(answers=file) as client:
        quiet(client)
        assert people(client) == {"bob", "cat"} and len(log(client)) == 1, "at the first start the ledger still holds the answer, and the clean-up finds it"
    calls = asked.calls
    with desk(answers=file) as client:
        quiet(client)
        assert people(client) == {"bob", "cat"} and asked.calls == calls, "nothing is read again"
        assert "past.csv: 1 answer older than 30 days was not taken in, as PUTRIGHT_KEEP_DAYS says." in log(client, "imported")


def test_a_bot_hears_that_an_answer_was_too_old_and_can_still_close_one(desk, on):  # noqa: F811
    on("2026-02-07", 30)
    with desk() as client:
        took = client.post("/api/answers", json=[given(10, "ann", open=False), given(10, "bob"), given(10, "cat", "2026-02-06")]).raise_for_status().json()
        assert took["taken"] == 2 and took["too_old"] == 1
        took = client.post("/api/answers", json=[given(10, "bob", open=False)]).raise_for_status().json()
        assert took["updated"] == 1 and "too_old" not in took
        quiet(client)
    with desk() as client:
        assert people(client) == {"cat"}


def test_it_is_done_again_every_day_and_not_in_the_middle_of_work(desk, on, monkeypatch):  # noqa: F811
    on("2026-01-10", 30)
    monkeypatch.setattr(keep, "DAY", 0.05)
    with desk() as client:
        here_work = client.get("/api/desk").json()["work"]
        assert here_work["running"] in ("", "Deleting old answers")
        client.post("/api/answers", json=[given(10, "ann", open=False)]).raise_for_status()
        quiet(client)
        assert people(client) == {"ann"}
        on("2026-03-10", 30)
        for _ in range(200):
            if not people(client) and log(client):  # the note comes a moment after the answers have gone
                break
            client.portal.call(asyncio.sleep, 0.02)
        assert not people(client) and len(log(client)) == 1
        assert quiet(client)["work"]["running"] == ""


def test_no_test_goes_through_the_runs_that_this_computer_has_kept():
    default = inspect.signature(web.create).parameters["traces"].default
    assert not default.is_relative_to(ROOT), "a clean-up in a test would read them all, and delete what nobody can read"


def test_a_clean_up_that_fails_is_said_and_stops_nothing(desk, on, monkeypatch):  # noqa: F811
    on("2026-01-10")
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", open=False)]).raise_for_status()
        quiet(client)

    def held(*_):
        raise PermissionError("traces.jsonl is open elsewhere")

    on("2026-03-10", 30)
    with monkeypatch.context() as broken:
        broken.setattr(keep, "forget_runs", held)
        with desk() as client:
            assert people(client) == {"ann"} and any("Old answers could not be deleted: PermissionError" in text for text in log(client, "error"))
    with desk() as client:
        assert not people(client)


def test_a_stop_in_the_middle_is_finished_the_next_time(desk, on, monkeypatch):  # noqa: F811
    on("2026-01-10")
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", open=False)]).raise_for_status()
        quiet(client)

    def stop(*_):
        raise OSError("the power went out")

    on("2026-03-10", 30)
    with monkeypatch.context() as broken:
        broken.setattr(keep, "forget", stop)
        with desk() as client:
            assert people(client) == {keep.SOMEBODY}
    with desk() as client:
        assert not people(client) and len(log(client)) == 1


def test_a_recorded_run_loses_nothing(folder, tmp_path, monkeypatch, desk):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", open=False)]).raise_for_status()
        quiet(client)
    monkeypatch.setenv("PUTRIGHT_KEEP_DAYS", "1")
    with desk(recorded=True) as client:
        assert people(client) == {"ann"}
    assert timedelta(days=1) < datetime.now(UTC) - datetime(2026, 1, 6, tzinfo=UTC) and web.days() == 1, "it is old, and the setting is there"
