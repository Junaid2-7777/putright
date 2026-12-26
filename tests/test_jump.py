"""A figure that jumps from one version of a page to the next may be a slip on the page, and a change may matter although a model says that it does not."""
import asyncio

import pytest
from test_outcome import N, fix

from putright import facts
from putright.fact_gate import another_matter, jump


def leap(before, after, old, new):
    return jump(old, [before], new, [after], "What applies?", N, [before])


@pytest.mark.parametrize(("before", "after", "old", "new", "said"), [
    ("Docker Pro costs $12 per month.", "Docker Pro costs $1.20 per month.", "Docker Pro costs $12 per month.", "Docker Pro costs $1.20 per month.", {"from": "$12 per month", "to": "$1.20 per month"}),
    ("Docker Pro costs $12 per month.", "Docker Pro costs $120 per month.", "Docker Pro costs $12 per month.", "Docker Pro costs $120 per month.", {"from": "$12 per month", "to": "$120 per month"}),
    ("User type: Pro. Pulls per day: 100.", "User type: Pro. Pulls per day: 500.", "Docker Pro allows 100 pulls per day.", "Docker Pro allows 500 pulls per day.", {"from": "100 pulls per day", "to": "500 pulls per day"}),
    ("User type: Pro. Pulls per day: 100.", "User type: Pro. Pulls per day: 300.", "Docker Pro allows 100 pulls per day.", "Docker Pro allows 300 pulls per day.", {}),
    ("User type: Personal. Pull rate limit per hour: 40.", "User type: Personal. Pull rate limit per 6 hours: 200.", "Personal allows 40 pulls per hour.", "Personal allows 200 pulls per 6 hours.", {}),  # five times the number, and less than before
    ("User type: Pro. Pulls per day: 100.", "User type: Pro. Pulls per day: Unlimited.", "Docker Pro allows 100 pulls per day.", "Docker Pro allows unlimited pulls.", {}),
])  # fmt: skip
def test_only_a_figure_five_times_as_large_or_as_small_is_a_jump(before, after, old, new, said):
    assert leap(before, after, old, new) == said


def test_the_desk_gets_both_figures(monkeypatch, tmp_path):
    prices = [f"Docker Pro costs ${x} per month." for x in (12, "1.20")]
    row, _ = fix(monkeypatch, tmp_path, "What does Pro cost?", prices[0], *prices, ("stated", {"answer": prices[1], "because": [0], "changed": ""}))
    assert row["status"] == "repaired" and row["proof"]["jump"] == {"from": "$12 per month", "to": "$1.20 per month"}


@pytest.mark.parametrize(("old", "new", "differs"), [
    ("No, version checks do not count towards usage pricing.", "No. Version checks do not count towards pull rate limits.", True),
    ("Docker Pro allows 100 pulls per day.", "Docker Pro has a pull limit.", True),
    ("Docker Pro may do that.", "Docker Team may do that.", True),
    ("A cache is deleted after 7 days.", "A cache is kept for 7 days.", True),
    ("Docker Pro allows 100 pulls per day.", "Docker Pro and Docker Team allow 100 pulls per day, and each pull counts once.", False),
    ("An upload may take 5 minutes.", "An upload may take 300 seconds.", False),
    ("Version checks do not count.", "No. Version checks are not counted.", False),
    ("Refunds are possible. You also get support.", "You also get support.", True),
    ("Docker Pro and Docker Team may do that.", "Docker Team may do that.", False),  # one plan is dropped beside another. The details say that the second model decides about it
])  # fmt: skip
def test_what_is_gone_from_the_answer_matters(monkeypatch, old, new, differs):
    assert another_matter(old, new, "What applies?", N) is differs


def test_no_model_can_say_that_another_rule_is_the_same(monkeypatch, tmp_path):
    """The recorded desk kept such a change quiet: "both answers say that version checks do not count"."""
    asked = []

    async def ask(*more):
        asked.append(more[0])
        return facts.Compared(matters=False, why="Both say that version checks do not count.")

    monkeypatch.setattr(facts, "_ask", ask)
    here = type("P", (), {"names": N})()
    say = lambda old, new: asyncio.run(facts.nothing_changes("Do version checks count?", old, new, [], here))  # noqa: E731
    assert say("Version checks do not count towards usage pricing.", "Version checks do not count towards pull rate limits.") == "" and asked == []
    assert say("Version checks do not count.", "No. Version checks are not counted.") == "Both say that version checks do not count." and len(asked) == 1
