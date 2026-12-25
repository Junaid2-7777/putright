"""story.json tells what is in the ledger and the traces of a recording, and nothing else. It is held against a small recording: see small_run.py."""
import json
import re

import pytest
from small_run import CODE, LAPTOP, PULLS, made

from putright import story
from putright.letters import answer_in, withdrawn
from putright.libraries import LIBRARIES
from putright.store import Store


@pytest.fixture(scope="module")
def ledger():
    store = Store(made() / "demo.db")
    yield store
    store.db.close()


@pytest.fixture(scope="module")
def told(ledger):
    return story.tell(ledger, story.load(made() / "demo-traces.jsonl"), LIBRARIES["demo"])


def runs_about(told, question):
    return [r for r in told["runs"] if question in r["question"]]


def test_the_customer_of_the_home_page_has_the_whole_way(told):
    mine = told["question"]
    assert LAPTOP in mine["question"] and mine["person"] == "visitor-15"
    assert [(t["day"], t["amount"], t["state"]) for t in mine["texts"]] == [("2025-02-10", "40 images per hour", "told"), ("2025-02-22", "100 images per hour", "told"), ("2025-04-02", "200 pulls per 6 hours", "waiting")]


def test_a_run_begins_with_the_line_that_held_the_old_limit(told):
    """Another line that is gone as well begins with the day and with the paid plans. A reader looks for the figure of the old answer."""
    begins = {r["day"]: r["steps"][0] for r in runs_about(told, LAPTOP)}
    assert [(day, s["what"], re.search(r"\b(?:40|100)\b", s["text"])[0]) for day, s in begins.items()] == [("2025-02-22", "line gone", "40"), ("2025-03-27", "line gone", "100"), ("2025-04-02", "line gone", "100")]
    assert not any("Team" in s["text"] for s in begins.values()), "nothing about the plans of others"


def test_the_numbers_of_a_day_are_those_of_the_ledger(told, ledger):
    days = {d["version"]: d for d in told["days"]}
    assert list(days) == ["2025.1.21", "2025.2.22", "2025.3.27", "2025.4.2", "2026.12.23"] and [d["day"] for d in told["days"]] == ["2025-01-21", "2025-02-22", "2025-03-27", "2025-04-02", "2026-12-23"]
    for version, day in list(days.items())[:-1]:
        assert sum(day["answers"].values()) == 9, "each answer is counted once"
        made_then = [r for r in ledger.rows("select proof, after_release from repairs where method!='none'") if (json.loads(r["proof"]).get("release") or r["after_release"]) == version]
        assert sum(day["ends"].values()) == len(made_then) == len([r for r in told["runs"] if r["day"] == day["day"]])
        assert day["source"].startswith("https://github.com/docker/docs/commit/") and day["note"] and day["seconds"] > 0
    assert days["2025.4.2"]["lines"] == {"gone": 1, "new": 1}, "one figure changed on the last day"
    assert [days[v]["decided"]["by_script"] for v in list(days)[:-1]] == [2, 3, 0, 0], "on the last two days nothing is decided for the visitor"
    assert days["2025.3.27"]["decided"]["waiting"] == 1 and days["2025.4.2"]["decided"]["waiting"] == 2


def test_two_pages_that_disagree_are_shown_with_both_lines(told):
    day = told["days"][2]
    assert {d["question"] for d in day["disputed"]} == {r["question"] for r in [*runs_about(told, LAPTOP), *runs_about(told, PULLS)]}
    for found in day["disputed"]:
        assert sorted(re.search(r"\b[12]00\b", x["text"])[0] for x in found["lines"]) == ["100", "200"] and len({x["page"] for x in found["lines"]}) == 2
    assert not told["days"][0]["disputed"], "what a judge held against an answer is no dispute between two pages"


def test_the_last_check_asks_no_model_and_says_so(told):
    last = told["days"][-1]
    assert last["check"] and "No model" in last["note"] and last["of"] + last["back"]["of"] == len(last["answers"]) == 7
    assert last["still"] == sum(x["holds"] for x in last["answers"].values() if not x["back"]) and last["back"]["still"] == sum(x["holds"] for x in last["answers"].values() if x["back"])
    newest = {r["answer"]: r["repair"] for r in told["runs"] if r["ended"] != "left to a person"}
    assert all(x["repair"] == newest.get(answer) for answer, x in last["answers"].items()), "it is about the last text, so the desk can tell whether that is the one it shows"


def test_a_figure_that_the_page_gives_in_other_words_is_still_there():
    """The live page has rewritten the line and kept the figure. A reader who goes there finds it, so "this line is gone" would be a false alarm."""
    pages, answer = LIBRARIES["demo"], "An authenticated Docker Personal account gets 200 pulls per 6 hours."
    april, today = pages.lab("2025.4.2"), pages.lab("2026.12.23")
    row = next({"page": s.page, "under": s.under, "text": s.text} for s in april.statements() if s.text.startswith("200 pulls per 6 hours Docker Hub image pull rate limit"))
    assert today.missing([row]), "the line is there word for word, so this proves nothing"
    says = lambda text: story._says(text, [row], "I use a free account. How often can I pull?", today)  # noqa: E731
    assert says(answer) and not says(answer.replace("200", "300"))


def test_an_answer_that_was_taken_back_holds_as_long_as_no_page_says_it_again(ledger):
    """The line it stood on was gone on the day it was taken back. That is why, and no news a year later."""
    pages = LIBRARIES["demo"]
    one = ledger.one("select r.id, r.answer, r.proof, r.status, r.message, a.body from repairs r join answers a on a.id=r.answer where r.status='repaired' and r.approval='waiting' order by r.id desc")
    was = json.loads(one["proof"])["was"]
    ledger.write("update repairs set status='taken back', message=? where id=?", withdrawn(answer_in(one["body"]), was, "27 January 2025", "2 April 2025"), one["id"])
    try:
        april, before = (story.still_there(ledger, pages.lab(v))[one["answer"]] for v in ("2025.4.2", next(v for v in pages.releases if not pages.lab(v).missing(was))))
        assert april["back"] and april["holds"] and before["back"] and not before["holds"]
    finally:
        ledger.write("update repairs set status=?, message=? where id=?", one["status"], one["message"], one["id"])


def test_a_line_that_is_gone_later_is_counted_as_gone(ledger):
    pages = LIBRARIES["demo"]
    on_the_day, before = story.still_there(ledger, pages.lab("2025.4.2")), story.still_there(ledger, pages.lab("2025.1.21"))
    assert all(x["holds"] for x in on_the_day.values()) and not all(x["holds"] for x in before.values()), "the pages of January do not say what those of April say"
    unread = {a["id"] for a in ledger.rows("select id from answers where status='unknown'")}
    assert unread and not unread & set(on_the_day), "nobody knows what an unread answer stands on"


def test_every_step_is_one_that_the_pages_know(told):
    seen = set()
    for run in told["runs"]:
        assert run["steps"][0]["at"] == 0 and [s["at"] for s in run["steps"]] == sorted(s["at"] for s in run["steps"]), run["question"]
        for s in run["steps"]:
            assert s["what"] in story.WHAT[s["who"]], (s["who"], s["what"])
            seen.add((s["who"], s["what"]))
        assert run["refused"] == sum(s["what"] in story.SENT_BACK for s in run["steps"]) and run["ended"] in story.ENDS and run["trace"]
    assert {("page", "line gone"), ("agent", "search"), ("agent", "draft"), ("code", "refused"), ("code", "passed"), ("second model", "no objection"), ("Future AGI", "grounded"), ("Future AGI", "not grounded"), ("person", "waiting"), ("person", "approved"), ("person", "needed")} <= seen


def test_the_agent_begins_with_its_plan(told):
    """The stand-in sends its search before the plan, both in one turn."""
    planned = [[s for s in run["steps"] if s["who"] == "agent"] for run in told["runs"]]
    assert any(planned) and all(mine[0]["what"] == "plan" and "2. From which day does it hold?" in mine[0]["text"] for mine in planned if mine)


def test_a_refused_draft_stands_before_the_reason_and_the_next_one_after_it(told):
    run = next(r for r in told["runs"] if "allowance" in r["question"] and r["refused"])
    drafts = [(s["what"], s["text"]) for s in run["steps"] if s["what"] in ("draft", "refused", "passed")]
    assert [what for what, _ in drafts] == ["draft", "refused", "draft", "passed"]
    assert "5 million" in drafts[0][1] and "5000000" in drafts[1][1] and "unlimited" in drafts[2][1]


def test_confirmed_after_a_correction_is_a_corrected_answer(told):
    assert [r["ended"] for r in runs_about(told, CODE)] == ["corrected", "confirmed"]
    assert sum(told["ends"].values()) == 9 and told["ends"] == {"corrected": 5, "taken back": 0, "confirmed": 2, "left to a person": 2}


def test_each_end_has_an_example_that_the_page_does_not_show_anyway(told, ledger):
    last = {r["answer"]: r for r in ledger.rows("select * from repairs where approval in ('approved', 'waiting') and method!='none' order by id")}
    was = {a["id"]: a["original_body"] or a["body"] for a in ledger.rows("select * from answers")}
    for end, one in told["examples"].items():
        assert (one is None) == (told["ends"][end] == 0), end
        if one:
            assert one["answer"] not in (told["show"], told["question"]["answer"]) and one["before"] == was[one["answer"]]
            assert (one["after"] != "" and one["after"] in last[one["answer"]]["message"]) == (end == "corrected") and (one["why"] != "") == (end == "left to a person")


def test_the_run_that_is_shown_follows_a_rule():
    run = lambda answer, refused, person="visitor-01", day="2025-04-02": {"answer": answer, "refused": refused, "person": person, "day": day}  # noqa: E731
    mine = lambda refused: run("mine", refused, story.SHOWN)  # noqa: E731
    assert story.shown_run([run("a", 3), mine(1)], "2025-04-02") == "mine"
    assert story.shown_run([run("a", 1), run("b", 3), mine(0)], "2025-04-02") == "b"
    assert story.shown_run([run("a", 0), mine(0)], "2025-04-02") == "mine"
    assert story.shown_run([run("a", 9, day="2025-03-27"), run("b", 0)], "2025-04-02") == "b"
    assert story.shown_run([], "2025-04-02") == ""


def test_scores_say_who_gave_them(told):
    assert told["scores"]["groundedness"]["by"] == "Future AGI" and told["scores"]["groundedness"]["of"] >= told["scores"]["groundedness"]["passed"] > 0
    assert told["models"] == {"writer": "deepseek-v4.1-flash-1017", "second": "glm-5.3-flash", "judge": "groundedness of Future AGI"}


def test_no_key_and_no_folder_of_this_computer_is_in_what_is_kept(ledger):
    assert not ledger.get("desk_key") and not ledger.get("bot_key") and not ledger.rows("select 1 from readings")
    for name in ("demo-traces.jsonl", "demo-prepared.json"):
        text = (made() / name).read_text(encoding="utf-8")
        assert not re.search(r"[A-Z]:\\\\|/home/|/Users/|\"resource\"|host\.name|process\.", text), name
