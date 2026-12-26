"""A figure of the page beside the condition, the row, the plan or the day of another one. Every number of such an answer stands on the page, so the rules that only look for numbers let all of these through."""
import pytest

from putright.fact_gate import Names, bears, loose

N = Names(brand=("Svc", "Workers"), plans=("Free", "Pro", "Team"), paid=("Pro", "Team"), free="Free", counted=(("request", "requests?"), ("build", "builds?"), ("repository", "repository|repositories"), ("pull", "pulls?|images?")))
YEAR = "Svc Pro costs $9 per month when billed annually and $11 per month when billed monthly."
SEATS = "Svc Team costs $15 per user per month if you pay yearly, or $19 per user per month if you pay monthly."
FILES = "An upload can be up to 100 MB and a project can be up to 1 GB."
BUILDS = "The first 500 builds are free, and each build after that costs $0.02."
TRIAL = "New customers get a free trial of 14 days. After the trial, you have 30 days to export your data."
WORDS = "Passwords must have at least 12 characters and at most 64 characters."
WRITING = "Svc Free allows 60 requests per minute for reading and 10 requests per minute for writing."
IDLE = "Accounts that are inactive for 90 days are locked, and after 180 days they are deleted."
FAILED = "If a payment fails, we try again after 3 days, and your account is locked after 14 days."
SLOW = "If you exceed the limit, requests are slowed down to 5 per minute. Below the limit, there is no delay."
SEAT = "Svc Pro includes 3 seats. Each extra seat costs $6 per month."
CRON = "CPU time: Limit: CPU time per Cron Trigger. Workers Free: 10 ms. Workers Paid: 5 min (default: 30 seconds) for intervals under 1 hour; 15 min for intervals of 1 hour or more."
KEYS = "Keys: Keys read. Free plan: 100,000 / day. Pro plan: 10 million/month, + $0.50/million."
QUEUE = "Queues: Message retention. Workers Free: 24 hours (non-configurable). Workers Pro: 4 days default, configurable up to 14 days."
RENEWAL = "Refunds are given within 14 days of the first payment. Renewals are not refunded."
C = Names(brand=("Workers",), plans=("Workers Free", "Workers Paid", "Free", "Paid"), paid=("Workers Paid", "Paid"), free="Free")


def why(answer, line, question="What applies?", names=N):
    return loose(answer, [line] if isinstance(line, str) else line, question, names)


@pytest.mark.parametrize(("untrue", "true", "line"), [
    ("Svc Pro costs $9 per month when billed monthly.", "Svc Pro costs $9 a month when billed annually.", YEAR),
    ("If you pay monthly, Svc Pro costs $9 per month.", "Billed monthly, Svc Pro is $11 per month.", YEAR),
    ("Svc Team costs $19 per user per month if you pay yearly.", "Svc Team costs $15 per user per month if you pay yearly.", SEATS),
    ("An upload can be up to 1 GB.", "An upload can be up to 100 MB.", FILES),
    ("An upload can be up to 1 GB, and a project up to 100 MB.", "A project can be up to 1 GB, and an upload up to 100 MB.", FILES),
    ("Every build costs $0.02.", "The first 500 builds are free. After that, each build costs $0.02.", BUILDS),
    ("The first 500 builds cost $0.02 each.", "Each additional build costs $0.02.", BUILDS),
    ("Svc Pro costs $6 per month.", "Each extra seat on Svc Pro costs $6 per month.", SEAT),
    ("The free trial lasts 30 days.", "The free trial lasts 14 days.", TRIAL),
    ("Passwords must have at least 64 characters.", "Passwords can have at most 64 characters.", WORDS),
    ("Passwords can have at most 12 characters.", "Passwords must have at least 12 characters.", WORDS),
    ("On Svc Free you can write 60 requests per minute.", "On Svc Free you can write 10 requests per minute.", WRITING),
    ("Inactive accounts are deleted after 90 days.", "Inactive accounts are deleted after 180 days.", IDLE),
    ("If a payment fails, your account is locked after 3 days.", "Your account is locked 14 days after a failed payment.", FAILED),
    ("Each request header can be 32 KB, and all of them together 16 KB.", "Each request header can be 16 KB, and all of them together 32 KB.", "Request headers observe a total limit of 32 KB, but each header is limited to 16 KB."),
    ("Below the limit, requests are slowed down to 5 per minute.", "Above the limit, requests are slowed down to 5 per minute.", SLOW),
])  # fmt: skip
def test_a_figure_keeps_its_condition(untrue, true, line):
    assert why(untrue, line) and not why(true, line), (why(untrue, line), why(true, line))
    assert bears(true, [line], "", N) and not bears(untrue, [line], "", N)


def test_a_price_from_a_day_on_is_the_one_of_that_day():
    lines = [YEAR, "From January 15, 2027, Svc Pro costs $12 per month."]
    assert not why("Svc Team includes 100 pulls per month, with the new limits taking effect on March 1, 2025.", ["Svc Team: 100 pulls per month.", "The new pull limits will take effect on March 1, 2025."]), "a day is no amount"
    assert why("From January 15, 2027, Svc Pro costs $11 per month.", lines) and not why("From January 15, 2027, Svc Pro costs $12 per month.", lines)


def test_an_amount_of_the_next_sentence_is_not_what_this_one_denies():
    line = "We do not enforce response body size limits. Cache limits apply: 512 MB for Svc Pro."
    assert why("The response body can be up to 512 MB on Svc Pro.", line) and not why("On Svc Pro the cache limit is 512 MB.", line)


def test_the_uncompressed_size_is_not_the_compressed_one():
    line = "Worker size: Limit: Worker size (uncompressed). Workers Free: 64 MiB. Workers Paid: 64 MiB."
    assert why("The 64 MiB limit applies to the gzip size of a Worker.", line, "How big can a Worker be?", C)
    assert why("A Worker can be up to 64 MiB after compression.", line, "How big can a Worker be?", C) and not why("A Worker can be up to 64 MiB, uncompressed.", line, "How big can a Worker be?", C)


def test_the_question_says_which_figure_was_asked_for():
    assert why("Svc Pro costs $9 per month.", YEAR, "What does Pro cost if I pay monthly?") and not why("Svc Pro costs $9 per month.", YEAR, "What does Pro cost if I pay for a year?")
    assert not why("Svc Pro costs $9 per month.", YEAR, "What does Pro cost?"), "true for some, and the second reader looks for what is missing"


def test_a_figure_keeps_the_size_it_holds_for():
    ask = "How much CPU time does a Cron Trigger get?"
    assert why("On Workers Paid, a Cron Trigger with an interval under 1 hour can use up to 15 minutes of CPU time.", CRON, ask, C)
    assert not why("On Workers Paid, a Cron Trigger with an interval of 1 hour or more can use up to 15 minutes of CPU time.", CRON, ask, C)


@pytest.mark.parametrize(("untrue", "true"), [
    ("On the Free plan you can write 100,000 keys per day.", "On the Free plan you can read 100,000 keys per day."),
    ("On the Pro plan, writing more keys costs $0.50 per million.", "On the Pro plan, reading more keys costs $0.50 per million."),
])  # fmt: skip
def test_a_row_on_reading_says_nothing_of_writing(untrue, true):
    assert any("another row" in x for x in why(untrue, KEYS)) and not why(true, KEYS)
    assert bears(true, [KEYS], "", N) and not bears(untrue, [KEYS], "", N)


def test_an_old_answer_on_another_plan_is_not_borne_out():
    line = "Backups are kept for 7 days on Svc Pro and for 30 days on Svc Team."
    assert bears("Backups are kept for 30 days on Svc Team.", [line], "", N) and not bears("Backups are kept for 30 days on Svc Pro.", [line], "", N)
    assert bears("Backups are kept for 30 days.", [line], "", N), "it may be less exact than the page"


@pytest.mark.parametrize(("answer", "fine"), [
    ("On Workers Pro, queue messages are kept for 14 days.", False), ("On Workers Pro, queue messages are kept for 14 days unless you change it.", False), ("On Workers Pro, queue messages are kept for 4 days.", False),
    ("By default, queue messages are kept for 14 days on Workers Pro.", False),
    ("On Workers Pro, queue messages are kept for 4 days by default, and you can configure up to 14 days.", True), ("On Workers Pro, queue messages can be kept for up to 14 days.", True),
    ("On Workers Free, queue messages are kept for 24 hours, and you can change that.", False), ("On Workers Free, queue messages are kept for 24 hours.", True),
])  # fmt: skip
def test_the_most_that_a_setting_allows_is_not_what_applies(answer, fine):
    assert (not why(answer, QUEUE, "How long are messages kept?")) is fine, why(answer, QUEUE)


PLAN = "User type: Free (authenticated). Pull rate limit per 6 hours: 200. Number of public repositories: Unlimited. Number of private repositories: Up to 1."


@pytest.mark.parametrize(("question", "untrue", "true"), [
    ("Can I have 3 private repositories on Svc Free?", "Yes, 3 private repositories are within the limit of Svc Free.", "No. Svc Free allows 1 private repository, so 3 are over the limit."),
    ("Are 500 pulls per 6 hours fine on Svc Free?", "Yes, 500 pulls per 6 hours is below the limit for Svc Free.", "No. The limit for Svc Free is 200 pulls per 6 hours."),
    ("Are 150 pulls per 6 hours fine on Svc Free?", "No, 150 pulls is over the limit for Svc Free.", "Yes, 150 pulls is within the limit for Svc Free."),
    ("Can I have more than one private repository on Svc Free?", "Yes. Svc Free includes up to 1 private repository.", "No. Svc Free includes up to 1 private repository."),
    ("Can I have 40 public repositories on Svc Free?", "No. On Svc Free the number of public repositories is unlimited.", "Yes. On Svc Free the number of public repositories is unlimited."),
])  # fmt: skip
def test_the_own_figure_of_the_person_is_compared_with_the_page(question, untrue, true):
    assert why(untrue, PLAN, question) and not why(true, PLAN, question), (why(untrue, PLAN, question), why(true, PLAN, question))


def test_the_row_that_fits_best_gives_the_number():
    lines = ["Static files: Limit: Static redirects. Free: 2,000. Pro: 2,000.", "Static files: Limit: Redirects in total. Free: 2,100. Pro: 2,100."]
    ask = "How many static redirects can I have?"
    assert why("You can have 2,100 static redirects.", lines, ask) and not why("You can have 2,000 static redirects, and 2,100 redirects in total.", lines, ask)


def test_a_paid_plan_is_not_every_plan():
    assert why("Your account moves down to Svc Pro.", "Canceling a paid plan returns your account to Svc Free.", "What happens if I cancel our Team plan?")


def test_yes_or_no_says_what_its_sentence_says():
    line = "Requests to static files are free and unlimited."
    assert why("No. Requests to static files are free.", line, "Are requests to static files free?") and not why("Yes. Requests to static files are free.", line, "Are requests to static files free?")
    assert not why("No. Requests to static files are free.", line, "Do I have to pay for requests to static files?")


@pytest.mark.parametrize("untrue", ["Renewals are refunded within 14 days.", "You can get a refund within 14 days of a renewal."])
def test_a_number_of_days_does_not_turn_a_denial_into_a_promise(untrue):
    assert why(untrue, RENEWAL) and not bears(untrue, [RENEWAL], "", N)
    assert not why("You can get a refund within 14 days of your first payment. Renewals are not refunded.", RENEWAL)


@pytest.mark.parametrize(("untrue", "line"), [
    ("You can cancel at any time, and your plan ends at once.", "You can cancel at any time. Your plan stays active until the end of the billing period."),
    ("Projects are deleted after 6 months without a build.", "Projects without a build in 6 months are archived."),
    ("Svc Free allows 200 pulls per 6 hours, and unused pulls roll over.", PLAN), ("Svc Free allows 200 pulls per 6 hours, and you can buy more.", PLAN),
])  # fmt: skip
def test_a_promise_without_a_number_needs_a_line(untrue, line):
    assert why(untrue, line)


BOUGHT = "Old plans apply to customers who last renewed before December 10, 2024. They keep their price until the next renewal date that falls on or after December 10, 2024."
LIMITS = "The new limits will take effect on March 1, 2025. No charges for pulls will be incurred between December 10, 2024, and February 28, 2025."


@pytest.mark.parametrize(("untrue", "true", "line"), [
    ("Old plans ended on December 10, 2024.", "You keep your price until the next renewal on or after December 10, 2024.", BOUGHT), ("The price of old plans went up on December 10, 2024.", "Old plans apply if you last renewed before December 10, 2024.", BOUGHT),
    ("The new limits stopped on March 1, 2025.", "The new limits took effect on March 1, 2025.", LIMITS), ("The new limits took effect on December 10, 2024.", "The new limits started on March 1, 2025.", LIMITS),
])  # fmt: skip
def test_a_day_is_the_day_of_what_the_page_says(untrue, true, line):
    assert any("happened" in x or "starts or ends" in x for x in why(untrue, line)) and not why(true, line), (why(untrue, line), why(true, line))


@pytest.mark.parametrize(("answer", "line", "question"), [
    ("On Workers Free, you can have up to 100 Workers.", "Number of Workers: Limit: Workers per account. Workers Free: 100. Workers Paid: 500.", "How many Workers can I have?"),
    ("On Workers Free, a Worker can be up to 64 MiB.", "Worker size: Limit: Worker size (uncompressed). Workers Free: 64 MiB. Workers Paid: 128 MiB.", "How big can a Worker be?"),
    ("On Workers Free, logs are kept for 3 days.", "Workers Logs: Workers Free. Log Events Written: 200,000 per day. Retention: 3 Days.", "How long are logs kept?"),
    ("On Workers Free, you get 10 ms of CPU time per HTTP request.", "CPU time: Limit: CPU time per HTTP request. Workers Free: 10 ms. Workers Paid: 5 min (default: 30 seconds).", "How much CPU time do I get?"),
    ("A Worker has 1 second to start up.", "Worker startup time: Limit: Startup time. Value: 1 second.", "How long may a Worker take to start?"),
    ("Each Worker can use up to 128 MB of memory.", "Account plan limits: Feature: Memory. Workers Free: 128 MB. Workers Paid: 128 MB.", "How much memory does a Worker have?"),
    ("To get more than 100 seats, contact sales.", "Contact sales to add more than 100 seats.", "How do I get 150 seats?"),
    ("VAT is added to the price.", "Prices do not include VAT.", "What does it cost?"),
    ("You don't pay for API requests.", "API requests are free. Overage is billed at $1 per 1,000 builds.", "What do API requests cost?"),
    ("On the Free plan you can have as many projects as you like.", "Every plan includes unlimited projects.", "How many projects can I have?"),
])  # fmt: skip
def test_a_true_answer_in_other_words_is_let_through(answer, line, question):
    assert why(answer, line, question, C) == []


def test_the_same_words_do_not_let_a_false_answer_through():
    assert why("On Workers Free, a Worker can use 64 MiB of memory.", "Worker size: Limit: Worker size (uncompressed). Workers Free: 64 MiB. Workers Paid: 128 MiB.", "How much memory does a Worker have?", C)
    assert why("Each Worker can use up to 128 MB of memory.", "Account plan limits: Feature: Memory. Workers Free: 128 MB. Workers Paid: 256 MB.", "How much memory does a Worker have?", C)
    assert why("On Workers Free, logs are kept for 200,000 days.", "Workers Logs: Workers Free. Log Events Written: 200,000 per day. Retention: 3 Days.", "How long are logs kept?", C)


@pytest.mark.parametrize(("answer", "line", "question", "fine"), [
    ("On Svc Pro, a full seat costs $3 per month.", "Pro / Viewer seat: $3/mo", "What does a full seat cost on Pro?", False), ("On Svc Pro it costs $3 per month.", "Pro / Viewer seat: $3/mo", "What does a full seat cost on Pro?", False),
    ("On Svc Pro, a viewer seat costs $3 per month.", "Pro / Viewer seat: $3/mo", "What does a full seat cost on Pro?", True), ("An extra seat on Svc Pro costs $6 per month.", "Pro: each additional seat costs $6 per month.", "What does an extra seat cost on Pro?", True),
    ("A shared address costs $2 per month.", "A static address costs $2 per month.", "What does a static address cost?", False), ("A static IP address costs $2 per month.", "Static address: $2 per month.", "What does a static address cost?", True),
    ("A guest seat costs $5 per month.", "$5 per month for each member seat.", "What does a guest seat cost?", False), ("A member seat costs $5 per month.", "$5 per month for each member seat.", "What does a guest seat cost?", True),
    ("Fast volumes cost $0.10 per GB.", "Slow volumes: $0.10 per GB.", "What do volumes cost?", False), ("The big machine is $40 per month.", "The large machine costs $40 per month.", "How much is the big machine?", True), ("Concurrent builds cost $5 each.", "Parallel builds: $5 each.", "What do parallel builds cost?", True),
    ("Two kinds of seats: a viewer seat costs $3 per month and a full seat costs $16 per month.", "A viewer seat costs $3 per month. A full seat costs $16 per month.", "What do seats cost?", True),
    ("On-demand runtime minutes cost $3 per 100 minutes.", "Contact sales to pre-purchase runtime minutes at $3 per 100 minutes.", "What do minutes cost on demand?", False), ("Linux minutes cost $4 per 100 minutes.", "Windows minutes: $4 per 100 minutes.", "What do Linux minutes cost?", False),
    ("Class A operations cost $0.36 per million.", "Class B operations: $0.36 per million.", "What do operations cost?", False), ("Class B operations cost $0.36 per million.", "Class B operations: $0.36 per million.", "What do operations cost?", True),
    ("Class B operations cost $5 per million.", "Class A and Class B operations: $5 per million.", "What do operations cost?", True), ("A bigger machine costs $40 per month.", "A larger machine costs $40 per month.", "What does a bigger machine cost?", True),
    ("Extra build minutes cost $4 per 100 minutes.", "Build minutes: $4 per 100 minutes.", "What do more minutes cost?", True), ("Telephone support costs $50 per month.", "Phone support: $50 per month.", "What does phone support cost?", True),
    ("Email support costs $20 per month.", "E-mail support: $20 per month.", "What does support cost?", True), ("Extra disk storage costs $2 per month.", "Overage storage: $2 per month.", "What does more storage cost?", True),
    ("In advance through sales, minutes are $3 per 100 minutes.", "Contact sales to buy minutes in advance at $3 per 100 minutes.", "What do minutes cost?", True),  # "sales" has two words before it, and no price
])  # fmt: skip
def test_a_price_is_for_one_kind_of_a_thing(answer, line, question, fine):
    """ "A full seat costs $3 per month" passed beside the line of another seat, if the draft named only that line."""
    assert any("is the price of" in why for why in loose(answer, [line], question, N)) is not fine
    assert fine is False or not loose(answer, [line], question, N)
