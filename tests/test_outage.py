"""The model or the lab is down while repairs are made. That says nothing about an answer, so nobody's work is lost, and Carry on goes on with it. No model and no network."""
import asyncio
import json
import time

import pytest
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.models.function import FunctionModel
from test_handover import asked, desk, folder, given, load, mine, more_versions, page, quiet, report  # noqa: F401
from test_trouble import NEXT, OLD, FakeLab, past

from putright import engine, facts, settings
from putright.engine import Release
from putright.lab import LabDown
from putright.store import Store


@pytest.fixture
def model(folder, monkeypatch):  # noqa: F811
    """The stand-in writes the corrections. While .down holds a problem, the real agent is asked, and its model fails with it."""
    box = type("Model", (), {"down": None})()
    written, real = engine.correct, facts.correct

    def fails(*_):
        raise box.down

    async def correct(*given, **more):
        return await (real if box.down else written)(*given, **more)

    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(fails))
    monkeypatch.setattr(engine, "correct", correct)
    return box


def idle(client):
    for _ in range(1500):
        seen = client.get("/api/desk").json()
        if not seen["work"]["running"] and not seen["work"]["again"] and not seen["work"]["steps"]:
            return seen
        time.sleep(0.02)
    raise AssertionError(seen["work"])


@pytest.mark.parametrize(("problem", "why"), [(settings.NoKey("No model key."), "no key is set"), (ModelHTTPError(503, "m"), "its server failed"), (ModelAPIError("m", "no route"), "no connection")])
def test_answers_that_broke_while_the_model_was_down_wait_for_carry_on(desk, model, problem, why):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(10, "bob", "2026-02-17")]).raise_for_status()
        quiet(client)
        model.down = problem
        seen = load(client, "2026.6.1")
        assert [p["answers"] for p in seen["pending"]] == [2] and not seen["repairs"], "it is not a finished card that needs a person"
        said = next(e["text"] for e in seen["events"] if e["kind"] == "error")
        assert said.startswith("2 answers have no repair yet.") and why in said and "Carry on" not in said, "the program tries again by itself first, see test_recover.py"
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        seen = idle(client)
        assert not seen["pending"] and [(r["status"], r["answers"]) for r in seen["repairs"]] == [("repaired", 2)]


def test_a_new_answer_does_not_ask_the_model_for_all_of_them_again(desk, model, monkeypatch):  # noqa: F811
    tried, repair = [], engine.mend

    async def mend(store, answer, *given, **more):
        tried.append(answer["person"])
        return await repair(store, answer, *given, **more)

    monkeypatch.setattr("putright.work.mend", mend)
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        model.down = ModelHTTPError(503, "m")
        load(client, "2026.6.1")
        client.post("/api/answers", json=[given(77, "bob")]).raise_for_status()
        assert len(idle(client)["pending"]) == 2 and tried == ["ann", "bob"]
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        assert not idle(client)["pending"] and sorted(tried) == ["ann", "ann", "bob", "bob"]


def test_a_restart_goes_on_with_them(desk, model):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        model.down = ModelHTTPError(503, "m")
        load(client, "2026.6.1")
    model.down = None
    with desk() as client:
        seen = idle(client)
        assert not seen["pending"] and [r["status"] for r in seen["repairs"]] == ["repaired"]


def test_a_repair_that_is_sent_back_during_an_outage_keeps_its_text_and_the_note(desk, model):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        before = client.store.one("select status, message from repairs")
        model.down = ModelHTTPError(503, "m")
        client.post(f"/api/again/{card['id']}", json={"note": "Say it more briefly."}).raise_for_status()
        seen = idle(client)
        assert client.store.one("select status, message from repairs") == before and before["status"] == "repaired"
        assert any("The second try has to wait." in e["text"] for e in seen["events"])
        assert client.store.get(f"again {card['id']}") == "Say it more briefly." and seen["can_carry_on"], "nothing is pending, so the page could not know"
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        assert not idle(client)["can_carry_on"]
        assert json.loads(client.store.one("select proof from repairs")["proof"])["note"] == "Say it more briefly." and not client.store.get(f"again {card['id']}")
        assert client.post("/api/carry-on").status_code == 409, "nothing is left to do"


def test_an_answer_without_a_repair_is_not_counted_as_waiting_for_a_decision(desk, model, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        model.down = ModelHTTPError(503, "m")
        load(client, "2026.6.1")
        model.down = None
        load(client, "2026.9.1")
        seen = idle(client)
        assert not seen["pending"] and [(r["status"], r["after_release"]) for r in seen["repairs"]] == [("repaired", "2026.9.1")]
        assert not any("waited for a decision" in e["text"] for e in seen["events"])


def test_what_a_visitor_reported_during_an_outage_is_looked_into_later(desk, model):  # noqa: F811
    with desk() as client:
        mine(client)
        client.store.put("release", "2026.6.1")
        model.down = ModelHTTPError(503, "m")
        report(client)
        seen = idle(client)
        assert len(seen["pending"]) == 1 and not seen["repairs"]
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        seen = idle(client)
        assert not seen["pending"] and [r["status"] for r in seen["repairs"]] == ["repaired"]


@pytest.mark.parametrize("problem", [LabDown("daemon"), settings.NoKey("No model key.")])
def test_code_that_could_not_be_repaired_during_an_outage_is_held_up_and_not_given_up(monkeypatch, problem):
    async def stops(*_):
        raise problem

    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    monkeypatch.setattr(engine, "_repair_and_review", stops)
    store = Store()
    asyncio.run(engine.mend(store, past(store, "a", [OLD]), {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)))
    left = store.one("select reason, json_extract(proof, '$.why') as why from repairs")
    assert (left["why"] == "lab" and left["reason"].endswith("could be tested: daemon.")) or (left["why"] == "no model" and "no key is set" in left["reason"])
