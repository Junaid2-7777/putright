"""A customer says that a correction is not right. A person reads it, and nothing changes by itself. No model and no network."""
import pytest
from test_handover import asked, desk, folder, given, mine, quiet, rows  # noqa: F401

from putright.questions import STAYS_AS_IT_IS

OWN = "The Free plan allows 5 exports per day. Exports that fail are not counted."


@pytest.fixture
def told(desk):  # noqa: F811
    """A visitor and a customer of a bot were both corrected from 10 to 5. The second one asked long ago, and the conversation is closed."""
    with desk(on="2026.6.1") as client:
        mine(client, exports=10)
        client.store.write("update answers set status='broken'")
        client.store.write("insert into results(answer,release,verdict,detail,at) values('mine','2026.6.1','broken','{\"gone\": [], \"lines\": []}','')")
        client.post("/api/answers", json=[given(10, "bob", open=False)]).raise_for_status()
        quiet(client)
        if not client.store.one("select 1 from repairs where answer='mine'"):
            client.post("/api/carry-on")
            quiet(client)
        for r in client.store.rows("select id from repairs"):
            client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
        yield client


def letters(client):
    return client.get("/api/me").json()["answers"][0]["corrections"]


def test_an_objection_of_a_visitor_waits_on_the_desk_and_changes_nothing(told):
    before = told.store.rows("select * from answers"), told.store.rows("select * from repairs")
    repair = letters(told)[0]["repair"]
    told.post(f"/api/object/{repair}", json={"note": "I still get 10."}).raise_for_status()
    (q,) = told.get("/api/desk").json()["questions"]
    assert (q["kind"], q["reason"], q["answer"], q["repair"], q["question"]) == ("objection", "I still get 10.", "mine", repair, "How many exports?")
    assert (told.store.rows("select * from answers"), told.store.rows("select * from repairs")) == before
    seen = letters(told)[0]["objection"]
    assert seen["note"] == "I still get 10." and seen["state"] == "open" and "A person at the desk will read your note." in seen["said"]
    again = told.post(f"/api/object/{repair}", json={"note": "I still get 10."})
    assert again.status_code == 409 and len(told.get("/api/desk").json()["questions"]) == 1


def test_only_the_one_who_was_corrected_can_object(told):
    repair = letters(told)[0]["repair"]
    told.cookies.clear()
    assert told.post(f"/api/object/{repair}", json={"note": "I still get 10."}).status_code == 404
    bobs = told.store.one("select r.id from repairs r join answers a on a.id=r.answer where a.person='bob'")["id"]
    assert told.post(f"/api/object/{bobs}", json={"note": "I still get 10."}).status_code == 404


def test_a_reply_reaches_the_customer(told):
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "I still get 10."}).raise_for_status()
    key = told.get("/api/desk").json()["questions"][0]["id"]
    text = "Your contract from last year still gives you 10."
    stopped = told.post(f"/api/reply/{key}", json={"text": text})
    assert stopped.status_code == 409 and "10" in stopped.json()["detail"], "it is looked over like every other text that goes to a customer"
    told.post(f"/api/reply/{key}", json={"text": text, "anyway": True}).raise_for_status()
    seen = letters(told)[0]["objection"]
    assert (seen["state"], seen["reply"]) == ("replied", "Your contract from last year still gives you 10.") and told.get("/api/desk").json()["questions"] == []


def test_an_objection_can_be_closed(told):
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "I still get 10."}).raise_for_status()
    told.post(f"/api/close/{told.get('/api/desk').json()['questions'][0]['id']}").raise_for_status()
    assert letters(told)[0]["objection"]["said"] == STAYS_AS_IT_IS


def test_a_better_answer_after_an_objection_is_a_second_correction(told):
    """The customer was told about this version once already, and gets this one all the same."""
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "Failed ones too?"}).raise_for_status()
    told.post("/api/write/mine", json={"text": OWN}).raise_for_status()
    both = letters(told)
    assert len(both) == 2 and OWN in both[1]["message"] and both[0]["objection"]["state"] == "corrected" and both[1]["objection"] is None
    assert told.get("/api/desk").json()["questions"] == [] and told.post("/api/write/mine", json={"text": OWN}).status_code == 409


def test_a_bot_passes_an_objection_on(told):
    (row,) = rows(told)
    assert not row["send"]
    assert told.post("/api/objections", json={"number": 999, "note": "Not so."}).status_code == 404
    told.post("/api/objections", json={"number": row["number"], "note": "Failed ones too?"}).raise_for_status()
    assert told.post("/api/objections", json={"number": row["number"], "note": "Failed ones too?"}).status_code == 409
    (q,) = told.get("/api/desk").json()["questions"]
    assert (q["person"], q["reason"]) == ("bob", "Failed ones too?") and told.get("/api/objections").json()[0]["state"] == "open"
    told.post(f"/api/write/{q['answer']}", json={"text": OWN}).raise_for_status()
    (new,) = rows(told, row["number"])
    assert new["send"] and OWN in new["message"] and new["old_answer"] == row["new_answer"] and new["new_answer"] == OWN, "he complained just now, so he hears of it"
    (seen,) = told.get("/api/objections").json()
    assert (seen["number"], seen["state"], seen["note"]) == (row["number"], "corrected", "Failed ones too?")


def test_the_address_for_bots_needs_its_key(told):
    told.headers.pop("x-bot-key")
    assert [told.post("/api/objections", json={"number": 1, "note": "Not so."}).status_code, told.get("/api/objections").status_code] == [403, 403]


def test_a_correction_that_nobody_collected_cannot_be_objected_to(told):
    number = told.store.one("select d.id from deliveries d join answers a on a.person=d.person where a.source='file'")["id"]
    assert told.post("/api/objections", json={"number": number, "note": "Not so."}).status_code == 404
