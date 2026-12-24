"""An answer and each correction of it keep the id of the run that made them, so the desk and Future AGI's dashboard speak of the same one."""
import time

from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from test_facts import FREE, Marks, pages, script  # noqa: F401  (the page and the stand-in for the page agent)

from putright import tracing, web
from putright.libraries import LIBRARIES
from putright.version import rules


def test_an_answer_and_its_correction_name_their_runs(monkeypatch, tmp_path, pages):  # noqa: F811
    recorder = TracerProvider()
    recorder.add_span_processor(tracing.Stamped())
    recorder.add_span_processor(SimpleSpanProcessor(tracing.FileExporter(tmp_path / "traces.jsonl")))
    monkeypatch.setattr(tracing.trace, "get_tracer", recorder.get_tracer)
    about = LIBRARIES["docker-hub"]
    monkeypatch.setitem(LIBRARIES, "docker-hub", type(about)(**{**about.__dict__, "pages": pages[0].folder, "releases": {"2025.5.1": "2025-05-01", "2025.6.1": "2025-06-01"}}))
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), ("stated", {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "It was 40 pulls per hour."}),
           marks=Marks(supported=True, answers_it=True))  # fmt: skip
    with TestClient(web.create(tmp_path / "ledger.db", library="docker-hub", traces=tmp_path / "traces.jsonl", begin="2025.5.1"), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key

        def until(ready):
            for _ in range(600):
                if found := ready():
                    return found
                time.sleep(0.05)
            raise AssertionError("it never came")

        client.post("/api/ask", json={"question": "How many pulls does the Free plan allow?"}).raise_for_status()
        answer = until(lambda: client.get("/api/me").json()["answers"])[0]["id"]
        client.post("/api/release", json={"version": "2025.6.1"}).raise_for_status()
        until(lambda: client.get("/api/desk").json()["repairs"])
        kept = client.get(f"/api/answer/{answer}").json()
        shown = client.get(f"/api/trace/{answer}").json()
        runs = {r["steps"][0]["name"]: r["id"] for r in shown}
        assert all(r["made_by"]["rules"] == rules() for r in shown), "and the version of the rules"
        assert kept["check_data"]["trace"] == runs["answer one question"] and kept["repairs"][0]["proof"]["trace"] == runs["put right one answer"]
        assert len(set(runs.values())) == len(runs) and all(len(i) == 32 for i in runs.values())


def test_without_a_recorder_there_is_no_id():
    """The recorded demo and the tests write no trace. An id that leads nowhere would be worse than none."""
    with tracing.span("a step", "CHAIN") as s:
        assert s.trace == tracing.current().trace == ""
