"""The pages of the recorded run: home, the replay, the evidence and the way in. Their own scripts run in Node.js over a small story, and over the least that a recording can hold.
No number of the recording may stand in a page itself, because the next recording has other ones."""
import argparse
import copy
import csv
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import httpx
import pytest
from test_handover import asked, desk, folder, given, quiet  # noqa: F401  (a service with stand-in models)
from test_page_texts import PAGES, read, words

from putright import cli, mask
from putright.libraries import from_pages
from putright.record import record

ROOT = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
OLD, SECOND = "From March 1, 2025, you can pull 40 images per hour when you are signed in with a free Docker Personal account.", "From April 1, 2025, you can pull 100 images per hour when you are signed in with a free Docker Personal account."
LAST, ASKED = "You can make 200 pulls per 6 hours when you are signed in with a free Docker Personal account.", "I use a free account and log in on my laptop. How often can I pull?"
LINE = "User type: Personal (authenticated). Pull rate limit per 6 hours: 200."


def step(at, who, what, text="", ok=None, **more):
    return {"at": at, "who": who, "what": what, "text": text, "ok": ok} | more


def a_run(repair, day, person="visitor-15", ended="corrected", refused=1, approval="waiting", **more):
    steps = [step(0, "page", "line gone", "40 pulls per hour", False), step(4.4, "agent", "search", "Personal pull rate limit", True), step(4.4, "agent", "search", "free account", True), step(5, "agent", "read", "Docker Hub pull usage and limits", True)]
    if refused:
        steps += [step(12.5, "code", "refused", '"200 pulls per hour" is on no line of the page. The page says 200 per 6 hours', False), step(12.5, "agent", "draft", "A free account can make 200 pulls per hour.")]
    steps += [step(20, "agent", "draft", LAST), step(20.1, "code", "passed", "every number, unit and name was compared with 2 statements and the question, without an objection", True), step(22, "second model", "no objection", "", True), step(24, "Future AGI", "grounded", "The page says so.", True, score=1.0), step(24.2, "person", approval)]
    return {"answer": f"past-{person}", "repair": repair, "day": day, "question": ASKED if person == "visitor-15" else f"Question of {person}?", "person": person, "people": 1, "trace": "7f3a" * 8, "seconds": 24.2, "refused": refused, "status": "repaired", "ended": ended, "action": "tell", "steps": steps} | more


def a_day(day, note, runs=(), **more):
    ends = {end: sum(r["ended"] == end for r in runs) for end in ("corrected", "taken back", "confirmed", "left to a person")}
    return {"day": day, "version": day, "source": "https://github.com/docker/docs/commit/1", "note": note, "lines": {"gone": 1, "new": 1}, "answers": {"stood": 20, "broke": len(runs), "open": 1}, "ends": ends, "decided": {"by_script": 0, "waiting": 1}, "disputed": [], "seconds": 142} | more


def a_story(**more):
    early, late = [a_run(1, "2025-02-22", approval="approved", refused=0), a_run(2, "2025-02-22", "visitor-02", "taken back", 0)], [a_run(3, "2025-04-02"), a_run(4, "2025-04-02", "visitor-03", "confirmed", 0)]
    left = a_run(5, "2025-03-27", "visitor-04", "left to a person", 1, "needed", status="needs a person")
    pair = {"answer": "past-visitor-15", "question": ASKED, "lines": [{"page": "Pull limits", "under": "", "text": LINE}, {"page": "Plans", "under": "", "text": "Docker Personal: 100 pulls per 6 hours"}], "reason": "The pages disagree."}
    days = [a_day("2025-01-21", "It says 40 an hour, from March."), a_day("2025-02-22", "It says 100 an hour, from April.", early), a_day("2025-03-27", "One page says 200 per 6 hours, another 100.", [left], disputed=[pair]), a_day("2025-04-02", 'Docker fixes its page: "200".', late),
            {"day": "2026-12-23", "version": "2026.12.23", "check": True, "source": "https://docs.docker.com/docker-hub/usage/", "note": "Read again.", "still": 3, "of": 4, "answers": {}}]  # fmt: skip
    texts = [{"day": "2025-02-10", "version": "", "text": OLD, "amount": "40 images per hour", "state": "told"}, {"day": "2025-02-22", "version": "", "text": SECOND, "amount": "100 images per hour", "state": "told"}, {"day": "2025-04-02", "version": "", "text": LAST, "amount": "200 pulls per 6 hours", "state": "waiting"}]
    return {"recorded": "2026-12-25", "models": {}, "question": {"answer": "past-visitor-15", "person": "visitor-15", "question": ASKED, "asked": "2025-02-10", "texts": texts}, "days": days, "runs": [*early, left, *late], "show": "past-visitor-15",
            "ends": {"corrected": 1, "taken back": 1, "confirmed": 1, "left to a person": 1}, "prepared": {"notes": {}, "wrong": {}, "questions": []}, "code": [], "scores": {"groundedness": {"by": "Future AGI", "of": 5, "passed": 4}}} | more  # fmt: skip


def smallest():
    """One day, one answer, nothing refused, nothing checked later."""
    run = a_run(1, "2025-01-21", refused=0)
    story = a_story(days=[a_day("2025-01-21", "", [run])], runs=[run], show=run["answer"], ends={"corrected": 1, "taken back": 0, "confirmed": 0, "left to a person": 0}, scores={})
    story["question"]["texts"] = story["question"]["texts"][:1]
    return story


def an_answer(run):
    message = f'On 10 February 2025 I told you: "{OLD}" That is out of date, and I am sorry.\n\n{LAST}\n\nThe page, as it stood on 2 April 2025, says:\n\n> {LINE}'
    return {"id": run["answer"], "person": run["person"], "question": run["question"], "body": OLD, "original_body": None, "repairs": [{"id": run["repair"], "status": run["status"], "approval": "waiting", "message": message, "reason": "No line gives it.", "proof": {"lines": [{"text": LINE}]}}]}


def replies(story):
    people = [{"person": f"visitor-{n:02}", "question": f"Question {n}?"} for n in (1, 2, 3, 4)] + [{"person": "visitor-15", "question": ASKED}]
    spans = [{"name": "put right one answer", "kind": "AGENT", "depth": 0, "ok": True, "at": 0, "seconds": 24.2, "tokens": 0, "scores": []}, {"name": "Model call", "kind": "LLM", "depth": 1, "ok": True, "at": 0, "seconds": 4.4, "tokens": 900, "scores": []}, {"name": "search", "kind": "TOOL", "depth": 1, "ok": True, "at": 4.4, "seconds": 0, "tokens": 0, "scores": []},
             {"name": "search", "kind": "TOOL", "depth": 1, "ok": True, "at": 4.4, "seconds": 0, "tokens": 0, "scores": []}, {"name": "eval.groundedness", "kind": "GUARDRAIL", "depth": 1, "ok": True, "at": 22, "seconds": 2, "tokens": 0, "scores": []}]  # fmt: skip
    trace = [{"id": "7f3a" * 8, "seconds": 24.2, "model_calls": 1, "tokens": 900, "steps": spans}]
    return {"/api/story": story, "/api/me": {"people": people}, "/api/record?library=pages": record("pages"), "/api/desk": {"to_read": []}} | {f"/api/answer/{r['answer']}": an_answer(r) for r in story["runs"]} | {f"/api/trace/{r['answer']}": trace for r in story["runs"]}


def home(story):
    return read("home.html", replies(story))


def test_the_start_page_corrects_the_sentence_twice_and_gives_the_dates():
    seen = home(a_story())
    assert ASKED in seen["sheet"] and "200 per 6 hours\n100 per hour\n40 images per hour" in seen["sheet"], "the newest stands on top"
    dates = seen["dates"].replace("\n", " ")
    assert "21 January 2025It says 40" in dates and "22 FebruaryIt says 100" in dates and "2 AprilDocker fixes its page: “200”." in dates and "2026" not in dates
    assert "another 100. Putright does not choose. A person sees both lines." in dates


def test_the_start_page_says_who_did_what_and_when():
    seen = home(a_story())["steps"]
    assert "12.5 s\nPlain code says no\n“200 pulls per hour” is on no line of the page. The page says 200 per 6 hours." in seen
    assert seen.index("“A free account can make 200 pulls per hour.”") < seen.index("says no"), "the draft stands before what was said about it"
    assert "searches 2 times, first for “Personal pull rate limit”, then reads “Docker Hub pull usage and limits”." in seen
    assert "finds it grounded in the page, 1.0 of 1. The whole run is trace 7f3a7f3a there." in seen and "You\napprove the message, change it, or decline it. Open this one on the desk" in seen


def test_the_four_ends_have_the_numbers_of_the_recording():
    seen = home(a_story())
    assert "Of the 4 answers in this recording, 3 ended without a person writing a word." in seen["ends-about"] and "One could not be settled" in seen["ends-about"]
    assert all(f"1 {end}" in seen["four"] for end in ("corrected", "still true", "taken back", "left to a person"))
    assert "In this recording it read 5 texts, and found the page behind 4. This is the trace of the run above, 7f3a" in seen["cloud-about"]
    assert "Searches and reads, 2 times" in seen["trace"] and "Future AGI: groundedness" in seen["trace"]


def test_the_start_page_fits_the_smallest_recording():
    seen = home(smallest())
    assert "from any of them would have sent the agent back" in seen["run-about"] and "says no" not in seen["steps"]
    assert seen["ends-about"].startswith("Of the 1 answer in this recording, all ended without") and "taken back" not in seen["four"]
    assert not any("undefined" in text or "NaN" in text or "null" in text for text in seen.values() if isinstance(text, str))


def test_a_start_page_without_a_recording_says_so():
    seen = read("home.html", {"/api/record?library=pages": record("pages")})
    assert "The recording could not be opened." in seen["dates"] and "ends" not in seen and "run" not in seen


def test_the_first_answer_on_the_start_page_is_the_one_of_the_file():
    """It stands in the page itself, so that there is something to read before the recording has arrived."""
    page = (PAGES / "home.html").read_text(encoding="utf-8")
    with (ROOT / "data/pages/docker-hub/past-answers.csv").open(encoding="utf-8", newline="") as file:
        given = {row["question"]: row["answer"] for row in csv.DictReader(file)}
    question, answer = re.search(r'<p class="asked">“(.*?)”</p>\s*<p class="print">(.*?)</p>', page, re.S).groups()
    assert given[question] == words(answer.replace("&nbsp;", ""))


def test_no_number_of_a_recording_is_typed_into_the_pages():
    """Every figure in the pages is one of these, and none of them comes from a recording."""
    facts = {"home.html": {"60", "04", "812.02", "5.84", "7.20", "10", "1", "2026", "2025", "40"}, "watch.html": {"2025"}}
    for name, allowed in facts.items():
        body = re.sub(r"(?s)<script>.*?</script>|<head>.*?</head>", "", (PAGES / name).read_text(encoding="utf-8"))
        assert set(re.findall(r"\d[\d.,]*\d|\d", words(body).replace("&nbsp;", ""))) <= allowed, name


def test_the_two_false_answers_of_the_start_page_are_from_the_test():
    rows = json.loads((ROOT / "evidence/chain-attacks.json").read_text(encoding="utf-8"))
    page = (PAGES / "home.html").read_text(encoding="utf-8")
    shown = re.findall(r'<div><p class="print">(.*?)</p></div>\s*<div><p><b>.*?</b>(.*?)</p>', page, re.S)
    assert len(shown) == 2
    for marked, why in shown:
        false = re.sub(r"\s+([.,])", r"\1", words(re.sub(r"<ins>.*?</ins>", "", marked)))
        row = next(r for r in rows if re.sub(r"\s+", " ", r["answer"]) == false)
        assert not row["fit"] and bool(row["gate"]) == ("let this one through" not in why) and bool(row["second_model"]) == ("second model missed" not in why)


def test_the_figures_about_real_bots_come_from_the_evidence():
    seen, m = home(a_story()), record("pages")
    first, second = m["releases"][:2]
    assert f"{first['told']}\nof {first['broke']}" in seen["sums"].replace(" of", "\nof") and f"{first['library']} {first['release']}" in seen["sums"] and f"{second['told_people']} people" in seen["sums"]
    assert "LangChain" not in seen["sums"], "that bot had stopped long before the release, and the start page has no room to say so"
    assert seen["by-code"] == "stopped 24 of 36 false answers" and "together stopped all 36." in seen["fooled"]


def watch(story, then="", **more):
    return read("watch.html", replies(story), then, **more)


def test_the_replay_takes_a_minute_whatever_the_recording_holds():
    """The start page promises it on its first button."""
    assert "60 seconds" in (PAGES / "home.html").read_text(encoding="utf-8")
    seen = watch(a_story(), "[LENGTH, queue.reduce((n, m) => n + m.wait, 0)]")["value"]
    assert seen[0] == 60_000 and 35_000 < seen[1] <= 60_001
    many = a_story()
    many["runs"] = [copy.deepcopy(r) | {"repair": n} for n, r in enumerate(many["runs"] * 5)]
    assert watch(many, "queue.reduce((n, m) => n + m.wait, 0)")["value"] <= 60_001


def test_the_replay_ends_with_every_day_every_answer_and_the_run():
    seen = watch(a_story(), "(toTheEnd(), [$('days').textContent, $('list').textContent, $('stage').textContent, $('play').textContent])")["value"]
    assert "22 February2 broke: 1 corrected, 1 taken back" in seen[0] and "27 March1 broke: 1 to a person" in seen[0] and "23 December 20263 of 4 stand on the same words" in seen[0]
    assert "Question 2?taken back" in seen[1] and "Question 4?to a person" in seen[1] and seen[1].startswith("Question 1?Question 2?"), "an answer that never broke has no word beside it"
    assert "Plain code says no" in seen[2] and "3 of 4 final answers still stand" in seen[2] and seen[3] == "Play"


def test_a_step_shows_the_next_moment_and_the_speed_is_named():
    to_the_run = "(() => { while (!$('speed').textContent.startsWith('This run')) next(); return [$('speed').textContent, $('stage').textContent] })()"
    seen = watch(a_story(), to_the_run)["value"]
    assert re.fullmatch(r"This run took 24\.2 s\. It is shown .+ and the times beside it are the real ones\.", seen[0]) and ASKED in seen[1]
    dispute = "(() => { while (!$('stage').textContent.includes('does not choose')) next(); return $('stage').textContent })()"
    seen = watch(a_story(), dispute)["value"]
    assert LINE in seen and "Docker Personal: 100 pulls per 6 hours" in seen and "shows both to a person and sends nothing" in seen


def test_the_short_list_begins_with_an_answer_that_was_sent_back():
    seen = watch(a_story())
    assert seen["picks"].startswith(f"{ASKED}\nSent back once, then corrected") and "Sent back once, then left to a person" in seen["picks"] and "Taken back" in seen["picks"]
    assert "Plain code" in watch(a_story(), "(choose(story.runs[2]), toTheEnd(), $('stage').textContent)")["value"]


def test_the_replay_fits_the_smallest_recording_and_says_when_there_is_none():
    seen = watch(smallest(), "(toTheEnd(), $('stage').textContent + $('days').textContent)")["value"]
    assert "1 broke: 1 corrected" in seen and not re.search("undefined|NaN|null", seen)
    assert "There is no run in this recording." in watch(smallest() | {"runs": []})["stage"]
    gone = read("watch.html", {})
    assert gone["headline"] == "The recording could not be opened." and "[object" not in gone["speed"]


def test_the_address_of_another_run_opens_it_on_the_page_that_is_open():
    """Only the end of the address changes, and a browser does not load the page again for that."""
    seen = watch(a_story(), "(() => { const before = chosen; location.hash = '#run-2'; heard.hashchange(); const then = chosen; location.hash = '#run-99'; heard.hashchange(); return [before?.repair ?? null, then?.repair, chosen?.repair] })()")["value"]
    assert seen == [None, 2, 2], "and an address that no run has changes nothing"


def test_the_four_buttons_of_the_replay_fit_beside_each_other_on_a_phone():
    """They stand in one row at the bottom of the screen, and a longer last one was cut off at the edge."""
    page = (PAGES / "watch.html").read_text(encoding="utf-8")
    labels = re.findall(r'id="again">([^<]*)<', page) + re.findall(r"\$\('again'\)\.textContent = '([^']*)'", page)
    assert len(labels) == 3 and all(len(label) <= len("Start again") for label in labels), labels


def test_code_has_the_same_loop_and_is_left_out_if_none_was_recorded():
    assert not watch(a_story())["code"]
    one = {"library": "LangChain", "release": "1.0.0", "question": "How do I import it?", "url": "https://github.com/x/1", "old": "from langchain import A\nprint(A)", "broke": "It moved.", "how": "agent", "new": "from langchain_classic import A\nprint(A)", "level_says": "Tested: it ran.", "refused": 1, "seconds": 41.0,
           "steps": [step(1, "agent", "list", "langchain", True), step(3, "code", "refused", "it does not run", False)]}  # fmt: skip
    seen = watch(a_story(code=[one, one | {"how": "given up", "new": "", "steps": []}]))["code"]
    assert "An agent wrote the new code in 41.0 s, and was sent back once." in seen and "The agent gave up, and nothing is sent." in seen
    assert "from langchain import A\nfrom langchain_classic import A" in seen and "print" not in seen.split("The whole code")[0] and "nobody was written to" in seen
    back = watch(a_story(code=[one | {"how": "given up", "status": "taken back", "new": "", "reason": "no module offers it any more"}]))["code"]
    assert "so the answer is taken back.\nNo module offers it any more." in back and "gave up" not in back


LETTER = f'On 10 February 2025 I told you: "{OLD}" That is out of date, and I am sorry.\n\n{SECOND}\n\nThe page, as it stood on 22 February 2025, says:\n\n> Authenticated users with a free account: 100 pulls/hour\n\nA person can help at https://www.docker.com/support/'


def correction(**more):
    return {"id": 3, "repair": 7, "answer": "past-visitor-15", "status": "repaired", "sent": "2025-02-22", "message": LETTER, "seen": "2025-02-23", "by_script": True, "objection": None} | more


def asked_questions():
    steps = [step(0, "person", "question", "Is Pro unlimited?"), step(3, "agent", "read", "Docker Hub usage"), step(9, "agent", "draft", "Yes, with fair use."), step(9.1, "code", "passed", "", True)]
    answer = {"id": "new1", "question": "Is Pro unlimited?", "body": "Yes, with fair use.\n\nThe page, as it stood on 2 April 2025, says:\n\n> Pro: Unlimited", "answered": "2025-04-02", "corrections": [], "quiet": None}
    left = {"id": "new2", "question": "What does it cost?", "state": "failed", "reason": "No line of the pages speaks of it. A person can help at https://www.docker.com/support/", "why": "silent", "with_a_person": True, "steps": [], "seconds": 0}
    return [{"question": "Is Pro unlimited?", "seconds": 14.2, "kind": "answered", "steps": steps, "answer": answer, "waiting": None}, {"question": "What does it cost?", "seconds": 21.0, "kind": "not on the page", "steps": [step(0, "person", "question", "What does it cost?")], "answer": None, "waiting": left}]


def reader(corrections=(), waiting=(), answers=(), board=None, then="", **more):
    """What visitor-15 reads."""
    first = {"id": "past-visitor-15", "question": ASKED, "body": OLD, "answered": "2025-02-10", "release": "2025.1.21", "corrections": list(corrections), "quiet": None, "still_works_on": ""} | more
    me = {"library": "Docker Hub limits", "pages": True, "package": "Docker Hub limits, pages of", "recorded": True, "people": [{"person": "visitor-15", "question": ASKED}], "who": "visitor-15", "answers": [first, *answers], "waiting": list(waiting), "public": False, "release": "2025.4.2", "releases": ["2025.4.2"], "example": ""}
    story = a_story(prepared={"notes": {}, "wrong": {}, "questions": asked_questions()})
    return read("ask.html", {"/api/me": me, "/api/desk": board or {"repairs": [], "to_read": []}, "/api/story": story}, then)


def test_a_recording_never_asks_for_a_question_while_it_opens():
    seen = read("ask.html", {}, path="/read", fails=True)
    assert seen["recording"].startswith("What the person who asked gets to see.\nIt could not be opened yet.") and not any(seen[part] for part in ("opening", "form", "promise"))
    assert "Ask about" in read("ask.html", {}, fails=True)["opening"], "a live program stays as it was"


def test_the_replay_ends_with_the_way_to_the_desk_and_counts_no_cards():
    """The desk counts its cards itself, with the older ones that are still open. Two numbers for one thing would only puzzle."""
    assert watch(a_story(), "(() => { while (place < queue.length) step(); return $('stage').textContent })()")["value"].endswith("Decide one yourselfWhat nobody has decided yet waits on the desk.")


def test_the_customer_reads_the_correction_and_can_say_that_it_is_not_right():
    seen = reader([correction()], then="[...$('thread').querySelectorAll('del')].map(n => n.textContent).concat([...$('thread').querySelectorAll('ins')].map(n => n.textContent))")
    assert seen["value"] == ["From March 1, 2025,", "40 images per hour", "April 1, 2025", "100 images per hour"]
    assert "This is not right" in seen["thread"] and "Approved by the script that made this recording, 22 February 2025" in seen["thread"]


def test_an_objection_goes_to_the_repair_and_not_to_the_delivery():
    then = "(() => { const form = $('thread').querySelector('form'); form.querySelector('textarea').value = 'It still stops.'; return form.onsubmit({preventDefault() {}}) })()"
    assert reader([correction()], then=then)["sent"] == [["/api/object/7", {"note": "It still stops."}]]


def test_our_words_and_those_of_the_person_are_kept_apart():
    note = {"note": "It still stops at 40.", "asked": "2026-12-25", "said": "A person at the desk will read your note.", "reply": None, "replied": None, "state": "open"}
    seen = reader([correction(objection=note)])["thread"]
    assert "You said on 25 December 2026: “It still stops at 40.”" in seen and "A person at the desk will read your note." in seen and "This is not right" not in seen
    seen = reader([correction(objection=note | {"state": "replied", "said": "", "reply": "Please log in again.", "replied": "2026-12-26"})])["thread"]
    assert "A person at the desk answered on 26 December 2026\nPlease log in again." in seen and "This is still not right" in seen


def test_the_customer_page_leads_to_what_waits_on_the_desk():
    row = {"id": 9, "answer": "past-visitor-15", "approval": "waiting", "action": "tell"}
    assert "The page changed again. The next correction for visitor-15 waits for a person. Approve it, and it appears here. Decide it on the desk" in reader([correction()], board={"repairs": [row], "to_read": []})["thread"]
    assert "It changes the stored answer only, and visitor-15 gets no message." in reader(board={"repairs": [row | {"action": "correct quietly"}], "to_read": []})["thread"]
    assert "The pages do not settle this one" in reader(board={"repairs": [], "to_read": [{"answer": "past-visitor-15"}]})["thread"]
    assert "Nothing had to be written to visitor-15 so far." in reader()["thread"]


def test_a_recording_says_that_it_knows_only_its_own_questions():
    seen = reader()
    assert "it knows these questions only" in seen["known"] and "Is Pro unlimited?\nAnswered in 14.2 s" in seen["questions"] and "What does it cost?\nLeft to a person after 21.0 s" in seen["questions"]


def test_a_new_question_shows_its_answer_and_how_it_went():
    first, second = asked_questions()
    seen = reader(answers=[first["answer"]], waiting=[second["waiting"]])
    assert "Yes, with fair use." in seen["thread"] and "How it went, step by step, in 14.2 s" in seen["thread"]
    assert "No answer yet. A person has your question." in seen["thread"] and "No line of the pages speaks of it." in seen["thread"] and "Answer it on the desk" in seen["thread"]
    assert not seen["known"], "both have been asked, so there is nothing left to press"
    theirs = reader(answers=[first["answer"] | {"question": "Anything else?", "body": "Call us.\n\nA person wrote this answer. No program has checked it.", "by_person": True}])["thread"]
    assert "A person answered this on 2 April 2025." in theirs and "Call us." in theirs


def test_a_question_is_played_back_with_its_real_times():
    assert reader(then="[took(known[0]), steps(known[0]).length, walk(steps(known[0]), {}).children.length]")["value"] == ["Answered in 14.2 s", 3, 3]


def evidence_page(library="pages", then="", **more):
    found = json.loads(json.dumps(record(library))) | more  # a copy, because record() keeps its own
    return read("record.html", {f"/api/record?library={library}": found}, then, f"?library={library}")


def test_the_evidence_page_says_first_what_got_through_and_where_it_is_weak():
    m, seen = record("pages"), evidence_page(blind=None, again=None, baseline=None)
    real, read_ = m["real"], m["alone"]["sets"]["fact-attacks-reviewer"]
    assert seen["headline"] == "None of 36 false answers got past both checks." and "The price: the checks also stopped 7 of 24 true ones." in seen["under"]
    assert f"On {real['answers']} long public answers Putright was right about {real['right']} and left {real['open']} to a person." in seen["beside"] and f"{real['untrue']} said something untrue" in seen["beside"]
    assert f"got {read_['false_answers'] - read_['false_stopped']} of {read_['false_answers']} false answers past the plain code" in seen["beside"]
    assert "AI readers called 8 of its 24 messages fit, 9 weak and 7 unfit." in seen["held-back"] and "gave its last answer here on 24 January 2025" in seen["code-note"]
    assert not seen["newest"] and not seen["without"] and "undefined" not in json.dumps(seen) and "NaN" not in json.dumps(seen)


def test_the_evidence_page_takes_in_the_newest_measurements_by_itself():
    lines = ["Free: 60 hours a month"]
    blind = {"date": "2026-12-27", "service": "GitHub", "false": 60, "true": 40, "runs": 3, "table": [{"who": ["plain code"], "stopped": [40], "wrongly": [2]}, {"who": ["plain code", "second model", "Future AGI"], "stopped": [58, 59, 58], "wrongly": [3, 3, 3]}],
             "through": [{"question": "How long?", "answer": "For 90 hours.", "lines": lines, "in_runs": 2, "of_runs": 3}, {"question": "How many?", "answer": "All.", "lines": lines, "in_runs": 1, "of_runs": 3}]}  # fmt: skip
    ways = [{"who": "nobody looks", "found": 0, "to_a_person": 0, "missed": 9, "no_reply": 0, "false_alarms": 0}, {"who": "Putright", "found": 6, "to_a_person": 2, "missed": 0, "no_reply": 1, "false_alarms": 1}]
    seen = evidence_page(blind=blind, again={"date": "2026-12-27", "runs": 5, "cases": 24, "same_in_every_run": 21}, baseline={"date": "2026-12-27", "answers": 44, "outdated": 9, "right": 30, "ways": ways})
    assert seen["headline"] == "2 of 60 false answers got past every check."
    assert "Plain code, second model and Future AGI\n58, 59 and 58 of 60\n3 of 40" in seen["newest-rows"] and "Got through in 2 of 3 runs. The page says: “Free: 60 hours a month”" in seen["through"]
    assert "Putright\n6 of 9\n2\n1\n1 of 30" in seen["without-rows"] and "No reply of the model counts as missed." in seen["without-about"] and "21 of 24\nanswers of the recording ended the same way each time when the whole run was done 5 more times." in seen["elsewhere"]


def test_a_release_that_would_have_led_to_nobody_says_so():
    """The bot of LangChain had stopped nine months before 1.0.0. The page may not sound as if somebody had been left alone."""
    seen = evidence_page("langchain")
    assert seen["headline"] == "LangChain 1.0.0 broke 462 answers that a support bot had given 315 people."
    assert seen["under"] == "Putright would have written to nobody: every thread was closed and older than 30 days. The bot gave its last answer here on 24 January 2025."
    seen = evidence_page("llama-index")
    assert "Putright would have written about 62 of them, to 44 people" in seen["under"] and "The bot itself went back to 1 of the 175 threads." in seen["under"]
    assert "of 686 answers with every import in place, it broke 5 in that way, and 38 had failed before" in seen["still"] and "Nobody ran these answers again." in seen["still"]


def test_the_evidence_page_does_not_say_unmeasured_once_it_is_measured():
    """scripts/measure_lessons.py writes evidence/lessons... Then the sentence has to go."""
    assert ("is not measured" in (PAGES / "record.html").read_text(encoding="utf-8")) == (not list((ROOT / "evidence").glob("lessons*.json")))


def blocks():
    """What the connect page tells a developer to type, in its order."""
    return [html.unescape(re.sub(r"<[^>]+>", "", x)) for x in re.findall(r"(?s)<pre[^>]*><code>(.*?)</code></pre>", (PAGES / "connect.html").read_text(encoding="utf-8"))]


def test_the_code_on_the_connect_page_works(desk, asked, monkeypatch):  # noqa: F811
    """The three calls as they stand there, against the program itself. Only the question is another one, because the stand-ins know a service of their own."""
    report, collect = [b for b in blocks() if "putright." in b]
    sent, replaced = [], []
    with desk(on="2026.1.5") as client:
        monkeypatch.setattr(httpx, "Client", lambda **with_: client if with_["headers"] == {"x-bot-key": "k"} else None)
        report = re.sub(r'"question": ".*?"', '"question": "How many exports?"', re.sub(r'"answer": ".*?"', '"answer": "The Free plan allows 10 exports per day."', report))
        names = {"httpx": httpx, "KEY": "k", "last": 0, "send": lambda person, message: sent.append((person, message)), "replace": lambda *change: replaced.append(change)}
        exec(report, names)
        quiet(client)
        client.post("/api/release", json={"version": "2026.6.1"}).raise_for_status()
        waits = [r for r in quiet(client)["repairs"] if r["approval"] == "waiting"]
        exec(collect, names)
        assert not sent, "nothing leaves before a person has approved it"
        client.post(f"/api/approve/{waits[0]['id']}", json={}).raise_for_status()
        exec(collect, names)
        exec(collect, names)
        exec(collect, names | {"last": 0})
    assert [person for person, _ in sent] == ["user-42"] and "The Free plan allows 5 exports per day." in sent[0][1], "once, also if the bot has lost its place"
    assert replaced[0] == ("How many exports?", "The Free plan allows 10 exports per day.", "The Free plan allows 5 exports per day.")


def test_the_commands_on_the_connect_page_exist(monkeypatch):
    """Each is on one line, because a backslash at the end of a line does not work in every shell."""
    commands = [html.unescape(c) for c in re.findall(r"<code>(uv run putright [^<]+)</code>", (PAGES / "connect.html").read_text(encoding="utf-8"))]
    taken = []

    class Enough(Exception):
        pass

    def stop(self, *args, **more):
        taken.append(argparse.ArgumentParser.parse_known_args(self, *args, **more)[0])
        raise Enough

    for command in commands:
        assert "\n" not in command and "\\" not in command
        monkeypatch.setattr(sys, "argv", ["putright", *(w.strip('"') for w in re.findall(r'"[^"]*"|\S+', command)[3:])])
        monkeypatch.setattr(argparse.ArgumentParser, "parse_args", stop)
        with pytest.raises(Enough):
            cli.main()
    assert [t.command for t in taken] == ["new", "serve", "forget"] and taken[0].url == ["https://example.com/pricing", "https://example.com/limits"] and taken[1].look_every == 6


def test_what_the_connect_page_says_is_hidden_is_hidden():
    said = "Write to ann@example.com or call +1 415 555 0132. Card 4111 1111 1111 1111, IBAN DE89 3704 0044 0532 0130 00, order number 88421733, key sk-abcdefghijklmnopqrstuvwx1234567890."
    hidden = mask.hide(said)
    assert not any(value in hidden for value in ("ann@example.com", "555 0132", "4111", "DE89", "88421733", "sk-abc")) and "[email]" in hidden
    assert "Ann Smith" in mask.hide("Ann Smith, 4 Mill Lane, has asthma."), "names, streets and illnesses are not found, and the page says so"


def test_a_mistyped_address_is_struck_and_the_right_one_written_behind_it():
    def seen(path):
        return read("missing.html", {}, path=path)["address"]

    assert seen("/wach") == "/wach\n/watch" and seen("/Desk.html") == "/Desk.html\n/desk" and seen("/evidence") == "/evidence\n/record"
    assert seen("/pricing") == "/pricing" and seen("/%E0%A4%A") == "/%E0%A4%A", "nothing near it, and an address that cannot be read"
    assert len(seen("/" + "x" * 500)) == 61


def test_every_page_says_what_it_is():
    """A title and a description of its own for each, because that is what a search and a link preview show."""
    names = [p.name for p in PAGES.glob("*.html")]
    assert {"home.html", "watch.html", "ask.html", "record.html", "connect.html", "closed.html", "missing.html"} <= set(names)
    heads = {n: (PAGES / n).read_text(encoding="utf-8").split("</head>")[0] for n in names if n != "desk.html"}
    titles = [re.search("<title>(.+?)</title>", h)[1] for h in heads.values()]
    told = [re.search('<meta name="description" content="(.+?)">', h)[1] for h in heads.values()]
    assert len(set(titles)) == len(set(told)) == len(heads) and all("Putright" in t for t in titles) and all(40 < len(d) < 220 for d in told)


def test_the_file_for_machines_names_every_page_and_day():
    """llms.txt is what an AI agent reads instead of the pages."""
    said = (PAGES / "llms.txt").read_text(encoding="utf-8")
    assert re.findall(r"\]\((/\w*)\)", said) == ["/", "/watch", "/try", "/desk", "/record", "/connect"] and "three calls" in said
    days = {date.fromisoformat(f"{y}-{int(m):02}-{int(d):02}") for y, m, d in (v.split(".") for v in from_pages(ROOT / "data" / "pages" / "docker-hub").releases)}
    assert all(f"{d.day} {d:%B}" in said for d in days if d.year == 2025), "each day on which we hold Docker's pages"


def test_no_name_out_of_the_program_reaches_a_reader():
    """facts.py writes the kind of an error behind the reason. It helps whoever runs the program, and nobody who reads a page."""
    said = "plainly('The agent stopped before it had an answer the page supports (OutputRetriesExceeded).') + plainly('it is 5 GB (Docker Pro) and 2 GB (free)')"
    assert read("missing.html", {}, said)["value"] == "The agent stopped before it had an answer the page supports.It is 5 GB (Docker Pro) and 2 GB (free)."
