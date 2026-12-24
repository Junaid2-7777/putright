"""Future AGI's kit is optional. It scores finished repairs and never decides or breaks anything."""
from types import SimpleNamespace

import pytest

from putright import evals, facts
from putright.fact_gate import Names
from putright.pages import Statement

LINE = "User type: Personal (authenticated). Pull rate limit per 6 hours: 200."
ANSWER = {"id": "a1", "question": "How many images can I pull?"}


def row(written="With Docker Personal you can pull 200 images per 6 hours.", quoted=LINE):
    return {"status": "repaired", "method": "agent", "code": "", "message": f"On 1 May 2025 I gave you an answer that is out of date.\n\n{written}\n\nThe page, as it stood on 1 June 2025, says:\n\n> {quoted}\n\nI know nothing that the page does not say.",
            "proof": {"lines": [{"page": "Limits", "under": "", "text": LINE}], "marks": {"supported": True, "answers_it": True, "problem": "", "contradiction": ""}}}  # fmt: skip


def test_without_the_kit_nothing_is_scored(monkeypatch):
    monkeypatch.setattr(evals, "kit", lambda: None)
    assert evals.score(ANSWER, row()) == []


def test_a_metric_that_fails_costs_only_itself(monkeypatch):
    def evaluate(metric, **given):
        if metric == "faithfulness":
            raise RuntimeError("no model")
        return type("Result", (), {"score": 1.0, "reason": "ok"})()

    monkeypatch.setattr(evals, "kit", lambda: evaluate)
    assert [s["name"] for s in evals.score(ANSWER, row())] == ["message_quotes_its_proof", "message_names_its_limits", "stands_on_the_page", "second_opinion"]


def test_the_scores_tell_a_good_message_from_a_bad_one():
    pytest.importorskip("fi.evals")
    names = Names(brand=("Docker",), plans=("Personal", "Pro"), free="Personal", counted=(("pull", "pulls?|images?"),))
    scores = lambda r: {s["name"]: s["score"] for s in evals.score(ANSWER, r, SimpleNamespace(names=names))}  # noqa: E731
    good = scores(row())
    assert all(good[n] == 1 for n in ("message_quotes_its_proof", "message_names_its_limits", "stands_on_the_page", "second_opinion"))
    assert scores(row("With Docker Personal you can pull 900 images per 6 hours."))["stands_on_the_page"] == 0
    assert scores(row(quoted="something else"))["message_quotes_its_proof"] == 0
    assert evals.score(ANSWER, row() | {"status": "taken back"}) == [] and not evals._cases


def test_a_correction_of_one_part_is_scored_by_its_new_words(monkeypatch):
    """Such a message quotes the old words first. Those must not be scored as if they were the correction."""
    seen = []
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: seen.append(given) or SimpleNamespace(score=1, reason=""))
    said = facts.Said(facts.Stated(answer="The limit is 200 pulls per 6 hours.", because=[0], changed="It was 40."), [{"page": "Limits", "under": "", "text": LINE}], None, [], 1, 1)
    message = facts.corrected(said, [{"page": "Limits", "under": "", "text": "40 pulls per hour."}], "1 May 2025", "1 June 2026", part="the limit is 40 pulls per hour")
    evals.score(ANSWER, row() | {"message": message})
    assert [g["output"] for g in seen][2] == "The limit is 200 pulls per 6 hours."


class Page:
    """Two lines of a page, as far as a score needs them."""
    names = Names(brand=("Docker",), plans=("Personal", "Pro"), free="Personal")

    def statements(self):
        return [Statement("Limits", "", LINE), Statement("Limits", "", "User type: Unauthenticated Users. Pull rate limit per 6 hours: 100.")]


def cloud(output, reason="It is in the context.", asked=None):
    def evaluate(**given):
        if asked is not None:
            asked.append(given)
        return SimpleNamespace(eval_results=[SimpleNamespace(output=output, reason=reason)])
    return lambda: SimpleNamespace(evaluate=evaluate)


def test_groundedness_comes_from_the_cloud_with_the_lines_and_their_neighbours(monkeypatch):
    asked = []
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: SimpleNamespace(score=1, reason=""))
    monkeypatch.setattr(evals, "cloud", cloud("Failed", "The rate is per 6 hours.", asked))
    last = evals.score(ANSWER, row(), Page())[-1]
    assert (last["name"], last["score"]) == ("groundedness", 0) and "per 6 hours" in last["why"] and "cloud" in last["why"]
    named, others = asked[0]["inputs"]["context"].split("Other lines")
    assert LINE in named and "Unauthenticated" in others and LINE not in others


@pytest.mark.parametrize("verdict", [cloud(None, "limit reached"), lambda: SimpleNamespace(evaluate=lambda **given: 1 / 0)])
def test_no_verdict_from_the_cloud_is_no_score(monkeypatch, verdict):
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: SimpleNamespace(score=1, reason=""))
    monkeypatch.setattr(evals, "cloud", verdict)
    assert "groundedness" not in [s["name"] for s in evals.score(ANSWER, row(), Page())]


def test_without_the_keys_nothing_is_sent(monkeypatch):
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: SimpleNamespace(score=1, reason=""))
    assert evals.cloud() is None and "groundedness" not in [s["name"] for s in evals.score(ANSWER, row(), Page())]
