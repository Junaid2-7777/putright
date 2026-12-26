"""Send recorded runs to Future AGI's cloud once more. Its free plan keeps a trace for 14 days, and our site goes on naming the numbers of the runs it shows.

    uv run python scripts/send_again.py                            says what it would send, and sends nothing. The runs are those of data/demo-traces.jsonl
    uv run python scripts/send_again.py --send                     sends them
    ... --uncut .cache/make-demo                                   the same runs with their whole texts, while the files of the recording are on this computer
    ... .cache/traces.jsonl                                        the runs of other files instead
    ... --only 2b37be171e1b4dd790a70c91a820f746                    only the run with this number, to try it
    ... --same-times                                               leaves the times as they were recorded. Without it, they move to the last 24 hours by whole days
    ... --new-numbers                                              gives every copy a number of its own. It cannot be mixed up with the first one then, but no page of ours names it
    ... --anyway                                                   also sends what is probably still there, if its times are the same

What arrives is a copy, and every step of it says so: putright.copy tells the day of the run and the day of the copy, putright.copy_of the number of the run, putright.recorded_at
the time of the step, and the tag "copy" lets the dashboard filter them. Nothing is run again and no model is asked. What the steps say, how long they took and which version made them stays as it was.

A run is left out while Future AGI probably still has it: for 14 days after it was recorded, and for 14 days after its last copy. The copies are written down in .cache/sent-again.json
as they arrive, so this can be started twice, and after a break the same command goes on. To send, it needs FI_API_KEY and FI_SECRET_KEY.

Tried on 26 December 2026: a number that arrives twice with the same times stays one run. If it arrives with other times while the first is there, Future AGI cannot open the run
any more (error 503). So that is refused here, also with --anyway.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fi_instrumentation import register
from fi_instrumentation.fi_types import ProjectType
from fi_instrumentation.otel import HTTPSpanExporter
from fi_instrumentation.settings import get_env_traces_endpoint
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import SpanContext, SpanKind, Status, StatusCode, TraceFlags

from putright.cloud import missing_keys
from putright.letters import in_words
from putright.runs import PROJECT
from putright.settings import ROOT
from putright.site import TRACES
from putright.store import how_many

SENT = ROOT / ".cache" / "sent-again.json"
KEPT = timedelta(days=14)  # by the free plan. Their documentation does not say from which moment they count
LARGEST = 4_000_000  # letters in one request. Future AGI takes 16 MiB
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass
class Run:
    number: str
    steps: list[dict]

    @property
    def began(self) -> datetime:
        return min(moment(s["start_time"]) for s in self.steps)

    @property
    def ended(self) -> datetime:
        return max(moment(s["end_time"]) for s in self.steps)


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def nanoseconds(at: datetime) -> int:
    return (at - EPOCH) // timedelta(microseconds=1) * 1000


def bare(number: str) -> str:
    return number.removeprefix("0x").lower()


# What there is


def files(paths: Iterable[Path]) -> Iterator[Path]:
    """A folder stands for all trace files in it."""
    for path in paths:
        found = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path] if path.is_file() else []
        if not found:
            raise SystemExit(f"There are no recorded steps in {path}. A server writes its own to .cache/traces.jsonl.")
        yield from found


def steps(paths: Iterable[Path]) -> Iterator[dict]:
    """A server may be writing its last line right now, so one that cannot be read is left out, and that is said."""
    for path in files(paths):
        with path.open(encoding="utf-8") as file:
            for n, line in enumerate(file, 1):
                if not line.strip():
                    continue
                try:
                    step = json.loads(line)
                    step["context"]["trace_id"], step["context"]["span_id"], step["start_time"], step["end_time"]
                except (ValueError, KeyError, TypeError):
                    print(f"Line {n} of {path.name} is no whole step and is left out.")
                    continue
                yield step


def runs(paths: Iterable[Path], uncut: Iterable[Path] = ()) -> tuple[list[Run], int]:
    """The runs, the oldest first, and how many of their steps came from the uncut files. A step that stands in two files is taken once."""
    found = {bare(s["context"]["span_id"]): s for s in reversed(list(steps(paths)))}
    whole = {bare(s["context"]["span_id"]): s for s in steps(uncut) if bare(s["context"]["span_id"]) in found}
    each = defaultdict(list)
    for name, step in found.items():
        step = whole.get(name, step)
        each[bare(step["context"]["trace_id"])].append(step)
    return sorted((Run(number, sorted(some, key=lambda s: s["end_time"])) for number, some in each.items()), key=lambda r: r.began), len(whole)


# What a copy looks like


def days_later(some: list[Run], now: datetime) -> timedelta:
    """Whole days, so that every step keeps its time of the day, the order and the pauses stay, and none lies in the future."""
    return timedelta(days=max((now - max(r.ended for r in some)).days, 0))


def new_number(run: str, day: date) -> str:
    """The same for one run and one day, however often this is started."""
    return uuid.uuid5(uuid.UUID(hex=run), day.isoformat()).hex


def told(run: Run, today: date) -> str:
    """True also for a run that was only kept on this computer until now, as those of a measurement are."""
    return f"A copy. This run was recorded on {in_words(run.began.date())}, and the copy was sent on {in_words(today)}. Nothing was run again."


def copy_of(run: Run, number: str, later: timedelta, resource: Resource, today: date) -> list[ReadableSpan]:
    """The recorded steps as the exporter takes them. The numbers of the steps stay with the number of the run: if a copy meets the first one after all, it can take its place."""
    says = told(run, today)

    def context(step: str) -> SpanContext:
        step = bare(step) if number == run.number else uuid.uuid5(uuid.UUID(hex=number), bare(step)).hex[:16]
        return SpanContext(int(number, 16), int(step, 16), is_remote=False, trace_flags=TraceFlags(TraceFlags.SAMPLED))

    def at(text: str) -> int:
        return nanoseconds(moment(text) + later)

    def one(step: dict) -> ReadableSpan:
        status = StatusCode[step["status"]["status_code"]]
        marks = {"putright.copy": says, "putright.copy_of": run.number, "putright.recorded_at": step["start_time"], "tag.tags": ("copy",)}
        return ReadableSpan(
            step["name"], context(step["context"]["span_id"]), context(step["parent_id"]) if step.get("parent_id") else None, resource,
            attributes=step["attributes"] | marks, events=[Event(e["name"], e.get("attributes"), at(e["timestamp"])) for e in step.get("events", [])],
            kind=SpanKind[step.get("kind", "INTERNAL").removeprefix("SpanKind.")], instrumentation_scope=InstrumentationScope("putright.send_again"),
            status=Status(status, step["status"].get("description") if status is StatusCode.ERROR else None), start_time=at(step["start_time"]), end_time=at(step["end_time"]),
        )  # fmt: skip

    return [one(step) for step in run.steps]


# What was sent before


def written_down() -> list[dict]:
    return json.loads(SENT.read_text(encoding="utf-8")) if SENT.is_file() else []


def write_down(line: dict) -> None:
    SENT.parent.mkdir(parents=True, exist_ok=True)
    made = SENT.with_suffix(".new")
    made.write_text(json.dumps([*written_down(), line], indent=1), encoding="utf-8")
    made.replace(SENT)


def there_until(run: Run, new_numbers: bool, to: str, sent: list[dict]) -> datetime:
    """When Future AGI has probably dropped the last trace that this copy could be taken for. A copy with its old times may be dropped sooner, but nobody knows that."""
    copies = [moment(s["sent"]) for s in sent if s["run"] == run.number and s["to"] == to and (s["as"] != run.number) == new_numbers]
    return max([*copies, *([] if new_numbers else [run.began])], default=EPOCH) + KEPT


def would_spoil(run: Run, later: timedelta, to: str, sent: list[dict], now: datetime) -> bool:
    """Whether Future AGI may hold this number with other times. Two of them under one number, and it opens neither."""
    there = [moment(s["began"]) for s in sent if s["run"] == s["as"] == run.number and s["to"] == to and moment(s["sent"]) + KEPT > now]
    return any(began != run.began + later for began in [*there, *([run.began] if run.began + KEPT > now else [])])


# Sending


def exporter() -> SpanExporter:
    """The one that src/putright/tracing.py gets from register(): the address and the keys come from the same settings."""
    return HTTPSpanExporter(timeout=60)


def pieces(run: Run, copies: list[ReadableSpan]) -> Iterator[list[ReadableSpan]]:
    some, size = [], 0
    for step, copy in zip(run.steps, copies, strict=True):
        length = len(json.dumps(step))
        if some and size + length > LARGEST:
            yield some
            some, size = [], 0
        some, size = [*some, copy], size + length
    yield some


def send(some: list[Run], given: argparse.Namespace, later: timedelta, now: datetime, to: str) -> None:
    out = exporter()
    resource = register(project_name=PROJECT, project_type=ProjectType.OBSERVE, set_global_tracer_provider=False, verbose=False, batch=False, span_exporter=out).resource
    done = 0
    for run in some:
        number = new_number(run.number, now.date()) if given.new_numbers else run.number
        if any(out.export(piece) is not SpanExportResult.SUCCESS for piece in pieces(run, copy_of(run, number, later, resource, now.date()))):
            raise SystemExit(f"Future AGI did not take run {number}. {how_many(done, 'run')} arrived before it and {'is' if done == 1 else 'are'} written down. Start the same command again to go on.")
        write_down({"run": run.number, "as": number, "began": (run.began + later).isoformat(), "sent": now.isoformat(timespec="seconds"), "steps": len(run.steps), "to": to})
        done += 1
        print(f"  {done} of {len(some)}  {number}  {how_many(len(run.steps), 'step')}  {next((s['name'] for s in run.steps if not s.get('parent_id')), '')}")
    print(f"Future AGI took {how_many(done, 'run')} with {how_many(sum(len(r.steps) for r in some), 'step')}. That says they arrived, not that the dashboard shows them. Look for one of these numbers in the project {PROJECT}.")


def span_of(some: list[Run], later: timedelta = timedelta()) -> str:
    first, last = min(r.began for r in some) + later, max(r.ended for r in some) + later
    return f"{in_words(first.date())}, {first:%H:%M} to {f'{in_words(last.date())}, ' if last.date() != first.date() else ''}{last:%H:%M} UTC"


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("traces", nargs="*", type=Path, help="trace files, or folders with trace files")
    ask.add_argument("--uncut", nargs="+", type=Path, default=[], metavar="PATH", help="take the same steps from here, where they stand with their whole texts")
    ask.add_argument("--only", nargs="+", default=[], metavar="NUMBER")
    ask.add_argument("--same-times", action="store_true")
    ask.add_argument("--new-numbers", action="store_true")
    ask.add_argument("--anyway", action="store_true")
    ask.add_argument("--send", action="store_true")
    given = ask.parse_args()
    now, to, missing = datetime.now(UTC), get_env_traces_endpoint(), missing_keys()
    keys = f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'}"
    if given.send and missing:
        raise SystemExit(f"{keys} not set, so nothing can be sent. Put both keys of Future AGI into .env, see .env.example.")

    some, whole = runs(given.traces or [TRACES], given.uncut)
    if lost := {bare(n) for n in given.only} - {r.number for r in some}:
        raise SystemExit(f"There is no run {' and no run '.join(sorted(lost))} in these files.")
    some = [r for r in some if not given.only or r.number in {bare(n) for n in given.only}]
    if not some:
        raise SystemExit("There are no runs in these files.")
    every = sum(len(r.steps) for r in some)
    print(f"{how_many(len(some), 'run')} with {how_many(every, 'step')}, recorded on {span_of(some)}.")
    if given.uncut:
        print(f"{whole} of all steps in the files are taken from the uncut ones.")
    elif not given.traces:
        print("Their long texts are cut, as in the recording. With --uncut .cache/make-demo they are whole, if the files of the recording are still there.")

    sent = written_down()
    still = [] if given.anyway else [r for r in some if there_until(r, given.new_numbers, to, sent) > now]
    if still:
        last = max(there_until(r, given.new_numbers, to, sent) for r in still)
        print(f"{how_many(len(still), 'run')} {'is' if len(still) == 1 else 'are'} left out: Future AGI probably still has {'it' if len(still) == 1 else 'them'}, until {in_words(last.date())}, {last:%H:%M} UTC at the latest. "
              "With other times under the same number it could not open them any more. --new-numbers sends copies with numbers of their own.")
        some = [r for r in some if r not in still]
    if not some:
        print("So there is nothing to send.")
        return

    later = timedelta() if given.same_times else days_later(some, now)
    if not given.new_numbers and (spoiled := [r for r in some if would_spoil(r, later, to, sent, now)]):
        raise SystemExit(f"Not sent: Future AGI probably still has {how_many(len(spoiled), 'run')} of these with other times, and it cannot open a run whose number came with two. "
                         "--new-numbers gives each copy a number of its own, and --same-times leaves the times as they are.")
    print(f'To the project "{PROJECT}" at {to}: {how_many(len(some), "run")} with {how_many(sum(len(r.steps) for r in some), "step")}.')
    print("Numbers: each copy gets a new one, and says in putright.copy_of which run it is." if given.new_numbers else "Numbers: each copy keeps the number of its run, so a number on the site leads to it.")
    if given.same_times:
        print(f"Times: as recorded.{' They are more than 14 days old. If Future AGI counts from them, these copies are gone at once.' if now - min(r.began for r in some) > KEPT else ''}")
    else:
        print(f"Times: {how_many(later.days, 'day')} later than recorded, so {span_of(some, later)}." if later else "Times: as recorded, because that is less than a day ago.")
    print(f"Every step says: \"{told(some[0], now.date())}\"")
    if not given.send:
        print(f"Nothing was sent. Add --send to send {'it' if len(some) == 1 else 'them'}." + (f" {keys} not set here, and without {'it' if len(missing) == 1 else 'them'} nothing can be sent." if missing else ""))
        return
    send(some, given, later, now, to)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
