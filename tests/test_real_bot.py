"""The test on real support bots: what the repository holds about their answers, how the texts are fetched, and how an end is compared with what was written down beforehand."""
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_real_bot  # noqa: E402
import measure_real_bot  # noqa: E402
import measuring  # noqa: E402
import railway_bot  # noqa: E402
import real_bot  # noqa: E402
from measure_real_bot import ALARM, MISSED, NO_REPLY, NOT_COUNTED, OPEN, OTHER, RIGHT, SILENT  # noqa: E402

HELD = [s for s in real_bot.SERVICES if (real_bot.held(s) / "expected.json").exists()]
FETCHED = [s for s in HELD if (real_bot.kept(s) / "answers.json").exists() and real_bot.pages(s).exists()]


# What was written down before the first run


@pytest.mark.parametrize("service", HELD)
def test_each_row_has_all_that_is_needed_and_only_short_quotes(service):
    said = real_bot.expected(service)
    rows = said["rows"]
    assert len({r["number"] for r in rows}) == len(rows) >= 40
    assert {r["today"] for r in rows} <= {"still true", "outdated", "not on the page", "unclear"} and set(said["rule"]) >= {RIGHT, MISSED, ALARM, OTHER, OPEN, SILENT, NOT_COUNTED}
    for r in rows:
        assert re.fullmatch(r"\d{4}-\d\d-\d\d", r["date"]) and re.fullmatch(r"[0-9a-f]{16}", r["fingerprint"]) and r["url"].startswith("https://"), r["number"]
        assert all(len(r[k].split()) <= real_bot.MOST_WORDS for k in ("quote", "line_then", "line_today") if r.get(k)), r["number"]
        assert (r["today"] == "outdated") == bool(r.get("new")) and isinstance(r["sure"], bool) and (r["sure"] or r.get("why") or r["changed"]["why"]), r["number"]
        assert r["picked"] in said["how_they_were_picked"], r["number"]


@pytest.mark.parametrize(("service", "counts", "same"), [("railway", {"still true": 26, "outdated": 19, "unclear": 4}, 46), ("dify", {"still true": 49, "outdated": 18, "not on the page": 5, "unclear": 8}, 74)])
def test_the_file_says_who_judged_and_what_two_readers_saw_differently(service, counts, same):
    said = real_bot.expected(service)
    rows, checked = {r["number"]: r for r in said["rows"]}, said["checked"]
    assert Counter(r["today"] for r in rows.values()) == counts
    assert (checked["judged_the_same_by_both"], checked["of"], len(checked["differed"])) == (same, len(rows), len(rows) - same)
    assert "AI agents" in checked["how"] and "No person has checked" in checked["how"]
    read_again = {*checked["differed"], *checked["one_was_not_sure"]}
    assert all(rows[n]["today"] == "unclear" for n in read_again if not rows[n]["sure"]) and not [n for n, r in rows.items() if not r["sure"] and n not in read_again]


@pytest.mark.parametrize("service", HELD)
def test_a_changed_row_says_what_stood_there_before_and_why(service):
    changed = [r for r in real_bot.expected(service)["rows"] if "changed" in r]
    assert changed and all(r["changed"]["why"] and r["changed"]["before"] and all(r.get(k) != was for k, was in r["changed"]["before"].items()) for r in changed)
    assert all(r["changed"].get("line_today") or r["changed"].get("line_gone") for r in changed if "today" in r["changed"]["before"])  # the outcome changes only with a line of the page


def test_a_line_that_is_said_to_be_on_the_page_or_gone_is_looked_up():
    rows = real_bot.expected("dify")["rows"]
    assert measure_real_bot.not_on_its_page("dify", rows) == []  # these pages come with the code
    row = {"number": "x", "date": "2026-08-10"}
    assert "is not on" in measure_real_bot.not_on_its_page("dify", [row | {"changed": {"line_today": "`REDIS_KEEPALIVE` | `false`"}}])[0]
    assert "is still on" in measure_real_bot.not_on_its_page("dify", [row | {"changed": {"line_gone": "`REDIS_KEEPALIVE` | `true`"}}])[0]


def test_the_answers_that_were_searched_for_after_the_change_stand_apart():
    rows = real_bot.expected("railway")["rows"]
    later = [r for r in rows if r["picked"] == "after the change was known"]
    assert (len(rows), len(later), sum(r["today"] == "outdated" for r in rows)) == (49, 18, 19)
    assert all(r["today"] == "outdated" for r in later) and sum(r["case"] == "free credit" for r in later) == 16


def test_every_copy_of_a_page_is_named_with_its_moment():
    plan = json.loads((real_bot.held("railway") / "pages.json").read_text(encoding="utf-8"))
    assert measure_real_bot.BEGIN["railway"] in plan["versions"] and list(plan["versions"]) == sorted(plan["versions"])
    used = {copy for some in plan["versions"].values() for copy in some.values()}
    assert used == set(plan["copies"]) and all(re.fullmatch(r"\d{14}|live", c["copy"]) for c in plan["copies"].values())
    assert all(plan["copies"][copy]["copy"][:8] <= day.replace("-", "") for day, some in plan["versions"].items() for copy in some.values() if plan["copies"][copy]["copy"] != "live")


@pytest.mark.skipif(not FETCHED, reason="the texts are fetched by scripts/fetch_real_bot.py")
@pytest.mark.parametrize("service", FETCHED)
def test_the_quotes_stand_in_the_answers_and_the_lines_on_the_pages(service):
    rows = real_bot.expected(service)["rows"]
    texts = {t["number"]: t["answer"] for t in json.loads((real_bot.kept(service) / "answers.json").read_text(encoding="utf-8"))}
    assert [r["number"] for r in rows if r["quote"] not in texts[r["number"]] or real_bot.fingerprint(texts[r["number"]]) != r["fingerprint"]] == []
    assert measure_real_bot.not_on_its_page(service, rows) == []


# Fetching


def test_a_comment_is_read_as_a_person_reads_it():
    body = 'Hi @some-one, the limit is 5 GB <sup>[[1]](https://a.example/x)</sup>. See [the page](https://a.example).<!-- a note for other programs -->\r\n\r\n---\n\n<sup>Help Dosu learn</sup>'
    assert real_bot.as_read(body) == "Hi, the limit is 5 GB. See the page."


def test_a_string_of_a_script_is_read_with_all_its_signs():
    assert railway_bot.plain(r'"it\'s \x3Cb> and \n \"so\""') == 'it\'s <b> and \n "so"'


THREAD = (
    '<script>$R[1]={thread:$R[2]={id:"t",subject:"How much?",createdAt:"2026-03-01T10:00:00Z",status:"SOLVED",content:$R[3]={markdown:"What does it cost?"},author:$R[4]={id:"a",isBot:!1}},'
    'comments:[$R[5]={content:$R[6]={markdown:"It costs $7."},createdBy:$R[7]={id:"b",isBot:!0},createdAt:"2026-03-02T10:00:00Z"}]}</script>'
)


def test_only_the_comments_of_the_bot_are_answers(monkeypatch):
    monkeypatch.setattr(railway_bot, "get", lambda address: THREAD)
    assert railway_bot.answers("https://a.example/t") == [{"url": "https://a.example/t", "date": "2026-03-02", "open": False, "question": "How much?\n\nWhat does it cost?", "answer": "It costs $7."}]


def test_an_answer_that_is_gone_or_edited_is_named():
    a = {"url": "u", "date": "2026-03-02", "open": True, "question": "q", "answer": "seven"}
    row = {"number": "x-1", "url": "u", "date": "2026-03-02", "fingerprint": real_bot.fingerprint("seven")}
    out, gone, edited = fetch_real_bot.matched([row, row | {"number": "x-2", "fingerprint": "0"}, row | {"number": "x-3", "url": "v"}], [a | {"answer": "six"}, a])
    assert (out[0]["answer"], gone, edited) == ("seven", ["x-3"], ["x-2"])


def test_a_page_has_the_same_fingerprint_when_only_its_menu_is_new():
    page = "<nav>{}</nav><h1>Limits</h1><p>5 &amp; 6</p><script>var x</script>"
    assert railway_bot.words(page.format("one")) == railway_bot.words(page.format("one two")) == "Limits 5 & 6"


# The comparison


def end_of(status="corrected", approval="waiting", repaired="repaired", proof=None, unchecked=(), at="2", last="2", reason="", steps=()):
    repair = {"status": repaired, "approval": approval, "after_release": at, "proof": json.dumps(proof or {}), "reason": reason, "steps": json.dumps(list(steps))}
    return measure_real_bot.became({"status": status, "check_data": json.dumps({"unchecked": list(unchecked)})}, [repair] if repaired else [], last)


def test_an_end_is_what_stands_on_the_newest_page():
    assert end_of("fine", repaired="") == "left alone" and end_of("fine", repaired="", unchecked=["$5"]) == "partly checked"
    assert end_of() == "corrected" and end_of(repaired="taken back") == "taken back" and end_of(repaired="needs a person") == "for a person"
    assert end_of("broken", at="1") == "no reply" and end_of("broken", approval="overtaken") == "no reply" and end_of("unknown") == "not settled"
    assert end_of(approval="approved", proof={"still_true": True}) == "confirmed" and end_of(proof={"same_for_them": True}) == "same for them"


OLD, TRUE = {"today": "outdated", "old": "$1 of usage", "new": ["$5"]}, {"today": "still true"}


def results(row, *ends, **more):
    return [measure_real_bot.result(row, {"end": end, "new_answer": "It is $5 now."} | more) for end in ends]


def test_right_missed_false_alarm_and_open():
    assert results(OLD, "corrected", "taken back", "left alone", "confirmed", "same for them") == [RIGHT, RIGHT, MISSED, MISSED, MISSED]
    assert results(TRUE, "corrected", "taken back", "left alone", "same for them", "partly checked") == [ALARM, ALARM, RIGHT, RIGHT, OPEN]
    assert results({"today": "unclear"}, "corrected") == results({"today": "not on the page"}, "taken back") == [NOT_COUNTED]


def test_an_outdated_answer_that_only_goes_to_a_person_is_not_put_right():
    assert results(OLD, "for a person", "not settled", NO_REPLY) == [OPEN, OPEN, SILENT] and results(TRUE, "for a person", "not settled", NO_REPLY) == [OPEN, OPEN, SILENT]


def test_a_correction_to_another_value_is_not_put_right():
    assert results(OLD, "corrected", new_answer="It is $1, and there are 3 projects.") == [OTHER]
    assert results(OLD | {"new": ["360", "4 | four"]}, "corrected", new_answer="It is 360 seconds.") == [OTHER]


def test_an_outdated_value_that_nobody_is_shown_is_missed():
    assert results(OLD, "partly checked", unchecked=["3 projects"]) == [MISSED] and results(OLD, "partly checked", unchecked=["3 projects", "1 of credit"]) == [OPEN]


def test_a_needless_letter_counts_wherever_it_was_on_the_way():
    assert results(TRUE, "left alone", "confirmed", "for a person", "not settled", told=True) == [ALARM] * 4


def test_a_letter_on_the_way_is_remembered(tmp_path):
    """Nobody approves in a run, so a later version takes the letter back. In life it would have gone out."""
    db = sqlite3.connect(tmp_path / "ledger.db")
    db.executescript("create table answers(id, person, status, check_data); create table results(id, answer, release, verdict);"
                     "create table repairs(id, answer, after_release, status, approval, action, proof, steps, reason, message)")  # fmt: skip
    db.executemany("insert into answers values(?,?,?,?)", [("a", "x-1", "fine", "{}"), ("b", "x-2", "fine", "{}")])
    db.execute("insert into repairs values(1,'a','1','repaired','overtaken','tell','{}','[]','The page changed.','Hello. It is $7.')")
    db.commit()
    db.close()
    found = measure_real_bot.ends(tmp_path / "ledger.db", "2")
    assert (found["x-1"]["end"], found["x-1"]["told"], found["x-1"]["message"]) == ("left alone", True, "Hello. It is $7.") and "told" not in found["x-2"]
    assert "It is $7" in measure_real_bot.letters(found) and "x-2" not in measure_real_bot.letters(found)


def test_new_and_old_values_are_found_in_the_words_of_an_answer():
    names, still = measure_real_bot.names_the_new_value, measure_real_bot.names_the_old_value
    assert names("It includes **$5** of usage.", ["$5"]) and not names("It includes $50 of usage, or $5.50.", ["$5"]) and names("After 5 to 10 minutes it sleeps.", ["5 minutes | 5 to 10 minutes"])
    assert names("The limit is 3,600 seconds.", ["3600 | one hour"]) and names("One hour.", ["3600 | one hour"]) and not names("13,600 or 3,600,000", ["3600"])
    sleeping = {"old": "10 minutes without traffic", "new": ["5 minutes | 5 to 10 minutes"]}
    assert not still("It sleeps after 5 to 10 minutes.", sleeping) and still("It sleeps after 5 minutes, and not after 10 minutes.", sleeping)


def test_each_group_is_counted_by_itself():
    row = {"date": "2026-03-02", "today": "outdated", "old": "$1", "new": ["$5"], "sure": True}
    rows = [row | {"number": "a", "picked": "before"}, row | {"number": "b", "picked": "after"}]
    got = {"own_day": "fine", "tests": [], "repairs": [], "told": True, "reason": "", "message": "Hello. It is $5."}
    found = measure_real_bot.summed(rows, {"seconds": {}, "requests": {}, "ends": {"a": got | {"end": "corrected", "new_answer": "It is $5."}, "b": {"end": "left alone", "own_day": "fine", "tests": [], "repairs": []}}})
    assert (found["counts"]["picked: before"]["outdated"][RIGHT], found["counts"]["picked: after"]["outdated"][MISSED], found["counts"]["all"]["of_them_with_the_new_value"]) == (1, 1, 1)
    assert (found["counts"]["all"]["would_be_told"], found["counts"]["all"]["told_for_nothing"], found["counts"]["all"]["of_them_that_still_name_the_old_one"]) == (1, 0, 0)
    assert "message" not in found["answers"][0]


def test_the_whole_letters_are_kept_for_a_reader():
    got = {"end": "corrected", "told": True, "reason": "The page changed.", "message": "Hello. It is $5."}
    text = measure_real_bot.letters({"a": got, "b": got | {"told": False, "message": "Not for anybody."}, "c": {"end": "left alone"}})
    assert text == "===== a, corrected. Why: The page changed.\n\nHello. It is $5.\n"


# Before the first request


def test_the_real_answers_wait_for_committed_code(monkeypatch):
    monkeypatch.setattr(measuring, "changed_code", lambda: ["src/putright/facts.py"])
    with pytest.raises(SystemExit, match="committed code only"):
        measure_real_bot.ready("railway")


def test_it_says_how_to_get_the_texts(monkeypatch, tmp_path):
    monkeypatch.setattr(measuring, "changed_code", list)
    monkeypatch.setattr(real_bot, "kept", lambda service: tmp_path / service)
    with pytest.raises(SystemExit, match="fetch_real_bot.py railway"):
        measure_real_bot.ready("railway")


def test_a_rehearsal_never_uses_a_real_answer():
    for service in real_bot.SERVICES:
        rows, texts = measure_real_bot.rehearsal(service)
        assert all(r["number"].startswith("made-up-") and r["picked"] == "made up" for r in rows) and [t["number"] for t in texts] == [r["number"] for r in rows]


def test_a_run_that_was_only_begun_counts_as_a_run(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    home = tmp_path / "runs" / "new"
    assert measure_real_bot.begun_before("railway", home)["first_run"]
    (tmp_path / "runs/old/run-1").mkdir(parents=True)
    (tmp_path / "runs/old/run-1/ledger.db").write_bytes(b"")
    assert measure_real_bot.begun_before("railway", home) == {"first_run": False, "earlier_results": [], "runs_begun_with_other_code": ["old"]}
