"""A provider that takes a request and then says nothing. The desk comes back in time, and the work can be taken up again. No model and no network."""
import asyncio
import json
import time

import httpx
import pytest
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, statuses  # noqa: F401
from test_questions import ask, nobody_knows, settled  # noqa: F401

from putright import engine, pace, questions


async def for_ever(*_, **__):
    await asyncio.sleep(60)


def test_a_silent_provider_does_not_hold_the_desk(desk, folder, monkeypatch):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    write, begun = engine.correct, []

    async def correct(*args, **more):
        begun.append(args[0]["person"])
        await for_ever()

    monkeypatch.setattr(engine, "correct", correct)
    monkeypatch.setattr(engine, "FROM_PAGES", 0.3)
    with desk() as client:
        client.post("/api/answers", json=[given(10, f"person{n}") | {"question": f"How many exports for {n} people?"} for n in range(7)]).raise_for_status()
        quiet(client)
        seen = load(client, "2026.6.1")
        assert len(begun) == 3, "three at a time, and the others do not wait for the same silence"
        assert len(seen["pending"]) == 7 and seen["can_carry_on"] and seen["repairs"] == []
        assert any(e["text"].startswith("7 answers have no repair yet. The AI model could not be reached") for e in seen["events"])
        monkeypatch.setattr(engine, "correct", write)
        client.post("/api/carry-on").raise_for_status()
        assert len(quiet(client)["repairs"]) == 7
        load(client, "2026.9.1")


def test_a_silent_reader_leaves_the_answers_for_later(desk, asked, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "FROM_PAGES", 0.3)
    asked.slow = 60
    with desk() as client:
        client.post("/api/answers", json=[given(10, f"person{n}") | {"question": f"How many exports for {n} people?"} for n in range(20)]).raise_for_status()
        seen = quiet(client)
        assert asked.calls == 8 and seen["unread"] == 20 and set(statuses(client).values()) == {"unchecked"}
        asked.slow = 0
        client.post("/api/carry-on").raise_for_status()
        quiet(client)
        assert set(statuses(client).values()) == {"fine"}


def test_code_that_takes_too_long_waits_as_well(monkeypatch):
    monkeypatch.setattr(engine, "_repair_and_review", for_ever)
    monkeypatch.setattr(engine, "WITH_CODE", 0.05)
    monkeypatch.setattr(engine, "Case", lambda *_, **__: type("Case", (), {"answer": ""})())
    monkeypatch.setattr(engine, "proven_repairs", lambda *_: [])
    lab = type("Library", (), {"package": "demo", "version": "2"})()
    answer = {"id": "a", "question": "How?", "body": "So.", "answered": "2026-01-06", "check_kind": "imports", "check_data": json.dumps({"imports": []})}
    store = type("Ledger", (), {"one": lambda *_: None})()
    row = asyncio.run(engine._mend_code(store, answer, {"gone": []}, engine.Release(lab, lab, "2026-01-01", None), None, None, True, ""))
    assert (row["status"], row["proof"]["why"]) == ("needs a person", "no model") and "took longer than" in row["reason"]


def test_a_time_limit_of_something_else_is_not_mistaken_for_ours():
    async def fails():
        raise TimeoutError("the disk")

    with pytest.raises(TimeoutError, match="the disk"):
        asyncio.run(engine.in_time(fails(), 5))


def test_a_provider_that_sends_a_byte_now_and_then_holds_no_request_for_ever(monkeypatch):
    """Some send an empty line while a request waits in line. httpx counts its limit anew with each of them."""
    monkeypatch.setattr(pace, "PACER", pace.Pacer(per_minute=99))
    monkeypatch.setattr(pace, "WHOLE", 0.5)

    async def drip(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n")
        try:
            while True:
                writer.write(b"1\r\n\n\r\n")
                await writer.drain()
                await asyncio.sleep(0.05)
        except ConnectionError:
            writer.close()

    async def wait():
        server = await asyncio.start_server(drip, "127.0.0.1", 0)
        async with pace.PacedClient(timeout=5) as web:
            with pytest.raises(httpx.ReadTimeout, match="no whole reply"):
                await asyncio.wait_for(web.get(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"), 10)
        server.close()

    asyncio.run(wait())


def test_a_question_that_takes_too_long_goes_to_a_person(desk, nobody_knows, monkeypatch):  # noqa: F811
    answer = questions.state
    monkeypatch.setattr(questions, "state", for_ever)
    monkeypatch.setattr(questions, "FROM_PAGES", 0.3)
    with desk(on="2026.6.1") as client:
        began = time.time()
        (left,) = ask(client)["waiting"]
        assert time.time() - began < 8 and left["with_a_person"] and "could not reach the AI model" in left["reason"]
        (q,) = client.get("/api/desk").json()["questions"]
        assert q["why"] == "no model" and "took longer than" in q["reason"]
        monkeypatch.setattr(questions, "state", answer)
        nobody_knows.answers = True
        client.post("/api/carry-on").raise_for_status()
        assert len(settled(client)["answers"]) == 1, "it is asked again once the model is back"


def test_a_question_about_code_that_takes_too_long_goes_to_a_person(monkeypatch):
    monkeypatch.setattr(questions, "answer", for_ever)
    monkeypatch.setattr(questions, "WITH_CODE", 0.05)
    monkeypatch.setattr(questions, "remembered", lambda *_: [])
    left, lab = [], type("Library", (), {"ready": lambda self: self})()
    monkeypatch.setattr(questions, "left_open", lambda here, job, *why: left.append(why))
    here = type("Here", (), {"about": type("About", (), {"pages": None}), "store": type("Ledger", (), {"event": lambda *_: None})(), "lab": lambda self, v: lab, "arriving": lambda self: "2", "releases": {"2": "2026-01-01"}, "visiting": asyncio.Semaphore(1)})()
    asyncio.run(questions.run_question(here, {"id": "q", "person": "ann", "question": "How?", "steps": []}))
    assert left[0][0] == "no model" and "took longer than" in left[0][1]
