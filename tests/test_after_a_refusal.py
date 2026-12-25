"""What became of an answer after the gate had refused a draft of it. The counts stand in docs/benchmarks.md, section 4."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import after_a_refusal  # noqa: E402


def test_the_first_answers_on_cloudflare_are_counted_again():
    assert after_a_refusal.first_answers("cloudflare-workers", "pages-cloudflare-workers-first") == {
        "first_answers": 16, "after_a_refusal": 7, "refused_drafts": 12, "right": 5, "right_figure_in_another_form": ["bundled-price", "extra-requests"]}  # fmt: skip


def test_the_count_over_all_kept_runs_is_what_the_benchmarks_say():
    found = after_a_refusal.kept_runs()
    assert (found["answers"], found["questions"], found["judged"]["right"], found["a_false_statement_was_named_and_then_mended"]) == (123, 33, 112, 8)
    assert (found["judged"]["a later limit as if it held already"], found["judged"]["the page does not settle it"], found["judged"]["it denies a charge that the page allows"], found["judged"]["the figure without its currency"]) == (7, 2, 1, 1)
    said = (ROOT / "docs" / "benchmarks.md").read_text(encoding="utf-8")
    assert "123 answers, to 33 questions, passed after a refusal" in said and "| Right | 112 |" in said and "In the 10 that say too much" in said
    assert "Of 123 answers in our own runs that passed after a refusal, 10 said" in (ROOT / "docs" / "details.md").read_text(encoding="utf-8")


def test_each_answer_with_a_fault_stands_beside_its_refused_drafts():
    """So that a reader can see what the gate had said, and whether it was about the fault."""
    rows = json.loads((ROOT / "evidence" / "after-a-refusal.json").read_text(encoding="utf-8"))["answers"]
    assert all(x["refused"] and all(d["draft"] and d["why"] for d in x["refused"]) for x in rows if x["judged"] != "right" or "mended" in x)
    late = [x for x in rows if x["judged"] == "a later limit as if it held already"]
    assert all(x["pages"] == "2025.1.21" and "March 1" not in x["answer"] and not any("March 1" in d["why"] for d in x["refused"]) for x in late)
    assert all("March 1" in x["answer"] or "April 1" in x["answer"] for x in rows if "mended" in x)


def step(name: str, second: int, ok: bool = True, **attributes) -> dict:
    return {"name": name, "context": {"trace_id": "a", "span_id": str(second)}, "parent_id": None, "start_time": f"2026-12-23T01:00:{second:02}.0Z", "end_time": "", "status": {"status_code": "OK" if ok else "ERROR"}, "attributes": {k.replace("_", "."): v for k, v in attributes.items()}}


def test_refused_drafts_are_found_in_a_trace_and_a_run_without_one_is_not_listed(tmp_path):
    draft = lambda text: json.dumps({"answer": text, "because": [1], "still_true": False, "changed": ""})  # noqa: E731
    asked = "Service: A. Pages as they stood on 2025.1.21.\n\n<question>\nHow many?\n</question>"
    steps = [step("page agent", 1, input_value=asked), step("fact gate", 2, False, input_value=draft("Fifty.")[:40], output_value="not on the page"), step("fact gate", 3, input_value=draft("Forty."), output_value="fine")]
    kept = tmp_path / "traces.jsonl"
    kept.write_text("\n".join(map(json.dumps, steps)), encoding="utf-8")
    assert after_a_refusal.from_traces([kept]) == [{"when": "2026-12-23T01:00Z", "question": "How many?", "pages": "2025.1.21", "corrects_an_old_answer": False, "refused": [{"draft": "Fifty.", "why": "not on the page"}], "answer": "Forty."}]
    kept.write_text("\n".join(json.dumps(s) for s in steps if s["status"]["status_code"] == "OK"), encoding="utf-8")
    assert after_a_refusal.from_traces([kept]) == []


def test_the_gate_of_today_takes_no_price_for_a_command():
    """The two that ended in an odd form. What else the gate says to these drafts is no matter here."""
    from putright import facts
    from putright.libraries import LIBRARIES, from_pages

    pages = from_pages(LIBRARIES["docker-hub"].pages.parent / "cloudflare-workers").lab("2024.3.1")
    for line, price in (("Workers: Standard. Requests: 10 million included", "$0.30"), ("Deprecated usage models: Bundled. Requests: 10 million included", "$0.50")):
        n = next(n for n, s in enumerate(pages.statements()) if line in str(s))
        out = facts.Stated(answer=f"Each additional million requests costs {price}.", because=[n], still_true=False, changed="")
        assert not any("command" in why for why in facts.objections(facts.Asked("What does each additional million requests cost?", pages), out)[0])


def test_the_gate_of_today_names_the_later_day_in_each_of_the_seven():
    from putright.fact_gate import too_early
    from putright.libraries import LIBRARIES

    pages = LIBRARIES["docker-hub"].lab("2025.1.21")
    rows = json.loads((ROOT / "evidence" / "after-a-refusal.json").read_text(encoding="utf-8"))["answers"]
    late = [x for x in rows if x["judged"] == "a later limit as if it held already"]
    assert len(late) == 7 and all("March 1, 2025" in " ".join(too_early(x["answer"], list(pages.statements()), pages.day, x["question"], pages.names)) for x in late)
