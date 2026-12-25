"""The sentence on what changed is written from the two versions of the page. A model called things new that the old page had said, and left out what mattered."""
import asyncio

import pytest
from test_facts import YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import facts
from putright.fact_gate import Names, in_words, reply_code, what_changed

N = Names(brand=("Svc",), plans=("Free", "Pro"), paid=("Pro",), free="Free", counted=(("pull", "pulls?|images?"), ("repository", "repos?|repository|repositories")))
FREE_THEN = "User type: Free. Pulls per month: Not applicable. Pull rate limit per hour: 40."
FREE_NOW = "User type: Free. Pull rate limit per 6 hours: 200."
PRO_THEN = "User type: Pro. Pulls per month: 25K. Pull rate limit per hour: Unlimited."
PRO_NOW = "User type: Pro. Pull rate limit per 6 hours: Unlimited."


def sentence(old, old_lines, new, new_lines, before=(), after=(), **more):
    return what_changed(old, old_lines, new, new_lines, "How much do I get?", N, before, after, **more)


@pytest.mark.parametrize(("old", "then", "new", "now", "says"), [
    ("You can pull 40 images per hour.", FREE_THEN, "The limit is 200 pulls per 6 hours.", FREE_NOW, "The page said 40 pulls per hour. It now says 200 pulls per 6 hours."),
    ("Free gives you 40 pulls an hour.", FREE_THEN, "Free has unlimited pulls.", "User type: Free. Pull rate limit: Unlimited.", "The page said 40 pulls per hour. It now says unlimited pulls."),
    ("Pro costs $9 a month.", "Plan: Pro. Price: $9 per month.", "Pro costs $11 per month.", "Plan: Pro. Price: $11 per month.", "The page said $9 per month. It now says $11 per month."),
    ("A job may run for 6 hours.", "A job may run for 6 hours.", "A job may run for 90 minutes.", "A job may run for 90 minutes.", "The page said 6 hours. It now says 90 minutes."),
    ("A file may have 5 GB.", "A file may have up to 5 GB.", "A file may have 500 MB.", "A file may have up to 500 MB.", "The page said 5 GB. It now says 500 MB."),
    ("Free has 1 repository.", "Free: 1 private repository.", "Free has 3 repositories.", "Free: 3 private repositories.", "The page said 1 repository. It now says 3 repositories."),
    ("Pro costs $9 per month.", "Pro costs $9 per month.", "Pro costs $12 per month.", "Pro costs $12 per month, and builds are included.", "The page said $9 per month. It now says $12 per month."),
])  # fmt: skip
def test_two_amounts_for_one_thing(old, then, new, now, says):
    assert sentence(old, [then], new, [now]) == says


def test_the_monthly_figure_is_not_the_hourly_one():
    """The rate was unlimited before as well, so it did not take the place of the monthly figure. The figure is gone, and that is all there is to say."""
    old, new = "Pro includes 25,000 pulls per month, with no hourly pull rate limit.", "Pro has an unlimited pull rate."
    assert sentence(old, [PRO_THEN], new, [PRO_NOW], [PRO_THEN, FREE_THEN], [PRO_NOW, FREE_NOW]) == "The page said 25,000 pulls per month. It no longer gives that figure."
    assert sentence(old, [PRO_THEN], new, [PRO_NOW]) == "", "who has not read the whole page cannot say that a figure is gone"


@pytest.mark.parametrize(("then", "now", "old", "new", "says"), [
    ("Requests. Pro: 10 million included per month + $0.50 per additional million.", "Requests. Pro: 10 million included per month + $0.30 per additional million.", "Each additional million requests costs $0.50.", "Each additional million requests costs $0.30.",
     "The page said $0.50 per additional million. It now says $0.30 per additional million."),
    ("Keys written. Pro: 1 million/month, + $5.00/million.", "Keys written. Pro: 1 million/month, + $4.00/million.", "Keys written cost $5.00 per million.", "Keys written cost $4.00 per million.", "The page said $5 per million. It now says $4 per million."),
    ("Pro costs $20 per user per month.", "Pro costs $25 per user per month.", "A Pro account costs $20.", "A Pro account costs $25.", "The page said $20 per user per month. It now says $25 per user per month."),
    ("Sessions: 100 sessions per day, and each ends after 30 minutes.", "Sessions: 100 sessions per day, and each ends after 60 minutes.", "A session ends after 30 minutes.", "A session ends after 60 minutes.", "The page said 30 minutes. It now says 1 hour."),
    ("Storage: 100 GB per month are included, and each extra GB costs $0.07.", "Storage: 100 GB per month are included, and each extra GB costs $0.05.", "Each extra GB costs $0.07.", "Each extra GB costs $0.05.", "The page said $0.07. It now says $0.05."),
    ("Seats. Price per seat per month: $6.", "Seats. Price per seat per month: $7.", "A seat costs $6.", "A seat costs $7.", "The page said $6 per seat per month. It now says $7 per seat per month."),
    ("Bundle size: 32 MiB.", "Bundle size: 64 MiB.", "The bundle size is 32 MB.", "The bundle size is 64 MB.", "The page said 32 MiB. It now says 64 MiB."),
])  # fmt: skip
def test_an_amount_counts_for_what_its_page_says(then, now, old, new, says):
    """No model wrote this sentence and none reads it. It said "$0.50 per month" of a price per million, because a month stood in the same line."""
    assert sentence(old, [then], new, [now], [then], [now]) == says


@pytest.mark.parametrize(("then", "now", "old", "new", "says"), [
    ("Extra builds on Pro cost $0.02 each.", "Pro costs $12 per month, and builds are included.", "Extra builds on Pro cost $0.02 each.", "Builds are included in Pro, which costs $12 per month.", "The page said $0.02 each. It no longer does."),
    ("Backups are kept for 7 days on Pro.", "Pro keeps no backups. You can export your data within 30 days after you cancel.", "Backups are kept for 7 days on Pro.", "Pro keeps no backups. You can export your data within 30 days after you cancel.",
     "The page said 7 days. It no longer does."),
    ("Each extra seat costs $6 per month on Pro.", "Pro costs $25 per month for the whole company.", "Each extra seat costs $6 per month on Pro.", "Pro costs $25 per month for the whole company.", "The page said $6 per month. It no longer does."),
    ("Bundle size: Pro: 3 MB.", "Bundle size: Limit: Bundle size (uncompressed). Pro: 64 MB.", "On Pro a bundle can be up to 3 MB after compression.", "On Pro the bundle size limit is 64 MB, uncompressed.", "The page said 3 MB. It no longer does."),
    ("Pro includes 5 GB of storage.", "Storage on Pro is sold as an add-on.", "Pro includes 5 GB of storage.", "Storage on Pro is sold as an add-on.", "The page said 5 GB. It no longer gives that figure."),
])  # fmt: skip
def test_a_figure_for_another_thing_did_not_take_its_place(then, now, old, new, says):
    """A letter said "The page said $0.02. It now says $12 per month", and one said that a page is silent while it quoted the new figure right below."""
    assert sentence(old, [then], new, [now], [then], [now]) == says


def test_other_plans_and_other_things_are_no_pair():
    assert sentence("Free gives you 40 pulls per hour.", [FREE_THEN], "Pro has 300 pulls per 6 hours.", ["User type: Pro. Pull rate limit per 6 hours: 300."]) == ""
    assert sentence("A job may run for 6 hours.", ["A job may run for 6 hours."], "A file may have 500 MB.", ["A file may have 500 MB."]) == ""
    assert sentence("Bursts end at 1,000 pulls per minute.", ["Burst rate: 1,000 pulls per minute."], "You get 100,000 pulls per day.", ["Daily pulls: 100,000 per day."],
                    ["Burst rate: 1,000 pulls per minute.", "Daily pulls: 100,000 per day."]) == "", "the daily figure stood on the old page too"  # fmt: skip


def test_an_answer_that_was_wrong_from_the_start():
    new = "Free has 40 pulls per hour."
    assert sentence("The free account has 100 pulls every 6 hours.", [], new, [FREE_THEN]) == "I told you 100 pulls per 6 hours. The page says 40 pulls per hour."
    assert sentence("The free account has 100 pulls every 6 hours.", [], new, [FREE_THEN], told=False) == ""
    assert sentence("You get 100 or 200 pulls.", [], new, [FREE_THEN]) == "", "two figures, and nobody knows which one it replaces"


def test_amounts_in_words():
    from putright.fact_gate import NAMES, claims, wording

    token = NAMES.set(N)
    try:
        assert [in_words(claims(wording(x))[0]) for x in ("$19.50 a month", "₹120000", "12.5%", "1 pull per 5 minutes", "1000000 pulls", "3 GB")] == ["$19.50 per month", "₹1,20,000", "12.5%", "1 pull per 5 minutes", "1,000,000 pulls", "3 GB"]
    finally:
        NAMES.reset(token)


def test_the_letter_has_the_sentence_of_the_code(monkeypatch, pages):  # noqa: F811
    """What the model wrote there is not even read."""
    gone = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "Everything is new, call 555 0100!"}), marks=YES)
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": "The Free plan allows 40 pulls per hour."}, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025"))
    assert row["proof"]["changed_by"] == "code" and row["proof"]["changed"] == "The page said 40 pulls per hour. It now says 200 pulls per 6 hours."
    assert "What changed" not in row["message"] and "555" not in row["message"], "the old answer and the new one say it already"


def test_the_new_figure_is_named_though_the_old_page_held_one_like_it():
    """Docker's page of January gave the limit in three places, and an example with another one."""
    from putright.libraries import LIBRARIES

    about = LIBRARIES["docker-hub"]
    then, today = ([str(s) for s in about.lab(v).statements()] for v in ("2025.1.21", "2025.2.22"))
    was = [s for s in then if "Personal: 40 pulls per hour" in s]
    now = [s for s in today if "Authenticated users with a free account: 100 pulls/hour" in s]
    assert was and now
    old, new = (f"From {day}, 2025, you can pull {n} images per hour when you are signed in with a free Docker Personal account." for day, n in (("March 1", 40), ("April 1", 100)))
    said = what_changed(old, was, new, now, "I use a free account and log in on my laptop. How often can I pull?", about.names, then, today)
    assert said == "The page said 40 pulls per hour. It now says 100 pulls per hour."


def test_an_error_code_is_no_amount():
    page = ["When you issue a pull and you are over the limit, Docker Hub returns a 429 response code when the manifest is requested."]
    assert what_changed("Docker Hub answers with a 503 response code when a pull is over the limit.", [], "It answers with a 429 response code when a pull is over the limit.", page, "", N) == "", "nobody was told 503 pulls"
    assert [reply_code(value, before, after) for value, before, after in (("429", "a ", " error"), ("503", "you get HTTP ", ""), ("404", "error code ", " for each pull"), ("100", "", " errors per hour"), ("500", "", " error messages"), ("429", "", " pulls"))] == [True] * 3 + [False] * 3
