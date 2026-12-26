"""After an outage the program takes up by itself what the outage stopped, three times at most for each version, and nothing else. No model and no network."""
import json
import time
from datetime import datetime, timedelta

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from test_handover import asked, desk, folder, given, load, mine, more_versions, page, quiet, report, statuses  # noqa: F401
from test_outage import idle, model  # noqa: F401
from test_questions import ask, nobody_knows, settled  # noqa: F401

from putright import engine, limits, work
from putright.lab import LabDown
from putright.pages import Pages

DOWN = ModelHTTPError(503, "m")
SOON, LATER = 0.05, 600.0


def here_of(client):
    return next(r for r in client.app.routes if getattr(r, "path", "") == "/api/desk").dependant.dependencies[0].call.__self__


def log(client, kind="tries"):
    return [e["text"] for e in client.store.rows("select text from events where kind=? order by id", kind)]


def until(holds):
    for _ in range(500):
        if found := holds():
            return found
        time.sleep(0.02)
    raise AssertionError("it did not come to that")


def waits(monkeypatch, *seconds):
    monkeypatch.setattr(limits, "WAITS", seconds)


def broke_in_an_outage(client, model, people=("ann",)):  # noqa: F811
    """These answers were right, the page changed, and nobody could write the corrections."""
    client.post("/api/answers", json=[given(10, person, question=f"How many exports, asks {person}?") for person in people]).raise_for_status()
    quiet(client)
    model.down = DOWN
    client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()


def test_the_waits_are_five_fifteen_and_sixty_minutes():
    assert limits.WAITS == (300, 900, 3600)


def test_a_provider_that_fails_once_needs_nobody(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.4, LATER, LATER)
    with desk() as client:
        broke_in_an_outage(client, model)
        seen = until(lambda: (s := client.get("/api/desk").json())["next_try"] and s)
        assert len(seen["pending"]) == 1 and seen["can_carry_on"], "a person may still press sooner"
        model.down = None
        until(lambda: client.store.one("select 1 from repairs where status='repaired'"))
        seen = idle(client)
        assert not seen["pending"] and seen["next_try"] == "" and [r["status"] for r in seen["repairs"]] == ["repaired"]
        (said,) = log(client)
        assert said.startswith("The AI model could not be reached. Trying again by itself at ") and said.endswith(" UTC.")
        assert not any("Press Carry on" in text for text in log(client, "error")), "nobody has to press anything"


def test_the_log_and_the_desk_name_the_time_of_the_next_try(desk, model):  # noqa: F811
    with desk() as client:
        broke_in_an_outage(client, model)
        at = datetime.fromisoformat(until(lambda: client.get("/api/desk").json()["next_try"]))
        written = datetime.fromisoformat(client.store.one("select at from events where kind='tries'")["at"])
        assert timedelta(minutes=5) <= at - written + timedelta(seconds=1) <= timedelta(minutes=5, seconds=2)
        assert log(client) == [f"The AI model could not be reached. Trying again by itself at {at:%H:%M} UTC."]


def test_three_tries_and_then_it_asks_for_the_button(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, SOON, SOON)
    asked_for = []

    async def mend(*given, **more):
        asked_for.append(1)
        return await engine.mend(*given, **more)

    monkeypatch.setattr(work, "mend", mend)
    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: len(log(client)) == 4)
        time.sleep(0.3)
        assert len(asked_for) == 4, "once when the page changed, and three times by itself"
        assert [text.split(". ")[1][:16] for text in log(client)] == ["Trying again by "] * 3 + ["The program has "]
        assert log(client)[-1].endswith("has tried again by itself 3 times on this version, so it waits for you now. Press Carry on.")
        assert ["Press Carry on" in text for text in log(client, "error")] == [False, False, False, True]
        client.post("/api/carry-on").raise_for_status()
        until(lambda: len(log(client)) == 5)
        assert log(client)[-1] == log(client)[-2] and len(asked_for) == 5, "whoever pressed in vain reads that it still waits for them"
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        assert [r["status"] for r in idle(client)["repairs"]] == ["repaired"]


def test_a_restart_does_not_begin_the_count_anew(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, SOON, LATER)
    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: len(log(client)) == 3)
        assert limits.tries(client.store, "2026.6.1") == 2
    waits(monkeypatch, LATER, LATER, SOON)
    with desk() as client:  # a start takes the work up once, as it always has. After that only the third try is left
        until(lambda: len(log(client)) == 5)
        time.sleep(0.3)
        assert limits.tries(client.store, "2026.6.1") == 3 and "waits for you now" in log(client)[-1] and len(log(client)) == 5
    with desk() as client:
        until(lambda: len(log(client)) == 6)
        time.sleep(0.2)
        assert limits.tries(client.store, "2026.6.1") == 3 and not client.get("/api/desk").json()["next_try"]


def test_a_newer_version_has_its_own_three_tries(desk, model, folder, monkeypatch):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    waits(monkeypatch, SOON, SOON, SOON)
    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: len(log(client)) == 4)
        waits(monkeypatch, LATER, LATER, LATER)
        load(client, "2026.9.1")
        assert until(lambda: client.get("/api/desk").json()["next_try"]) and (limits.tries(client.store, "2026.6.1"), limits.tries(client.store, "2026.9.1")) == (3, 0)


def test_a_retest_has_the_tries_of_the_version_that_is_coming(desk, model, folder, monkeypatch):  # noqa: F811
    """All three are used up on the version in use. Then the lab stops the re-test on a newer one, and that has three of its own."""
    more_versions(folder, ("2026-09-01", page(4)))
    waits(monkeypatch, SOON, SOON, SOON)
    ready, down = Pages.ready, [True]

    def down_at_first(self):
        if self.version == "2026.9.1" and down:
            raise LabDown("daemon")
        return ready(self)

    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: len(log(client)) == 4)
        idle(client)
        waits(monkeypatch, 0.4, LATER, LATER)
        monkeypatch.setattr(Pages, "ready", down_at_first)
        client.post("/api/release", json={"version": "2026.9.1"}).raise_for_status()
        until(lambda: client.get("/api/desk").json()["next_try"])
        down.clear()
        model.down = None
        until(lambda: client.store.get("release") == "2026.9.1" and client.store.one("select 1 from repairs where status='repaired'"))
        assert (limits.tries(client.store, "2026.6.1"), limits.tries(client.store, "2026.9.1")) == (3, 1)


def test_without_a_key_nothing_is_tried(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, SOON, SOON)
    monkeypatch.delenv("ADAPTION_API_KEY")
    with desk() as client:
        broke_in_an_outage(client, model)
        seen = idle(client)
        time.sleep(0.3)
        assert log(client) == [] and seen["next_try"] == "" and limits.tries(client.store, "2026.6.1") == 0
        assert "Press Carry on" in log(client, "error")[-1]


def test_a_recorded_run_tries_nothing(desk, model, monkeypatch):  # noqa: F811
    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: log(client))
    waits(monkeypatch, SOON, SOON, SOON)
    model.down = None
    with desk(recorded=True) as client:
        here = here_of(client)
        work.plan_a_try(here)
        time.sleep(0.3)
        seen = client.get("/api/desk").json()
        assert not here.tasks and here.next_try is None and (seen["next_try"], seen["asks_first"], seen["can_carry_on"]) == ("", None, False)
        assert client.post("/api/carry-on", json={"more": True}).status_code == 409 and not client.store.rows("select 1 from repairs where status='repaired'")


def test_past_answers_that_nobody_could_read_are_read_later(desk, asked, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, LATER, LATER)
    asked.silent = True
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        until(lambda: log(client))
        asked.silent = False
        until(lambda: statuses(client) == {"ann": "fine"})
        assert quiet(client)["unread"] == 0


def test_a_fault_of_ours_is_no_outage(desk, asked, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, SOON, SOON)
    asked.fails_on = "allows 10"
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        assert quiet(client)["unread"] == 1
        time.sleep(0.3)
        assert log(client) == [] and asked.calls == 1, "a person sees it, and may press"


def test_answers_that_are_read_with_the_next_ones_are_not_left_over(desk, asked):  # noqa: F811
    asked.silent = True
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        assert quiet(client)["unread"] == 1
        asked.silent = False
        client.post("/api/answers", json=[given(10, "bob")]).raise_for_status()
        until(lambda: set(statuses(client).values()) == {"fine"})
        assert quiet(client)["unread"] == 0 and work.held_up(here_of(client)) == set()


def test_what_a_silent_provider_left_untouched_is_taken_up_as_well(desk, monkeypatch):  # noqa: F811
    """Three were begun, and the other four have no row that says why they wait."""
    write = engine.correct

    async def silent(*_, **__):
        await work.asyncio.sleep(60)

    monkeypatch.setattr(engine, "correct", silent)
    monkeypatch.setattr(engine, "FROM_PAGES", 0.3)
    waits(monkeypatch, 0.5, LATER, LATER)
    with desk() as client:
        client.post("/api/answers", json=[given(10, f"person{n}", question=f"How many exports for {n} people?") for n in range(7)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        monkeypatch.setattr(engine, "correct", write)
        until(lambda: client.store.one("select count(*) as n from repairs where status='repaired'")["n"] == 7)
        assert limits.tries(client.store, "2026.6.1") == 1


@pytest.mark.parametrize("fault", [False, True])
def test_the_log_asks_for_the_button_if_one_of_them_waits_for_a_person(desk, monkeypatch, fault):  # noqa: F811
    """A provider went silent, and the log names every answer without a repair. One that a fault of ours stopped is among them, and no try takes that one up."""

    async def correct(answer, *_, **__):
        if answer["person"] == "person0" and fault:
            raise RuntimeError("a fault of ours")
        await work.asyncio.sleep(60)

    monkeypatch.setattr(engine, "correct", correct)
    monkeypatch.setattr(engine, "FROM_PAGES", 0.3)
    with desk() as client:
        client.post("/api/answers", json=[given(10, f"person{n}", question=f"How many exports for {n} people?") for n in range(5)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        said = next(text for text in log(client, "error") if "no repair yet" in text)
        assert said.startswith("5 answers have no repair yet. The AI model could not be reached") and said.endswith("Press Carry on to take them up again.") is fault


@pytest.mark.parametrize("why, again", [("no model", True), ("unchecked", True), ("silent", False), ("disputed", False), ("jumped", False), ("error", False)])
def test_only_a_question_that_an_outage_left_open_is_asked_again(desk, nobody_knows, monkeypatch, why, again):  # noqa: F811
    waits(monkeypatch, 0.2, LATER, LATER)
    nobody_knows.why = why if why not in ("jumped", "error") else "silent"
    with desk(on="2026.6.1") as client:
        ask(client)
        if why in ("jumped", "error"):
            client.store.write("update questions set why=?, jump=?", why, json.dumps({"from": "10", "to": "5", "line": {"page": "Prices", "under": "Prices", "text": "gone"}}) if why == "jumped" else "")
            work.plan_a_try(here_of(client))
        nobody_knows.answers = True
        if again:
            assert len(until(lambda: client.get("/api/me").json()["answers"])) == 1 and nobody_knows.calls == 2
        else:
            time.sleep(0.5)
            assert nobody_knows.calls == 1 and log(client) == [] and [q["why"] for q in client.get("/api/desk").json()["questions"]] == [why]


def test_nothing_that_waits_for_a_person_is_begun(desk, model, monkeypatch):  # noqa: F811
    """One was held up by the outage. Beside it wait a declined card, a card without a correction, and one that a fault of ours stopped."""
    waits(monkeypatch, 0.6, LATER, LATER)
    begun, write = [], engine.correct

    async def correct(answer, *given, **more):
        begun.append(answer["person"])
        if answer["person"] == "refused":
            return {"method": "agent", "status": "needs a person", "code": "", "message": "", "reason": "Two pages disagree.", "steps": [], "proof": {"why": "disputed"}}
        if answer["person"] == "second model":
            return {"method": "agent", "status": "needs a person", "code": "", "message": "", "reason": "The second model gave no reply.", "steps": [], "proof": {"why": "unchecked"}}
        if answer["person"] == "fault":
            raise RuntimeError("a fault of ours")
        model.down = DOWN if answer["person"] == "outage" and begun.count("outage") == 1 else None
        return await write(answer, *given, **more)

    monkeypatch.setattr(engine, "correct", correct)
    people = ("refused", "second model", "fault", "declined", "outage")
    with desk() as client:
        client.post("/api/answers", json=[given(10, person, question=f"How many, asks {person}?") for person in people]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        card = client.store.one("select r.id from repairs r join answers a on a.id=r.answer where a.person='declined'")
        client.post(f"/api/decline/{card['id']}").raise_for_status()
        assert sorted(begun) == sorted(people) and client.get("/api/desk").json()["next_try"]
        until(lambda: begun.count("outage") == 2)
        idle(client)
        time.sleep(0.2)
        assert sorted(begun) == sorted([*people, "outage"])
        found = {r["person"]: (r["status"], r["approval"]) for r in client.store.rows("select a.person, r.status, r.approval from repairs r join answers a on a.id=r.answer")}
        assert found == {"refused": ("needs a person", "waiting"), "second model": ("needs a person", "waiting"), "declined": ("repaired", "declined"), "outage": ("repaired", "waiting")}


@pytest.mark.parametrize("broke_as_well", [False, True])
def test_an_answer_that_is_read_later_brings_no_other_one_along(desk, asked, model, monkeypatch, broke_as_well):  # noqa: F811
    """A fault of ours stopped one repair, and that waits for a person. Then an outage leaves another answer unread, and in one case a repair as well."""
    begun, write = [], engine.correct

    async def correct(answer, *given, **more):
        begun.append(answer["person"])
        if answer["person"] == "fault":
            raise RuntimeError("a fault of ours")
        return await write(answer, *given, **more)

    monkeypatch.setattr(engine, "correct", correct)
    waits(monkeypatch, 2.0, LATER, LATER)
    with desk() as client:
        client.post("/api/answers", json=[given(10, person, question=f"How many, asks {person}?") for person in ("fault", *(["ann"] if broke_as_well else []))]).raise_for_status()
        quiet(client)
        asked.silent, model.down = True, DOWN
        load(client, "2026.6.1")
        client.post("/api/answers", json=[given(77, "late", question="How many now?")]).raise_for_status()
        assert quiet(client)["next_try"] and limits.tries(client.store, "2026.6.1") == 0
        asked.silent, model.down, before = False, None, begun.count("fault")
        until(lambda: client.store.one("select 1 from repairs r join answers a on a.id=r.answer where a.person='late' and r.status='repaired'"))
        idle(client)
        assert begun.count("fault") == before and len(client.store.rows("select 1 from repairs where status='repaired'")) == 1 + broke_as_well
        assert limits.tries(client.store, "2026.6.1") == 1 and client.get("/api/desk").json()["can_carry_on"], "a person may still press"


def test_a_repair_that_was_sent_back_is_tried_again_with_its_note(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.4, LATER, LATER)
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        model.down = DOWN
        client.post(f"/api/again/{card['id']}", json={"note": "Say it more briefly."}).raise_for_status()
        until(lambda: log(client))
        assert any(text.startswith("The second try has to wait.") and text.endswith("Your note is kept for it.") for text in log(client, "error"))
        model.down = None
        until(lambda: not client.store.get(f"again {card['id']}"))
        assert json.loads(client.store.one("select proof from repairs")["proof"])["note"] == "Say it more briefly."


def test_a_report_of_a_visitor_is_looked_into_again(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.4, LATER, LATER)
    with desk() as client:
        mine(client)
        client.store.put("release", "2026.6.1")
        model.down = DOWN
        report(client)
        until(lambda: log(client))
        model.down = None
        until(lambda: client.store.one("select 1 from repairs where status='repaired'"))
        assert not idle(client)["pending"]


def test_a_retest_that_the_lab_stopped_begins_again(desk, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.3, LATER, LATER)
    ready, down = Pages.ready, [True]

    def down_at_first(self):
        if self.version == "2026.6.1" and down:
            raise LabDown("daemon")
        return ready(self)

    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        monkeypatch.setattr(Pages, "ready", down_at_first)
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        until(lambda: log(client))
        assert client.store.get("retesting") == "2026.6.1" and client.store.get("release") == "2026.1.5"
        down.clear()
        until(lambda: client.store.one("select 1 from repairs where status='repaired'"))
        assert client.store.get("release") == "2026.6.1" and limits.tries(client.store, "2026.6.1") == 1


def test_a_new_answer_does_not_make_it_forget_a_retest_that_the_lab_stopped(desk, monkeypatch):  # noqa: F811
    """A bot hands over a wrong answer during the wait. It is corrected on the version in use, and the re-test is still to come."""
    waits(monkeypatch, 1.5, LATER, LATER)
    ready, down = Pages.ready, [True]

    def down_at_first(self):
        if self.version == "2026.6.1" and down:
            raise LabDown("daemon")
        return ready(self)

    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        monkeypatch.setattr(Pages, "ready", down_at_first)
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        until(lambda: log(client))
        client.post("/api/answers", json=[given(77, "bob", question="How many exports are there?")]).raise_for_status()
        until(lambda: client.store.one("select 1 from repairs where after_release='2026.1.5'"))
        assert quiet(client)["next_try"] and work.held_up(here_of(client)) == {"retesting"}
        down.clear()
        until(lambda: client.store.get("release") == "2026.6.1")


def test_a_retest_that_a_fault_of_ours_stopped_waits_for_a_person(desk, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, SOON, SOON)
    tried = []

    def fault(*_):
        tried.append(1)
        raise RuntimeError("a fault of ours")

    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        monkeypatch.setattr(work, "retest", fault)
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        idle(client)
        time.sleep(0.3)
        assert len(tried) == 1 and log(client) == [] and client.get("/api/desk").json()["can_carry_on"]


# Never two rounds at the same time


def test_a_try_waits_for_the_work_in_hand_and_for_a_look(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.2, LATER, LATER)
    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: log(client))
        here, model.down = here_of(client), None
        for busy in ("running", "looking"):
            here.work[busy] = "Something else" if busy == "running" else True
            time.sleep(0.5)
            assert limits.tries(client.store, "2026.6.1") == 0 and not client.store.rows("select 1 from repairs where status='repaired'")
            here.work["looking" if busy == "running" else "running"], here.work[busy] = True if busy == "running" else "", "" if busy == "running" else False
        until(lambda: client.store.one("select 1 from repairs where status='repaired'"))


def test_a_person_who_presses_first_takes_the_place_of_the_try(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.5, LATER, LATER)
    rounds, real = [], work.run_release

    def run_release(*given, **more):
        rounds.append(1)
        return real(*given, **more)

    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: log(client))
        monkeypatch.setattr(work, "run_release", run_release)
        model.down = None
        client.post("/api/carry-on").raise_for_status()
        assert client.get("/api/desk").json()["next_try"] == ""
        idle(client)
        time.sleep(0.7)
        assert len(rounds) == 1 and limits.tries(client.store, "2026.6.1") == 0, "the try that was planned is off"


def test_a_press_that_begins_nothing_leaves_the_plan_alone(desk, model):  # noqa: F811
    """Old answers are being deleted in that moment, and nothing ends afterwards that would plan another try."""
    with desk() as client:
        broke_in_an_outage(client, model)
        here = here_of(client)
        planned = until(lambda: here.next_try)
        here.work["running"] = "Deleting old answers"
        assert client.post("/api/carry-on").status_code == 409 and here.next_try is planned
        here.work["running"] = ""
        client.post("/api/carry-on").raise_for_status()
        assert here.next_try is not planned


def test_a_person_who_presses_too_early_begins_a_new_wait(desk, model, monkeypatch):  # noqa: F811
    """The model is still down, so there is a new plan. The one before it may not come in between."""
    waits(monkeypatch, 0.4, LATER, LATER)
    with desk() as client:
        broke_in_an_outage(client, model)
        first = until(lambda: here_of(client).next_try)
        waits(monkeypatch, LATER, LATER, LATER)
        client.post("/api/carry-on").raise_for_status()
        second = until(lambda: here_of(client).next_try)
        time.sleep(0.8)
        assert second is not first and here_of(client).next_try is second and limits.tries(client.store, "2026.6.1") == 0


def test_with_look_every_a_change_that_comes_during_the_wait_is_one_round(desk, model, folder, monkeypatch):  # noqa: F811
    waits(monkeypatch, 0.6, LATER, LATER)
    most, at_once, real = [0], [0], work.run_release

    async def run_release(*given, **more):
        at_once[0] += 1
        most[0] = max(most[0], at_once[0])
        try:
            return await real(*given, **more)
        finally:
            at_once[0] -= 1

    monkeypatch.setattr(work, "run_release", run_release)
    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: log(client))
        more_versions(folder, ("2026-09-01", page(4)))
        here, model.down = here_of(client), None

        async def found(_):
            here.releases["2026.9.1"] = "2026-09-01"

        monkeypatch.setattr(work, "look_now", found)
        client.portal.call(work.look_and_load, here)
        assert here.next_try is None, "the plan was about the version before"
        until(lambda: client.store.one("select 1 from repairs where after_release='2026.9.1' and status='repaired'"))
        time.sleep(0.8)
        assert most[0] == 1 and limits.tries(client.store, "2026.9.1") == limits.tries(client.store, "2026.6.1") == 0


def test_a_look_at_the_package_index_is_not_overtaken(desk, model, monkeypatch):  # noqa: F811
    waits(monkeypatch, SOON, LATER, LATER)
    with desk() as client:
        broke_in_an_outage(client, model)
        here = here_of(client)
        here.loading = True
        until(lambda: log(client))
        time.sleep(0.4)
        assert limits.tries(client.store, "2026.6.1") == 0
        here.loading, model.down = False, None
        until(lambda: client.store.one("select 1 from repairs where status='repaired'"))


@pytest.mark.parametrize("fails", [False, True])
def test_a_look_is_marked_from_its_first_moment_to_its_last(desk, monkeypatch, fails):  # noqa: F811
    seen = []

    async def look(here):
        seen.append(here.loading)
        if fails:
            raise work.NoPage("It is down.")

    monkeypatch.setattr(work, "look_now", look)
    with desk() as client:
        here = here_of(client)
        client.portal.call(work.look_and_load, here)
        assert seen == [True] and here.loading is False


# Whom the program calls


def test_the_webhook_calls_nobody_about_repairs_while_a_try_is_still_to_come(desk, model, nobody_knows):  # noqa: F811
    """The tries may take 80 minutes. A customer has read that a person at the desk has their question, so somebody hears of that at once."""
    from putright import webhook

    with desk() as client:
        broke_in_an_outage(client, model)
        until(lambda: log(client))
        here = here_of(client)
        assert webhook.waiting(here) == {"decisions": 0, "questions": 0, "unreadable_pages": 0}
        nobody_knows.why = "no model"
        ask(client)
        assert "Your question is now with a person at the desk." in client.store.one("select said from questions")["said"]
        assert here.next_try and webhook.waiting(here) == {"decisions": 0, "questions": 1, "unreadable_pages": 0}
        here.next_try = None
        assert webhook.waiting(here) == {"decisions": 1, "questions": 1, "unreadable_pages": 0}, "and once the tries are over it does"
