"""The web app with a pretend agent: no Docker, no network, no model."""
import time

import pytest
from fastapi.testclient import TestClient

from putright import web
from putright.lab import Lab
from putright.libraries import Library
from putright.proof import Proof
from putright.repair import Answered, CannotAnswer, Outcome


@pytest.fixture
def app(monkeypatch, tmp_path):
    async def answer(question, lab, watch=None, known=(), released=""):
        if "weather" in question:
            return Outcome("not answered", CannotAnswer(off_topic=True, reason="placeholder"), None, [], 1.0, 5)
        found = Answered(code="from langchain import x\ny = x()", check="assert y", explanation="Use x.", evidence=[])
        return Outcome("answered", found, Proof("ran", lab.version, 1, 0, []), [], 1.0, 5)

    monkeypatch.setattr(web, "answer", answer)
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


def test_one_address_and_everyone_together_have_a_limit(app, monkeypatch):
    monkeypatch.setattr(web, "QUESTIONS_PER_HOUR", 2)
    monkeypatch.setattr(web, "QUESTIONS_PER_HOUR_FROM_ALL", 3)
    codes = []
    for _ in range(3):
        app.cookies.clear()  # throwing the cookie away does not help
        codes.append(app.post("/api/ask", json={"question": "a question"}).status_code)
    monkeypatch.setattr(web, "place", lambda _: "somewhere else")
    codes += [app.post("/api/ask", json={"question": "somebody else"}).status_code for _ in range(2)]
    assert codes == [200, 200, 429, 200, 429]


def test_the_desk_always_needs_its_key(app):
    key = app.headers.pop("x-desk-key")
    assert app.get("/api/desk").status_code == 403, "not even for this computer"
    assert app.get("/api/desk", headers={"x-desk-key": "wrong"}).status_code == 403
    assert app.get("/desk?key=wrong-ké").status_code == 403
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


def test_a_new_release_waits_for_open_decisions(app):
    mine = ask(app)["answers"][0]["id"]
    app.app.state.store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values(?,'0','0.3.27','agent','repaired','x','m','','{}','[]','tell','','2026')", mine)
    found = app.post("/api/release", json={"version": "1.0.0"})
    assert found.status_code == 409 and "wait for your decision" in found.json()["detail"]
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

    async def mend(store, row, detail, release, known, watch=None):
        did.append(("mend", release.before.version, release.after.version))

    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    monkeypatch.setattr(web, "mend", mend)
    monkeypatch.setattr(web, "retest", lambda store, release, watch: did.append(("retest", release.before.version, release.after.version)))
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
    assert {app.get(path).headers["cache-control"] for path in ("/", "/desk", "/record", "/pages/common.js")} == {"no-cache"}


def test_a_ledger_belongs_to_one_library(tmp_path):
    web.create(tmp_path / "ledger.db", history=False, library="langchain")
    with pytest.raises(SystemExit, match="holds langchain answers"):
        web.create(tmp_path / "ledger.db", history=False, library="llama-index")
