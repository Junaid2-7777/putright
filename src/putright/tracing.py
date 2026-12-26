"""Future AGI tracing. The spans are written to a local file. With FI keys, the same ones go to the dashboard as well."""
from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status, StatusCode

from .mask import hide
from .runs import FORK_STEP, FORK_TRACE, record
from .settings import ROOT
from .version import stamp

KIND, INPUT, OUTPUT, SESSION = "gen_ai.span.kind", "input.value", "output.value", "session.id"
TRACES = ROOT / ".cache" / "traces.jsonl"
WRITING = threading.Lock()  # for the trace files. forget_runs() writes them anew, and a step that came in between would be lost
_started = False
# Characters that JSON leaves alone and that end a line for many programs. They come along when somebody copies a text from a chat
LINE_ENDS = {code: f"\\u{code:04x}" for code in (0x85, 0x2028, 0x2029)}


def rotated(path: Path) -> list[Path]:
    """The older trace files beside this one, the oldest first."""
    return sorted(path.parent.glob(f"{path.stem}-[0-9]*{path.suffix}"))


class FileExporter(SpanExporter):
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with WRITING, contextlib.suppress(OSError):  # another program may have the file open
            if self.path.exists() and self.path.stat().st_size > 100_000_000:
                self.path.rename(self.path.with_stem(f"{self.path.stem}-{time.strftime('%Y%m%d-%H%M%S')}"))
                for old in rotated(self.path)[:-20]:
                    old.unlink()
        with WRITING, self.path.open("a", encoding="utf-8") as file:
            file.writelines(json.dumps(json.loads(s.to_json()), ensure_ascii=False).translate(LINE_ENDS) + "\n" for s in spans)
        return SpanExportResult.SUCCESS


class Stamped(SpanProcessor):
    """Every span says which version made it, also those of the model calls. In the dashboard a filter on putright.rules then sets two versions side by side."""

    def on_start(self, span, parent_context=None) -> None:
        span.set_attributes(stamp())


def start(path: Path = TRACES) -> str:
    """Turn tracing on once. Returns where traces go."""
    global _started
    cloud = bool(os.getenv("FI_API_KEY") and os.getenv("FI_SECRET_KEY"))
    where = "Future AGI and a local file" if cloud else "a local file"
    if _started:
        return where
    from fi_instrumentation import register
    from fi_instrumentation.fi_types import ProjectType

    logging.getLogger("traceai_openai").setLevel(logging.ERROR)  # it asks for a package that was retired
    from traceai_openai import OpenAIInstrumentor

    own = {} if cloud else {"span_exporter": FileExporter(path)}
    provider = register(project_name="putright", project_type=ProjectType.OBSERVE, set_global_tracer_provider=True, verbose=False, batch=cloud, **own)
    if cloud:
        provider.add_span_processor(SimpleSpanProcessor(FileExporter(path)))
    provider.add_span_processor(Stamped())
    where += " and TrajectDB" if record(provider) else ""
    OpenAIInstrumentor().instrument(tracer_provider=provider)
    _started = True
    return where


def text(value: object, limit: int = 6000) -> str:
    """What mask.py finds, such as an e-mail address or a phone number, leaves this computer in no trace and stands in no local file. A name is not found.
    A little more is read than is kept, so that no value is cut in two."""
    return hide((value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str))[: limit + 200])[:limit]


class Span:
    def __init__(self, span: trace.Span):
        self.span = span

    @property
    def trace(self) -> str:
        """The id under which this run stands in the local file and in Future AGI's dashboard. "" while nothing is recorded."""
        about = self.span.get_span_context()
        return trace.format_trace_id(about.trace_id) if about.is_valid else ""

    def output(self, value: object, ok: bool = True) -> None:
        self.span.set_attribute(OUTPUT, text(value))
        if not ok:
            self.span.set_status(Status(StatusCode.ERROR, text(value, 300)))

    def fields(self, **values: object) -> None:
        """Plain attributes under our own name. An evaluation in Future AGI's dashboard takes its inputs from them."""
        self.span.set_attributes({f"putright.{name}": text(value) for name, value in values.items()})

    def forked_from(self, run: str, step: int) -> None:
        self.span.set_attributes({FORK_TRACE: run, FORK_STEP: step})

    def score(self, name: str, passed: bool, why: str) -> None:
        """Attach a check result as an evaluation. It is measured by running code, not judged by a model."""
        self.span.add_event("gen_ai.evaluation.result", {
            "gen_ai.evaluation.name": name, "gen_ai.evaluation.score.value": float(passed),
            "gen_ai.evaluation.score.label": "pass" if passed else "fail", "gen_ai.evaluation.explanation": text(why, 600)})  # fmt: skip
        self.span.set_attribute(f"eval.{name}", passed)


def current() -> Span:
    """The step that is running now."""
    return Span(trace.get_current_span())


@contextmanager
def span(name: str, kind: str, given: object = "", session: str = "") -> Iterator[Span]:
    """kind is one of AGENT, TOOL, CHAIN, GUARDRAIL or EVALUATOR."""
    with trace.get_tracer("putright").start_as_current_span(name, record_exception=False, set_status_on_exception=False) as current:
        current.set_attribute(KIND, kind)
        current.set_attribute(INPUT, text(given))
        if kind == "TOOL":
            current.set_attribute("gen_ai.tool.name", name)
        if session:
            current.set_attribute(SESSION, session)
        try:
            yield Span(current)
        except Exception as error:  # written down here and not by the library, because its text may quote what somebody asked
            current.add_event("exception", {"exception.type": type(error).__name__, "exception.message": text(str(error), 1000)})
            current.set_status(Status(StatusCode.ERROR, text(f"{type(error).__name__}: {error}", 300)))
            raise
