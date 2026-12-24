"""A past answer that no line settles, although the page points the other way: a full refund was promised, and the page says that a part of it is not refundable."""
import asyncio

import pytest
from test_still_true import N, pages

from putright import facts, tie
from putright.fact_gate import against, harmful

REFUND = "You can ask for a full refund within 14 days of buying a plan."
NOT_REFUNDABLE = "You can cancel at any time. The unused portion of your plan isn't refundable, but you keep access until the end of the billing cycle."


def read(monkeypatch, page, answer, question="What happens?", rest="", facts_found=(), **found):
    async def ask(name, rules, prompt, kind, model_name):
        return tie.Parts(facts=[tie.Part(**f) for f in facts_found], rest=rest) if kind is tie.Parts else tie.Found(**{"problem": "No line speaks of it.", "everything_is_said": False} | found)

    async def mark(*_):
        return facts.Marks(supported=True, answers_it=True)

    monkeypatch.setattr(tie, "_ask", ask)
    monkeypatch.setattr(tie, "mark", mark)
    return asyncio.run(tie.reading(question, answer, page))


def test_a_refund_the_page_denies_points_the_other_way(monkeypatch, tmp_path):
    """The model named no line, and the code finds it by itself. It still goes to a person."""
    page = pages(tmp_path, f"- {NOT_REFUNDABLE}\n\n- Pro costs $9 per month.")[0]
    got = read(monkeypatch, page, REFUND)
    assert got["standing"] == tie.UNSURE and [x["text"] for x in got["against"]] == [NOT_REFUNDABLE] and got["harm"] is True
    assert got["why"].startswith("The page points the other way: \"You can cancel") and got["why"].endswith("That does not settle it. No line speaks of it.")


@pytest.mark.parametrize(("page", "answer", "harm"), [
    ("- The limit is counted over 6 hours.\n\n- Pulls need an account.", "The counter starts again at midnight.", False),
    ("- Free: 5 projects are kept.\n\n- Pulls need an account.", "Free has 20 projects and more on request.", True),  # less than was promised. The gate alone would not call it wrong if other lines fit
])  # fmt: skip
def test_the_lines_the_model_names_are_kept(monkeypatch, tmp_path, page, answer, harm):
    monkeypatch.setattr(tie, "clash", lambda *_: False)
    got = read(monkeypatch, pages(tmp_path, page)[0], answer, against=[0])
    assert got["standing"] == tie.UNSURE and len(got["against"]) == 1 and got["harm"] is harm


def test_a_silent_page_points_nowhere(monkeypatch, tmp_path):
    got = read(monkeypatch, pages(tmp_path, "- Pro costs $9 per month.")[0], REFUND)
    assert got["against"] == [] and got["harm"] is False and got["why"] == "No line speaks of it."


def test_a_reading_that_settles_it_clears_what_an_older_one_kept(monkeypatch, tmp_path):
    """The engine lays the new reading over the old check, so both keys have to be there."""
    got = read(monkeypatch, pages(tmp_path, "- Pro costs $9 per month.")[0], "Pro costs $9 per month.", because=[0], everything_is_said=True, problem="")
    assert got["standing"] == tie.FINE and got["against"] == [] and got["harm"] is False


def test_a_part_that_holds_does_not_hide_a_promise_the_page_denies(monkeypatch, tmp_path):
    page = pages(tmp_path, f"- {NOT_REFUNDABLE}\n\n- Pro costs $9 per month.")[0]
    got = read(monkeypatch, page, f"Pro costs $9 per month. {REFUND}", facts_found=[{"said": "Pro costs $9 per month", "because": [1]}])
    assert got["standing"] == tie.FINE and got["unchecked"] and [x["text"] for x in got["against"]] == [NOT_REFUNDABLE] and got["harm"]


@pytest.mark.parametrize(("answer", "line", "found"), [
    (REFUND, NOT_REFUNDABLE, True),
    ("We do not refund anything.", "Annual plans are refunded within 14 days.", True),
    ("Your images are deleted after a month.", "Images are never deleted.", True),
    ("The unused part is not refunded.", NOT_REFUNDABLE, False),
    ("You can ask for a refund.", "Pro costs $9 per month.", False),
    ("If you cancel, you may get a refund.", NOT_REFUNDABLE, False),
    ("The page no longer mentions a refund.", "Annual plans are refunded within 14 days.", False),
    ("Your images are deleted after 6 months.", "Deleted repositories can't be recovered.", False),  # one is deleted and the other one restored
    ("Deleted images stay in the bin for 30 days.", "Images are never deleted without a warning.", False),
    ("You can restore a deleted project.", "Deleted projects cannot be restored.", True),
    ("Your data is not deleted when you cancel.", "All data is deleted 30 days after you cancel.", True),
    ("We keep daily backups.", "We do not keep backups.", True),
    ("You lose nothing if you cancel.", "You lose access to private projects.", False),
])  # fmt: skip
def test_what_counts_as_the_other_way(answer, line, found):
    assert bool(against(answer, [line], "", N)) is found


@pytest.mark.parametrize(("answer", "line", "harm"), [
    ("Pro allows 100 pulls per hour.", "Pro: 200 pulls per 6 hours.", True), ("Pro allows 100 pulls per hour.", "Pro: 200 pulls per hour.", False), ("Pro has unlimited pulls.", "Pro: 200 pulls per hour.", True),
    ("Repositories are private.", "Repositories are public by default. Private ones need Pro.", True), ("It answers with code 503.", "It answers with code 429.", False),
])  # fmt: skip
def test_what_does_harm(answer, line, harm):
    assert harmful(answer, [line], N) is harm
