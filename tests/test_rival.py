"""Two pages of one service may give two figures for the same thing. On 24 December 2026 one of Docker's pages said 100 pulls an hour for a free account, and another one 200 per 6 hours."""
import asyncio

import pytest
from test_facts import YES, script

from putright import fact_gate, facts
from putright.fact_gate import Names, rival
from putright.libraries import LIBRARIES
from putright.pages import Pages

N = Names(brand=("Docker", "Hub"), plans=("Personal", "Pro", "Team"), paid=("Pro", "Team"), free="Personal", counted=(("pull", "pulls?|images?"), ("repository", "repository|repositories")))
DOCS = "User type: Personal (authenticated). Pull rate limit per 6 hours: 200. Number of private repositories: Up to 1."
ANSWER = "With a free Docker Personal account you can pull 200 images per 6 hours."


def found(line, page="Pricing", answer=ANSWER, stands_on=DOCS):
    return bool(rival(answer, [stands_on], [stands_on, line], "How often can I pull?", N, ["Limits", page]))


@pytest.mark.parametrize("line", ["Free accounts get 100 Docker Hub pulls an hour.", "Docker Personal: 100 pulls per hour.", "Docker Personal has unlimited pulls."])
def test_another_page_gives_another_figure(line):
    assert found(line)


@pytest.mark.parametrize("line", [
    "Free accounts get 200 Docker Hub pulls every 6 hours.",  # the same
    "Docker Pro gets 5000 pulls per hour.",  # other people
    "Docker Personal includes 5 public repositories.", "Docker Personal costs $0 per month.",  # another thing
    "Until March 1, 2025, a free account gets 100 pulls an hour.", "Legacy Docker Personal: 100 pulls per hour.",  # another time
    "Example: 100 pulls per hour on Docker Personal.", "Docker Personal: 50 additional pulls per hour cost $1.",
    "You can pull 3 images at once.",  # says for nobody in particular what one command may do
])  # fmt: skip
def test_a_line_about_something_else_is_no_rival(line):
    assert not found(line), line


def test_an_answer_that_names_its_page_is_no_dispute():
    """A plan has 1 GB of storage for builds and 10 GB for large files. Every true answer on either was held back, because the other page gave another figure for "storage"."""
    builds, files = "Plan: Pro. Storage: 1 GB. Minutes per month: 3,000.", "Plan: Pro. Storage: 10 GB. Bandwidth: 10 GB."
    both = lambda answer, on, question="How much storage do I get?": bool(rival(answer, [on], [builds, files], question, N, ["Builds", "Large files"]))  # noqa: E731
    assert not both("Docker Pro includes 10 GB of storage for large files.", files) and not both("Builds on Docker Pro come with 1 GB of storage.", builds)
    assert not both("Docker Pro includes 10 GB of storage.", files, "How much storage do I get for large files?")
    assert both("Docker Pro includes 10 GB of storage.", files) and both("Docker Pro includes 1 GB of storage for large files.", builds)


def test_two_periods_on_one_page_are_two_limits():
    minute, day = "Plan: Pro. Pulls per minute: 60.", "Plan: Pro. Pulls per day: 5000."
    assert not found(day, "Limits", "Docker Pro allows 60 pulls per minute.", minute)
    assert found("Plan: Pro. Pulls per minute: 90.", "Limits", "Docker Pro allows 60 pulls per minute.", minute)


@pytest.mark.parametrize(("answer", "line", "other"), [
    ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Docker Pro costs $11 per month."), ("Docker Pro costs $9 per month.", "Plan: Pro. Price: $9 per month.", "Plan: Pro. Price per month: $11."), ("Docker Pro costs $9 per month.", "Docker Pro costs $9 per month.", "The price of Docker Pro is $11 per month."),
    (ANSWER, DOCS, "100 pulls/hr on the free plan"), (ANSWER, DOCS, "Docker Personal: up to 100 image pulls per hour."), (ANSWER, DOCS, "On Docker Personal, you can pull 100 images per hour."),
    ("Logs are kept for 30 days.", "Logs are kept for 30 days.", "We keep logs for 14 days."), ("The largest upload is 500 MB.", "Upload size: 500 MB.", "The upload size is 1 GB."),
    ("Docker Team includes 100 users.", "Docker Team: up to 100 users.", "Docker Team: up to 50 users."), ("Docker Team includes 100 users.", "Docker Team includes 100 users.", "Team is for up to 50 members."),
    ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Docker Pro costs $11 per month when billed monthly."),  # then "$9 per month" is wrong for some, and a person decides
])  # fmt: skip
def test_two_pages_rarely_use_the_same_words(answer, line, other):
    """The words were compared letter by letter, so "costs $11" was no rival to "$9 per month", and a price had no topic at all."""
    assert found(other, "Pricing", answer, line)


@pytest.mark.parametrize(("answer", "line", "other"), [
    ("Docker Pro costs $11 per month.", "Plan: Pro. Monthly billing: $11 per month. Annual billing: $9 per month.", "Docker Pro costs $9 per month when billed annually."), ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Docker Pro: $108 per year."),
    ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Docker Team costs $15 per user per month."), ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Docker Pro: save $20 per month."), ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Build minutes for Docker Pro cost $1 per month."),
    ("Docker Pro costs $9 per month.", "Docker Pro: $9 per month.", "Docker Pro: a second seat costs $5 per month."), ("Extra storage costs $1 per GB.", "Extra storage: $1 per GB.", "Storage costs $2 per TB."),
    ("Docker Team includes 100 users.", "Docker Team: up to 100 users.", "Docker Team: at least 5 users."), ("Docker Team includes 100 users.", "Docker Team: up to 100 users.", "Docker Business: up to 500 users."), ("Docker Team includes 100 users.", "Docker Team: up to 100 users.", "Docker Team: 10 users per project."),
    ("Logs are kept for 30 days.", "Logs are kept for 30 days.", "We keep images for 14 days."), ("Logs are kept for 30 days.", "Logs are kept for 30 days.", "Audit logs are kept for 14 days."), (ANSWER, DOCS, "Docker Personal: 100 pushes per hour."), (ANSWER, DOCS, "With 5 builds a day, a Docker Personal account needs about 20 pulls."),
])  # fmt: skip
def test_like_words_do_not_make_two_things_one(answer, line, other):
    assert not found(other, "Pricing", answer, line)


def test_no_rate_limit_is_no_rival_of_a_monthly_amount():
    monthly, rate = "User type: Pro. Pulls per month: 25,000.", "User type: Pro. Pull rate limit per 6 hours: 5000."
    assert not found("Docker Pro has no image pull rate limits.", "Pricing", "Docker Pro includes 25,000 pulls per month.", monthly)
    assert found("Docker Pro has no image pull rate limits.", "Pricing", "Docker Pro allows 5000 pulls per 6 hours.", rate)


def test_two_headings_of_one_page_are_two_things():
    kv, objects = "Workers KV: Stored data. Paid plan: 1 GB, + $0.50 per GB.", "Durable Objects: Stored data. Paid plan: 1 GB, + $0.20 per GB."
    assert not found(objects, "Limits", "Stored data costs $0.50 per GB.", kv)
    assert found("Workers KV: Stored data. Paid plan: 1 GB, + $0.20 per GB.", "Limits", "Stored data costs $0.50 per GB.", kv)


HOURLY = "Docker Personal allows 100 pulls per hour."


@pytest.mark.parametrize(("answer", "line", "other", "dispute"), [
    (HOURLY, "Pull limits: Personal allows 100 pulls per hour.", "Overview: Personal allows 200 pulls per hour.", True), (HOURLY, "Pull limits: Personal allows 100 pulls per hour.", "Getting started: With a free account you can pull 200 images per hour.", True),
    (HOURLY, "Limits: Plan: Personal. Pulls per hour: 100.", "Frequently asked questions: Personal gets 200 pulls per hour.", True), ("Docker Pro costs $9 per month.", "Overview: Pro costs $9 per month.", "Pricing: Pro costs $11 per month.", True),
    ("Docker Pro has 3 private repositories.", "Overview: Pro has 3 private repositories.", "Limits: Number of private repositories on Pro: 5.", True), (HOURLY, "Personal allows 100 pulls per hour.", "Personal allows 200 pulls per hour.", True),
    # the headings name two things, or the lines speak of other people, another period or another thing
    (HOURLY, "Limits: Plan: Personal. Pulls per hour: 100.", "Builds: Personal gets 200 pulls per hour.", False), (HOURLY, "Limits: Plan: Personal. Pulls per hour: 100.", "Overview: Plan: Pro. Pulls per hour: 200.", False),
    ("Stored data costs $0.50 per GB.", "KV: Stored data. Paid plan: $0.50 per GB.", "D1: Stored data. Paid plan: $0.20 per GB.", False), ("Docker Pro costs $9 per month.", "Tier 1: Pro costs $9 per month.", "Tier 2: Pro costs $19 per month.", False),
    ("Docker Pro costs $9 per month.", "Overview: Pro costs $9 per month.", "Pricing: Pro costs $90 per year.", False), ("Logs are kept for 30 days.", "Overview: Logs are kept for 30 days.", "Details: Audit logs are kept for 90 days.", False),
])  # fmt: skip
def test_two_sections_of_one_page_may_disagree(answer, line, other, dispute):
    """Any other heading on the same page made two figures two things, so 100 under "Limits" and 200 under "Overview" went unseen."""
    assert found(other, "Limits", answer, line) is dispute


@pytest.mark.parametrize(("answer", "line", "other"), [
    ("Docker Team costs $15 per month.", "Docker Team costs $15 per month and allows 25 seats.", "Docker Team costs $18 per month."),
    ("Docker Team costs $15 per month.", "Docker Team costs $15 per month.", "Docker Team costs $18 per month and allows 25 seats."),
    ("Docker Team allows 25 seats.", "Docker Team costs $15 per month and allows 25 seats.", "Docker Team allows 40 seats."),
])  # fmt: skip
def test_a_sentence_with_two_figures_hides_no_dispute(answer, line, other):
    """The price was compared with a sentence on price and seats, and the other page gave a price alone. So nobody saw that they disagree."""
    assert found(other, "Pricing", answer, line)


def test_the_price_for_a_year_does_not_dispute_the_one_for_a_month():
    """Who pays for a year pays less with most services, so $90 a year beside $9 a month held every answer on prices back."""
    month = "Docker Pro costs $9 per month."
    assert not found("Docker Pro costs $90 per year.", "Billing", month, month) and not found("Plan: Pro. Price per year: $90.", "Billing", month, "Docker Pro costs $9 per month and allows 5 seats.")
    assert found("Docker Pro costs $90 per month.", "Billing", month, month) and found("Docker Pro costs $90.", "Billing", month, month)


MACHINE = "Machine: {}. RAM: {} GB. Price: ${} per month."


@pytest.mark.parametrize(("answer", "line", "other"), [
    ("The machine small-1x with 2 GB of RAM costs $31 per month.", MACHINE.format("small-1x", 2, 31), MACHINE.format("small-1x", 4, 41)),
    ("The machine small-1x costs $31 per month.", MACHINE.format("small-1x", 2, 31), MACHINE.format("small-2x", 2, 62)),
    ("$42 a year buys $5 of usage a month.", "$42/year for $5/month of usage", "$420/year for $50/month of usage"),
    ("Jobs on hosted runners can run for 6 hours.", "Runner: Hosted. Job time: 6 hours.", "Runner: Your own. Job time: 5 days."),
])  # fmt: skip
def test_two_rows_of_one_table_are_two_things(answer, line, other):
    """On the stored pages of six services 1,522 pairs of lines counted as a dispute, and nearly all of them were two rows of one price table."""
    assert not found(other, "Limits", answer, line)


def test_the_same_row_with_another_price_is_a_dispute():
    line, plan = MACHINE.format("small-1x", 2, 31), "Plan: Pro. Support: E-mail. Price: $9 per month."
    assert found(MACHINE.format("small-1x", 2, 35), "Limits", "The machine small-1x with 2 GB of RAM costs $31 per month.", line)
    assert found("Plan: Pro. Support: E-mail and chat. Price: $11 per month.", "Pricing", "Docker Pro costs $9 per month.", plan)  # on another page the plan alone says what the row is about


def test_numbered_examples_and_lettered_classes_are_no_rivals():
    """Cloudflare's own price page: 17 of its lines had a rival on the same page, and none was one."""
    assert not found("Example pricing / Example 2: Requests. Monthly Costs: $0.", "Limits", "Requests cost $27 per month.", "Requests. Monthly Costs: $27.")
    line, other = "Class A Operations. Standard storage: $4.50 / million requests.", "Class B Operations. Standard storage: $0.36 / million requests."
    assert not found(other, "Pricing", "Class A operations cost $4.50 per million requests.", line)
    assert found(other.replace("B", "A"), "Pricing", "Class A operations cost $4.50 per million requests.", line)


def service(tmp_path, pricing):
    (tmp_path / "2026-12-23").mkdir()
    (tmp_path / "2026-12-23" / "limits.md").write_text("# Limits\n\n| User type | Pull rate limit per 6 hours |\n|---|---|\n| Personal (authenticated) | 200 |\n", encoding="utf-8")
    (tmp_path / "2026-12-23" / "pricing.md").write_text(f"# Pricing\n\n{pricing}\n", encoding="utf-8")
    here = Pages("Docker Hub", tmp_path, "2026.12.23", N)
    return here, next(i for i, s in enumerate(here.statements()) if "200" in s.text)


def test_the_answer_does_not_leave_while_two_pages_disagree(monkeypatch, tmp_path):
    here, row = service(tmp_path, "Free accounts get 100 Docker Hub pulls an hour.")
    script(monkeypatch, ("search", {"words": "pull limit"}), ("stated", {"answer": ANSWER, "because": [row]}), marks=YES)
    said = asyncio.run(facts.state("How often can I pull?", here))
    assert isinstance(said.result, facts.CannotSay) and said.why == "disputed" and not said.settled
    assert said.result.reason == ('The pages disagree with each other: the page "Limits" says "User type: Personal (authenticated). Pull rate limit per 6 hours: 200.", '
                                  'and the page "Pricing" says "Free accounts get 100 Docker Hub pulls an hour."')  # fmt: skip


def test_the_agent_may_leave_out_a_figure_that_nobody_asked_for(monkeypatch, tmp_path):
    here, row = service(tmp_path, "Free accounts get 100 Docker Hub pulls an hour.\n\nDocker Personal includes 1 private repository.")
    repo = next(i for i, s in enumerate(here.statements()) if "private" in s.text)
    script(monkeypatch, ("search", {"words": "private repository"}), ("stated", {"answer": "Docker Personal includes 1 private repository, and 200 pulls per 6 hours.", "because": [repo, row]}),
           ("stated", {"answer": "Docker Personal includes 1 private repository.", "because": [repo]}), marks=YES)  # fmt: skip
    said = asyncio.run(facts.state("How many private repositories are free?", here))
    assert said.why == "" and said.result.answer == "Docker Personal includes 1 private repository."


def test_a_correction_waits_for_a_person_too(monkeypatch, tmp_path):
    here, row = service(tmp_path, "Free accounts get 100 Docker Hub pulls an hour.")
    gone = [{"page": "Limits", "under": "Limits", "text": "User type: Personal (authenticated). Pull rate limit per hour: 40."}]
    script(monkeypatch, ("search", {"words": "pull limit"}), ("stated", {"answer": ANSWER, "because": [row], "changed": ""}), marks=YES)
    done = asyncio.run(facts.correct({"question": "How often can I pull?", "body": "On Personal you can pull 40 images per hour."}, {"lines": gone}, gone, here, "10 February 2025", "23 December 2026"))
    assert (done["status"], done["message"], done["proof"]["why"]) == ("needs a person", "", "disputed")


HOURLY = "From April 1, 2025, you can pull 100 images per hour when you are signed in with a free Docker Personal account."


@pytest.mark.parametrize("reply", [
    ("stated", {"answer": "If you are signed in with a Docker Personal account, you can pull 200 times every 6 hours.", "because": [5], "changed": ""}),
    ("cannot_say", {"off_topic": False, "reason": "The hourly figure is gone."}),
])  # fmt: skip
def test_on_27_march_dockers_pages_disagree_and_nobody_is_told_that_they_are_silent(monkeypatch, reply):
    """A real model wrote "200 times". That was read as no figure for pulls, so the dispute went unseen, and the customer was to hear "I found no other figure for it"."""
    about = LIBRARIES["docker-hub"]
    then, now = about.lab("2025.2.22"), about.lab("2025.3.27")
    assert now.statements()[5].text == "User type: Personal (authenticated). Pull rate limit per 6 hours: 200."
    gone = [{"page": s.page, "under": s.under, "text": s.text} for s in then.statements() if "100 pulls/hour" in s.text or s.text == "User type: Personal (authenticated). Pull rate limit per hour: 100."]
    assert gone
    script(monkeypatch, ("search", {"words": "pull limit"}), reply, marks=YES)
    done = asyncio.run(facts.correct({"question": "I use a free account and log in on my laptop. How often can I pull?", "body": HOURLY}, {"lines": gone}, gone, now, "22 February 2025", "27 March 2025", before=then))
    assert (done["status"], done["message"], done["proof"]["why"]) == ("needs a person", "", "disputed")
    assert "200" in done["reason"]


@pytest.mark.parametrize(("said", "read"), [
    ("you can pull 200 times every 6 hours", "you can pull 200 pulls every 6 hours"), ("You can pull images up to 1,000 times a day", "You can pull images up to 1000 pulls a day"),
    ("a job is tried 3 times", "a job is tried 3 times"), ("Pro is 5 times faster", "Pro is 5 times faster"),
])  # fmt: skip
def test_how_many_times_is_a_figure_too(said, read):
    assert fact_gate._worded(said, N) == read
