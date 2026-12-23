"""Every agent run, kept in TrajectDB: recorded step by step, open to questions in SQL, and able to go on from any step.

Switched on by TRAJECTDB_URL. Without it, or while the database is down, Putright works as before and a repair that is sent back starts over.
"""
from __future__ import annotations

import http.client
import json
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor

from .settings import MODEL

STEP, FORK_TRACE, FORK_STEP = "putright.step", "putright.forked_from_trace", "putright.forked_from_step"
PROJECT, WHOLE = "putright", "whole_message"
KINDS = ("LLM", "TOOL", "AGENT", "CHAIN", "GUARDRAIL", "EVALUATOR")


class Down(Exception):
    """TrajectDB did not answer, or refused the request."""


def call(path: str, body: dict, seconds: float = 20) -> dict:
    base = os.getenv("TRAJECTDB_URL", "").rstrip("/")
    if not base:
        raise Down("TRAJECTDB_URL is not set.")
    request = urllib.request.Request(base + path, json.dumps(body).encode(), {"content-type": "application/json"})
    if key := os.getenv("TRAJECTDB_API_KEY"):
        request.add_header("authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(request, timeout=seconds) as reply:
            return json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as error:
        raise Down(f"{error.code}: {error.read().decode(errors='replace')[:300]}") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise Down(str(error)) from error


def ask(sql: str) -> list[dict]:
    return call("/api/v1/query", {"query": sql}, 5)["rows"]


def pack(message: dict) -> dict:
    """TrajectDB 1.12.0 keeps a message's role, text and tool_call_id, but not its tool calls. Those messages are stored whole, as text."""
    if set(message) - {"role", "content", "tool_call_id"} or not isinstance(message.get("content"), str):
        return {"role": message["role"], "content": json.dumps({WHOLE: message}, ensure_ascii=False)}
    return message


def unpack(message: dict) -> dict:
    text = message.get("content") or ""
    return json.loads(text)[WHOLE] if text.startswith(f'{{"{WHOLE}"') else message


def nanoseconds(moment: str) -> int:
    return int(datetime.fromisoformat(moment.replace("Z", "+00:00")).timestamp() * 1_000_000) * 1000


def to_step(span: dict, step: int | None = None) -> dict:
    """One OpenTelemetry span, in the form Putright also writes to its trace file, as one TrajectDB step."""
    a, plain = span["attributes"], lambda i: i.removeprefix("0x")
    kind = a.get("gen_ai.span.kind")
    given, out = str(a.get("input.value", "")), str(a.get("output.value", ""))
    row = {
        "trace_id": plain(span["context"]["trace_id"]), "span_id": plain(span["context"]["span_id"]), "project_id": PROJECT, "name": span["name"],
        "kind": kind if kind in KINDS else "CHAIN", "status": "ERROR" if span["status"]["status_code"] == "ERROR" else "OK", "step_index": a.get(STEP, step or 0),
        "start_ns": nanoseconds(span["start_time"]), "end_ns": nanoseconds(span["end_time"]), "output_text": out, "conversation_id": a.get("session.id", ""),
    }  # fmt: skip
    if span.get("parent_id"):
        row["parent_span_id"] = plain(span["parent_id"])
    if kind == "LLM":
        messages = json.loads(a.get("gen_ai.input.messages") or "[]")
        row |= {"model": a.get("gen_ai.request.model", ""), "provider": a.get("gen_ai.provider.name", ""), "input_messages": [pack(m) for m in messages],
                "input_tokens": a.get("gen_ai.usage.input_tokens", 0), "output_tokens": a.get("gen_ai.usage.output_tokens", 0)}  # fmt: skip
    elif kind in ("TOOL", "GUARDRAIL"):
        row |= {"tool_name": span["name"], "tool_args": given, "tool_result": out}
    else:
        row["attributes"] = {"given": given[:2000]}
    if FORK_TRACE in a:
        row |= {"forked_from_trace": a[FORK_TRACE], "forked_from_step": a[FORK_STEP]}
    return row


class Recorder(SpanProcessor):
    """Numbers the steps of each run as they start, and sends them from a thread of its own, so the agent never waits for the database."""

    def __init__(self) -> None:
        self.lock, self.next, self.lost = threading.Lock(), defaultdict(int), 0
        self.waiting: queue.Queue[dict] = queue.Queue(maxsize=20_000)
        threading.Thread(target=self.work, daemon=True).start()

    def on_start(self, span, parent_context=None) -> None:
        with self.lock:
            run = span.get_span_context().trace_id
            span.set_attribute(STEP, self.next[run])
            self.next[run] += 1

    def on_end(self, span: ReadableSpan) -> None:
        try:
            self.waiting.put_nowait(to_step(json.loads(span.to_json())))
        except (queue.Full, KeyError, ValueError):
            self.lost += 1
        if span.parent is None:
            with self.lock:
                self.next.pop(span.get_span_context().trace_id, None)

    def work(self) -> None:
        while True:
            steps = [self.waiting.get()]
            while len(steps) < 200 and not self.waiting.empty():
                steps.append(self.waiting.get())
            try:
                call("/api/v1/spans/batch", {"spans": steps})
            except Exception:  # this thread must never die: others wait for it
                self.lost += len(steps)
            for _ in steps:
                self.waiting.task_done()

    def settle(self, seconds: float = 3) -> None:
        """Give the last steps a moment to arrive. Not queue.join(): that has no limit, and other agents keep adding."""
        end = time.monotonic() + seconds
        while self.waiting.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.05)


recorder: Recorder | None = None


def record(provider) -> bool:
    """Send every span of this program to TrajectDB as well, if one is set."""
    global recorder
    if not os.getenv("TRAJECTDB_URL"):
        return False
    recorder = Recorder()
    provider.add_span_processor(recorder)
    return True


@dataclass
class Branch:
    """A point in an earlier run, with everything the model had seen when it got there."""

    run: str
    step: int
    messages: list[dict]


def back_to(run: str, step: int) -> Branch:
    found = call(f"/api/v1/replay/{run}/{step}", {})
    return Branch(run, step, [unpack(m) for m in found["reconstructed_messages"]])


def before_the_repair(answer: str, version: str) -> Branch | None:
    """The moment before the agent wrote its last tested repair for this answer: all its reading done, the code not yet written."""
    if not re.fullmatch(r"[0-9a-zA-Z_-]{1,64}", answer):
        return None
    try:
        if recorder:
            recorder.settle()
        for run in ask(f"SELECT trace_id FROM spans WHERE conversation_id = '{answer}' AND name = 'put right one answer' ORDER BY start_ns DESC LIMIT 3"):
            steps = ask(f"SELECT step_index, kind, name FROM spans WHERE trace_id = '{run['trace_id']}' AND kind IN ('LLM', 'GUARDRAIL') ORDER BY step_index")
            gates = [i for i, s in enumerate(steps) if s["name"] == "proof gate"]
            if gates and (wrote := [s["step_index"] for s in steps[: gates[-1]] if s["kind"] == "LLM"]):
                branch = back_to(run["trace_id"], wrote[-1])
                # The same answer may have been repaired for another release before. That conversation is about other code.
                return branch if any(f"New release: {version}." in str(m.get("content")) for m in branch.messages) else None
    except (Down, KeyError):
        return None
    return None


def where_it_stopped() -> Branch | None:
    """The last turn of the run that is going on now, for a model provider that dropped the connection in the middle."""
    run = trace.get_current_span().get_span_context().trace_id
    try:
        if not recorder or not run:
            return None
        recorder.settle()
        last = ask(f"SELECT step_index FROM spans WHERE trace_id = '{run:032x}' AND kind = 'LLM' AND model = '{MODEL}' ORDER BY step_index DESC LIMIT 1")
        return back_to(f"{run:032x}", last[0]["step_index"]) if last else None
    except (Down, KeyError):
        return None


def as_history(messages: list[dict]) -> list:
    """Chat messages as the agent library's own, so the run goes on as if it had never stopped. The rules are sent again by the agent."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
        ThinkingPart,
        ToolCallPart,
        ToolReturnPart,
        UserPromptPart,
    )

    history, names = [], {}
    for m in messages:
        text = m.get("content") or ""
        if m["role"] == "assistant":
            thought = [ThinkingPart(m["reasoning_content"], id="reasoning_content", provider_name="openai")] if m.get("reasoning_content") else []
            calls = [ToolCallPart(c["function"]["name"], c["function"]["arguments"], c["id"]) for c in m.get("tool_calls") or []]
            names |= {c.tool_call_id: c.tool_name for c in calls}
            history.append(ModelResponse([*thought, *([TextPart(text)] if text else []), *calls]))
        elif m["role"] in ("user", "tool"):
            part = UserPromptPart(text) if m["role"] == "user" else ToolReturnPart(names.get(m["tool_call_id"], "tool"), as_data(text), m["tool_call_id"])
            if history and isinstance(history[-1], ModelRequest):
                history[-1].parts.append(part)
            else:
                history.append(ModelRequest([part]))
    return history


def as_data(text: str) -> object:
    try:
        return json.loads(text) if text[:1] in "{[" else text
    except ValueError:
        return text


def load(path) -> int:
    """Send the runs in one of Putright's trace files to TrajectDB, for runs made before it was switched on."""
    whole = defaultdict(list)
    with open(path, encoding="utf-8") as file:
        for line in file:
            whole[(span := json.loads(line))["context"]["trace_id"]].append(span)
    steps = [to_step(s, i) for run in whole.values() if any(s["attributes"].get("gen_ai.span.kind") == "LLM" for s in run)
             for i, s in enumerate(sorted(run, key=lambda s: s["start_time"]))]  # fmt: skip
    for i in range(0, len(steps), 200):
        call("/api/v1/spans/batch?dedup_span_id=1", {"spans": steps[i : i + 200]}, 60)
    return len(steps)


def summary() -> dict:
    """What all recorded runs say together. COUNT(DISTINCT ...) is only used on ids: on long text, TrajectDB 1.12.0 returns 1."""
    one = lambda sql: next(iter(ask(sql)[0].values()))  # noqa: E731
    mine = f"project_id = '{PROJECT}'"
    return {
        "runs": one(f"SELECT COUNT(DISTINCT trace_id) AS n FROM spans WHERE {mine} AND kind = 'AGENT'"),
        "steps": one(f"SELECT COUNT(*) AS n FROM spans WHERE {mine}"),
        "refused_then_proven": one(f"SELECT COUNT(DISTINCT trace_id) AS n FROM spans WHERE {mine} AND TRAJECTORY 'GUARDRAIL(ERROR) >> GUARDRAIL(OK)'"),
        "refused_and_never_proven": one(f"SELECT COUNT(DISTINCT trace_id) AS n FROM spans WHERE {mine} AND TRAJECTORY 'GUARDRAIL(ERROR)' AND NOT TRAJECTORY 'GUARDRAIL(OK)'"),
        "went_on_from_an_earlier_step": one(f"SELECT COUNT(*) AS n FROM spans WHERE {mine} AND forked_from_trace != ''"),
    }  # fmt: skip
