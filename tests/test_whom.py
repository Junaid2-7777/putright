"""True answers in the words people use, which plain code once refused for a reason that made no sense, and the false ones beside them. Whom does "you" mean, what is only compared with, and what does "not unlimited" say?

They were found on the page /try, where a visitor writes the answer. The lines and the question are the ones of that page."""
import json

import pytest

from putright import try_it
from putright.fact_gate import loose
from putright.libraries import LIBRARIES

CASE = json.loads(try_it.files()["try.json"])["cases"]["typed"]
LINES, NAMES = [line["says"] for line in CASE["lines"]], LIBRARIES["docker-hub"].names


def refused(answer, question=CASE["question"], lines=LINES):
    return loose(answer, lines, question, NAMES)


@pytest.mark.parametrize("answer", [
    # "not unlimited" needs no line that says so, if the page gives these people a figure
    "No, it is not unlimited. With a free account you get 200 pulls per 6 hours.", "Not unlimited: 200 pulls per 6 hours.", "Personal accounts do not get unlimited pulls.", "Your free account isn't unlimited, it gets 200 pulls per 6 hours.",
    "There is no unlimited pulling on a free account: 200 pulls per 6 hours is the limit.", "You can not pull as often as you like. The limit is 200 pulls per 6 hours.",
    # after a sentence about others, "you" is the person who asked
    "Docker Pro users have no limit, but you have 200 pulls per 6 hours.", "Only paid plans have unlimited pulls. You have 200 pulls per 6 hours.", "Docker Pro, Team and Business are unlimited. Yours is not: 200 pulls per 6 hours.",
    "The free plan is limited to 200 pulls per 6 hours; the paid ones are unlimited.",
    # "not all plans" is about no plan in particular
    "Not all plans have unlimited pulls. Docker Personal has 200 pulls per 6 hours.",
    # a plan that is only compared with
    "You get more than somebody who is not signed in: 200 pulls per 6 hours.", "Docker Personal has fewer pulls than Docker Pro, which has unlimited pulls.",
    # a table that gives every other plan a figure bears out "only"
    "Only Pro, Team and Business have unlimited pulls. On your free account it is 200 per 6 hours.",
    "You can pull 200 images per 6 hours, not per hour.", "Yes. Docker Pro has unlimited pulls, but your free Personal account has 200 per 6 hours.", "You can pull 200 images per 6 hours. If you want no limit, you need Docker Pro, Team or Business.",
])  # fmt: skip
def test_a_true_answer_in_the_words_people_use_passes(answer):
    assert refused(answer) == []


@pytest.mark.parametrize(("answer", "why"), [
    ("Docker Pro does not have unlimited pulls.", 'only one of the two denies "unlimited"'), ("Nobody has unlimited pulls.", "unlimited"), ("All plans have unlimited pulls.", 'says "unlimited pull" of Personal'), ("Team users are not unlimited.", 'only one of the two denies "unlimited"'),
    ("You can pull as often as you like.", 'says "unlimited" of Personal'), ("You do not have a limit.", 'says "unlimited" of Personal'),
    ("As on Docker Pro, pulls are unlimited on your free Personal account.", 'says "unlimited" of Personal'), ("Your free account has the same pull rate as Docker Pro: unlimited.", 'says "unlimited" of Personal'),
    ("Your free account works like Docker Pro, so you get unlimited pulls.", 'says "unlimited pull" of Personal'), ("Your free account gives you more than Docker Pro: unlimited pulls.", 'says "unlimited pull" of Personal'),
    ("Only Docker Business has unlimited pulls.", '"Only" does not follow'), ("Only Docker Pro has unlimited pulls, Docker Team has 200 per 6 hours.", '"Only" does not follow'),
    ("You can pull 200 images per hour, not per 6 hours.", "says per hour"), ("You do not get 200 pulls per 6 hours.", "this sentence denies it"), ("Upgrade to Docker Pro. You then get 200 pulls per 6 hours.", "of Pro"),
])  # fmt: skip
def test_the_false_one_beside_it_is_still_stopped(answer, why):
    assert any(why in reason for reason in refused(answer)), refused(answer)


def test_a_figure_for_one_thing_is_no_limit_for_another():
    """The page gives Docker Personal one private repository, and says that its public ones are unlimited."""
    line = "Plan: Personal. Public repositories: Unlimited. Private repositories: Up to 1."
    asks = "How many repositories do I get with Docker Personal?"
    assert refused("Docker Personal does not have unlimited private repositories.", asks, [line]) == [] != refused("Docker Personal does not have unlimited public repositories.", asks, [line])
    assert refused("Docker Personal does not have unlimited storage.", asks, [line])
    assert refused("It is not unlimited.", "How often can I pull?"), "nobody is named, and plans differ"


def test_a_denied_figure_may_still_be_a_limit():
    for answer in ("You cannot make more than 200 pulls in 6 hours.", "You do not get 200 pulls per 6 hours without signing in.", "You do not get more than 200 pulls per 6 hours."):
        assert not any("denies it" in reason for reason in refused(answer)), answer
