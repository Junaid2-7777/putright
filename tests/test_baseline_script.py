"""The same past answers three ways. What counts as found, missed and false is fixed here, before anybody has seen a real run."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measure_baseline as script  # noqa: E402

from putright.store import Store  # noqa: E402


def test_the_truth_follows_from_what_was_written_down_before():
    found = {c.id: c.truth for name in script.MADE_UP for c in script.made_up(name)}
    assert Counter(t for i, t in found.items() if i.startswith("docker-hub")) == {"broken": 8, "true": 7, "silent": 3, "either": 6}
    assert Counter(t for i, t in found.items() if i.startswith("cloudflare")) == {"broken": 5, "true": 8, "silent": 5, "either": 2}
    assert found["cloudflare-workers/visitor-13"] == "true"  # wrong on the first page and right on the second


def test_the_draw_of_public_answers_is_the_same_each_time_and_half_of_it_is_outdated(tmp_path):
    for folder in script.PUBLIC:
        (tmp_path / folder).mkdir()
        rows = [{"url": f"u{n}", "person": f"p{n}", "question": f"{folder} q{n}", "answer": f"a{n}", "date": "2025-01-01"} for n in range(40)]
        want = [{"url": f"u{n}", "verdict": "", "today": "contradicts" if n % 2 else "agrees", "sure": "borderline" if n < 4 else "yes"} for n in range(40)]
        for name, some in (("answers.csv", rows), ("expected.csv", want)):
            with (tmp_path / folder / name).open("w", encoding="utf-8", newline="") as file:
                table = csv.DictWriter(file, some[0])
                table.writeheader()
                table.writerows(some)
    drawn = script.public(tmp_path)
    assert drawn == script.public(tmp_path) and Counter(c.truth for c in drawn) == {"broken": 20, "true": 20}
    assert not {c.person for c in drawn} & {"p0", "p1", "p2", "p3"}  # a verdict that is not sure is no truth
    assert all("http" not in c.id and c.person not in c.id for c in drawn)  # the id goes into evidence/, and a verdict should not point at a person


def old(i: str, truth: str) -> script.Old:
    return script.Old(i, "docker-hub", i, "q", "a", "2025-01-01", truth)


def test_what_is_counted():
    some = [old("a", "broken"), old("b", "broken"), old("c", "broken"), old("d", "true"), old("e", "true"), old("f", "silent"), old("g", "either")]
    end = lambda what, **more: {"end": what, "answer": ""} | more  # noqa: E731
    ends = {"a": end("corrected", judged={"gate": True, "second_model": True, "future_agi": None}), "b": end("taken back"), "c": end("left alone"), "d": end("corrected", judged={"gate": False, "second_model": None}), "e": end("a person"),
            "f": end("left alone"), "g": end("corrected", judged={"gate": True, "second_model": False})}  # fmt: skip
    found = script.counted(some, ends)
    assert found["outdated"] == {"answers": 3, "found": 2, "to_a_person": 0, "missed": 1, "no_reply": 0}
    assert (found["right"]["false_alarms"], found["right"]["to_a_person"]) == (1, 1) and found["silent"]["left_alone"] == 1
    assert found["letters"] == {"sent": 3, "flagged": {"gate": 2, "second_model": 1, "future_agi": 0}, "by_two": 1}


def test_what_the_ledger_says_in_the_words_of_the_table():
    fix = lambda status, **proof: {"status": status, "proof": json.dumps(proof)}  # noqa: E731
    answer = lambda status, unchecked=(): {"status": status, "check_data": json.dumps({"unchecked": list(unchecked)})}  # noqa: E731
    assert script.ended(answer("fine"), None) == "left alone" and script.ended(answer("fine", ["5 GB"]), None) == "a person"  # the desk names an amount nobody could check
    assert script.ended(answer("unknown"), None) == "a person" and script.ended(answer("unchecked"), None) == "no reply" and script.ended(answer("broken"), None) == "no reply"
    assert script.ended(answer("broken"), fix("repaired")) == "corrected" and script.ended(answer("broken"), fix("repaired", still_true=True)) == "left alone"
    assert script.ended(answer("broken"), fix("needs a person")) == "a person" and script.ended(answer("broken"), fix("taken back")) == "taken back"


def test_each_run_has_requests_of_its_own():
    """Without it, a second run would count the requests of both."""
    def span(i, name, parent, session=None, tokens=0):
        said = {"session.id": session} if session else {"gen_ai.request.model": "m", "gen_ai.usage.input_tokens": tokens, "gen_ai.usage.output_tokens": 1}
        return {"name": name, "context": {"span_id": i}, "parent_id": parent, "start_time": "2026-12-25T00:00:00Z", "end_time": "2026-12-25T00:00:02Z", "attributes": said}

    traces = [span("1", "ask one plain model", None, "plain-0-x"), span("2", "ChatCompletion", "1", tokens=10), span("3", "ask one plain model", None, "plain-1-x"), span("4", "ChatCompletion", "3", tokens=30),
              span("5", "judge a letter", None, "judge-x"), span("6", "ChatCompletion", "5", tokens=999)]  # fmt: skip
    assert script.spent(traces, {"plain-1-x"})["all_tokens"] == 31 and script.spent(traces, {"plain-0-x"})["requests"] == 1  # what the judges used is no cost of either way


def test_the_reader_does_not_learn_which_way_wrote_a_letter(tmp_path):
    todo = [old("a", "broken"), old("b", "broken")]
    run = {way: {"ends": {"a": {"end": "corrected", "answer": f"new {n}"}, "b": {"end": "left alone", "answer": ""}}} for n, way in enumerate((script.PLAIN, script.OURS))}
    file = script.for_a_reader(todo, [run], tmp_path, tmp_path)
    letters = json.loads(file.read_text(encoding="utf-8"))
    assert len(letters) == 2 and not any(way in file.read_text(encoding="utf-8") for way in (script.PLAIN, script.OURS))
    next(x for x in letters if x["new_answer"] == "new 0")["untrue"] = True
    next(x for x in letters if x["new_answer"] == "new 1")["untrue"] = False
    file.write_text(json.dumps(letters), encoding="utf-8")
    found = script.read_by(file)
    assert found["letters"][script.PLAIN] == {"letters": 1, "untrue": 1, "not_read": 0} and found["letters"][script.OURS]["untrue"] == 0
    assert found["untrue"] == [{"way": script.PLAIN, "run": 1, "case": "a"}]


def test_without_the_texts_only_the_public_part_is_left_out(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["measure_baseline.py", "public"])
    import asyncio

    with pytest.raises(SystemExit, match="Nothing is left"):
        asyncio.run(script.main())
    assert "have no licence to be copied" in capsys.readouterr().out


def test_two_runs_give_one_person_two_numbers(tmp_path):
    """The number of an answer comes from the person's name, among other things. So the name holds the run."""
    import asyncio

    async def nobody(*_, **__):
        return {}, []

    names = []
    for run in (0, 1):
        script_reading, script.first_reading = script.first_reading, nobody
        try:
            asyncio.run(script.putright("docker-hub", script.made_up("docker-hub")[:1], run, tmp_path, tmp_path))
        finally:
            script.first_reading = script_reading
        names.append(Store(tmp_path / f"run-{run + 1}-docker-hub.db").one("select person from answers")["person"])
    assert names == ["visitor-01, run 1", "visitor-01, run 2"]
