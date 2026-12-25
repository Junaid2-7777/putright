"""The same change of a page has the same outcome for everybody. One recording corrected one answer about included minutes and took back two others."""
import asyncio

import pytest
from test_facts import YES, script

from putright import facts
from putright.fact_gate import (
    Names,
    gone_amounts,
    nothing_instead,
    on_the_matter,
    replaced_by,
    without_another,
)
from putright.letters import answer_in
from putright.pages import Pages

N = Names(brand=("Docker",), plans=("Personal", "Pro", "Team"), paid=("Pro", "Team"), free="Personal", counted=(("pull", "pulls?|images?"), ("repository", "repository|repositories")))
MINUTES, NONE_LEFT = "Docker Pro includes 200 build minutes per month.", "Docker Pro includes a base allocation of build minutes per month."


def fix(monkeypatch, tmp_path, question, old, before, after, *replies, note=""):
    for day, text in (("2025-01-21", before), ("2026-12-23", after)):
        (tmp_path / day).mkdir(exist_ok=True)
        (tmp_path / day / "limits.md").write_text(f"# Limits\n\n{text}\n", encoding="utf-8")
    was, now = (Pages("x", tmp_path, version, N) for version in ("2025.1.21", "2026.12.23"))
    asked = script(monkeypatch, ("search", {"words": "limit"}), *replies, marks=YES)
    gone = [{"page": s.page, "under": s.under, "text": s.text} for s in was.statements() if s not in now.statements()]
    return asyncio.run(facts.correct({"question": question, "body": old}, {"lines": gone}, gone, now, "10 February 2025", "23 December 2026", before=was, note=note)), asked


SILENT = [("stated", {"answer": "The pages no longer state how many build minutes Docker Pro includes. It includes a base allocation of build minutes per month.", "because": [0], "changed": ""}),
          ("cannot_say", {"off_topic": False, "reason": "The pages give no number of build minutes any more."})]  # fmt: skip


def test_an_answer_with_two_figures_keeps_the_one_that_stands(monkeypatch, tmp_path):
    """The letter took back three projects, which the page still gives, because the size of a project was gone from it."""
    old = "Docker Personal includes 3 repositories with up to 500 MB of storage each."
    now = "Docker Personal includes 3 repositories."
    row, _ = fix(monkeypatch, tmp_path, "What do I get for free?", old, old, now, ("cannot_say", {"off_topic": False, "reason": "The pages give no size any more."}))
    first, _, *rest = row["message"].split("\n\n")
    assert (row["status"], row["proof"]["lines"]) == ("taken back", []) and first == f'On 10 February 2025 I told you: "{old}" I can no longer stand behind 500 MB, and I am sorry. Please do not rely on that part.'
    assert rest[:2] == ["The pages still say this:", f"> Limits: {now}"] and answer_in(row["message"]) == old


def test_what_is_now_sold_apart_is_a_new_rule(monkeypatch, tmp_path):
    """The page says what became of the storage. The letter said that it does not."""
    old, now = "Docker Pro includes 5 GB of storage.", "Storage on Docker Pro is now sold as an add-on."
    row, _ = fix(monkeypatch, tmp_path, "How much storage does Pro have?", old, old, now, ("stated", {"answer": now, "because": [0], "changed": ""}))
    assert row["status"] == "repaired" and "by_rule" not in row["proof"] and now in row["message"]


@pytest.mark.parametrize("reply", SILENT)
def test_a_figure_that_is_gone_is_taken_back_whatever_the_model_calls_it(monkeypatch, tmp_path, reply):
    row, _ = fix(monkeypatch, tmp_path, "How many build minutes do I get with Pro?", MINUTES, MINUTES, NONE_LEFT, reply)
    assert (row["status"], row["proof"]["taken_back"], row["proof"]["why"], row["proof"]["lines"]) == ("taken back", True, "silent", [])
    assert row["message"] == (
        f'On 10 February 2025 I told you: "{MINUTES}" I can no longer stand behind that, and I am sorry. Please do not rely on it.\n\n'
        "The page of 21 January 2025 said so. The pages I have of 23 December 2026 no longer do, and I found no other figure for it on them.\n\n"
        f"What they say about it now:\n\n> Limits: {NONE_LEFT}\n\nA person approved this message.")  # fmt: skip
    assert row["reason"].startswith(("The pages no longer state how many", "The pages give no number"))


def test_a_person_who_asks_for_other_words_gets_them(monkeypatch, tmp_path):
    row, _ = fix(monkeypatch, tmp_path, "How many build minutes do I get with Pro?", MINUTES, MINUTES, NONE_LEFT, SILENT[0], note="Tell them about the base allocation.")
    assert row["status"] == "repaired" and "base allocation" in row["message"]


def test_what_applies_now_is_a_correction(monkeypatch, tmp_path):
    row, _ = fix(monkeypatch, tmp_path, "How often can I pull with Pro?", "Docker Pro allows 50 pulls per hour.", "Docker Pro allows 50 pulls per hour.", "Docker Pro allows unlimited pulls.",
                 ("stated", {"answer": "Docker Pro allows unlimited pulls.", "because": [0], "changed": ""}))  # fmt: skip
    assert row["status"] == "repaired" and "by_rule" not in row["proof"]


@pytest.mark.parametrize(("question", "old", "new", "back"), [
    ("How big can my private repo get on the free plan?", "On Docker Personal you get 1 private repository with up to 2 GB of storage.", "Docker Personal includes up to 1 private repository. The pages do not give a storage size for it.", True),
    ("How many private repositories are free?", "On Docker Personal you get 1 private repository with up to 2 GB of storage.", "Docker Personal includes up to 1 private repository. The pages no longer give a storage size.", False),
    ("How much private storage does Team have?", "Docker Team gives you up to 50 GB of private repository storage.", "Storage on Docker Team is subject to fair use.", True),
    ("Can I have more than one private repository on Pro?", "On Pro, private repositories are unlimited, and private storage is up to 5 GB.", "On Pro, the number of private repositories is unlimited.", False),
    ("What is the pull allowance of Team?", "Docker Team comes with 1 million pulls per month.", "On Docker Team the pull rate is unlimited, subject to fair use.", False),
    ("How often can I pull?", "You can pull 40 images per hour.", "You can pull 200 images per 6 hours.", False),
    ("When do the limits start?", "You get 40 pulls per hour.", "The new limits start on April 1, 2025.", False),
    ("Do version checks count?", "No, version checks do not count.", "Version checks do not count towards pull rate limits.", False),
])  # fmt: skip
def test_only_a_new_figure_or_a_new_rule_corrects_an_old_figure(question, old, new, back):
    page = ["Docker Personal includes up to 1 private repository.", "Storage is subject to fair use.", "Docker Pro and Docker Team have unlimited pulls and unlimited private repositories.", "Docker Personal: 200 pulls per 6 hours."]
    assert nothing_instead(old, new, page, question, N) is back


REFUND = "You can get a refund within 14 days of buying a plan."


@pytest.mark.parametrize(("question", "old", "new"), [
    ("Can I get my money back?", REFUND, "Refunds are not possible."), ("Can I get my money back?", REFUND, "Docker no longer offers refunds."),
    ("Can I get my money back?", REFUND, "The page no longer gives a number of days. Refunds are not possible."), ("Can I get my money back?", REFUND, "It is not possible any more."),
    ("What does Pro cost?", "Docker Pro costs $9 per month.", "Docker Pro is free."), ("How long are logs kept?", "Logs are kept for 30 days.", "Logs are deleted immediately."),
    ("May I use Bundled?", "The Bundled model allows 30 seconds of CPU time.", "The Bundled model is discontinued."), ("Who can use Pro?", "Docker Pro includes 5 seats.", "Docker Pro is available only to one person."), ("How many seats?", "Docker Pro includes 5 seats.", "Docker Pro is for one person only."), ("What do builds cost?", "Extra builds cost $1 each.", "Extra builds are billed by use."),
    ("How many seats?", "Docker Team includes 100 seats.", "Docker Team includes as many seats as you buy."), ("What do extra pulls cost?", "Extra pulls cost $1 each.", "Extra pulls are blocked."),
])  # fmt: skip
def test_a_rule_that_took_the_place_of_a_figure_is_told(question, old, new):
    """A letter said that the pages "do not say what holds now", while they said that refunds are not possible."""
    assert not nothing_instead(old, new, [new], question, N, [old])


@pytest.mark.parametrize(("question", "old", "new", "before"), [
    ("How many build minutes?", MINUTES, "The pages no longer state how many. They say only that each plan includes a base allocation of build minutes, which resets every month and doesn't accumulate.", MINUTES),
    ("How much storage does Team have?", "Docker Team gives you up to 50 GB of private storage.", "With a free or paid account, private storage is subject to fair use.", "Private storage is subject to fair use."),
    ("How much storage does Team have?", "Docker Team gives you up to 50 GB of private storage.", "Private storage is not refundable.", "Private storage is not refundable."),
    ("What does Pro cost?", "Docker Pro costs $9 per month.", "Ask the sales team for the price of Docker Pro.", "Docker Pro: $9 per month."),
])  # fmt: skip
def test_a_sentence_that_settles_nothing_or_is_no_news_does_not_replace_a_figure(question, old, new, before):
    assert nothing_instead(old, new, [new], question, N, [old, before])


def test_the_customer_hears_that_there_are_no_refunds_any_more(monkeypatch, tmp_path):
    row, _ = fix(monkeypatch, tmp_path, "Can I get my money back?", REFUND, REFUND, "Refunds are not possible.", ("stated", {"answer": "Refunds are not possible.", "because": [0], "changed": ""}))
    assert row["status"] == "repaired" and "\n\nRefunds are not possible.\n\n" in row["message"] and "by_rule" not in row["proof"]


HOURLY, LONGER = "User type: Personal. Pull rate limit per hour: 40.", "User type: Personal. Pull rate limit per 6 hours: 200."


def test_an_agent_that_gives_up_is_shown_the_line_it_overlooked(monkeypatch, tmp_path):
    row, asked = fix(monkeypatch, tmp_path, "How often can I pull?", "On Personal you can pull 40 images per hour.", HOURLY, LONGER, ("cannot_say", {"off_topic": False, "reason": "It is gone."}),
                     ("stated", {"answer": "On Personal you can pull 200 images per 6 hours.", "because": [0], "changed": ""}))  # fmt: skip
    assert row["status"] == "repaired" and len(asked) == 3 and any(s["step"] == "by rule" and "200" in s["about"] for s in row["steps"])


def test_nobody_is_told_that_the_page_is_silent_while_it_gives_a_figure(monkeypatch, tmp_path):
    row, asked = fix(monkeypatch, tmp_path, "How often can I pull?", "On Personal you can pull 40 images per hour.", HOURLY, LONGER, ("cannot_say", {"off_topic": False, "reason": "It is gone."}))
    assert (row["status"], row["message"], row["proof"]["why"]) == ("needs a person", "", "disputed") and len(asked) == 3
    assert f'It is gone. But the page gives another figure for the same thing: "{LONGER}"' in row["reason"]


@pytest.mark.parametrize("line", [
    "User type: Team. Pull rate limit per 6 hours: 900.", "User type: Personal. Number of public repositories: 9.", "User type: Personal. Build minutes per month: 200.", "Example: 100 pulls per 6 hours, Personal.", "User type: Personal. Upload size: 5 GB.",
])  # fmt: skip
def test_a_figure_for_something_else_took_nobodys_place(line):
    assert replaced_by("On Personal you can pull 40 images per hour.", [HOURLY], [line], "How often can I pull?", N, [HOURLY]) == []
    assert replaced_by("On Personal you can pull 40 images per hour.", [HOURLY], [line, LONGER], "How often can I pull?", N, [HOURLY]) == [1]
    assert replaced_by("On Personal you can pull 40 images per hour.", [HOURLY], [line, LONGER], "How often can I pull?", N, [HOURLY, LONGER]) == [], "it stood beside the old line"


@pytest.mark.parametrize("said", ["You can get a refund within 14 days.", "You have 14 days to ask for a refund.", "Refunds are possible within two weeks."])
def test_a_deadline_that_the_page_still_gives_is_not_gone(said):
    """ "within 14 days" was read as "how often", so the page seemed to have lost the figure that it still gives."""
    assert gone_amounts(said, ["Refunds are possible within 14 days."], N) == [] and gone_amounts(said, ["Refunds are possible within 30 days."], N) == ["14 day"]
    assert not nothing_instead(said, "The pages say who may ask for a refund.", ["Refunds are possible within 14 days."], "How long can I get a refund?", N)


def test_a_rate_is_still_no_length_of_time():
    assert gone_amounts("Logs are kept for 6 hours.", ["You can pull 200 images within 6 hours."], N) == ["6 hour"] and gone_amounts("Logs are kept for 6 hours.", ["Pull rate limit within 6 hours: 200."], N) == ["6 hour"]


@pytest.mark.parametrize("new", [
    "The pages say each plan includes a base allocation of build minutes per month, which resets monthly and doesn't accumulate, but they no longer state how many minutes Docker Pro includes.",
    "The pages say each plan includes a base allocation of build minutes per month, but they no longer state how many. The old 200-minute figure is not present.",
    "Each plan includes a base allocation of build minutes. The earlier figure of 200 minutes is gone.",
])  # fmt: skip
def test_a_silent_page_has_one_outcome_in_any_words(new):
    """Four customers asked about included minutes. In these words the answer was a correction for one of them and a take-back for the others."""
    now = ["Each plan includes a base allocation of build minutes per month. Base minutes reset monthly and don't accumulate."]
    assert nothing_instead(MINUTES, new, now, "How many build minutes come with Pro?", N, [MINUTES])


def test_a_plan_that_no_longer_includes_something_is_no_silent_page():
    old, new = "Docker Pro includes 5 seats.", "Docker Pro plans have changed. They no longer include seats."
    assert not nothing_instead(old, new, ["Docker Pro plans no longer include seats."], "How many seats?", N, [old])


HANDLED = "Heavy use of storage can lead to extra charges."
UNLIMITED = "Docker Team has unlimited private repositories. Heavy use of storage can lead to extra charges."


@pytest.mark.parametrize("reply", [("stated", {"answer": UNLIMITED, "because": [0, 1], "changed": ""}), ("cannot_say", {"off_topic": False, "reason": "The pages give no size any more."})])
def test_a_size_that_is_gone_ends_the_same_way_whatever_else_the_page_gives(monkeypatch, tmp_path, reply):
    """The 2 GB of one plan were taken back, and the 50 GB of another were "corrected" with a sentence on the number of repositories."""
    old, now = "Docker Team gives you up to 50 GB of private repository storage.", f"Docker Team has unlimited private repositories.\n\n{HANDLED}\n\nYou can view your storage on the page on usage."
    row, _ = fix(monkeypatch, tmp_path, "How much private storage does a Team plan have?", old, old, now, reply)
    assert row["status"] == "taken back" and answer_in(row["message"]) == old
    assert "no longer do, and I found no other figure for it on them.\n\nWhat they say about it now:\n\n> " in row["message"] and HANDLED in row["message"] and "view your storage" not in row["message"]


@pytest.mark.parametrize(("old", "new", "back"), [
    ("Docker Team gives you 50 GB of private storage.", "Docker Team has unlimited private repositories.", True),
    ("On Docker Team, private storage is capped, at up to 50 GB.", "Docker Team has unlimited private repositories.", True),
    ("Docker Team gives you 50 GB of private storage.", "Private storage on Docker Team is unlimited.", False),
    ("Docker Team gives you 50 GB of private storage.", "Docker Team has 20 GB of private storage.", False),
    ("Docker Team gives you 50 GB of private storage.", "Docker Team has unlimited private repositories, and storage costs $1 per GB.", False),
    ("Docker Personal gives you 1 private repository of up to 2 GB.", "Docker Personal includes up to 1 private repository.", True),
    # the same thing under another name, or in another measure. To take these back would tell the person that the page says nothing
    ("Docker Team includes 1 TB of bandwidth.", "Traffic on Docker Team is unlimited.", False),
    ("Docker Team includes 500 build minutes.", "Docker Team includes 100 credits.", False),
    ("Docker Team includes 10,000 emails per month.", "Docker Team has unlimited sends and 500 contacts.", False),
    ("Docker Team gives you 7 days of log retention.", "Logs on Docker Team are kept until you delete them.", False),
])  # fmt: skip
def test_a_figure_for_another_thing_takes_nobodys_place(old, new, back):
    assert nothing_instead(old, new, [new], "How much private storage do I get?", N, [old]) is back


def test_what_the_page_says_about_a_size_that_is_gone_holds_no_other_size():
    """The letter says "I found no other figure for it on them", and "10 GB for each file" stood right below that."""
    old, rule = "Docker Team gives you 50 GB of private storage.", "Heavy use of storage can lead to extra charges."
    assert on_the_matter(old, ["Storage is limited to 10 GB for each file.", rule], N) == [(1, rule)] and on_the_matter(old, ["Storage is limited to 10 GB for each file."], N) == []


def test_a_repair_that_answers_the_question_may_leave_the_size_out():
    old, new = "On Pro, private repositories are unlimited; only private storage is capped, at up to 5 GB.", "Yes. Pro includes unlimited private repositories, subject to fair use."
    assert not nothing_instead(old, new, [new], "Can I have more than one private repository on Pro?", N, [old]) and without_another(old, new, [new], N) == ["5 GB"]
    assert without_another("Pro includes 25,000 pulls per month.", "Pro has unlimited pulls.", ["Pro: unlimited pulls."], N) == without_another("Pro includes 5 seats.", "Pro includes 5 seats.", ["Pro: 5 seats."], N) == []
