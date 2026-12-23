"""The TrajectDB side. The first tests need nothing. The last ones need a server: docker run ... and TRAJECTDB_TEST_URL."""
import asyncio
import json
import os
import uuid

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from pydantic_ai.exceptions import ModelTimeoutError
from test_agent import GOOD, FakeLab, script

from putright import repair, runs

CALL = {"role": "assistant", "content": None, "reasoning_content": "Look first.", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "search", "arguments": '{"word": "A"}'}}]}
TALK = [{"role": "system", "content": "rules"}, {"role": "user", "content": "Fix this."}, CALL, {"role": "tool", "tool_call_id": "c1", "content": '{"found": ["lib.A"]}'}]


def test_a_message_with_tool_calls_survives_the_database():
    kept = [{k: v for k, v in runs.pack(m).items() if k in ("role", "content", "tool_call_id")} for m in TALK]  # all that TrajectDB keeps
    assert [runs.unpack(m) for m in kept] == TALK


def test_a_recorded_talk_becomes_the_agents_own_history():
    asked, answered, found = runs.as_history(TALK)
    assert [p.part_kind for p in asked.parts] == ["user-prompt"]  # the rules are sent again by the agent, so they are not here twice
    assert [p.part_kind for p in answered.parts] == ["thinking", "tool-call"]
    assert found.parts[0].tool_name == "search" and found.parts[0].content == {"found": ["lib.A"]}


def test_without_a_database_nothing_changes(monkeypatch):
    monkeypatch.delenv("TRAJECTDB_URL", raising=False)
    assert runs.record(TracerProvider()) is False and runs.before_the_repair("abc", "2") is None and runs.where_it_stopped() is None
    monkeypatch.setenv("TRAJECTDB_URL", "http://127.0.0.1:9")
    assert runs.before_the_repair("abc", "2") is None and runs.before_the_repair("x' OR 1=1 --", "2") is None


def a_case(**more):
    return repair.Case("q", "a", [("lib.core", "A")], FakeLab(), FakeLab(), **more)


DONE = {**GOOD, "code": "from lib.core import B\nb = B()  # B replaces the class that was removed", "check": "assert b"}


def test_a_repair_that_is_sent_back_goes_on_from_the_recorded_step(monkeypatch):
    script(monkeypatch, ("repaired", DONE))
    monkeypatch.setattr(repair, "briefing", lambda case: pytest.fail("the branch already holds what was read"))
    out = asyncio.run(repair.repair(a_case(branch=runs.Branch("run", 4, TALK), objection="Run the agent.", sent_back="b = 1")))
    assert out.status == "repaired"


def test_a_dropped_connection_is_tried_once_more_and_never_leaves_an_answer_without_a_result(monkeypatch):
    asked = script(monkeypatch, ("repaired", DONE))
    monkeypatch.setattr(repair, "briefing", lambda case: "")
    good, drops = repair.model(), [1]

    class Flaky(type(good)):
        async def request(self, *a, **k):
            if drops and drops.pop():
                raise ModelTimeoutError("m", "Request timed out.")
            return await good.request(*a, **k)

    monkeypatch.setattr(repair, "model", lambda _="": Flaky(good.function))
    assert asyncio.run(repair.repair(a_case())).status == "repaired" and asked == ["repaired"]
    drops[:] = [1] * 4
    out = asyncio.run(repair.repair(a_case()))
    assert out.status == "needs a person" and "kept dropping" in out.result.reason


server = pytest.mark.skipif(not os.getenv("TRAJECTDB_TEST_URL"), reason="needs a TrajectDB server")


@server
def test_a_run_is_recorded_and_replayed_exactly(monkeypatch):
    monkeypatch.setenv("TRAJECTDB_URL", os.environ["TRAJECTDB_TEST_URL"])
    provider, answer = TracerProvider(), uuid.uuid4().hex[:10]
    monkeypatch.setattr(runs, "PROJECT", f"test-{answer}")  # so tests never count among real runs
    assert runs.record(provider)
    tracer = provider.get_tracer("t")

    def step(name, kind, **more):
        with tracer.start_as_current_span(name) as s:
            s.set_attributes({"gen_ai.span.kind": kind, **more})

    with tracer.start_as_current_span("put right one answer") as root:
        root.set_attributes({"gen_ai.span.kind": "AGENT", "session.id": answer})
        with tracer.start_as_current_span("repair agent"):
            step("ChatCompletion", "LLM", **{"gen_ai.input.messages": json.dumps(TALK[:2])})
            step("search", "TOOL", **{"input.value": '{"word": "A"}', "output.value": "found"})
            step("ChatCompletion", "LLM", **{"gen_ai.input.messages": json.dumps(TALK)})
            step("proof gate", "GUARDRAIL", **{"output.value": "ran"})
        step("ChatCompletion", "LLM", **{"gen_ai.input.messages": json.dumps(TALK[:1])})  # the second model's turn is not the agent's
        runs.recorder.waiting.join()
        run = f"{trace.get_current_span().get_span_context().trace_id:032x}"
    branch = runs.before_the_repair(answer, "2")
    assert (branch.run, branch.step) == (run, 4) and branch.messages == TALK
    assert runs.recorder.lost == 0 and runs.summary()["steps"] == 7
