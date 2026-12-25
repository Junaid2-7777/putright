"""Ten customers with different histories, from the first correction to the third: what each of them reads, and what the bot says after it. No model and no network."""
import shutil

import pytest
from test_handover import asked, desk, example_bot, folder, load, more_versions, page, quiet  # noqa: F401
from test_owed import SILENT
from test_who_hears import DAYS_AGO

from putright import engine, facts, tie
from putright.decide import TELL

WHOLE = facts.correct
FIRST, SECOND, THIRD, FOURTH = (DAYS_AGO(n) for n in (500, 20, 10, 5))
GONE = SILENT.replace("$12", "$15")


class Bot:
    """It takes the changes along, asks before it sends each letter, and writes down what everybody read."""

    def __init__(self, client, answers):
        self.client, self.read, self.seen, self.bot = client, {}, 0, example_bot()
        self.bot.answers = answers

    def collect(self, fails=()):
        for change in self.client.get("/api/corrections", params={"after": self.seen}).json():
            self.seen = change["number"]
            self.bot.replace(change["question"], change["old_answer"], change["new_answer"], change["part"])
            if change["send"] and self.client.post("/api/sent", json={"numbers": [change["number"]], "channel": "bot"}).json()["yours"]:
                if change["person"] in fails:
                    self.client.post("/api/sent", json={"numbers": [change["number"]], "channel": "bot", "sent": False}).raise_for_status()
                else:
                    self.read.setdefault(change["person"], []).append(change["message"])


@pytest.fixture
def ten(folder, desk, monkeypatch):  # noqa: F811
    """Exports went from 10 to 5 and the price from $12 to $15. Then the page is silent about exports, and in the end it says 8."""
    for old in ("2026-01-05", "2026-06-01"):
        shutil.rmtree(folder / old)
    more_versions(folder, (FIRST, page(10)), (SECOND, page(5, 15)), (THIRD, GONE), (FOURTH, page(8, 15)))

    async def state(question, there, watch=None, old="", *_, **__):
        said = next((s for s in there.statements() if ("costs" if "cost" in question else "allows") in s.text), None)
        if not said:
            return facts.Said(facts.CannotSay(off_topic=False, reason="The pages do not say it."), [], None, [], 1, 1, settled=True, why="silent")
        return facts.Said(facts.Stated(answer=said.text, because=[1], changed="The number."), [{"page": said.page, "under": said.under, "text": said.text}], None, [], 1, 1)

    async def reader(name, rules, prompt, kind, model_name):
        said = prompt.split("<answer>\n")[1].split("\n")[0]
        number = next(x for x in prompt.split("<lines>\n")[1].split("\n") if ("costs" if "costs" in said else "allows") in x)
        found = {"because": [int(number[1 : number.index("]")])]}
        return tie.Parts(facts=[tie.Part(said=said, **found)]) if kind is tie.Parts else tie.Found(**found, problem="")

    async def nothing(*_, **__):
        return None

    async def not_anew(*_, **__):
        return [], None, []

    monkeypatch.setattr(tie, "_ask", reader)
    monkeypatch.setattr(engine, "correct", WHOLE)
    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "_ask", nothing)
    monkeypatch.setattr(facts, "_look_again", not_anew)
    with desk() as client:
        yield client


def short(letter):
    """How it begins and what it says now."""
    first, now = letter.split("\n\n")[:2]
    return first[first.index(" I ") + 1 :], now if now.startswith("The Free plan") or now.startswith("The Pro plan") else ""


TEN, FIVE, EIGHT = (f"The Free plan allows {n} exports per day." for n in (10, 5, 8))
FIRST_LETTER = (f'I told you: "{TEN}" That is out of date, and I am sorry.', FIVE)
NO_MORE = "I can no longer stand behind that, and I am sorry. Please do not rely on it."
AT_LAST = "Later I took that back and had no better answer. The pages give one now."
AS_TOLD, AS_CORRECTED = f'I told you: "{TEN}"', f'I answered you. My correction said: "{FIVE}"'
THREE = [FIRST_LETTER, (f"{AS_CORRECTED} {NO_MORE}", ""), (f"{AS_CORRECTED} {AT_LAST}", EIGHT)]
ONLY_THE_LAST_TWO = [(f"{AS_TOLD} {NO_MORE}", ""), (f"{AS_TOLD} {AT_LAST}", EIGHT)]
GETS = {
    "ann": THREE,  # the conversation is open
    "bob": [],  # closed more than a year ago
    "cat": [FIRST_LETTER],  # closed two months ago, and the figure is lower now. That no page gives one any more is no lower figure
    "dan": [('I told you: "The Pro plan costs $12 per month." That is out of date, and I am sorry.', "The Pro plan costs $15 per month.")],  # closed two months ago, and it is about money
    "eve": [],  # stays on the old release
    "fay": ONLY_THE_LAST_TWO,  # sending the first letter failed, so no later one speaks of it
    "gus": ONLY_THE_LAST_TWO,  # a person chose to write no letter about the first correction
    "hal": ONLY_THE_LAST_TWO,  # the first approval was undone
    "ida": THREE[1:],  # the helpdesk sent the first one from the file
    "joy": [FIRST_LETTER],  # closed more than a year ago, and a person chose to tell them anyway
}


def test_what_each_of_ten_customers_gets(ten):
    client, everybody = ten, list(GETS)
    version = lambda day: ".".join(str(int(x)) for x in day.split("-"))  # noqa: E731
    ago = {"bob": 400, "joy": 400}
    given = [{"person": who, "date": DAYS_AGO(ago.get(who, 60)), "open": who not in ("bob", "cat", "dan", "joy"), "question": f"What does Pro cost for {who}?" if who == "dan" else f"How many exports does {who} have?",
              "answer": "The Pro plan costs $12 per month." if who == "dan" else TEN} for who in everybody]  # fmt: skip
    card = lambda who: client.store.one("select r.* from repairs r join answers a on a.id=r.answer where a.person=? order by r.id desc", who)  # noqa: E731

    def approve(*who):
        for one in who:
            if card(one)["approval"] == "waiting":
                client.post(f"/api/approve/{card(one)['id']}", json={}).raise_for_status()

    bot = Bot(client, {x["question"]: x["answer"] for x in given})
    client.post("/api/answers", json=given).raise_for_status()
    quiet(client)
    client.store.write("update answers set stays_on_old=1 where person='eve'")

    load(client, version(SECOND))
    assert {who for who in everybody if card(who)["action"] == TELL} == set(everybody) - {"bob", "eve", "joy"}
    client.post(f"/api/who/{card('gus')['id']}", json={"tell": False}).raise_for_status()
    client.post(f"/api/who/{card('joy')['id']}", json={"tell": True}).raise_for_status()
    approve("ida")
    client.get("/api/outbox.csv").raise_for_status()
    (file,) = client.get("/api/desk").json()["files"]
    assert client.post(f"/api/file/{file['id']}/sent", json={}).json() == {"letters": 1, "others": []}
    approve(*everybody)
    client.post(f"/api/undo/{card('hal')['id']}", json={}).raise_for_status()
    bot.collect(fails=("fay",))
    assert set(bot.read) == {"ann", "cat", "dan", "joy"}

    load(client, version(THIRD))
    approve(*everybody)
    waits = {"ann", "fay", "gus", "hal", "ida"}
    owed = lambda: {o["person"]: bool(o["told"]) for o in client.get("/api/desk").json()["owed"]}  # noqa: E731
    assert owed() == dict.fromkeys(waits, False), "approved, and no bot has taken it along yet"
    bot.collect()
    assert owed() == dict.fromkeys(waits, True)

    load(client, version(FOURTH))
    approve(*everybody)
    bot.collect()
    assert {who: [short(x) for x in bot.read.get(who, [])] for who in everybody} == GETS and owed() == {}
    says = {who: said for who, said in zip(everybody, bot.bot.answers.values(), strict=True)}
    assert says == dict.fromkeys(waits, EIGHT) | dict.fromkeys(("bob", "cat", "eve", "joy"), "") | {"dan": "The Pro plan costs $15 per month."}, "no old figure is left in the bot"
    seen = {k: len(v) for k, v in bot.read.items()}
    bot.seen = 0
    bot.collect()
    assert {k: len(v) for k, v in bot.read.items()} == seen, "a bot that starts from the beginning again sends nothing twice"
