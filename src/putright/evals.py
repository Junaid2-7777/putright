"""Future AGI's evaluation kit, run on every finished repair. The scores go to the trace and to the desk. They decide nothing: the gate does.

The kit is optional, because it is large: uv sync --group evals. Without it nothing is scored, and nothing else changes.
Three of the scores are the kit's own. `stands_on_the_page` is a metric we wrote for the kit, because a number in a table needs its plan, unit and rate.
Without the extra agent-learning-kit[nli], a large language model for comparing texts, `faithfulness` compares words, and every score of it says so.
With FI_API_KEY and FI_SECRET_KEY set, `groundedness` runs in Future AGI's cloud as well, on every correction that stands on a page.
"""
from __future__ import annotations

import logging
import os
import warnings
from functools import cache
from itertools import count
from typing import Any

from .fact_gate import Names, loose
from .facts import answer_in, closest, meaning, shown
from .letters import quotes
from .mask import hide_all
from .pages import Pages
from .tracing import span

LIMITS = ("I did not run", "It has not been run with your data", "It has not run with your data", "I know nothing that the page does not say", "A program compared every")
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


def material(question: str, written: str, named: list[int], pages: Pages) -> str:
    """What an evaluation in the cloud may go by. Our second model gets the same: what plan names mean, the lines the answer names, and the 14 closest other lines."""
    near = [i for i in closest(pages, f"{question} {written}", 14) if i not in named]
    return f"{meaning(pages)}\n\nThe lines of the page that the answer names:\n{shown(pages, named)}\n\nOther lines of the same page:\n{shown(pages, near)}"


@cache
def cloud() -> Any:
    """Future AGI's cloud evaluator, or None without the keys."""
    if not (os.getenv("FI_API_KEY") and os.getenv("FI_SECRET_KEY")):
        return None
    try:
        from fi.evals import Evaluator
        return Evaluator(timeout=30)
    except Exception as problem:
        logging.getLogger("putright").warning("Future AGI's cloud evaluations are not in use: %s", problem)
        return None


def grounded(question: str, written: str, context: str) -> tuple[float, str]:
    """Its own `groundedness`. If the cloud gives no verdict there is no score, and nobody guesses one."""
    got = cloud().evaluate(eval_templates="groundedness", inputs=hide_all({"output": written, "context": context, "input": question}), model_name="turing_flash", timeout=30).eval_results
    if not got or got[0].output is None:
        raise RuntimeError(str(got[0].reason if got else "no reply")[:200])
    return float(str(got[0].output).lower().startswith("pass")), (got[0].reason or "").strip()


def _opinion(proof: dict) -> tuple[float, str]:
    if marks := proof.get("marks"):
        fits = marks["supported"] and marks["answers_it"]
        return float(fits), marks["problem"] or ("The page supports it, and it answers the question." if fits else "It does not settle the question.")
    if review := proof.get("review"):
        return {"yes": 1.0, "partly": 0.5}.get(review["does_the_job"], 0.0), review.get("missing") or f"Does it help this person? {review['does_the_job']}."
    return 0.0, "It gave no opinion."


def score(answer: dict, row: dict, pages: Pages | None = None, in_cloud: bool = True) -> list[dict]:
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
    _cases[key] = {"question": answer["question"], "lines": lines, "names": pages.names if pages else Names(), "opinion": _opinion(proof)}
    # A letter shows one or two lines, so there every line it quotes has to be one of the proof. A message about code holds all of its proof.
    quoted = {"output": "\n".join([*lines, row["code"]]), "config": {"keywords": quotes(row["message"]) or lines}} if lines else {"output": row["message"], "config": {"keywords": [row["code"].strip()]}}
    asked = [("contains_all", "message_quotes_its_proof", quoted),
             ("contains_any", "message_names_its_limits", {"output": row["message"], "config": {"keywords": list(LIMITS)}})]  # fmt: skip
    if lines:
        asked += [("stands_on_the_page", "", {"output": written, "context": key, "input": answer["question"]}), ("faithfulness", "", {"output": written, "context": "\n".join(lines), "input": answer["question"]})]
    if row["method"] == "agent":
        asked.append(("second_opinion", "", {"output": written, "context": key, "input": answer["question"]}))
    context = "\n".join(lines)
    if lines and pages and in_cloud and cloud():
        here = {(line["under"], line["text"]) for line in proof["lines"]}
        context = material(answer["question"], written, [i for i, s in enumerate(pages.statements()) if (s.under, s.text) in here], pages)
        asked.append(("groundedness", "", {"question": answer["question"], "written": written, "context": context}))
    found = []
    with span("score with Future AGI's kit", "EVALUATOR", {"answer": written}, session=answer["id"]) as s:
        s.fields(question=answer["question"], answer=written, proof="\n".join(lines) or row["code"], context=context, proven_by="the page" if lines else "the code")
        for metric, name, given in asked:
            try:
                if metric == "groundedness":
                    points, why = grounded(**given)
                else:
                    got = evaluate(metric, **given)
                    points, why = float(got.score or 0), got.reason or ""
            except Exception as problem:
                logging.getLogger("putright").warning("%s could not be scored: %s", metric, problem)
                continue
            why = why[:300] + {"faithfulness": f", by {faithfulness_by()}", "groundedness": " Judged by a model in Future AGI's cloud."}.get(metric, "")
            found.append({"name": name or metric, "metric": metric, "score": round(points, 2), "why": why})
            s.score(name or metric, points >= 0.7, why)
        s.output({f["name"]: f["score"] for f in found})
    del _cases[key]
    return found
