"""The example for a bot that already exists: no letter gets lost or goes out twice, whatever stops in the middle, and the bot keeps what is right in its answers. No model and no network."""
import json

import httpx
import pytest
from test_for_the_bot import approve_all
from test_handover import asked, desk, example_bot, folder, given, quiet  # noqa: F401

TEN, FIVE = "The Free plan allows 10 exports per day.", "The Free plan allows 5 exports per day."
HOW = "How many exports?"


@pytest.fixture
def letter(desk, monkeypatch):  # noqa: F811
    """The bot told user-42 something that is out of date, and the letter about it is approved."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "user-42")]).raise_for_status()
        quiet(client)
        approve_all(client)
        bot = example_bot()
        monkeypatch.setattr(bot, "putright", client)
        monkeypatch.setattr(bot, "answers", {HOW: TEN})
        yield client, bot


def never(*_):
    raise AssertionError("a second letter")


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit, ConnectionError])
def test_a_letter_that_was_stopped_goes_out_with_the_next_call(letter, tmp_path, stop):
    client, bot = letter
    saved, sent = tmp_path / "bot.json", []

    def stopped(*_):
        raise stop

    with pytest.raises(stop):
        bot.collect(stopped, saved)
    assert bot.answers == {HOW: FIVE}, "the bot says the new answer already"
    bot.collect(lambda *one: sent.append(one), saved)
    assert [who for who, _ in sent] == ["user-42"] and "5 exports" in sent[0][1] and bot.answers == {HOW: FIVE}
    bot.collect(never, saved)
    assert client.store.one("select sent_by from deliveries")["sent_by"] == "bot"


def test_a_reply_that_is_lost_on_the_way_loses_no_letter(letter, tmp_path, monkeypatch):
    client, bot = letter
    saved, sent, post = tmp_path / "bot.json", [], client.post

    def lost(*what, **more):
        post(*what, **more)
        raise httpx.ReadTimeout("the server has written it down, and the bot never hears of it")

    monkeypatch.setattr(client, "post", lost)
    with pytest.raises(httpx.ReadTimeout):
        bot.collect(never, saved)
    monkeypatch.setattr(client, "post", post)
    bot.collect(lambda *one: sent.append(one), saved)
    bot.collect(never, saved)
    assert len(sent) == 1


def test_a_letter_that_the_helpdesk_took_meanwhile_is_left_to_it(letter, tmp_path):
    client, bot = letter

    def fails(*_):
        raise ConnectionError

    with pytest.raises(ConnectionError):
        bot.collect(fails, tmp_path / "bot.json")
    bot.mine(1, sent=False)
    assert client.post("/api/sent", json={"numbers": [1], "channel": "helpdesk"}).json()["yours"] == [1]
    bot.collect(never, tmp_path / "bot.json")
    assert client.store.one("select sent_by from deliveries")["sent_by"] == "helpdesk"


def test_an_answer_that_was_replaced_is_not_replaced_again(monkeypatch, tmp_path):
    """The new answer may hold the old one. The second try after a failed letter must not put it in twice."""
    bot, long = example_bot(), f"{TEN} On Pro it is 100."
    change = {"number": 1, "person": "ann", "message": "New.", "send": True, "question": HOW, "old_answer": TEN, "new_answer": long, "part": ""}
    reply = lambda url, **_: httpx.Response(200, json=[change], request=httpx.Request("GET", "http://putright" + url))  # noqa: E731
    claimed = lambda url, json: httpx.Response(200, json={"yours": json["numbers"]}, request=httpx.Request("POST", "http://putright" + url))  # noqa: E731
    monkeypatch.setattr(bot, "putright", type("Client", (), {"get": staticmethod(reply), "post": staticmethod(claimed)}))
    monkeypatch.setattr(bot, "answers", {HOW: TEN})

    def fails(*_):
        raise ConnectionError

    for _ in range(2):
        with pytest.raises(ConnectionError):
            bot.collect(fails, tmp_path / "bot.json")
    assert bot.answers == {HOW: long}


def test_the_corrected_answers_outlive_the_program(letter, tmp_path):
    _, bot = letter
    bot.collect(lambda *_: None, tmp_path / "bot.json")
    assert json.loads((tmp_path / "bot.json").read_text(encoding="utf-8")) == {"done": 1, "sending": 0, "answers": {HOW: FIVE}} and [f.name for f in tmp_path.glob("bot.*")] == ["bot.json"]


def test_started_again_and_again_it_writes_to_a_person_once(letter, tmp_path, monkeypatch, capsys):
    """As a program of its own each time, with approvals between. The third start gave the old answer again, and a day later the same person got a second letter."""
    import runpy
    from pathlib import Path

    client, _ = letter
    client.store.write("delete from deliveries")
    client.store.write("update repairs set approval='declined'")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(httpx, "Client", lambda **_: client)
    shown = []
    for _ in range(4):
        code = (Path(__file__).parents[1] / "examples" / "your_bot.py").read_text(encoding="utf-8")
        assert code.count("How many images can I pull with a free account?") == 1 and code.count("Signed in with a free account, you can pull 40 images per hour.") == 1
        (tmp_path / "bot.py").write_text(code.replace("How many images can I pull with a free account?", HOW).replace("Signed in with a free account, you can pull 40 images per hour.", TEN), encoding="utf-8")
        runpy.run_path(str(tmp_path / "bot.py"), run_name="__main__")
        shown.append(capsys.readouterr().out)
        quiet(client)
        approve_all(client)
    assert ["To user-42:" in s for s in shown] == [False, True, False, False]
    assert ["10 exports" in s.split("To user-42")[0] for s in shown] == [True, True, False, False], "from the third start on the bot says the new answer"
    assert "'taken': 1" in shown[0], "what the server answered is shown, so that nobody wonders why the desk is empty"


LONG = "Exports are CSV files. You get 10 a day. They stay for a week."


@pytest.mark.parametrize(("part", "new", "stays"), [
    ("You get 10 a day.", "", "Exports are CSV files. They stay for a week."),
    ("They stay for a week.", "", "Exports are CSV files. You get 10 a day."),
    ("Exports are CSV files.\nThey stay for a week.", "Exports are XML files and stay for a month.", "Exports are XML files and stay for a month. You get 10 a day."),
    ("You get 10 a day.\nThey stay for a week.", "", "Exports are CSV files."),
    ("You get 10 a day.", "You get 5 a day.", "Exports are CSV files. You get 5 a day. They stay for a week."),
    ("words that are nowhere in it", "", ""),
    ("", "", ""),
])  # fmt: skip
def test_what_is_right_in_a_longer_answer_stays(monkeypatch, part, new, stays):
    bot = example_bot()
    monkeypatch.setattr(bot, "answers", {HOW: LONG, "Anything else?": "Yes."})
    bot.replace(HOW, LONG, new, part)
    assert bot.answers == {HOW: stays, "Anything else?": "Yes."}
