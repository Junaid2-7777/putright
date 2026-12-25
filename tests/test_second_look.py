"""Faults that a second reader found in the desk, the letters and what a bot collects. No model and no network."""
import importlib.util
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, rows  # noqa: F401
from test_lessons import advised  # noqa: F401
from test_objections import letters, told  # noqa: F401
from test_questions import ask, nobody_knows  # noqa: F401

from putright import engine, facts, routes_desk
from putright.decide import QUIET, TELL, decide
from putright.forget import forget
from putright.libraries import LIBRARIES, from_pages
from putright.outbox import clean, for_somebody_else, without_salutation
from putright.questions import REPLACED, STAYS_AS_IT_IS
from putright.store import today

FIVE = "The Free plan allows 5 exports per day."
HOW, ALIKE = "How many exports does the Free plan allow?", "What does the Free plan allow in exports?"
OPENING = "On 6 January 2026 I gave you an answer that is out of date.\n\n"


def two(client, **more):
    """Two customers with the same outdated answer, and the one card for both."""
    client.post("/api/answers", json=[given(10, "ann", "2026-01-06", **more), given(10, "bob", "2026-02-17", **more)]).raise_for_status()
    (card,) = quiet(client)["repairs"]
    return card


def approve_all(client):
    for r in client.store.rows("select id from repairs where approval='waiting'"):
        client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()


# Whoever is greeted is one person


@pytest.mark.parametrize("greeting", ["Hi Ann,\n\n", "Hello there,\n\n", "Dear Ms. Lopez,\n", "Hey! ", "Hi Élodie,\n\n", "Ann,\n\n", "Good morning Ann Lee,\n\n", "Dear Sir or Madam,\n\n", "Hi Ann - ", "Hello,\r\n\r\n", "Hi, Ann!\n\n", "Dear Customer: "])
def test_a_greeting_is_no_part_of_an_answer(greeting):
    assert without_salutation(greeting + FIVE) == FIVE
    assert clean(greeting + OPENING + FIVE, "", True, "2026-01-06") == FIVE


@pytest.mark.parametrize("text", ["Hi-res exports are limited.\n\nMore.", "Hello World is what it prints.", "Yes,\n\nyou can.", "No,\nyou cannot.", "Dear customers pay more than others.", "Hierarchies are allowed.", "Hey apps are fine",
                                  "Docker Personal, Pro and Team have it.", "High limits,\nlow prices", "Free, Pro\nand Team", "Hello,", "Hi Ann,", "Hello 5 exports a day are free,\n\nMore", OPENING + FIVE])  # fmt: skip
def test_what_only_begins_like_a_greeting_stays(text):
    assert without_salutation(text) == text


@pytest.mark.parametrize("greeting", ["Hi Ann,\n\n", "Ann,\n\n", "Good morning Ann Lee,\n\n"])
def test_another_person_is_not_greeted_by_the_first_ones_name(greeting):
    assert for_somebody_else(greeting + FIVE) == f"Hello,\n\n{FIVE}"


@pytest.mark.parametrize("greeting", ["Hello,\n\n", "Hello there!\n", "Hi all, ", "Dear Sir or Madam,\n\n", "Dear customers,\n", "Hi Team,\n", ""])
def test_a_greeting_for_anybody_stays(greeting):
    assert for_somebody_else(greeting + FIVE) == greeting + FIVE


@pytest.mark.parametrize("opening", ["On 6 January 2026 we told you an old figure, sorry.\n\n", "Sorry, on 6 January 2026 we gave you a wrong figure. ", "We made a mistake.\n\n" + OPENING, "Hello there, on 6 January 2026 I gave you an answer that is out of date.\n\n"])
def test_a_first_sentence_in_other_words_does_not_reach_the_bot(opening):
    assert clean(opening + FIVE + "\n\nWhat changed: It is 5 now.\n\nThe page, as it stood on 1 June 2026, says:\n\n> Five.\n\nA person changed the wording of this message.", "", True, "2026-01-06") == FIVE


def test_the_name_in_an_edited_letter_reaches_one_person(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        card = two(client)
        shown = client.store.one("select a.person, r.message from repairs r join answers a on a.id=r.answer where r.id=?", card["id"])
        client.post(f"/api/approve/{card['id']}", json={"message": f"Hi {shown['person'].title()},\n\n{shown['message']}"}).raise_for_status()
        found = {r["person"]: r for r in rows(client)}
        assert found[shown["person"]]["message"].startswith(f"Hi {shown['person'].title()},")
        (other,) = found.keys() - {shown["person"]}
        assert found[other]["message"].startswith("Hello,\n\nOn ") and shown["person"].title() not in found[other]["message"]
        assert {r["new_answer"] for r in found.values()} == {FIVE}


def test_the_name_in_a_persons_own_answer_reaches_nobody_else(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        card = two(client)
        assert client.post(f"/api/write/{card['answer']}", json={"text": f"Hi Ann,\n\n{FIVE}"}).json()["answers"] == 2, "and a name is no reason to warn"
        assert not any("Ann" in r["message"] + r["new_answer"] for r in rows(client)) and {r["new_answer"] for r in rows(client)} == {FIVE}


# What a customer reads is true, and nothing goes out that no longer holds


def test_a_letter_that_a_newer_page_overtook_is_not_handed_to_a_channel(desk, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk(on="2026.6.1") as client:
        two(client)
        approve_all(client)
        numbers = [r["number"] for r in rows(client)]
        assert client.post("/api/sent", json={"numbers": numbers[:1], "channel": "bot"}).json() == {"yours": numbers[:1], "others": [], "outdated": []}
        load(client, "2026.9.1")
        assert client.post("/api/sent", json={"numbers": numbers, "channel": "bot"}).json() == {"yours": [], "others": [], "outdated": numbers}
        assert client.post("/api/sent", json={"numbers": numbers[:1], "channel": "bot", "sent": False}).json() == {"yours": [], "others": [], "outdated": []}, "one that failed is given back all the same"


def test_a_letter_held_back_at_the_last_moment_is_handed_out_later(desk, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(5) + "\nSupport answers by e-mail.\n"), ("2026-10-01", page(4)))
    with desk(on="2026.6.1") as client:
        two(client)
        approve_all(client)
        numbers = [r["number"] for r in rows(client)]
        client.store.put("found", "2026.10.1")
        assert client.post("/api/sent", json={"numbers": numbers, "channel": "bot"}).json()["outdated"] == numbers
        client.store.put("found", "2026.9.1")
        again = client.get("/api/corrections", params={"after": max(numbers)}).json()
        assert {r["person"] for r in again} == {"ann", "bob"} and min(r["number"] for r in again) > max(numbers)
        assert client.post("/api/sent", json={"numbers": [r["number"] for r in again], "channel": "bot"}).json()["outdated"] == []


def test_a_withdrawal_waits_when_the_page_says_the_old_thing_again(desk, folder, monkeypatch):  # noqa: F811
    async def silent(answer, check, gone, after, on, published, *_, **__):
        proof = {"kind": "pages", "release": after.version, "lines": [], "taken_back": True, "was": check["lines"]}
        return {"method": "agent", "status": "taken back", "code": "", "message": facts.withdrawn(answer["body"], gone, on, published), "reason": "", "steps": [], "proof": proof}

    monkeypatch.setattr(engine, "correct", silent)
    more_versions(folder, ("2026-06-01", "# Prices\n\nThe Pro plan costs $12 per month.\n"), ("2026-09-01", page(10)))
    with desk(on="2026.1.5") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        approve_all(client)
        client.store.put("found", "2026.9.1")
        assert rows(client) == [], "found, and not tested yet"
        client.store.put("found", "")
        assert [r["kind"] for r in rows(client)] == ["taken back"]
        client.store.write("update deliveries set collected=null")
        load(client, "2026.9.1")
        assert rows(client) == [], "tested"


def test_undoing_an_own_answer_brings_the_objection_back(told):  # noqa: F811
    (row,) = rows(told)
    told.post("/api/objections", json={"number": row["number"], "note": "Failed ones too?"}).raise_for_status()
    (before,) = told.get("/api/desk").json()["questions"]
    repair = told.post(f"/api/write/{before['answer']}", json={"text": f"{FIVE} Exports that fail count too.", "anyway": True}).raise_for_status().json()["repair"]
    assert told.get("/api/objections").json()[0]["state"] == "corrected" and told.get("/api/desk").json()["questions"] == []
    told.post(f"/api/undo/{repair}").raise_for_status()
    assert told.get("/api/objections").json()[0]["state"] == "open" and told.get("/api/desk").json()["questions"] == [before]


def test_closing_an_objection_says_what_became_of_the_correction(told, folder):  # noqa: F811
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "I still get 10."}).raise_for_status()
    assert "stays as it is" not in letters(told)[0]["objection"]["said"], "a newer page may change it before anybody reads the note"
    more_versions(folder, ("2026-09-01", page(4)))
    LIBRARIES["exporter"].releases.update(from_pages(folder).releases)
    load(told, "2026.9.1")
    approve_all(told)
    told.post(f"/api/close/{told.get('/api/desk').json()['questions'][0]['id']}").raise_for_status()
    said = next(x["objection"]["said"] for x in letters(told) if x["objection"])
    assert said == REPLACED != STAYS_AS_IT_IS


def test_the_old_answer_given_once_more_after_the_letter_is_told_too(desk):  # noqa: F811
    day = lambda n: str(today() - timedelta(days=n))  # noqa: E731
    with desk(on="2026.6.1") as client:
        for answered, gone, action in ((9, None, TELL), (7, 5, QUIET), (2, 5, TELL)):
            client.post("/api/answers", json=[given(10, "ann", day(answered))]).raise_for_status()
            quiet(client)
            last = client.store.one("select id, action from repairs order by id desc")
            assert last["action"] == action, f"answered {answered} days ago"
            if gone is None:
                client.post(f"/api/approve/{last['id']}", json={}).raise_for_status()
                rows(client)
                client.store.write("update deliveries set sent=?, collected=?", day(5), day(5))


@pytest.mark.parametrize("thread_open,says", [(None, False), (False, True)])
def test_nobody_is_told_that_a_conversation_is_closed_if_nobody_said_so(thread_open, says):
    choice = decide(status="broken", repaired=False, answered=today() - timedelta(days=400), today=today(), thread_open=thread_open, told_before=False)
    assert ("closed" in choice.reason) == says and "can wait" in choice.reason


# One decision is about everybody with the same answer


def test_an_own_answer_before_the_repair_is_for_all_who_got_the_same(desk, monkeypatch):  # noqa: F811
    async def down(*_, **__):
        raise RuntimeError("down")

    monkeypatch.setattr(engine, "correct", down)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, p) for p in ("ann", "bob", "cat")]).raise_for_status()
        (waits,) = quiet(client)["pending"]
        assert waits["answers"] == 3
        assert client.post(f"/api/write/{waits['id']}", json={"text": FIVE}).json()["answers"] == 3
        assert quiet(client)["pending"] == [] and {r["person"] for r in rows(client)} == {"ann", "bob", "cat"}


def test_declining_what_is_decided_already_says_who_decided_it_and_when(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        card = two(client)
        client.post(f"/api/approve/{card['id']}", json={"by": "Kim"}).raise_for_status()
        late = client.post(f"/api/decline/{card['id']}", json={"reason": "Too long.", "by": "Sam"})
        assert late.status_code == 409 and late.json()["detail"].startswith("Kim approved this a moment ago, so it was not declined.")
        assert (late.json()["decided"], late.json()["by"]) == ("approved", "Kim") and late.json()["at"]
        assert {r["approval"] for r in client.store.rows("select approval from repairs")} == {"approved"} and client.get("/api/lessons").json() == []
        client.post(f"/api/undo/{card['id']}").raise_for_status()
        assert client.post(f"/api/decline/{card['id']}").json()["answers"] == 2
        assert client.post(f"/api/decline/{card['id']}").json() == {"ok": True, "answers": 0}, "the same button pressed twice"
        late = client.post(f"/api/decline/{card['id']}", json={"reason": "Too long."})
        assert late.status_code == 409 and late.json()["detail"] == "Somebody declined this a moment ago, and your reason was not kept."


def test_how_long_ago_somebody_decided():
    from datetime import UTC, datetime, timedelta

    then = lambda **ago: routes_desk.ago((datetime.now(UTC) - timedelta(**ago)).isoformat(timespec="seconds"))  # noqa: E731
    assert [then(seconds=5), then(minutes=1), then(minutes=59), then(hours=1), then(hours=23)] == ["a moment ago", "1 minute ago", "59 minutes ago", "1 hour ago", "23 hours ago"]
    assert routes_desk.ago("2026-01-06T10:00:00+00:00") == "on 6 January 2026"


# Who may read what, and what an address may hold


@pytest.mark.parametrize("path", ["object", "undo", "decline", "approve", "again", "twins"])
def test_a_number_that_no_ledger_can_hold_is_refused(desk, path):  # noqa: F811
    with desk(on="2026.6.1") as client:
        for number in (10**30, -1):
            reply = client.get(f"/api/{path}/{number}") if path == "twins" else client.post(f"/api/{path}/{number}", json={"note": "Not so."})
            assert reply.status_code == 422


def test_a_guest_reads_neither_names_nor_who_decided(desk, advised):  # noqa: F811
    with desk(on="2026.6.1", open_desk=True) as client:
        card = two(client, question=HOW)
        client.post(f"/api/decline/{card['id']}", json={"reason": "Always say when the count resets.", "by": "Priya Nair"}).raise_for_status()
        client.post("/api/answers", json=[given(10, "cat", question=ALIKE)]).raise_for_status()
        quiet(client)
        kept = client.store.one("select r.answer, r.proof from repairs r where r.id=(select max(id) from repairs)")
        assert "Priya" in kept["proof"], "the desk knows who decided"
        approve_all(client)
        number = next(r["number"] for r in rows(client))
        client.post("/api/objections", json={"number": number, "note": "Failed ones too?"}).raise_for_status()
        guest = TestClient(client.app)
        seen = guest.get(f"/api/answer/{kept['answer']}")
        assert "Always say when" in seen.text and "Priya" not in seen.text
        (q,) = guest.get("/api/desk").json()["questions"]
        assert guest.get(f"/api/question/{q['id']}").json()["person"] == "Somebody"
        assert client.get(f"/api/question/{q['id']}").json()["person"] == "cat"


def test_what_the_desk_said_about_a_forgotten_person_is_gone_everywhere(desk, advised):  # noqa: F811
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "ann", question=HOW)]).raise_for_status()
        (card,) = quiet(client)["repairs"]
        client.post(f"/api/decline/{card['id']}", json={"reason": "Annabel Lee has the old contract."}).raise_for_status()
        client.post("/api/answers", json=[given(10, "cat", question=ALIKE)]).raise_for_status()
        quiet(client)
        approve_all(client)
        dump = lambda: "\n".join(client.store.db.iterdump())  # noqa: E731
        assert "Annabel" in client.store.one("select proof from repairs order by id desc")["proof"], "the lesson was given to the agent for somebody else"
        forget(client.store, "ann")
        assert "Annabel" not in dump() and client.store.one("select count(*) as n from answers where person='cat'")["n"] == 1


def test_why_a_question_had_no_answer_is_forgotten_with_the_person(desk, nobody_knows):  # noqa: F811
    nobody_knows.reason = "Annabel asks about stickers."
    with desk(on="2026.6.1") as client:
        ask(client)
        forget(client.store, client.store.one("select person from questions")["person"])
        assert "Annabel" not in "\n".join(client.store.db.iterdump())


# The agent and the bot


def test_only_what_a_person_approved_is_called_so(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        two(client)
        approve_all(client)
        lines = lambda: engine.remembered_lines(client.store, "How many exports a day do I get?", LIBRARIES["exporter"].lab("2026.6.1"))  # noqa: E731
        assert lines() != []
        client.store.write("update repairs set decided_by='Putright'")
        assert lines() == []


def test_a_question_answered_by_a_person_is_not_asked_again(desk, nobody_knows, monkeypatch):  # noqa: F811
    """The answer comes in just after the program has listed what it wants to ask again."""
    with desk(on="2026.6.1") as client:
        ask(client)
        client.store.write("update questions set why='no model'")
        read, box = client.store.rows, {"replied": False}

        def answered_in_between(sql, *values):
            found = read(sql, *values)
            if "from questions" in sql and "state='working'" in sql and found and not box["replied"]:
                box["replied"] = True
                client.store.write("update questions set state='answered', said='Ten a day.'")
            return found

        monkeypatch.setattr(client.store, "rows", answered_in_between)
        client.post("/api/carry-on")
        time.sleep(0.2)
        assert box["replied"] and client.store.one("select state, said from questions") == {"state": "answered", "said": "Ten a day."} and nobody_knows.calls == 1


def test_the_example_bot_changes_only_the_wrong_part(monkeypatch):
    made = importlib.util.spec_from_file_location("your_bot", Path(__file__).parents[1] / "examples" / "your_bot.py")
    bot = importlib.util.module_from_spec(made)
    made.loader.exec_module(bot)
    long = "Exports are CSV files. You get 10 a day. They stay for a week."
    monkeypatch.setattr(bot, "answers", {"How?": long, "Why?": long, "What?": "You get 10 a day."})
    bot.replace("How?", long, "You get 5 a day.", "You get 10 a day.")
    assert bot.answers == {"How?": long.replace("10", "5"), "Why?": long.replace("10", "5"), "What?": "You get 10 a day."}
    bot.replace("How?", "You get 5 a day.", "They stay for a month.", "They stay for a week.")
    assert bot.answers["How?"] == "Exports are CSV files. You get 5 a day. They stay for a month."
    bot.replace("How?", "They stay for a month.", "")
    assert bot.answers["How?"] == "", "taken back"


def test_a_file_that_is_read_again_does_not_reopen_a_conversation(desk, tmp_path):  # noqa: F811
    """The bot closed it after the file was written. On the next start the file still says that it is open."""
    file = tmp_path / "past.csv"
    file.write_text("person,question,answer,date,open\nann,How many exports?,The Free plan allows 10 exports per day.,2026-01-06,yes\n", encoding="utf-8")
    is_open = lambda client: client.store.one("select thread_open, open_known from answers")  # noqa: E731
    with desk(on="2026.6.1", answers=file) as client:
        assert is_open(client) == {"thread_open": 1, "open_known": 1}
        assert client.post("/api/answers", json=[given(10, "ann", open=False)]).json()["updated"] == 1
    with desk(answers=file) as client:
        assert is_open(client) == {"thread_open": 0, "open_known": 1}
        assert client.post("/api/answers", json=[given(10, "ann", open=True)]).json()["updated"] == 1, "the bot knows it now"
        assert is_open(client) == {"thread_open": 1, "open_known": 1}


def test_a_name_in_an_own_answer_is_no_lesson(desk, advised):  # noqa: F811
    with desk(on="2026.6.1") as client:
        card = two(client, question=HOW)
        client.post(f"/api/write/{card['answer']}", json={"text": f"Hi Ann,\n\n{FIVE}"}).raise_for_status()
        client.post("/api/answers", json=[given(10, "cat", question=ALIKE)]).raise_for_status()
        quiet(client)
        assert FIVE in "".join(advised[-1]) and "Ann" not in "".join(advised[-1])
        assert client.get("/api/lessons").json()[0]["said"] == FIVE


@pytest.mark.parametrize("stops_in", ["written_by_hand", "approve_all"])
def test_an_own_answer_that_was_cut_short_can_be_given_again(desk, monkeypatch, stops_in):  # noqa: F811
    from putright import routes_desk
    from putright.store import Store

    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, p) for p in ("ann", "bob", "cat")]).raise_for_status()
        (card,) = quiet(client)["repairs"]
        where, calls = (routes_desk if stops_in == "written_by_hand" else Store), []
        whole = getattr(where, stops_in)

        def stops(*args, **more):
            calls.append(1)
            if len(calls) == (2 if stops_in == "written_by_hand" else 1):
                raise KeyError("the program was stopped")
            return whole(*args, **more)

        monkeypatch.setattr(where, stops_in, stops)
        with pytest.raises(KeyError):
            client.post(f"/api/write/{card['answer']}", json={"text": FIVE})
        monkeypatch.setattr(where, stops_in, whole)
    with desk() as client:
        shown = quiet(client)
        assert sum(c["answers"] for c in shown["repairs"]) + sum(c["answers"] for c in shown["pending"]) == 3, "nobody is lost"
        for _ in range(3):
            left = [c for c in client.get("/api/desk").json()["repairs"] if c["approval"] == "waiting"]
            if left:
                client.post(f"/api/write/{left[0]['answer']}", json={"text": FIVE}).raise_for_status()
        assert sorted(r["person"] for r in rows(client)) == ["ann", "bob", "cat"] and {r["new_answer"] for r in rows(client)} == {FIVE}


def test_a_second_try_that_finds_nothing_costs_nobody_the_first_letter(desk, monkeypatch):  # noqa: F811
    """A note about the wording ended with "No correction passed", and the letter that had passed was gone."""
    write = engine.correct

    async def correct(answer, check, gone, after, on, published, watch=None, note="", last_told="", before=None):
        if note:
            return {"method": "agent", "status": "needs a person", "code": "", "message": "", "reason": "Nothing shorter passed.", "steps": [{"step": "draft", "about": "5.", "ok": False}], "proof": {"trace": "t2"}}
        return await write(answer, check, gone, after, on, published, watch, note, last_told, before)

    monkeypatch.setattr(engine, "correct", correct)
    with desk(on="2026.6.1") as client:
        card = two(client)
        before = client.get(f"/api/answer/{card['answer']}").json()["repairs"][-1]
        client.post(f"/api/again/{card['id']}", json={"note": "One word is enough."}).raise_for_status()
        for _ in range(500):
            if not client.get("/api/desk").json()["work"]["again"]:
                break
            time.sleep(0.02)
        after = client.get(f"/api/answer/{card['answer']}").json()["repairs"][-1]
        same = ("status", "message", "action", "action_reason", "approval", "steps", "reason")
        assert {k: after[k] for k in same} == {k: before[k] for k in same} and after["proof"].pop("tried") == {"reason": "Nothing shorter passed.", "steps": [{"step": "draft", "about": "5.", "ok": False}], "trace": "t2"}
        assert after["proof"] == before["proof"] and client.get("/api/desk").json()["events"][0]["text"].startswith("The new try found nothing that passed the checks")
        assert client.post(f"/api/approve/{card['id']}", json={}).json()["answers"] == 2, "and it can still be approved, for everybody who got the same answer"
