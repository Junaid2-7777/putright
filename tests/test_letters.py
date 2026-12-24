"""What a letter to a customer may claim, and how short it is."""
import asyncio

import pytest
from test_facts import FREE, YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import facts

GONE = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
NOW = {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": ""}


def mend(monkeypatch, page, result=NOW, body=FREE["answer"], **more):
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", result), marks=YES)
    return asyncio.run(facts.correct({"question": "How many pulls are free?", "body": body}, {"lines": GONE}, GONE, page, "1 May 2025", "1 June 2025", **more))


def test_a_letter_claims_no_reader_who_was_not_there(monkeypatch, pages):  # noqa: F811
    line = [{"page": "Limits", "under": "", "text": "Ten."}]
    first, corrected = facts.told("Ten.", line, "1 May 2025"), mend(monkeypatch, pages[1])["message"]
    assert "a second AI model read it" in first and first.endswith("No person has read it.") and "approved" not in first
    assert "a second AI model read it" in corrected and "and a person approved this message." in corrected and "No person" not in corrected
    amounts = facts.told("Ten.", line, "1 May 2025", checked=facts.AMOUNTS)
    assert "model" not in amounts and "person" not in amounts and "every amount" in amounts, "only the amounts were compared"
    assert "every number" not in facts.told("Ten. And advice.", line, "1 May 2025", "Ten")


def test_an_answer_that_still_holds_names_no_person(monkeypatch, pages):  # noqa: F811
    """It may close by itself, so nobody can say that a person read it, or that none did."""
    old = "The limit counts for each address."
    row = mend(monkeypatch, pages[1], {"answer": old, "because": [0], "still_true": True}, old)
    assert row["proof"]["still_true"] and "person" not in row["message"] and "a second AI model read it" in row["message"]


@pytest.mark.parametrize("words", ["I know", "guarantee", "correct", "verified"])
def test_the_closing_sentence_is_no_promise(words):
    assert not any(words in x for x in (facts.CHECKED, facts.CONFIRMED, facts.APPROVED, facts.AMOUNTS))
