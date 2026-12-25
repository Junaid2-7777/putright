"""When the model provider asks for a pause, the desk and the question page can say so, and for how long. Before, only the terminal did, and the work looked stuck."""
import asyncio
import json
import time

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from test_handover import asked, desk, folder, page  # noqa: F401
from test_questions import ASKED, nobody_knows  # noqa: F401

from putright import pace, questions
from putright.pace import Pacer


@pytest.fixture
def pacer(monkeypatch):
    made = Pacer(per_minute=99)
    monkeypatch.setattr(pace, "PACER", made)
    return made


async def seen_while(work, pacer, when):
    """What pause() says once `when` holds, in the middle of this work."""
    task = asyncio.create_task(work)
    for _ in range(200):
        if when():
            break
        await asyncio.sleep(0.01)
    said = pacer.pause()
    pacer.base.execute("update blocked set until=0")
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return said


def test_a_refused_request_says_how_long_the_provider_asked_for(pacer):
    refuse = lambda _: httpx.Response(429, text="Rate limit reached. Please try again after 40 sec")  # noqa: E731

    async def ask():
        async with pace.PacedClient(transport=httpx.MockTransport(refuse)) as web:
            await web.post("http://provider/chat", json={"messages": "x", "max_tokens": 100})

    assert pacer.pause() == 0
    assert asyncio.run(seen_while(ask(), pacer, lambda: pacer.held)) in (40, 41)
    assert pacer.pause() == 0 and not pacer.held, "nobody waits any more"


def test_a_pause_that_nobody_waits_for_is_no_news(pacer):
    pacer.block(30)
    assert pace.pause() == 0


def test_the_short_waits_of_our_own_are_no_pause_of_the_provider(pacer):
    pacer.per_minute = 1

    async def two():
        await pacer.turn()
        await pacer.turn()

    assert asyncio.run(seen_while(two(), pacer, lambda: pacer.held)) == 0


def test_the_desk_and_an_open_question_say_it(desk, nobody_knows, pacer, monkeypatch):  # noqa: F811
    answer = questions.state

    async def after_the_pause(*args, **more):
        await pacer.turn()
        return await answer(*args, **more)

    monkeypatch.setattr(questions, "state", after_the_pause)
    with desk(on="2026.6.1") as client:
        assert client.get("/api/desk").json()["work"]["provider_pause"] == 0
        client.get("/api/me")
        pacer.block(60)
        client.post("/api/ask", json={"question": ASKED}).raise_for_status()
        for _ in range(200):
            (mine,) = client.get("/api/me").json()["waiting"]
            if mine.get("provider_pause"):
                break
            time.sleep(0.02)
        assert mine["state"] == "working" and 50 < mine["provider_pause"] <= 60 and mine["steps"] == []
        assert 50 < client.get("/api/desk").json()["work"]["provider_pause"] <= 60
        assert ASKED not in json.dumps(client.get("/api/desk").json()["work"]), "a number and nothing else"
        pacer.base.execute("update blocked set until=0")
        for _ in range(300):
            (mine,) = client.get("/api/me").json()["waiting"]
            if mine["state"] != "working":
                break
            time.sleep(0.02)
        assert mine["with_a_person"] and client.get("/api/desk").json()["work"]["provider_pause"] == 0


@pytest.mark.parametrize(("line", "said"), [(1.1, True), (0.1, False)])
def test_a_trace_says_how_long_a_request_stood_in_our_own_line(pacer, monkeypatch, line, said):
    """In the trial of 25 December 32 of 236 model calls seemed to take 21 to 55 seconds. They had waited for our own limit of requests a minute, and no trace showed it."""
    ended, recorder = InMemorySpanExporter(), TracerProvider()
    recorder.add_span_processor(SimpleSpanProcessor(ended))
    monkeypatch.setattr(pacer, "turn", lambda size: asyncio.sleep(line))

    async def go():
        with recorder.get_tracer("a test").start_as_current_span("ChatCompletion"):
            async with pace.PacedClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={}))) as web:
                await web.post("http://provider/chat", json={"messages": "x", "max_tokens": 100})

    asyncio.run(go())
    seconds = ended.get_finished_spans()[0].attributes.get("putright.waited_in_line_seconds")
    assert 1 <= seconds < 5 if said else seconds is None
