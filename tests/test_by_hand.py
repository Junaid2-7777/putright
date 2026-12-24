"""What a person settles by hand: until when it holds, and what happens when the pages change at the same moment. No model and no network."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from putright import engine, facts, tie, web
from putright.libraries import LIBRARIES, from_pages
from putright.pages import _read

ANSWER = (
    "On the Free plan you have 500 MB of storage and 2,000 minutes a month, and I would clean up old builds."
)
PAGES = {  # storage never changes; the minutes appear in June and are cut in September
    "2026-01-05": "# Plans\n\nThe Free plan has 500 MB of storage.\n\nAsk us for a longer trial of any plan.\n",
    "2026-06-01": "# Plans\n\nThe Free plan has 500 MB of storage.\n\nThe Free plan has 300 minutes per month.\n\nAsk us for a longer trial of any plan.\n",
    "2026-09-01": "# Plans\n\nThe Free plan has 500 MB of storage.\n\nThe Free plan has 100 minutes per month.\n\nAsk us for a longer trial of any plan.\n",
}


def given(person="ann", answer=ANSWER, day="2026-01-06"):
    return {"question": "What do I get for free?", "answer": answer, "person": person, "date": day}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    folder = tmp_path / "svc"
    for day, text in PAGES.items():
        (folder / day).mkdir(parents=True)
        (folder / day / "plans.md").write_text(text, encoding="utf-8")
    (folder / "service.json").write_text(
        json.dumps(
            {
                "name": "Svc",
                "words": {
                    "plans": ["Free", "Pro"],
                    "paid": ["Pro"],
                    "free": "Free",
                    "counted": {"minute": "minutes?"},
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(engine.evals, "score", lambda *a: [])
    monkeypatch.setitem(LIBRARIES, "svc", from_pages(folder))

    def start(on="", **more):
        app = web.create(tmp_path / "a.db", library="svc", **{"begin": next(iter(LIBRARIES["svc"].releases))} | more)
        if on:
            app.state.store.put("release", on)
        c = TestClient(app, headers={"x-desk-key": app.state.desk_key, "x-bot-key": app.state.bot_key})
        c.store = app.state.store
        return c

    return start


@pytest.fixture
def reads_storage(monkeypatch):
    """The real reading() with a stand-in that points at the storage line and finds none for the minutes."""

    async def ask(name, rules, prompt, kind, model_name):
        n = next(int(x[1 : x.index("]")]) for x in prompt.split("<lines>\n")[1].split("\n") if "storage" in x)
        return (
            tie.Parts(facts=[tie.Part(said="500 MB of storage", because=[n])], rest="")
            if kind is tie.Parts
            else tie.Found(problem="No line gives the minutes.", everything_is_said=False)
        )

    monkeypatch.setattr(tie, "_ask", ask)


@pytest.fixture
def unsettled(monkeypatch):
    async def reading(q, a, p, *_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)


def quiet(c):
    for _ in range(600):
        seen = c.get("/api/desk").json()
        if not seen["work"]["running"] and not seen["work"]["again"]:
            return seen
        time.sleep(0.02)
    raise AssertionError(seen["work"])


def go(c, version):
    c.post("/api/release", json={"version": version}).raise_for_status()
    return quiet(c)


def test_partly_right_comes_back_when_the_pages_change(desk, reads_storage):
    with desk() as c:
        c.post("/api/answers", json=[given()]).raise_for_status()
        assert quiet(c)["cells"][0]["partly"] == 1
        key = c.store.one("select id from answers")["id"]
        assert json.loads(c.store.one("select check_data from answers")["check_data"])["unchecked"] == [
            "2000 minutes"
        ]
        c.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
        cell = go(c, "2026.6.1")["cells"][0]  # the page now gives 300 minutes
        assert cell["status"] == "unknown" or cell["partly"] or cell["by_hand"], (
            "shown as: The page still says this"
        )


def test_a_doubt_does_not_say_that_lines_are_gone_which_still_stand(desk, reads_storage, monkeypatch):
    """The page gives the storage and not the minutes. The next version drops one unrelated sentence, and then a person says that the minutes are wrong."""
    whole = tie._ask

    async def no_part(name, rules, prompt, kind, model_name):
        found = await whole(name, rules, prompt, kind, model_name)
        return tie.Parts(facts=[]) if kind is tie.Parts else found.model_copy(update={"because": [next(int(x[1 : x.index("]")]) for x in prompt.split("<lines>\n")[1].split("\n") if "storage" in x)]})

    async def state(*_, **__):
        return facts.Said(facts.CannotSay(off_topic=False, reason="The page gives no minutes."), [], None, [], 1, 1, True)

    monkeypatch.setattr(tie, "_ask", no_part)
    monkeypatch.setattr(facts, "state", state)
    with desk() as c:
        folder = LIBRARIES["svc"].pages
        (Path(folder) / "2026-06-01" / "plans.md").write_text("# Plans\n\nThe Free plan has 500 MB of storage.\n", encoding="utf-8")
        _read.cache_clear()
        c.post("/api/answers", json=[given() | {"open": True}]).raise_for_status()
        quiet(c)
        go(c, "2026.6.1")
        row = c.store.one("select * from answers")
        assert row["status"] == "unknown" and "500 MB" in json.loads(row["check_data"])["lines"][0]["text"]
        c.post(f"/api/by-hand/{row['id']}", json={"right": False, "note": "The minutes are not true."}).raise_for_status()
        quiet(c)
        repair = c.store.one("select * from repairs")
        assert (repair["status"], repair["action"]) == ("taken back", "tell") and "a person at this desk says that the answer from " in repair["action_reason"]
        assert "A person has read it since" in repair["message"] and "The Free plan has 500 MB of storage." not in repair["message"]


def test_the_second_reading_by_hand_is_remembered(desk, unsettled):
    with desk() as c:
        c.post("/api/answers", json=[given()]).raise_for_status()
        quiet(c)
        key = c.store.one("select id from answers")["id"]
        c.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
        go(c, "2026.6.1")
        c.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
        assert (
            json.loads(c.store.one("select check_data from answers")["check_data"])["by_hand"] == "2026.6.1"
        )


def test_a_click_during_the_retest_does_not_carry_over_to_the_new_pages(desk, unsettled, monkeypatch):
    real = engine.check_answer

    def slow(answer, *more):
        if answer["person"] != "ann":
            time.sleep(0.5)  # a long file: ann is done, others are not
        return real(answer, *more)

    monkeypatch.setattr(engine, "check_answer", slow)
    with desk() as c:
        c.post("/api/answers", json=[given("ann"), given("bob", day="2026-02-06")]).raise_for_status()
        quiet(c)
        key = c.store.one("select id from answers where person='ann'")["id"]
        c.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        for _ in range(1500):
            if c.store.one("select 1 from results where answer=? and release='2026.6.1'", key):
                break
            time.sleep(0.01)
        code = c.post(f"/api/by-hand/{key}", json={"right": True}).status_code
        seen, check = quiet(c), json.loads(c.store.one("select check_data from answers where id=?", key)["check_data"])
        assert code == 409 or check["by_hand"] == seen["release"]  # what they read was the new page


def test_a_doubt_during_the_retest_is_not_answered_from_the_old_pages(desk, unsettled, monkeypatch):
    real = engine.check_answer

    def slow(answer, *more):
        if answer["person"] != "ann":
            time.sleep(0.5)
        return real(answer, *more)

    monkeypatch.setattr(engine, "check_answer", slow)

    async def correct(answer, check, gone, after, on, published, watch=None, note="", last_told="", before=None):
        s = next(s for s in after.statements() if "storage" in s.text)
        lines = [{"page": s.page, "under": s.under, "text": s.text}]
        said = facts.Said(facts.Stated(answer=s.text, because=[0], changed="x"), lines, None, [], 1, 1)
        return {
            "method": "agent",
            "status": "repaired",
            "code": facts.quoted(lines),
            "message": facts.corrected(said, gone, on, published),
            "reason": "",
            "steps": [],
            "proof": {"lines": lines, "still_true": False},
        }

    monkeypatch.setattr(engine, "correct", correct)
    with desk() as c:
        c.post("/api/answers", json=[given("ann"), given("bob", day="2026-02-06")]).raise_for_status()
        quiet(c)
        key = c.store.one("select id from answers where person='ann'")["id"]
        c.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        for _ in range(1500):
            if c.store.one("select 1 from results where answer=? and release='2026.6.1'", key):
                break
            time.sleep(0.01)
        code = c.post(f"/api/by-hand/{key}", json={"right": False, "note": "Not so."}).status_code
        seen = quiet(c)
        rows = c.store.rows("select id, after_release, status, action, message from repairs")
        if code == 200:
            c.post(f"/api/approve/{rows[0]['id']}", json={}).raise_for_status()
        assert code == 409 or rows[0]["after_release"] == seen["release"]


def test_after_wrong_by_mistake_it_can_still_be_right(desk, unsettled, monkeypatch):
    async def stuck(*_, **__):
        return {
            "method": "agent",
            "status": "needs a person",
            "code": "",
            "message": "",
            "reason": "It ran out of tries.",
            "steps": [],
            "proof": {},
        }

    monkeypatch.setattr(engine, "correct", stuck)
    with desk() as c:
        c.post("/api/answers", json=[given()]).raise_for_status()
        quiet(c)
        key = c.store.one("select id from answers")["id"]
        c.post(f"/api/by-hand/{key}", json={"right": False, "note": "Not so."}).raise_for_status()
        quiet(c)
        c.post(f"/api/decline/{c.store.one('select id from repairs')['id']}").raise_for_status()
        assert c.post(f"/api/by-hand/{key}", json={"right": True}).status_code == 200


def test_an_answer_of_our_own_can_be_right_as_well(desk):
    """It was given from the page and never read against it, so its check says nothing about where it stands."""
    with desk() as c:
        c.store.add_answer(
            id="own", source="live", person="visitor-x", question="What do I get for free?", body=ANSWER, answered="2026-01-06",
            release="2026.1.5", check_kind="pages", check={"lines": []}, thread_open=True, status="unknown",
        )  # fmt: skip
        c.post("/api/by-hand/own", json={"right": True}).raise_for_status()
        assert c.store.one("select status from answers")["status"] == "fine" and c.get("/api/desk").json()["to_read"] == []


def test_an_approved_rewording_keeps_the_warning(desk, reads_storage, monkeypatch):
    """The storage line is reworded, so the old answer is confirmed. The minutes are still unchecked afterwards."""

    async def mark(*_):
        return facts.Marks(supported=True, answers_it=True)

    monkeypatch.setattr(facts, "mark", mark)
    with desk() as c:
        folder = LIBRARIES["svc"].pages
        (Path(folder) / "2026-06-01" / "plans.md").write_text(
            "# Plans\n\nEvery Free plan comes with 500 MB of storage.\n\nAsk us for a longer trial of any plan.\n",
            encoding="utf-8",
        )
        _read.cache_clear()
        c.post("/api/answers", json=[given()]).raise_for_status()
        quiet(c)
        go(c, "2026.6.1")
        r = c.store.one("select * from repairs")
        assert json.loads(r["proof"])["still_true"]
        c.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
        assert c.get("/api/desk").json()["cells"][0]["partly"] == 1


def test_a_cut_off_doubt_is_not_answered_from_pages_that_are_gone(desk, unsettled, monkeypatch):
    async def cut(*a, **k):
        raise RuntimeError("cut")

    monkeypatch.setattr(engine, "correct", cut)
    with desk() as c:
        c.post("/api/answers", json=[given()]).raise_for_status()
        quiet(c)
        key = c.store.one("select id from answers")["id"]
        c.post(f"/api/by-hand/{key}", json={"right": False, "note": "Per week."}).raise_for_status()
        quiet(c)
        go(c, "2026.6.1")
    used = []

    async def correct(answer, check, gone, after, on, published, watch=None, note="", last_told="", before=None):
        used.append(after.version)
        s = after.statements()[0]
        lines = [{"page": s.page, "under": s.under, "text": s.text}]
        said = facts.Said(
            facts.Stated(answer=lines[0]["text"], because=[0], changed="x"), lines, None, [], 1, 1
        )
        return {
            "method": "agent",
            "status": "repaired",
            "code": facts.quoted(lines),
            "message": facts.corrected(said, gone, on, published),
            "reason": "",
            "steps": [],
            "proof": {"lines": lines},
        }

    monkeypatch.setattr(engine, "correct", correct)
    with desk() as c:
        seen = quiet(c)
        assert used in ([], [seen["release"]])
