"""An outage, a newer page, a limit and a person at the desk, all at once. No model and no network."""
import time

import pytest
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet  # noqa: F401
from test_outage import idle, model  # noqa: F401
from test_owed import SILENT, nothing, taken  # noqa: F401
from test_page_texts import on_the_desk
from test_races import Ready, client, stored, visitor
from test_recover import DOWN, until

from putright import engine, facts, tie, web, work
from putright.lab import LabDown
from putright.libraries import Library
from putright.store import NEVER_SENT

V, NEWER = "2026.6.1", "2026.9.1"


@pytest.fixture
def notes(model, monkeypatch):  # noqa: F811
    """What the agent was told by the person at the desk, each time it was asked: (whose answer, version, note)."""
    found, write = [], engine.correct

    async def correct(answer, check, gone, after, on, published, watch=None, note="", *given, **more):
        found.append((answer["person"], after.version, note, check.get("doubted", "")))
        return await write(answer, check, gone, after, on, published, watch, note, *given, **more)

    monkeypatch.setattr(engine, "correct", correct)
    return found


def test_a_note_lives_through_an_outage_on_the_next_version(desk, folder, model, notes):  # noqa: F811
    """A card was sent back in an outage. The next version finds the model still down, and only after that it writes the repair."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(10, "bob", "2026-02-17")]).raise_for_status()
        quiet(client)
        (card,) = load(client, V)["repairs"]
        model.down = DOWN
        client.post(f"/api/again/{card['id']}", json={"note": "Say it more briefly."}).raise_for_status()
        idle(client)
        load(client, NEWER)
        for _ in range(2):  # pressed in vain once
            client.post("/api/carry-on").raise_for_status()
            idle(client)
            model.down = None
        assert {n[1:3] for n in notes[1:]} == {(V, "Say it more briefly."), (NEWER, "Say it more briefly.")}
        (card,) = client.get("/api/desk").json()["repairs"]
        assert card["answers"] == 2 and card["status"] == "repaired" and client.get("/api/desk").json()["can_carry_on"] is False


@pytest.mark.parametrize("back", ["before the newer page", "after it"])
def test_a_doubt_lives_through_an_outage_and_a_newer_page(desk, folder, model, notes, monkeypatch, back):  # noqa: F811
    """No page settles the answer, and the operator called it wrong while the model was down."""

    async def reading(question, answer, pages, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    more_versions(folder, ("2026-09-01", page(4)))
    with desk(on=V) as client:
        client.post("/api/answers", json=[given(7), given(7, "bob", "2026-02-17")]).raise_for_status()
        (row,) = quiet(client)["to_read"]
        model.down = DOWN
        client.post(f"/api/by-hand/{row['answer']}", json={"right": False, "note": "It is far less."}).raise_for_status()
        idle(client)
        seen = on_the_desk(client, row["answer"])
        assert "You say that this answer is wrong" in seen["panel"] and "The customer says" not in seen["panel"] + seen["list"], "no customer said so"
        if back == "before the newer page":
            model.down = None
        load(client, NEWER)
        seen = idle(client)
        if model.down:
            assert not seen["repairs"] and [p["answers"] for p in seen["pending"]] == [2], "one answer is not on two cards"
            model.down = None
            client.post("/api/carry-on").raise_for_status()
            seen = idle(client)
        assert notes[-1][1:3] == (NEWER, "It is far less.")
        (card,) = seen["repairs"]
        assert card["after_release"] == NEWER and card["answers"] == 2 and card["flags"] == ["You had said that something is wrong with this answer."], "and not the person who got it"
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        assert [r["approval"] for r in client.get("/api/desk").json()["repairs"]] == ["approved"], "the doubt does not come back as a card"


@pytest.mark.parametrize("tell", [False, True])
def test_a_choice_who_hears_lives_through_an_outage(desk, model, tell):  # noqa: F811
    """The letter before this one was never sent, so the card is written again, and the first try meets an outage."""
    with desk() as client:
        client.post("/api/answers", json=[given(10, open=not tell)]).raise_for_status()
        quiet(client)
        (card,) = load(client, V)["repairs"]
        client.post(f"/api/who/{card['id']}", json={"tell": tell}).raise_for_status()
        client.store.write("update repairs set status='needs a person', proof=json_set(proof, '$.why', ?)", NEVER_SENT)
        model.down = DOWN
        client.post("/api/carry-on").raise_for_status()
        idle(client)
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        (card,) = idle(client)["repairs"]
        assert card["status"] == "repaired" and card["action"] == ("tell" if tell else "correct quietly")


@pytest.mark.parametrize("quietly", [False, True])
def test_a_card_that_waits_for_the_agent_does_not_show_an_older_decision_as_what_the_page_says(desk, folder, model, monkeypatch, quietly):  # noqa: F811
    """An answer was confirmed or corrected on one version. The next one broke it again, and the model is down."""
    write = engine.correct

    async def correct(*given, **more):
        row = await write(*given, **more)
        row["proof"] |= {"still_true": quietly and row["status"] == "repaired", "kind": "pages"}
        return row

    monkeypatch.setattr(engine, "correct", correct)
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(10, "bob", "2026-02-17")]).raise_for_status()
        quiet(client)
        for card in load(client, V)["repairs"]:
            client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        client.get("/api/corrections?confirmed=true").raise_for_status()
        panel = on_the_desk(client, client.get("/api/desk").json()["repairs"][0]["answer"])["panel"]
        assert ("The file with this letter was collected" in panel) is not quietly and ("The new answer was collected, so this can no longer be undone." in panel) is quietly, "a letter that nobody gets was not sent"
        model.down = DOWN
        load(client, NEWER)
        for cell in client.get("/api/desk").json()["cells"]:  # the one that speaks for both, and the other, which a line of the log may open
            panel = on_the_desk(client, cell["id"])["panel"]
            assert "The work on this answer stopped" in panel and "What the page no longer says" in panel and ("What is stored now, corrected with the pages of 1 June 2026" in panel) is not quietly
            assert not any(said in panel for said in ("What the page says now", "still says this", "The line that decides it", "Our code", "Undo"))


def test_an_answer_that_was_taken_back_is_not_called_corrected_in_an_outage(taken, monkeypatch):  # noqa: F811
    client = taken(then=[("2026-09-01", SILENT.replace("$12", "$15"))])
    monkeypatch.setattr(facts, "state", nothing("no model", "The AI model could not be reached."))
    (waits,) = load(client, NEWER)["pending"]
    panel = on_the_desk(client, waits["id"])["panel"]
    assert "Still owed an answer" in panel and "What is stored now, taken back with the pages of 2 June 2026" in panel and "stored now, corrected" not in panel


def test_a_report_outlives_a_lab_that_is_down(monkeypatch, tmp_path):
    """A customer said that the code does not work, in the minutes in which no code could be run. Nobody heard of it any more."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    notes = []

    async def reported(store, row, note, *_, **__):
        notes.append(note)
        if len(notes) == 1:
            raise LabDown("daemon")

    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        stored(c.app.state.store, person=visitor(c))
        c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"}).raise_for_status()
        assert until(lambda: c.app.state.store.one("select text from events where kind='error' and answer='mine'"))["text"].endswith("It is taken up at the next start, or when a newer version comes.")
    for _ in range(2):  # and only once
        with client(tmp_path / "x.db"):
            time.sleep(0.4)
    assert notes == ["it broke"] * 2
