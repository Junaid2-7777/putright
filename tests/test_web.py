"""The web app with a pretend agent: no Docker, no network, no model."""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from putright import questions, shared, web, work
from putright.lab import Lab
from putright.libraries import Library
from putright.proof import Proof
from putright.repair import Answered, CannotAnswer, Outcome
from putright.review import Review
from putright.waterfall import waterfall


@pytest.fixture
def app(monkeypatch, tmp_path):
    async def answer(question, lab, watch=None, known=(), released=""):
        if "weather" in question:
            return Outcome("not answered", CannotAnswer(off_topic=True, reason="placeholder"), None, [], 1.0, 5)
        found = Answered(code="from langchain import x\ny = x()", check="assert y", explanation="Use x.", evidence=[])
        return Outcome("answered", found, Proof("ran", lab.version, 1, 0, []), [], 1.0, 5)

    monkeypatch.setattr(questions, "answer", answer)
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(Lab, "ready", lambda self: self)
    with TestClient(web.create(tmp_path / "ledger.db", history=False, library="langchain"), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        yield client


def ask(client, question="How do I use x?"):
    client.post("/api/ask", json={"question": question}).raise_for_status()
    for _ in range(50):
        me = client.get("/api/me").json()
        if me["answers"] or any(j["state"] == "failed" for j in me["waiting"]):
            return me
        time.sleep(0.02)
    raise AssertionError("no answer came")


def test_a_question_gets_a_proven_answer_and_only_its_owner_sees_it(app):
    me = ask(app)
    assert me["library"] == "LangChain" and me["release"] == "0.3.27" and "Use x." in me["answers"][0]["body"]
    app.cookies.clear()
    assert app.get("/api/me").json()["answers"] == []


def test_an_unproven_answer_is_never_shown(app):
    me = ask(app, "What is the weather today?")
    assert me["answers"] == [] and me["waiting"][0]["reason"] == "I only answer questions about using LangChain."


@pytest.mark.parametrize("verdict", ["", "improve", "send"])
def test_the_visitor_reads_what_the_second_model_left_open(app, monkeypatch, verdict):
    pretend = questions.answer

    async def answer(*given, **more):
        out = await pretend(*given, **more)
        if verdict:
            out.opinion = Review(points=[], found={}, unproven=[], verdict=verdict)
            return out
        return Outcome("not answered", CannotAnswer(off_topic=False, reason="The second model gave no reply, twice."), None, [], 1.0, 5, unchecked=True)

    monkeypatch.setattr(questions, "answer", answer)
    me, desk = ask(app), app.get("/api/desk").json()
    if verdict:
        assert (questions.NOT_ALL_OF_IT in me["answers"][0]["body"]) is (verdict == "improve") and desk["questions"] == []
        assert ("something is still missing" in desk["events"][0]["text"]) is (verdict == "improve")
    else:
        assert me["answers"] == [] and "it could not be checked" in me["waiting"][0]["reason"] and me["waiting"][0]["with_a_person"]
        assert [q["why"] for q in desk["questions"]] == ["unchecked"] and "unchecked" in work.TRY_AGAIN, "it is asked again when the second model is back"


def test_one_address_and_everyone_together_have_a_limit(app, monkeypatch):
    monkeypatch.setattr(shared, "QUESTIONS_PER_HOUR", 2)
    monkeypatch.setattr(shared, "QUESTIONS_PER_HOUR_FROM_ALL", 3)
    codes = []
    for _ in range(3):
        app.cookies.clear()  # throwing the cookie away does not help
        codes.append(app.post("/api/ask", json={"question": "a question"}).status_code)
    monkeypatch.setattr(shared, "place", lambda _: "somewhere else")
    codes += [app.post("/api/ask", json={"question": "somebody else"}).status_code for _ in range(2)]
    assert codes == [200, 200, 429, 200, 429]


def test_the_desk_always_needs_its_key(app):
    key = app.headers.pop("x-desk-key")
    assert app.get("/api/desk").status_code == 403, "not even for this computer"
    assert app.get("/api/desk", headers={"x-desk-key": "wrong"}).status_code == 403
    shut = app.get("/desk?key=wrong-ké")
    assert shut.status_code == 403 and "opens with its own link" in shut.text, "a person gets a page, not JSON"
    moved = app.get(f"/desk?key={key}", follow_redirects=False)
    assert moved.status_code == 303 and moved.headers["location"] == "/desk"  # the key leaves the address bar
    assert app.get("/api/desk").status_code == 200  # and the cookie opens the desk


def test_the_ledger_never_holds_a_visitors_cookie(app):
    ask(app)
    assert app.app.state.store.one("select person from answers")["person"] not in (app.cookies["putright"], "")
    assert app.cookies["putright"] not in str(app.get("/api/desk").json())


def test_a_huge_request_is_refused_before_it_is_read(app):
    assert app.post("/api/ask", content=b"x" * 200_000).status_code == 413
    assert "frame-ancestors 'none'" in app.get("/").headers["content-security-policy"]


def test_only_a_later_release_can_be_loaded(app):
    assert app.post("/api/release", json={"version": "0.3.27"}).status_code == 400


def test_a_break_reported_on_a_release_not_loaded_yet_is_listed_once(app):
    mine = ask(app)["answers"][0]["id"]
    app.app.state.store.write("update answers set status='broken' where id=?", mine)
    assert [p["id"] for p in app.get("/api/desk").json()["pending"]] == [mine]
    app.app.state.store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values(?,'0.3.27','1.0.0','agent','repaired','x','m','','{}','[]','tell','','2026')", mine)
    desk = app.get("/api/desk").json()
    assert desk["pending"] == [] and [r["answer"] for r in desk["repairs"]] == [mine]


@pytest.mark.parametrize(("tested_on", "retesting", "expected"), [
    ("1.0.0", "", ("mend", "0.3.27", "1.0.0")),  # stopped during the repairs
    ("0.3.27", "1.0.0", ("retest", "0.3.27", "1.0.0")),  # stopped during the re-test
])  # fmt: skip
def test_a_restart_carries_on_where_it_stopped(app, monkeypatch, tmp_path, tested_on, retesting, expected):
    store, mine, did = app.app.state.store, ask(app)["answers"][0]["id"], []
    store.write("update answers set status='broken' where id=?", mine)
    store.write("insert into results(answer,release,verdict,detail,at) values(?,?,'broken','{\"gone\": []}','2026')", mine, tested_on)
    store.put("retesting", retesting)
    if not retesting:
        store.put("release", "1.0.0")

    class Ready:
        def __init__(self, version):
            self.version = version

        def ready(self):
            return self

    async def mend(store, row, detail, release, known, watch=None, note=""):
        did.append(("mend", release.before.version, release.after.version))

    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    monkeypatch.setattr(work, "mend", mend)
    monkeypatch.setattr(work, "retest", lambda store, release, watch: did.append(("retest", release.before.version, release.after.version)))
    with TestClient(web.create(tmp_path / "ledger.db", history=False, library="langchain"), client=("127.0.0.1", 5000)) as again:
        again.headers["x-desk-key"] = again.app.state.desk_key
        for _ in range(100):
            if did and not again.get("/api/desk").json()["work"]["running"]:
                break
            time.sleep(0.02)
    assert did == [expected]


def test_only_a_waiting_repair_can_be_sent_back(app):
    mine = ask(app)["answers"][0]["id"]
    repair = app.app.state.store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,approval,at) values(?,'0.3.27','1.0.0','agent','repaired','x','m','','{}','[]','tell','','approved','2026')", mine)
    assert app.post(f"/api/again/{repair}", json={"note": "Run the agent."}).status_code == 409
    assert app.post("/api/again/999", json={"note": "Run the agent."}).status_code == 409
    assert app.post(f"/api/again/{repair}", json={"note": ""}).status_code == 422


def test_pages_are_never_reused_without_asking(app):
    assert {app.get(path).headers["cache-control"] for path in ("/", "/desk", "/record", "/connect", "/pages/common.js")} == {"no-cache"}


def test_a_ledger_belongs_to_one_library(tmp_path):
    web.create(tmp_path / "ledger.db", history=False, library="langchain")
    with pytest.raises(SystemExit, match="holds langchain answers"):
        web.create(tmp_path / "ledger.db", history=False, library="llama-index")


def test_every_operator_address_needs_the_key(app):
    """Read from the program itself, so that a new address cannot be forgotten here."""
    mine = {"/", "/desk", "/record", "/connect", "/try", "/pages/checks/{name}", "/health", "/api/record", "/api/me", "/api/ask", "/api/job/{job_id}", "/api/stay/{answer_id}", "/api/failed/{answer_id}", "/api/object/{repair_id}"}
    app.headers.pop("x-desk-key")
    others = [r for r in app.app.routes if hasattr(r, "methods") and r.path not in mine]
    assert len(others) > 8
    for route in others:
        path = re.sub(r"\{\w+\}", "1", route.path)
        for method in route.methods - {"HEAD"}:
            assert app.request(method, path, json={}).status_code == 403, f"{method} {path}"


def test_the_trace_of_an_answer(app, tmp_path):
    def line(name, kind, span, parent, start, end, **more):
        return json.dumps({"name": name, "context": {"trace_id": "0xa1", "span_id": span}, "parent_id": parent, "start_time": f"2026-12-23T01:00:0{start}Z", "end_time": f"2026-12-23T01:00:0{end}Z",
                           "status": {"status_code": "OK"}, "attributes": {"gen_ai.span.kind": kind} | more.pop("attributes", {}), "events": more.pop("events", [])})  # fmt: skip

    score = {"name": "gen_ai.evaluation.result", "attributes": {"gen_ai.evaluation.name": "repair_proof", "gen_ai.evaluation.score.label": "pass", "gen_ai.evaluation.explanation": "It ran."}}
    file = tmp_path / "t.jsonl"
    file.write_text("\n".join([
        line("ChatCompletion", "LLM", "0x2", "0x1", "1", "3", attributes={"gen_ai.request.model": "m", "gen_ai.usage.input_tokens": 10, "gen_ai.usage.output_tokens": 5, "output.value": "hello"}),
        line("put right one answer", "AGENT", "0x1", None, "0", "4", attributes={"session.id": "ans-1"}, events=[score]),
        line("put right one answer", "AGENT", "0x3", None, "0", "4", attributes={"session.id": "ans-2"}).replace("0xa1", "0xb2"),
    ]) + "\n", encoding="utf-8")  # fmt: skip
    (run,) = waterfall("ans-1", file)
    assert (run["seconds"], run["model_calls"], run["tokens"]) == (4.0, 1, 15)
    assert [(s["name"], s["depth"], s["at"], s["seconds"]) for s in run["steps"]] == [("put right one answer", 0, 0.0, 4.0), ("Model call", 1, 1.0, 2.0)]
    assert run["steps"][0]["scores"] == [{"name": "repair_proof", "passed": True, "why": "It ran."}]
    assert waterfall('"', file) == waterfall("ans-9", file) == waterfall("ans-1", tmp_path / "none.jsonl") == []


def test_a_bot_hands_over_its_answers(app, monkeypatch):
    """A library: only answers whose code imports it can be broken by a release. The next release then tests them like any other."""
    monkeypatch.setattr(Lab, "probe", lambda self, pairs: {p: "missing" if self.version == "1.0.0" and p[1] == "LLMChain" else "ok" for p in pairs})
    monkeypatch.setattr(work, "look_up_moves", lambda *_: {})
    monkeypatch.setattr("putright.engine.hold_calls", lambda *_: {})  # this one asks the real library, which needs Docker

    async def no_repair(*_, **__):
        return None

    monkeypatch.setattr(work, "mend", no_repair)
    code = "```python\nfrom langchain.chains import LLMChain\nLLMChain()\n```"
    app.headers["x-bot-key"] = app.app.state.bot_key
    given = [{"question": "How do I chain?", "answer": code, "person": "u-1", "date": "2025-08-01"}, {"question": "Who made it?", "answer": "A company did.", "person": "u-2"}]
    assert app.post("/api/answers", json=given).json() == {"taken": 1, "known": 0, "without_code": 1, "updated": 0}
    assert app.post("/api/answers", json=given[:1]).json() == {"taken": 0, "known": 1, "without_code": 0, "updated": 0}
    assert app.post("/api/answers", json=[]).status_code == 400

    def cell():
        for _ in range(600):  # a busy computer takes its time
            desk = app.get("/api/desk").json()
            if not desk["work"]["running"]:
                return desk["cells"][0]["status"]
            time.sleep(0.05)

    assert cell() == "fine"
    app.post("/api/release", json={"version": "1.0.0"}).raise_for_status()
    assert cell() == "broken" and app.get("/api/corrections").json() == []
    app.post("/api/answers", json=[given[0] | {"person": "u-3"}, given[0] | {"person": "u-4", "date": "2026-01-01"}]).raise_for_status()
    cell()
    said = {a["person"]: a["status"] for a in app.app.state.store.rows("select person, status from answers")}
    assert said == {"u-1": "broken", "u-3": "broken", "u-4": "already broken"}, "one worked on the release of its day, the other never did"


def test_the_bots_key_opens_nothing_else(app):
    del app.headers["x-desk-key"]
    app.headers["x-bot-key"] = app.app.state.bot_key
    assert app.get("/api/corrections").status_code == 200
    for method, path in (("GET", "/api/desk"), ("POST", "/api/approve/1"), ("GET", "/api/outbox.csv"), ("POST", "/api/release")):
        assert app.request(method, path, json={}, headers={"x-desk-key": app.app.state.bot_key}).status_code == 403


def test_an_open_desk_can_be_looked_at_and_nothing_else(monkeypatch, tmp_path):
    """For a public demonstration. Reading needs no key; every address that changes something still does."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    with TestClient(web.create(tmp_path / "ledger.db", history=False, library="langchain", open_desk=True), client=("127.0.0.1", 5000)) as client:
        assert client.get("/desk").status_code == 200 and client.get("/api/desk").json()["looking_only"] is True
        assert client.get("/desk?key=wrong", follow_redirects=False).status_code == 200, "a wrong key is not stored"
        paths = [(m, r.path.replace("{repair_id}", "1")) for r in client.app.routes for m in getattr(r, "methods", None) or () if m == "POST" and r.path not in ("/api/ask", "/api/stay/{answer_id}", "/api/failed/{answer_id}", "/api/object/{repair_id}")]
        assert len(paths) >= 7
        for method, path in [*paths, ("GET", "/api/outbox.csv"), ("GET", "/api/corrections")]:
            assert client.request(method, path, json={}).status_code == 403, path
        assert client.get("/api/desk", headers={"x-desk-key": client.app.state.desk_key}).json()["looking_only"] is False


def test_the_recorded_run_opens_without_a_key(monkeypatch, tmp_path):
    """What `putright demo` shows a stranger: every correction names its page, and nothing private went along."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    data = web.Path(web.__file__).parents[2] / "data"
    shutil.copyfile(data / "demo.db", tmp_path / "demo.db")
    ledger = web.Store(tmp_path / "demo.db")
    assert not ledger.rows("select 1 from settings where key like '%key'") and ledger.get("library") == "demo"
    for row in ledger.rows("select message, status from repairs where message<>''"):
        assert "\n> ," not in row["message"] and "\n> :" not in row["message"], row["message"]
    assert not re.search(r"(?i)\b[a-z]:\\\\|/users/|@[a-z]+\.(com|dev)", (data / "demo-traces.jsonl").read_text(encoding="utf-8"))
    with TestClient(web.create(tmp_path / "demo.db", library="demo", traces=data / "demo-traces.jsonl", recorded=True), client=("127.0.0.1", 5000)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        desk = client.get("/api/desk").json()
        assert desk["release"] == desk["releases"][-1] and len(desk["cells"]) == 24 and desk["recorded"] and not desk["live"]
        told = next(r for r in desk["repairs"] if r["action"] == "tell" and r["status"] == "repaired" and r["approval"] == "waiting")
        for path, body in {"/api/ask": {"question": "How many pulls?"}, "/api/look": {}, f"/api/again/{told['id']}": {"note": "Try again."}, "/api/carry-on": {}}.items():
            refused = client.post(path, json=body)
            assert refused.status_code == 409 and "recorded run" in refused.json()["detail"], path
        reads = lambda who: client.get("/api/me", params={"as": who}).json()  # noqa: E731
        assert reads("")["who"] == next(r["person"] for r in desk["repairs"] if r["action"] == "tell" and r["status"] == "repaired"), "the page opens as somebody who will hear about it"
        before = reads(told["person"])["answers"][0]["corrections"]
        assert len(reads("")["people"]) == 24 and told["id"] not in [c["repair"] for c in before]
        client.post(f"/api/approve/{told['id']}", json={}).raise_for_status()
        assert reads(told["person"])["who"] == told["person"] and len(reads(told["person"])["answers"][0]["corrections"]) == len(before) + 1
        assert not reads(told["person"])["answers"][0]["corrections"][-1]["by_script"], "a person approved this one"
        assert reads("")["changed"] == len({r["answer"] for r in ledger.rows("select answer from results where release=? and verdict='broken'", desk["release"])}), "the start page counts the answers whose lines are gone, and says no more than that"
        quiet = next(r for r in desk["repairs"] if r["action"] == "correct quietly" and r["approval"] == "waiting" and r["status"] == "repaired")
        client.post(f"/api/approve/{quiet['id']}", json={}).raise_for_status()
        assert "The page, as it stood on" in reads(quiet["person"])["answers"][0]["quiet"]["message"] and not any(d["repair"] == quiet["id"] for d in reads(quiet["person"])["answers"][0]["corrections"])


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("page", ["home.html", "desk.js", "ask.html", "record.html", "common.js"])
def test_the_scripts_of_the_pages_can_be_read(page, tmp_path):
    text = (Path(web.__file__).parent / "pages" / page).read_text(encoding="utf-8")
    file = tmp_path / "page.js"
    file.write_text(text if page.endswith(".js") else "\n".join(re.findall(r"(?s)<script>(.*?)</script>", text)), encoding="utf-8")
    found = subprocess.run(["node", "--check", str(file)], capture_output=True, text=True)
    assert found.returncode == 0, found.stderr[-600:]


def test_a_request_in_pieces_is_told_what_is_missing(app):
    """Some HTTP clients send JSON that way by themselves. It was refused as too large, whatever its size."""
    said = app.post("/api/ask", content=iter([b'{"question": "How many exports?"}']), headers={"content-type": "application/json"})
    assert said.status_code == 411 and "Content-Length" in said.text


@pytest.mark.parametrize("odd", ['{"question": NaN, "note": NaN, "text": NaN, "person": NaN, "version": NaN, "numbers": NaN, "repairs": NaN, "message": NaN, "accept": [NaN], "right": NaN}', '{"x": "\\ud800", "version": "\\ud800", "\\ud800": Infinity}', '[{"question": "How many?", "answer": "Ten a day.", "person": NaN}]', '["\\ud800"]', "NaN", "{"])
def test_input_that_no_reply_can_hold_is_refused_and_not_a_crash(app, odd):
    """JSON that comes in can hold NaN and half of an emoji. The reply repeated it, and broke."""
    app.app.router.lifespan_context = None
    client = TestClient(app.app, headers={"x-desk-key": app.app.state.desk_key, "x-bot-key": app.app.state.bot_key, "content-type": "application/json"}, raise_server_exceptions=False)
    paths = [r.path.replace("{repair_id}", "1") for r in app.app.routes if "POST" in (getattr(r, "methods", None) or ())]
    assert len(paths) > 15
    for path in paths:
        said = client.post(path, content=odd.encode())
        assert said.status_code < 500, (path, said.text)
    refused = client.post("/api/ask", content=odd.encode())
    assert refused.status_code == 422 and all(set(e) == {"type", "loc", "msg"} for e in refused.json()["detail"])
