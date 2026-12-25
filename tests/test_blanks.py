"""A text of blanks is no text, and a guest at an open desk reads no name that stands in a greeting. No model and no network."""
import pytest
from test_for_the_bot import approve_all
from test_handover import HOW, asked, desk, folder, given, quiet, rows  # noqa: F401
from test_objections import letters, told  # noqa: F401
from test_questions import ask, nobody_knows  # noqa: F401

BLANKS = " \n\t  \n     "


def test_blanks_are_no_reply_to_a_customer(told):  # noqa: F811
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "  I still get 10.  "}).raise_for_status()
    (q,) = told.get("/api/desk").json()["questions"]
    assert q["reason"] == "I still get 10."
    assert told.post(f"/api/reply/{q['id']}", json={"text": BLANKS}).status_code == 422
    assert told.store.one("select state, reply from questions where kind='objection'") == {"state": "open", "reply": None}
    told.post(f"/api/reply/{q['id']}", json={"text": "\n Yours gives 10. \n", "anyway": True}).raise_for_status()
    assert letters(told)[0]["objection"]["reply"] == "Yours gives 10."


def test_blanks_are_no_answer_to_a_visitor(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as client:
        ask(client)
        (q,) = client.get("/api/desk").json()["questions"]
        assert client.post(f"/api/reply/{q['id']}", json={"text": BLANKS, "anyway": True}).status_code == 422
        assert client.get("/api/me").json()["answers"] == []


@pytest.mark.parametrize(("path", "body"), [
    ("/api/ask", {"question": BLANKS}), ("/api/failed/a", {"note": BLANKS}), ("/api/object/1", {"note": BLANKS}), ("/api/objections", {"number": 1, "note": BLANKS}), ("/api/again/1", {"note": BLANKS}), ("/api/write/a", {"text": BLANKS, "anyway": True}),
    *(("/api/answers", [given(10) | {name: BLANKS}]) for name in ("question", "answer", "person")),
])  # fmt: skip
def test_no_address_takes_blanks_for_a_text(desk, path, body):  # noqa: F811
    with desk() as client:
        assert client.post(path, json=body).status_code == 422


def test_blanks_around_the_answer_of_a_bot_stay(desk):  # noqa: F811
    """The bot looks for the old answer among its own, so it gets back what it sent."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10) | {"answer": "  The Free plan allows 10 exports per day.\n"}]).raise_for_status()
        quiet(client)
        approve_all(client)
        assert rows(client)[0]["old_answer"] == "  The Free plan allows 10 exports per day.\n"


def test_a_guest_reads_no_name_in_a_greeting(desk):  # noqa: F811
    """In the letter the operator greeted somebody, and so did the bot in its old answer."""
    with desk(on="2026.6.1", open_desk=True) as client:
        client.post("/api/answers", json=[given(10, "ann@example.com") | {"answer": "Hi Ann Miller, the Free plan allows 10 exports per day."}]).raise_for_status()
        quiet(client)
        (card,) = client.get("/api/desk").json()["repairs"]
        letter = client.get(f"/api/answer/{card['answer']}").json()["repairs"][0]["message"]
        client.post(f"/api/approve/{card['id']}", json={"message": f"Dear Ann Miller,\n\n{letter}"}).raise_for_status()
        assert client.get(f"/api/answer/{card['answer']}").text.count("Ann Miller") >= 2, "the operator sees it as it was written"
        del client.headers["x-desk-key"]
        seen = client.get(f"/api/answer/{card['answer']}")
        assert seen.status_code == 200 and "Ann Miller" not in seen.text and "5 exports" in seen.text and HOW in seen.text and 'I told you: \\"the Free plan allows 10' in seen.text
