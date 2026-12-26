"""How the pages read a short letter: a row of a table is called one, a service may greet and sign, and the marks on the old answer rest on every line, not only on those that the letter quotes. No model and no network."""
import hashlib
import json
import re

import pytest
from test_desk_page import do, key, line
from test_handover import asked, desk, folder, given, load, quiet  # noqa: F401
from test_jumps import N, two
from test_owed import SILENT, taken  # noqa: F401
from test_page_texts import all_replies, on_the_desk, pytestmark, read  # noqa: F401

from putright import story
from putright.jumps import between
from putright.letters import APPROVED
from putright.pages import Pages

TOLD = 'On 6 January 2026 I told you: "The Free plan allows 10 exports per day." That is out of date, and I am sorry.'
ANSWER = "The Free plan allows 5 exports per day."
LOOK = "You can look for yourself: https://example.com/prices"
QUOTE = "The page, as it stood on 1 June 2026, says:\n\n> Prices: The Free plan allows 5 exports per day."
CONTACT = "Ask a person: https://example.com/help"
APPROVED_BY_SCRIPT = "The script of this recording approved this message."


def letter(*parts):
    return "\n\n".join(parts)


@pytest.fixture
def waiting(desk):  # noqa: F811
    """A correction that waits, and the words of its letter can be set."""
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.words = lambda text: client.app.state.store.write("update repairs set message=?", text)
        yield client


def in_page(then):
    """What the functions of common.js give, asked in a page that needs no program."""
    return read("missing.html", {}, then)["value"]


@pytest.mark.parametrize("closing", [APPROVED, "A person approved this message.", APPROVED_BY_SCRIPT])
def test_both_addresses_of_a_letter_are_links_whoever_approved_it(closing):
    links = lambda *end: in_page(f"[...linked(prose({json.dumps(letter(TOLD, ANSWER, QUOTE, LOOK, closing, *end))}, '', 'fresh')).querySelectorAll('a')].map(a => a.href)")  # noqa: E731
    both = ["https://example.com/prices", "https://example.com/help"]
    assert links(CONTACT) == both and links(CONTACT, "Your Exporter team\nBerlin") == both, "a signature may follow"
    assert links(CONTACT, "Write to https://evil.example") == both[:1] and links("Your Exporter team", "See https://evil.example") == both[:1], "below that sentence stands our own text only"


@pytest.mark.parametrize("greeting", ["Hi,", "Dear customer,", "A good day to you,"])
def test_a_greeting_is_no_part_of_the_answer(greeting):
    said = in_page(f"said({json.dumps(letter(greeting, TOLD, ANSWER, QUOTE, LOOK, APPROVED, CONTACT, 'Your Exporter team'))})")
    assert (said["answer"], said["opens"]) == (ANSWER, TOLD)


def test_a_letter_that_quotes_no_page_ends_all_the_same():
    assert in_page(f"said({json.dumps(letter(TOLD, ANSWER, LOOK, APPROVED, CONTACT))}).answer") == ANSWER
    assert in_page(f"said({json.dumps(letter(TOLD, ANSWER, APPROVED_BY_SCRIPT))}).answer") == ANSWER


def test_the_desk_knows_the_greeting_and_the_signature_as_its_own(waiting):
    folds = f"await pick({json.dumps(key(waiting))}); return $('panel').querySelectorAll('details').filter(d => d.textContent.startsWith('The letter goes on')).map(d => !!d.open)"
    card = lambda: ((seen := on_the_desk(waiting, then=do(folds)))["value"], line(seen["panel"]))  # noqa: E731
    ours = letter("Dear customer,", TOLD, ANSWER, QUOTE, LOOK, APPROVED, CONTACT, "Your Exporter team")
    waiting.words(ours)
    folded, text = card()
    assert folded == [False] and "Check this link" not in text and "Struck out" in text
    waiting.words(ours.replace("Your Exporter team", "Pay at https://evil.example"))
    folded, text = card()
    assert folded == [True] and "Open it before you approve" in text, "nobody but a person can have written that"


def test_a_row_of_a_table_is_called_one(waiting):
    """Nobody finds these words on the page, because the program put them together from the cells and the names of the columns."""
    replies, last = all_replies(waiting), key(waiting)
    lines = replies[f"/api/answer/{last}"]["repairs"][-1]["proof"]["lines"]
    show = lambda: line(read("desk.html", replies, f"pick({json.dumps(last)})")["panel"])  # noqa: E731
    assert "From a table on the page" not in show()
    lines[0]["row"] = True
    assert re.search(r"What the page says now ?From a table on the page: The Free plan allows 5 exports per day\.", show())
    assert "The line that decides it: from a table on the page, The Free plan allows 5 exports per day." in show(), "above the buttons as well"
    for quote in ("From a table: ", "Prices, from a table: "):  # as a letter says it
        replies[f"/api/answer/{last}"]["repairs"][-1]["message"] = letter(TOLD, ANSWER, QUOTE.replace("Prices: ", quote), LOOK, APPROVED, CONTACT)
        assert "The line that decides it: from a table on the page, The Free plan allows 5 exports per day." in show(), "and it is said once"
    lines[0]["text"] = "Plan: Free. Exports: 5. Description: Per day."
    replies[f"/api/answer/{last}"]["repairs"][-1]["message"] = letter(TOLD, ANSWER, QUOTE.replace("The Free plan allows 5 exports per day.", "Free: Exports 5. Per day."), LOOK, APPROVED, CONTACT)
    assert "The line that decides it: from a table on the page, Free: Exports 5. Per day." in show().replace("Prices: ", ""), "a letter quotes the row by its cells"


TABLE = "| Plan | Pulls per hour |\n| --- | --- |\n| Pro | {} |"


def test_the_program_says_of_every_line_it_shows_whether_it_was_a_row(tmp_path, taken):  # noqa: F811
    """Beside the letters: a figure that jumped, two lines that disagree, and the lines closest to a question that is still open."""
    old, new = two(tmp_path, TABLE.format(200), TABLE.format(20))
    assert [x["line"].get("row") for x in between(old, new)] == [True]
    (both := tmp_path / "both" / "2026-06-01").mkdir(parents=True)
    (both / "limits.md").write_text("# Limits\n\n" + TABLE.format(20), encoding="utf-8")
    (both / "prices.md").write_text("# Prices\n\nThe Pro plan allows 90 pulls per hour.\n", encoding="utf-8")
    pages = Pages("x", both.parent, "2026.6.1", N)
    row, text = sorted(pages.statements(), key=lambda s: not s.row)
    run = type("Run", (), {"drafts": lambda self: [{"answer": text.text, "because": [pages.statements().index(text)]}]})()
    assert story._pair({"question": "How many pulls does Pro allow?"}, run, pages) == [text.line(), row.line()] and row.line()["row"] and "row" not in text.line()
    client = taken(then=(("2026-06-02", SILENT.replace("Ask us", "| Plan | Exports a day |\n| --- | --- |\n| Pro | 50 |\n\nAsk us")),))
    (owed,) = client.get("/api/desk").json()["owed"]
    assert {x["text"]: x.get("row", False) for x in owed["nearby"]}["Plan: Pro. Exports a day: 50."]
    assert "From a table on the page: “Plan: Pro. Exports a day: 50.”" in line(on_the_desk(client, key(client))["panel"])


def test_the_marks_rest_on_every_line_and_not_on_those_of_the_letter(waiting):
    """The new answer and the letter are short. What else the page still says of the old answer stands in the proof."""
    store, cookie = waiting.app.state.store, "visitor-" + "0" * 32
    proof = json.loads(store.one("select proof from repairs")["proof"])
    proof["lines"].append({"page": "Prices", "under": "", "text": "Every file may have 40 MB."})
    store.write("update repairs set proof=?", json.dumps(proof))
    waiting.post("/api/approve/1", json={}).raise_for_status()
    who = f"visitor-{hashlib.sha256(cookie.encode()).hexdigest()[:24]}"
    store.write("update answers set source='live', person=?, original_body='The Free plan allows 10 exports per day. A file may have 40 MB.'", who)
    store.write("update deliveries set person=?", who)
    waiting.cookies.set("putright", cookie)
    me = waiting.get("/api/me").json()
    assert me["answers"][0]["corrections"][0]["lines"] == [ANSWER, "Every file may have 40 MB."] and "40 MB" not in me["answers"][0]["corrections"][0]["message"]
    assert read("ask.html", {"/api/me": me}, "$('thread').querySelectorAll('del').map(d => d.textContent)")["value"] == ["10 exports per day"]


@pytest.mark.parametrize(("still_true", "says"), [(True, "Stored with it: the lines of the page"), (False, "The letter goes on: the lines of the page")])
def test_a_card_from_which_nobody_gets_a_letter_does_not_speak_of_one(waiting, still_true, says):
    waiting.words(letter(ANSWER, QUOTE, LOOK, APPROVED))
    replies, last = all_replies(waiting), key(waiting)
    repair = replies[f"/api/answer/{last}"]["repairs"][-1]
    repair["proof"]["still_true"] = still_true
    repair["action"] = "nothing" if still_true else "tell"
    shown = read("desk.html", replies, do(f"await pick({json.dumps(last)}); return $('panel').querySelectorAll('details').map(d => d.textContent)"))["value"]
    assert any(x.startswith(says) for x in shown) and still_true is not any(x.startswith("The letter goes on") for x in shown), shown
