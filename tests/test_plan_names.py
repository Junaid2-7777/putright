"""Whom an answer names. "The Pro plan costs $12" was refused on a line that names no plan, and "Pro costs $12" passed."""
import pytest

from putright.fact_gate import Names, loose

N = Names(brand=("Slack",), plans=("Free", "Pro", "Business+", "Team"), paid=("Pro", "Business+", "Team"), free="Free", counted=(("pull", "pulls?"),))
PRICE = "$12 per month, billed yearly."


@pytest.mark.parametrize("answer", [
    "Pro costs $12 per month, billed yearly.", "The Pro plan costs $12 per month, billed yearly.", "Yes, Pro costs $12 per month, billed yearly.", "Slack Pro costs $12 per month, billed yearly.", "Pro: $12 per month, billed yearly.",
    "Business+ costs $12 per month, billed yearly.", "It is billed yearly. Pro is $12 per month, billed yearly.",
])  # fmt: skip
def test_a_plan_is_checked_wherever_it_stands(answer):
    assert any("which the statements do not" in w for w in loose(answer, [PRICE], "What does Pro cost?", N)), answer
    assert not any("which the statements do not" in w for w in loose(answer, [f"Pro and Business+: {PRICE}"], "What does Pro cost?", N)), answer


@pytest.mark.parametrize(("answer", "line"), [
    ("Pro costs $12 per month.", "Each plan costs $12 per month."), ("Free pulls are counted per hour.", "Every free pull is counted per hour."), ("Team members can pull 5 times per hour.", "Members of a team can pull 5 times per hour."),
])  # fmt: skip
def test_a_word_that_only_looks_like_a_plan_is_let_through(answer, line):
    assert not any("which the statements do not" in w for w in loose(answer, [line], "", N))


def test_the_price_of_another_plan_does_not_pass_as_the_price_of_pro():
    lines = ["₹294.75 per user/month, when paying monthly", "₹668.25 per user/month, when paying monthly"]
    for answer in ("Pro costs ₹668.25 per user per month when paying monthly.", "Business+ costs ₹294.75 per user per month when paying monthly."):
        assert loose(answer, lines, "What does Pro cost?", N), answer
