"""Scores of every finished repair, each under the name of the one who judged it. What different judges say is never added up.

- "Future AGI": a verdict of the models in its cloud. `groundedness` runs on every correction that stands on a page, once FI_API_KEY and FI_SECRET_KEY are set.
- "Future AGI kit": its evaluation kit on this computer. `faithfulness` needs the kit's language model for comparing texts, see reads(). Without that model
  it only counts words that two texts share, which failed right answers and passed false ones, so then there is no such score.
- "Putright": our own second model, and our gate where it has not decided already.

A check that cannot fail is no score: the gate refuses a new answer before it gets here, and the program itself copies the lines into each message.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import warnings
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as TooSlow
from functools import cache
from importlib.util import find_spec
from typing import Any

from .fact_gate import Names, loose
from .facts import answer_in, closest, meaning, shown
from .pages import Pages
from .tracing import span

CLOUD, KIT, OURS = "Future AGI", "Future AGI kit", "Putright"
PASS = 0.7
NO_REMARK = re.compile(r"\W*(?:none|nothing|no (?:problems?|issues?|objections?)|n/?a|empty)?\W*", re.I)


def reads() -> bool:
    """Whether this computer holds what the kit needs to understand a text: uv sync --group evals && uv pip install "agent-learning-kit[nli]==0.3.9".
    On its first use the kit then fetches the model cross-encoder/nli-deberta-v3-base, about 740 MB."""
    return all(find_spec(name) for name in ("transformers", "torch"))


@cache
def _loading() -> Future:
    """The kit takes 20 seconds to import, so that happens once, on a thread of its own."""
    ready: Future = Future()

    def load() -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # one of its packages would fetch a price list from the internet first
                from fi.evals import evaluate
                from fi.evals.metrics.hallucination import nli
                ready.set_result(evaluate if nli._get_nli_pipeline() else None)
        except Exception as problem:  # not installed, or broken by another package. Never a reason to lose a repair
            logging.getLogger("putright").info("Future AGI's evaluation kit is not in use: %s", problem)
            ready.set_result(None)

    threading.Thread(target=load, daemon=True, name="Future AGI's kit").start()
    return ready


def kit(wait: float = 60) -> Any:
    """The kit's evaluate(), or None if it is not here, cannot understand a text, or is not ready in time. Call it from a worker thread and never while somebody waits."""
    try:
        return _loading().result(wait)
    except TooSlow:
        return None


def faithful(question: str, written: str, lines: list[str]) -> tuple[float, str]:
    """The kit's `faithfulness`: does every sentence follow from the lines, in the eyes of its language model?"""
    if not (evaluate := kit()):
        raise RuntimeError("the kit is not ready")
    got = evaluate("faithfulness", output=written, context="\n".join(lines), input=question)
    if got.score is None:
        raise RuntimeError(got.reason or "no score")
    return float(got.score), got.reason or ""


def stands(question: str, written: str, lines: list[str], names: Names) -> tuple[float, str]:
    """Our gate: is every number, unit, rate, plan and day of the answer in the lines it names?"""
    wrong = loose(written, lines, question, names)
    return float(not wrong), "; ".join(wrong) or "Every number, unit and name was compared with the lines and the question, without an objection."


def opinion(proof: dict) -> tuple[float, str]:
    """What the second model said while the repair was made. Nothing is asked again. A yes with a written remark is half a yes."""
    if marks := proof.get("marks"):
        fits, remark = marks["supported"] and marks["answers_it"], "" if NO_REMARK.fullmatch(marks["problem"]) else marks["problem"]
        return (0.5 if remark else 1.0) if fits else 0.0, remark or ("The page supports it, and it answers the question." if fits else "It does not settle the question.")
    if review := proof.get("review"):
        return {"yes": 1.0, "partly": 0.5}.get(review["does_the_job"], 0.0), review.get("missing") or f"Does it help this person? {review['does_the_job']}."
    return 0.0, "It gave no opinion."


def material(question: str, written: str, named: list[int], pages: Pages) -> str:
    """What an evaluation in the cloud may go by. Our second model gets the same: what plan names mean, the lines the answer names, and the 14 closest other lines."""
    named = sorted(set(named))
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
    got = cloud().evaluate(eval_templates="groundedness", inputs={"output": written, "context": context, "input": question}, model_name="turing_flash", timeout=30).eval_results
    if not got or got[0].output is None:
        raise RuntimeError(str(got[0].reason if got else "no reply")[:200])
    return float(str(got[0].output).lower().startswith("pass")), (got[0].reason or "").strip()


def score(answer: dict, row: dict, pages: Pages | None = None) -> list[dict]:
    """[{name, metric, by, score, why}] of one finished repair, and the same in the trace. A score in a ledger from before 24 December 2026 has no `by`."""
    proof, question = row["proof"], answer["question"]
    if row["status"] != "repaired":
        return []
    lines = [line["text"] for line in proof.get("lines", [])]
    said = row["message"].split("\n\n")
    if lines:  # the new answer without the old words it quotes, or the part of an old one that was checked
        written = proof.get("part") if proof.get("still_true") and proof.get("part") else answer_in(row["message"])
    else:
        written = said[1] if len(said) > 1 else said[0]
    context, asked = "\n".join(lines), []
    if lines and pages and cloud():
        here = {(line["under"], line["text"]) for line in proof["lines"]}
        context = material(question, written, [i for i, s in enumerate(pages.statements()) if (s.under, s.text) in here], pages)
        asked.append(("groundedness", CLOUD, lambda: grounded(question, written, context)))
    if lines and reads():
        asked.append(("faithfulness", KIT, lambda: faithful(question, written, lines)))
    if lines and proof.get("still_true") and not proof.get("tokens"):  # an old answer that stays, on other lines. Only its amounts were compared, so here the gate reads all of it
        asked.append(("stands_on_the_page", OURS, lambda: stands(question, written, lines, pages.names if pages else Names())))
    if row["method"] == "agent":
        asked.append(("second_opinion", OURS, lambda: opinion(proof)))
    with span("score the repair", "EVALUATOR", {"answer": written}, session=answer["id"]) as s:
        s.fields(question=question, answer=written, proof="\n".join(lines) or row["code"], context=context, proven_by="the page" if lines else "the code")
        found = [given for name, by, judge in asked if (given := _judged(name, by, judge))]
        for f in found:
            s.score(f["name"], f["score"] >= PASS, f"{f['why']} Judged by {f['by']}.")
        s.output({f["name"]: f["score"] for f in found})
    return found


def _judged(name: str, by: str, judge: Callable[[], tuple[float, str]]) -> dict | None:
    try:
        points, why = judge()
    except Exception as problem:  # one judge that fails costs only its own score
        logging.getLogger("putright").warning("%s could not be scored: %s", name, problem)
        return None
    return {"name": name, "metric": name, "by": by, "score": round(points, 2), "why": why[:300]}
