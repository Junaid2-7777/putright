"""Smaller promises to whoever runs it: one program for one ledger, a person who wants to be forgotten, a webhook with counts only, letters that go out once, and clear words when something is missing."""
import asyncio
import hashlib
import json
import sys

import httpx
import pytest
from test_handover import asked, desk, folder, given, load, page, quiet, rows  # noqa: F401
from test_lessons import advised  # noqa: F401

from putright import cli, forget, web, webhook, work
from putright.alone import alone
from putright.engine import hand_over
from putright.libraries import LIBRARIES
from putright.store import Store
from putright.watch import Look, NoPage


@pytest.fixture
def three(desk, advised):  # noqa: F811
    """ann and bob got the same answer, and cat asked something else."""
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann"), given(10, "bob"), given(10, "cat", question="How many exports for a school?")]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        yield client


# One program on a ledger


def test_a_second_program_on_the_same_ledger_is_refused(tmp_path):
    ledger = tmp_path / "mine.db"
    with alone(ledger), pytest.raises(SystemExit, match="Another Putright is working with the ledger mine.db"), alone(ledger):
        pass
    with alone(ledger):  # and once the first has ended, it is free
        pass


def test_a_ledger_in_a_folder_that_is_not_there(tmp_path):
    with pytest.raises(SystemExit, match="There is no folder"), alone(tmp_path / "nowhere" / "mine.db"):
        pass


# A person who wants to be forgotten


def everything(store):
    return json.dumps([store.rows(f"select * from {t['name']}") for t in store.rows("select name from sqlite_master where type='table'")], ensure_ascii=False)


def test_forgetting_a_person_leaves_nothing_of_them_and_all_of_the_others(three):
    store = three.store
    for card in three.get("/api/desk").json()["repairs"]:
        three.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
    assert len(rows(three)) == 3
    ann, others = forget.answers_of(store, "ann"), [r["message"] for r in rows(three) if r["person"] != "ann"]
    gone = forget.forget(store, "ann")
    assert gone["answers"] == 1 and gone["repairs"] == 1 and gone["deliveries"] == 1
    assert '"ann"' not in everything(store) and ann[0] not in everything(store)
    assert [r["message"] for r in rows(three)] == others and {r["person"] for r in rows(three)} == {"bob", "cat"}
    shown = three.get("/api/desk").raise_for_status().json()
    assert {r["person"] for r in shown["repairs"]} == {"bob", "cat"} and not store.rows("select 1 from repairs where same_as is not null"), "bob speaks for himself now"
    three.get(f"/api/trace/{forget.answers_of(store, 'bob')[0]}").raise_for_status()


def test_the_same_file_does_not_bring_them_back(three):
    forget.forget(three.store, "ann")
    took = three.post("/api/answers", json=[given(10, "ann"), given(10, "dan")]).raise_for_status().json()
    assert took["forgotten"] == 1 and took["taken"] == 1 and not forget.answers_of(three.store, "ann")
    later = [{"question": "And how many now?", "answer": "The Free plan allows 5 exports per day.", "person": "ann", "date": "2999-01-01", "open": None}]
    assert hand_over(three.store, later, LIBRARIES[three.store.get("library")].releases)["taken"] == 1, "what they ask later is new"


def test_a_number_and_a_mark_cannot_be_worked_out_from_a_name(three, tmp_path):
    """Both are hashes, so each ledger mixes in something of its own. None ever did, because a setting that is not there reads as an empty one."""
    row, releases = [{"question": "How many?", "answer": "5 a day.", "person": "ann", "date": "2026-01-06", "open": None}], LIBRARIES[three.store.get("library")].releases
    one, two, old = (Store(tmp_path / f"{name}.db") for name in ("one", "two", "old"))
    hand_over(old, row, releases)
    plain = "past-" + hashlib.sha256("\0".join(["ann", "2026-01-06", "How many?", "5 a day."]).encode()).hexdigest()[:12]
    old.write("update answers set id=?", plain)
    old.write("delete from settings where key='salt'")
    old.put(f"forgotten {hashlib.sha256(b' bob').hexdigest()}", "2026-02-01")
    for store in (one, two, old):
        assert hand_over(store, row, releases)["taken"] == (store is not old) and hand_over(store, row, releases)["known"] == 1
    assert len({store.one("select id from answers")["id"] for store in (one, two, old)} | {plain}) == 3, "an old ledger keeps the numbers it has"
    assert forget.was_forgotten(old, "bob", "2026-01-06"), "and nobody who was forgotten in it comes back"
    marks = [(forget.forget(store, "ann"), store.one("select key from settings where key like 'forgotten %'")["key"])[1] for store in (one, two)]
    assert marks[0] != marks[1] and f"forgotten {hashlib.sha256(b' ann').hexdigest()}" not in marks


def test_nobody_is_forgotten_by_a_wrong_name(three):
    before = everything(three.store)
    assert forget.forget(three.store, "nobody") == {} and forget.forget(three.store, "an") == {}
    assert len(three.store.rows("select 1 from answers")) == 3 and not three.store.rows("select 1 from settings where key like 'forgotten %'") and before


def test_their_runs_leave_the_trace_file(tmp_path):
    steps = [{"context": {"trace_id": run}, "attributes": {"session.id": who} if who else {}} for run, who in (("1", "a"), ("1", ""), ("2", "b"))]
    file = tmp_path / "traces.jsonl"
    file.write_text("".join(json.dumps(s) + "\n" for s in steps), encoding="utf-8")
    assert forget.forget_runs(file, ["a"]) == 2 and [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] == steps[2:]


def test_forget_on_the_command_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("putright.tracing.TRACES", tmp_path / "traces.jsonl")

    def typed(*args):
        monkeypatch.setattr(sys, "argv", ["putright", *map(str, args)])
        cli.main()

    ledger = tmp_path / "mine.db"
    with pytest.raises(SystemExit, match="There is no ledger mine.db"):
        typed("forget", "ann", "--db", ledger)
    store = Store(ledger)
    store.add_answer(id="a", source="file", person="ann", question="q", body="b", answered="2026-01-06", release="1", check_kind="pages", check={}, thread_open=True)
    store.db.close()
    with alone(ledger), pytest.raises(SystemExit, match="Another Putright"):
        typed("forget", "ann", "--db", ledger)
    with pytest.raises(SystemExit, match="Nobody with this name"):
        typed("forget", "Ann B", "--db", ledger)
    capsys.readouterr()
    typed("forget", "ann", "--db", ledger)
    said = capsys.readouterr().out
    assert said.startswith("Deleted: 1 answer.") and "Future AGI" in said and b"ann" not in ledger.read_bytes()


def test_a_number_that_belongs_to_no_repair_is_said_to_be_none(three):
    for path in ("approve", "decline"):
        said = three.post(f"/api/{path}/999", json={})
        assert (said.status_code, said.json()["detail"]) == (404, "There is no repair with this number.")


# The webhook


@pytest.fixture
def heard(monkeypatch):
    """What the other side received. It can also be made to fail."""
    got, real = [], httpx.AsyncClient

    def answer(request):
        if got and got[-1] == "fail":
            got.pop()
            raise httpx.ConnectError(f"no way to {request.url}")
        got.append(json.loads(request.content))
        return httpx.Response(200)

    monkeypatch.setattr(webhook.httpx, "AsyncClient", lambda **more: real(transport=httpx.MockTransport(answer), **more))
    return got


def here_of(client):
    route = next(r for r in client.app.routes if getattr(r, "path", "") == "/api/desk")
    return route.dependant.dependencies[0].call.__self__


def test_the_webhook_gets_counts_and_nothing_else(three, heard):
    here, to = here_of(three), "https://example.test/hook?token=abc"
    told = asyncio.run(webhook.tell(here, to, {}))
    assert heard == [{"decisions": 2, "questions": 0, "unreadable_pages": 0}] and told == heard[0]
    assert asyncio.run(webhook.tell(here, to, told)) == told and len(heard) == 1, "the same news is told once"
    here.unreadable_pages = 1
    told = asyncio.run(webhook.tell(here, to, told))
    assert heard[-1] == {"decisions": 2, "questions": 0, "unreadable_pages": 1}
    card = next(r for r in three.get("/api/desk").json()["repairs"] if r["approval"] == "waiting")
    three.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
    told = asyncio.run(webhook.tell(here, to, told))
    assert len(heard) == 2 and told["decisions"] == 1, "a decision that was made is no news"
    three.post(f"/api/undo/{card['id']}").raise_for_status()
    asyncio.run(webhook.tell(here, to, told))
    assert heard[-1]["decisions"] == 2


def test_the_webhook_also_rings_for_repairs_that_stopped(three, heard):
    three.store.write("update repairs set status='needs a person', proof='{\"why\": \"no model\"}'")
    assert len(three.get("/api/desk").json()["pending"]) == 2
    asyncio.run(webhook.tell(here_of(three), "https://example.test", {}))
    assert heard == [{"decisions": 2, "questions": 0, "unreadable_pages": 0}], "nobody else would press Carry on"


def test_a_webhook_that_fails_is_named_without_its_address(three, heard):
    here, to = here_of(three), "https://example.test/hook?token=abc"
    heard.append("fail")
    told = asyncio.run(webhook.tell(here, to, {}))
    said = three.get("/api/desk").json()["events"][0]["text"]
    assert said.startswith("PUTRIGHT_WEBHOOK could not be told") and "token" not in said and "example" not in said
    asyncio.run(webhook.tell(here, to, told))
    assert heard == [{"decisions": 2, "questions": 0, "unreadable_pages": 0}], "the next round tells it"


def test_the_webhook_waits_until_the_work_is_done(three, heard):
    here = here_of(three)
    here.work["running"] = "Repairing 3 answers"
    assert asyncio.run(webhook.tell(here, "https://example.test", {})) == {} and not heard
    here.work["running"] = ""


def test_a_page_that_cannot_be_read_is_counted_until_it_can(three, monkeypatch):
    here, down = here_of(three), {"prices.md": "it answered 404"}
    monkeypatch.setattr(work, "look", lambda *args, **more: Look("", 0, 0, down, ()))
    asyncio.run(work.look_now(here))
    assert here.unreadable_pages == 1

    def nothing(*args, **more):
        raise NoPage("No page could be read.")

    monkeypatch.setattr(work, "look", nothing)
    here.unreadable_pages = 0
    with pytest.raises(NoPage):
        asyncio.run(work.look_now(here))
    assert here.unreadable_pages == 1
    down.clear()
    monkeypatch.setattr(work, "look", lambda *args, **more: Look("", 0, 0, down, ()))
    asyncio.run(work.look_now(here))
    assert here.unreadable_pages == 0


def test_a_webhook_has_to_be_an_address(monkeypatch):
    monkeypatch.setenv("PUTRIGHT_WEBHOOK", "example.test/hook")
    with pytest.raises(SystemExit, match="PUTRIGHT_WEBHOOK"):
        webhook.address()


# Letters that go out once


def test_a_letter_goes_out_through_one_channel(three):
    for card in three.get("/api/desk").json()["repairs"]:
        three.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
    first, second, third = (r["number"] for r in rows(three) if r["send"])
    claim = lambda channel, *numbers, **more: three.post("/api/sent", json={"numbers": numbers, "channel": channel, **more}, headers={"x-bot-key": three.app.state.bot_key}).raise_for_status().json()  # noqa: E731
    assert claim("bot", first, second) == {"yours": [first, second], "others": [], "outdated": []}
    assert claim("helpdesk", second, third) == {"yours": [third], "others": [{"number": second, "sent_by": "bot"}], "outdated": []}
    assert claim("bot", first) == {"yours": [first], "others": [], "outdated": []}, "asking twice is no mistake"
    listed = {r["number"]: r for r in rows(three)}
    assert [(listed[n]["send"], listed[n]["sent_by"], listed[n]["message"]) for n in (first, third)] == [(False, "bot", ""), (False, "helpdesk", "")] and all(r["new_answer"] for r in listed.values())
    assert claim("bot", first, sent=False) == {"yours": [], "others": [], "outdated": []} and claim("helpdesk", first)["yours"] == [first], "a letter that could not be sent is free again"
    assert claim("bot", 999) == {"yours": [], "others": [], "outdated": []}


def test_only_the_bot_and_the_desk_can_claim_letters(three):
    body = {"numbers": [1], "channel": "bot"}
    assert three.post("/api/sent", json=body, headers={"x-desk-key": "", "x-bot-key": ""}).status_code == 403
    assert three.post("/api/sent", json=body | {"channel": "  "}).status_code == 422 and three.post("/api/sent", json=body).status_code == 200


# What is missing is named


def test_health_says_that_it_runs_and_nothing_else(three):
    assert three.get("/health", headers={"x-desk-key": ""}).json() == {"ok": True}


def test_a_missing_key_is_named_on_the_desk_and_in_the_log(desk, monkeypatch):  # noqa: F811
    monkeypatch.delenv("ADAPTION_API_KEY", raising=False)
    with desk() as client:
        seen = client.get("/api/desk").json()
        assert seen["no_key"] and any("ADAPTION_API_KEY is in .env" in e["text"] for e in seen["events"])
    monkeypatch.setenv("ADAPTION_API_KEY", "a stand-in")
    with desk() as client:
        assert not client.get("/api/desk").json()["no_key"]


def test_the_log_counts_one_answer_as_one(desk, advised, tmp_path):  # noqa: F811
    file = tmp_path / "past.csv"
    file.write_text("question,answer,date,person,open\nHow many exports?,The Free plan allows 10 exports per day.,2026-01-06,ann,yes\n", encoding="utf-8")
    with desk(answers=file) as client:
        quiet(client)
        load(client, "2026.6.1")
        said = [e["text"] for e in client.get("/api/desk").json()["events"]]
        for one in ("Loaded 1 past answer from past.csv.", "Read 1 past answer against the pages: 1 fine", "Re-tested 1 answer on 2026.6.1: 1 broken"):
            assert one in said


def test_an_empty_library_desk_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "ROOT", tmp_path)  # a fresh clone: .cache/ holds no texts
    app = web.create(tmp_path / "ledger.db", library="langchain")
    assert "scripts/import_history.py" in app.state.why_empty and app.state.store.one("select text from events")["text"] == app.state.why_empty
    assert web.create(tmp_path / "other.db", library="langchain", history=False).state.why_empty == "", "an empty ledger was asked for"
    assert web.create(tmp_path / "pages.db", library="docker-hub").state.why_empty == ""


def test_hints_can_be_typed_as_they_stand():
    text = (cli.ROOT / "src" / "putright" / "cli.py").read_text(encoding="utf-8")
    assert "uv run putright serve --pages" in text and "key: uv run putright demo" in text
