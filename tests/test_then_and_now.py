"""What a letter says about a change is held against the stored pages of both days. The service here is made up, and so is every sentence of its pages."""
import asyncio

import pytest
from test_facts import YES, script

from putright import facts, letters, then_and_now
from putright.fact_gate import Names
from putright.pages import Pages

COUNTED = (("request", "requests?"), ("shelf", "shel(?:f|ves)"))
KILN = Names(brand=("Kiln",), plans=("Free", "Hobby", "Pro"), paid=("Hobby", "Pro"), free="Free", counted=COUNTED)
THEN = """# Plans

- The Free plan includes $2 of credit each month.
- A new account starts with a one-time grant of $7.
- The Hobby plan costs $7 per month. If you use more than your credit, you pay the difference.
- On Hobby, a shelf holds up to 8 GB.
- Hobby is made for students and small studios.
- An idle job stops after 15 minutes without a visitor.
- Each key may send 900 requests per hour.
"""
TODAY = """# Plans

- The Free plan includes $7 of credit each month, and unused credit is lost.
- A new account starts with a one-time grant of $7, good for any job.
- When the grant is used up, your jobs stop. Switch to the Free plan on the billing page, then restart your jobs.
- The Hobby plan costs $7 per month. If you use more than your credit, you pay the difference.
- On Hobby, a shelf holds up to 8 GB. On Pro it holds up to 90 GB.
- Hobby is made for students and small studios.
- An idle job stops after 5 to 15 minutes without a visitor.
"""


def store(folder, **versions):
    """Pages of each version, by a name such as d2026_3_1. The last one is that of today."""
    for name, text in versions.items():
        there = folder / name[1:].replace("_", ".")
        there.mkdir()
        (there / "plans.md").write_text(text, encoding="utf-8")
    return [Pages("Kiln", folder, name[1:].replace("_", "."), KILN) for name in versions]


@pytest.fixture
def kiln(tmp_path):
    return store(tmp_path, d2026_3_1=THEN, d2026_12_1=TODAY)


def lines(pages, *begins):
    return [next(s for s in pages.statements() if s.text.startswith(x)).line() for x in begins]


def correct(monkeypatch, pages, *parts, answer, changed="", cites=("The Free plan",), body="", answered="2026-03-05", stood=("The Free plan",)):
    """The correction of an old answer. The page agent says what it is told to, and nobody reads the parts again."""
    then, today = pages[0], pages[-1]
    texts = [s.text for s in today.statements()]
    because = [next(i for i, x in enumerate(texts) if x.startswith(begins)) for begins in cites]
    script(monkeypatch, ("search", {"words": "plan"}), ("stated", {"answer": answer, "because": because, "changed": changed}), marks=YES)

    async def nothing_found(*_):
        return [], None, []

    async def compared(*_, **__):
        return facts.Compared(matters=True, why="A model said so.")

    monkeypatch.setattr(facts, "_look_again", nothing_found)
    monkeypatch.setattr(facts, "_still_by_part", nothing_found)
    monkeypatch.setattr(facts, "_ask", compared)
    was = lines(then, *stood)
    check = {"lines": was, "standing": "fine", "parts": [{"said": x, "standing": "fine", "lines": was} for x in parts]}
    row = {"question": "What do I get?", "body": body or " ".join(parts), "original_body": None, "answered": answered}
    return asyncio.run(facts.correct(row, check, was, today, "5 March 2026", "1 December 2026", before=then))


OLD, NEW = "The Free plan includes $2 of credit each month.", "The Free plan includes $7 of credit each month."


@pytest.mark.parametrize(("note", "stands"), [
    ("The monthly credit of the Free plan is now $7 instead of $2.", True),
    ("The monthly credit of the Free plan went up from $2 to $7.", True),
    ("The page said $2 per month. It now says $7 per month.", True),
    ("The page said 900 requests per hour. It no longer gives that figure.", True),
    ("Unused credit is lost now.", True),
    ("The monthly credit of $2 and the 900 requests per hour are gone.", True),  # from two lines
    ("An idle job now stops after 5 to 15 minutes rather than 15.", True),  # 15 stands there still, and only as the end of a range
    ("The hourly request limit is gone; the pages now say that unused credit is lost.", True),
    ("Above your credit you now pay for all of it rather than the difference.", False),  # the page still says "the difference"
    ('The page no longer speaks of "evening classes".', False),  # and it never did
    ('The "Shelves: up to 8 GB" line is gone.', False),  # its heading had another name, and the figure still stands there
    ("A new account now starts with a one-time grant of $7.", False),  # that is no news
    ("The monthly credit of the Free plan is larger now.", False),  # nobody can look that up
    ("The limit of 30 GB for each shelf is gone.", False),  # no page ever gave it
    ("The credit is now $7 instead of $2, and the grant of $7 is gone.", False),  # one half is true
])  # fmt: skip
def test_a_change_is_told_only_if_both_pages_show_it(kiln, note, stands):
    then, today = map(then_and_now.lines_of, kiln)
    assert then_and_now.borne_out(note, OLD, NEW, then, today, KILN) is stands


def test_a_letter_leaves_out_a_change_that_the_pages_do_not_show(monkeypatch, kiln):
    """Such a line told a customer that a rule had changed which stood on the page as before. The letter is whole without it."""
    say = lambda note: correct(monkeypatch, kiln, OLD, answer=NEW, changed=note)  # noqa: E731
    monkeypatch.setattr(facts, "changed_by_code", lambda *_: "")
    untrue = say("Beyond the credit you now pay for all of it rather than the difference.")
    true = say("The credit is now $7 instead of $2, and unused credit is lost.")
    assert "What changed" not in untrue["message"] and untrue["proof"]["changed"] == "" and untrue["message"].count(NEW) == 1
    assert any(s["step"] == "left out" and "rather than the difference" in s["about"] for s in untrue["steps"]), "the person at the desk sees what was left out"
    assert "What changed: The credit is now $7 instead of $2, and unused credit is lost." in true["message"]


def test_what_the_page_said_counts_from_the_day_of_the_answer(monkeypatch, tmp_path):
    """The rule came after the answer and went again. Whoever got the answer never read it, so nothing changed for them."""
    later = f"{THEN}- A studio may invite 12 guests.\n"
    monkeypatch.setattr(facts, "changed_by_code", lambda *_: "")
    pages = store(tmp_path, d2026_3_1=THEN, d2026_6_1=later, d2026_12_1=TODAY)
    note, stood = "The page no longer allows 12 guests.", ("The Free plan", "A studio may")
    say = lambda day: correct(monkeypatch, pages[1:], OLD, answer=NEW, changed=note, answered=day, stood=stood)["message"]  # noqa: E731
    assert "What changed" not in say("2026-03-05") and "What changed: The page no longer allows 12 guests." in say("2026-06-05")


def test_an_answer_calls_nothing_gone_that_was_never_there(kiln):
    then, today = kiln
    case = facts.Asked("Whom is Hobby for?", today, old='Hobby is for "evening classes".', old_lines=lines(then, "Hobby is made"), before=then)
    says = lambda text: [x for x in facts.objections(case, facts.Stated(answer=text, because=[5], changed="x"))[0] if "calls something gone" in x]  # noqa: E731
    assert says('Hobby is made for students and small studios. The words "evening classes" are gone.')
    assert says("Hobby is made for students and small studios. The page no longer gives a limit of 40 guests.")
    assert not says("Hobby is made for students and small studios. The page no longer gives 900 requests per hour.")
    assert not says("Hobby is made for students and small studios.")
    assert not says("Hobby is made for students and small studios. An idle job is gone after 5 to 15 minutes."), "that is a rule of today"


@pytest.mark.parametrize(("old", "stood", "said"), [
    ("Each key may send 900 requests per hour.", "Each key", True),
    ("The limit of 900 requests per hour does not apply to live streams.", "Each key", False),
])  # fmt: skip
def test_a_withdrawal_says_that_the_page_said_so_only_if_it_did(kiln, old, stood, said):
    """The page gave a limit. That it does not apply to live streams was a word of the bot."""
    text = letters.withdrawn(old, lines(kiln[0], stood), "5 March 2026", "1 December 2026", then="1 March 2026", pages=kiln[1])
    assert ("The page of 1 March 2026 said so. The pages I have of 1 December 2026 no longer do" in text) is said
    assert ("The pages I have of 1 December 2026 do not say so" in text) is not said and "I can no longer stand behind that" in text
