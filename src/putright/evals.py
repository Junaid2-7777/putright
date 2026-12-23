"""Future AGI's evaluation kit, run on every finished repair. The scores go to the trace and to the desk. They decide nothing: the gate does.

The kit is optional, because it is large: uv sync --group evals. Without it nothing is scored, and nothing else changes.
Three of the scores are the kit's own. `stands_on_the_page` is a metric we wrote for the kit, because a number in a table needs its plan, unit and rate.
Without the extra agent-learning-kit[nli], a large language model for comparing texts, `faithfulness` compares words, and every score of it says so.
"""
from __future__ import annotations

import logging
import os
import warnings
from functools import cache
from itertools import count
from typing import Any

from .fact_gate import Names, loose
from .facts import answer_in
from .tracing import span

LIMITS = ("I did not run", "It has not been run with your data", "It has not run with your data", "I know nothing that the page does not say")
_cases: dict[str, dict] = {}  # what a metric of ours needs and a string cannot hold
_number = count()


@cache
def kit() -> Any:
    """The kit's evaluate(), with our two metrics registered. None if it is not installed."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # one of its packages would fetch a price list from the internet first
            from fi.evals import evaluate
            from fi.evals.local.registry import get_registry
            from fi.evals.metrics.base_metric import BaseMetric
            from fi.evals.metrics.hallucination.types import HallucinationInput
    except Exception as problem:  # not installed, or broken by another package. Never a reason to lose a repair
        logging.getLogger("putright").info("Future AGI's evaluation kit is not in use: %s", problem)
        return None

    class StandsOnThePage(BaseMetric[HallucinationInput]):
        """Is every number, unit, rate, plan and day of the answer in the lines it names?"""

        metric_name = "stands_on_the_page"

        def compute_one(self, inputs):
            case = _cases[inputs.context]
            wrong = loose(inputs.response, case["lines"], case["question"], case["names"])
            return {"output": float(not wrong), "reason": "; ".join(wrong) or "Every number, unit and name was compared with the lines and the question, without an objection."}

    class SecondOpinion(BaseMetric[HallucinationInput]):
        """What the second model said while the repair was made. Nothing is asked again."""

        metric_name = "second_opinion"

        def compute_one(self, inputs):
            score, why = _cases[inputs.context]["opinion"]
            return {"output": float(score), "reason": why}

    for metric in (StandsOnThePage, SecondOpinion):
        get_registry().register(metric.metric_name, metric)
    return evaluate


def faithfulness_by() -> str:
    try:
        from fi.evals.metrics.hallucination import nli
    except ImportError:
        return ""
    return "a language model" if nli._get_nli_pipeline() else "comparing words"


def _opinion(proof: dict) -> tuple[float, str]:
    if marks := proof.get("marks"):
        fits = marks["supported"] and marks["answers_it"]
        return float(fits), marks["problem"] or ("The page supports it, and it answers the question." if fits else "It does not settle the question.")
    if review := proof.get("review"):
        return {"yes": 1.0, "partly": 0.5}.get(review["does_the_job"], 0.0), review.get("missing") or f"Does it help this person? {review['does_the_job']}."
    return 0.0, "It gave no opinion."


def score(answer: dict, row: dict, names: Names | None = None) -> list[dict]:
    """[{name, score, why}] of one finished repair, and the same in the trace. Empty without the kit."""
    proof = row["proof"]
    if row["status"] != "repaired" or not (evaluate := kit()):
        return []
    lines, key = [line["text"] for line in proof.get("lines", [])], f"case-{next(_number)}"
    said = row["message"].split("\n\n")
    if lines:  # the new answer without the old words it quotes, or the part of an old one that was checked
        written = proof.get("part") if proof.get("still_true") and proof.get("part") else answer_in(row["message"])
    else:
        written = said[1] if len(said) > 1 else said[0]
    _cases[key] = {"question": answer["question"], "lines": lines, "names": names or Names(), "opinion": _opinion(proof)}
    asked = [("contains_all", "message_quotes_its_proof", {"output": row["message"], "config": {"keywords": lines or [row["code"].strip()]}}),
             ("contains_any", "message_names_its_limits", {"output": row["message"], "config": {"keywords": list(LIMITS)}})]  # fmt: skip
    if lines:
        asked += [("stands_on_the_page", "", {"output": written, "context": key, "input": answer["question"]}), ("faithfulness", "", {"output": written, "context": "\n".join(lines), "input": answer["question"]})]
    if row["method"] == "agent":
        asked.append(("second_opinion", "", {"output": written, "context": key, "input": answer["question"]}))
    found = []
    with span("score with Future AGI's kit", "EVALUATOR", {"answer": written}, session=answer["id"]) as s:
        for metric, name, given in asked:
            try:
                got = evaluate(metric, **given)
                points, why = float(got.score or 0), (got.reason or "")[:300]
            except Exception as problem:
                logging.getLogger("putright").warning("%s could not be scored: %s", metric, problem)
                continue
            if metric == "faithfulness":
                why = f"{why}, by {faithfulness_by()}"
            found.append({"name": name or metric, "metric": metric, "score": round(points, 2), "why": why})
            s.score(name or metric, points >= 0.7, why)
        s.output({f["name"]: f["score"] for f in found})
    del _cases[key]
    return found
