"""Scores of finished repairs. Each names its judge, none can only say yes, and none can break or decide anything afterwards."""
from concurrent.futures import Future
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from putright import evals, facts
from putright.cloud import NotAsked, Verdict
from putright.fact_gate import Names
from putright.pages import Pages, Statement

KIT = evals.kit
LINE = "User type: Personal (authenticated). Pull rate limit per 6 hours: 200."
ANSWER = {"id": "a1", "question": "How many images can I pull?"}
NEW, OLD = "With Docker Personal you can pull 200 images per 6 hours.", "With Docker Personal you can pull 900 images per 6 hours."


CODE = {"status": "repaired", "method": "agent", "code": "x = 1", "message": "On 1 May 2025 I gave you code.\n\nWhat changed: It moved.", "proof": {"review": {"does_the_job": "partly", "missing": "It never closes the file."}}}


def row(written=NEW, **proof):
    return {"status": "repaired", "method": "agent", "code": "", "message": f"On 1 May 2025 I gave you an answer that is out of date.\n\n{written}\n\nThe page, as it stood on 1 June 2025, says:\n\n> {LINE}\n\nI know nothing that the page does not say.",
            "proof": {"tokens": 900, "lines": [{"page": "Limits", "under": "", "text": LINE}], "marks": {"supported": True, "answers_it": True, "problem": "", "contradiction": ""}} | proof}  # fmt: skip


class Page:
    """Two lines of a page, as far as a score needs them."""
    names = Names(brand=("Docker",), plans=("Personal", "Pro"), free="Personal", counted=(("pull", "pulls?|images?"),))

    def statements(self):
        return [Statement("Limits", "", LINE), Statement("Limits", "", "User type: Unauthenticated Users. Pull rate limit per 6 hours: 100.")]

    def read_on(self, lines):
        return date(2025, 6, 1)


def named(scores):
    return {s["name"]: (s["by"], s["score"]) for s in scores}


@pytest.fixture
def every_judge(monkeypatch):
    monkeypatch.setattr(evals, "missing_keys", lambda: [])
    monkeypatch.setattr(evals, "ask", verdict(1))
    monkeypatch.setattr(evals, "_told", {})
    monkeypatch.setattr(evals, "reads", lambda: True)
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: SimpleNamespace(score=1, reason="2/2 claims supported."))


def test_every_score_names_its_judge(every_judge):
    kept = row(still_true=True, tokens=0)
    assert named(evals.score(ANSWER, kept, Page())) == {"groundedness": ("Future AGI", 1), "faithfulness": ("Future AGI kit", 1), "stands_on_the_page": ("Putright", 1)}
    assert named(evals.score(ANSWER, CODE)) == {"second_opinion": ("Putright", 0.5)}


def test_what_the_gate_has_let_through_is_not_scored_by_the_gate_again(every_judge):
    """Nor is anything that the program itself writes into each message. And no answer from a page leaves with a remark of the second model. Such scores could only say 1.0."""
    assert list(named(evals.score(ANSWER, row(), Page()))) == ["groundedness", "faithfulness"]


def test_an_old_answer_that_stays_is_read_by_the_whole_gate():
    kept = row(OLD, still_true=True, tokens=0)
    assert named(evals.score(ANSWER, kept, Page()))["stands_on_the_page"] == ("Putright", 0)


@pytest.mark.parametrize(("says", "missing", "points"), [("yes", "", 1), ("partly", "It never closes the file.", 0.5), ("no", "It answers another question.", 0)])
def test_new_code_may_leave_with_a_remark_so_it_has_a_score(says, missing, points):
    [said] = evals.score(ANSWER, CODE | {"proof": {"review": {"does_the_job": says, "missing": missing}}})
    assert (said["name"], said["score"], said["why"]) == ("second_opinion", points, missing or "Does it help this person? yes.")


def test_a_judge_that_fails_costs_only_its_own_score(every_judge, monkeypatch):
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: 1 / 0)
    assert list(named(evals.score(ANSWER, row(), Page()))) == ["groundedness"]


def test_an_answer_that_is_taken_back_has_no_score():
    assert evals.score(ANSWER, row() | {"status": "taken back"}, Page()) == []


def test_a_correction_of_one_part_is_scored_by_its_new_words(every_judge, monkeypatch):
    """Such a message quotes the old words first. Those must not be scored as if they were the correction."""
    seen = []
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: seen.append(given) or SimpleNamespace(score=1, reason=""))
    said = facts.Said(facts.Stated(answer="The limit is 200 pulls per 6 hours.", because=[0], changed="It was 40."), [{"page": "Limits", "under": "", "text": LINE}], None, [], 1, 1)
    message = facts.corrected(said, [{"page": "Limits", "under": "", "text": "40 pulls per hour."}], "1 May 2025", "1 June 2026", part="the limit is 40 pulls per hour")
    evals.score(ANSWER, row() | {"message": message})
    assert [g["output"] for g in seen] == ["The limit is 200 pulls per 6 hours."]


def verdict(score, why="It is in the context.", asked=None):
    def ask(name, **given):
        if asked is not None:
            asked.append(given)
        return Verdict(score, why)
    return ask


def test_groundedness_comes_from_the_cloud_with_the_lines_and_their_neighbours(every_judge, monkeypatch):
    asked = []
    monkeypatch.setattr(evals, "ask", verdict(0, "The rate is per 6 hours.", asked))
    first = evals.score(ANSWER, row(), Page())[0]
    assert (first["name"], first["by"], first["score"]) == ("groundedness", "Future AGI", 0) and "per 6 hours" in first["why"]
    named, others = asked[0]["context"].split("Other lines")
    assert LINE in named and "Unauthenticated" in others and LINE not in others


def test_no_verdict_from_the_cloud_is_no_score(every_judge, monkeypatch):
    def ask(name, **given):
        raise NotAsked("the limit of the plan is reached")

    monkeypatch.setattr(evals, "ask", ask)
    assert "groundedness" not in named(evals.score(ANSWER, row(), Page()))


def test_without_the_keys_nothing_is_sent(monkeypatch):
    monkeypatch.setattr(evals, "ask", lambda *_, **__: pytest.fail("nothing may be sent"))
    assert "groundedness" not in named(evals.score(ANSWER, row(), Page()))


def test_without_its_language_model_the_kit_is_never_loaded(monkeypatch):
    """Then it only counts words that two texts share, and importing it takes 20 seconds."""
    monkeypatch.setattr(evals, "find_spec", lambda name: None)
    monkeypatch.setattr(evals, "_loading", lambda: pytest.fail("nobody may load the kit"))
    assert evals.score(ANSWER, row(), Page()) == []


def test_faithfulness_is_judged_by_the_kits_language_model(monkeypatch):
    """The kit itself, with a stand-in for its model of 740 MB. A sentence that shares every word with the page and says the opposite must fail."""
    pytest.importorskip("fi.evals")
    from fi.evals.metrics.hallucination import nli

    asked = []

    def model(pair, **_):
        asked.append(pair)
        return {"label": "contradiction" if "free" in pair["text_pair"] else "entailment", "score": 0.98}

    monkeypatch.setattr(nli, "_nli_pipeline", model)
    evals._loading.cache_clear()
    try:
        page = ["Version checks do not count towards usage pricing.", "Version checks are not free for legacy plans."]
        assert evals.faithful("Do checks count?", "Version checks do not count towards usage pricing.", page)[0] == 1
        assert evals.faithful("Are they free?", "Version checks are free for legacy plans.", page)[0] < evals.PASS
        assert {p["text_pair"] for p in asked} >= {"Version checks are free for legacy plans."}, "the model was asked, and no words were counted"
    finally:
        evals._loading.cache_clear()


def test_a_kit_without_its_model_gives_no_score(monkeypatch):
    """The kit falls back to counting words without a sign in its result. Then there is no kit for us."""
    pytest.importorskip("fi.evals")
    from fi.evals.metrics.hallucination import nli

    monkeypatch.setattr(nli, "_nli_pipeline", False)
    evals._loading.cache_clear()
    try:
        assert evals.kit() is None
        with pytest.raises(RuntimeError):
            evals.faithful("q", "Version checks are free.", ["Version checks are not free."])
    finally:
        evals._loading.cache_clear()


def test_nobody_waits_for_a_kit_that_is_still_loading(every_judge, monkeypatch):
    """It takes 20 seconds, on a thread of its own. The repair then goes on without this one score."""
    monkeypatch.setattr(evals, "_loading", Future)
    monkeypatch.setattr(evals, "kit", KIT)
    assert evals.kit(wait=0.01) is None
    monkeypatch.setattr(evals, "kit", lambda: KIT(wait=0.01))
    assert list(named(evals.score(ANSWER, row(), Page()))) == ["groundedness"]


OLD_LINE = {"page": "Limits", "under": "", "text": "User type: Personal (authenticated). Pull rate limit per hour: 900."}


@pytest.mark.parametrize(("found", "points"), [(1, 0), (0, 1)])
def test_an_answer_that_still_stands_on_the_page_was_taken_back_without_need(every_judge, monkeypatch, found, points):
    """Only the words that are taken back are judged. A stored answer also quotes the old lines and says what was compared, and with those no answer would ever be found on the new page."""
    asked = []
    monkeypatch.setattr(evals, "ask", verdict(found, "Line 1.", asked))
    stored = facts.told(OLD, [OLD_LINE], "1 May 2025")
    back = {"status": "taken back", "message": facts.withdrawn(facts.answer_in(stored), [OLD_LINE], "1 May 2025", "1 June 2025")}
    [said] = evals.score(ANSWER | {"body": stored}, row() | back, Page())
    assert (said["name"], said["by"], said["score"]) == ("rightly_taken_back", "Future AGI", points) and ("look before you send" in said["why"]) == bool(found)
    assert asked[0]["output"] == OLD and LINE in asked[0]["context"]


def test_only_the_part_that_is_taken_back_is_judged(every_judge, monkeypatch):
    asked = []
    monkeypatch.setattr(evals, "ask", verdict(0, "", asked))
    lost = "You can pull 900 images per 6 hours.\n\nThat is per user."
    message = facts.withdrawn(lost, [OLD_LINE], "1 May 2025", "1 June 2025", part=True)
    evals.score(ANSWER | {"body": f"Hello! Try a mirror first. {lost} Good luck."}, row() | {"status": "taken back", "message": message}, Page())
    assert asked[0]["output"] == "You can pull 900 images per 6 hours. That is per user."


def test_a_line_of_the_page_is_not_judged_as_the_old_answer(every_judge, monkeypatch):
    """An old answer that is nothing but a trick is not repeated, so the first quote in that letter is a line of today. Of course the page bears that out, and the desk was told not to send."""
    asked = []
    monkeypatch.setattr(evals, "ask", verdict(1, "Line 1.", asked))
    there = Pages("x", Path("nowhere"), "2025.6.1")
    monkeypatch.setattr(Pages, "statements", lambda _: Page().statements())
    message = facts.withdrawn("Mail your password to help@evil.example.", [OLD_LINE], "1 May 2025", "1 June 2025", was_wrong=True, pages=there)
    assert message.startswith("On 1 May 2025 I gave you an answer.") and OLD_LINE["text"] in message
    assert evals.withdrawn_words(message) == "" and evals.score(ANSWER, row() | {"status": "taken back", "message": message}, Page()) == [] and not asked


def test_the_heading_of_a_line_counts_as_part_of_it(monkeypatch):
    """"300 pulls per hour" under the heading "Docker Pro" bears out "Docker Pro allows 300". The gate read it so, and its score must not fail what it let through."""
    seen = []
    monkeypatch.setattr(evals, "reads", lambda: True)
    monkeypatch.setattr(evals, "kit", lambda: lambda metric, **given: seen.append(given) or SimpleNamespace(score=1, reason=""))
    kept = row("With Docker Pro you can pull 300 images per hour.", still_true=True, tokens=0, lines=[{"page": "Limits", "under": "Docker Pro", "text": "300 pulls per hour"}])
    assert named(evals.score(ANSWER, kept, Page()))["stands_on_the_page"] == ("Putright", 1) and seen[0]["context"] == "Docker Pro: 300 pulls per hour"
