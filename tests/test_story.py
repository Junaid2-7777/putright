"""story.json tells what is in the ledger and the traces of a recording, and nothing else. It is held against a small recording: see small_run.py."""
import json
import re
from types import SimpleNamespace

import pytest
from small_run import CODE, LAPTOP, PULLS, made

from putright import story
from putright.letters import answer_in, withdrawn
from putright.libraries import LIBRARIES
from putright.site import LEDGER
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
    assert days["2025.3.27"]["decided"]["waiting"] == days["2025.3.27"]["decided"]["tested_again"] + 1, "every card that nobody decided waited, and the two that the next change overtook are among them"
    assert days["2025.4.2"]["decided"]["waiting"] == 2 and days["2025.4.2"]["decided"]["tested_again"] == 0
    for day in list(days.values())[:-1]:
        fresh = [r for r in told["runs"] if r["day"] == day["day"]]
        assert day["carried"] == day["answers"]["broke"] - len(fresh), "what does not hold is either looked into that day, or its correction from before still waits"


def test_a_version_that_no_answer_was_tested_on_is_no_day_of_the_run(tmp_path):
    """The replay would say of it that no answer broke, and nobody knows that."""
    def days(ledger, *skipped):
        (tmp_path / "copy.db").write_bytes(ledger.read_bytes())
        store = Store(tmp_path / "copy.db")
        for version in skipped:
            store.write("delete from results where release=?", version)
        found = story.tell(store, {}, LIBRARIES["demo"])["days"]
        store.db.close()
        return {d["version"]: d for d in found if not d.get("check")}

    published = days(LEDGER)
    assert published and all(sum(d["answers"].values()) for d in published.values()), "in the recording that is published"
    found = days(made() / "demo.db", "2025.3.27")
    assert list(found) == ["2025.1.21", "2025.2.22", "2025.4.2"] and found["2025.4.2"]["lines"]["gone"] > 1, "its lines are held against the last version that was tested"


def test_two_pages_that_disagree_are_shown_with_both_lines(told):
    day = told["days"][2]
    assert {d["question"] for d in day["disputed"]} == {r["question"] for r in [*runs_about(told, LAPTOP), *runs_about(told, PULLS)]}
    for found in day["disputed"]:
        assert sorted(re.search(r"\b[12]00\b", x["text"])[0] for x in found["lines"]) == ["100", "200"] and len({x["page"] for x in found["lines"]}) == 2
    assert not told["days"][0]["disputed"], "what a judge held against an answer is no dispute between two pages"


def test_of_the_lines_a_draft_names_the_one_with_the_figure_is_shown():
    pages = LIBRARIES["demo"].lab("2025.3.27")
    every = pages.statements()
    counted, figure = (next(i for i, s in enumerate(every) if s.text.startswith(start) and s.page == "Docker Hub pull usage and limits") for start in ("The pull rate limit is calculated on a 6-hour basis", "User type: Personal (authenticated)"))
    run = SimpleNamespace(drafts=lambda: [{"answer": "Signed in with a free Docker Personal account, you can pull 200 images per 6 hours.", "because": [counted, figure]}])
    first, second = story._pair({"question": "I use a free account and log in on my laptop. How often can I pull?"}, run, pages)
    assert "200" in first["text"] and "100 pulls per 6 hours" in second["text"] and first["page"] != second["page"]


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
        assert run["ended"] in story.ENDS and run["trace"]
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
    shown = next(r["answer"] for r in told["runs"] if r["repair"] == told["show"])
    for end, one in told["examples"].items():
        assert (one is None) == (told["ends"][end] == 0), end
        if one:
            assert one["answer"] not in (shown, told["question"]["answer"]) and one["before"] == was[one["answer"]]
            assert (one["after"] != "" and one["after"] in last[one["answer"]]["message"]) == (end == "corrected") and (one["why"] != "") == (end == "left to a person")


FALSE_FIGURE, ONE_WORD = 'the number 40 is in none of the statements. Do not calculate or estimate', 'the answer says "free", which is on no line of the page'


def a_run(repair, refusals=(), person="visitor-01", day="2025-04-02", ended="corrected"):
    steps = [s for why in refusals for s in (story.step(1, "agent", "draft", "A free account gets 40 pulls per hour."), story.step(1, "code", "refused", why, False))]
    return {"repair": repair, "refused": len(refusals), "person": person, "day": day, "ended": ended, "steps": steps}


def test_the_run_that_is_shown_has_a_refusal_that_a_reader_understands():
    mine = lambda *refusals: a_run(9, refusals, story.SHOWN)  # noqa: E731
    assert story.shown_run([a_run(1, [FALSE_FIGURE]), mine(FALSE_FIGURE)]) == 9, "the customer of the home page, if there is something to see"
    assert story.shown_run([a_run(1, [FALSE_FIGURE]), mine(ONE_WORD)]) == 1, "a stop at one word that a reader would let pass is no proof of anything"
    assert story.shown_run([a_run(1, [ONE_WORD]), mine()]) == 1 and story.shown_run([a_run(1), mine()]) == 9
    assert story.shown_run([a_run(1, [FALSE_FIGURE] * 3), a_run(2, [FALSE_FIGURE])]) == 2, "the one that is easiest to follow"
    assert story.shown_run([a_run(1, [FALSE_FIGURE], ended="left to a person"), a_run(2, [FALSE_FIGURE], day="2025-03-27")]) == 2, "and one that ends in an answer"
    assert story.shown_run([]) is None


def test_a_check_before_the_agent_is_shown_and_is_no_refused_draft(told):
    """A second model may object to the old answer while Putright still looks whether it holds. The agent has written nothing then."""
    for run in told["runs"]:
        begins = next((n for n, s in enumerate(run["steps"]) if s["who"] == "agent"), len(run["steps"]))
        assert run["refused"] == sum(s["what"] in story.SENT_BACK for s in run["steps"][begins:])
        looked = [s["at"] for s in run["steps"][:begins] if s["who"] == "code" and s["what"] in ("passed", "proof")]
        assert not looked or min(looked) > 0, "plain code compares after the second model has pointed at the lines, and not in the second before it was asked"


def test_a_card_that_the_next_change_overtook_says_so(told, ledger):
    gone = {r["id"] for r in ledger.rows("select id from repairs where approval='overtaken' and method!='none'")}
    ends = {r["repair"]: [s for s in r["steps"] if s["who"] == "person"][-1] for r in told["runs"]}
    assert gone and {n for n, s in ends.items() if s["what"] == "overtaken"} == gone
    after = {"2025-02-22": "27 March 2025", "2025-03-27": "2 April 2025"}
    assert all(ends[r["repair"]]["text"] == after.get(r["day"], "22 February 2025") for r in told["runs"] if r["repair"] in gone), "the day of the change that came in between"


def test_everybody_has_one_end_and_the_ends_add_up(told, ledger):
    assert [a["answer"] for a in told["answers"]] == [a["id"] for a in ledger.rows("select id from answers order by answered, rowid")]
    assert {end: sum(a["end"] == end for a in told["answers"]) for end in story.ENDS} == told["ends"]


def test_every_answer_that_groundedness_read_is_counted_with_the_refused_ones(told):
    """Also those in the replies to a note and to a new question, which are no run of the timeline. A verdict on what was taken back is another check and does not count here."""
    spans = [json.loads(line) for line in (made() / "demo-traces.jsonl").read_text(encoding="utf-8").splitlines()]
    said = [e["attributes"]["gen_ai.evaluation.score.label"] for s in spans if s["name"] == "eval.groundedness" for e in s["events"] if e["name"] == "gen_ai.evaluation.result"]
    assert told["judged"] == {"by": "Future AGI", "of": len(said), "refused": len(said) - said.count("pass")} and told["judged"]["refused"] > 0


def test_scores_say_who_gave_them(told):
    assert told["scores"]["groundedness"]["by"] == "Future AGI" and told["scores"]["groundedness"]["of"] >= told["scores"]["groundedness"]["passed"] > 0
    assert told["models"] == {"writer": "deepseek-v4.1-flash-1017", "second": "glm-5.3-flash", "judge": "groundedness of Future AGI"}


def test_no_key_and_no_folder_of_this_computer_is_in_what_is_kept(ledger):
    assert not ledger.get("desk_key") and not ledger.get("bot_key") and not ledger.rows("select 1 from readings")
    for name in ("demo-traces.jsonl", "demo-prepared.json"):
        text = (made() / name).read_text(encoding="utf-8")
        assert not re.search(r"[A-Z]:\\\\|/home/|/Users/|\"resource\"|host\.name|process\.", text), name
