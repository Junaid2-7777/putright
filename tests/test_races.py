"""Things that happen at the same time, or are cut short. Every test here was a real fault, found in a bug hunt."""
import asyncio
import hashlib
import threading
import time

import pytest
from fastapi.testclient import TestClient

from putright import web
from putright.lab import Lab
from putright.libraries import Library
from putright.proof import Proof
from putright.repair import Answered, Outcome


class Ready:
    """A lab that says yes to everything."""

    def __init__(self, version):
        self.version = version

    def ready(self):
        return self


def wait(check, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if found := check():
            return found
        time.sleep(0.02)
    raise AssertionError("it never happened")


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")


def client(path, **more):
    app = web.create(path, history=False, library="llama-index")
    return TestClient(app, client=("127.0.0.1", 5000), headers={"x-desk-key": app.state.desk_key}, **more)


def visitor(c):
    c.get("/api/me")
    return "visitor-" + hashlib.sha256(c.cookies["putright"].encode()).hexdigest()[:24]


def stored(store, id="mine", person="visitor-x", source="live", **more):
    store.add_answer(id=id, source=source, person=person, question="How?", body="```python\nold\n```", answered="2026-12-20", release="0.12.52", check_kind="proof",
                     check={"code": "old", "setup": "", "check": ""}, thread_open=True, **more)  # fmt: skip


def a_repair(store, answer, release="0.13.0", method="agent", action="tell", status="repaired"):
    return store.write("insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values(?,'0.12.52',?,?,?,'x','x','','{}','[]',?,'','2026')", answer, release, method, status, action)


def test_the_first_question_on_a_fresh_clone_builds_the_lab(quiet, monkeypatch, tmp_path):
    built = []

    async def answer(question, lab, watch=None, **_):
        assert built == [lab.version]
        return Outcome("answered", Answered(code="old", check="assert 1", explanation="Use it.", evidence=[]), Proof("ran", lab.version, 1, 0, []), [], 1.0, 5)

    monkeypatch.setattr(web, "answer", answer)
    monkeypatch.setattr(Lab, "ready", lambda self: built.append(self.version) or self)
    with client(tmp_path / "x.db") as c:
        c.post("/api/ask", json={"question": "How do I index my files?"}).raise_for_status()
        wait(lambda: c.get("/api/me").json()["answers"])


def test_an_answer_that_arrives_during_a_release_is_tested_on_it(quiet, monkeypatch, tmp_path):
    asked_on, go = [], threading.Event()

    async def answer(question, lab, watch=None, **_):
        asked_on.append(lab.version)
        await asyncio.to_thread(go.wait, 5)
        return Outcome("answered", Answered(code="old", check="assert 1", explanation="Use it.", evidence=[]), Proof("ran", lab.version, 1, 0, []), [], 1.0, 5)

    monkeypatch.setattr(web, "answer", answer)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    monkeypatch.setattr(web, "retest", lambda store, release, watch: [store.write("insert into results(answer,release,verdict,detail,at) values(?,?,'fine','{}','')", a["id"], release.after.version) for a in store.rows("select id from answers")])
    with client(tmp_path / "x.db") as c:
        c.post("/api/ask", json={"question": "How do I index my files?"}).raise_for_status()
        wait(lambda: asked_on)
        c.post("/api/release", json={"version": "0.13.0"}).raise_for_status()
        wait(lambda: c.get("/api/desk").json()["release"] == "0.13.0" and not c.get("/api/desk").json()["work"]["running"])
        go.set()
        mine = wait(lambda: c.get("/api/me").json()["answers"])[0]
        store = c.app.state.store
        time.sleep(0.3)
        assert store.get("release") == "0.13.0"
        assert mine["release"] == "0.13.0" or store.rows("select release from results where answer=? and release='0.13.0'", mine["id"])


def test_a_report_survives_a_release(quiet, monkeypatch, tmp_path):
    handled, go = [], threading.Event()

    class Slow(Ready):
        def ready(self):
            go.wait(5)
            return self

    async def reported(store, row, note, release, watch=None):
        handled.append(row["id"])

    monkeypatch.setattr(web, "reported", reported)
    monkeypatch.setattr(web, "retest", lambda *_: None)
    monkeypatch.setattr(Library, "lab", lambda self, version: Slow(version))
    with client(tmp_path / "x.db") as c:
        who = visitor(c)
        stored(c.app.state.store, person=who)
        c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"}).raise_for_status()
        c.post("/api/release", json={"version": "0.13.0"})  # may be refused with "wait", but the report must not be lost
        go.set()
        wait(lambda: handled or [e for e in c.app.state.store.rows("select text from events where kind='error'")])
        assert handled, c.app.state.store.rows("select text from events where kind='error'")


@pytest.mark.parametrize("button", ["quiet", "one"])
def test_a_repair_that_was_sent_back_cannot_be_approved_meanwhile(quiet, monkeypatch, tmp_path, button):
    go = threading.Event()

    async def mend(*_, **__):
        await asyncio.to_thread(go.wait, 5)

    monkeypatch.setattr(web, "mend", mend)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, source="history")
        store.write("insert into results(answer,release,verdict,detail,at) values('mine','0.13.0','broken','{\"gone\": []}','')")
        r = a_repair(store, "mine", method="lookup", action="correct quietly")
        c.post(f"/api/again/{r}", json={"note": "This drops the query step."}).raise_for_status()
        c.post("/api/approve-quiet") if button == "quiet" else c.post(f"/api/approve/{r}", json={"message": None})
        now = store.one("select approval from repairs")["approval"]
        go.set()
    assert now == "waiting", "approved while the agent was still working on the operator's objection"


def test_a_repair_that_was_sent_back_is_picked_up_after_a_restart(quiet, monkeypatch, tmp_path):
    did = []

    async def mend(*_, note="", **__):
        did.append(note)
        await asyncio.sleep(0 if len(did) > 1 else 30)

    monkeypatch.setattr(web, "mend", mend)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, status="broken")
        store.put("release", "0.13.0")
        store.write("insert into results(answer,release,verdict,detail,at) values('mine','0.13.0','broken','{\"gone\": []}','')")
        c.post(f"/api/again/{a_repair(store, 'mine')}", json={"note": "Run the agent."}).raise_for_status()
        wait(lambda: did)
    with client(tmp_path / "x.db"):
        time.sleep(0.5)
    assert did == ["Run the agent."] * 2


def test_the_desk_can_be_read_during_a_retest(quiet, monkeypatch, tmp_path):
    """retest() fills work["checked"] from another thread while /api/desk turns it into JSON."""
    def retest(store, release, watch):
        for a in store.rows("select id from answers"):
            store.write("insert into results(answer,release,verdict,detail,at) values(?,?,'fine','{}','')", a["id"], release.after.version)
            watch(a, "fine")

    monkeypatch.setattr(web, "retest", retest)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    codes = []
    with client(tmp_path / "x.db", raise_server_exceptions=False) as c:
        for i in range(900):
            stored(c.app.state.store, id=f"a{i}", source="history")
        c.post("/api/release", json={"version": "0.13.0"}).raise_for_status()
        while True:
            r = c.get("/api/desk")
            codes.append(r.status_code)
            if r.status_code == 200 and not r.json()["work"]["running"]:
                break
    assert set(codes) == {200}


def test_a_person_is_not_told_we_are_working_on_something_that_was_declined(quiet, tmp_path):
    with client(tmp_path / "x.db") as c:
        who = visitor(c)
        stored(c.app.state.store, person=who)
        r = a_repair(c.app.state.store, "mine")
        c.post(f"/api/decline/{r}")
        found = c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"})
    assert "already have your report" not in found.text, "the person never reported anything, and nobody is working on it"


def test_a_restart_never_compares_a_release_with_itself(quiet, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(web, "retest", lambda store, release, watch: seen.append((release.before.version, release.after.version)))
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        c.app.state.store.put("release", "0.13.0")  # run_release wrote this ...
        c.app.state.store.put("retesting", "0.13.0")  # ... and stopped before clearing this
    with client(tmp_path / "x.db") as c:
        wait(lambda: not c.get("/api/desk").json()["work"]["running"])
    assert ("0.13.0", "0.13.0") not in seen, "every broken answer becomes 'already broken' and none is repaired"


@pytest.mark.parametrize("when", ["during", "after"])
def test_a_visitor_is_not_told_they_reported_something(quiet, monkeypatch, tmp_path, when):
    """me() takes "is in work['steps']" for "was reported". Every live answer that a release broke is in there, and stays there."""
    started, go = threading.Event(), threading.Event()

    def retest(store, release, watch):
        store.write("update answers set status='broken'")
        store.write("insert into results(answer,release,verdict,detail,at) values('mine',?,'broken','{\"gone\": []}','')", release.after.version)

    async def mend(store, row, detail, release, known=None, watch=None):
        started.set()
        await asyncio.to_thread(go.wait, 5)
        a_repair(store, row["id"], status="needs a person", action="needs a person")

    monkeypatch.setattr(web, "retest", retest)
    monkeypatch.setattr(web, "mend", mend)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        who = visitor(c)
        stored(c.app.state.store, person=who)
        c.post("/api/release", json={"version": "0.13.0"}).raise_for_status()
        wait(started.is_set)
        if when == "after":
            go.set()
            wait(lambda: not c.get("/api/desk").json()["work"]["running"])
        said = c.get("/api/me").json()["answers"][0]["reported"]
        go.set()
    assert not said, 'the page says: "You said this did not work. We are re-testing it, and a person will look at the result."'


def test_a_report_and_a_release_do_not_repair_the_same_answer_twice(quiet, monkeypatch, tmp_path):
    working, go = [], threading.Event()

    def broke(store, release):
        store.write("update answers set status='broken'")
        store.write("insert into results(answer,release,verdict,detail,at) values('mine',?,'broken','{\"gone\": []}','')", release.after.version)

    async def mend(store, row, detail, release, known=None, watch=None):
        working.append(("release", row["id"], release.after.version))
        await asyncio.to_thread(go.wait, 5)

    async def reported(store, row, note, release, watch=None):
        broke(store, release)
        working.append(("report", row["id"], release.after.version))
        await asyncio.to_thread(go.wait, 5)

    monkeypatch.setattr(web, "retest", lambda store, release, watch: broke(store, release))
    monkeypatch.setattr(web, "mend", mend)
    monkeypatch.setattr(web, "reported", reported)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        who = visitor(c)
        stored(c.app.state.store, person=who)
        c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"}).raise_for_status()
        wait(lambda: working)
        c.post("/api/release", json={"version": "0.13.0"})
        time.sleep(0.5)
        go.set()
    assert len(working) == 1, working
