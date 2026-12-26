"""PUTRIGHT_MOST_REPAIRS: the agent works on so many different answers after one change, and then a person is asked. No model and no network."""
import json
import shutil
from contextvars import ContextVar

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.models.function import FunctionModel
from test_desk_page import do, line, send
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet  # noqa: F401
from test_outage import idle, model  # noqa: F401
from test_page_texts import on_the_desk
from test_questions import ask, nobody_knows  # noqa: F401
from test_recover import LATER, here_of, log, until, waits
from test_trouble import NEXT, OLD, FakeLab, past

from putright import engine, facts, limits, work
from putright.engine import Release
from putright.store import Store

V = "2026.6.1"
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


@pytest.fixture
def two(monkeypatch):
    monkeypatch.setenv("PUTRIGHT_MOST_REPAIRS", "2")


@pytest.fixture
def begun(monkeypatch, folder):  # noqa: F811
    """Whose answers the agent was asked about, in this order."""
    found, write = [], engine.correct

    async def correct(answer, *given, **more):
        found.append(answer["person"])
        return await write(answer, *given, **more)

    monkeypatch.setattr(engine, "correct", correct)
    return found


def many(*people):
    return [given(10, person, question=f"How many exports, asks {person}?") for person in people]


FIVE = ("ann", "bob", "cat", "dan", "eve")


def five_broke(client, people=FIVE):
    client.post("/api/answers", json=many(*people)).raise_for_status()
    quiet(client)
    return load(client, V)


def test_the_agent_stops_and_asks(desk, two, begun):  # noqa: F811
    with desk() as client:
        seen = five_broke(client)
        assert len(begun) == 2 and len(seen["repairs"]) == 2 and len(seen["pending"]) == 3
        assert seen["asks_first"] == {"done": 2, "left": 3, "next": 2} and seen["next_try"] == ""
        assert log(client, "asks") == [f"The agent has worked on 2 different answers for {V}, and 3 more wait. That is as many as it may without asking. Press Carry on to let it go on."]
        assert not log(client, "error") and not log(client), "nothing was down"


def test_only_a_yes_begins_the_next_ones(desk, two, begun):  # noqa: F811
    with desk() as client:
        five_broke(client)
        refused = client.post("/api/carry-on")
        assert client.get("/api/desk").json()["can_carry_on"] is False, "a script that presses it for as long as it can has to come to an end"
        assert refused.status_code == 409 and "without asking" in refused.json()["detail"] and len(begun) == 2, "Read them now and an older window say no yes"
        client.post("/api/carry-on", json={"more": True}).raise_for_status()
        assert idle(client)["asks_first"] == {"done": 4, "left": 1, "next": 1} and len(begun) == 4 and len(log(client, "asks")) == 2
        client.post("/api/carry-on", json={"more": True}).raise_for_status()
        seen = idle(client)
        assert seen["asks_first"] is None and not seen["pending"] and sorted(begun) == sorted(FIVE)
        assert client.post("/api/carry-on", json={"more": True}).status_code == 409 and limits.allowed(client.store, V) == 6, "a yes to nothing is kept for nothing"


def test_a_restart_does_not_step_over_the_limit(desk, two, begun):  # noqa: F811
    with desk() as client:
        five_broke(client)
    for _ in range(2):
        with desk() as client:
            seen = idle(client)
            assert len(begun) == 2 and seen["asks_first"] == {"done": 2, "left": 3, "next": 2}
            assert len(log(client, "asks")) == 1 and not log(client, "resumed"), "it is said once"


def test_a_stop_in_the_middle_never_gives_more_than_the_limit(desk, two, begun, monkeypatch):  # noqa: F811
    """Counted before the agent begins, so even a crash cannot begin anew. An ordinary stop leaves the place of the one that was cut short free."""
    write = engine.correct

    async def one_and_then_nothing(answer, *given, **more):
        if begun:
            begun.append(answer["person"])
            await work.asyncio.sleep(60)
        return await write(answer, *given, **more)

    monkeypatch.setattr(engine, "correct", one_and_then_nothing)
    with desk() as client:
        client.post("/api/answers", json=many(*FIVE)).raise_for_status()
        quiet(client)
        client.post("/api/release", json={"version": V}).raise_for_status()
        until(lambda: client.store.one("select 1 from repairs") and len(begun) == 2)
        assert limits.repairs(client.store, V) == 2, "one is done, and one is being worked on"
    monkeypatch.setattr(engine, "correct", write)
    with desk() as client:
        seen = idle(client)
        assert len(seen["repairs"]) == 2 and seen["asks_first"] == {"done": 2, "left": 3, "next": 2}


def test_the_same_answer_to_many_people_counts_once(desk, two, begun):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, f"person{n}") for n in range(6)]).raise_for_status()
        quiet(client)
        seen = load(client, V)
        assert len(begun) == 1 and seen["asks_first"] is None and [r["answers"] for r in seen["repairs"]] == [6] and limits.repairs(client.store, V) == 1


def test_the_same_answer_as_one_that_was_repaired_is_free(desk, two, begun):  # noqa: F811
    with desk() as client:
        five_broke(client)
        client.post("/api/answers", json=[given(10, "fay", question=f"How many exports, asks {begun[0]}?"), *many("gus")]).raise_for_status()
        seen = quiet(client)
        assert len(begun) == 2 and sorted(r["answers"] for r in seen["repairs"]) == [1, 2] and seen["asks_first"]["left"] == 4
        assert len(log(client, "asks")) == 1, "it does not ask again for each new answer"


def test_a_newer_version_has_its_own_count(desk, two, begun, folder):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        five_broke(client)
        seen = load(client, "2026.9.1")
        assert len(begun) == 4 and seen["asks_first"] == {"done": 2, "left": 3, "next": 2} and limits.repairs(client.store, V) == 2


def test_what_needed_no_model_after_all_leaves_its_place_to_another(desk, two, begun, monkeypatch):  # noqa: F811
    """The agent was going to begin with it, and plain code saw that the page says the same in other words. The others wait for the place, and nobody calls it an outage."""
    write = engine.correct

    async def correct(answer, *given, **more):
        made = await write(answer, *given, **more)
        await work.asyncio.sleep(0.2)
        return made | {"proof": made["proof"] | {"tokens": 0 if len(begun) <= 2 and answer["person"] == begun[0] else 7}}

    monkeypatch.setattr(engine, "correct", correct)
    with desk() as client:
        seen = five_broke(client)
        assert len(seen["repairs"]) == 3 and limits.repairs(client.store, V) == 2 and seen["asks_first"] == {"done": 2, "left": 2, "next": 2}
        assert not log(client) and not log(client, "error") and work.held_up(here_of(client)) == set()


@pytest.mark.parametrize("stop", [UsageLimitExceeded("150000 tokens"), UnexpectedModelBehavior("no answer in the right form")])
def test_an_agent_that_stopped_halfway_counts(desk, two, monkeypatch, stop):  # noqa: F811
    """It ends without a correction and names no tokens. It was asked all the same, and with 640 answers that is what the limit is for."""
    begun, real = [], facts.correct

    async def correct(answer, *given, **more):
        begun.append(answer["person"])
        return await real(answer, *given, **more)

    def stops(*_):
        raise stop

    monkeypatch.setattr(engine, "correct", correct)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(stops))
    with desk() as client:
        seen = five_broke(client)
        assert {(p["why"], p["tokens"]) for p in map(json.loads, (r["proof"] for r in client.store.rows("select proof from repairs")))} == {("stopped", 0)}
        assert len(begun) == 2 and seen["asks_first"] == {"done": 2, "left": 3, "next": 2}


def test_who_was_asked_goes_by_more_than_the_tokens():
    assert work.without_the_agent({"seconds": 0, "tokens": 0, "still_true": True}) and work.without_the_agent({"seconds": 0, "tokens": 0, "why": "language"})
    assert not work.without_the_agent({"seconds": 31.5, "tokens": 0}), "some providers do not say how many tokens a request took"
    assert not work.without_the_agent({"seconds": 0.0, "tokens": 0, "why": "stopped"}) and not work.without_the_agent({"seconds": 12.0, "tokens": 900}) and not work.without_the_agent({})


def test_what_an_outage_stopped_takes_no_place(desk, two, begun, model, monkeypatch):  # noqa: F811
    from pydantic_ai.exceptions import ModelHTTPError

    waits(monkeypatch, 0.5, LATER, LATER)
    with desk() as client:
        client.post("/api/answers", json=many(*FIVE)).raise_for_status()
        quiet(client)
        model.down = ModelHTTPError(503, "m")
        seen = load(client, V)
        assert limits.repairs(client.store, V) == 0 and seen["asks_first"] is None and len(seen["pending"]) == 5 and until(lambda: log(client))
        model.down = None
        until(lambda: log(client, "asks"))
        seen = idle(client)
        assert limits.repairs(client.store, V) == 2 and len(seen["repairs"]) == 2 and seen["asks_first"] == {"done": 2, "left": 3, "next": 2}, "the try by itself stops there too"


def test_the_program_never_says_yes_itself(desk, two, begun, model, monkeypatch):  # noqa: F811
    """Three were held up by an outage before the agent had worked on as many as it may. They wait for a person now, and no longer for the model."""
    from pydantic_ai.exceptions import ModelHTTPError

    with desk() as client:
        client.post("/api/answers", json=many(*FIVE)).raise_for_status()
        quiet(client)
        model.down = ModelHTTPError(503, "m")
        load(client, V)
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        idle(client)
        here, before = here_of(client), len(begun)
        assert len(here.unfinished()) == 3 and work.held_up(here) == set() and here.next_try is None
        assert not work.go_on(here, work.held_up(here)) and len(begun) == before and limits.allowed(client.store, V) == 2


def test_a_visitor_who_reports_an_answer_and_a_note_wait_for_no_yes(desk, two, begun):  # noqa: F811
    with desk() as client:
        seen = five_broke(client)
        card = seen["repairs"][0]
        client.post(f"/api/again/{card['id']}", json={"note": "Say it more briefly."}).raise_for_status()
        idle(client)
        assert begun == [*begun[:2], card["person"]] and limits.repairs(client.store, V) == 2, "a person asked for this one"


def test_the_setting_has_to_be_a_whole_number(desk, monkeypatch):  # noqa: F811
    assert limits.most() == 200
    for wrong in ("0", "-1", "many", "2.5"):
        monkeypatch.setenv("PUTRIGHT_MOST_REPAIRS", wrong)
        with pytest.raises(SystemExit, match="PUTRIGHT_MOST_REPAIRS"):
            desk()
    assert desk(recorded=True), "a run that is over begins nothing"


def test_a_setting_that_was_lowered_still_lets_a_yes_do_something(monkeypatch):
    store = Store()
    for _ in range(5):
        limits.begins(store, "1")
    monkeypatch.setenv("PUTRIGHT_MOST_REPAIRS", "2")
    assert limits.reached(store, "1") and not limits.reached(store, "2")
    limits.allow_more(store, "1")
    assert limits.allowed(store, "1") == 7


# Code: a repair by lookup needs no agent


def test_a_repair_by_lookup_never_asks(monkeypatch):
    import asyncio

    from putright.moves import Move

    def enough():
        raise limits.Enough

    monkeypatch.setattr(engine, "BEGINS", ContextVar("begins", default=enough))
    monkeypatch.setattr(engine, "find_move", lambda pair, *_: Move(pair, ("lib.new", pair[1]), "in the new release"))
    store, release = Store(), Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)
    assert asyncio.run(engine.mend(store, past(store, "a", [OLD]), {"gone": [OLD]}, release))["method"] == "lookup"
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    with pytest.raises(limits.Enough):
        asyncio.run(engine.mend(store, past(store, "b", [OLD]), {"gone": [OLD]}, release))
    assert store.rows("select answer from repairs") == [{"answer": "a"}], "nothing is written down about the other one"


def test_a_lookup_that_was_not_enough_asks_as_well(desk, two, begun, monkeypatch):  # noqa: F811
    """Every name was found under a new one, so it could begin. Then the code still fails, and the agent is needed after all."""
    monkeypatch.setattr(work, "found_by_lookup", lambda *_: True)
    with desk() as client:
        seen = five_broke(client)
        assert len(begun) == 2 and len(seen["repairs"]) == 2 and seen["asks_first"] == {"done": 2, "left": 3, "next": 2}


# What the desk says


@needs_node
def test_the_desk_asks_with_the_numbers_and_its_button_is_the_yes(desk, two, begun):  # noqa: F811
    with desk() as client:
        five_broke(client)
        seen = on_the_desk(client, then=do("await press('Carry on with the next 2')"))
        assert "5 different answers need the agent on this version. 2 are done, and the agent does not go on without you. Carry on with the next 2" in line(seen["notices"])
        assert "because the work stopped" not in seen["notices"] and seen["sent"] == [["/api/carry-on", {"more": True}]]
        waits_for_yes = next(p["id"] for p in client.get("/api/desk").json()["pending"])
        card = line(on_the_desk(client, waits_for_yes)["panel"])
        assert "The agent asks you before it goes on It has worked on 2 different answers for this version, and this one is not done yet." in card and "Carry on with the next 2" in card
        send(client, seen)[0].raise_for_status()
        idle(client)
        assert "Carry on with the last one" in line(on_the_desk(client)["notices"])


@needs_node
def test_the_other_buttons_say_no_yes(desk, two, begun):  # noqa: F811
    with desk() as client:
        five_broke(client)
        seen = on_the_desk(client, then=do("await press('Read them now')"), unread=3)
        assert seen["sent"] == [["/api/carry-on", {}]] and "Carry on with the next 2" in seen["notices"]


@needs_node
def test_other_work_that_stopped_needs_no_yes_to_the_next_ones(desk, two, begun, nobody_knows):  # noqa: F811
    """An outage left a question open. Whoever wants only that one asked again does not have to let the agent write two more corrections."""
    with desk() as client:
        five_broke(client)
        nobody_knows.why = "no model"
        ask(client)
        at = until(lambda: client.get("/api/desk").json()["next_try"])
        seen = on_the_desk(client, then=do("const plain = every('button').find(b => b.textContent === 'Carry on'); await plain.onclick({target: plain})"))
        said = line(seen["notices"])
        assert "Carry on with the next 2" in said and "Some other work stopped before it was done. The program tries again by itself at " in said and at
        assert seen["sent"] == [["/api/carry-on", {}]]
        before, nobody_knows.answers = nobody_knows.calls, True
        send(client, seen)[0].raise_for_status()
        until(lambda: client.get("/api/me").json()["answers"])
        assert nobody_knows.calls == before + 1 and len(begun) == 2 and "Some other work" not in on_the_desk(client)["notices"]


@needs_node
def test_a_guest_reads_no_question_and_gets_no_button(desk, two, begun):  # noqa: F811
    with desk(open_desk=True) as client:
        five_broke(client)
        client.headers.pop("x-desk-key")
        assert client.get("/api/desk").json()["asks_first"] is None and "Carry on" not in on_the_desk(client)["notices"]


@needs_node
def test_the_desk_says_when_it_tries_again_by_itself(desk, model):  # noqa: F811
    from pydantic_ai.exceptions import ModelHTTPError

    with desk() as client:
        client.post("/api/answers", json=many("ann")).raise_for_status()
        quiet(client)
        model.down = ModelHTTPError(503, "m")
        load(client, V)
        at = until(lambda: client.get("/api/desk").json()["next_try"])
        local = json.loads(on_the_desk(client, then=f"JSON.stringify(new Date('{at}').toLocaleTimeString('en-GB', {{hour: '2-digit', minute: '2-digit'}}))")["value"])
        seen = on_the_desk(client, then="$('journal').open = true")
        assert len(at) == 25 and f"1 answer has no correction yet, because the work stopped. The program tries again by itself at {local}. Carry on" in line(seen["notices"])
        assert f"The AI model could not be reached. Trying again by itself at {local}." in line(seen["journal"]) and "UTC" not in seen["journal"]


@needs_node
def test_the_desk_promises_no_try_for_what_waits_for_a_person(desk, asked, nobody_knows, begun, monkeypatch):  # noqa: F811
    """A fault of ours stopped the corrections and one reading. The try that is planned is about a question and another reading."""
    good = engine.correct

    async def correct(answer, *given, **more):
        if answer["person"] in ("ann", "bob"):
            raise RuntimeError("a fault of ours")
        return await good(answer, *given, **more)

    monkeypatch.setattr(engine, "correct", correct)
    with desk() as client:
        client.post("/api/answers", json=many("ann", "bob")).raise_for_status()
        quiet(client)
        load(client, V)
        nobody_knows.why = "no model"
        ask(client)
        until(lambda: client.get("/api/desk").json()["next_try"])
        said = line(on_the_desk(client)["notices"])
        assert "2 answers have no correction yet, because the work stopped. Carry on" in said and "by itself" not in said
        here = here_of(client)
        pending = [p["id"] for p in client.get("/api/desk").json()["pending"]]
        here.down.add(pending[0])
        assert "because the work stopped. The program tries 1 of them again by itself at " in line(on_the_desk(client)["notices"])
        here.unreadable |= {"a", "b", "c"}
        here.why_unread = "the AI model gave no reply"
        assert "3 past answers could not be read, because the AI model gave no reply. Read them now" in line(on_the_desk(client)["notices"])
        here.down |= {"a", "b"}
        assert "3 past answers could not be read, because the AI model gave no reply. The program tries 2 of them again by itself at " in line(on_the_desk(client)["notices"])
