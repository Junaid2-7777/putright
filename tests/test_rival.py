"""Two pages of one service may give two figures for the same thing. On 24 December 2026 one of Docker's pages said 100 pulls an hour for a free account, and another one 200 per 6 hours."""
import asyncio

import pytest
from test_facts import YES, script

from putright import facts
from putright.fact_gate import Names, rival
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


def test_two_periods_on_one_page_are_two_limits():
    minute, day = "Plan: Pro. Pulls per minute: 60.", "Plan: Pro. Pulls per day: 5000."
    assert not found(day, "Limits", "Docker Pro allows 60 pulls per minute.", minute)
    assert found("Plan: Pro. Pulls per minute: 90.", "Limits", "Docker Pro allows 60 pulls per minute.", minute)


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
