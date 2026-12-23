"""Past answers from a file or a bot: read on the pages of their own day, exactly once, whatever stops in the middle. No model and no network."""
import asyncio
import json
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from putright import engine, facts, tie, web
from putright.libraries import LIBRARIES, from_pages
from putright.store import today
from putright.watch import look

LINE = {"page": "", "under": "Prices", "text": "The Free plan allows 10 exports per day."}
HOW = "How many exports?"


def page(exports, price=12):
    return f"# Prices\n\nThe Free plan allows {exports} exports per day.\n\nThe Pro plan costs ${price} per month.\n\nAsk us for a longer trial of any plan.\n"


def given(exports, person="ann", day="2026-01-06", **more):
    return {"question": HOW, "answer": f"The Free plan allows {exports} exports per day.", "person": person, "date": day, **more}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A service whose free plan went from 10 exports to 5 on the first of June. Corrections are written by a stand-in."""
    folder = tmp_path / "exporter"
    for day, exports in (("2026-01-05", 10), ("2026-06-01", 5)):
        (folder / day).mkdir(parents=True)
        (folder / day / "prices.md").write_text(page(exports), encoding="utf-8")
    (folder / "service.json").write_text(json.dumps({"name": "Exporter", "sources": {"prices.md": "https://example.com/prices"}, "words": {"plans": ["Free", "Pro"], "counted": {"export": "exports?"}}}), encoding="utf-8")
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")

    async def correct(answer, check, gone, after, on, published, watch=None, note="", last_told=""):
        said = next(s for s in after.statements() if "exports" in s.text)
        lines = [{"page": said.page, "under": said.under, "text": said.text}]
        message = facts.corrected(facts.Said(facts.Stated(answer=said.text, because=[1], changed="The number."), lines, None, [], 1, 1), gone, on, published, check.get("standing") == tie.WRONG, bool(check.get("before_the_pages")))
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
        app = web.create(tmp_path / "a.db", library="exporter", **more)
        if on:
            app.state.store.put("release", on)
        client = TestClient(app, headers={"x-desk-key": app.state.desk_key, "x-bot-key": app.state.bot_key})
        client.store = app.state.store
        return client

    return start


def quiet(client):
    """Wait until nothing runs any more."""
    for _ in range(400):
        seen = client.get("/api/desk").json()
        if not seen["work"]["running"] and not seen["work"]["looking"]:
            return seen
        time.sleep(0.02)
    raise AssertionError(seen["work"])


def statuses(client):
    return {a["person"]: a["status"] for a in client.store.rows("select person, status from answers")}


def test_an_answer_that_was_right_on_its_day_is_never_called_wrong(desk):
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "right-then"), given(5, "right-now", "2026-07-01"), given(77, "never-right"), given(5, "early")]).raise_for_status()
        quiet(client)
        said = {r["person"]: r["message"] for r in client.store.rows("select a.person, r.message from repairs r join answers a on a.id=r.answer")}
        assert statuses(client) == {"right-then": "broken", "right-now": "fine", "never-right": "broken", "early": "fine"}
        assert set(said) == {"right-then", "never-right"}
        assert "is out of date." in said["right-then"] and "allows 10 exports" in said["right-then"].split("When I answered, it said:")[1]
        assert "was wrong." in said["never-right"]


def test_an_answer_from_before_the_first_page_we_hold_is_not_called_wrong(desk):
    with desk() as client:
        client.post("/api/answers", json=[given(77, day="2025-11-01")]).raise_for_status()
        quiet(client)
        message = client.store.one("select message from repairs")["message"]
        assert "does not match the page." in message and "wrong" not in message
        assert facts.answer_in(message) == "The Free plan allows 10 exports per day."


def test_what_the_page_of_that_day_left_open_is_held_against_the_page_of_today(desk, monkeypatch):
    """The page of January says nothing about the matter, and today's does."""
    whole = engine.reading

    async def reading(question, answer, pages):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""} if pages.version == "2026.1.5" else await whole(question, answer, pages)

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(5, "holds-today"), given(77, "does-not")]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"holds-today": "fine", "does-not": "broken"}
        assert [json.loads(r["check_data"])["own_day"] for r in client.store.rows("select check_data from answers")] == ["unknown", "unknown"]
        message = client.store.one("select message from repairs")["message"]
        assert "does not match the page." in message and "wrong" not in message
        assert client.store.one("select count(*) as n from results where release='2026.1.5'")["n"] == 0  # nobody claims that it stood there


@pytest.fixture
def open_answer(desk, monkeypatch):
    """A desk with one answer that no line settles."""

    async def reading(question, answer, pages):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.1.5") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"ann": "unknown"}
        yield client


def test_a_person_can_say_that_an_open_answer_is_right_until_the_pages_change(open_answer):
    key = open_answer.store.one("select id from answers")["id"]
    assert open_answer.post(f"/api/by-hand/{key}", json={"right": True}, headers={"x-desk-key": "no"}).status_code == 403
    open_answer.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
    assert statuses(open_answer) == {"ann": "fine"}
    assert open_answer.get("/api/desk").json()["cells"][0]["by_hand"] == 1  # the desk must not say that the page says so
    assert open_answer.post(f"/api/by-hand/{key}", json={"right": True}).status_code == 409  # already read
    open_answer.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
    quiet(open_answer)
    assert statuses(open_answer) == {"ann": "unknown"} and not open_answer.store.rows("select 1 from repairs")
    assert "2026-01-05" in json.loads(open_answer.store.one("select detail from results order by id desc")["detail"])["error"]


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
    assert "was not good enough." in row["message"]


def test_an_answer_a_person_calls_wrong_can_be_taken_back(monkeypatch):
    text = facts.withdrawn("The limit is 9.", [], "1 May 2025", "1 June 2026")
    assert "A person has read it since" in text and "gone from the page" not in text and "> The limit is 9." in text


def test_an_answer_from_the_day_of_the_change_is_not_called_wrong(desk):
    """Nobody knows the hour. The morning answer was right when it was given."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "morning", "2026-06-01"), given(5, "evening", "2026-06-01")]).raise_for_status()
        quiet(client)
        assert statuses(client) == {"morning": "broken", "evening": "fine"}
        assert "is out of date." in client.store.one("select message from repairs")["message"]


def test_a_file_without_names_may_grow_at_the_top(desk, tmp_path):
    file, line = tmp_path / "past.csv", "How many exports{}?,The Free plan allows 10 exports per day.,2026-01-06\n"
    for rows in (line.format(1), line.format(2) + line.format(1), line.format(2) + line.format(1) + line.format(1)):
        file.write_text("question,answer,date\n" + rows, encoding="utf-8")
        with desk(answers=file) as client:
            assert len(quiet(client)["cells"]) == rows.count("\n")
    file.write_text("question,answer,date\nHow many?,Ten.\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        tie.read(file)
    file.write_text("question,answer,date\nHow many?," + "x" * 200_000 + ",2026-01-06\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot be read"):
        tie.read(file)


def test_a_long_answer_can_still_be_taken_back(desk):
    with desk() as client:
        client.post("/api/answers", json=[given(77)]).raise_for_status()
        quiet(client)
        repair = client.store.one("select id from repairs")["id"]
        client.store.write("update repairs set message=code || ?", "x" * 15_000)
        assert client.post(f"/api/approve/{repair}", json={"message": None}).json() == {"approval": "approved"}


def test_a_correction_nobody_got_is_not_mistaken_for_the_answer(desk):
    """The person still reads the first answer, so a test of the correction says nothing about it."""
    with desk(on="2026.6.1") as client:
        client.get("/")
        who = client.get("/api/me").json() and web.hashlib.sha256(client.cookies["putright"].encode()).hexdigest()[:24]
        client.store.add_answer(id="mine", source="live", person=f"visitor-{who}", question="How many?", body="Ten.", answered="2026-01-06", release="2026.1.5", check_kind="pages", check={"lines": []}, thread_open=True)
        client.store.write("insert into results(answer,release,verdict,detail,at) values('mine','2026.6.1','fine','{}','x')")
        assert client.get("/api/me").json()["answers"][0]["still_works_on"] == "2026.6.1"
        client.store.write("update answers set original_body=body, original_release=release, body='Five.' where id='mine'")
        assert client.get("/api/me").json()["answers"][0]["still_works_on"] == ""


def test_a_report_on_an_older_page_is_refused(desk):
    with desk(on="2026.6.1") as client:
        client.get("/api/me")
        who = web.hashlib.sha256(client.cookies["putright"].encode()).hexdigest()[:24]
        client.store.add_answer(id="mine", source="live", person=f"visitor-{who}", question="How many?", body="Five.", answered="2026-07-01", release="2026.6.1", check_kind="pages", check={"lines": []}, thread_open=True)
        assert client.post("/api/failed/mine", json={"note": "Not right.", "version": "2026.1.5"}).status_code == 400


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
        client.post("/api/answers", json=[given(10, f"p{n}") for n in range(6)]).raise_for_status()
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
    asked.fails_on, asked.slow = "allows 66", 0.1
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

    async def stuck(*_, **__):
        return {"method": "agent", "status": "needs a person", "code": "", "message": "", "reason": "The provider was down.", "steps": [], "proof": {}}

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
        assert "allows 10 exports" in client.store.one("select message from repairs where after_release='2026.9.1' and message like '%out of date%'")["message"].split("When I answered, it said:")[1]


def test_a_version_that_had_to_wait_is_loaded_after_the_decision(desk, folder, monkeypatch):
    (folder / "2026-06-01" / "prices.md").unlink()
    (folder / "2026-06-01").rmdir()
    days = [date(2026, 12, 23)]
    monkeypatch.setattr(web, "look", lambda where, _, **more: look(where, days[0], lambda url: page(5), **more))
    with desk(look_every=0.3 / 3600) as client:
        client.post("/api/answers", json=[given(77)]).raise_for_status()
        for _ in range(200):
            if (waits := client.store.one("select id from repairs where approval='waiting'")) and client.get("/api/desk").json()["release"] == "2026.1.5" and len(client.get("/api/desk").json()["releases"]) == 2:
                break
            if waits and client.get("/api/desk").json()["release"] != "2026.1.5":
                pytest.skip("the look came before the reading, so nothing had to wait")
            time.sleep(0.02)
        days[0] += timedelta(days=1)  # from now on the page and the newest folder say the same
        client.post(f"/api/approve/{waits['id']}", json={}).raise_for_status()
        for _ in range(200):
            if client.get("/api/desk").json()["release"] == "2026.12.23":
                return
            time.sleep(0.02)
        raise AssertionError(client.store.rows("select text from events"))


def test_a_look_and_a_release_never_run_together(desk, folder, monkeypatch):
    def slow(where, day, **more):
        time.sleep(0.3)
        return look(where, day, lambda _: page(5), **more)

    monkeypatch.setattr(web, "look", slow)
    with desk() as client:
        quiet(client)
        looking = threading.Thread(target=client.post, args=("/api/look",))
        looking.start()
        time.sleep(0.1)
        assert client.post("/api/release", json={"version": "2026.6.1"}).status_code == 409
        looking.join()


def test_the_example_bot_works(desk, monkeypatch):
    import importlib.util

    made = importlib.util.spec_from_file_location("your_bot", Path(__file__).parents[1] / "examples" / "your_bot.py")
    bot, sent = importlib.util.module_from_spec(made), []
    made.loader.exec_module(bot)
    with desk(on="2026.6.1") as client:
        monkeypatch.setattr(bot, "putright", client)
        for _ in range(2):
            bot.remember("user-42", "How many exports?", "The Free plan allows 77 exports per day.")
        quiet(client)
        assert bot.deliver(lambda *given: sent.append(given)) == 0 and not sent, "nothing goes out before somebody approves it"
        client.post(f"/api/approve/{client.store.one('select id from repairs')['id']}", json={}).raise_for_status()
        last = bot.deliver(lambda *given: sent.append(given))
        assert len(sent) == 1 and sent[0][0] == "user-42" and "5 exports" in sent[0][1]
        assert bot.deliver(lambda *given: sent.append(given), last) == last and len(sent) == 1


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
