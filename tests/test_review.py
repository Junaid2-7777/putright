"""The second model's closed questions. A stand-in plays the model, so these tests show what is asked and how the replies are weighed, not how good a real model is."""
import asyncio
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from putright import review as second
from putright.review import ASKED, BLOCKS, Need, stands_in

OLD = "Use this.\n```python\nfrom lib import Chain\nfor part in Chain(k=5).stream(question):\n    print(part)\n```"
ANSWER = {"message": "Chain moved.\n\n```python\nfrom lib.core import Chain\nresult = Chain(k=2).invoke(question)\nprint(result, 30)\n```", "code": "from lib.core import Chain\nresult = Chain(k=2).invoke(question)\nprint(result, 30)",
          "printed": "ten days 30", "less": ["streaming"], "changed": ["`k` was 5 and is now 2"], "not_run": []}


def marked(monkeypatch, met_by="print(result, 30)", verdict="send", **yes):
    """One review in which the model answers yes to the questions in `yes`, each with the quote given there. Returns the review and the prompt it saw."""
    seen = []

    def reply(messages, info):
        seen.append(str(messages[0].parts))
        found = {name: {"quote": yes.get(name, ""), "why": f"Fault: {name}." if name in yes else "", "yes": name in yes} for name in ASKED}
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"points": [{"point": "It answers", "quote": met_by, "seen": "It prints it.", "met": True}], **found, "verdict": verdict})])

    monkeypatch.setattr(second, "model", lambda name: FunctionModel(reply))
    got = asyncio.run(second.review("How long? I run Chain(k=2, timeout=9).", OLD, ANSWER, Need(wants="x", must=["It answers"]), ["lib:Chain"]))
    return got, seen[0]


def test_a_clean_answer_is_a_yes_and_the_model_sees_both_pieces_of_code(monkeypatch):
    got, prompt = marked(monkeypatch)
    assert got.does_the_job == "yes" and got.problems == []
    for part in ("- for part in Chain(k=5).stream(question):", "+ result = Chain(k=2).invoke(question)", "The old code had streaming, and the new code does not.", "Changed: `k` was 5 and is now 2", "lib:Chain", "already has k=2"):
        assert part in prompt


@pytest.mark.parametrize("name", list(ASKED))
def test_one_yes_with_its_line_is_never_a_clean_pass(monkeypatch, name):
    got, _ = marked(monkeypatch, **{name: "print(result, 30)"})
    assert got.does_the_job == ("no" if name in BLOCKS else "partly"), "the model said `send`, and the marks decide"
    kept = got.dict()
    assert f'Fault: {name}. It says: "print(result, 30)"' in kept["missing"]
    assert any(kept[part] in kept["missing"] and kept[part] for part in ("wrong", "swapped", "fails_in_use")), "the desk lists it"


def test_a_fault_without_evidence_is_shown_and_does_not_block(monkeypatch):
    got, _ = marked(monkeypatch, made_up="print(result, 45)")
    assert (got.does_the_job, got.unproven) == ("partly", ["made_up"])


def test_a_point_counts_as_met_only_if_the_model_can_show_where(monkeypatch):
    got, _ = marked(monkeypatch, met_by="it streams every part")
    assert got.does_the_job == "no" and "could not show where" in got.problems[0]


def test_what_counts_as_copied():
    text = "The code reads `policy.txt`.\n    result = run(\n        question)"
    assert stands_in("the code reads policy.txt", text) and stands_in("+ result = run( question)", text) and stands_in("The code reads ... question)", text)
    assert not stands_in("", text) and not stands_in("...", text) and not stands_in("The code writes policy.txt", text)


def test_the_measuring_script_gives_the_second_model_what_the_program_knows(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(second.__file__).parents[2] / "scripts"))
    from measure_reader import cases, table

    kept = {"id": "a", "code": ANSWER["code"], "old": OLD, "message": ANSWER["message"], "question": "How long?", "proof": {"printed": "30"}, "gone": [["lib", "Chain"]]}
    found = cases([{"id": "a", "verdict": "UNFIT", "second_model": "yes"}, {"id": "b", "verdict": None}], [kept, kept | {"id": "b"}])
    assert [c["id"] for c in found] == ["a"] and found[0]["answer"]["less"] == ["streaming"] and found[0]["answer"]["changed"] == ["`k` was 5 and is now 2"]
    assert table(found, "said_before").splitlines()[-1].split() == ["UNFIT", "1"]


def test_a_short_line_is_evidence_and_a_common_word_is_not():
    text = "Use it so.\n\n- Install first: `pip install a`\n- Changed: `k` was 5 and is now 3.\nprint(index.search(q, k=3))"
    assert stands_in("k=3", text) and stands_in("- Install first: `pip install a`\n- Changed: `k` was 5 and is now 3.", text) and stands_in("Line 5: print(index.search(q, k=3))", text)
    assert not stands_in("print", text) and not stands_in("k=4", text)


def test_a_yes_with_its_line_counts_without_a_reason():
    marks = second.Marks(points=[second.Point(point="p", quote="print(result, 30)", seen="s", met=True)], verdict="send", **{n: second.Found(quote="print(result, 30)", yes=n == "made_up") for n in ASKED})
    got = second.weighed(marks, ANSWER["code"], ANSWER["code"])
    assert got.does_the_job == "no" and "did not say which" in got.problems[0]
