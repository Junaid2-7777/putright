"""Who gets a letter: how long after an answer, and what a person at the desk may turn round. No model and no network."""
import json
from datetime import date, timedelta

import pytest
from test_handover import asked, desk, folder, given, load, mine, more_versions, page, quiet, rows  # noqa: F401
from test_outcome import N, fix
from test_what_goes_out import cards, real, report, sent  # noqa: F401

from putright import engine, facts, who
from putright.decide import LOWER, MONEY, QUIET, STILL_RIGHT, TELL, Days, decide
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
    (181, LOWER, QUIET, "Answered 181 days ago and closed. After 180 days nobody is told, not even about a lower figure. The stored answer is corrected, and nobody is messaged."),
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
        said = {int(r["person"]): client.get(f"/api/answer/{r['id']}").json()["own"]["action"] for r in client.store.rows("select id, person from answers")}
        assert said == expected, "the desk announces what would happen to an answer of its own"


@pytest.mark.parametrize("wrong", [{"tell_within_days": "30"}, {"tell_within_days": -1}, {"tell_within_days_if_it_costs": 0.5}, {"tell_within_days": True}])
def test_a_wrong_setting_is_said_at_the_start(folder, wrong):  # noqa: F811
    service(folder, **wrong)
    with pytest.raises(ValueError, match="whole numbers of days"):
        from_pages(folder)


# A person at the desk turns it round


def shown(client):
    return next(r for r in client.get("/api/desk").json()["repairs"] if r["approval"] == "waiting")


def choose(client, tell, repair=1, **more):
    return client.post(f"/api/who/{repair}", json={"tell": tell} | more)


def undo(client, repair=1):
    return client.post(f"/api/undo/{repair}", json={}).raise_for_status().json()


OLD = DAYS_AGO(400)


def test_tell_them_anyway(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        before = cards(client)[0]
        assert (before["action"], shown(client)["may"], shown(client)["chosen"]) == (QUIET, ["tell"], "")
        said = choose(client, True, by="Kim").raise_for_status().json()
        assert (said["action"], said["letters"], shown(client)["may"], shown(client)["chosen"]) == (TELL, 1, ["quiet"], TELL)
        assert said["action_reason"] == "A person at this desk chose to tell them. By the rules they would get no letter: Answered 400 days ago and closed. After 180 days nobody is told, not even about a lower figure."
        events = client.get("/api/desk").json()["events"]
        assert (events[0]["kind"], events[0]["text"]) == ("chosen", said["action_reason"].replace("A person at this desk", "Kim"))
        choose(client, True).raise_for_status()
        assert len(client.get("/api/desk").json()["events"]) == len(events), "the same button pressed twice is one choice"
        client.post("/api/approve/1", json={}).raise_for_status()
        (letter,) = sent(client)
        assert letter["message"].startswith("On ") and undo_is_over(client), "it was collected"


def undo_is_over(client):
    return client.post("/api/undo/1", json={}).status_code == 409


def test_correct_it_without_a_letter(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        assert (shown(client)["action"], shown(client)["may"]) == (TELL, ["quiet"])
        assert choose(client, False).raise_for_status().json()["letters"] == 0
        assert client.get("/api/answer/" + client.store.one("select id from answers")["id"]).json()["own"]["action"] == QUIET, "an answer that somebody writes over this card sends no letter either"
        client.post("/api/approve/1", json={}).raise_for_status()
        (row,) = rows(client)
        assert not row["send"] and row["new_answer"] == "The Free plan allows 5 exports per day.", "the bot learns it all the same"


def test_undo_goes_back_one_step_at_a_time(desk, real):  # noqa: F811
    """The approval first, then the choice."""
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        before = cards(client)[0]
        choose(client, True).raise_for_status()
        client.post("/api/approve/1", json={}).raise_for_status()
        assert undo(client) == {"approval": "waiting", "answers": 1} and shown(client)["chosen"] == TELL and cards(client)[0]["action"] == TELL
        assert undo(client) == {"approval": "waiting", "answers": 1}
        after = cards(client)[0]
        assert (after["action"], after["action_reason"], after["message"]) == (before["action"], before["action_reason"], before["message"]) and shown(client)["chosen"] == ""
        assert "went back to what the contact rules say" in client.get("/api/desk").json()["events"][0]["text"]
        assert undo_is_over(client)


def test_a_choice_against_a_choice_leaves_the_rule(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        before = cards(client)[0]
        choose(client, False).raise_for_status()
        choose(client, True).raise_for_status()
        assert cards(client)[0]["proof"] == before["proof"] and cards(client)[0]["action_reason"] == before["action_reason"]


def test_a_change_that_a_model_calls_small_gets_a_real_letter(desk, real, monkeypatch):  # noqa: F811
    """Until then its text was only for the bot: no day, no old answer and no word of regret."""

    async def small(*_, **__):
        return "Both allow some exports."

    monkeypatch.setattr(facts, "nothing_changes", small)
    with desk(on="2026.6.1") as client:
        report(client, given(10), given(10, "bob", "2026-03-04"))
        before = cards(client)
        assert before[0]["action"] == QUIET and not before[0]["message"].startswith("On ")
        assert choose(client, True).json()["letters"] == 2
        for card in cards(client):
            day = {"ann": "6 January 2026", "bob": "4 March 2026"}[card["person"]]
            assert card["message"].startswith(f'On {day} I told you: "The Free plan allows 10 exports per day." That is out of date, and I am sorry.')
        undo(client)
        assert [c["message"] for c in cards(client)] == [c["message"] for c in before]
        choose(client, True)
        client.post("/api/approve/1", json={}).raise_for_status()
        assert len(sent(client)) == 2


@pytest.mark.parametrize("why", ["nothing changed", "they read it before"])
def test_where_nothing_changed_there_is_nothing_to_tell(desk, real, monkeypatch, why):  # noqa: F811
    write = engine.correct

    async def correct(*given, **more):
        row = await write(*given, **more)
        row["proof"] |= {"same_for_them": STILL_RIGHT} if why == "they read it before" else {"still_true": True, "marks": {"supported": True, "answers_it": True, "problem": "Look."}}  # a remark, so it does not close itself
        return row

    monkeypatch.setattr(engine, "correct", correct)
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        assert shown(client)["may"] == [] and choose(client, True).status_code == 409 and "Nobody can be told" in choose(client, True).json()["detail"]
        assert "chosen" not in cards(client)[0]["proof"]


def test_a_choice_outlives_what_asks_the_rules_again(desk, folder, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        choose(client, True).raise_for_status()
        report(client, given(10, "ann", OLD, open=True))
        assert cards(client)[0]["action"] == TELL and "still open" in cards(client)[0]["action_reason"], "the rules say the same now"
        report(client, given(10, "ann", OLD, open=False))
        assert cards(client)[0]["action"] == TELL and "chose to tell them" in cards(client)[0]["action_reason"]
        client.post("/api/again/1", json={"note": "Say it in a kinder way."}).raise_for_status()
        quiet(client)
        assert cards(client)[0]["action"] == TELL and "chose to tell them" in cards(client)[0]["action_reason"]
    with desk() as client:
        quiet(client)
        assert shown(client)["chosen"] == TELL


def test_whoever_joins_the_card_goes_with_it_until_it_is_decided(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", DAYS_AGO(300), open=False))
        choose(client, True).raise_for_status()
        report(client, given(10, "bob", DAYS_AGO(250), open=False))
        assert [c["action"] for c in cards(client)] == [TELL, TELL]
        client.post("/api/approve/1", json={}).raise_for_status()
        report(client, given(10, "cat", DAYS_AGO(200), open=False))
        assert [(c["person"], c["action"], c["approval"]) for c in cards(client)][-1] == ("cat", QUIET, "waiting"), "nobody has decided anything about cat"


def test_nobody_gets_two_letters_because_of_a_choice(desk, real):  # noqa: F811
    """Ann asked twice, in the same words. The newer answer is recent, and she hears of it in that letter."""
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False), given(10, "ann", DAYS_AGO(5)))
        assert sorted(c["action"] for c in cards(client)) == [QUIET, TELL]
        choose(client, True, cards(client)[0]["id"]).raise_for_status()
        assert sorted(c["action"] for c in cards(client)) == [QUIET, TELL]
        choose(client, False, cards(client)[0]["id"]).raise_for_status()
        assert [c["action"] for c in cards(client)] == [QUIET, QUIET]


def test_after_the_approval_it_is_too_late(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        client.post("/api/approve/1", json={}).raise_for_status()
        assert choose(client, False).status_code == 409 and choose(client, True, 99).status_code == 404
        assert len(sent(client)) == 1


def test_a_card_says_that_somebody_chose_for_some_of_its_people(desk, real):  # noqa: F811
    """Bob asked long ago, so by the rules he gets no letter anyway. The choice is about Ann, and the card that was shown was Bob's, without a word about it."""
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann"), given(10, "bob", "2026-03-04", open=False))
        assert (shown(client)["may"], shown(client)["letters"]) == (["quiet", "tell"], 1)
        said = choose(client, False).raise_for_status().json()
        assert said["letters"] == 0 and said["action_reason"].startswith("A person at this desk chose to write no letter.")
        assert shown(client)["chosen"] == QUIET and "tell" in shown(client)["may"]
        assert undo(client)["answers"] == 1 and (shown(client)["chosen"], shown(client)["letters"]) == ("", 1)


def test_a_visitor_of_our_own_page_always_reads_the_correction(desk, real):  # noqa: F811
    """Without it the old answer stood on their page for good, with no word that it is wrong."""
    with desk(on="2026.1.5") as client:
        mine(client)
        load(client, "2026.6.1")
        card = shown(client)
        assert (card["action"], card["may"]) == (TELL, [])
        refused = choose(client, False, card["id"])
        assert refused.status_code == 409 and "own page" in refused.json()["detail"] and shown(client)["action"] == TELL
        client.post(f"/api/approve/{card['id']}", json={}).raise_for_status()
        assert "5 exports" in client.get("/api/me").json()["answers"][0]["corrections"][0]["message"]


def test_an_approval_in_the_same_moment_wins(desk, real, monkeypatch):  # noqa: F811
    """Two windows: the choice did nothing, and the log said that somebody had chosen."""
    choice = who.choose

    def late(store, repair, *more):
        store.approve(repair)
        return choice(store, repair, *more)

    monkeypatch.setattr(who, "choose", late)
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        refused = choose(client, False)
        assert refused.status_code == 409 and "in this very moment" in refused.json()["detail"]
        assert [e["kind"] for e in client.get("/api/desk").json()["events"]].count("chosen") == 0 and len(sent(client)) == 1


def test_nobody_approves_a_letter_that_was_not_on_their_screen(desk, real):  # noqa: F811
    """One window shows a card without a letter. In another somebody chooses "Tell them anyway", and then the first one approves."""
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        seen = shown(client)["letters"]
        choose(client, True).raise_for_status()
        refused = client.post("/api/approve/1", json={"letters": seen})
        assert refused.status_code == 409 and "1 letter would go out now, so nothing was approved." in refused.json()["detail"] and rows(client) == []
        client.post("/api/approve/1", json={"letters": 1}).raise_for_status()
        assert len(sent(client)) == 1
