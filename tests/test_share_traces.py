"""Traces are published without the texts in them. The words of customers and of public threads stand in the fields that the tracer calls input and output."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import share_traces  # noqa: E402

from putright.libraries import from_pages  # noqa: E402

FIELDS = {"n", "parent", "name", "kind", "start", "end", "status", "error", "model", "input_tokens", "output_tokens", "of_which_thinking"}


def step(span: str, name: str, parent: str | None, second: int, status: dict, **attributes) -> dict:
    return {"name": name, "context": {"trace_id": "0xaa", "span_id": span}, "parent_id": parent, "start_time": f"2026-12-23T01:00:{second:02}.000000Z", "end_time": f"2026-12-23T01:00:{second + 5:02}.000000Z", "status": status, "attributes": attributes}


STEPS = [
    step("3", "ChatCompletion", "2", 2, {"status_code": "OK"}, **{"gen_ai.span.kind": "LLM", "gen_ai.request.model": "a-model", "gen_ai.usage.output_tokens": 90, "gen_ai.usage.output_tokens.reasoning": 40, "gen_ai.input.messages": "SECRET WORDS"}),
    step("2", "mark the repair", "1", 1, {"status_code": "ERROR", "description": "SECRET WORDS could not be read"}, **{"gen_ai.span.kind": "EVALUATOR", "input.value": "SECRET WORDS"}),
    step("1", "put right one answer", None, 1, {"status_code": "OK"}, **{"gen_ai.span.kind": "AGENT", "output.value": "SECRET WORDS", "session.id": "SECRET WORDS", "eval.reason": "SECRET WORDS"}),
]  # fmt: skip


def test_no_text_leaves_with_a_trace(tmp_path):
    for name in ("one", "two"):  # the same steps in two files count once
        (tmp_path / name).write_text("\n".join(json.dumps(s) for s in STEPS), encoding="utf-8")
    found = share_traces.without_texts(list(share_traces.spans([tmp_path / "one", tmp_path / "two"])))
    assert "SECRET" not in json.dumps(found) and found["trace_id"] == "aa"
    assert [(s["n"], s["parent"], s["name"], s["status"]) for s in found["spans"]] == [(1, None, "put right one answer", "OK"), (2, 1, "mark the repair", "ERROR"), (3, 2, "ChatCompletion", "OK")]
    assert found["spans"][2]["of_which_thinking"] == 40 and all(set(s) <= FIELDS for s in found["spans"])


def test_it_counts_how_a_step_ended_and_how_long_the_model_thought():
    assert share_traces.ends(STEPS, "mark the repair") == [{"trace_id": "aa", "start": "2026-12-23T01:00:01.000000Z", "seconds": 5, "ok": False, "thinking": [40]}]


def test_the_published_traces_hold_no_text_and_say_what_the_texts_quote():
    kept = json.loads((ROOT / "evidence" / "traces-no-opinion.json").read_text(encoding="utf-8"))
    before, after = kept["the_repair_before"]["trace"], kept["after_the_change"]
    marks = lambda trace: [s["status"] for s in trace["spans"] if s["name"] == "mark the repair"]  # noqa: E731
    assert [marks(t) for t in kept["traces"]] == [["ERROR"]] * 3 and marks(before) == ["OK"] and all(set(marks(t)) == {"OK"} for t in after["traces"]) and len(after["traces"]) == 3
    assert all(set(s) <= FIELDS for t in (*kept["traces"], before, *after["traces"]) for s in t["spans"])
    every = after["every_time"]
    assert (every["steps"], every["with_an_opinion"], every["most_tokens_of_thinking"]) == (len(every["each"]), 78, max(tokens for _, _, tokens in every["each"])) == (78, 78, 887)
    assert "78 of 78" in (ROOT / "docs" / "details.md").read_text(encoding="utf-8")


def test_the_run_that_future_agi_stopped_is_told_as_its_trace_has_it():
    kept = json.loads((ROOT / "evidence" / "trace-future-agi-objected.json").read_text(encoding="utf-8"))
    run, steps, drafts = kept["run"], kept["trace"]["spans"], kept["run"]["drafts"]
    names = [s["name"] for s in steps]
    assert all(set(s) <= FIELDS for s in steps) and (names.count("search"), names.count("read"), names.count("plan")) == (run["searches"], run["reads"], 1) == (2, 4, 1)
    assert [s["status"] for s in steps if s["name"] == "fact gate"] == ["ERROR" if d["plain_code"] == "refused" else "OK" for d in drafts] == ["ERROR", "OK", "OK"]
    assert names.count("check the answer against the page") == names.count("eval.groundedness") == sum("groundedness" in d for d in drafts) == 2
    assert [(d.get("second_model"), d.get("groundedness")) for d in drafts] == [(None, None), ("passed", "refused"), ("passed", "passed")]
    page = [s.text for s in from_pages(ROOT / "data" / "pages" / run["service"]).lab(run["page_of"].replace("-0", "-").replace("-", ".")).statements()]
    assert all(line in page for line in run["the_page_says"]), "the lines that show who was right stand on the page"
    assert "key-value" in drafts[1]["answer"] and "key-value" not in drafts[2]["answer"]


def test_the_refusals_about_real_answers_are_counted_and_hold_no_words():
    found = json.loads((ROOT / "evidence" / "trace-future-agi-objected.json").read_text(encoding="utf-8"))["first_runs_on_real_answers"]
    each = found["each"]
    assert all(set(e) == {"trace_id", "service", "verdict", "why", "another_try", "end"} and re.fullmatch("[0-9a-f]{32}", e["trace_id"]) and e["service"] in found["answers"] and e["verdict"] in ("right", "too strict") for e in each)
    assert (found["refused"], found["refused_rightly"], found["too_strict"]) == (len(each), sum(e["verdict"] == "right" for e in each), sum(e["verdict"] == "too strict" for e in each)) and found["verdicts"] == found["passed"] + found["refused"]
    assert found["answers_with_a_refused_draft"] == len({e["trace_id"] for e in each})
    assert len({(e["verdict"], e["why"]) for e in each}) == len({e["why"] for e in each}) == 6, "a few reasons in our own words, and none from a thread"
    ended = {e["trace_id"]: e["end"] for e in each}
    left = {t for t, end in ended.items() if end == "left to a person"}
    assert found["of_them_left_to_a_person"] == len(left) and set(ended.values()) == {"left to a person", "a later draft passed"}
    count = lambda reason: sum(reason in e["why"] for e in each)  # noqa: E731
    in_words = ["none", "one", "two", "three", "four", "five", "six"]
    about = (ROOT / "docs" / "benchmarks.md").read_text(encoding="utf-8").split("**What Future AGI's check added.**")[1].split("[`trace-future-agi-objected.json`]")[0]
    for said in (
        f"judged {found['verdicts']} drafts and refused {len(each)}, {sum(e['service'] == 'railway' for e in each)} about Railway and {sum(e['service'] == 'dify' for e in each)} about Dify",
        f"{in_words[count('no stored page')]} of these drafts spoke of a change that no stored page bears out",
        f"{in_words[count('an older page')].capitalize()} objected to a true sentence about an older page",
        f"{in_words[count('wants more')].capitalize()} wanted more than the draft had set out to say, and {in_words[count('misreads')]} misread it",
        f"The {len(each)} drafts belong to {len(ended)} answers. For {len(ended) - len(left)} of these a later draft passed. The other {len(left)} were left to a person, {len(left & {e['trace_id'] for e in each if e['verdict'] == 'too strict'})} of them without need",
        f"At {sum(not e['another_try'] for e in each)} of the {len(each)} the agent had no try left",
        f"Another {found['no_verdict']} drafts, all for Dify",
    ):
        assert said in about, said
    told = re.sub(r"\]\([^)]*\)|\[", "", (ROOT / "README.md").read_text(encoding="utf-8"))
    assert "the agent gets the reason and one more try. If it has had that try already, a person decides." in told, "it is not true of every refusal that the agent gets one more try"
    assert f"first runs over {sum(found['answers'].values())} real answers it refused {found['refused']} drafts that both had passed, {found['refused_rightly']} of them rightly" in told
