"""Past answers from a file or a bot: read on the pages of their own day, exactly once, whatever stops in the middle. No model and no network."""
import asyncio
import hashlib
import json
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from putright import engine, facts, tie, web, work
from putright.libraries import LIBRARIES, from_pages
from putright.store import today
from putright.watch import look

LINE = {"page": "", "under": "Prices", "text": "The Free plan allows 10 exports per day."}
HOW = "How many exports?"


def page(exports, price=12):
    return f"# Prices\n\nThe Free plan allows {exports} exports per day.\n\nThe Pro plan costs ${price} per month.\n\nAsk us for a longer trial of any plan.\n"


def given(exports, person="ann", day="2026-01-06", **more):
    """The conversation is still open, unless a test says otherwise."""
    return {"question": HOW, "answer": f"The Free plan allows {exports} exports per day.", "person": person, "date": day, "open": True, **more}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A service whose free plan went from 10 exports to 5 on the first of June. Corrections are written by a stand-in."""
    folder = tmp_path / "exporter"
    for day, exports in (("2026-01-05", 10), ("2026-06-01", 5)):
        (folder / day).mkdir(parents=True)
        (folder / day / "prices.md").write_text(page(exports), encoding="utf-8")
    (folder / "service.json").write_text(json.dumps({"name": "Exporter", "sources": {"prices.md": "https://example.com/prices"}, "words": {"plans": ["Free", "Pro"], "counted": {"export": "exports?"}}}), encoding="utf-8")
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")

    async def correct(answer, check, gone, after, on, published, watch=None, note="", last_told="", before=None):
        said = next(s for s in after.statements() if "exports" in s.text)
        lines = [{"page": said.page, "under": said.under, "text": said.text}]
        message = facts.corrected(facts.Said(facts.Stated(answer=said.text, because=[1], changed="The number."), lines, None, [], 1, 1), gone, on, published, check.get("standing") == tie.WRONG, bool(check.get("before_the_pages")), old=facts.answer_in(answer["body"]), pages=after)
        return {"method": "agent", "status": "repaired", "code": facts.quoted(lines), "message": message, "reason": "", "steps": [], "proof": {"lines": lines, "still_true": False}}

    monkeypatch.setattr(engine, "correct", correct)
    return folder


@pytest.fixture
def asked(monkeypatch):
    """A reader that finds the right line every time. Holds what it was asked, and can be made slow, silent or faulty."""
    box = type("Reader", (), {"calls": 0, "slow": 0.0, "silent": False, "fails_on": ""})()

    async def ask(name, rules, prompt, kind, model_name):
        box.calls += 1
        await asyncio.sleep(box.slow)
        if box.silent:
            return None
        said = prompt.split("<answer>\n")[1].split("\n")[0]
        if box.fails_on and box.fails_on in said:
            raise RuntimeError("database is locked")
        line = next(x for x in prompt.split("<lines>\n")[1].split("\n") if "exports" in x)
        number, exports = int(line[1 : line.index("]")]), line.split("allows ")[1].split()[0]
        found = {"because": [number]} if f"allows {exports} " in said else {"against": [number]}
        return tie.Parts(facts=[tie.Part(said=said, **found)]) if kind is tie.Parts else tie.Found(**found, problem="" if "because" in found else f"The page says {exports}.")

    monkeypatch.setattr(tie, "_ask", ask)
    return box


@pytest.fixture
def desk(folder, tmp_path, monkeypatch, asked):
    """Start the program on the same ledger, as often as a test likes."""

    def start(on="", **more):
        monkeypatch.setitem(LIBRARIES, "exporter", from_pages(folder))
        app = web.create(tmp_path / "a.db", library="exporter", **{"begin": next(iter(LIBRARIES["exporter"].releases))} | more)
        if on:
            app.state.store.put("release", on)
        client = TestClient(app, headers={"x-desk-key": app.state.desk_key, "x-bot-key": app.state.bot_key})
        client.store = app.state.store
        return client

    return start


def quiet(client):
    """Wait until nothing runs any more."""
    for _ in range(1500):
        seen = client.get("/api/desk").json()
        if not seen["work"]["running"] and not seen["work"]["looking"]:
            return seen
        time.sleep(0.02)
    raise AssertionError(seen["work"])


def stands_on(version):
    return [{"page": s.page, "under": s.under, "text": s.text} for s in LIBRARIES["exporter"].lab(version).statements() if "exports" in s.text]


def mine(client, exports=10, day="2026-01-06", release="2026.1.5"):
    """An answer given to the visitor who is looking."""
    client.get("/api/me")
    who = hashlib.sha256(client.cookies["putright"].encode()).hexdigest()[:24]
    client.store.add_answer(id="mine", source="live", person=f"visitor-{who}", question=HOW, body=f"The Free plan allows {exports} exports per day.", answered=day, release=release,
                            check_kind="pages", check={"lines": stands_on(release)}, thread_open=True)  # fmt: skip


def report(client, note="This is not right.", **more):
    client.post("/api/failed/mine", json={"note": note, **more}).raise_for_status()
    for _ in range(3000):
        if not client.get("/api/me").json()["answers"][0]["testing"]:
            return
        time.sleep(0.02)
    raise AssertionError("the report is still being tested")


def statuses(client):
    return {a["person"]: a["status"] for a in client.store.rows("select person, status from answers")}


def test_an_answer_that_was_right_on_its_day_is_never_called_wrong(desk):
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "right-then"), given(5, "right-now", "2026-07-01"), given(77, "never-right"), given(5, "early")]).raise_for_status()
        quiet(client)
        said = {r["person"]: r["message"] for r in client.store.rows("select a.person, r.message from repairs r join answers a on a.id=r.answer")}
        assert statuses(client) == {"right-then": "broken", "right-now": "fine", "never-right": "broken", "early": "fine"}
        assert set(said) == {"right-then", "never-right"}
        assert 'I told you: "The Free plan allows 10 exports per day." That is out of date, and I am sorry.' in said["right-then"]
        assert "That was wrong, and I am sorry." in said["never-right"]


def test_an_answer_from_before_the_first_page_we_hold_is_not_called_wrong(desk):
    with desk() as client:
        client.post("/api/answers", json=[given(77, day="2025-11-01")]).raise_for_status()
        quiet(client)
        message = client.store.one("select message from repairs")["message"]
        assert "That does not match the page, and I am sorry." in message and "wrong" not in message
        assert facts.answer_in(message) == "The Free plan allows 10 exports per day."


def more_versions(folder, *versions):
    for day, text in versions:
        (folder / day).mkdir(exist_ok=True)
        (folder / day / "prices.md").write_text(text, encoding="utf-8")


async def stuck(*_, **__):
    return {"method": "agent", "status": "needs a person", "code": "", "message": "", "reason": "The provider was down.", "steps": [], "proof": {}}


def test_a_correction_never_says_what_the_page_said_on_a_day_nobody_knows(desk, folder, monkeypatch):
    """One answer is older than any page we hold. The other was wrong on its day, until a later page came to agree with it."""
    write = engine.correct
    monkeypatch.setattr(engine, "correct", stuck)
    more_versions(folder, ("2026-01-05", page(10)), ("2026-06-01", page(5)), ("2026-09-01", page(3)))
    with desk(on="2026.1.5") as client:
        client.post("/api/answers", json=[given(10, "older", "2025-11-01"), given(5, "agreed-later")]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"older": "fine", "agreed-later": "broken"}
        monkeypatch.setattr(engine, "correct", write)
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        quiet(client)
        assert statuses(client) == {"older": "broken", "agreed-later": "fine"}
        found = {r["person"]: json.loads(r["check_data"]) for r in client.store.rows("select person, check_data from answers")}
        assert found["agreed-later"]["own_day"] == "already broken" and found["agreed-later"]["before_the_pages"], "it was wrong on its day, and nothing that comes later changes that"
        older = client.store.one("select r.id, r.message from repairs r join answers a on a.id=r.answer where a.person='older' and r.approval='waiting'")
        assert "5 January 2026" not in older["message"] and older["message"].startswith("On 1 November 2025 I told you: ")
        client.post(f"/api/approve/{older['id']}", json={}).raise_for_status()
        client.post("/api/release", json={"version": "2026.9.1"}).raise_for_status()
        quiet(client)
        message = client.store.one("select r.message from repairs r join answers a on a.id=r.answer where a.person='agreed-later' and r.after_release='2026.9.1'")["message"]
        assert message.startswith('On 6 January 2026 I told you: "The Free plan allows 5 exports per day." That is out of date') and "1 June 2026" not in message


def test_the_desk_says_what_happened_to_the_answer(desk):
    """Lines that are gone are no proof that the answer was wrong, and an answer that was wrong never lost its lines."""
    with desk() as client:
        client.post("/api/answers", json=[given(10, "gone", open=True), given(77, "wrong", open=True)]).raise_for_status()
        quiet(client)
        client.post(f"/api/approve/{client.store.one('select id from repairs')['id']}", json={}).raise_for_status()
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        quiet(client)
        said = {r["person"]: r["action_reason"] for r in client.store.rows("select a.person, r.action_reason from repairs r join answers a on a.id=r.answer order by r.id desc")}  # the first one of each
        assert said["gone"].startswith("The conversation is still open, and a line under the answer from ") and said["gone"].endswith(" is not on the pages of 1 June 2026.")
        assert said["wrong"].startswith("The conversation is still open, and the answer from ") and said["wrong"].endswith(" does not match the page.")


def test_what_the_page_of_that_day_left_open_is_held_against_the_page_of_today(desk, monkeypatch):
    """The page of January says nothing about the matter, and today's does."""
    whole = engine.reading

    async def reading(question, answer, pages, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""} if pages.version == "2026.1.5" else await whole(question, answer, pages)

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(5, "holds-today"), given(77, "does-not")]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"holds-today": "fine", "does-not": "broken"}
        assert [json.loads(r["check_data"])["own_day"] for r in client.store.rows("select check_data from answers")] == ["unknown", "unknown"]
        message = client.store.one("select message from repairs")["message"]
        assert "That does not match the page, and I am sorry." in message and "wrong" not in message
        assert client.store.one("select count(*) as n from results where release='2026.1.5'")["n"] == 0  # nobody claims that it stood there


@pytest.fixture
def open_answer(desk, monkeypatch):
    """A desk with one answer that no line settles."""

    async def reading(question, answer, pages, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.1.5") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"ann": "unknown"}
        yield client


def test_a_person_can_say_that_an_open_answer_is_right_until_the_pages_say_something_new(open_answer):
    key = open_answer.store.one("select id from answers")["id"]
    assert open_answer.post(f"/api/by-hand/{key}", json={"right": True}, headers={"x-desk-key": "no"}).status_code == 403
    open_answer.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
    assert statuses(open_answer) == {"ann": "fine"}
    assert open_answer.get("/api/desk").json()["cells"][0]["by_hand"] == 1  # the desk must not say that the page says so
    assert open_answer.post(f"/api/by-hand/{key}", json={"right": True}).status_code == 409  # already read
    open_answer.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
    quiet(open_answer)
    assert statuses(open_answer) == {"ann": "unknown"} and not open_answer.store.rows("select 1 from repairs")


def test_an_open_answer_is_read_again_when_the_pages_say_something_new(desk, monkeypatch):
    """January leaves it open. June has a line about it, which contradicts it. Nobody says that it was wrong in January."""
    whole = engine.reading

    async def reading(question, answer, pages, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""} if pages.version == "2026.1.5" else await whole(question, answer, pages)

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.1.5") as client:
        client.post("/api/answers", json=[given(10, "contradicted"), given(5, "borne-out")]).raise_for_status()
        quiet(client)
        assert set(statuses(client).values()) == {"unknown"}
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        quiet(client)
        assert statuses(client) == {"contradicted": "broken", "borne-out": "fine"}
        message = client.store.one("select message from repairs")["message"]
        assert "That does not match the page, and I am sorry." in message and "wrong" not in message


def test_an_open_answer_is_left_alone_when_nothing_new_is_said(open_answer):
    release = engine.Release(LIBRARIES["exporter"].lab("2026.1.5"), LIBRARIES["exporter"].lab("2026.1.5"), "2026-06-01", today())
    assert not engine.something_new(open_answer.store.one("select * from answers"), release)


def test_a_person_can_say_that_an_open_answer_is_wrong_and_the_agent_gets_the_note(open_answer):
    key = open_answer.store.one("select id from answers")["id"]
    assert open_answer.post(f"/api/by-hand/{key}", json={"right": False}).status_code == 422
    open_answer.post(f"/api/by-hand/{key}", json={"right": False, "note": "It is per week."}).raise_for_status()
    for _ in range(200):
        if not open_answer.get("/api/desk").json()["work"]["again"]:
            break
        time.sleep(0.02)
    row = open_answer.store.one("select * from repairs")
    assert row["status"] == "repaired" and row["approval"] == "waiting" and not open_answer.store.rows("select 1 from deliveries")
    assert "That was not good enough, and I am sorry." in row["message"]


def test_an_answer_a_person_calls_wrong_can_be_taken_back(monkeypatch):
    text = facts.withdrawn("The limit is 9.", [], "1 May 2025", "1 June 2026")
    assert "A person has read it since" in text and "said so" not in text and '"The limit is 9."' in text


def test_an_answer_from_the_day_of_the_change_is_not_called_wrong(desk):
    """Nobody knows the hour. The morning answer was right when it was given."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "morning", "2026-06-01"), given(5, "evening", "2026-06-01")]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"morning": "broken", "evening": "fine"}
        assert "That is out of date, and I am sorry." in client.store.one("select message from repairs")["message"]


def test_a_file_without_names_may_grow_at_the_top(desk, tmp_path):
    file, line = tmp_path / "past.csv", "How many exports{}?,The Free plan allows 10 exports per day.,2026-01-06\n"
    for rows in (line.format(1), line.format(2) + line.format(1), line.format(2) + line.format(1) + line.format(1)):
        file.write_text("question,answer,date\n" + rows, encoding="utf-8")
        with desk(answers=file) as client:
            assert len(quiet(client)["cells"]) == rows.count("\n")
    file.write_text("question,answer,date\nHow many?,Ten.\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Line 2: the date is empty"):
        tie.read(file)
    file.write_text("question,answer,date\nHow many?," + "x" * 200_000 + ",2026-01-06\n", encoding="utf-8")
    assert len(tie.read(file)) == 1, "one long answer does not hold the others back"


def test_a_long_answer_can_still_be_taken_back(desk):
    with desk() as client:
        client.post("/api/answers", json=[given(77)]).raise_for_status()
        quiet(client)
        repair = client.store.one("select id from repairs")["id"]
        client.store.write("update repairs set message=code || ?", "x" * 15_000)
        assert client.post(f"/api/approve/{repair}", json={"message": None}).json() == {"approval": "approved", "answers": 1}


def test_a_correction_nobody_got_is_not_mistaken_for_the_answer(desk):
    """The person still reads the first answer, so a test of the correction says nothing about it."""
    with desk(on="2026.6.1") as client:
        client.get("/")
        who = client.get("/api/me").json() and hashlib.sha256(client.cookies["putright"].encode()).hexdigest()[:24]
        client.store.add_answer(id="mine", source="live", person=f"visitor-{who}", question="How many?", body="Ten.", answered="2026-01-06", release="2026.1.5", check_kind="pages", check={"lines": []}, thread_open=True)
        client.store.write("insert into results(answer,release,verdict,detail,at) values('mine','2026.6.1','fine','{}','x')")
        assert client.get("/api/me").json()["answers"][0]["still_works_on"] == "2026.6.1"
        client.store.write("update answers set original_body=body, original_release=release, body='Five.' where id='mine'")
        assert client.get("/api/me").json()["answers"][0]["still_works_on"] == ""


@pytest.mark.parametrize("version", ["", "2026.1.5", "2026.6.1", "2026.12.1"])
def test_a_report_is_tested_on_the_pages_in_use(desk, folder, version):
    """10 exports in January, 5 in June, 10 again in September. The desk went from January to September, and another one is not loaded yet.
    A repair about any other version could never be approved."""
    for day, exports in (("2026-09-01", 10), ("2026-12-01", 3)):
        (folder / day).mkdir()
        (folder / day / "prices.md").write_text(page(exports), encoding="utf-8")
    with desk() as client:
        mine(client)
        load(client, "2026.9.1")
        report(client, version=version)
        assert client.store.rows("select after_release, method from repairs") == [{"after_release": "2026.9.1", "method": "none"}]
        client.post("/api/decline/1").raise_for_status()
        assert statuses(client).popitem()[1] != "broken", "the page in use says what the answer says"


def test_an_answer_from_later_pages_is_not_tested_on_older_ones(desk):
    """Only an older version of this program let a report move an answer ahead of the desk."""
    with desk() as client:
        mine(client, 5, "2026-07-01", "2026.6.1")
        refused = client.post("/api/failed/mine", json={"note": "Not right."})
        assert refused.status_code == 400 and refused.json()["detail"] == "The answer we keep now is for the pages of 1 June 2026, so a report cannot be tested on anything older."


def test_an_answer_given_later_waits_for_its_version(desk, tmp_path):
    file = tmp_path / "past.csv"
    file.write_text("question,answer,date\nHow many exports?,The Free plan allows 5 exports per day.,2026-07-01\n", encoding="utf-8")
    with desk(answers=file) as client:
        assert quiet(client)["cells"][0]["status"] == "unchecked"
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        assert quiet(client)["cells"][0]["status"] == "fine"


def test_the_file_is_read_again_on_every_start(desk, tmp_path):
    file = tmp_path / "past.csv"
    with desk() as client:
        quiet(client)
    file.write_text("question,answer,date\nHow many exports?,The Free plan allows 10 exports per day.,2026-01-06\n", encoding="utf-8")
    for _ in range(2):
        with desk(answers=file) as client:
            assert len(quiet(client)["cells"]) == 1


def test_a_restart_reads_nothing_twice(desk, asked):
    asked.silent = True
    with desk() as client:
        client.post("/api/answers", json=[given(10, f"p{n}", question=f"How many exports for team {n}?") for n in range(6)]).raise_for_status()
        quiet(client)
        store = client.store
        store.add_answer(id="wrong", source="file", person="w", question=HOW, body="The Free plan allows 77 exports per day.", answered="2026-01-06", release="2026.1.5", check_kind="pages", check={"lines": [LINE], "standing": tie.WRONG, "why": ""}, thread_open=True, status="broken")
        engine._record(store, {"id": "wrong"}, "2026.1.5", tie.WRONG, {"gone": [], "lines": [LINE], "error": ""})
    asked.silent, asked.slow, asked.calls = False, 0.05, 0
    with desk() as client:
        quiet(client)
        assert asked.calls == 6 and {r["n"] for r in client.store.rows("select count(*) as n from results group by answer")} == {1}
        assert client.store.one("select status from repairs where answer='wrong'")["status"] == "repaired"


def test_a_restart_in_the_middle_of_a_retest_forgets_nobody(desk, asked):
    asked.silent = True
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        client.store.put("retesting", "2026.6.1")
    asked.silent = False
    with desk() as client:
        assert quiet(client)["release"] == "2026.6.1" and statuses(client) == {"ann": "broken"}, "read on the page of January, then held against June"
        assert client.store.one("select status from repairs")["status"] == "repaired"


def test_a_silent_model_leaves_the_answer_unread_and_carry_on_reads_it(desk, asked):
    asked.silent = True
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        seen = quiet(client)
        assert seen["unread"] == 1 and statuses(client) == {"ann": "unchecked"}
        asked.silent = False
        client.post("/api/carry-on").raise_for_status()
        assert quiet(client)["unread"] == 0 and statuses(client) == {"ann": "fine"}


def test_one_fault_does_not_stop_the_others_or_let_a_release_in(desk, asked):
    asked.fails_on, asked.slow = "allows 66", 0.4
    with desk() as client:
        client.post("/api/answers", json=[given(66, "x"), *(given(10, f"p{n}") for n in range(8))]).raise_for_status()
        time.sleep(0.15)
        assert client.post("/api/release", json={"version": "2026.6.1"}).status_code == 409
        quiet(client)
        assert statuses(client) == {"x": "unchecked"} | {f"p{n}": "fine" for n in range(8)}


def test_someone_whose_old_thread_is_closed_is_not_messaged(desk):
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(77, day=(today() - timedelta(days=200)).isoformat(), open=False)]).raise_for_status()
        quiet(client)
        assert client.store.one("select action from repairs")["action"] == "correct quietly"


def test_what_needs_a_person_gets_another_try_with_the_next_version(desk, folder, monkeypatch):
    (folder / "2026-09-01").mkdir()
    (folder / "2026-09-01" / "prices.md").write_text(page(5, 13), encoding="utf-8")
    write = engine.correct
    monkeypatch.setattr(engine, "correct", stuck)
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(77, "wrong")]).raise_for_status()
        quiet(client)
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        quiet(client)
        monkeypatch.setattr(engine, "correct", write)
        client.post("/api/release", json={"version": "2026.9.1"}).raise_for_status()
        seen = quiet(client)
        found = {r["person"]: (r["status"], r["verdict"]) for r in seen["repairs"] if r["after_release"] == "2026.9.1"}
        assert found == {"ann": ("repaired", "still broken"), "wrong": ("repaired", "already broken")}
        assert "allows 10 exports" in client.store.one("select message from repairs where after_release='2026.9.1' and message like '%out of date%'")["message"].split("That is out of date")[0]


def test_a_change_that_a_look_finds_is_tested_although_a_decision_waits(desk, folder, monkeypatch):
    """It looks by itself. Bob's correction for 10 exports waits, and nobody presses anything when the page goes to 5."""
    (folder / "2026-06-01" / "prices.md").unlink()
    (folder / "2026-06-01").rmdir()
    now_there = [page(10)]
    monkeypatch.setattr(work, "look", lambda where, _, **more: look(where, date(2026, 12, 23), lambda url: now_there[0], **more))
    with desk(look_every=0.3 / 3600) as client:
        client.post("/api/answers", json=[given(77)]).raise_for_status()
        for _ in range(500):
            if client.store.one("select id from repairs where approval='waiting' and message like '%10 exports%'"):
                break
            time.sleep(0.02)
        now_there[0] = page(5)
        for _ in range(500):
            found = client.store.rows("select approval, after_release, message from repairs order by id")
            if len(found) == 2:
                break
            time.sleep(0.02)
        assert [(r["approval"], r["after_release"]) for r in found] == [("overtaken", "2026.1.5"), ("waiting", "2026.12.23")] and "5 exports" in found[1]["message"]


def test_a_look_and_a_release_never_run_together(desk, folder, monkeypatch):
    def slow(where, day, **more):
        time.sleep(0.3)
        return look(where, day, lambda _: page(5), **more)

    monkeypatch.setattr(work, "look", slow)
    with desk() as client:
        quiet(client)
        looking = threading.Thread(target=client.post, args=("/api/look",))
        looking.start()
        time.sleep(0.1)
        assert client.post("/api/release", json={"version": "2026.6.1"}).status_code == 409
        looking.join()


def example_bot():
    import importlib.util

    made = importlib.util.spec_from_file_location("your_bot", Path(__file__).parents[1] / "examples" / "your_bot.py")
    bot = importlib.util.module_from_spec(made)
    made.loader.exec_module(bot)
    return bot


def test_the_example_bot_works(desk, monkeypatch, tmp_path):
    """Two people got the same wrong answer. One is still there and gets a letter, the other is not messaged, and the bot repeats it to nobody."""
    bot, sent, saved = example_bot(), [], tmp_path / "sent.txt"
    wrong = "The Free plan allows 77 exports per day."
    with desk(on="2026.6.1") as client:
        monkeypatch.setattr(bot, "putright", client)
        monkeypatch.setattr(bot, "answers", {HOW: wrong, "How many exports a day do I get?": wrong, "What does Pro cost?": "$12 per month."})
        for _ in range(2):
            bot.remember("user-42", HOW, wrong)
        client.post("/api/answers", json=[given(77, "user-7", "2026-01-06", open=False)]).raise_for_status()
        quiet(client)
        bot.collect(lambda *given: sent.append(given), saved)
        assert not sent and bot.answers[HOW] == wrong, "nothing goes out before somebody approves it"
        for r in client.store.rows("select id from repairs"):
            client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
        bot.collect(lambda *given: sent.append(given), saved)
        assert len(sent) == 1 and sent[0][0] == "user-42" and "5 exports" in sent[0][1]
        assert list(bot.answers.values()) == ["The Free plan allows 5 exports per day."] * 2 + ["$12 per month."]
        bot.collect(lambda *given: sent.append(given), saved)
        assert len(sent) == 1


def test_the_example_bot_goes_on_after_a_failed_send(monkeypatch, tmp_path):
    bot, sent, claims = example_bot(), [], []
    waiting = [{"number": n, "person": f"p{n}", "message": "New numbers.", "send": True, "question": "?", "old_answer": "a", "new_answer": "b"} for n in (1, 2, 3)]
    reply = lambda url, params: httpx.Response(200, json=[c for c in waiting if c["number"] > params["after"]], request=httpx.Request("GET", "http://putright" + url))  # noqa: E731
    claimed = lambda url, json: (claims.append((*json["numbers"], json["sent"])), httpx.Response(200, json={"yours": json["numbers"], "others": []}, request=httpx.Request("POST", "http://putright" + url)))[1]  # noqa: E731
    monkeypatch.setattr(bot, "putright", type("Client", (), {"get": staticmethod(reply), "post": staticmethod(claimed)}))

    def send(person, _):
        if person == "p2" and len(sent) == 1:
            sent.append("failed")
            raise ConnectionError
        sent.append(person)

    with pytest.raises(ConnectionError):
        bot.collect(send, tmp_path / "sent.txt")
    bot.collect(send, tmp_path / "sent.txt")
    assert sent == ["p1", "failed", "p2", "p3"], "nobody is written to twice"
    assert claims == [(1, True), (2, True), (2, False), (2, True), (3, True)], "a letter that failed is given back"


def test_a_hand_over_with_odd_input(desk):
    with desk() as client:
        half = b'[{"question":"How many?","answer":"The Free plan allows 10 exports per day \\ud83d","person":"a","date":"2026-01-06"}]'
        assert client.post("/api/answers", content=half, headers={"content-type": "application/json"}).status_code == 200
        many = [given(10, f"p{n}") | {"question": HOW * 9, "answer": "The Free plan allows 10 exports per day. " * 10} for n in range(200)]
        assert client.post("/api/answers", json=many).json()["taken"] == 200
        assert client.post("/api/answers", json=many, headers={"x-bot-key": "wrong"}).status_code == 413
        assert client.post("/api/answers", json=[given(10, day="2999-01-01")]).status_code == 400


def test_a_folder_name_with_a_space(folder, tmp_path, monkeypatch):
    monkeypatch.setitem(LIBRARIES, "my service", from_pages(folder))
    app = web.create(tmp_path / "a.db", library="my service")
    with TestClient(app) as client:
        assert client.get(f"/desk?key={app.state.desk_key}").status_code == 200


def test_an_open_desk_shows_no_names_a_bot_knows(desk):
    with desk(on="2026.6.1", open_desk=True) as client:
        client.post("/api/answers", json=[given(77, "ann@example.com")]).raise_for_status()
        quiet(client)
        del client.headers["x-desk-key"]
        seen = client.get("/api/desk").text + "".join(client.get(f"/api/answer/{c['id']}").text for c in client.get("/api/desk").json()["cells"])
        assert "ann@" not in seen and "Somebody" in seen


def rows(client, after=0):
    return client.get("/api/corrections", params={"after": after}).raise_for_status().json()


def as_file(client):
    import csv
    import io

    return list(csv.DictReader(io.StringIO(client.get("/api/outbox.csv").raise_for_status().text.lstrip("\ufeff"))))


@pytest.fixture
def approved(desk, folder):
    """A free plan that goes from 10 exports to 5 and then to 4. The first correction is approved, and nobody has collected it."""
    (folder / "2026-09-01").mkdir()
    (folder / "2026-09-01" / "prices.md").write_text(page(4), encoding="utf-8")
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        yield client


def load(client, version):
    client.post("/api/release", json={"version": version}).raise_for_status()
    return quiet(client)


@pytest.mark.parametrize("collected", [False, True])
def test_only_a_correction_that_was_collected_is_called_an_earlier_one(approved, monkeypatch, collected):
    told = []
    write = engine.correct

    async def correct(*args):
        told.append(args[8])
        return await write(*args)

    monkeypatch.setattr(engine, "correct", correct)
    if collected:
        assert len(rows(approved)) == 1
    load(approved, "2026.9.1")
    assert ["5 exports" in t for t in told] == [collected]


def test_neither_the_bot_nor_the_file_gets_a_correction_that_is_out_of_date(approved):
    assert [r["number"] for r in as_file(approved)] == ["1"]
    load(approved, "2026.9.1")
    assert rows(approved) == as_file(approved) == [], "a newer page broke it, and a person has not decided yet"
    approved.post("/api/approve/2", json={}).raise_for_status()
    found = rows(approved)
    assert len(found) == 1 and "4 exports" in found[0]["message"] and rows(approved, found[0]["number"]) == []


def test_a_correction_that_was_taken_back_is_not_handed_out(approved):
    store = approved.store
    r = store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values((select id from answers),'2026.6.1','2026.9.1','agent','taken back','','Please do not go by it any more.','','{\"lines\": [], \"taken_back\": true}','[]','correct quietly','','2026')")
    store.put("release", "2026.9.1")
    assert rows(approved) == [], "nobody should get it while the decision to take it back waits"
    approved.post(f"/api/approve/{r}", json={}).raise_for_status()
    (told,) = rows(approved)
    assert told["kind"] == "taken back" and not told["send"] and told["message"] == told["new_answer"] == "", "nobody reads the letter any more, and the bot learns that the answer is gone"


def test_a_correction_that_was_confirmed_since_is_still_handed_out(approved):
    """Even to a bot that has moved on to higher numbers in the meantime."""
    approved.post("/api/answers", json=[given(77, "bob", "2026-06-02")]).raise_for_status()
    quiet(approved)
    store = approved.store
    r = store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values((select id from answers where person='ann'),'2026.6.1','2026.9.1','agent','repaired','','It still holds.','','{\"lines\": [], \"still_true\": true}','[]','correct quietly','','2026')")
    store.write("update answers set status='broken' where person='ann'")
    bobs = store.one("select r.id from repairs r join answers a on a.id=r.answer where a.person='bob'")["id"]
    approved.post(f"/api/approve/{bobs}", json={}).raise_for_status()
    seen = rows(approved)
    assert [x["person"] for x in seen] == ["bob"]
    store.put("release", "2026.9.1")
    approved.post(f"/api/approve/{r}", json={}).raise_for_status()
    late = rows(approved, seen[-1]["number"])
    assert [x["person"] for x in late] == ["ann"] and "5 exports" in late[0]["message"]


def test_a_correction_that_holds_again_reaches_a_bot_that_has_moved_on(desk, folder):
    """10, 5, 4 and 5 again. Nobody approves anything about ann in between, so her correction for 5 simply holds again."""
    for day, exports in (("2026-09-01", 4), ("2026-12-01", 5)):
        (folder / day).mkdir()
        (folder / day / "prices.md").write_text(page(exports), encoding="utf-8")
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        load(client, "2026.9.1")
        client.post("/api/decline/2").raise_for_status()
        client.post("/api/answers", json=[given(77, "bob", "2026-09-02")]).raise_for_status()
        quiet(client)
        client.post("/api/approve/3", json={}).raise_for_status()
        seen = rows(client)
        assert [x["person"] for x in seen] == ["bob"]
        load(client, "2026.12.1")
        late = rows(client, seen[-1]["number"])
        assert [x["person"] for x in late] == ["ann"] and late[0]["number"] > seen[-1]["number"]
        assert rows(client, late[0]["number"]) == []


def test_a_bot_that_counted_on_another_ledger_misses_nothing(approved):
    found = rows(approved, 40)
    assert [x["person"] for x in found] == ["ann"] and found[0]["number"] > 40 and rows(approved, found[0]["number"]) == []


def test_the_file_says_what_was_taken_along_before(approved):
    assert approved.get("/api/desk").json()["file_new"] == 1
    first, second = as_file(approved)[0], as_file(approved)[0]
    assert first["collected"] == "" and second["collected"] and first | second == second
    seen = approved.get("/api/desk").json()
    assert (seen["file"], seen["file_new"]) == (1, 0) and seen["repairs"][0]["collected"]


def test_a_ledger_from_before_does_not_claim_to_know_what_was_collected(tmp_path):
    from putright.store import Store

    old = Store(tmp_path / "old.db")
    old.add_answer(id="a", source="file", person="ann", question="How?", body="So.", answered="2026-01-06", release="1", check_kind="pages", check={}, thread_open=True)
    old.write("insert into repairs(answer,before_release,after_release,method,status,approval,at) values('a','1','2','agent','repaired','approved','2026')")
    old.write("insert into deliveries(repair,person,message,sent) values(1,'ann','Not so.','2026')")
    with old.lock, old.db:
        old.db.execute("alter table deliveries drop column collected")
    old.db.close()
    again = Store(tmp_path / "old.db")
    assert again.outbox()[0]["collected"] == "unknown" and again.hand_out()[0]["collected"] == "unknown" and again.outbox()[0]["collected"] not in ("unknown", None)


def test_a_repair_about_other_pages_can_only_be_declined(desk):
    """From an older version of this program. The pages in use still say what the answer says, so it is not broken afterwards."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        client.store.put("release", "2026.1.5")
        refused = client.post("/api/approve/1", json={})
        assert refused.status_code == 400 and not rows(client)
        assert refused.json()["detail"] == "This is about the pages of 1 June 2026, and the desk works with the pages of 5 January 2026. So it can only be declined."
        client.post("/api/decline/1").raise_for_status()
        assert statuses(client) == {"ann": "fine"}


def test_open_answers_are_listed_until_somebody_has_read_them(open_answer):
    client, key = open_answer, open_answer.store.one("select id from answers")["id"]
    waiting = client.get("/api/desk").json()["to_read"]
    assert [a["answer"] for a in waiting] == [key] and waiting[0]["question"] == HOW
    client.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
    assert client.get("/api/desk").json()["to_read"] == []


def test_an_answer_with_a_decision_waiting_is_not_read_by_hand_as_well(open_answer):
    client, key = open_answer, open_answer.store.one("select id from answers")["id"]
    client.store.write("insert into repairs(answer,before_release,after_release,method,status,message,reason,action,action_reason,at) values(?,'2026.1.5','2026.1.5','agent','repaired','x','','tell','','2026')", key)
    client.store.put("release", "2026.6.1")
    assert client.post(f"/api/by-hand/{key}", json={"right": True}).status_code == 409


def test_a_guest_sees_no_names_in_what_waits_to_be_read(desk, monkeypatch):
    async def reading(*_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.6.1", open_desk=True) as client:
        client.post("/api/answers", json=[given(77, "ann@example.com")]).raise_for_status()
        quiet(client)
        guest = TestClient(client.app).get("/api/desk")
        assert guest.json()["to_read"][0]["person"] == "Somebody" and "ann@example" not in guest.text
