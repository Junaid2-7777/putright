"""Whoever asks to be forgotten leaves every trace file on this computer, whatever a line of it looks like."""
import json
import threading
from pathlib import Path

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

from putright import forget, story, tracing


def step(run, answer="", text="words"):
    return json.dumps({"context": {"trace_id": run}, "attributes": {"session.id": answer, "input.value": text} if answer else {"input.value": text}}, ensure_ascii=False) + "\n"


@pytest.mark.parametrize("other", [step("2", "b", "copied from a chat\u2028next line"), step("2", "b")[:-25], ""], ids=["a line end inside a text", "half a line", "nothing"])
def test_a_strange_line_of_somebody_else_stops_nobody_from_being_forgotten(tmp_path, other):
    file = tmp_path / "traces.jsonl"
    file.write_text(step("1", "a") + other + "\n" + step("1"), encoding="utf-8", newline="\n")
    assert forget.forget_runs(file, ["a"]) == 2
    assert file.read_text(encoding="utf-8").strip("\n") == other.strip("\n")


def test_half_a_line_goes_if_it_is_theirs_or_nobody_knows(tmp_path):
    file = tmp_path / "traces.jsonl"
    file.write_text(step("1", "a")[:-10] + "\n" + step("2", "b") + step("3", "a")[:12], encoding="utf-8", newline="\n")
    assert forget.forget_runs(file, ["a"]) == 2 and file.read_text(encoding="utf-8") == step("2", "b")


def test_the_older_trace_files_are_cleaned_as_well(tmp_path):
    file, older = tmp_path / "traces.jsonl", tmp_path / "traces-20261224-101010.jsonl"
    older.write_text(step("1") + step("2", "b"), encoding="utf-8", newline="\n")
    file.write_text(step("1", "a") + step("3", "c"), encoding="utf-8", newline="\n")
    assert forget.forget_runs(file, ["a"]) == 2, "their run began in the older file"
    assert older.read_text(encoding="utf-8") == step("2", "b") and file.read_text(encoding="utf-8") == step("3", "c")


def test_every_line_of_the_file_is_one_step_whatever_a_customer_wrote(tmp_path):
    file, provider = tmp_path / "traces.jsonl", TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(tracing.FileExporter(file)))
    asked = "Copied from a chat:\u2028how many\u2029exports\u0085?"
    with provider.get_tracer("test").start_as_current_span("read a past answer") as span:
        span.set_attributes({"session.id": "b", "input.value": asked})
    text = file.read_text(encoding="utf-8")
    assert len(text.splitlines()) == 1 and json.loads(text)["attributes"]["input.value"] == asked and len(story.load(file)) == 1


def test_a_step_that_is_written_meanwhile_is_not_lost(tmp_path, monkeypatch):
    """The agent works for b while a is forgotten in the same program. Its step comes after the file was read, and before it is written anew."""
    file, provider, write = tmp_path / "traces.jsonl", TracerProvider(), Path.write_text
    file.write_text(step("1", "a") + step("2", "b"), encoding="utf-8", newline="\n")
    provider.add_span_processor(SimpleSpanProcessor(tracing.FileExporter(file)))
    writer = threading.Thread(target=lambda: provider.get_tracer("test").start_span("made for b meanwhile").end())

    def later(*args, **more):
        writer.start()
        writer.join(0.5)
        return write(*args, **more)

    monkeypatch.setattr(Path, "write_text", later)
    assert forget.forget_runs(file, ["a"]) == 1
    writer.join(5)
    assert "made for b meanwhile" in file.read_text(encoding="utf-8")
