"""The check that Future AGI's cloud runs on every answer: does it stop what it claims to stop, and does the file stand alone there?"""
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import future_agi_setup as setup  # noqa: E402

ROWS = """Plan: Free. Requests: 100,000 per day. Log retention: 3 days. Price: $0.
Plan: Pro. Requests: 10M per month. Log retention: 7 days. Price: $5 per month. Builds: 200 Build Cloud minutes.
Legacy Pro. Requests: 5,000 per day.
Starting April 1, 2025, a file can be up to 25 MB, in chunks of 64 KB."""


@pytest.fixture(scope="module")
def evaluate():
    """As their sandbox runs it: the text of one file, with nothing of ours around it."""
    alone: dict = {}
    exec(compile(setup.CHECK.read_text(encoding="utf-8"), "sent", "exec"), alone)
    return lambda answer, question="", lines=ROWS: alone["evaluate"](input=question, output=answer, expected=None, context=lines, row_id="unknown fields are ignored")


@pytest.mark.parametrize("answer", [
    "The Free plan allows 100K requests a day and keeps logs for three days.", "Pro has 10 million requests per month for $5.", "On Pro, logs are kept for one week, which is 7 days.",
    "Free: 100,000 requests/day. Pro: 10,000,000 requests monthly.", "Files of up to 25 MB are allowed since 1 April 2025.", "Legacy Pro came with 5,000 requests per day.",
    "Pro includes 200 minutes of Build Cloud.", "Free keeps logs for 3 days, and Pro 7.", "It is no longer 50 requests per day. Free has 100,000 per day.", "There is no such limit.", "",
])  # fmt: skip
def test_what_the_page_says_passes(evaluate, answer):
    assert evaluate(answer)["score"] == 1, evaluate(answer)["reason"]


@pytest.mark.parametrize(("answer", "why"), [
    ("The Free plan allows 100,000 requests per month.", '"100000": the page gives this amount for another period or for none'), ("Free keeps logs for 7 days.", '"7 days": the page gives this amount for another plan'),
    ("The Free plan allows 10 million requests a month.", "another plan"), ("Pro allows 5,000 requests per day.", "an older plan"), ("Files of up to 25 GB are allowed.", '"25 GB": the page gives this number with another unit'),
    ("Pro includes 200 Build Cloud hours.", "another unit"), ("Files are cut into chunks of 64%.", '"64%": the page gives this number with another unit'), ("It starts on April 2, 2025.", '"2 April 2025": it is not in the lines of the page'),
    ("The Pro plan costs €5 per month.", "another unit"), ("Pro keeps logs for five days.", '"5 days"'), ("The Free plan has unlimited requests.", '"unlimited"'),
])  # fmt: skip
def test_the_right_number_in_the_wrong_place_is_stopped(evaluate, answer, why):
    assert evaluate(answer)["score"] == 0 and why in evaluate(answer)["reason"], evaluate(answer)


def test_a_number_of_the_question_counts_only_where_it_is_weighed(evaluate):
    asked = "Can I make 400 requests per hour?"
    assert evaluate("No, 400 per hour is over the limit.", asked)["score"] == 1 and evaluate("Yes, 400 per hour are allowed.", asked)["score"] == 0


def test_it_reads_the_context_that_our_spans_carry(evaluate):
    """What a plan's name means comes from the page. The other lines are there for the model and do not count here."""
    context = ('Here "a free account" or "the free plan" means Personal.\n\nThe lines of the page that the answer names:\n[4] (Limits) Plan: Personal. Pulls per 6 hours: 200.\n\n'
               "Other lines of the same page:\n[5] (Limits) Plan: Pro. Pulls per 6 hours: 900.")  # fmt: skip
    assert evaluate("The free plan allows 200 pulls every six hours.", lines=context)["score"] == 1
    assert evaluate("Pro allows 900 pulls every six hours.", lines=context)["score"] == 0


def test_on_answers_whose_truth_is_known():
    """The numbers in evidence/amounts-check.json. The earlier check let all 36 false answers of the first set pass."""
    kept = json.loads((SCRIPTS.parent / "evidence" / "amounts-check.json").read_text(encoding="utf-8"))
    assert setup.try_it() == {file: {k: n for k, n in now.items() if k in ("false_answers", "false_stopped", "true_answers", "true_passed")} for file, now in kept["now"].items()}
    assert all(now["true_passed"] == now["true_answers"] for now in kept["now"].values()), "it never stops a true answer of these sets"


def test_the_setup_says_which_key_is_missing(monkeypatch):
    monkeypatch.setenv("FI_API_KEY", "a-stand-in")
    monkeypatch.setattr(sys, "argv", ["future_agi_setup.py"])
    with pytest.raises(SystemExit, match="^FI_SECRET_KEY missing"):
        setup.main()
