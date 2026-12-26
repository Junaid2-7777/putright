"""What a letter says about a change is held against the stored pages of both days. The service here is made up, and so is every sentence of its pages."""
import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from test_facts import YES, script

from putright import decide, facts, letters, then_and_now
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
    ("The credit rose from 2 to 7 dollars.", True),  # the page has the sign and not the word
])  # fmt: skip
def test_a_change_is_told_only_if_both_pages_show_it(kiln, note, stands):
    then, today = map(then_and_now.lines_of, kiln)
    assert then_and_now.borne_out(note, OLD, NEW, then, today, KILN) is stands


RULES_THEN = """# Rules

- Unused credit rolls over to the next month.
- You do not pay for idle kilns.
- The trial lasts 20 days.
- A key wakes up within 400 ms.
- A log line for each job may have 128 KB.
- An example: a job that runs for 200 ms costs $1.
"""
RULES_TODAY = """# Rules

- Unused credit does not roll over to the next month.
- You pay for idle kilns.
- The trial lasts 14 days.
- A key wakes up within 1 second.
- A log line for each job may have 256 KB.
"""


@pytest.mark.parametrize(("note", "stands"), [
    ("Unused credit no longer rolls over.", True),
    ("You now pay for idle kilns.", True),
    ("The page no longer says that you do not pay for idle kilns.", True),
    ("Unused credit now rolls over.", False),
    ("You no longer pay for idle kilns.", False),
    ("The trial went down from 20 to 14 days.", True),  # the 20 are days as well
    ("The trial went down from 30 to 14 days.", False),
    ("A key now wakes up within 1 second instead of 400 ms.", True),
    ("A key now wakes up within 1 second instead of 200 ms.", False),  # that figure stood there in an example of a bill
    ("The page said 128 KB. It now says 256 KB.", True),  # the row says "for each job", and the note need not
    ("The page said 64 KB. It now says 256 KB.", False),
    ("The page said 20 days and 128 KB. It now says 14 days and 256 KB.", True),  # as code writes it if two figures have changed
    ("The page said 30 days and 128 KB. It now says 14 days and 256 KB.", False),
])  # fmt: skip
def test_a_rule_that_was_turned_round_is_a_change(tmp_path, note, stands):
    """The words are the same on both days, and a "not" stands between them. Such a note was left out although it is true."""
    then, today = map(then_and_now.lines_of, store(tmp_path, d2026_3_1=RULES_THEN, d2026_12_1=RULES_TODAY))
    assert then_and_now.borne_out(note, "A log line for each job may have 128 KB. The trial lasts 20 days.", "A log line for each job may have 256 KB. The trial lasts 14 days.", then, today, KILN) is stands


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


GRANT, SHELF, IDLE = "the one-time grant of $7", "a shelf on Hobby holds up to 8 GB", "an idle job stops after 15 minutes without a visitor"


REST = "Ask us about anything else that you want to know of your studio and of your jobs."


def quote(text):
    return letters.TOLD.search(text)[1]


def test_only_the_outdated_passage_is_quoted(monkeypatch, kiln):
    """Passages without a full stop ran into each other, and one that still holds was called out of date with the next one."""
    body = f"You had {GRANT}. The Free plan includes $2 of credit each month, and {SHELF}. {REST}"
    row = correct(monkeypatch, kiln, SHELF, OLD.rstrip("."), GRANT, answer=NEW, body=body, stood=("The Free plan", "A new account"))
    assert quote(row["message"]) == "The Free plan includes $2 of credit each month." and "That is out of date, and I am sorry." in row["message"]


def test_two_outdated_passages_stand_apart_and_in_their_order(monkeypatch, kiln):
    told = f"The Free plan includes $2 of credit each month. You had {GRANT}. Also, {IDLE}. {REST}"
    row = correct(monkeypatch, kiln, IDLE, GRANT, OLD, answer=NEW, body=told, stood=("The Free plan", "An idle job"))
    assert quote(row["message"]) == f"The Free plan includes $2 of credit each month. … {IDLE}."


def test_passages_that_touch_stay_in_one_piece():
    body = "Hello. Free has $2 each month. It ends in May. Pay by card."
    assert letters.in_pieces(["It ends in May", "Free has $2 each month."], body) == "Free has $2 each month. It ends in May."
    assert letters.in_pieces(["Pay by card.", "Free has **$2** each month"], body) == "Free has $2 each month. … Pay by card."
    long = [f"{n} shelves hold {'many heavy pots and ' * 5}bowls" for n in ("Most", "9")]
    said = letters.in_pieces([*long, "that is all"], ", and ".join([*long, "that is all"]))
    assert said == f"{long[1]}. … that is all.", "too long together, so the one with the figure stays"


@pytest.mark.parametrize(("passage", "whole", "said"), [
    ("included in Hobby", "Custom domains are not included in Hobby.", "Custom domains are not included in Hobby."),
    ("limit on shelves", "Good news: there is no limit on shelves.", "there is no limit on shelves."),
    ("sleep on Hobby", "It is easy. Kilns don't sleep on Hobby.", "Kilns don't sleep on Hobby."),
    ("Hobby costs $7", "No, Hobby costs $7.", "Hobby costs $7."),
    ("Hobby costs $7", "Free has no guests, and Hobby costs $7.", "Hobby costs $7."),
    ("Hobby costs $1", "Hobby costs $1.50 a month.", "Hobby costs $1.50 a month."),
    ("You get 1", "You get 1,000 requests.", "You get 1,000."),
    ("stops after 5", "A job stops after 5 to 15 minutes.", "stops after 5 to 15 minutes."),
    ("holds up to 8", "A shelf holds up to 8 GB of pots.", "holds up to 8 GB."),
    ("the first 50", "You save the first 50% of it.", "the first 50%."),
    ("a shelf", "A shelfful is nine. A shelf holds up to 8 GB.", "A shelf."),
])  # fmt: skip
def test_a_quotation_loses_no_denial_and_breaks_off_in_no_figure(passage, whole, said):
    """A customer was to read "I told you: 'included in Hobby'" of an answer that said the opposite."""
    assert letters.in_pieces([passage], whole) == said


def test_paragraphs_without_a_full_stop_do_not_run_into_each_other():
    body = "Hobby costs $7\n\nPro costs $20\n\n- 3 shelves\n- 20 guests"
    assert letters.in_pieces(["Hobby costs $7", "Pro costs $20", "20 guests"], body) == "Hobby costs $7. … Pro costs $20. … 20 guests."
    assert letters.in_pieces(["Hobby costs $7 Pro costs $20"], body) == "Hobby costs $7 Pro costs $20.", "copied over the end of a paragraph"


def test_a_part_keeps_the_denial_before_it(monkeypatch, tmp_path):
    """The part is what the agent corrects and what the ledger keeps, and not only what the letter quotes."""
    pages = store(tmp_path, d2026_3_1=THEN + "- Custom domains are not included in Free.\n", d2026_12_1=TODAY + "- Custom domains are included in Free.\n")
    body = f"Sadly, custom domains are not included in Free. {REST} {REST}"
    row = correct(monkeypatch, pages, "included in Free", answer="Custom domains are included in Free.", changed="Custom domains are now included in Free.",
                  cites=("Custom domains",), body=body, stood=("Custom domains",))  # fmt: skip
    assert quote(row["message"]) == "Sadly, custom domains are not included in Free." and row["proof"]["part"] == "Sadly, custom domains are not included in Free"


@pytest.mark.parametrize(("passage", "is_out"), [
    (IDLE, True),  # today it is one end of a range
    (OLD, True),
    ("Free is $0 each month and has $2 of credit each month", True),  # a two stands on many lines, and these $2 on none
    (SHELF, False),
    (GRANT, False),
])  # fmt: skip
def test_a_passage_is_judged_alone(tmp_path, passage, is_out):
    then, today = store(tmp_path, d2026_3_1=THEN, d2026_12_1=f"{TODAY}- The Free plan has 2 shelves and costs $0 each month.\n")
    gone = [str(s) for s in then.statements() if s not in today.statements()]
    assert bool(then_and_now.out_of_date([passage], gone, then_and_now.lines_of(today), "", KILN)) is is_out


def test_what_still_holds_is_not_called_out_of_date(monkeypatch, kiln):
    """The letter called a limit out of date, and said in the next line that it is "still" the limit."""
    more = "On Hobby a shelf still holds up to 8 GB. On Pro it holds up to 90 GB."
    row = correct(monkeypatch, kiln, SHELF, answer=more, cites=("On Hobby",), stood=("On Hobby",))
    assert "This is what the page says about that now." in row["message"] and "out of date" not in row["message"]


PLANS = [{"page": "Plans", "under": "Trial", "text": "New accounts start with a trial of 20 days and a one-time grant of $7."},
         {"page": "Plans", "under": "Small pots cost less here. We only charge you for the kilns that you use. / Free",
          "text": "Up to 3 shelves of 1 GB, and a place in the queue."},
         {"page": "Plans", "under": "Free",
          "text": "Every studio can stay on the Free plan. It costs $0 a month, includes $7 of credit each month, and needs no card."},
         {"page": "Plans", "under": "Table",
          "text": "Plan: Hobby. Shelves: 8. Shelf size: 8 GB. Guests: 20. Kilns: 4. Queue: Fast. Support: By mail."}]  # fmt: skip


@pytest.mark.parametrize("answer", [
    "Your trial ends after 20 days or when the grant of $7 is spent, and your jobs stop. Go to the Free plan on the billing page and start them "
    "again; it includes $7 of credit each month, and every bill starts it anew for you and for your studio.",
    "The Free plan costs $0 a month and includes $7 of credit each month. Free keeps 3 shelves of 1 GB each for you and for your guests, "
    "and Hobby has 8 shelves of 8 GB, 20 guests and 4 kilns for you and your whole studio.",
    "When your trial of 20 days ends, your jobs stop. The Free plan gives $7 of credit each month, with up to 3 shelves of 1 GB, "
    "and it has a place in the queue for each of your jobs and for those of all the people in your studio.",
])  # fmt: skip
def test_the_letter_shows_the_line_with_the_new_figure(answer):
    """It showed the grant of the trial, another plan's row, or a slogan: whichever line had the most figures in common with the answer."""
    here = Pages("Kiln", Path("nowhere"), "2026.12.1", KILN)
    said = facts.Said(facts.Stated(answer=answer, because=[1], changed=""), PLANS, None, [], 1, 1)
    old = "The trial ends after 20 days, or once the grant of $7 is spent. Free includes $2 of credit each month."
    text = letters.corrected(said, [{"page": "Plans", "under": "", "text": OLD}], "5 March 2026", "1 December 2026", old=old, pages=here)
    assert "includes $7 of credit each month" in text.partition("says:")[2] and letters.length(text) <= letters.MOST_OF_A_LETTER, text


def test_a_slogan_is_no_heading():
    line = PLANS[1] | {"text": "Up to 3 shelves of 1 GB."}
    assert letters.quoted(letters._named([(line, line["text"])])) == "> Free: Up to 3 shelves of 1 GB."
    asked = line | {"under": "Questions / Is the $7 one-time or monthly?"}
    assert "Is the $7 one-time or monthly?" in letters.quoted(letters._named([(asked, line["text"])])), "a question says what the line is about"


@pytest.mark.parametrize("rule", ["… This does not apply to live streams. …", f"Storage is limited. {'- One more limit of another thing. ' * 9}"])
def test_a_withdrawal_shows_no_line_that_cannot_stand_alone(kiln, rule):
    said, days = "Each key may send 900 requests per hour.", ("5 March 2026", "1 December 2026")
    about = lambda text: [{"page": "Plans", "under": "", "text": text}]  # noqa: E731
    say = lambda text: letters.withdrawn(said, lines(kiln[0], "Each key"), *days, pages=kiln[1], about=about(text))  # noqa: E731
    assert "What they say about it now" not in say(rule) and "What they say about it now" in say("Requests are subject to fair use.")


def test_nobody_gets_a_letter_about_what_still_holds(monkeypatch, tmp_path):
    """Each passage still stood on the page, and the new answer added something. A model said that it matters, and four such letters went out."""
    kiln = store(tmp_path, d2026_3_1=THEN, d2026_12_1=TODAY.replace("$7, good for any job.", "$7. It is good for any job."))
    more = "A new account still gets a one-time grant of $7. Unused credit is lost."
    row = correct(monkeypatch, kiln, GRANT, SHELF, answer=more, cites=("A new account",), stood=("A new account",))
    assert row["proof"]["same_for_them"] == decide.STILL_HOLDS and row["proof"]["same_by"] == "code" and "sorry" not in row["message"]
    said, now = "Hobby is meant for small studios and evening classes", "Hobby is made for students and small studios."
    made_up = correct(monkeypatch, kiln, said, answer=now, cites=("Hobby is made",), stood=("The Hobby plan",))
    assert made_up["proof"]["same_for_them"] == decide.STILL_HOLDS, "the page says as much of it as it did"
    days = {"answered": facts.date(2026, 3, 5), "today": facts.date(2026, 12, 1)}
    choice = decide.decide(status="broken", repaired=True, **days, thread_open=True, same_for_them=row["proof"]["same_for_them"])
    assert choice.action == decide.QUIET and not choice.final and "model" not in choice.reason, "a person at the desk can still tell them"


@pytest.mark.parametrize(("parts", "answer", "cites"), [
    ((OLD,), NEW, "The Free plan"),
    ((IDLE,), "An idle job stops after 5 to 15 minutes without a visitor.", "An idle job"),
    ((SHELF, OLD), NEW, "The Free plan"),
    ((SHELF,), "On Hobby, a shelf holds up to 8 GB only if you pay by the year.", "On Hobby"),
    ((SHELF,), "On Hobby, a shelf holds up to 8 GB, and on Pro up to 90 GB.", "On Hobby"),  # no older page gave the 90 GB
])  # fmt: skip
def test_whatever_may_matter_is_not_decided_by_code(monkeypatch, kiln, parts, answer, cites):
    then, today = map(then_and_now.lines_of, kiln)
    cited = [x for x in today if x.startswith(cites)]
    gone = [x for x in then if x not in today]
    assert not then_and_now.only_more(parts, answer, cited, gone, then, today, "", KILN)


@pytest.mark.parametrize(("then", "today", "asks"), [
    ("The Pro plan costs $20 per month.", "The Pro plan costs $20 per seat per month.", True),
    ("The Pro plan costs $20 per month.", "The Pro plan costs $20 per month when billed yearly.", True),
    ("The Pro plan costs $20 per month.", "The Pro plan costs $20 per month plus tax and a set-up fee.", True),
    ("The Pro plan costs $20 per month.", "The Pro plan still costs $20 per month.", False),
    ("Unused credit rolls over to the next month.", "Unused credit rolls over to the next month on Pro.", True),
    ("Pots are fired in Europe, Asia and America.", "Pots are fired in Europe, Asia and America for Pro. For Hobby they are fired in America.", True),
    ("You can cancel your plan at any time.", "You can cancel your plan at any time before the day of renewal.", True),
    ("Refunds are given within 30 days of payment.", "Refunds are given within 30 days of payment, as credit for later bills.", True),
    ("Deleted shelves can be restored.", "Deleted shelves can be restored by our team for a fee.", True),
    ("Deleted shelves can be restored.", "Deleted shelves can be restored. This ends with the trial.", True),
    ("Deleted shelves can be restored.", "Deleted shelves can be restored. A glaze has its own page.", False),
    ("When the credit is used up, your jobs go on and we send a bill.", "When the credit is used up, your jobs stop, and we send a bill.", True),
    ("The Pro plan has unlimited requests.", "The Pro plan has unlimited requests, subject to fair use.", True),
    ("You can make 50 requests per hour on Free and 1,000 on Hobby.", "You can make 50 requests per hour on Free and 1,200 on Hobby.", True),
    ("Support by mail is included in Free.", "Support by mail is included in Pro.", True),
])  # fmt: skip
def test_code_calls_nothing_the_same_that_may_cost_the_reader_something(tmp_path, then, today, asks):
    """Each of the old words stood on the page of today, so plain code said that all of it still holds, and nobody got a letter: "$20 per month" had become "$20 per seat per month"."""
    was, now = map(then_and_now.lines_of, store(tmp_path, d2026_3_1=f"# Plans\n\n- {then}\n", d2026_12_1=f"# Plans\n\n- {today}\n"))
    assert then_and_now.only_more([then], today, now, was, was, now, "", KILN) is not asks


@pytest.mark.parametrize(("today", "note", "asks"), [
    ("The Pro plan costs $20 per month if you pay by the year.", "", True),
    ("The Pro plan costs $20 per month. A shelf is made of clay.", "", False),
    ("The Pro plan costs $20 per month. The price holds for each seat.", "It now holds for each seat.", True),
    ("The Pro plan costs $20 per month. A shelf is made of clay.", "The pages now say that a shelf is made of clay.", False),
    ("The Pro plan costs $20 per month. A shelf is made of clay.", "It stands in a reworded entry, and the price is unchanged.", False),
    ("The Pro plan costs $20 per month. A shelf is made of clay.", "It stands in a reworded entry for Hobby.", True),
])  # fmt: skip
def test_a_new_answer_that_keeps_the_change_to_itself_does_not_end_the_matter(tmp_path, today, note, asks):
    """The new answer gave the $20 again and said nothing of the new condition. Code compared the two answers alone, so nobody got a letter, even with the change named beside the answer."""
    told = "The Pro plan costs $20 per month."
    was, now = map(then_and_now.lines_of, store(tmp_path, d2026_3_1=f"# Plans\n\n- {told}\n", d2026_12_1=f"# Plans\n\n- {today}\n"))
    assert then_and_now.only_more([told], told, now, was, was, now, "", KILN, note) is not asks


def test_the_same_sentence_under_another_heading_is_not_new(tmp_path):
    told = "A new account starts with a one-time grant of $7."
    today = f"# Trial\n\n{told}\n\n# More\n\nNew accounts start with 20 days, higher limits and a one-time grant of $7.\n"
    was, now = map(then_and_now.lines_of, store(tmp_path, d2026_3_1=f"# Plans\n\n- {told}\n", d2026_12_1=today))
    assert then_and_now.only_more(["the one-time grant of $7"], told, now, was, was, now, "", KILN)


def test_a_number_without_a_unit_goes_out_of_date_as_well(tmp_path):
    """The gate compares "50 requests", which still stands, and not the 1,000 behind it. The letter said "This is what the page says about that now", as if both held."""
    told = "You can make 50 requests per hour on Free and 1,000 on Hobby."
    was, now = map(then_and_now.lines_of, store(tmp_path, d2026_3_1=f"# Plans\n\n- {told}\n", d2026_12_1=f"# Plans\n\n- {told.replace('1,000', '1,200')}\n- A shelf may have 1,000 pots.\n"))
    assert then_and_now.out_of_date([told], was, now, "", KILN) == [0] and not then_and_now.out_of_date([told], [], [*was, *now], "", KILN)


def test_a_page_that_denies_it_has_not_said_so():
    """The letter said "The page of that day said so", and that page had the same words with a "not"."""
    assert not then_and_now.said_so("Guests may edit pots.", ["Guests may not edit pots."], KILN) and not then_and_now.said_so("Guests may not edit pots.", ["Guests may edit pots."], KILN)
    assert then_and_now.said_so("Guests may edit pots.", ["Guests may edit pots, and they need no card."], KILN)


CLOSED = "There is no Free option once your grant is used up"


def test_advice_that_the_page_contradicts_belongs_into_the_same_letter(monkeypatch, kiln):
    """The letter put a figure right and kept silent about the advice beside it, "there is no Free option", so the customer took that for still true."""
    body = f"{OLD} {CLOSED}, so take Hobby for $7. Your pots are safe, and nobody will touch any of them while you make up your mind about it."
    both = f"{NEW} When the grant is used up, switch to the Free plan on the billing page, then restart your jobs."
    row = correct(monkeypatch, kiln, OLD, answer=both, cites=("The Free plan", "When the grant"), body=body)
    assert quote(row["message"]) == f"{OLD} {CLOSED}, so take Hobby for $7." and row["proof"]["part"].endswith("so take Hobby for $7.")
    asked = script(monkeypatch, ("search", {"words": "plan"}), ("stated", {"answer": NEW, "because": [0], "changed": ""}), marks=YES)
    alone = facts.Asked("What do I get?", kiln[1], old=f"{OLD}\n{CLOSED}", old_lines=lines(kiln[0], "The Free plan"), before=kiln[0])
    wrong = lambda text, because: facts.objections(alone, facts.Stated(answer=text, because=because, changed="x"))[0]  # noqa: E731
    says = lambda text, *because: [x for x in wrong(text, list(because)) if "a page says otherwise" in x]  # noqa: E731
    assert says(NEW, 0) and says(both, 0) and not says(both, 0, 2) and asked == [], "the way has to be in the answer, and its line in the proof"


def test_a_way_is_open_or_closed():
    ways = lambda text: then_and_now.ways(text, KILN)  # noqa: E731
    assert ways("Switch to the Free plan on the billing page or upgrade to Hobby, then restart.") == {"Free": True, "Hobby": True}
    assert ways("There is no Free option on this page.") == {"Free": False} and ways("You cannot downgrade to Free.") == {"Free": False}
    assert ways("Your studio does not move to Free by itself.") == {} and ways("The Free plan costs $0.") == {}


def test_a_step_is_not_named_without_the_next_one(kiln):
    then, today = kiln
    case = facts.Asked("What now?", today, old=OLD, old_lines=lines(then, "The Free plan"), before=then)
    says = lambda text: [x for x in facts.objections(case, facts.Stated(answer=text, because=[2], changed="x"))[0] if "without the next one" in x]  # noqa: E731
    assert says("When the grant is used up, your jobs stop until you switch to the Free plan.")
    assert not says("When the grant is used up, switch to the Free plan and restart your jobs.") and not says("When the grant is used up, your jobs stop.")


def test_a_cut_keeps_the_next_step():
    first = "Switch to the Free plan on the billing page of the studio that you want to keep, which every member of that studio can open from the menu"
    then = "and then restart each of the jobs that you want to run there."
    line = {"page": "", "under": "", "text": f"{first}, {then}"}
    assert letters._tighter(line, "Switch to the Free plan on the billing page.")["text"].endswith(then)


def test_the_letter_ends_in_one_short_sentence_about_who_read_it(monkeypatch, kiln):
    """A customer needs to know that a person stands behind it. What else was checked is for the desk."""
    text = correct(monkeypatch, [kiln[0], replace(kiln[1], contact="Ask us.")], OLD, answer=NEW)["message"]
    assert letters.SENT in text and "AI model" not in text and "A program" not in text


def test_no_figure_is_promised_where_there_was_none(monkeypatch, kiln):
    stated = facts.Stated(answer="The page no longer says whom Hobby is for.", because=[5], changed="")
    said = facts.Said(stated, lines(kiln[1], "Hobby is made"), None, [], 1, 1)
    say = lambda old: letters.corrected(said, lines(kiln[0], "Hobby is made"), "5 March 2026", "1 December 2026", old=old, pages=kiln[1])  # noqa: E731
    offer = "Another page may still give the figure."
    assert offer not in say("Hobby is for evening classes.") and offer in say("Hobby is for 30 guests per month.")
