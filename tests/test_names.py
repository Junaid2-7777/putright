"""Who decided: a name that a decision may carry, and what the program and the recording script did themselves. No model and no network."""
import json
import time

import pytest
from test_handover import asked, desk, folder, given, load, page, quiet, rows  # noqa: F401
from test_lessons import advised  # noqa: F401

from putright.store import PROGRAM, SCRIPT, Store, told


@pytest.fixture
def three(desk, advised):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, who, question=f"How many exports for {who}?") for who in ("ann", "bob", "cat")]).raise_for_status()
        quiet(client)
        client.cards = {r["person"]: r for r in load(client, "2026.6.1")["repairs"]}
        yield client


def log(client, **headers):
    return [e["text"] for e in client.get("/api/desk", headers=headers).json()["events"]]


def test_an_approval_carries_the_name_into_the_repair_and_the_log(three):
    card = three.cards["ann"]
    three.post(f"/api/approve/{card['id']}", json={"by": "  priya   Nair "}).raise_for_status()
    assert three.store.one("select decided_by from repairs where id=?", card["id"])["decided_by"] == "priya Nair"
    assert log(three)[0] == "Priya Nair approved the correction."
    assert next(r for r in three.get("/api/desk").json()["repairs"] if r["id"] == card["id"])["decided_by"] == "priya Nair"
    three.post(f"/api/undo/{card['id']}", json={"by": "Sam"}).raise_for_status()
    assert log(three)[0].startswith("Sam took an approval back.") and three.store.one("select decided_by from repairs where id=?", card["id"])["decided_by"] == ""


def test_every_other_decision_can_be_signed(three):
    a, b, c = (three.cards[who] for who in ("ann", "bob", "cat"))
    three.post(f"/api/decline/{a['id']}", json={"reason": "Too long.", "by": "Ana"}).raise_for_status()
    assert log(three)[0] == "Ana declined a repair: Too long."
    three.post(f"/api/again/{b['id']}", json={"note": "Say it shorter.", "by": "Ben"}).raise_for_status()
    for _ in range(300):
        if not three.get("/api/desk").json()["work"]["again"]:
            break
        time.sleep(0.02)
    assert "Ben sent a repair back: Say it shorter." in log(three)
    three.post(f"/api/write/{c['answer']}", json={"text": "The Free plan allows 5 exports per day.", "by": "Cleo"}).raise_for_status()
    assert "Cleo wrote the answer themselves." in log(three) and {r["by"] for r in three.get("/api/lessons").json()} == {"Ana", "Ben", "Cleo"}


def test_without_a_name_it_is_a_person(three):
    three.post(f"/api/decline/{three.cards['ann']['id']}").raise_for_status()
    three.post(f"/api/approve/{three.cards['bob']['id']}", json={}).raise_for_status()
    assert log(three)[:2] == ["A person approved the correction.", "A person declined a repair."]


@pytest.mark.parametrize("name", ["Putright", " putright ", SCRIPT])
def test_nobody_signs_as_the_program(three, name):
    three.post(f"/api/approve/{three.cards['ann']['id']}", json={"by": name}).raise_for_status()
    assert log(three)[0] == "A person approved the correction."


def test_guests_and_customers_read_no_name(desk, advised):  # noqa: F811
    with desk(open_desk=True) as client:
        client.post("/api/answers", json=[given(10, "ann")]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        client.post(f"/api/approve/{card['id']}", json={"by": "Priya"}).raise_for_status()
        assert "Priya" in client.get("/api/desk").text and "Priya" in client.get(f"/api/answer/{card['answer']}").text
        guest = {"x-desk-key": ""}
        seen = client.get("/api/desk", headers=guest).raise_for_status()
        assert "Priya" not in seen.text and "A person approved the correction." in seen.text
        assert "Priya" not in client.get(f"/api/answer/{card['answer']}", headers=guest).raise_for_status().text and "Priya" not in json.dumps(rows(client))


def test_the_recording_script_signs_what_it_approves():
    store = Store()
    store.add_answer(id="a", source="file", person="p", question="q", body="b", answered="2026-01-06", release="1", check_kind="pages", check={"lines": []}, thread_open=True)
    store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,proof,action,at) values('a','1','2','agent','repaired','x','x','{\"lines\": []}','tell','2026-06-01')")
    store.approve(1, by=SCRIPT)
    assert store.one("select decided_by from repairs")["decided_by"] == SCRIPT
    assert told(store.one("select * from events"))["text"] == "The recording script approved the correction."
    assert told({"text": "Putright confirmed it.", "by": PROGRAM}) == {"text": "Putright confirmed it."}
