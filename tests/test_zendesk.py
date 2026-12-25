"""From a ticket to a letter and back to the ticket: once, whatever stops in the middle. Zendesk is a stand-in on this computer, see zendesk_stand_in.py. No model and no network."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread

import pytest
import uvicorn
from test_for_the_bot import approve_all, rows
from test_handover import asked, desk, folder, given, quiet  # noqa: F401
from zendesk_stand_in import CLIENT, SECRET, Zendesk, plain

HOW, TEN = "How many exports?", "The Free plan allows 10 exports per day."
FILE = Path(__file__).parents[1] / "examples" / "zendesk.py"


def example():
    made = importlib.util.spec_from_file_location("zendesk_example", FILE)
    module = importlib.util.module_from_spec(made)
    made.loader.exec_module(module)
    return module


@pytest.fixture
def zendesk():
    there = Zendesk()
    yield there
    there.close()


@pytest.fixture
def start(desk, zendesk, monkeypatch, tmp_path):  # noqa: F811
    """Runs the program as often as a test likes, each time from the beginning, against one Putright and one Zendesk."""
    monkeypatch.chdir(tmp_path)
    for name, value in (("URL", zendesk.url), ("CLIENT_ID", CLIENT), ("CLIENT_SECRET", SECRET)):
        monkeypatch.setenv(f"ZENDESK_{name}", value)
    with desk(on="2026.6.1") as client:

        def run(*said, change=lambda program: None):
            program = example()
            program.putright, program.paused = client, []
            program.time = type("Clock", (), {"sleep": program.paused.append})
            change(program)
            program.main([*said])
            return program

        run.client = client
        yield run


@pytest.fixture
def approved(start, zendesk):
    """Two people read 10 on their tickets, and nobody closed them. The page says 5 by now, and a person approved both letters."""
    zendesk.ticket(41, 7, (7, HOW), (9, TEN), status="open")
    zendesk.ticket(42, 8, (8, "How many exports a day?"), (9, "One moment please.", False), (9, TEN), status="pending")
    start("--take", "2026-01-01")
    quiet(start.client)
    approve_all(start.client)
    return start


def letter(client, ticket):
    return client.store.one("select d.* from deliveries d join repairs r on r.id=d.repair join answers a on a.id=r.answer where a.ticket=?", str(ticket))


# The number of the ticket


def test_the_number_of_the_ticket_travels_from_the_export_to_the_letter(start, zendesk, tmp_path):
    ticket = zendesk.ticket(41, 7, (7, HOW), (9, TEN), status="open") | {"comments": zendesk.comments(41)}
    (tmp_path / "export.json").write_text(json.dumps({"ticket": ticket}), encoding="utf-8")
    start("--take", "export.json")
    quiet(start.client)
    approve_all(start.client)
    assert [(r["ticket"], r["person"], r["send"]) for r in rows(start.client)] == [("41", "7", True)]
    assert start.client.get("/api/outbox.csv").text.splitlines()[0].endswith(",sent_by,ticket")


# Posting


def test_without_send_nothing_is_posted_and_nothing_changes(approved, zendesk, capsys):
    approved()
    said = capsys.readouterr().out
    assert "On ticket 41:" in said and "5 exports" in said and "Nothing was posted. With --send 2 of 2 letters would be." in said
    assert {method for method, path in zendesk.asked if path != "/oauth/tokens"} == {"GET"}
    assert all(d["collected"] is None and not d["sent_by"] for d in approved.client.store.rows("select collected, sent_by from deliveries")) and not Path("zendesk-posted.db").exists()


def test_a_letter_stands_on_its_own_ticket_once_and_word_for_word(approved, zendesk, capsys):
    message = letter(approved.client, 41)["message"]
    approved("--send")
    assert "Posted 2 of 2 letters." in capsys.readouterr().out
    assert zendesk.comments(41)[-1]["public"] and "10 exports" in message
    squeezed = lambda text: re.sub(r"\s+", " ", re.sub(r"(?m)^> ?", "", text)).strip()  # noqa: E731
    assert [squeezed(r) for r in zendesk.replies(41)] == [squeezed(message)] and len(zendesk.replies(42)) == 1
    for _ in range(2):
        approved("--send")
        assert "Posted 0 of 0 letters." in capsys.readouterr().out
        Path("zendesk-posted.db").unlink()  # nothing depends on this file
    assert len(zendesk.replies(41)) == len(zendesk.replies(42)) == 1
    assert {d["sent_by"] for d in approved.client.store.rows("select sent_by from deliveries")} == {"zendesk"}


def test_nothing_of_a_letter_is_lost_in_html():
    said = 'Use `<name>` and {{ticket.id}} & "x" < 3.\n\n> The page: a <b> c\n>\n> Second {{line}}\n\n```python\nif a < b:\n\n    print("{{x}}")\n```\n\nBye'
    made = example().as_html(said)
    assert made == ('<p>Use <code>&lt;name&gt;</code> and <code>{{ticket.id}}</code> &amp; "x" &lt; 3.</p><blockquote>The page: a &lt;b&gt; c<br><br>Second <code>{{line}}</code></blockquote>'
                    '<pre><code>if a &lt; b:\n\n    print("{{x}}")</code></pre><p>Bye</p>')  # fmt: skip


def test_what_we_say_below_a_quotation_is_not_part_of_it():
    assert example().as_html("> 10 exports\nThat is out of date:\n> 5 exports") == "<blockquote>10 exports</blockquote><p>That is out of date:</p><blockquote>5 exports</blockquote>"
    assert example().as_html("```c++\na < b;\n```\n\nUse {% raw %}.") == "<pre><code>a &lt; b;</code></pre><p>Use <code>{% raw %}</code>.</p>"


def stopped(program):
    """The program is stopped the moment after Zendesk took the reply."""
    whole = program.post

    def post(*what):
        whole(*what)
        raise KeyboardInterrupt

    program.post = post


def never(*_):
    raise AssertionError("asked Zendesk to post")


def stopped_before(program):
    def post(*_):
        raise KeyboardInterrupt

    program.post = post


@pytest.mark.parametrize("lost", [False, True])
@pytest.mark.parametrize(("change", "there"), [(stopped, 1), (stopped_before, 0)])
def test_a_run_that_was_stopped_sends_nothing_twice_and_loses_nothing(approved, zendesk, change, there, lost):
    """Also if the small file is gone, because the letters that were claimed are looked up on Zendesk. One that is not there may be in the hands of another computer just now, so then it waits for one more run."""
    with pytest.raises(KeyboardInterrupt):
        approved("--send", change=change)
    assert len(zendesk.replies(41)) == there and letter(approved.client, 41)["sent_by"] == "zendesk"
    if lost:
        Path("zendesk-posted.db").unlink()
        approved("--send")
        assert len(zendesk.replies(41)) == there
    approved("--send")
    assert len(zendesk.replies(41)) == len(zendesk.replies(42)) == 1


def test_a_program_that_is_killed_sends_nothing_twice(approved, zendesk, tmp_path):
    """As a program of its own against two real servers. It ends the moment after Zendesk took the reply, and before it hears of it."""
    server = uvicorn.Server(uvicorn.Config(approved.client.app, port=0, log_level="error", lifespan="off"))
    Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    there = {"PUTRIGHT": f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}", "PUTRIGHT_BOT_KEY": approved.client.app.state.bot_key}
    begin = lambda: subprocess.Popen([sys.executable, str(FILE), "--send"], cwd=tmp_path, env=os.environ | there, stdout=subprocess.PIPE, encoding="utf-8")  # noqa: E731
    first = begin()

    def kill(_):
        first.kill()
        first.wait()
        return "break after"

    zendesk.trouble = [kill]
    first.communicate(timeout=60)
    assert len(zendesk.replies(41)) == 1 and zendesk.replies(42) == [] and letter(approved.client, 41)["sent_by"] == "zendesk"
    second = begin()
    assert "On ticket 42.\nPosted 1 of 1 letters." in second.communicate(timeout=60)[0]
    server.should_exit = True
    assert len(zendesk.replies(41)) == len(zendesk.replies(42)) == 1


def test_a_new_key_for_the_bot_sends_nothing_again(approved, zendesk, desk, monkeypatch):  # noqa: F811
    approved("--send")
    Path("zendesk-posted.db").unlink()
    monkeypatch.setenv("PUTRIGHT_BOT_KEY", "another")
    with desk() as again:
        assert again.app.state.bot_key == "another"
        approved("--send", change=lambda program: setattr(program, "putright", again))
    assert len(zendesk.replies(41)) == len(zendesk.replies(42)) == 1


@pytest.mark.parametrize(("trouble", "at_once"), [("break after", 1), ("break before", 0), ("500", 0)])
def test_a_connection_that_breaks_off_leaves_one_reply(approved, zendesk, capsys, trouble, at_once):
    zendesk.trouble = [trouble]
    approved("--send")
    assert len(zendesk.replies(41)) == at_once and len(zendesk.replies(42)) == 1
    assert ("Not on ticket 41: Zendesk broke off" in capsys.readouterr().out) == (not at_once)
    assert letter(approved.client, 41)["sent_by"] == "zendesk", "nobody else may send it before that is clear"
    approved("--send")
    assert len(zendesk.replies(41)) == len(zendesk.replies(42)) == 1


def test_it_waits_as_long_as_zendesk_says(approved, zendesk):
    zendesk.trouble, zendesk.trouble_reading = ["429", "429"], ["503"]
    assert approved("--send").paused == [7, 93, 93]
    assert len(zendesk.replies(41)) == len(zendesk.replies(42)) == 1


def test_a_page_that_changes_while_we_wait_stops_the_letter(approved, zendesk, capsys):
    """Zendesk may ask for a pause of minutes after the letter was claimed. Then it is claimed once more."""
    zendesk.trouble = ["429"]
    news = lambda _: approved.client.store.write("update answers set status='broken' where ticket='41'")  # noqa: E731
    approved("--send", change=lambda program: setattr(program.time, "sleep", news))
    assert "Not on ticket 41: another channel has it, or the page has changed since." in capsys.readouterr().out
    assert zendesk.replies(41) == [] and not letter(approved.client, 41)["sent_by"] and len(zendesk.replies(42)) == 1


def test_a_zendesk_that_stays_busy_gives_the_letter_back(approved, zendesk, capsys):
    zendesk.trouble = ["429"] * 10
    approved("--send")
    assert "Not on ticket 41: Zendesk is too busy. The next run tries again." in capsys.readouterr().out and not letter(approved.client, 41)["sent_by"]


def test_notes_of_another_ledger_give_no_letter_back(approved, zendesk):
    """Somebody tried it in a sandbox first, and that run was stopped. The numbers of the letters begin with 1 in every ledger."""
    number = letter(approved.client, 41)["id"]
    approved.client.post("/api/sent", json={"numbers": [number], "channel": "zendesk"}).raise_for_status()
    program = example()
    notes = program.open_notes(program.NOTES)
    notes.execute("insert into letters values ('1-2026-01-01T00:00:00+00:00', ?, '42', 0)", (number,))
    program.putright = approved.client
    program.sign_in("tickets:read")
    program.settle(notes)
    assert notes.execute("select number, ticket, posted from letters").fetchall() == [(number, "41", 0)] and letter(approved.client, 41)["sent_by"] == "zendesk"
    notes.close()


def test_a_reply_that_came_in_between_is_seen_before_ours(approved, zendesk):
    """The customer writes while we do. Zendesk answers 409, and we look at the ticket once more."""
    zendesk.trouble = [lambda ticket: ticket.update(updated_at=zendesk.now())]
    approved("--send")
    assert len(zendesk.replies(41)) == 1 and [m for m, path in zendesk.asked if path.endswith("/41") and m == "PUT"] == ["PUT", "PUT"]


def test_two_runs_on_two_computers_post_one_reply(approved, zendesk):
    """Both have read the ticket, and the other one is faster."""

    def other(ticket):
        repair = letter(approved.client, 41)["repair"]
        sign = example().mark(next(r for r in rows(approved.client) if r["repair"] == repair))
        zendesk.update(41, {"comment": {"html_body": "The same letter.", "public": True}, "metadata": {"putright": sign}})

    zendesk.trouble = [other]
    approved("--send")
    assert zendesk.replies(41) == ["The same letter."]


def test_a_second_run_on_this_computer_stops(approved, zendesk):
    program = example()
    notes = program.open_notes(program.NOTES)
    with pytest.raises(SystemExit, match="Another run is still at work"):
        approved("--send")
    notes.close()
    assert zendesk.replies(41) == []
    approved("--send")
    assert len(zendesk.replies(41)) == 1


# What cannot be posted


def test_a_closed_ticket_keeps_its_letter_for_another_way(approved, zendesk, capsys):
    zendesk.tickets[41]["status"] = "closed"
    approved()
    assert "Not ready for ticket 41: the ticket is closed" in capsys.readouterr().out
    approved("--send")
    assert "Not on ticket 41: the ticket is closed" in capsys.readouterr().out and len(zendesk.replies(42)) == 1
    number = letter(approved.client, 41)["id"]
    assert approved.client.post("/api/sent", json={"numbers": [number], "channel": "bot"}).json()["yours"] == [number]


def test_a_ticket_that_closes_at_the_last_moment_gives_its_letter_back(approved, zendesk, capsys):
    zendesk.trouble = [lambda ticket: ticket.update(status="closed")]
    approved("--send")
    assert "Not on ticket 41: Zendesk does not take it: 422 Record validation errors Status: closed prevents ticket update." in capsys.readouterr().out
    assert letter(approved.client, 41)["sent_by"] == "" and letter(approved.client, 41)["unsent"] == 1


@pytest.mark.parametrize("trouble", [[], ["break after"]])
def test_a_follow_up_is_opened_once_and_never_taken_for_an_answer(approved, zendesk, trouble):
    zendesk.tickets[41]["status"], zendesk.trouble = "closed", trouble
    for _ in range(2):
        approved("--send", "--follow-up")
    (new,) = zendesk.tickets[41]["followup_ids"]
    assert zendesk.tickets[new]["requester_id"] == 7 and "5 exports" in zendesk.replies(new)[0] and sorted(zendesk.tickets) == [41, 42, new]
    before = approved.client.store.one("select count(*) as n from answers")["n"]
    approved("--take", "2026-01-01")
    assert approved.client.store.one("select count(*) as n from answers")["n"] == before


def test_a_wrong_key_changes_nothing(approved, zendesk, monkeypatch):
    monkeypatch.setenv("ZENDESK_CLIENT_SECRET", "wrong")
    with pytest.raises(SystemExit, match="does not let this program in: 401 Client authentication failed. Look at ZENDESK_CLIENT_ID"):
        approved("--send")
    assert not zendesk.replies(41) and not letter(approved.client, 41)["sent_by"]
    monkeypatch.delenv("ZENDESK_CLIENT_SECRET")
    with pytest.raises(SystemExit, match="Set ZENDESK_URL"):
        approved("--send")
    monkeypatch.setenv("ZENDESK_CLIENT_SECRET", SECRET)
    monkeypatch.setenv("ZENDESK_URL", "http://example.com")
    with pytest.raises(SystemExit, match="https://"):
        approved("--send")


def test_a_key_that_may_only_read_gives_the_letter_back(approved, zendesk, capsys):
    def only_reads(program):
        whole = program.sign_in
        program.sign_in = lambda scope: whole("tickets:read")

    approved("--send", change=only_reads)
    assert "Not on ticket 41: Zendesk does not take it: 403" in capsys.readouterr().out and not letter(approved.client, 41)["sent_by"]


def test_a_letter_about_a_chat_needs_another_way(approved, zendesk, capsys):
    """Nobody would notice if it never arrived."""
    zendesk.tickets[41] |= {"from_messaging_channel": True, "status": "closed"}
    approved("--send", "--follow-up")
    assert "Not on ticket 41: it was a chat" in capsys.readouterr().out and sorted(zendesk.tickets) == [41, 42]


def test_a_letter_that_zendesk_would_cut_needs_another_way(approved, zendesk, capsys):
    approved.client.store.write("update deliveries set message=message || ? where id=?", "\n\n" + "\u0939" * 25_000, letter(approved.client, 41)["id"])
    approved("--send")
    assert "Not on ticket 41: it is longer than Zendesk takes" in capsys.readouterr().out and not zendesk.replies(41) and len(zendesk.replies(42)) == 1


def test_a_letter_never_goes_to_somebody_elses_ticket(approved, zendesk, capsys):
    """A ledger may hold numbers of another helpdesk, and a ticket may have been given to somebody else."""
    zendesk.tickets[41]["requester_id"] = 8
    del zendesk.tickets[42]
    approved("--send")
    said = capsys.readouterr().out
    assert "Not on ticket 41: the ticket belongs to somebody else than the letter." in said and "Not on ticket 42: Zendesk has no such ticket any more." in said
    assert not zendesk.replies(41) and not letter(approved.client, 41)["sent_by"]


def test_a_person_that_an_export_calls_by_address_is_found(start, zendesk):
    zendesk.ticket(41, 7, (7, HOW), (9, TEN), status="open")
    start.client.post("/api/answers", json=[given(10, "Person-7@example.com", ticket="41")]).raise_for_status()
    quiet(start.client)
    approve_all(start.client)
    start("--send")
    assert len(zendesk.replies(41)) == 1


def test_what_the_bot_has_or_names_no_ticket_is_left_to_it(approved, zendesk, capsys):
    number = letter(approved.client, 41)["id"]
    whole = lambda program: setattr(program, "find", lambda *a, find=program.find: approved.client.post("/api/sent", json={"numbers": [number], "channel": "bot"}) and find(*a))  # noqa: E731
    approved.client.post("/api/answers", json=[given(10, "eve", question="How many exports are there?")]).raise_for_status()
    quiet(approved.client)
    approve_all(approved.client)
    approved("--send", change=whole)
    said = capsys.readouterr().out
    assert "Left alone, because they name no ticket: 1." in said and "Not on ticket 41: it was changed or taken back" in said and not zendesk.replies(41) and len(zendesk.replies(42)) == 1


# Taking over


def test_the_tickets_of_an_ai_agent_come_through_the_api_and_take_no_reply(start, zendesk, capsys):
    """Zendesk leaves them out of its export. An answer that stands there can be watched, and the letter needs another way."""
    zendesk.page = 1
    zendesk.ticket(41, 7, (7, HOW), (99, TEN), status="open", support_type="ai_agent")
    zendesk.ticket(42, 8, (8, HOW), (9, "I see to it.", False))
    zendesk.ticket(43, 8, (9, "They called and asked for the exports."), (9, TEN), status="open")
    start("--take", "2026-01-01")
    said = capsys.readouterr().out
    assert "Putright took 2 new answers, and had 0 already.\nLeft out: 1. No public reply to the customer." in said
    start("--take", "2026-01-01")
    assert "Putright took 0 new answers, and had 2 already." in capsys.readouterr().out
    assert {(a["ticket"], a["person"], a["body"]) for a in start.client.store.rows("select ticket, person, body from answers")} == {("41", "7", TEN), ("43", "8", TEN)}
    quiet(start.client)
    approve_all(start.client)
    start("--send")
    assert "Not on ticket 41: the ticket is in the hands of your AI agent" in capsys.readouterr().out and not zendesk.replies(41) and len(zendesk.replies(43)) == 1


def test_a_wrong_day_and_a_wrong_file_are_named(start):
    with pytest.raises(SystemExit, match="soon is neither a file nor a day such as 2026-01-01"):
        start("--take", "soon")
    Path("past.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="past.csv needs the columns question, answer, date"):
        start("--take", "past.csv")


def test_the_stand_in_reads_html_as_a_customer_would():
    assert plain("<p>a &lt; b</p><blockquote>c<br>d</blockquote>") == "a < b\nc\nd"
