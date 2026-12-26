"""Where a new ledger begins: a page service on its newest page, so nobody is told an old limit. No model and no network."""
import json

import pytest
from test_handover import asked, desk, folder, given, page, quiet  # noqa: F401

from putright import cli, web


def test_a_new_ledger_of_a_page_begins_with_the_newest_version(desk):  # noqa: F811
    with desk(begin="") as client:
        seen = client.get("/api/desk").json()
        assert (seen["release"], seen["releases"]) == ("2026.6.1", ["2026.1.5", "2026.6.1"])


def test_past_answers_are_held_against_the_page_of_their_day_and_then_against_the_newest(desk):  # noqa: F811
    with desk(begin="") as client:
        client.post("/api/answers", json=[given(10, "ann"), given(77, "bob"), given(5, "cat", "2026-06-02")]).raise_for_status()
        seen = quiet(client)
        found = {r["person"]: (r["own"], r["status"]) for r in client.store.rows("select person, status, json_extract(check_data, '$.own_day') as own from answers")}
        assert found == {"ann": ("fine", "broken"), "bob": ("already broken", "broken"), "cat": ("fine", "fine")}
        said = {r["person"]: r["message"] for r in client.store.rows("select a.person, r.message from repairs r join answers a on a.id=r.answer")}
        assert "is out of date" in said["ann"] and "was wrong" in said["bob"] and len(seen["repairs"]) == 2
        assert all("allows 5 exports" in m for m in said.values())


@pytest.mark.parametrize("begin", ["2026.1.5", "2026-01-05"])
def test_an_older_start_can_be_chosen_by_its_version_or_its_day(desk, begin):  # noqa: F811
    with desk(begin=begin) as client:
        assert client.get("/api/desk").json()["release"] == "2026.1.5"
    with desk(begin="") as client:
        assert client.get("/api/desk").json()["release"] == "2026.1.5", "a ledger that is there stays where it is"


def test_an_unknown_version_is_refused_with_those_there_are(desk):  # noqa: F811
    with pytest.raises(SystemExit, match=r"has no version 2020\.1\.1\. There are 2026\.1\.5 \(2026-01-05\), 2026\.6\.1 \(2026-06-01\)\."):
        desk(begin="2020.1.1")


def test_a_library_begins_with_its_first_release(tmp_path):
    store = web.create(tmp_path / "x.db", history=False, library="langchain").state.store
    assert store.get("release") == next(iter(web.LIBRARIES["langchain"].releases))


def test_the_command_passes_it_on_and_says_when_it_changes_nothing(tmp_path, monkeypatch, capsys):
    for name in ("free", "run", "do_both_answer"):
        monkeypatch.setattr(cli, name, lambda *a, **k: None)
    shown = []
    for begin in (["--from", "2025.1.21"], ["--from", "2025.2.22"], []):
        monkeypatch.setattr("sys.argv", ["putright", "serve", "--library", "docker-hub", "--db", str(tmp_path / "d.db"), *begin])
        cli.main()
        shown.append(capsys.readouterr().out)
    assert "changes nothing" not in shown[0] + shown[2] and "This ledger stands on 2025.1.21 already, so --from 2025.2.22 changes nothing." in shown[1]


def test_a_first_question_is_answered_from_the_newest_page(desk, monkeypatch):  # noqa: F811
    from putright import facts, questions

    seen = []

    async def state(question, pages, *_, **__):
        seen.append(pages.version)
        return facts.Said(facts.CannotSay(off_topic=False, reason="Nothing."), [], None, [], 1, 1)

    monkeypatch.setattr(questions, "state", state)
    with desk(begin="") as client:
        client.get("/api/me")
        client.post("/api/ask", json={"question": "How many exports?"}).raise_for_status()
        for _ in range(200):
            if client.get("/api/desk").json()["questions"]:
                break
        assert seen == ["2026.6.1"] and json.dumps(client.get("/api/me").json()).count("2026.6.1")
