"""A new version comes while decisions wait, while the agent works on a note, or while the program is being stopped. No model and no network."""
import asyncio
import json
import threading
import time

import pytest
from test_handover import asked, desk, folder, given, load, mine, more_versions, page, quiet, rows  # noqa: F401

from putright import engine, work
from putright.libraries import LIBRARIES
from putright.store import Store

SEATS = "\n\n".join(f"A team of size {n} pays for {n} seats." for n in range(2, 120))  # enough of a page that not every line on it is near every question


def repairs(client):
    return client.store.rows("select id, approval, status, after_release, message, proof from repairs order by id")


@pytest.fixture
def waiting(desk, folder):  # noqa: F811
    """Ann was told 10. The correction to 5 waits, and on the first of September the page says 4."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        yield client


def test_a_waiting_card_does_not_hold_up_a_new_version(waiting):
    load(waiting, "2026.9.1")
    old, new = repairs(waiting)
    assert (old["approval"], old["after_release"]) == ("overtaken", "2026.6.1") and (new["approval"], new["after_release"]) == ("waiting", "2026.9.1")
    assert "4 exports" in new["message"] and "5 exports" not in new["message"]
    refused = waiting.post(f"/api/approve/{old['id']}", json={})
    assert refused.status_code == 409 and refused.json()["detail"] == "The pages of 1 September 2026 came before anybody decided on this one. The answer was tested again."
    assert rows(waiting) == []
    waiting.post(f"/api/approve/{new['id']}", json={}).raise_for_status()
    (told,) = rows(waiting)
    assert told["new_answer"] == "The Free plan allows 4 exports per day." and told["old_answer"] == "The Free plan allows 10 exports per day."


def test_the_history_shows_what_was_overtaken_and_the_queue_does_not(waiting):
    load(waiting, "2026.9.1")
    seen = waiting.get("/api/desk").json()
    assert [r["after_release"] for r in seen["repairs"]] == ["2026.9.1"] and seen["pending"] == []
    assert [r["approval"] for r in waiting.get(f"/api/answer/{seen['repairs'][0]['answer']}").json()["repairs"]] == ["overtaken", "waiting"]
    assert "1 repair still waited for a decision when 2026.9.1 came. Its answer was tested again." in [e["text"] for e in seen["events"]]


@pytest.mark.parametrize("changes", ["a seat", "a line about exports"])
def test_a_card_that_the_new_version_does_not_touch_waits_on(desk, folder, notes, changes):  # noqa: F811
    """If only a line about something else changed, the same card can still be approved, and the agent is not asked again. Anything new about exports is a reason to ask it."""
    now = SEATS.replace("size 30 pays for 30", "size 30 pays for 25") if changes == "a seat" else SEATS + "\n\nThe Free plan allows 50 exports per month in all.\n"
    more_versions(folder, ("2026-01-05", page(10) + "\n" + SEATS), ("2026-06-01", page(5) + "\n" + SEATS), ("2026-09-01", page(5) + "\n" + now))
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(77, "bob")]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        cards = {r["id"] for r in client.get("/api/desk").json()["repairs"]}
        assert len(cards) == 2
        seen = load(client, "2026.9.1")
        same, asked_again = {r["id"] for r in seen["repairs"]} == cards, [v for v, _ in notes.seen].count("2026.9.1")
        assert (same, asked_again) == ((True, 0) if changes == "a seat" else (False, 2))
        assert seen["pending"] == [] and len(seen["repairs"]) == 2 and not any(r["blocked"] for r in seen["repairs"])
        for r in seen["repairs"]:
            client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
        assert {r["page"] for r in rows(client)} == {"2026-09-01"}


def test_no_correction_goes_out_that_the_newest_pages_contradict(waiting, folder, monkeypatch):  # noqa: F811
    """The change was found and is not tested yet: approved for June, wrong since September."""
    waiting.post("/api/approve/1", json={}).raise_for_status()
    waiting.store.put("found", "2026.9.1")
    assert rows(waiting) == [] and waiting.get("/api/outbox.csv").text.count("\n") == 1
    seen = waiting.get("/api/desk").json()
    assert (seen["file"], seen["held_back"]) == (0, 1)
    waiting.store.put("found", "")
    assert len(rows(waiting)) == 1


def test_what_a_look_finds_holds_corrections_back_at_once(waiting, monkeypatch):
    from putright.watch import Look

    waiting.post("/api/approve/1", json={}).raise_for_status()
    monkeypatch.setattr(work, "look", lambda *_, **__: Look("2026.9.1", 1, 1, {}))
    waiting.app.state.store.put("found", "")
    monkeypatch.setattr(type(LIBRARIES["exporter"]), "live", True, raising=False)
    found = waiting.post("/api/look")
    assert found.status_code == 200 and rows(waiting) == []


def test_three_changes_in_three_days_with_one_approved_and_one_waiting(desk, folder):  # noqa: F811
    more_versions(folder, ("2026-06-02", page(4)), ("2026-06-03", page(3)))
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(10, "bob")]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        for version in ("2026.6.2", "2026.6.3"):
            load(client, version)
            assert rows(client) == [], "the page says something else by now"
        for r in client.store.rows("select id from repairs where approval='waiting'"):
            client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
        assert {(r["person"], r["new_answer"]) for r in rows(client)} == {("ann", "The Free plan allows 3 exports per day."), ("bob", "The Free plan allows 3 exports per day.")}


def test_nothing_is_decided_while_the_answers_are_being_tested(waiting, monkeypatch):
    go, begun = threading.Event(), threading.Event()
    real = engine.retest
    monkeypatch.setattr(work, "retest", lambda *a: (begun.set(), go.wait(5), real(*a))[2])
    waiting.post("/api/release", json={"version": "2026.9.1"}).raise_for_status()
    assert begun.wait(5)
    codes = [waiting.post("/api/approve/1", json={}), waiting.post("/api/decline/1"), waiting.post("/api/approve-quiet")]
    go.set()
    quiet(waiting)
    assert [c.status_code for c in codes] == [409] * 3 and codes[0].json()["detail"] == "The answers are being tested on a newer version. Decide when that is done."


@pytest.fixture
def notes(monkeypatch, folder):  # noqa: F811
    """What the agent was told by the operator, and on which pages. Can be made to wait."""
    box = type("Notes", (), {"seen": [], "go": threading.Event(), "slow": False})()
    write = engine.correct

    async def correct(answer, check, gone, after, on, published, watch=None, note="", last_told="", before=None):
        box.seen.append((after.version, note))
        if note and box.slow:
            await asyncio.to_thread(box.go.wait, 10)
        return await write(answer, check, gone, after, on, published, watch, note, last_told, before)

    monkeypatch.setattr(engine, "correct", correct)
    return box


def test_a_repair_that_was_sent_back_is_finished_first_and_the_note_goes_along(waiting, notes):
    notes.slow = True
    waiting.post("/api/again/1", json={"note": "Say that it is for each day."}).raise_for_status()
    waiting.post("/api/release", json={"version": "2026.9.1"}).raise_for_status()
    time.sleep(0.3)
    assert waiting.get("/api/desk").json()["release"] == "2026.6.1", "the agent still works on the note"
    notes.go.set()
    quiet(waiting)
    assert notes.seen == [("2026.6.1", "Say that it is for each day."), ("2026.9.1", "Say that it is for each day.")]
    assert [r["approval"] for r in repairs(waiting)] == ["overtaken", "waiting"]
    assert json.loads(repairs(waiting)[1]["proof"])["note"] == "Say that it is for each day."


def test_a_note_survives_a_stop_in_the_middle_of_a_retest(desk, folder, notes):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.store.put("again 1", "Say that it is for each day.")  # sent back, and stopped at once
        client.store.put("retesting", "2026.9.1")
    with desk() as client:
        quiet(client)
        assert notes.seen[-1] == ("2026.9.1", "Say that it is for each day.")
        assert [r["approval"] for r in repairs(client)] == ["overtaken", "waiting"] and not client.store.get("again 1")


def test_a_report_survives_a_stop_in_the_middle_of_a_retest(desk, folder):  # noqa: F811
    """The answer is still right on the new pages, and the person says it is not. That has to reach the desk without another restart."""
    more_versions(folder, ("2026-09-01", page(5, 13)))
    with desk(on="2026.6.1") as client:
        mine(client, exports=5, release="2026.6.1")
        client.store.put("report mine", json.dumps({"note": "I only get 3.", "version": "2026.6.1"}))
        client.store.put("retesting", "2026.9.1")
    with desk() as client:
        quiet(client)
        for _ in range(200):
            if found := client.store.one("select reason, after_release from repairs"):
                break
            time.sleep(0.02)
        assert "I only get 3." in found["reason"] and found["after_release"] == "2026.9.1" and not client.store.get("report mine")


@pytest.mark.parametrize("stop", ["before the re-test", "before the switch", "after the switch"])
def test_a_stop_anywhere_ends_with_one_card_for_the_newest_pages(desk, folder, monkeypatch, stop):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        store = client.store
        store.put("retesting", "2026.9.1")
        if stop != "before the re-test":
            pages = LIBRARIES["exporter"]
            release = engine.Release(pages.lab("2026.6.1"), pages.lab("2026.9.1"), "2026-09-01", engine.date(2026, 9, 1))
            engine.retest(store, release)
            if stop == "after the switch":
                store.next_version("2026.6.1", "2026.9.1", [], list(engine.undecided(store, release)))
    with desk() as client:
        seen = quiet(client)
        assert seen["release"] == "2026.9.1" and [(r["approval"], r["after_release"]) for r in repairs(client)] == [("overtaken", "2026.6.1"), ("waiting", "2026.9.1")]


def test_what_the_operator_called_wrong_is_corrected_again_and_not_forgotten(desk, folder, notes, monkeypatch):  # noqa: F811
    """No page settles the answer, so the check cannot call it broken. The operator did, and nobody had approved the correction when the pages changed."""
    from putright import tie

    async def reading(question, answer, pages, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    more_versions(folder, ("2026-06-01", page(5)), ("2026-09-01", page(4)))
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(7)]).raise_for_status()
        (card,) = quiet(client)["to_read"]
        client.post(f"/api/by-hand/{card['answer']}", json={"right": False, "note": "It is far less."}).raise_for_status()
        for _ in range(200):
            if [r for r in repairs(client) if r["status"] == "repaired"] and not client.get("/api/desk").json()["work"]["again"]:
                break
            time.sleep(0.02)
        seen = load(client, "2026.9.1")
        assert [(r["approval"], r["after_release"]) for r in repairs(client)] == [("overtaken", "2026.6.1"), ("waiting", "2026.9.1")]
        assert "4 exports" in repairs(client)[1]["message"] and notes.seen[-1] == ("2026.9.1", "It is far less.") and seen["to_read"] == []


def test_a_repair_for_a_later_version_is_not_overtaken_by_one_in_between(tmp_path):
    """Somebody who is already on 3 reported a break there. The desk goes from 1 to 2."""
    store = Store(tmp_path / "x.db")
    store.add_answer(id="a", source="live", person="p", question="How?", body="So.", answered="2026-01-06", release="1", check_kind="imports", check={"imports": []}, thread_open=True)
    for version in ("1", "3"):
        store.write("insert into repairs(answer,before_release,after_release,method,status,at) values('a','1',?,'agent','repaired','')", version)
    assert store.next_version("1", "2", ["3"], []) == 1
    assert [(r["after_release"], r["approval"]) for r in store.rows("select * from repairs order by id")] == [("1", "overtaken"), ("3", "waiting")] and store.get("release") == "2"
