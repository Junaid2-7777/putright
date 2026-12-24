"""Things that happen at the same time, or are cut short. Every test here was a real fault, found in a bug hunt."""
import asyncio
import hashlib
import threading
import time

import pytest
from fastapi.testclient import TestClient

from putright import questions, web, work
from putright.lab import Lab
from putright.libraries import Library
from putright.proof import Proof
from putright.repair import Answered, Outcome
from putright.store import STAYS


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

    monkeypatch.setattr(questions, "answer", answer)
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

    monkeypatch.setattr(questions, "answer", answer)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    monkeypatch.setattr(work, "retest", lambda store, release, watch: [store.write("insert into results(answer,release,verdict,detail,at) values(?,?,'fine','{}','')", a["id"], release.after.version) for a in store.rows("select id from answers")])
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

    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(work, "retest", lambda *_: None)
    monkeypatch.setattr(Library, "lab", lambda self, version: Slow(version))
    with client(tmp_path / "x.db") as c:
        who = visitor(c)
        stored(c.app.state.store, person=who)
        c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"}).raise_for_status()
        c.post("/api/release", json={"version": "0.13.0"}).raise_for_status()  # it begins once the report is done
        go.set()
        wait(lambda: handled or [e for e in c.app.state.store.rows("select text from events where kind='error'")])
        assert handled, c.app.state.store.rows("select text from events where kind='error'")


@pytest.mark.parametrize("button", ["quiet", "one"])
def test_a_repair_that_was_sent_back_cannot_be_approved_meanwhile(quiet, monkeypatch, tmp_path, button):
    go = threading.Event()

    async def mend(*_, **__):
        await asyncio.to_thread(go.wait, 5)

    monkeypatch.setattr(work, "mend", mend)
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

    monkeypatch.setattr(work, "mend", mend)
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

    monkeypatch.setattr(work, "retest", retest)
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
    monkeypatch.setattr(work, "retest", lambda store, release, watch: seen.append((release.before.version, release.after.version)))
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

    async def mend(store, row, detail, release, known=None, watch=None, note=""):
        started.set()
        await asyncio.to_thread(go.wait, 5)
        a_repair(store, row["id"], status="needs a person", action="needs a person")

    monkeypatch.setattr(work, "retest", retest)
    monkeypatch.setattr(work, "mend", mend)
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

    async def mend(store, row, detail, release, known=None, watch=None, note=""):
        working.append(("release", row["id"], release.after.version))
        await asyncio.to_thread(go.wait, 5)

    async def reported(store, row, note, release, watch=None):
        broke(store, release)
        working.append(("report", row["id"], release.after.version))
        await asyncio.to_thread(go.wait, 5)

    monkeypatch.setattr(work, "retest", lambda store, release, watch: broke(store, release))
    monkeypatch.setattr(work, "mend", mend)
    monkeypatch.setattr(work, "reported", reported)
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


def broken_on(store, answer, release, verdict="broken"):
    store.write("insert into results(answer,release,verdict,detail,at) values(?,?,?,'{\"gone\": []}','')", answer, release, verdict)


@pytest.mark.parametrize("version", ["0.12.52", "0.13.0", "0.14.26"])
def test_one_answer_has_one_decision_waiting_at_most(quiet, monkeypatch, tmp_path, version):
    """A visitor's report must never hide the correction an operator is about to approve."""
    async def reported(*_, **__):
        raise AssertionError("a second agent was started")

    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store, who = c.app.state.store, visitor(c)
        stored(store, person=who, status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        a_repair(store, "mine")
        refused = c.post("/api/failed/mine", json={"note": "it broke", "version": version})
        assert refused.status_code == 409 and refused.json()["detail"] == "This answer is already waiting for a person's decision."
        assert not store.rows("select 1 from settings where key like 'report %'")


def test_two_reports_in_a_row_start_one_agent(quiet, monkeypatch, tmp_path):
    async def reported(store, row, note, release, watch=None):
        broken_on(store, row["id"], release.after.version)
        store.write("update answers set status='broken' where id=?", row["id"])
        a_repair(store, row["id"], release.after.version)

    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c))
        c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"}).raise_for_status()
        wait(lambda: store.one("select 1 from repairs") and not store.one("select 1 from settings where key='report mine' and value!=''"))
        assert c.post("/api/failed/mine", json={"note": "here too", "version": "0.14.26"}).status_code == 409
        assert store.one("select count(*) as n from repairs")["n"] == 1


def test_no_second_agent_on_an_answer_while_everything_is_tested_again(quiet, monkeypatch, tmp_path):
    go = threading.Event()
    monkeypatch.setattr(work, "retest", lambda *_: go.wait(5))
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c))
        stored(store, id="open", person="visitor-y")
        waits = a_repair(store, "open", release="0.12.52", method="none", status="needs a person", action="needs a person")
        c.post("/api/release", json={"version": "0.13.0"}).raise_for_status()
        codes = [c.post("/api/failed/mine", json={"note": "it broke", "version": "0.14.26"}), c.post(f"/api/again/{waits}", json={"note": "Try once more."})]
        go.set()
        assert [r.status_code for r in codes] == [409, 409] and "tested on a newer version" in codes[0].json()["detail"] and "tested on a newer version" in codes[1].json()["detail"]
        wait(lambda: not c.get("/api/desk").json()["work"]["running"])


def test_a_ledger_with_two_waiting_decisions_can_be_freed(quiet, monkeypatch, tmp_path):
    """Written by an older version of this program. The desk keeps showing the repair that can be decided."""
    monkeypatch.setattr(work, "retest", lambda *_: None)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        first, second = a_repair(store, "mine"), a_repair(store, "mine", release="0.14.26")
        for r in (second, first):
            shown = [x["id"] for x in c.get("/api/desk").json()["repairs"] if x["approval"] == "waiting"]
            assert r in shown
            c.post(f"/api/decline/{r}").raise_for_status()
        c.post("/api/release", json={"version": "0.14.26"}).raise_for_status()


def test_a_repair_for_an_older_release_is_not_started_again_on_every_restart(quiet, monkeypatch, tmp_path):
    started = []

    async def mend(*_, **__):
        started.append(1)

    async def reported(*_, **__):
        started.append(1)

    monkeypatch.setattr(work, "mend", mend)
    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, status="broken")
        store.put("release", "0.14.26")
        broken_on(store, "mine", "0.13.0")
        a_repair(store, "mine", release="0.13.0")
        assert c.get("/api/desk").json()["pending"] == []
    with client(tmp_path / "x.db"):
        time.sleep(0.5)
    assert not started


def test_a_report_is_taken_up_again_after_a_restart(quiet, monkeypatch, tmp_path):
    notes = []

    async def reported(store, row, note, release, watch=None):
        notes.append((note, release.after.version))
        await asyncio.sleep(0 if len(notes) > 1 else 30)

    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        stored(c.app.state.store, person=visitor(c))
        c.post("/api/failed/mine", json={"note": "it broke", "version": "0.13.0"}).raise_for_status()
        wait(lambda: notes)
    for _ in range(2):  # and only once
        with client(tmp_path / "x.db"):
            time.sleep(0.4)
    assert notes == [("it broke", "0.13.0")] * 2


def test_who_stays_on_the_old_release_is_not_counted_as_told(quiet, monkeypatch, tmp_path):
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c), status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        r = a_repair(store, "mine")
        action = lambda: next(x["action"] for x in c.get("/api/desk").json()["repairs"] if x["id"] == r)  # noqa: E731
        c.post("/api/stay/mine")
        assert action() == "correct quietly"
        c.post("/api/stay/mine")
        assert action() == "tell", "the box is a toggle"
        c.post("/api/stay/mine")
        c.post(f"/api/approve/{r}", json={}).raise_for_status()
        shown = c.get("/api/desk").json()["repairs"][0]
        assert shown["action"] == "correct quietly" and not shown["sent"] and "stay on the old release" in shown["action_reason"]


@pytest.mark.parametrize("ticked", ["before", "during"])
@pytest.mark.parametrize("why", ["release", "report", "sent back"])
def test_who_ticks_the_box_while_the_agent_works_is_not_counted_as_told(quiet, monkeypatch, tmp_path, ticked, why):
    """The repair is written from what was known when the agent began. The desk must not say that this person will be told, nor the other way round."""
    started, go = threading.Event(), threading.Event()

    async def mend(store, row, *_, **__):
        started.set()
        await asyncio.to_thread(go.wait, 5)
        store.write("delete from repairs")
        r = a_repair(store, row["id"], action="correct quietly" if row["stays_on_old"] else "tell")
        if row["stays_on_old"]:
            store.write("update repairs set action_reason=? where id=?", STAYS, r)

    monkeypatch.setattr(work, "mend", mend)
    monkeypatch.setattr(work, "reported", mend)
    monkeypatch.setattr(work, "retest", lambda store, release, watch: (store.write("update answers set status='broken'"), broken_on(store, "mine", release.after.version)))
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c))
        if ticked == "before":
            c.post("/api/stay/mine")
        if why == "sent back":
            store.put("release", "0.13.0")
            broken_on(store, "mine", "0.13.0")
            c.post(f"/api/again/{a_repair(store, 'mine')}", json={"note": "Try once more."}).raise_for_status()
        else:
            c.post("/api/release" if why == "release" else "/api/failed/mine", json={"version": "0.13.0", "note": "it broke"}).raise_for_status()
        wait(started.is_set)
        c.post("/api/stay/mine")  # ticked, or no longer
        go.set()
        doing = lambda: c.get("/api/desk").json()["work"]  # noqa: E731
        wait(lambda: not doing()["running"] and not doing()["again"] and not c.get("/api/me").json()["answers"][0]["testing"])
        assert store.one("select action from repairs")["action"] == ("correct quietly" if ticked == "during" else "tell")


def test_a_report_on_a_release_older_than_the_correction_is_refused(quiet, monkeypatch, tmp_path):
    """The check of the first answer is gone, so nothing could be tested, and no repair of it could be approved."""
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c), status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        c.post("/api/stay/mine")
        c.post(f"/api/approve/{a_repair(store, 'mine')}", json={}).raise_for_status()
        refused = c.post("/api/failed/mine", json={"note": "it broke", "version": "0.12.52"})
        assert refused.status_code == 400 and refused.json()["detail"] == "The answer we keep now is for 0.13.0, so a report cannot be tested on anything older."


@pytest.mark.parametrize("beside", ["a decision", "a report"])
def test_the_agent_is_not_sent_to_an_answer_that_is_taken(quiet, monkeypatch, tmp_path, beside):
    """A request by hand: the desk offers no such button."""
    go = threading.Event()

    async def reported(*_, **__):
        await asyncio.to_thread(go.wait, 5)

    async def mend(*_, **__):
        raise AssertionError("a second agent was started")

    monkeypatch.setattr(work, "reported", reported)
    monkeypatch.setattr(work, "mend", mend)
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c))
        store.put("release", "0.14.26")
        broken_on(store, "mine", "0.14.26", "fine")
        waits = a_repair(store, "mine", release="0.13.0", status="needs a person", action="needs a person")
        if beside == "a decision":
            a_repair(store, "mine", release="0.14.26")
        else:
            c.post("/api/failed/mine", json={"note": "it broke", "version": "0.14.26"}).raise_for_status()
        refused = c.post(f"/api/again/{waits}", json={"note": "Try once more."})
        go.set()
        assert refused.status_code == 409 and not store.rows("select 1 from settings where key like 'again %'")


def test_approving_all_at_once_leaves_out_what_another_approval_overtook(quiet, tmp_path):
    """Two decisions for one answer, from a ledger of an older version of this program."""
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, source="history", status="broken")
        stored(store, id="other", source="history", status="broken")
        for answer, release in (("mine", "0.13.0"), ("mine", "0.12.52"), ("other", "0.13.0")):
            a_repair(store, answer, release=release, method="lookup", action="correct quietly")
        assert c.post("/api/approve-quiet").json() == {"approved": 2}
        assert store.one("select approval from repairs where after_release='0.12.52'")["approval"] == "waiting"


def test_the_words_for_someone_who_stays_are_the_same_in_both_places():
    from putright import decide

    assert STAYS in web.Path(decide.__file__).read_text(encoding="utf-8")


def test_two_desks_on_one_computer_keep_their_keys_apart(quiet, tmp_path):
    names = set()
    for n in range(2):
        app = web.create(tmp_path / f"{n}.db", history=False, library="llama-index")
        with TestClient(app, client=("127.0.0.1", 5000)) as c:
            c.get(f"/desk?key={app.state.desk_key}")
            names |= {k for k in c.cookies if k.startswith("desk-")}
    assert len(names) == 2
