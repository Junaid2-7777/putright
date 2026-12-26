"""scripts/send_again.py: a recorded run arrives at Future AGI once more, under its own number, and nobody can take it for a new run."""
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import format_span_id, format_trace_id

from putright import tracing

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import send_again  # noqa: E402

LONG_AGO = datetime(2026, 11, 3, 23, 58, tzinfo=UTC)


class Refuses(SpanExporter):
    """Takes so many requests, and no more."""

    def __init__(self, takes: int):
        self.takes, self.got = takes, []

    def export(self, spans):
        if len(self.got) == self.takes:
            return SpanExportResult.FAILURE
        self.got.append(spans)
        return SpanExportResult.SUCCESS


def recorded(file: Path, began: datetime = LONG_AGO, runs: int = 2, text: str = "How many pulls?") -> Path:
    """What our own tracer writes, moved to another day."""
    tracer = TracerProvider()
    tracer.add_span_processor(SimpleSpanProcessor(tracing.FileExporter(file)))
    at = send_again.nanoseconds(began)
    for n in range(runs):
        with tracer.get_tracer("putright").start_as_current_span("answer one question", start_time=at, end_on_exit=False) as whole:
            whole.set_attributes({"gen_ai.span.kind": "AGENT", "input.value": text, "session.id": f"q{n}", "putright.version": "0.0.9"})
            with tracer.get_tracer("putright").start_as_current_span("fact gate", start_time=at + 10**9, end_on_exit=False) as gate:
                gate.add_event("gen_ai.evaluation.result", {"gen_ai.evaluation.name": "facts", "gen_ai.evaluation.score.value": 0.0}, timestamp=at + 2 * 10**9)
                gate.set_status(tracing.Status(tracing.StatusCode.ERROR, "another figure"))
            gate.end(at + 3 * 10**9)
        whole.end(at + 240 * 10**9)
        at += 300 * 10**9
    return file


@pytest.fixture
def typed(tmp_path, monkeypatch, capsys):
    """Starts the script as somebody types it. Returns what it said and what arrived."""
    monkeypatch.setattr(send_again, "SENT", tmp_path / "sent-again.json")
    monkeypatch.setenv("FI_API_KEY", "a")
    monkeypatch.setenv("FI_SECRET_KEY", "b")

    def start(*words, to=None):
        memory = to or InMemorySpanExporter()
        monkeypatch.setattr(send_again, "exporter", lambda: memory)
        monkeypatch.setattr(sys, "argv", ["send_again.py", *map(str, words)])
        capsys.readouterr()
        send_again.main()
        return capsys.readouterr().out, () if to else memory.get_finished_spans()

    return start


def lines(file: Path) -> list[dict]:
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


def test_without_send_it_says_what_it_would_do_and_does_nothing(typed, tmp_path, monkeypatch):
    file = recorded(tmp_path / "traces.jsonl")
    said, arrived = typed(file)
    assert not arrived and not send_again.SENT.exists()
    assert "2 runs with 4 steps, recorded on 3 November 2026, 23:58 to 4 November 2026, 00:07 UTC." in said and "Nothing was sent. Add --send" in said and "later than recorded" in said
    monkeypatch.delenv("FI_API_KEY")
    assert "FI_API_KEY is not set here" in typed(file)[0]
    with pytest.raises(SystemExit, match="FI_API_KEY is not set, so nothing can be sent"):
        typed(file, "--send")


def test_a_copy_keeps_its_number_and_says_that_it_is_one(typed, tmp_path):
    file = recorded(tmp_path / "traces.jsonl")
    said, arrived = typed(file, "--send")
    was, now = {s["context"]["span_id"]: s for s in lines(file)}, datetime.now(UTC)
    assert len(arrived) == len(was) == 4 and "Future AGI took 2 runs with 4 steps" in said
    for copy in arrived:
        old = was[f"0x{format_span_id(copy.context.span_id)}"]
        assert f"0x{format_trace_id(copy.context.trace_id)}" == old["context"]["trace_id"] and (copy.parent and f"0x{format_span_id(copy.parent.span_id)}") == old["parent_id"]
        moved = copy.start_time - send_again.nanoseconds(send_again.moment(old["start_time"]))
        assert moved % (86_400 * 10**9) == 0, "the time of the day stays"
        assert copy.end_time - copy.start_time == send_again.nanoseconds(send_again.moment(old["end_time"])) - send_again.nanoseconds(send_again.moment(old["start_time"]))
        assert "November 2026, and the copy was sent on" in (says := copy.attributes["putright.copy"]) and "again on" not in says and copy.attributes["tag.tags"] == ("copy",)
        assert copy.attributes["putright.recorded_at"] == old["start_time"] and f"0x{copy.attributes['putright.copy_of']}" == old["context"]["trace_id"]
        assert old["attributes"].items() <= dict(copy.attributes).items(), "what the step says is as it was, also which version made it"
        assert copy.resource.attributes["project_name"] == "putright" and copy.resource.attributes["project_type"] == "observe"
    gate = next(s for s in arrived if s.name == "fact gate")
    assert gate.status.description == "another figure" and gate.events[0].attributes["gen_ai.evaluation.name"] == "facts" and gate.events[0].timestamp == gate.start_time + 10**9
    last = max(s.end_time for s in arrived)
    assert send_again.nanoseconds(now - timedelta(days=1)) < last <= send_again.nanoseconds(now), "the last 24 hours, and never the future"


def test_what_is_probably_still_there_is_left_out(typed, tmp_path):
    fresh = recorded(tmp_path / "fresh.jsonl", datetime.now(UTC) - timedelta(days=13), runs=1)
    said, arrived = typed(fresh, "--send")
    assert not arrived and "1 run is left out: Future AGI probably still has it" in said and "nothing to send" in said
    with pytest.raises(SystemExit, match="cannot open a run whose number came with two"):
        typed(fresh, "--send", "--anyway")
    assert len(typed(fresh, "--send", "--anyway", "--same-times")[1]) == 2 and len(typed(fresh, "--send", "--new-numbers")[1]) == 2


def test_no_number_is_sent_with_two_times(typed, tmp_path):
    """Tried on 26 December 2026: Future AGI answers 503 for a run whose number arrived a second time with other times, and for good."""
    file = recorded(tmp_path / "traces.jsonl", runs=1)
    assert len(typed(file, "--send")[1]) == 2 and len(typed(file, "--send", "--anyway")[1]) == 2, "the same times once more do no harm"
    kept = json.loads(send_again.SENT.read_text(encoding="utf-8"))
    send_again.SENT.write_text(json.dumps([line | {"began": (send_again.moment(line["began"]) - timedelta(days=3)).isoformat()} for line in kept]), encoding="utf-8")
    with pytest.raises(SystemExit, match="--new-numbers gives each copy a number of its own"):
        typed(file, "--send", "--anyway")


def test_starting_it_twice_sends_nothing_twice(typed, tmp_path, monkeypatch):
    file = recorded(tmp_path / "traces.jsonl")
    assert len(typed(file, "--send")[1]) == 4 and not typed(file, "--send")[1]
    kept = json.loads(send_again.SENT.read_text(encoding="utf-8"))
    send_again.SENT.write_text(json.dumps([line | {"sent": (send_again.moment(line["sent"]) - timedelta(days=14)).isoformat()} for line in kept]), encoding="utf-8")
    assert len(typed(file, "--send")[1]) == 4, "14 days later the copy is gone as well"
    monkeypatch.setenv("FI_TRACES_URL", "http://127.0.0.1:9")
    assert len(typed(file, "--send")[1]) == 4, "another address knows nothing of it"


def test_after_a_break_it_goes_on_with_the_rest(typed, tmp_path):
    file = recorded(tmp_path / "traces.jsonl", runs=3)
    with pytest.raises(SystemExit, match="1 run arrived before it and is written down"):
        typed(file, "--send", to=Refuses(1))
    said, arrived = typed(file, "--send")
    assert len(arrived) == 4 and "Future AGI took 2 runs" in said


def test_a_number_of_its_own_is_the_same_all_day(typed, tmp_path):
    file = recorded(tmp_path / "traces.jsonl", datetime.now(UTC) - timedelta(days=2), runs=1)
    (_, first), (_, twice), (_, again) = typed(file, "--send", "--new-numbers"), typed(file, "--send", "--new-numbers"), typed(file, "--send", "--new-numbers", "--anyway")
    number = {format_trace_id(s.context.trace_id) for s in first}
    assert len(number) == 1 and not twice, "the first run is still there, and that is no reason to wait"
    assert f"0x{first[0].attributes['putright.copy_of']}" == lines(file)[0]["context"]["trace_id"] != f"0x{number.pop()}"
    assert {s.context.span_id for s in first} == {s.context.span_id for s in again} and not {f"0x{format_span_id(s.context.span_id)}" for s in first} & {s["context"]["span_id"] for s in lines(file)}
    assert next(s for s in first if s.parent).parent.span_id == next(s for s in first if not s.parent).context.span_id


def test_the_times_may_stay(typed, tmp_path):
    """Then too a second start sends nothing: how old the times are does not say whether the copy is gone."""
    file = recorded(tmp_path / "traces.jsonl")
    said, arrived = typed(file, "--send", "--same-times")
    assert "gone at once" in said and {s.start_time for s in arrived} == {send_again.nanoseconds(send_again.moment(s["start_time"])) for s in lines(file)}
    assert not typed(file, "--send", "--same-times")[1]


def test_the_whole_texts_come_from_the_uncut_files(typed, tmp_path):
    whole = recorded(tmp_path / "work" / "2025.4.2" / "traces.jsonl", text="How many pulls does the Free plan allow in an hour?")
    recorded(whole, runs=1)  # one that is not in the recording
    cut = tmp_path / "demo-traces.jsonl"
    cut.write_text("".join(json.dumps(s | {"attributes": {k: str(v)[:8] for k, v in s["attributes"].items()}}) + "\n" for s in lines(whole)[:4]) + '{"name": "half a li', encoding="utf-8")
    said, arrived = typed(cut, "--uncut", tmp_path / "work", "--send")
    assert len(arrived) == 4 and "4 of all steps" in said and "Line 5 of demo-traces.jsonl is no whole step" in said
    assert {s.attributes["input.value"] for s in arrived if not s.parent} == {"How many pulls does the Free plan allow in an hour?"}


def test_one_run_can_be_tried_and_a_wrong_number_is_said(typed, tmp_path):
    file = recorded(tmp_path / "traces.jsonl")
    number = lines(file)[0]["context"]["trace_id"]
    assert {f"0x{format_trace_id(s.context.trace_id)}" for s in typed(file, "--only", number, "--send")[1]} == {number}
    with pytest.raises(SystemExit, match="There is no run abc in these files"):
        typed(file, "--only", "abc")
    with pytest.raises(SystemExit, match="There are no recorded steps in"):
        typed(tmp_path / "nowhere.jsonl")


def test_a_long_run_goes_in_pieces_and_counts_once(typed, tmp_path, monkeypatch):
    file, out = recorded(tmp_path / "traces.jsonl", runs=1), Refuses(9)
    monkeypatch.setattr(send_again, "LARGEST", 10)
    typed(file, "--send", to=out)
    assert [len(piece) for piece in out.got] == [1, 1] and len(json.loads(send_again.SENT.read_text(encoding="utf-8"))) == 1


def test_the_recording_can_be_sent(typed):
    """Every step in data/ has the form that this script reads."""
    some, _ = send_again.runs([send_again.TRACES])
    said, arrived = typed("--new-numbers", "--send")
    assert len(arrived) == sum(len(r.steps) for r in some) and "Their long texts are cut" in said


def test_it_is_the_exporter_that_the_program_uses():
    """The same address and the same keys as in tracing.start(). Nothing is sent here."""
    from fi_instrumentation import register

    provider = register(project_name="x", project_type=send_again.ProjectType.OBSERVE, verbose=False, batch=False)
    (theirs,), ours = provider._active_span_processor._span_processors, send_again.exporter()
    assert type(theirs.span_exporter) is type(ours) and theirs.span_exporter._endpoint == ours._endpoint
