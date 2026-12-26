"""What a person may change in a message, and what an approval by mistake leaves behind. No model."""
import json
import shutil
import threading

import pytest
from test_handover import asked, desk, folder, given, load, mine, page, quiet  # noqa: F401  (the service and its stand-ins)
from test_site import in_the_browser

from putright import engine
from putright.edited import BY_HAND, answer, moved, signed, turned
from putright.fact_gate import Names
from putright.facts import Said, Stated
from putright.letters import APPROVED, SENT, answer_in, corrected, withdrawn
from putright.libraries import LIBRARIES
from putright.site import Path, export
from putright.store import CHANGES
from putright.web import create

DEMO = Path(__file__).parents[1] / "data" / "demo.db"
MESSAGE = """On 10 February 2025 I gave you an answer that is out of date.

If you are signed in with a free Docker Personal account, your pull rate limit is 200 pulls per 6 hours.

What changed: The old 40-pulls-per-hour figure is gone.

The page, as it stood on 23 December 2026, says:

> Docker Hub pull usage and limits: Pull rate limit per 6 hours: 200.

The page of 21 January 2025 said:

> 40 pulls per hour

I compared every number, unit and name in this answer with the lines above and with your question. I know nothing that the page does not say."""


ANSWER = "200 pulls per 6 hours"
EDITS = [  # what stands in the message, what a person writes instead, and what they are told. Nothing if it may go out
    (ANSWER, "200 pulls per hour", "You took out 6 hours."),
    (ANSWER, "40 pulls per 6 hours", "You took out 200."),
    (ANSWER, "200 GB per 6 hours", "You took out 200."),
    (ANSWER, "€200 per 6 hours", "You took out 200."),
    ("is 200 pulls per 6 hours", "is unlimited", "You took out 200, 6 hours."),
    (ANSWER + ".", ANSWER + ". On Team it is unlimited.", "You added unlimited."),
    ("What changed: The old 40-pulls-per-hour figure is gone.", "What changed: It is 40 pulls per 6 hours now.", "You took out per-hour."),
    ("What changed: The old 40-pulls-per-hour figure is gone.", "", "You took out 40, per-hour."),
    ("that the page does not say.", "that the page does not say. In short: you get two hundred and fifty a day.", "You added two, hundred, fifty, a day."),
    ("that the page does not say.", "that the page does not say. In short: 100K.", "You added 100K."),
    ("On 10 February 2025 I gave you an answer that is out of date.\n\n", "", "You took out 10, February, 2025."),
    ("10 February 2025", "10 March 2025", "You took out February."),
    ("> 40 pulls per hour", "> 40 pulls per hour, and no limit for your own images", "the lines from the page must stay"),
    ("The page of 21 January 2025 said:", "The page of 23 December 2026 said:", "the lines from the page must stay"),
    ("> 40 pulls per hour", "> 40 pulls per hour\n>\n> Team: no limit", "the lines from the page must stay"),
    (MESSAGE, "", "the lines from the page must stay"),
    (ANSWER, "200 image pulls every 6 hours", ""),
    ("your pull rate limit is", "we let you have", ""),
    ("If you are signed in", "Hello Kim, if you are signed in", ""),
    ("On 10 February 2025 I gave", "Hello Kim,\n\nOn 10 February 2025 we gave", ""),
    ("On 10 February 2025 I gave", "Sorry, we had this wrong. On 10 February 2025 I gave", ""),
    ("that the page does not say.", "that the page does not say.\n\nHave a good day,\nKim from support", ""),
]


@pytest.mark.parametrize("old, new, why", EDITS)
def test_the_words_may_change_and_the_numbers_may_not(old, new, why):
    assert old in MESSAGE
    said = moved(MESSAGE, MESSAGE.replace(old, new, 1))
    assert why in said if why else said == ""


NEW = f"""On 10 February 2025 I told you: "You get 40 pulls per hour on Free." That is out of date, and I am sorry.

You get 200 pulls per 6 hours on Free.

What changed: The page said 40 pulls per hour. It now says 200 pulls per 6 hours.

The page, as it stood on 23 December 2026, says:

> Plan: Free. Pull rate limit per 6 hours: 200.

{APPROVED}"""


@pytest.mark.parametrize("old, new, why", [
    ("on Free.\" That", "on Team.\" That", "the old answer has to be quoted as it was"),
    ("40 pulls per hour on Free.\"", "30 pulls per hour on Free.\"", "the old answer has to be quoted as it was"),
    ("You get 200", "You get 300", "You took out 200"),
    ("> Plan: Free", "> Plan: Team", "the lines from the page must stay"),
    ("On 10 February 2025 I told", "Hello Kim,\n\nOn 10 February 2025 we told", ""),
    ("and I am sorry.", "and we are very sorry about that.", ""),
])  # fmt: skip
def test_the_letter_of_today_keeps_its_quotes_too(old, new, why):
    assert old in NEW
    said = moved(NEW, NEW.replace(old, new, 1))
    assert why in said if why else said == ""


def test_the_answer_is_read_without_the_old_one():
    """The gate reads changed words against the lines of today. The old answer does not stand there, and need not."""
    assert answer(NEW) == "That is out of date, and I am sorry.\n\nYou get 200 pulls per 6 hours on Free."
    assert answer(f"Hello Kim,\n\n{NEW}") == answer(NEW)


def test_numbers_stay_beside_what_they_belong_to():
    assert "in their order" in moved("Free: 5 GB. Pro: 50 GB.", "Free: 50 GB. Pro: 5 GB.")
    assert moved("It costs $5 a month.", "It costs €5 a month.") and moved("Up to 5 GB.", "Up to 5 MB.") and moved("You save 10%.", "You save 10.")


DOCKER = Names(plans=("Personal", "Pro", "Team"), counted=(("pull", "pulls?|images?"), ("repository", "repos?|repositories")))
TELLS = "Unauthenticated users are limited to 100 pulls per 6 hours. Pro users have no pull rate limit, and their pulls are unlimited."
TEAM = "Docker Team has unlimited Docker Hub pulls with fair use."
BACK = withdrawn("The limits start on 1 April 2025.", [{"page": "Limits", "under": "Limits", "text": "They start on 1 April 2025."}], "28 January 2025", "27 March 2025")


@pytest.mark.parametrize("letter, old, new, why", [
    (TELLS, "Unauthenticated users", "Authenticated users", "You took out “Unauthenticated”"),
    (TELLS, "Unauthenticated users are", "People who are not signed in are", ""),
    (TELLS, "limited to 100", "limited to at least 100", "You added “at least”"),
    (TELLS, "limited to 100", "limited to more than 100", "You added “more than”"),
    (TELLS, "have no pull", "have a strict pull", "You took out “no”"),
    (TELLS, "have no pull", "have a", "You took out “no”"),
    (TELLS, "are unlimited", "were unlimited", "You wrote “were” where it said “are”"),
    (TELLS, "are unlimited", "will be unlimited", "You wrote “will” where it said “are”"),
    (TELLS, "100 pulls", "100 pushes", "You took out pulls"),
    (TELLS, "100 pulls", "100 image pulls", ""),
    (TELLS, "Pro users", "Team users", "You added Team"),
    (TELLS, "their pulls are unlimited", "their pulls really are unlimited", ""),
    (TELLS, "their pulls are unlimited", "their pulls lack unlimited", "You added “lack”"),
    (TELLS, "their pulls are unlimited", "their pulls are anything but unlimited", "You added “anything but”"),
    (TELLS, "their pulls are unlimited", "their pulls are almost unlimited", "You added “almost”"),
    (TELLS, "their pulls are unlimited", "they have to pay for pulls that are unlimited", "You added “pay”"),
    (TEAM, "unlimited Docker Hub pulls", "unlimited Docker Hub storage", "You took out pulls"),
    (TEAM, "unlimited Docker Hub pulls", "an unlimited pull rate on Docker Hub", ""),
    (TEAM, "Docker Team has", "On Docker Team, everybody has", ""),
    ("The plan is $9 a month.", "The plan is $9", "The plan costs $9", ""),
    (NEW, "is out of date, and I am sorry", "was wrong. Please excuse us", ""),
    (NEW, "You get 200", "You used to get 200", "You added “used to”"),  # was allowed: "get" is in no list of tenses, so the letter gave today's limit as an earlier one
    (NEW, "The page said 40 pulls per hour. It now says", "The page used to say 40 pulls per hour. It now says", ""),
    (NEW, "That is out of date, and I am sorry", "That used to be right, and I am sorry", ""),
    (NEW, "You get 200 pulls per 6 hours on Free.", "You get 200 pulls per 6 hours on Free. A token can be used to sign in, and your name is only used to count them.", ""),
    (NEW, "You get 200 pulls per 6 hours on Free.", "You get 200 pulls per 6 hours on Free. A token is often used to sign in, and gets used to count them while it is being used to pull.", ""),
    (TELLS, "are unlimited", "used to be unlimited", "You wrote “used to” where it said “are”"),
    (TELLS, "Pro users have no", "Only some Pro users have no", "You added “only some”"),
    (TELLS, "no pull rate limit", "only some pull rate limit", "You took out “no”"),
    (TELLS, "have no pull rate limit", "miss out on a pull rate limit", "You took out “no”"),
    ("The limit is not refused.", "not refused", "refused for only some", "You took out “not”"),
    ("There is no limit.", "is no limit", "is hardly a limit, so-called", "You added “so-called”"),
    ("Only some users get it.", "Only some users", "All users", "You took out “only some”"),
    (TEAM, "Docker Team has", "On Docker Team you miss out on the", "You added “miss out”"),
    (TEAM, "with fair use", "with so-called fair use", "You added “so-called”"),
    (BACK, "I can no longer stand behind that", "I still stand behind that", "You took out “no”"),
    (BACK, " Please do not rely on it.", "", "has to stay in it"),
    (BACK, "and I am sorry", "and we are very sorry", ""),
])  # fmt: skip
def test_the_few_words_that_turn_a_sentence_round_are_refused(letter, old, new, why):
    assert old in letter
    said = turned(letter, letter.replace(old, new, 1), DOCKER)
    assert why in said if why else said == ""


def test_a_live_desk_does_not_let_a_letter_lose_that_it_takes_an_answer_back(desk):  # noqa: F811
    """Such a letter holds no line, so the gate has nothing to read it against."""
    with desk() as client:
        mine(client)
        load(client, "2026.6.1")
        repair = client.store.one("select id, message from repairs where approval='waiting' order by id desc")
        client.store.write("update repairs set status='taken back', message=?, proof=json_set(proof, '$.lines', json('[]')) where id=?", BACK, repair["id"])
        for old, new in (("Please do not rely on it", "Please rely on it"), ("I can no longer stand behind that", "I still stand behind that")):
            refused = client.post(f"/api/approve/{repair['id']}", json={"message": BACK.replace(old, new)})
            assert refused.status_code == 400 and ("has to stay in it" in refused.json()["detail"] or "took out “no”" in refused.json()["detail"])
        assert client.store.one("select approval from repairs where id=?", repair["id"])["approval"] == "waiting"


def test_a_changed_message_claims_no_check_for_the_new_words():
    for words in (MESSAGE, MESSAGE.replace("I compared every", "We compared every")):
        assert "Before a person changed the wording of this message, " in signed(words) and "\n\nI compared every" not in signed(words)
    now = lambda end: signed(MESSAGE.split("\n\nI compared")[0] + "\n\n" + end).split("\n\n")[-1]  # noqa: E731
    assert now(APPROVED) == "Before a person changed the wording of this message, a program compared every figure with the page, and a second AI model read it. The person who changed it approved it as it is now."
    before = "A program compared every number, unit and name in this answer with these lines, a second AI model read it for missing conditions, and a person approved this message."
    assert now(before) == "Before a person changed the wording of this message, a program compared every number, unit and name in this answer with these lines, and a second AI model read it for missing conditions. The person who changed it approved it as it is now.", "older letters are in the ledgers people have"
    taken_back = "I have no better answer. Please do not rely on the old one."
    assert signed(taken_back) == f"{taken_back}\n\n{BY_HAND}"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_site_without_a_server_says_the_same_about_every_edit(tmp_path_factory):
    """Every edit on every waiting message, in the browser's script and in the program: the same refusal, or the same message."""
    here = tmp_path_factory.mktemp("edits")
    shutil.copyfile(DEMO, here / "demo.db")
    store, calls, ours = create(here / "demo.db", library="demo", recorded=True).state.store, [], []
    for row in store.rows("select r.id, r.status, r.message, r.proof, a.body from repairs r join answers a on a.id=r.answer where r.approval='waiting' and r.status in ('repaired', 'taken back') and r.id % 2=0"):  # half of them as they are written today
        proof, lines = json.loads(row["proof"]), json.loads(row["proof"])["lines"]
        said = Said(Stated(answer=answer_in(row["message"]), because=[1], changed=proof.get("changed") or ""), lines, None, [], 1, 1)
        now = withdrawn(answer_in(row["body"]), proof["was"], "10 February 2025", "23 December 2026") if row["status"] == "taken back" else corrected(said, proof["was"], "10 February 2025", "23 December 2026", old=answer_in(row["body"]))
        store.write("update repairs set message=? where id=?", now if row["id"] % 4 else now.replace(SENT, APPROVED), row["id"])  # some with the longer closing of older letters
    store.db.execute("pragma wal_checkpoint(truncate)")
    export(here / "site", here / "demo.db", DEMO.with_name("demo-traces.jsonl"), "https://putright.example")
    asides = ["\n\nBest wishes", "\n\nIt is 77 a day.", " Two hundred more.", " A dozen.", " 1M.", " 1,000,000", " Half of it.", " A token is being used to sign in, and is often used to pull.", " We used to say more.", " Nothing else has changed, have a good day."]
    for row in store.rows("select id, answer, message from repairs where approval='waiting' and status in ('repaired', 'taken back')"):
        text = row["message"]
        for new in {"", text.upper(), f"Hello Kim,\n\n{text}", f"Hello this limit is gone for Team. {text}", text.replace("I compared", "We compared"), text.replace("I told you", "we told you"), text.replace(' "', ' "By the way: ', 1), text.replace("I am sorry", "I am very sorry"), text.replace(" per 6 hours", " per hour"), text.replace("unlimited", "limited"), text.replace("unlimited", "anything but unlimited"), text.replace("unlimited", "to pay for unlimited"), text.replace("pull rate", "storage"), text.replace("pulls", "storage"), text.replace("2025", "2026"),
                    text.replace(" GB", " MB"), text.replace("> Docker", "> The Docker"), text.replace("\n>", "\n> Team: no limit.\n>", 1), text.replace("What changed", "What is new"), text.replace("\n", "\r\n"),
                    text.replace("You ", "You used to ", 1), text.replace("The page said", "The page used to say", 1), text.replace("That is out of date", "That used to be right"), text.replace("pulls", "so-called pulls"), text.replace("users", "only some users"), text.replace("no ", "only some "), text.replace(" with ", " and miss out on "), *(text + more for more in asides)}:  # fmt: skip
            if new.replace("\r\n", "\n") == text:
                continue
            calls += [(f"/api/approve/{row['id']}", {"message": new}), (f"/api/answer/{row['answer']}", None), ("/api/start-over", {})]
            try:
                if why := moved(text, new.replace("\r\n", "\n")) or turned(text, new.replace("\r\n", "\n"), LIBRARIES["demo"].names):  # as the desk asks before it approves
                    raise ValueError(why)
                ours.append(store.approve(row["id"], new)["message"])
                assert store.take_back(row["id"])
            except ValueError as why:
                ours.append(f"refused: {why}")
    done = in_the_browser(here / "site", calls)
    theirs = [f"refused: {said['refused']}" if "refused" in said else shown["repairs"][-1]["message"] for said, shown in zip(done[::3], done[1::3], strict=True)]
    waits = store.rows("select message from repairs where approval='waiting'")
    assert any("a person approved this message" in r["message"] for r in store.rows("select message from repairs")) and len(ours) > 12 * len(waits) and {x.startswith("refused: ") for x in ours} == {True, False}
    assert [(a, b) for a, b in zip(ours, theirs, strict=True) if a != b] == []
    assert any("Team" in a for a in ours if "refused: You added" in a) and any("“nothing”" in a for a in ours)


def test_taking_an_approval_back_leaves_everything_as_it_was(tmp_path):
    shutil.copyfile(DEMO, tmp_path / "demo.db")
    store = create(tmp_path / "demo.db", library="demo", recorded=True).state.store
    look = lambda r: (store.one(f"select {', '.join(CHANGES)} from answers where id=?", r["answer"]), store.one("select * from repairs where id=?", r["id"]), store.rows("select * from deliveries"))  # noqa: E731
    waits = store.rows("select id, answer from repairs where approval='waiting' and status in ('repaired', 'taken back')")
    assert len(waits) > 2
    for r in waits:
        before = look(r)
        store.approve(r["id"], before[1]["message"] + "\n\nBest wishes")
        assert look(r) != before and store.one("select json_extract(proof, '$.edited') as e from repairs where id=?", r["id"])["e"] == 1
        assert store.take_back(r["id"])
        answer, repair, sent = look(r)
        assert json.loads(repair["proof"]) == json.loads(before[1]["proof"]) | {"undone": True}, "a mark, so that it is not approved with many others the next time"
        assert (answer, repair | {"proof": before[1]["proof"]}, sent) == before and not store.take_back(r["id"])
    assert store.one("select count(*) as n from events where kind='undone'")["n"] == len(waits)


def test_a_live_desk_lets_the_gate_read_changed_words(desk):  # noqa: F811
    """Another plan is wrong without a new figure."""
    with desk() as client:
        mine(client)
        load(client, "2026.6.1")
        repair = client.store.one("select id, message from repairs where approval='waiting' order by id desc")
        said = next(p for p in repair["message"].split("\n\n") if p.startswith("The Free"))
        assert said in answer(repair["message"])
        refused = client.post(f"/api/approve/{repair['id']}", json={"message": repair["message"].replace(said, said.replace("Free", "Team"), 1)})
        assert refused.status_code == 400 and refused.json()["detail"].startswith("The check says about your wording: ")
        hidden = client.post(f"/api/approve/{repair['id']}", json={"message": repair["message"].replace("and I am sorry.", "and I am sorry. This is about the Team plan.", 1)})
        assert hidden.status_code == 400 and "Team" in hidden.json()["detail"], "the opening sentence is read as well"
        greeted = client.post(f"/api/approve/{repair['id']}", json={"message": repair["message"].replace(said, "Hello Ann. " + said, 1)})
        assert greeted.json() == {"approval": "approved", "answers": 1}


def test_an_approval_cannot_be_undone_while_its_answer_is_tested(desk, folder, monkeypatch):  # noqa: F811
    """The result would belong to words that are no longer stored, and the corrected answer would be lost."""
    (folder / "2026-09-01").mkdir()
    (folder / "2026-09-01" / "prices.md").write_text(page(5, price=15), encoding="utf-8")
    inside, go, real = threading.Event(), threading.Event(), engine.check_answer

    def slow(answer, lab, known=None):
        if lab.version == "2026.9.1":
            inside.set()
            go.wait(20)
        return real(answer, lab, known)

    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        monkeypatch.setattr(engine, "check_answer", slow)
        client.post("/api/release", json={"version": "2026.9.1"}).raise_for_status()
        assert inside.wait(20)
        refused = client.post("/api/undo/1")
        go.set()
        quiet(client)
        assert refused.status_code == 409 and "tested right now" in refused.json()["detail"]
        assert client.store.one("select approval from repairs where id=1")["approval"] == "approved"


def test_undoing_a_decline_asks_again_who_wants_to_hear(desk):  # noqa: F811
    with desk() as client:
        mine(client)
        load(client, "2026.6.1")
        client.post("/api/decline/1").raise_for_status()
        client.post("/api/stay/mine").raise_for_status()  # "I am staying on this release"
        assert client.post("/api/undo/1").json() == {"approval": "waiting", "answers": 1}
        assert client.store.one("select action from repairs where id=1")["action"] == "correct quietly"


def test_a_decline_stays_once_a_person_called_the_answer_right(tmp_path):
    shutil.copyfile(DEMO, tmp_path / "demo.db")
    store = create(tmp_path / "demo.db", library="demo", recorded=True).state.store
    row = store.one("select id, answer from repairs where approval='waiting' order by id")
    store.decline(row["id"])
    kept = store.one("select check_data from answers where id=?", row["answer"])["check_data"]
    store.write("update answers set check_data=json_set(check_data, '$.by_hand', ?) where id=?", store.get("release"), row["answer"])
    assert not store.wait_again(row["id"])
    store.write("update answers set check_data=? where id=?", kept, row["answer"])
    assert store.wait_again(row["id"])
