"""The check that Future AGI's cloud runs on every answer: does it stop what it claims to stop, and does the file stand alone there?"""
import json
import sys
from pathlib import Path

import httpx
import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import future_agi_setup as setup  # noqa: E402

ROWS = """Plan: Free. Requests: 100,000 per day. Log retention: 3 days. Price: $0.
Plan: Pro. Requests: 10M per month. Log retention: 7 days. Price: $5 per month. Builds: 200 Build Cloud minutes.
Legacy Pro. Requests: 5,000 per day.
Starting April 1, 2025, a file can be up to 25 MB, in chunks of 64 KB."""


@pytest.fixture(scope="module")
def evaluate():
    """As their sandbox runs it: the text of one file, with nothing of ours around it."""
    alone: dict = {}
    exec(compile(setup.CHECK.read_text(encoding="utf-8"), "sent", "exec"), alone)
    return lambda answer, question="", lines=ROWS: alone["evaluate"](input=question, output=answer, expected=None, context=lines, row_id="unknown fields are ignored")


@pytest.mark.parametrize("answer", [
    "The Free plan allows 100K requests a day and keeps logs for three days.", "Pro has 10 million requests per month for $5.", "On Pro, logs are kept for one week, which is 7 days.",
    "Free: 100,000 requests/day. Pro: 10,000,000 requests monthly.", "Files of up to 25 MB are allowed since 1 April 2025.", "Legacy Pro came with 5,000 requests per day.",
    "Pro includes 200 minutes of Build Cloud.", "Free keeps logs for 3 days, and Pro 7.", "It is no longer 50 requests per day. Free has 100,000 per day.", "There is no such limit.", "",
])  # fmt: skip
def test_what_the_page_says_passes(evaluate, answer):
    assert evaluate(answer)["score"] == 1, evaluate(answer)["reason"]


@pytest.mark.parametrize(("answer", "why"), [
    ("The Free plan allows 100,000 requests per month.", '"100000": the page gives this amount for another period or for none'), ("Free keeps logs for 7 days.", '"7 days": the page gives this amount for another plan'),
    ("The Free plan allows 10 million requests a month.", "another plan"), ("Pro allows 5,000 requests per day.", "an older plan"), ("Files of up to 25 GB are allowed.", '"25 GB": the page gives this number with another unit'),
    ("Pro includes 200 Build Cloud hours.", "another unit"), ("Files are cut into chunks of 64%.", '"64%": the page gives this number with another unit'), ("It starts on April 2, 2025.", '"2 April 2025": it is not in the lines of the page'),
    ("The Pro plan costs €5 per month.", "another unit"), ("Pro keeps logs for five days.", '"5 days"'), ("The Free plan has unlimited requests.", '"unlimited"'),
])  # fmt: skip
def test_the_right_number_in_the_wrong_place_is_stopped(evaluate, answer, why):
    assert evaluate(answer)["score"] == 0 and why in evaluate(answer)["reason"], evaluate(answer)


def test_a_number_of_the_question_counts_only_where_it_is_weighed(evaluate):
    asked = "Can I make 400 requests per hour?"
    assert evaluate("No, 400 per hour is over the limit.", asked)["score"] == 1 and evaluate("Yes, 400 per hour are allowed.", asked)["score"] == 0


TABLE = """Here "a free account" or "the free plan" means Personal.

The lines of the page that the answer names:
User type: Unauthenticated Users. Pull rate limit per 6 hours: 100 per IPv4 address or IPv6 /64 subnet.
User type: Personal (authenticated). Pull rate limit per 6 hours: 200. Number of public repositories: Unlimited. Number of private repositories: Up to 1.
User type: Pro (authenticated). Pull rate limit per 6 hours: Unlimited. Number of public repositories: Unlimited. Number of private repositories: Unlimited."""
LOGS = """Workers Logs: Workers Paid: 20 million events per month included, then $0.60 per additional million events.
Steps. Workers Paid: 500,000 included per month + $0.80/ additional 100,000 per month."""
KEPT = """Workers Logs: Workers Paid. Log Events Written: 20 million included per month +$0.60 per additional million. Retention: 7 Days.
Workers KV: Keys read. Free plan: 100,000 / day. Paid plan: 10 million/month, + $0.50/million."""
MINUTES = """Docker plan / Docker Pro: 200 Docker Build Cloud build minutes per month.
Docker plan / Docker Team: 500 Docker Build Cloud build minutes per month."""


@pytest.mark.parametrize(("lines", "answer", "question"), [
    (TABLE, "You can pull 100 images every 6 hours without an account and 200 with a free one.", ""), (ROWS, "This has been so since 2025-04-01.", ""),
    (TABLE, "Your 3 CI machines share the 100 pulls per 6 hours if they use one address.", "We have 3 CI machines without a login. Do they share the limit?"),
    (TABLE, "Yes. Your 50 pulls stay within the 200 pulls per 6 hours of a free account.", "I need 50 pulls per 6 hours. Is a free account enough?"),
    (TABLE, "Yes, 50 pulls fit in the 200 pulls per 6 hours that Personal allows.", "Is Personal enough for 50 pulls in 6 hours?"),
    (TABLE, "No, 250 pulls are more than the 200 pulls per 6 hours of a free account.", "Can I make 250 pulls in 6 hours on a free account?"),
    (TABLE, "Personal has one private repository and unlimited public ones.", ""), (TABLE, "Pro users have no pull rate limit.", ""), (TABLE, "All plans have unlimited public repositories.", ""),
    (TABLE, "Personal users get 200 downloads per 6 hours.", ""), (MINUTES, "They do not roll over. On Pro you get 200 new ones every month.", ""), (MINUTES, "Team includes 500 build minutes a month, and Pro 200.", ""),
    (LOGS, "Each additional million of events costs $0.60.", ""), (LOGS, "Beyond 20 million events you pay 60 cents per million.", ""), (LOGS, "Another 100,000 steps cost $0.80.", ""), (ROWS, "Everyone on Free has 100,000 requests a day.", ""),
    (KEPT, "On Workers Paid your logs stay for a week.", ""), ("Workers Logs: Workers Free: 200,000 events per day. Workers Paid: 20 million events per month.", "Workers Paid includes 20M log events per month.", ""), (KEPT, "Workers Paid includes 10 million reads a month. After that, a million reads cost 50 cents.", ""),
    (MINUTES, "Yes. Pro includes 200 build minutes per month, which covers your 150.", "We need 150 build minutes a month. Is Pro enough?"),
    (TABLE, "You get as many public repositories as you like, plus one private repository.", "What repositories do I get with Docker Personal?"),
])  # fmt: skip
def test_ordinary_true_answers_pass(evaluate, lines, answer, question):
    """Written by a second person who tried to get right answers stopped."""
    assert evaluate(answer, question, lines)["score"] == 1, evaluate(answer, question, lines)["reason"]


@pytest.mark.parametrize(("lines", "answer", "question", "why"), [
    (TABLE, "Personal has unlimited pulls.", "", "for something else"), (TABLE, "Personal accounts have no pull rate limit.", "", "for something else"), (TABLE, "Personal comes with 200 private repositories.", "", "for something else"),
    (TABLE, "With Personal you get unlimited private repositories.", "", "for something else"), (MINUTES, "Yes. Pro includes 200 build minutes per month, which covers your 300.", "We need 300 build minutes a month. Is Pro enough?", "not in the lines"),
    (MINUTES, "Every plan has 500 build minutes per month.", "", "not for every plan"), (TABLE, "All users have unlimited pulls.", "", "not for every plan"), (MINUTES, "Everyone gets 200 build minutes per month.", "", "not for every plan"),
    (LOGS, "Additional events cost $0.60 each.", "", "for 1000000 of them"), (LOGS, "More steps cost $0.80 for each step.", "", "for 100000 of them"), (LOGS, "More steps cost $0.80 per million.", "", "for 100000 of them"),
    (TABLE, "Yes, you can make no more than 250 pulls in 6 hours with a free account.", "Can I make 250 pulls in 6 hours on a free account?", "not in the lines"),
    (TABLE, "Yes, 250 pulls fit in the 200 pulls per 6 hours that Personal allows.", "Are 250 pulls in 6 hours fine on Personal?", "not in the lines"),
    (TABLE, "Yes, your 250 pulls are fine with a free account.", "Are 250 pulls in 6 hours fine on Personal?", "not in the lines"),
    (TABLE, "Without an account you get 200 pulls per 6 hours, and with a free one 100.", "", "another plan"), (ROWS, "It starts on 2025-04-02.", "", "2 April 2025"), (MINUTES, "On Pro you get 500 new ones every month.", "", "another plan"),
])  # fmt: skip
def test_more_false_answers_are_stopped(evaluate, lines, answer, question, why):
    assert evaluate(answer, question, lines)["score"] == 0 and why in evaluate(answer, question, lines)["reason"], evaluate(answer, question, lines)


def test_it_reads_the_context_that_our_spans_carry(evaluate):
    """What a plan's name means comes from the page. The other lines are there for the model and do not count here."""
    context = ('Here "a free account" or "the free plan" means Personal.\n\nThe lines of the page that the answer names:\n[4] (Limits) Plan: Personal. Pulls per 6 hours: 200.\n\n'
               "Other lines of the same page:\n[5] (Limits) Plan: Pro. Pulls per 6 hours: 900.")  # fmt: skip
    assert evaluate("The free plan allows 200 pulls every six hours.", lines=context)["score"] == 1
    assert evaluate("Pro allows 900 pulls every six hours.", lines=context)["score"] == 0


def test_on_answers_whose_truth_is_known():
    """The numbers in evidence/amounts-check.json. The earlier check let all 36 false answers of the first set pass."""
    kept = json.loads((SCRIPTS.parent / "evidence" / "amounts-check.json").read_text(encoding="utf-8"))
    assert setup.try_it() == {file: {k: n for k, n in now.items() if k in ("false_answers", "false_stopped", "true_answers", "true_passed")} for file, now in kept["now"].items()}
    assert all(now["true_passed"] == now["true_answers"] for now in kept["now"].values()), "it never stops a true answer of these sets"


def test_the_setup_says_which_key_is_missing(monkeypatch):
    monkeypatch.setenv("FI_API_KEY", "a-stand-in")
    monkeypatch.setattr(sys, "argv", ["future_agi_setup.py"])
    with pytest.raises(SystemExit, match="^FI_SECRET_KEY missing"):
        setup.main()


def test_the_setup_sends_the_file_as_it_stands_and_both_checks_read_the_same_lines(monkeypatch, capsys):
    """The platform is a stand-in here. The addresses are those that the version before this one used in the real one."""
    sent, real, there = [], httpx.Client, ["Every answer against its page"]

    def reply(request):
        path, given = request.url.path, json.loads(request.content or b"{}")
        sent.append((request.method, path, given))
        if path.endswith("list_projects/"):
            return httpx.Response(200, json={"result": {"table": [{"id": "p1", "name": "putright"}]}})
        if path.endswith("eval-templates/list/"):
            return httpx.Response(200, json={"result": {"items": [{"id": "t-theirs", "name": "groundedness"}] if given["search"] == "groundedness" else []}})
        if path.endswith("list_eval_tasks/"):
            return httpx.Response(200, json={"result": {"table": [{"name": name} for name in there]}})
        if request.method == "GET":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, json={"result": {"id": f"made-{len(sent)}"}})

    for key in ("FI_API_KEY", "FI_SECRET_KEY"):
        monkeypatch.setenv(key, "a-stand-in")
    monkeypatch.setattr(setup.httpx, "Client", lambda **given: real(transport=httpx.MockTransport(reply), **given))
    monkeypatch.setattr(sys, "argv", ["future_agi_setup.py"])
    setup.main()
    made = {path.rstrip("/").rpartition("/")[2]: given for method, path, given in sent if method == "POST"}
    assert made["create-v2"]["code"] == setup.CHECK.read_text(encoding="utf-8") and len(made["create-v2"]["code"]) < 100_000, "their limit"
    checks = [given for method, path, given in sent if (method, path) == ("POST", "/tracer/custom-eval-config/")]
    assert [c["name"] for c in checks] == ["amounts with unit, period and plan", "groundedness"] and all(c["mapping"]["context"] == "putright.context" for c in checks)
    assert made["eval-task"]["run_type"] == "continuous" and len(made["eval-task"]["evals"]) == 2
    assert "Delete both in the dashboard" in capsys.readouterr().out, "the check it replaces is still there"
    monkeypatch.setattr(sys, "argv", ["future_agi_setup.py", "--past"])
    for made_then in (["continuous", "historical"], []):  # started twice, it uses the free evaluations once
        sent.clear()
        setup.main()
        tasks = [given for method, path, given in sent if (method, path) == ("POST", "/tracer/eval-task/")]
        assert [t["run_type"] for t in tasks] == made_then
        there += [t["name"] for t in tasks]
    assert "is there already" in capsys.readouterr().out
