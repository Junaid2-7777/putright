"""The same answer given to many people: read once, repaired once, shown once, and each of them gets one letter with their own day. No model and no network."""
import json
import sqlite3
import time

import pytest
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, rows  # noqa: F401

from putright import engine, twins, work
from putright.store import Store


@pytest.fixture
def written(folder, monkeypatch):  # noqa: F811
    """Counts how often the agent is asked for a correction, and keeps the notes it got."""
    box = type("Agent", (), {"notes": [], "fails": False})()
    write = engine.correct

    async def correct(*args, note="", **more):
        box.notes.append(more.get("note") or note or (args[7] if len(args) > 7 else ""))
        if box.fails:
            raise RuntimeError("the program was stopped")
        return await write(*args, **more)

    monkeypatch.setattr(engine, "correct", correct)
    return box


def crowd(client, people, exports=10, **more):
    for start in range(0, people, 200):
        client.post("/api/answers", json=[given(exports, f"person{n}", **more) for n in range(start, min(people, start + 200))]).raise_for_status()
    return quiet(client)


def test_two_hundred_people_with_one_answer_cost_one_reading_one_repair_and_one_click(desk, asked, written):  # noqa: F811
    with desk() as client:
        crowd(client, 200)
        assert asked.calls == 1
        seen = load(client, "2026.6.1")
        assert (asked.calls, len(written.notes)) == (1, 1)
        (card,) = seen["repairs"]
        assert (card["answers"], card["people"], card["letters"], card["action"]) == (200, 200, 200, "tell") and seen["pending"] == []
        assert len(seen["cells"]) == 200 and sum("same_as" in c for c in seen["cells"]) == 199 and {c["same_as"] for c in seen["cells"] if "same_as" in c} == {card["answer"]}
        assert client.post(f"/api/approve/{card['id']}", json={}).json() == {"approval": "approved", "answers": 200}
        found = rows(client)
        assert len(found) == 200 and {r["person"] for r in found} == {f"person{n}" for n in range(200)} and all(r["send"] and r["message"] for r in found)
        said = [e["text"] for e in client.store.rows("select text from events where kind='approved'")]
        assert said == ["A person approved the correction. It holds for 200 answers with the same words."]


def test_each_letter_names_the_day_of_its_own_answer(desk, written):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", "2026-01-06"), given(10, "bob", "2026-02-17"), given(10, "cat", "2026-05-30")]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.post("/api/approve/2", json={}).raise_for_status()  # any of them stands for all
        assert {r["person"]: r["message"].split(" I told")[0] for r in rows(client)} == {"ann": "On 6 January 2026", "bob": "On 17 February 2026", "cat": "On 30 May 2026"}
        assert len({r["message"].split(" I told")[1] for r in rows(client)}) == 1


def test_capitals_and_spaces_do_not_make_another_answer(desk, asked, written):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann"), given(10, "bob") | {"question": "  how many  EXPORTS? "}, given(10, "cat") | {"answer": "the free plan  allows 10 exports per day. "}, given(77, "dan")]).raise_for_status()
        quiet(client)
        assert asked.calls == 2 or asked.calls == 3, "Dan's answer is another one, and it is looked at twice because it is wrong"
        seen = load(client, "2026.6.1")
        assert sorted(r["people"] for r in seen["repairs"]) == [1, 3]


def test_whoever_asked_five_times_gets_one_letter_about_the_last_time(desk, written):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "dan", f"2026-01-{d:02d}") for d in range(6, 11)] + [given(10, "eve")]).raise_for_status()
        quiet(client)
        seen = load(client, "2026.6.1")
        (card,) = seen["repairs"]
        assert (card["answers"], card["people"], card["letters"]) == (6, 2, 2)
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        letters = [r for r in rows(client) if r["send"]]
        assert sorted((r["person"], r["message"][:18]) for r in letters) == [("dan", "On 10 January 2026"), ("eve", "On 6 January 2026 ")]
        assert len(rows(client)) == 6, "the bot learns of all of them"


def test_the_letter_moves_on_if_the_last_conversation_is_closed(desk, written):  # noqa: F811
    with desk() as client:
        two = [given(10, "dan", "2026-01-06"), given(10, "dan", "2026-01-10")]
        client.post("/api/answers", json=two).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        told = lambda: {r["answered"]: r["action"] for r in client.store.rows("select a.answered, r.action from repairs r join answers a on a.id=r.answer")}  # noqa: E731
        assert told() == {"2026-01-06": "correct quietly", "2026-01-10": "tell"}
        client.post("/api/answers", json=[two[1] | {"open": False}]).raise_for_status()
        assert told() == {"2026-01-06": "tell", "2026-01-10": "correct quietly"}
        client.post("/api/answers", json=[two[1] | {"open": True}]).raise_for_status()
        assert told() == {"2026-01-06": "correct quietly", "2026-01-10": "tell"}


def test_somebody_who_got_the_answer_later_gets_the_same_repair_and_a_decision_of_their_own(desk, asked, written):  # noqa: F811
    """A bot goes on giving the old answer until it is told. That costs no model call, and nothing goes out without a click."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "ann")]).raise_for_status()
        quiet(client)
        calls = asked.calls
        client.post("/api/answers", json=[given(10, "bob")]).raise_for_status()
        (card,) = quiet(client)["repairs"]
        assert card["people"] == 2, "while Ann's waits, one click is about both"
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        client.post("/api/answers", json=[given(10, "cat", "2026-01-08"), given(10, "dan", "2026-01-09")]).raise_for_status()
        seen = quiet(client)
        assert (asked.calls, len(written.notes)) == (calls, 1)
        waits = [r for r in seen["repairs"] if r["approval"] == "waiting"]
        assert [(r["people"], r["letters"]) for r in waits] == [(2, 2)] and {r["person"] for r in rows(client)} == {"ann", "bob"}
        client.post(f"/api/approve/{waits[0]['id']}", json={}).raise_for_status()
        assert {r["person"]: r["message"][:17] for r in rows(client)}["dan"] == "On 9 January 2026"


def test_changed_words_go_to_all_of_them_each_with_their_own_day(desk, written):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", "2026-01-06"), given(10, "bob", "2026-02-17")]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        now = client.get(f"/api/answer/{card['answer']}").json()["repairs"][0]["message"].replace("The Free plan allows 5", "Good news: the Free plan allows 5", 1)
        client.post(f"/api/approve/{card['id']}", json={"message": now}).raise_for_status()
        found = {r["person"]: r["message"] for r in rows(client)}
        assert all("Good news" in m and "person changed the wording" in m for m in found.values())
        assert found["ann"].startswith("On 6 January 2026") and found["bob"].startswith("On 17 February 2026")


def test_decline_undo_and_send_back_are_about_all_of_them(desk, written):  # noqa: F811
    with desk() as client:
        crowd(client, 5)
        (card,) = load(client, "2026.6.1")["repairs"]
        states = lambda: {r["approval"] for r in client.store.rows("select approval from repairs")}  # noqa: E731
        assert client.post(f"/api/decline/{card['id']}").json()["answers"] == 5 and states() == {"declined"}
        assert client.post(f"/api/undo/{card['id']}").json() == {"approval": "waiting", "answers": 5} and states() == {"waiting"}
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        assert client.post(f"/api/undo/{card['id']}").json() == {"approval": "waiting", "answers": 5} and states() == {"waiting"} and rows(client) == []
        client.post(f"/api/again/{card['id']}", json={"note": "Say it shorter."}).raise_for_status()
        for _ in range(300):
            if not client.get("/api/desk").json()["work"]["again"]:
                break
            time.sleep(0.02)
        assert written.notes == ["", "Say it shorter."]
        assert {json.loads(r["proof"])["note"] for r in client.store.rows("select proof from repairs")} == {"Say it shorter."}
        assert [r["people"] for r in client.get("/api/desk").json()["repairs"]] == [5]


def test_no_decision_on_a_twin_while_the_agent_works_on_the_note(desk, written, monkeypatch):  # noqa: F811
    with desk() as client:
        crowd(client, 3)
        (card,) = load(client, "2026.6.1")["repairs"]
        monkeypatch.setattr(work, "start_again", lambda here, found, note: here.work["again"].append(found["answer"]))
        monkeypatch.setattr("putright.routes_desk.start_again", work.start_again)
        client.post(f"/api/again/{card['id']}", json={"note": "Say it shorter."}).raise_for_status()
        others = [t["id"] for t in client.get(f"/api/twins/{card['id']}").json() if t["id"] != card["id"]]
        assert len(others) == 2 and all(client.post(f"/api/approve/{i}", json={}).status_code == 409 for i in others)


def test_an_answer_of_ones_own_goes_to_all_of_them(desk, written):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", "2026-01-06"), given(10, "bob", "2026-02-17")]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        assert client.post(f"/api/write/{card['answer']}", json={"text": "The Free plan allows 5 exports per day."}).json()["answers"] == 2
        assert {r["person"]: r["message"][:19].strip() for r in rows(client)} == {"ann": "On 6 January 2026 I", "bob": "On 17 February 2026"}
        assert client.get("/api/desk").json()["repairs"][0]["people"] == 2


def test_one_reading_by_a_person_settles_all_of_them(desk, monkeypatch):  # noqa: F811
    async def reading(*_):
        return {"standing": engine.UNKNOWN, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk() as client:
        (card,) = crowd(client, 4)["to_read"]
        assert card["people"] == 4
        assert client.post(f"/api/by-hand/{card['answer']}", json={"right": True}).json() == {"ok": True, "answers": 4}
        assert client.get("/api/desk").json()["to_read"] == [] and {a["status"] for a in client.store.rows("select status from answers")} == {"fine"}


def test_one_doubt_of_a_person_is_about_all_of_them(desk, written, monkeypatch):  # noqa: F811
    async def reading(*_):
        return {"standing": engine.UNKNOWN, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk() as client:
        (card,) = crowd(client, 4)["to_read"]
        client.post(f"/api/by-hand/{card['answer']}", json={"right": False, "note": "It is per week."}).raise_for_status()
        for _ in range(300):
            seen = client.get("/api/desk").json()
            if not seen["work"]["again"]:
                break
            time.sleep(0.02)
        assert written.notes == ["It is per week."] and [(r["people"], r["status"]) for r in seen["repairs"]] == [(4, "repaired")]


def test_a_stop_between_two_copies_asks_no_model_again(desk, written, asked, monkeypatch):  # noqa: F811
    keep, seen = engine._keep, []

    def stop(store, answer, *args, **more):
        seen.append(answer["id"])
        if len(seen) == 3:
            raise RuntimeError("the program was stopped")
        return keep(store, answer, *args, **more)

    monkeypatch.setattr(engine, "_keep", stop)
    with desk() as client:
        crowd(client, 6)
        load(client, "2026.6.1")
        assert client.store.one("select count(*) as n from repairs")["n"] == 2
    monkeypatch.setattr(engine, "_keep", keep)
    with desk() as client:
        (card,) = quiet(client)["repairs"]
        assert (card["people"], len(written.notes), asked.calls) == (6, 1, 1)


def test_twins_stay_together_on_the_next_version(desk, folder, written, asked):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        crowd(client, 5)
        (card,) = load(client, "2026.6.1")["repairs"]
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        rows(client)
        seen = load(client, "2026.9.1")
        waits = [r for r in seen["repairs"] if r["approval"] == "waiting"]
        assert [r["people"] for r in waits] == [5] and (len(written.notes), asked.calls) == (2, 1)


def test_a_greeting_to_one_of_them_does_not_part_them_on_the_next_version(desk, folder, written):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann"), given(10, "bob", "2026-02-17"), given(10, "cat", "2026-03-20")]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        text = client.get(f"/api/answer/{card['answer']}").json()["repairs"][-1]["message"]
        client.post(f"/api/approve/{card['id']}", json={"message": f"Hi {card['person'].title()},\n\n{text}"}).raise_for_status()
        assert len(rows(client)) == 3  # collected, so the next letter is one after a letter
        seen, asked_for = load(client, "2026.9.1"), len(written.notes)
        assert [c["answers"] for c in seen["repairs"] if c["approval"] == "waiting"] == [3] and asked_for == 2


def test_what_is_known_of_one_and_not_of_the_other_keeps_them_apart(desk, written):  # noqa: F811
    """One answer is older than the first page we hold. Nobody may say that it was wrong on its day, and of the other one we can."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(77, "early", "2025-11-01"), given(77, "wrong", "2026-01-06")]).raise_for_status()
        seen = quiet(client)
        said = {r["person"]: r["message"] for r in client.store.rows("select a.person, r.message from repairs r join answers a on a.id=r.answer")}
        assert len(seen["repairs"]) == 2 and "does not match the page" in said["early"] and "was wrong" in said["wrong"]


def test_a_day_of_a_page_is_not_taken_for_the_day_of_the_answer():
    told = "Five.\n\nThe page, as it stood on 6 January 2026, says:"
    assert twins.for_day(told, told, "2026-01-06", "2026-02-17") == told
    letter = "On 6 January 2026 I gave you an answer.\n\nThe page of 6 January 2026 said:"
    assert twins.for_day("Hello,\n\n" + letter, letter, "2026-01-06", "2026-02-17") == "Hello,\n\nOn 17 February 2026 I gave you an answer.\n\nThe page of 6 January 2026 said:"


def test_code_is_compared_letter_by_letter():
    one = {"question": "How?", "body": "```python\nfoo(A)\n```", "answered": "2026-01-06", "check_kind": "imports"}
    assert twins.said(one) == twins.said(one | {"question": " how? "}) != twins.said(one | {"body": "```python\nfoo(a)\n```"})


def test_a_ledger_from_before_this_can_be_opened(tmp_path):
    store = Store(tmp_path / "old.db")
    store.add_answer(id="a", source="file", person="p", question="q", body="b", answered="2026-01-06", release="1", check_kind="pages", check={"lines": []}, thread_open=True)
    store.write("insert into repairs(answer,before_release,after_release,method,status,at) values('a','1','2','agent','repaired','x')")
    store.db.close()
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript("drop index repairs_same_as; drop index repairs_alike; alter table repairs drop column same_as; alter table repairs drop column alike; drop table readings;")
    db.close()
    assert [r["id"] for r in Store(tmp_path / "old.db").twins(1)] == [1]
