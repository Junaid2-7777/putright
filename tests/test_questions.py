"""A question that no program can answer is kept, a person can answer it, and the visitor reads why. No model and no network."""
import json
import time

import httpx
import pytest
from test_handover import asked, desk, folder, load, more_versions, page, quiet, stands_on  # noqa: F401

from putright import by_person, facts, questions
from putright.libraries import LIBRARIES
from putright.settings import NoKey

ASKED = "How many ZEBRA stickers come with the Pro plan?"


@pytest.fixture
def nobody_knows(monkeypatch):
    """The agent gives no answer. why, reason and off_topic can be set, or an error to raise."""
    box = type("Agent", (), {"why": "silent", "reason": "No line speaks of stickers.", "error": None, "calls": 0, "answers": False})()

    async def state(question, pages, watch=None, lessons=(), **_):
        box.calls += 1
        watch({"step": "search", "about": "stickers", "ok": True})
        if box.error:
            raise box.error
        if box.answers:
            return facts.Said(facts.Stated(answer="The Free plan allows 5 exports per day.", because=[1]), stands_on(pages.version), None, [], 1, 1)
        return facts.Said(facts.CannotSay(off_topic=box.why == "off topic", reason=box.reason), [], None, [], 1, 1, box.why == "silent", box.why)

    monkeypatch.setattr(questions, "state", state)
    return box


def ask(client, question=ASKED):
    client.get("/api/me")
    client.post("/api/ask", json={"question": question}).raise_for_status()
    return settled(client)


def settled(client):
    for _ in range(500):
        me = client.get("/api/me").json()
        if (me["answers"] or me["waiting"]) and not any(w["state"] == "working" for w in me["waiting"]):
            return me
        time.sleep(0.02)
    raise AssertionError(me)


def test_an_open_question_is_on_the_desk_with_everything_that_is_known(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as client:
        ask(client)
        (q,) = client.get("/api/desk").json()["questions"]
        assert (q["question"], q["why"], q["reason"], q["version"], q["steps"], q["kind"]) == (ASKED, "silent", "No line speaks of stickers.", "2026.6.1", 1, "question")
        assert q["person"].startswith("visitor-") and q["asked"] and client.get(f"/api/question/{q['id']}").json()["steps"] == [{"step": "search", "about": "stickers", "ok": True}]
    with desk() as client:
        assert [q["question"] for q in client.get("/api/desk").json()["questions"]] == [ASKED], "a restart does not lose it"


def test_a_long_reason_is_cut_between_two_words(desk, nobody_knows):  # noqa: F811
    nobody_knows.reason = "The pages speak of elephants. " * 60
    with desk() as client:
        ask(client)
        seen = client.get("/api/desk").json()
        logged = next(e["text"] for e in seen["events"] if e["kind"] == "declined")
        for text, words in ((seen["questions"][0]["reason"], 0), (logged, 7)):
            assert text.endswith(" …") and set(text.split()[words:-1]) == {"The", "pages", "speak", "of", "elephants."}


def test_an_answered_question_leaves_nothing_behind(desk, nobody_knows):  # noqa: F811
    nobody_knows.answers = True
    with desk(on="2026.6.1") as client:
        assert len(ask(client)["answers"]) == 1
        assert client.store.rows("select * from questions") == [] and client.get("/api/desk").json()["questions"] == []


@pytest.mark.parametrize(("why", "words"), [
    ("silent", "The pages of 1 June 2026 leave this open"),
    ("disputed", "What the pages of 1 June 2026 say about this can be read in more than one way"),
    ("unchecked", "it could not be checked"),
    ("no model", "I could not reach the AI model"),
    ("stopped", "I found no answer that passes my checks"),
    ("", "I found no answer that passes my checks"),
    ("language", "I can only read questions in English"),
])  # fmt: skip
def test_the_visitor_reads_the_true_reason(desk, nobody_knows, why, words):  # noqa: F811
    nobody_knows.why = why
    with desk(on="2026.6.1") as client:
        (left,) = ask(client)["waiting"]
        assert left["state"] == "failed" and words in left["reason"] and left["with_a_person"] and left["reason"].endswith(questions.WITH_A_PERSON)
        assert ("The pages of" in left["reason"]) == (why == "silent"), "only a page that was read and is silent is said to be silent"
        assert "stickers" not in left["reason"]


def test_a_question_about_something_else_goes_to_nobody(desk, nobody_knows):  # noqa: F811
    nobody_knows.why = "off topic"
    with desk(on="2026.6.1") as client:
        (left,) = ask(client)["waiting"]
        assert left["reason"] == "I only answer questions about Exporter." and not left["with_a_person"]
        assert client.get("/api/desk").json()["questions"] == [] and client.store.one("select state from questions")["state"] == "closed"


@pytest.mark.parametrize("error", [NoKey("no key"), httpx.ConnectError("no route"), ValueError("a fault of ours")])
def test_a_provider_that_fails_is_no_page_that_is_silent(desk, nobody_knows, error):  # noqa: F811
    nobody_knows.error = error
    with desk(on="2026.6.1") as client:
        (left,) = ask(client)["waiting"]
        assert "page" not in left["reason"].removesuffix(questions.WITH_A_PERSON) and "no key" not in left["reason"] and "no route" not in left["reason"]
        assert client.get("/api/desk").json()["questions"][0]["why"] == ("error" if isinstance(error, ValueError) else "no model")
        nobody_knows.error, nobody_knows.answers = None, True
        client.post("/api/carry-on").raise_for_status()
        assert len(settled(client)["answers"]) == 1, "it is asked again once the model is back"


def test_the_desk_says_when_carry_on_would_ask_a_question_again(desk, nobody_knows):  # noqa: F811
    for why, again in (("silent", False), ("no model", True)):
        nobody_knows.why = why
        with desk() as client:
            client.store.write("delete from questions")
            ask(client)
            assert client.get("/api/desk").json()["can_carry_on"] is again
            assert client.post("/api/carry-on").status_code == (200 if again else 409)


def test_a_question_that_a_restart_cut_short_is_asked_again(desk, nobody_knows):  # noqa: F811
    nobody_knows.answers = True
    with desk(on="2026.6.1") as client:
        client.get("/api/me")
        cookies, who = client.cookies, client.get("/api/me")
        assert who.status_code == 200
        import hashlib

        person = "visitor-" + hashlib.sha256(cookies["putright"].encode()).hexdigest()[:24]
        client.store.write("insert into questions(id,person,question,asked,version) values('q1',?,?,'2026-12-24','2026.6.1')", person, ASKED)
    with desk() as client:
        client.cookies = cookies
        assert [a["id"] for a in settled(client)["answers"]] == ["q1"] and client.store.rows("select * from questions") == []


def test_a_person_answers_and_the_visitor_reads_who_wrote_it(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as client:
        ask(client)
        key = client.get("/api/desk").json()["questions"][0]["id"]
        client.post(f"/api/reply/{key}", json={"text": "There are no stickers in any plan."}).raise_for_status()
        me = client.get("/api/me").json()
        assert me["waiting"] == [] and me["answers"][0]["by_person"] and me["answers"][0]["question"] == ASKED
        assert me["answers"][0]["body"] == f"There are no stickers in any plan.\n\n{by_person.MARK}"
        assert client.get("/api/desk").json()["questions"] == [] and client.post(f"/api/reply/{key}", json={"text": "Twice."}).status_code == 409
        kept = client.store.one("select * from questions")
        assert (kept["state"], kept["reply"]) == ("replied", "There are no stickers in any plan.") and kept["replied"]


def test_a_number_that_no_page_holds_is_a_warning_and_no_refusal(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as client:
        ask(client)
        key = client.get("/api/desk").json()["questions"][0]["id"]
        body = {"text": "The Pro plan comes with 9,999 stickers."}
        stopped = client.post(f"/api/reply/{key}", json=body)
        assert stopped.status_code == 409 and "9,999" in stopped.json()["warnings"][0].replace("9999", "9,999") and "send it anyway" in stopped.json()["detail"]
        assert client.get("/api/me").json()["answers"] == []
        client.post(f"/api/reply/{key}", json=body | {"anyway": True}).raise_for_status()
        assert "9,999 stickers" in client.get("/api/me").json()["answers"][0]["body"]


def test_what_a_person_answered_is_read_again_when_the_pages_say_something_new(desk, folder, nobody_knows, asked):  # noqa: F811
    """The person writes what the page says today. In September it says something else, and the visitor hears of it like of any other answer."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk(on="2026.6.1") as client:
        ask(client, "How many exports are there?")
        key = client.get("/api/desk").json()["questions"][0]["id"]
        client.post(f"/api/reply/{key}", json={"text": "The Free plan allows 5 exports per day."}).raise_for_status()
        load(client, "2026.9.1")
        assert client.store.one("select status from answers")["status"] == "broken"
        (card,) = client.get("/api/desk").json()["repairs"]
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        letter = client.get("/api/me").json()["answers"][0]["corrections"][0]["message"]
        assert "4 exports" in letter and by_person.MARK not in letter


def test_a_question_can_be_closed_and_the_visitor_is_told(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as client:
        ask(client)
        key = client.get("/api/desk").json()["questions"][0]["id"]
        client.post(f"/api/close/{key}").raise_for_status()
        (left,) = client.get("/api/me").json()["waiting"]
        assert left["reason"].endswith(questions.CLOSED) and not left["with_a_person"] and client.get("/api/desk").json()["questions"] == []


def test_only_the_operator_reads_and_answers_questions(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as client:
        ask(client)
        key = client.get("/api/desk").json()["questions"][0]["id"]
        client.headers.pop("x-desk-key")
        assert [client.get(f"/api/question/{key}").status_code, client.post(f"/api/reply/{key}", json={"text": "No."}).status_code, client.post(f"/api/close/{key}").status_code] == [403] * 3


def test_plain_gives_back_what_the_person_wrote():
    text = "The limit is 5.\n\nIt is counted for each day."
    assert by_person.plain(by_person.signed(text)) == by_person.plain(by_person.letter(text, "5 March 2025")) == by_person.plain(text) == text


def test_the_contact_line_of_the_service_follows(desk, folder, nobody_knows):  # noqa: F811
    about = json.loads((folder / "service.json").read_text(encoding="utf-8"))
    (folder / "service.json").write_text(json.dumps(about | {"contact": "You can also write to help@example.com."}), encoding="utf-8")
    with desk(on="2026.6.1") as client:
        assert LIBRARIES["exporter"].contact and ask(client)["waiting"][0]["reason"].endswith("You can also write to help@example.com.")
