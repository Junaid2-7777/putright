"""Whether a letter that goes out is true on that day, goes to whoever should hear, and goes once. No model and no network."""
import json

import pytest
from test_handover import HOW, asked, desk, folder, given, load, more_versions, page, quiet, rows  # noqa: F401
from test_second_look import approve_all

from putright import engine, facts, levels
from putright.decide import QUIET, STILL_RIGHT, TELL

WHOLE = facts.correct
SEATS = "\n\n".join(f"A team of size {n} pays for {n} seats." for n in range(2, 120))  # a page that is too long to be read in full


@pytest.fixture
def real(folder, monkeypatch):  # noqa: F811
    """The program's own way to a letter. Only the agent and the second model are stand-ins."""

    async def state(question, after, *_, **__):
        i, said = next((i, s) for i, s in enumerate(after.statements()) if "exports" in s.text)
        return facts.Said(facts.Stated(answer=said.text, because=[i], changed="The number."), [{"page": said.page, "under": said.under, "text": said.text}], None, [], 1, 1)

    async def nothing(*_, **__):
        return None

    async def not_anew(*_, **__):
        return [], None, []

    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "_ask", nothing)
    monkeypatch.setattr(facts, "_look_again", not_anew)
    monkeypatch.setattr(engine, "correct", WHOLE)


def sent(client, **asks):
    return [r for r in client.get("/api/corrections", params=asks).json() if r["send"]]


def report(client, *answers):
    client.post("/api/answers", json=list(answers)).raise_for_status()
    return quiet(client)


def cards(client):
    return client.store.rows("select r.*, a.person, a.answered from repairs r join answers a on a.id=r.answer order by r.id")


# The letter in between


def test_a_letter_that_nobody_collected_does_not_come_back_with_an_old_figure(desk, folder, real):  # noqa: F811
    """10, then 5, then 10 again. Ann never heard of the 5."""
    more_versions(folder, ("2026-09-01", page(10)))
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        load(client, "2026.9.1")
        assert cards(client)[-1]["action_reason"] == STILL_RIGHT
        client.post("/api/approve/2", json={}).raise_for_status()
        assert client.post("/api/sent", json={"numbers": [1], "channel": "bot"}).json()["yours"] == []
        (row,) = rows(client)
        assert (row["repair"], row["send"], row["old_answer"], row["new_answer"]) == (2, False, "The Free plan allows 10 exports per day.", "The Free plan allows 10 exports per day.")


def test_a_letter_that_was_read_still_holds_when_the_page_comes_back_to_it():
    from putright.store import replaces

    same, part = {"same_for_them": STILL_RIGHT}, lambda said: {"said": said}
    assert not replaces(same, {}) and replaces(same, {}, had=False) and not replaces({"still_true": True}, {}, had=False)
    about_b = same | {"parts": [part("A, as corrected."), part("B, as corrected.")]}
    assert not replaces(about_b, {"parts": [part("A, as corrected.")]}, had=False), "it was about another part of the answer, and that still holds"


def test_whoever_was_told_something_else_gets_a_letter_of_their_own(desk, folder, real):  # noqa: F811
    """Ann was told 10 and Bob 5, each right on its day. The operator wrote the same answer for both, and told nobody. Then the page changes again."""
    more_versions(folder, *((f"2026-{month}-01", page(n) + SEATS.replace("size 30 pays for 30", f"size 30 pays for {seats}")) for month, n, seats in (("09", 4, 30), ("10", 4, 25), ("11", 3, 25))),
                  ("2026-01-05", page(10) + SEATS), ("2026-06-01", page(5) + SEATS))  # fmt: skip
    with desk() as client:
        load(client, "2026.6.1")
        two = [given(10, "ann", open=False), given(5, "bob", "2026-07-01", open=False)]
        report(client, *two)
        load(client, "2026.9.1")
        for a in client.store.rows("select id from answers"):
            client.post(f"/api/write/{a['id']}", json={"text": "The Free plan allows 4 exports per day.", "anyway": True}).raise_for_status()
        load(client, "2026.10.1")
        report(client, *(t | {"open": True} for t in two))
        assert [c["people"] for c in load(client, "2026.11.1")["repairs"] if c["approval"] == "waiting"] == [1, 1]
        approve_all(client)
        assert {r["person"]: r["message"].split('"')[1] for r in sent(client)} == {"ann": "The Free plan allows 10 exports per day.", "bob": "The Free plan allows 5 exports per day."}


def test_a_letter_never_speaks_of_a_correction_that_was_not_sent(desk, folder, real):  # noqa: F811
    """The bot collects the 5, and asks before it sends. By then the page says 4, and the next letter is written already."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        report(client, given(10), given(10, "bob"))
        load(client, "2026.6.1")
        approve_all(client)
        assert len(sent(client)) == 2
        load(client, "2026.9.1")
        assert "My correction said" in cards(client)[-1]["message"], "until the bot asks, nobody knows better"
        assert client.post("/api/sent", json={"numbers": [1, 2], "channel": "bot"}).json()["outdated"] == [1, 2]
        assert client.post(f"/api/approve/{cards(client)[-1]['id']}", json={}).status_code == 400, "it is not true any more"
        seen = client.get("/api/desk").json()
        assert seen["can_carry_on"] and len(seen["pending"]) == 1 and "Press Carry on." in seen["events"][0]["text"]
        client.post("/api/carry-on").raise_for_status()
        quiet(client)
        approve_all(client)
        told = sent(client)
        assert len(told) == 2 and all(r["message"].startswith('On 6 January 2026 I told you: "The Free plan allows 10 exports per day."') for r in told)
        assert {r["old_answer"] for r in told} == {"The Free plan allows 5 exports per day."}, "the bot itself did take the 5 along"


def test_an_approved_letter_about_one_that_was_not_sent_waits_again(desk, folder, real):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        approve_all(client)
        rows(client)
        load(client, "2026.9.1")
        approve_all(client)
        client.post("/api/sent", json={"numbers": [1], "channel": "bot"}).raise_for_status()
        assert sent(client) == []
        report(client, given(4, "eve", "2026-09-02"))  # the next answer that the bot reports sets the work going
        approve_all(client)
        assert "My correction said" not in sent(client)[0]["message"] and "10 exports" in sent(client)[0]["message"]


# Who hears of it


def lately(**more):
    """Nobody said whether the conversation is open, so the age of the answer decides."""
    return {k: v for k, v in given(10, day="2026-05-20", **more).items() if k != "open"}


def test_a_card_that_promises_a_letter_keeps_its_word_while_later_versions_wait(desk, folder, real, monkeypatch):  # noqa: F811
    """A ledger that is taken through old versions one by one, as the README shows it."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        report(client, lately())
        load(client, "2026.6.1")
        (card,) = cards(client)
        assert card["action"] == TELL and "12 days ago" in card["action_reason"]
        assert client.post(f"/api/write/{card['answer']}", json={"text": "The Free plan allows 5 exports per day since June.", "anyway": True}).json()["action"] == TELL
        client.post("/api/undo/1").raise_for_status()
        report(client, lately() | {"open": False})
        assert "12 days ago" in cards(client)[0]["action_reason"]


def test_the_day_is_the_same_after_a_restart(desk, folder, real, monkeypatch):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))

    async def stop(*_, **__):
        raise RuntimeError("the program was stopped")

    with desk() as client:
        report(client, lately())
        monkeypatch.setattr(engine, "correct", stop)
        load(client, "2026.6.1")
    monkeypatch.setattr(engine, "correct", WHOLE)
    with desk() as client:
        quiet(client)
        (card,) = cards(client)
        assert card["action"] == TELL and "12 days ago" in card["action_reason"]


@pytest.mark.parametrize("decision", ["decline", "approve"])
def test_a_card_that_waits_again_knows_that_the_conversation_is_over(desk, folder, real, decision):  # noqa: F811
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        client.post(f"/api/{decision}/1", json={}).raise_for_status()
        report(client, given(10, open=False))
        client.post("/api/undo/1", json={}).raise_for_status()
        (card,) = cards(client)
        assert (card["approval"], card["action"]) == ("waiting", QUIET) and "closed" in card["action_reason"]


def test_an_undone_card_does_not_bring_a_second_letter(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10, "dan"), given(10, "dan", "2026-07-01"))
        last = next(c["id"] for c in cards(client) if c["answered"] == "2026-07-01")
        client.post(f"/api/decline/{last}", json={}).raise_for_status()
        client.post(f"/api/undo/{last}", json={}).raise_for_status()
        approve_all(client)
        assert [r["message"][:14] for r in sent(client)] == ["On 1 July 2026"]


def test_one_person_gets_one_letter_also_if_the_bot_chose_other_words(desk, folder, real):  # noqa: F811
    others = given(10, "dan", "2026-01-08") | {"question": "How many exports in all?"}
    with desk() as client:
        report(client, given(10, "dan"), given(10, "dan", "2026-01-07") | {"answer": "On the Free plan you have 10 exports per day."}, others)
        load(client, "2026.6.1")
        approve_all(client)
        letters = sent(client)
        assert len(letters) == 2 and {r["question"]: r["message"].split(" I ")[0] for r in letters} == {HOW: "On 7 January 2026", others["question"]: "On 8 January 2026"}


# What a person decided


def test_a_declined_answer_comes_back_when_the_page_says_something_new(desk, folder, real):  # noqa: F811
    more_versions(folder, ("2026-01-05", page(10) + SEATS), ("2026-06-01", page(5) + SEATS), ("2026-09-01", page(5) + SEATS.replace("size 90 pays for 90", "size 90 pays for 80")), ("2026-10-01", page(4) + SEATS))
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        client.post("/api/decline/1", json={"reason": "Too stiff."}).raise_for_status()
        seen = load(client, "2026.9.1")
        assert [(c["id"], c["approval"]) for c in seen["repairs"]] == [(1, "declined")] and seen["pending"] == [], "another line changed, so what they decided stands"
        client.post("/api/undo/1").raise_for_status()
        client.post("/api/decline/1", json={}).raise_for_status()
        assert client.store.one("select verdict from results order by id desc")["verdict"] == engine.STILL, "it was right on its day"
        seen = load(client, "2026.10.1")
        assert [(c["id"], c["approval"]) for c in seen["repairs"]] == [(2, "waiting")]
        assert "allows 4 exports" in cards(client)[-1]["message"]


def test_the_second_of_two_windows_hears_that_it_came_too_late(desk, folder, real):  # noqa: F811
    with desk() as client:
        report(client, given(10), given(10, "bob") | {"question": "How many exports do I get?"})
        load(client, "2026.6.1")
        text = cards(client)[0]["message"]
        client.post("/api/decline/2", json={}).raise_for_status()
        late = client.post("/api/approve/2", json={})
        assert late.status_code == 409 and late.json()["detail"] == "Somebody declined this a moment ago, so nothing goes out. If that was a mistake, undo it first."
        mine = text.replace("The Free plan allows 5", "Good news: the Free plan allows 5", 1)
        assert [client.post("/api/approve/1", json={"message": m}).status_code for m in (mine, mine)] == [200, 200], "the same button pressed twice"
        for other in (text.replace("The Free plan allows 5", "Sorry, the Free plan allows 5", 1), None):
            late = client.post("/api/approve/1", json={"message": other})
            assert late.status_code == 409 and late.json()["detail"] == "Somebody approved this a moment ago, with other words than those on your screen. The approved words stay."
        assert "Good news" in sent(client)[0]["message"]


def test_a_correction_that_somebody_disputes_is_marked_for_the_next_one_too(desk, folder, real):  # noqa: F811
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        approve_all(client)
        rows(client)
        client.post("/api/objections", json={"number": 1, "note": "That is wrong, I still get 10."}).raise_for_status()
        (card,) = [c for c in report(client, given(10, "cat", open=False))["repairs"] if c["person"] == "cat"]
        assert card["flags"] == [levels.SAME_DISPUTED] and not card["together"] and "alike" not in card
        assert client.get(f"/api/answer/{card['answer']}").json()["repairs"][0]["flags"] == card["flags"], "the opened card says so as well"
        assert client.post("/api/approve-quiet").json() == {"approved": 0}
        client.post(f"/api/close/{client.get('/api/desk').json()['questions'][0]['id']}").raise_for_status()
        assert client.post("/api/approve-quiet").json() == {"approved": 1}, "a person has read the objection"


# A letter that was given back


def test_a_letter_that_could_not_be_sent_is_not_spoken_of(desk, folder, real):  # noqa: F811
    """The bot claims it, sending fails or the bot is stopped, and it gives the letter back. As long as the letter holds it is handed out once more."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        approve_all(client)
        (first,) = sent(client)
        claim = {"numbers": [first["number"]], "channel": "bot"}
        for goes in (True, False):
            client.post("/api/sent", json=claim | {"sent": goes}).raise_for_status()
        (again,) = sent(client)
        assert again["message"] == first["message"] and again["collected"] is None
        client.post("/api/sent", json=claim | {"sent": False}).raise_for_status()
        load(client, "2026.9.1")
        approve_all(client)
        (last,) = sent(client)
        assert "My correction said" not in last["message"] and "10 exports" in last["message"]


def test_a_letter_that_another_channel_takes_over_counts_as_sent(desk, folder, real):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        approve_all(client)
        rows(client)
        for channel, goes in (("bot", True), ("bot", False), ("helpdesk", True)):
            client.post("/api/sent", json={"numbers": [1], "channel": channel, "sent": goes}).raise_for_status()
        load(client, "2026.9.1")
        assert "My correction said" in cards(client)[-1]["message"]


def test_an_old_ledger_learns_which_letters_were_never_sent(tmp_path):
    from putright.store import Store

    old = Store(tmp_path / "old.db")
    with old.lock, old.db:
        old.db.execute("alter table deliveries drop column unsent")
    old.db.close()
    assert "unsent" in {c["name"] for c in Store(tmp_path / "old.db").db.execute("pragma table_info(deliveries)")}


def test_what_the_ledger_keeps_about_a_repair_is_whole(desk, folder, real):  # noqa: F811
    """The mark that a letter was never sent goes away with the new repair."""
    more_versions(folder, ("2026-09-01", page(4)))
    with desk() as client:
        report(client, given(10))
        load(client, "2026.6.1")
        approve_all(client)
        rows(client)
        load(client, "2026.9.1")
        client.post("/api/sent", json={"numbers": [1], "channel": "bot"}).raise_for_status()
        client.post("/api/carry-on").raise_for_status()
        quiet(client)
        last = cards(client)[-1]
        assert last["status"] == "repaired" and "why" not in json.loads(last["proof"]) and last["reason"] == ""
