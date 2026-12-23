"""The recorded run on a public address: every browser has a copy of its own and may be the operator in it."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from putright.showcase import COOKIE, Showcase

DATA = Path(__file__).parents[1] / "data"


@pytest.fixture
def show():
    return Showcase(DATA / "demo.db", DATA / "demo-traces.jsonl", most=4, from_one_place=3)


def visit(show, where="10.0.0.1"):
    browser = TestClient(show, client=(where, 5000))
    browser.get("/").raise_for_status()
    return browser


def test_two_browsers_never_meet(show):
    one, two = visit(show), visit(show)
    me = one.get("/api/me").json()
    assert one.get("/desk").status_code == 200 and me["own_copy"] and 0 < me["changed"] < len(me["people"])
    told = next(r for r in one.get("/api/desk").json()["repairs"] if r["action"] == "tell" and r["approval"] == "waiting")
    one.post(f"/api/approve/{told['id']}", json={}).raise_for_status()
    reads = lambda browser: browser.get("/api/me", params={"as": told["person"]}).json()["answers"][0]["corrections"]  # noqa: E731
    assert len(reads(one)) == 1 and reads(two) == []


def test_nobody_without_a_cookie_changes_anything(show):
    stranger = TestClient(show, client=("10.0.0.9", 5000), cookies={})
    assert stranger.post("/api/approve/6", json={}).status_code == 409 and not show.copies
    stranger.cookies.set(COOKIE, "../../etc/passwd")
    assert stranger.post("/api/approve/6", json={}).status_code == 409 and not show.copies


def test_nothing_that_asks_a_model_can_be_started(show):
    browser = visit(show)
    for path, body in {"/api/ask": {"question": "How many pulls?"}, "/api/look": {}, "/api/carry-on": {}, "/api/release": {"version": "2026.12.23"}}.items():
        assert browser.post(path, json=body).status_code == 409, path


def decide(browser):
    waiting = next(r for r in browser.get("/api/desk").json()["repairs"] if r["approval"] == "waiting")
    browser.post(f"/api/approve/{waiting['id']}", json={}).raise_for_status()


def test_reading_makes_no_copy_and_leaves_no_mark(show):
    for _ in range(30):
        visit(show).get("/api/desk")
    before = show.ledger.read_bytes()
    for person in visit(show).get("/api/me").json()["people"]:
        visit(show).get("/api/me", params={"as": person["person"]}).raise_for_status()
    assert not show.copies and show.untouched.state.store.one("select count(*) as n from deliveries where seen is not null")["n"] == 0 and show.ledger.read_bytes() == before


def test_who_fills_the_room_loses_only_their_own(show):
    judge = visit(show, "10.0.0.2")
    decide(judge)
    for _ in range(6):
        decide(visit(show))
    decide(visit(show, "10.0.0.3"))
    decide(visit(show, "10.0.0.4"))
    assert len(show.copies) == 4 and judge.cookies[COOKIE] in show.copies
    assert sum(r["approval"] == "approved" for r in judge.get("/api/desk").json()["repairs"]) > sum(r["approval"] == "approved" for r in visit(show).get("/api/desk").json()["repairs"])
    assert len(list(show.folder.glob("*.db"))) == 5, "the files of dropped copies are gone too"
