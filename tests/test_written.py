"""A person at the desk writes the answer themselves. It goes out at once, it says who wrote it, and it is watched like any other. No model and no network."""
import json
import sqlite3
import time

import pytest
from test_handover import asked, desk, folder, given, load, mine, more_versions, page, quiet, rows  # noqa: F401
from test_races import a_repair

from putright import by_person, engine, tie
from putright.store import Store

OWN = "The Free plan allows 5 exports per day, and we do not count failed ones."


def answer(client):
    return client.store.one("select * from answers")


@pytest.fixture
def card(desk):  # noqa: F811
    """The page went from 10 to 5. The agent's correction waits."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        yield client


def test_my_own_answer_goes_out_and_says_who_wrote_it(card):
    key = answer(card)["id"]
    found = card.post(f"/api/write/{key}", json={"text": OWN}).raise_for_status().json()
    assert found["action"] == "tell"
    (row,) = rows(card)
    assert row["send"] and row["new_answer"] == OWN and row["kind"] == "corrected"
    assert row["message"] == f"On 6 January 2026 I gave you an answer that needs correcting.\n\n{OWN}\n\nA person wrote this answer. No program has checked it."
    shown = card.get(f"/api/answer/{key}").json()["repairs"]
    assert len(shown) == 1 and shown[0]["method"] == "person" and shown[0]["proof"]["by_person"] and "5 exports" in shown[0]["proof"]["instead_of"]["message"], "what the agent had proposed is kept beside it"
    assert card.get("/api/desk").json()["pending"] == [] and card.post(f"/api/write/{key}", json={"text": OWN}).status_code == 409, "nothing is open any more"


def test_a_figure_that_no_page_holds_has_to_be_confirmed(card):
    """An operator who knows the right number may give it. That was refused before."""
    key, text = answer(card)["id"], "The Free plan allows 9,999 exports per day."
    stopped = card.post(f"/api/write/{key}", json={"text": text})
    assert stopped.status_code == 409 and len(stopped.json()["warnings"]) == 1 and "9999" in stopped.json()["detail"].replace(",", "")
    assert "statements" not in stopped.json()["detail"] and rows(card) == []
    card.post(f"/api/write/{key}", json={"text": text, "anyway": True}).raise_for_status()
    assert rows(card)[0]["new_answer"] == text
    assert json.loads(card.store.one("select proof from repairs")["proof"])["doubts"] == stopped.json()["warnings"]


def test_it_can_be_undone_as_long_as_nobody_has_it(card):
    key = answer(card)["id"]
    repair = card.post(f"/api/write/{key}", json={"text": OWN}).raise_for_status().json()["repair"]
    card.post(f"/api/undo/{repair}").raise_for_status()
    assert rows(card) == [] and answer(card)["status"] == "broken"
    assert card.post(f"/api/again/{repair}", json={"note": "Try again."}).status_code == 409, "the agent does not rewrite what a person wrote"


def test_i_can_write_it_myself_after_the_agent_tried_once_more(card):
    """What was done on the second try stayed listed as work in hand, so the desk showed the agent at work for ever and refused every answer of a person."""
    key = answer(card)["id"]
    card.post(f"/api/again/{card.store.one('select id from repairs')['id']}", json={"note": "Say it shorter."}).raise_for_status()
    for _ in range(500):
        if not (doing := card.get("/api/desk").json()["work"])["again"]:
            break
        time.sleep(0.02)
    assert doing["steps"] == {} and card.post(f"/api/write/{key}", json={"text": OWN}).status_code == 200


def test_an_answer_that_waits_to_be_read_can_be_written_anew(desk, monkeypatch):  # noqa: F811
    async def reading(question, text, pages, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(7)]).raise_for_status()
        (open_one,) = quiet(client)["to_read"]
        client.post(f"/api/write/{open_one['answer']}", json={"text": OWN}).raise_for_status()
        assert client.get("/api/desk").json()["to_read"] == [] and rows(client)[0]["new_answer"] == OWN


def test_what_i_wrote_is_read_again_when_the_pages_say_something_new(desk, folder):  # noqa: F811
    """Approved in June with 5. The page of September says 4, and the letter then names what the person had written and not the frame around it."""
    more_versions(folder, ("2026-09-01", page(4)))
    read = []
    whole = engine.reading

    async def reading(question, text, pages, *more):
        read.append((pages.version, text))
        return await whole(question, text, pages, *more)

    engine_reading, engine.reading = engine.reading, reading
    try:
        with desk(on="2026.6.1") as client:
            client.post("/api/answers", json=[given(10)]).raise_for_status()
            quiet(client)
            client.post(f"/api/write/{answer(client)['id']}", json={"text": OWN}).raise_for_status()
            rows(client)
            load(client, "2026.9.1")
            assert ("2026.9.1", OWN) in read and answer(client)["status"] == "broken"
            (waits,) = client.store.rows("select id, message from repairs where approval='waiting'")
            client.post(f"/api/approve/{waits['id']}", json={}).raise_for_status()
            assert rows(client)[-1]["old_answer"] == OWN and rows(client)[-1]["new_answer"] == "The Free plan allows 4 exports per day."
    finally:
        engine.reading = engine_reading


def test_a_visitor_reads_it_as_a_correction(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        mine(client, exports=5, release="2026.6.1")
        client.store.write("update answers set status='broken'")
        client.store.write("insert into results(answer,release,verdict,detail,at) values('mine','2026.6.1','broken','{\"gone\": []}','')")
        client.post("/api/write/mine", json={"text": OWN}).raise_for_status()
        (letter,) = client.get("/api/me").json()["answers"][0]["corrections"]
        assert letter["message"].endswith(by_person.MARK) and OWN in letter["message"]


def test_nobody_is_written_to_who_should_be_left_alone(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, open=False)]).raise_for_status()
        quiet(client)
        found = client.post(f"/api/write/{answer(client)['id']}", json={"text": OWN}).raise_for_status().json()
        assert found["action"] == "correct quietly" and [(r["send"], r["message"], r["new_answer"]) for r in rows(client)] == [(False, "", OWN)]


def test_only_what_is_open_can_be_written_and_only_by_the_operator(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(5, day="2026-07-01")]).raise_for_status()
        quiet(client)
        key = answer(client)["id"]
        assert client.post(f"/api/write/{key}", json={"text": OWN}).status_code == 409 and client.post("/api/write/nobody", json={"text": OWN}).status_code == 404
        client.headers.pop("x-desk-key")
        assert client.post(f"/api/write/{key}", json={"text": OWN}).status_code == 403


def test_an_old_ledger_learns_of_a_second_round_and_loses_nothing(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""create table answers(id text primary key, source text not null, person text not null, question text not null, body text not null, answered text not null, release text not null, check_kind text not null, check_data text not null, thread_open integer not null, url text,
      stays_on_old integer not null default 0, status text not null default 'confirmed', original_body text, original_release text, closed text);
    create table repairs(id integer primary key, answer text not null references answers(id), before_release text not null, after_release text not null, method text not null, status text not null, code text not null default '', message text not null default '', reason text not null default '',
      proof text not null default '{}', steps text not null default '[]', action text not null default '', action_reason text not null default '', approval text not null default 'waiting', at text not null, unique(answer, after_release));
    create table deliveries(id integer primary key, repair integer not null unique references repairs(id), person text not null, message text not null, sent text not null, seen text, reply text, collected text);
    insert into answers values('mine','live','p','How?','So.','2026-01-06','1','pages','{"lines": []}',1,null,0,'corrected','So.','1',null);
    insert into repairs values(7,'mine','1','0.13.0','agent','repaired','','Not so.','','{}','[]','tell','','approved','2026');
    insert into deliveries values(3,7,'p','Not so.','2026',null,null,null);""")
    old.commit()
    old.close()
    for _ in range(2):  # opened twice: the second time there is nothing left to do
        store = Store(path)
        assert store.rows("select id, message, approval, round from repairs") == [{"id": 7, "message": "Not so.", "approval": "approved", "round": 1}]
        assert store.inbox("p")[0]["answer"] == "mine" and store.rows("pragma foreign_key_check") == []
        assert "repairs(" in store.one("select sql from sqlite_master where name='deliveries'")["sql"].replace('"', "") and store.one("pragma foreign_keys")["foreign_keys"] == 1
        store.db.close()
    store = Store(path)
    with pytest.raises(sqlite3.IntegrityError):
        a_repair(store, "mine")
    store.write("insert into repairs(answer,before_release,after_release,method,status,at,round) values('mine','1','0.13.0','person','repaired','',2)")


def test_it_settles_what_a_person_had_reported_about_an_earlier_version(card):
    key = answer(card)["id"]
    card.store.write("insert into repairs(answer,before_release,after_release,method,status,reason,action,at) values(?,'2026.1.5','2026.1.5','none','needs a person','They say it is wrong.','needs a person','2026')", key)
    assert len(card.get("/api/desk").json()["repairs"]) == 2
    card.post(f"/api/write/{key}", json={"text": OWN}).raise_for_status()
    assert card.store.rows("select 1 from repairs where approval='waiting'") == []


@pytest.mark.parametrize("collected", [True, False], ids=["the bot has sent the first letter", "nobody has collected it yet"])
def test_a_customer_who_objects_to_a_letter_gets_the_next_one(card, collected):
    """It is about the same answer, so it is no second letter for having asked the same thing twice."""
    repair = next(r for r in card.get("/api/desk").json()["repairs"] if r["approval"] == "waiting" and r["action"] == "tell")
    card.post(f"/api/approve/{repair['id']}", json={}).raise_for_status()
    if collected:
        card.get("/api/outbox.csv").raise_for_status()
    letter = card.store.one("select * from deliveries where repair=?", repair["id"])
    card.store.object_to(letter, "That is not what I pay for.", "A person will read it.")
    wrote = card.post(f"/api/write/{repair['answer']}", json={"text": OWN, "anyway": True}).json()
    assert wrote["action"] == "tell", card.store.one("select action_reason from repairs where id=?", wrote["repair"])
    assert OWN in card.store.outbox()[-1]["message"]


def test_the_operator_of_the_recorded_run_can_write_as_well(monkeypatch, tmp_path):
    """No AI is needed for it. The waiting repairs of the recording are real ones."""
    import shutil

    from fastapi.testclient import TestClient

    from putright import web

    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    shutil.copyfile(web.ROOT / "data" / "demo.db", tmp_path / "demo.db")
    with TestClient(web.create(tmp_path / "demo.db", library="demo", recorded=True)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        found = next(r for r in client.get("/api/desk").json()["repairs"] if r["approval"] == "waiting" and r["action"] == "tell")
        warned = client.post(f"/api/write/{found['answer']}", json={"text": "You get 9,999 pulls per hour."})
        assert warned.status_code == 409 and warned.json()["warnings"]
        client.post(f"/api/write/{found['answer']}", json={"text": "You get 9,999 pulls per hour.", "anyway": True}).raise_for_status()
        mine = client.get(f"/api/me?as={found['person']}").json()["answers"][0]
        assert "You get 9,999 pulls per hour." in mine["corrections"][-1]["message"]
