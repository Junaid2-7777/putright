"""Who gets a letter: how long after an answer, and what a person at the desk may turn round. No model and no network."""
import json
from datetime import date, timedelta

import pytest
from test_handover import asked, desk, folder, given, quiet  # noqa: F401
from test_outcome import N, fix

from putright import engine
from putright.decide import LOWER, MONEY, QUIET, TELL, Days, decide
from putright.fact_gate import weighs
from putright.libraries import from_pages
from putright.store import today

DAYS_AGO = lambda days: (today() - timedelta(days=days)).isoformat()  # noqa: E731


@pytest.mark.parametrize(("old", "new", "what"), [
    ("Docker Pro costs $9 per month.", "Docker Pro costs $12 per month.", MONEY),
    ("Docker Pro costs $12 per month.", "Docker Pro costs $9 per month.", MONEY),
    ("Private repositories are free on Docker Pro.", "Private repositories cost $1 per month on Docker Pro.", MONEY),
    ("Docker Pro costs $12 per month.", "", MONEY),  # the price is taken back
    ("Docker Pro costs $12 per month.", "Docker Pro costs $12 per month, billed monthly or annually.", ""),
    ("Docker Pro costs $108 per year.", "Docker Pro costs $9 per month.", ""),  # the same price
    ("Docker Pro allows 100 pulls per hour.", "Docker Pro allows 40 pulls per hour.", LOWER),
    ("Docker Pro allows 40 pulls per hour.", "Docker Pro allows 200 pulls per 6 hours.", LOWER),  # a larger number, and less than before
    ("Docker Pro allows 40 pulls per hour.", "Docker Pro allows 100 pulls per hour.", ""),
    ("Docker Pro has unlimited pulls.", "Docker Pro has 200 pulls per hour.", LOWER),
    ("Docker Pro has 200 pulls per hour.", "Docker Pro has unlimited pulls.", ""),
    ("Images on Docker Pro are kept for 30 days.", "Images on Docker Pro are kept for 14 days.", LOWER),
    ("Docker Pro allows 40 pulls per hour.", "", ""),  # the page gives no figure any more, and nobody knows whether it went up or down
])  # fmt: skip
def test_what_a_change_may_cost_the_person(old, new, what):
    today_says = [new] if new else ["Docker Pro is a plan."]
    assert weighs(old, [old], new, [new] if new else [], today_says, "What applies?", N, [old]) == what


def test_a_figure_from_a_list_and_one_from_a_table_are_compared():
    """In the recorded demo 100 pulls an hour became 200 in 6 hours. The letter says so, and the two lines are built too differently for a program to pair them."""
    was = ["Users with a free Personal account have the following pull limits: Authenticated users with a free account: 100 pulls/hour"]
    now = ["User type: Personal (authenticated). Pull rate limit per 6 hours: 200."]
    old, new = "For an authenticated free Personal account, the pull rate limit is 100 pulls per hour starting April 1, 2025.", "For your authenticated free Personal account, the pull limit is 200 pulls per 6 hours."
    assert weighs(old, was, new, now, now, "What is my pull limit?", N) == LOWER
    more = "Images on Personal are 2 GB at most."
    assert weighs(f"{old} {more}", [*was, more], f"{new} {more}", [*now, more], [*now, more], "What is my pull limit?", N) == LOWER
    assert weighs(f"{old} Docker Pro has 300 pulls per hour.", [*was, "Docker Pro has 300 pulls per hour."], new, now, now, "", N) == "", "nobody knows which of the two it took the place of"


@pytest.mark.parametrize(("before", "now", "what"), [("$12 per month", "$20 per month", MONEY), ("$12 per month", "a price on request", MONEY)])
def test_a_correction_keeps_what_it_weighs(monkeypatch, tmp_path, before, now, what):
    old, new = f"Docker Pro costs {before}.", f"Docker Pro costs {now}." if "$" in now else f"Docker Pro has {now}."
    reply = ("stated", {"answer": new, "because": [0], "changed": ""}) if "$" in now else ("cannot_say", {"off_topic": False, "reason": "No price any more."})
    row, _ = fix(monkeypatch, tmp_path, "What does Pro cost?", old, old, new, reply)
    assert (row["status"], row["proof"]["weighs"]) == ("repaired" if "$" in now else "taken back", what)


@pytest.mark.parametrize(("age", "about", "action", "says"), [
    (30, "", TELL, "Answered 30 days ago, so the person may still be using it."),
    (31, "", QUIET, "Answered 31 days ago and closed. After 30 days nobody is told. The stored answer is corrected, and nobody is messaged."),
    (31, MONEY, TELL, "Answered 31 days ago, and the correction is about money. People hear about that for 180 days."),
    (180, LOWER, TELL, "Answered 180 days ago, and a figure in it is lower now. People hear about that for 180 days."),
    (181, LOWER, QUIET, "Answered 181 days ago and closed. After 180 days nobody is told, also about a lower figure. The stored answer is corrected, and nobody is messaged."),
])  # fmt: skip
def test_the_reason_names_the_rule_that_decided(age, about, action, says):
    day = date(2026, 12, 1)
    choice = decide(status="broken", repaired=True, answered=day - timedelta(days=age), today=day, thread_open=False, weighs=about)
    assert (choice.action, choice.reason) == (action, says)


def test_nothing_of_it_outweighs_a_wish_or_an_open_conversation():
    say = lambda **more: decide(**{"status": "broken", "repaired": True, "answered": date(2026, 10, 1), "today": date(2026, 12, 1), "thread_open": False, "weighs": MONEY} | more)  # noqa: E731
    assert say().action == TELL and say(stays_on_old=True).action == say(still_true=True).action == say(same_for_them="No.").action == QUIET
    assert say(thread_open=True).reason.startswith("The conversation is still open")
    assert say(days=Days(10, 20)).action == QUIET and say(days=Days(90, 20)).action == TELL, "the longer of the two counts for what costs them something"


def service(folder, **words):  # noqa: F811
    file = folder / "service.json"
    file.write_text(json.dumps(json.loads(file.read_text(encoding="utf-8")) | words), encoding="utf-8")


@pytest.mark.parametrize(("setting", "about", "expected"), [
    ({}, "", {5: TELL, 40: QUIET, 200: QUIET}), ({}, MONEY, {5: TELL, 40: TELL, 200: QUIET}),
    ({"tell_within_days": 60}, "", {5: TELL, 40: TELL, 200: QUIET}), ({"tell_within_days": 3}, "", {5: QUIET, 40: QUIET, 200: QUIET}),
    ({"tell_within_days_if_it_costs": 365}, LOWER, {5: TELL, 40: TELL, 200: TELL}),
])  # fmt: skip
def test_the_service_says_how_long_people_are_told(desk, folder, monkeypatch, setting, about, expected):  # noqa: F811
    write = engine.correct

    async def correct(*given, **more):
        row = await write(*given, **more)
        row["proof"]["weighs"] = about
        return row

    monkeypatch.setattr(engine, "correct", correct)
    service(folder, **setting)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(77, str(age), DAYS_AGO(age)) | {"open": False} for age in expected]).raise_for_status()
        quiet(client)
        found = lambda: {int(r["person"]): r["action"] for r in client.store.rows("select a.person, r.action from repairs r join answers a on a.id=r.answer")}  # noqa: E731
        assert found() == expected
        for word in (True, False):  # the rules are asked again, and they still know both
            client.post("/api/answers", json=[given(77, str(age), DAYS_AGO(age)) | {"open": word} for age in expected]).raise_for_status()
        assert found() == expected


@pytest.mark.parametrize("wrong", [{"tell_within_days": "30"}, {"tell_within_days": -1}, {"tell_within_days_if_it_costs": 0.5}, {"tell_within_days": True}])
def test_a_wrong_setting_is_said_at_the_start(folder, wrong):  # noqa: F811
    service(folder, **wrong)
    with pytest.raises(ValueError, match="whole numbers of days"):
        from_pages(folder)
