"""That a page no longer mentions something does not mean that it does not happen. And what the page said before is no news."""
import asyncio

import pytest
from test_facts import pages, script, words_of_the_model  # noqa: F401  (the page of a service and its stand-in models)

from putright.fact_gate import Names, against, bears, endless_rate, loose
from putright.facts import CannotSay, state
from putright.libraries import LIBRARIES, ROOT, from_pages
from putright.pages import Pages

N = Names(brand=("Svc",), plans=("Free", "Pro"), paid=("Pro",), free="Free", counted=(("pull", "pulls?"), ("project", "projects?")))
UNLIMITED = "User type: Pro. Pull rate limit per 6 hours: Unlimited."
FAIR = "Fair use: Excessive data transfer or pull rates can lead to throttling, or additional charges."


def refused(answer, *lines, question="What happens?"):
    return [w for w in loose(answer, list(lines), question, N) if "no statement denies" in w or "turns a statement round" in w]


@pytest.mark.parametrize(("answer", "lines"), [
    ("Pro has an unlimited pull rate, so going over an included amount does not incur an on-demand pull charge.", [UNLIMITED, FAIR]),  # the page had only stopped speaking of the charge
    ("There are no charges for extra pulls.", [UNLIMITED]),
    ("You can go over it without a fee.", [UNLIMITED, FAIR]),
    ("You will not see an error.", ["When you are over the limit, the registry returns a 429 response."]),
    ("We take no requests to change it.", ["To request a higher limit, fill in the form for limit increases."]),
    ("Your data is never deleted.", ["Data is kept for 30 days on the Free plan."]),
])  # fmt: skip
def test_a_denial_needs_a_line_that_denies_it(answer, lines):
    assert any("the page no longer states" in why for why in refused(answer, *lines)), "refused, and the agent is told how to word it"


FEBRUARY = "2025.2.22"  # the day on which a line of Docker's page spoke of "users with a free Personal account"


@pytest.mark.parametrize("answer", [
    "Docker Pro has an unlimited pull rate, and there is no on-demand charge for exceeding an included pull amount.", "With Docker Pro, going over the included pulls costs you nothing.", "There is no on-demand charge for exceeding an included pull amount.",
])  # fmt: skip
def test_an_account_that_is_free_says_nothing_of_what_others_pay(answer):
    """The claim came back in a trial recording, and it passed beside this one line of all five versions of the page."""
    page = LIBRARIES["docker-hub"].lab(FEBRUARY)
    said = [str(s) for s in page.statements()]
    lines = [next(x for x in said if words in x) for words in ("User type: Pro (authenticated). Pull rate limit per hour: Unlimited.", "users with a free Personal account have", "Fair use: When utilizing")]
    question = "What happens if I go over my included pulls on Docker Pro?"
    assert any("no statement denies" in why for why in loose(answer, lines, question, page.names))
    assert not loose("Docker Pro has an unlimited pull rate.", lines, question, page.names)


@pytest.mark.parametrize(("answer", "line", "fine"), [
    ("There is no charge for extra pulls on Pro.", "Free: 40 pulls per hour. Pro: 90 pulls per hour. Charges: see the price page.", False),  # the name of a plan
    ("There is no charge for extra pulls on Free.", "The Free plan includes 40 pulls per hour. Charges: see the price page.", False), ("There is no charge for extra pulls.", "Users with a free account get 40 pulls. Charges: see the price page.", False),
    ("There is no charge for extra pulls on Pro.", "Free: extra pulls are free of charge. Pro: 90 pulls per hour.", False), ("There is no charge for extra pulls on Pro.", "Free: 40 pulls per hour. Pro: extra pulls are free of charge.", True),
    ("The Free plan has no monthly charge.", "Users of the Free plan get 40 pulls. Charges: see the price page.", True), ("There is no charge for extra pulls.", "Extra pulls are free of charge.", True),
    # what the line calls free has to be the thing itself, and not another one in the same line
    ("There is no charge for storage.", "Guests are free. Storage is billed per GB.", False), ("Storage is not charged.", "Storage is billed per GB, but uploads are free.", False), ("Members are not charged.", "Guests are free of charge.", False), ("Pro is not charged.", "Start for free. Pro: $9 per month.", False),
    ("You do not pay for guests.", "Guests can look at a board. They are free.", True), ("Uploads are not charged.", "Uploads count towards your storage, but are free.", True),
    # in a row "Free" can be a price as well as the name of a plan
    ("You do not pay for egress on Pro.", "Egress. Free: Free. Pro: Free.", True), ("You do not pay for egress.", "Egress (data transfer). Free: Free. Hot storage: Free.", True), ("You do not pay for egress on Pro.", "Egress. Free: Free. Pro: $1 per GB.", False),
    ("You do not pay for storage.", "Egress. Free: Free. Hot storage: Free.", False), ("You do not pay for guests on Pro.", "Plan: Free. Price: $0. Guests: 5.", False),
    ("Extra pulls are not charged.", "Extra pulls are charged. To avoid charges, upgrade to Pro.", False), ("With Pro you avoid charges for extra pulls.", "Extra pulls are charged. To avoid charges, upgrade to Pro.", True),
])  # fmt: skip
def test_what_is_free_has_to_be_the_thing_and_the_plan_of_the_answer(answer, line, fine):
    assert any("no statement denies" in why for why in refused(answer, line)) is not fine


def test_what_a_real_table_calls_free_for_everybody_costs_nothing():
    """The first "Free" of "Free: Free." is a plan, and the second one is a price. Read as two names of a plan, a true sentence about R2 was refused."""
    page = from_pages(ROOT / "data" / "pages" / "cloudflare-workers").lab("2026.11.18")
    line = next(str(s) for s in page.statements() if str(s).startswith("R2: Egress"))
    assert not loose("Egress from R2 is free, so you do not pay for data transfer to the Internet.", [line], "What does R2 egress cost?", page.names)


@pytest.mark.parametrize("answer", ["You won't see an error.", "Yes, you won't see an error."])
def test_a_reason_quotes_the_words_that_were_written(answer):
    """The rules read "won't" as "wo not" and "no limit" as "unlimited". A reason with such a quote is about words that nobody wrote."""
    assert any('"you won\'t see an error."' in why.lower() for why in refused(answer, "When you are over the limit, the registry returns a 429 response."))


@pytest.mark.parametrize("words", [
    "On Pro you avoid any on-demand pull charges.", "On-demand pull charges were removed for Pro.", "On-demand charges for pulls have been dropped.", "On-demand charges for pulls are gone.", "Going over the amount is exempt from charges.", "The overage fee has been waived.",
    "Pro has unlimited pulls. On-demand charges: none.", "The page no longer lists an on-demand charge and none applies.", "The page no longer lists an on-demand charge, which means that extra pulls are not billed.",
    "The page no longer lists an on-demand charge, meaning you pay nothing for extra pulls.", "The page no longer lists an on-demand charge, therefore extra pulls are not charged.",
])  # fmt: skip
def test_a_denial_is_one_in_other_words_too(words):
    """The same false claim as "does not incur a charge", which was the only one that was stopped."""
    assert refused(words, UNLIMITED, FAIR, "Pro includes unlimited private projects.")


@pytest.mark.parametrize(("answer", "line"), [
    ("Refunds are not possible.", "We offer no refunds."), ("Refunds are not possible.", "Payments are non-refundable."), ("Svc does not give refunds.", "All fees are nonrefundable."), ("No refunds are given.", "All fees are non-refundable."), ("Refunds are not possible.", "Refunds are excluded."),
    ("Refunds are possible within 14 days.", "You can ask for a refund within 14 days."), ("You can be reimbursed within 14 days.", "We refund you within 14 days."), ("Refunds are not possible after 14 days.", "Refunds are only possible within 14 days."),
    ("Deleted projects cannot be recovered.", "A deleted project cannot be restored."), ("SSO is not available on Free.", "Feature: SSO. Free: Not available. Pro: Available."), ("You get a refund.", "Refunds go to the card you paid with. Unused time is not refunded."),
])  # fmt: skip
def test_a_true_answer_on_refunds_may_use_its_own_words(answer, line):
    """ "Refunds" did not follow from "a refund", and "not possible" needed a line with the word "possible"."""
    assert not loose(answer, [line], "", N)


@pytest.mark.parametrize(("answer", "line"), [
    ("You can get a refund.", "Payments are not refundable."), ("You get a refund at any time.", "All fees are non-refundable."), ("Yes, we refund you.", "Refunds are excluded."), ("Deleted projects can be restored.", "A deleted project cannot be restored."),
    ("SSO is not available.", "Audit logs are only available on Pro."), ("Export is not supported.", "Internet Explorer is not supported."), ("Refunds are not possible.", "It is not possible to change the region. Refunds are paid within 5 days."),
])  # fmt: skip
def test_no_answer_promises_what_its_line_denies_or_denies_another_thing(answer, line):
    assert loose(answer, [line], "", N)


def test_a_line_that_says_non_refundable_points_the_right_way():
    """It counted as a promise: it spoke against the right answer "you cannot get a refund" and not against the wrong one."""
    line = "Payments are non-refundable."
    assert against("Yes, you can get a refund.", [line], "", N) == [0] and against("You cannot get a refund.", [line], "", N) == [] == against("No refunds are given.", [line], "", N)


def test_two_things_without_a_limit_are_two_things():
    line = "Pro includes unlimited private projects."
    assert loose("Pro has no storage limit.", [line], "", N) and loose("Pro has unlimited storage.", [line], "", N)
    assert not loose("Pro has unlimited private projects.", [line], "", N) and not loose("There is no limit on private projects with Pro.", [line], "", N)
    assert not loose("Yes, it is unlimited on Pro.", [UNLIMITED], "Is the pull rate unlimited?", N)


@pytest.mark.parametrize(("answer", "line"), [
    ("The figure of 25,000 pulls per month is gone.", "Pro: 25,000 pulls per month."), ("The price of 9 USD was dropped from the page.", "Pro: 9 USD."), ("The fee for extra pulls was removed.", "We removed the fee for extra pulls."),
    ("To avoid extra charges, buy minutes in advance.", "Buy minutes in advance to avoid extra charges."), ("It doesn't matter which region you use.", "The limits are the same in all regions."),
    ("Pro has no pull rate limit.", UNLIMITED), ("Egress isn't billed.", "Egress is free of charge."), ("There is no way to raise it.", "This limit cannot be raised."), ("Unused minutes are gone at the end of the month.", "Unused minutes are gone at the end of the month."),
    ("The page no longer states a charge, and the pull rate is unlimited.", UNLIMITED), ("The pages do not state a charge, which is all I can say.", UNLIMITED),
])  # fmt: skip
def test_words_that_only_look_like_a_denial_pass(answer, line):
    assert not refused(answer, line)


@pytest.mark.parametrize(("answer", "line"), [
    ("Version checks do not count towards the pull limit.", "Version checks do not count towards usage pricing or the pull limit."),
    ("You can't raise that limit on the Free plan.", "Free plan: this limit is not configurable."),
    ("You cannot buy it any more.", "Bundled is no longer available for purchase."),
    ("Unused minutes do not roll over.", "Unused minutes are lost at the end of the month and don't rollover."),
    ("You don't pay for them.", "Requests to static assets are free and unlimited."),
    ("Requests to static assets have no cap.", "Requests to static assets are free and unlimited."),
    ("Without an account you can pull 10 images per hour.", "Pulls without an account: 10 per hour."),
    ("The page no longer states a charge for extra pulls.", UNLIMITED),
    ("The pages do not give a storage size.", UNLIMITED),
    ("If you do not sign in, the limit is lower.", "The limit is lower for users who are not signed in."),
    ("It allows no more than 3 projects.", "Free: up to 3 projects."),
    ("The limits start on April 1, not March 1.", "The limits start on April 1."),
    ("No. Projects are deleted after a week.", "Projects are deleted after 7 days."),
])  # fmt: skip
def test_a_true_denial_passes(answer, line):
    assert not refused(answer, line)


@pytest.mark.parametrize(("text", "bad"), [
    ("Pro has an unlimited pull rate per 6 hours.", True), ("You get unlimited pulls an hour.", True), ("Pulls are unlimited on a monthly basis.", True),
    ("Pro has no hourly limit.", False), ("Pro has an unlimited pull rate.", False), ("You get unlimited pulls for 9 USD a month.", False), ("Repositories are unlimited, and you get 200 pulls per 6 hours.", False),
])  # fmt: skip
def test_what_is_unlimited_has_no_period(text, bad):
    assert bool(endless_rate(text)) is bad


def two_versions(tmp_path, before, now):
    out = []
    for day, text in (("2025-05-01", before), ("2025-06-01", now)):
        (tmp_path / day).mkdir()
        (tmp_path / day / "limits.md").write_text("# Limits\n\n" + text + "\n", encoding="utf-8")
        out.append(Pages("Svc", tmp_path, day, N))
    return out


BEFORE = "- Pro: 25,000 pulls per month. Pro has an unlimited pull rate per hour.\n\n- Storage is subject to fair use.\n"
NOW = "- Pro has an unlimited pull rate per 6 hours.\n\n- Storage is subject to fair use.\n"


@pytest.mark.parametrize(("answer", "changed", "why"), [
    ("Pro has an unlimited pull rate.", "The figure of 25,000 pulls per month is gone.", ""),
    ("Pro has an unlimited pull rate per 6 hours.", "The figure of 25,000 pulls per month is gone.", "makes no sense"),
    ("Pro now has an unlimited pull rate.", "The figure of 25,000 pulls per month is gone.", "is called new"),
    ("Pro has an unlimited pull rate. Storage is now subject to fair use.", "The figure of 25,000 pulls per month is gone.", "is called new"),
    ("Pro has an unlimited pull rate.", "The figure of 25,000 pulls per month is gone; Pro has an unlimited pull rate, subject to fair use.", "as new"),
    ("Pro has an unlimited pull rate.", "Storage is now subject to fair use.", "as new"),
])  # fmt: skip
def test_what_the_old_page_said_is_no_news(monkeypatch, tmp_path, words_of_the_model, answer, changed, why):  # noqa: F811
    before, now = two_versions(tmp_path, BEFORE, NOW)
    script(monkeypatch, ("search", {"words": "pull rate storage"}), ("stated", {"answer": answer, "because": [0, 1], "changed": changed}))
    gone = [{"page": "Limits", "under": "Limits", "text": before.statements()[0].text}]
    said = asyncio.run(state("How many pulls does Pro include?", now, None, "Pro includes 25,000 pulls per month.", gone, before=before))
    refusals = " ".join(step["about"] for step in said.steps if not step["ok"])
    assert why in refusals and bool(why) is bool(refusals), refusals or said.result
    if why == "as new":
        assert said.result.changed == "", "the message does without a sentence that was refused twice"
    elif why:
        assert isinstance(said.result, CannotSay)


CANCEL = "Stop a plan: You can cancel at any time before the next payment, but you can't pause or delay a plan. You keep the paid features until the end of the month."
REGION = "You can't change the region of an existing project."


@pytest.mark.parametrize(("answer", "line", "question", "fine"), [
    ("You can pause your plan at any time.", CANCEL, "Can I pause my plan?", False), ("You can delay a plan.", CANCEL, "Can I delay it?", False), ("Yes, you can pause it at any time.", CANCEL, "Can I pause my plan?", False),
    ("Yes, a plan can be paused.", CANCEL, "Can I pause my plan?", False), ("You are able to pause your subscription.", CANCEL, "Can I pause my plan?", False), ("You can cancel or pause a plan at any time.", CANCEL, "Can I pause my plan?", False),
    ("No, you can't pause a plan. You can cancel at any time before the next payment.", CANCEL, "Can I pause my plan?", True), ("You can cancel at any time before the next payment.", CANCEL, "Can I stop my plan?", True),
    ("You can pause and restart your plan whenever you like.", CANCEL, "Can I pause my plan?", False), ("You can pause a plan with no extra charge.", CANCEL, "Can I pause my plan?", False),
    ("You can remove a seat that is not in use.", "You can't remove seats that are in use.", "Can I remove a seat?", True), ("You can delete a project that has no members.", "You can't delete a project that has members.", "Can I delete a project?", True),
    ("You can delete a project without members.", "You can't delete a project with members.", "Can I delete a project?", True), ("You can remove a member who has projects.", "You can't remove a member who has projects.", "Can I remove a member?", False),
    ("Yes, you can change it at any time.", REGION, "Can I change the region of an existing project?", False), ("No, you cannot change it.", REGION, "Can I change the region of an existing project?", True),
    # the line forbids less, or something else, or another line allows it
    ("You can delete a project in its settings.", "You can't delete a project with members. Open the settings to delete a project.", "Can I delete a project?", True),
    ("You can cancel a plan in the billing page.", "You can't cancel a plan by email.", "Can I cancel?", True), ("You can export a board.", "Guests can't export a board.", "Can I export a board?", True),
    ("Guests can export a board.", "Guests can't export a board.", "Can guests export a board?", False), ("You can pause billing.", "You can't pause a plan.", "Can I pause billing?", True),
    ("On Pro you can add seats.", "Free: You can't add seats. Pro: You can add seats at any time.", "Can I add seats?", True), ("A file can be up to 5 GB, and you can store it for 30 days.", "Files can be up to 5 GB. Files can't be stored for more than 30 days.", "How long is a file stored?", True),
    ("You can see the logs, but you can't download them.", "Logs cannot be downloaded. You can see the logs.", "Can I download the logs?", True), ("You can see and download the logs.", "Logs cannot be downloaded. You can see the logs.", "Can I download the logs?", False),
])  # fmt: skip
def test_you_can_not_do_what_the_line_says_you_can_not(answer, line, question, fine):
    """ "You can pause a plan" passed beside "you can cancel, but you can't pause a plan": the line says "you can" too, and has every word of the answer."""
    assert any("a statement denies" in why or "turns a statement round" in why for why in loose(answer, [line], question, N)) is not fine
    assert fine or not bears(answer, [line], question, N), "and it bears nothing out"


def test_a_reason_quotes_the_words_of_the_page():
    """It said "you ca not pause or delay a plan", which nobody wrote."""
    why = " ".join(loose("You can pause a plan.", [CANCEL], "Can I pause my plan?", N) + loose("You will see an error.", ["You won't see an error."], "Is there an error?", N))
    assert "you can't pause or delay a plan" in why and "You won't see an error" in why and "ca not" not in why and "wo not" not in why
