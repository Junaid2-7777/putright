"""Scores of every finished repair, each under the name of the one who judged it. What different judges say is never added up.

- "Future AGI": a verdict of the models in its cloud. `groundedness` runs on every correction that stands on a page, once FI_API_KEY and FI_SECRET_KEY are set.
  It is more than a score there: objection() asks for it while the answer is being made, and a failed verdict stops the answer.
- "Future AGI kit": its evaluation kit on this computer. `faithfulness` needs the kit's language model for comparing texts, see reads(). Without that model
  it only counts words that two texts share, which failed right answers and passed false ones, so then there is no such score.
- "Putright": our own second model, and our gate where it has not decided already.

An answer that is taken back is held against today's page by the first of them: `rightly_taken_back`.

A check that cannot fail is no score: the gate refuses a new answer before it gets here, and the program itself copies the lines into each message.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import warnings
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as TooSlow
from dataclasses import astuple
from functools import cache
from importlib.util import find_spec
from typing import Any

from .cloud import PASS, NotAsked, Verdict, ask, missing_keys
from .fact_gate import Names, loose
from .facts import answer_in, closest, meaning, shown
from .pages import Pages, Statement
from .tracing import span

CLOUD, KIT, OURS = "Future AGI", "Future AGI kit", "Putright"
NO_REMARK = re.compile(r"\W*(?:n/?a|empty|(?:there (?:is|are) )?(?:none|nothing|no|not any)(?: (?:other|unsupported|missing|wrong|problems?|issues?|objections?|contradictions?|sentences?|conditions?|is|are|was|were|found|seen|here|at all))*)?\W*", re.I)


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


def nearby(question: str, answer: str, pages: Pages) -> str:
    """For an answer that names no line of this page: the 30 lines that come closest to it."""
    return f"{meaning(pages)}\n\nThe closest lines of the page:\n{shown(pages, closest(pages, f'{question} {answer}', 30))}"


GUARDS = ("groundedness", "context_adherence")  # the evaluations that may stop an answer. On our 60 blind answers the first let 1 false one pass and refused no true one, the second 0 and 1
_told: dict[tuple[str, str, str, str], Verdict] = {}  # {(evaluation, question, answer, lines): verdict}, so that a verdict is paid for once
_telling = threading.Lock()  # several answers are checked at the same time


def grounded(question: str, written: str, context: str, name: str = "groundedness", known: str = "") -> Verdict:
    """A verdict of Future AGI's cloud. NotAsked if there is none, and nobody guesses one. What was asked while the answer was made is not asked again.
    known: what a rule has found out about the whole page. It is sent behind the lines."""
    key = (name, question, written.strip(), context)
    with _telling:
        if key in _told:
            return _told[key]
    verdict = ask(name, input=question, output=written, context=context + known)
    with _telling:
        _told[key] = verdict
        if len(_told) > 500:
            del _told[next(iter(_told))]
    return verdict


def objection(question: str, answer: str, lines: str | list[str], note: Callable[..., None] | None = None, standing: str = "", known: str = "") -> str:
    """What Future AGI's cloud holds against an answer that is about to leave, or nothing. It can stop an answer and never approve one: no keys, no reply and a passed
    check all give "", and note(step, words, ok) says which of them it was. standing: its objection to the try before, which no missing reply takes back. known: see grounded().
    PUTRIGHT_CLOUD_CHECK=off switches it off, and PUTRIGHT_CLOUD_CHECK=context_adherence asks the stricter evaluation."""
    name = os.getenv("PUTRIGHT_CLOUD_CHECK", "").strip().lower()
    if name in ("off", "no", "false", "0"):
        return ""
    name, note = name if name in GUARDS else GUARDS[0], note or (lambda *_: None)
    try:
        if missing_keys():
            raise NotAsked("no keys for it are set")
        with span(f"eval.{name}", "GUARDRAIL", {"question": question, "answer": answer}) as s:
            try:
                verdict = grounded(question, answer, lines if isinstance(lines, str) else "\n".join(lines), name, known)
            except NotAsked as problem:
                s.output(f"not asked: {problem}")
                raise
            s.output(verdict.why or ("passed" if verdict.passed else "failed"))
            s.score(name, verdict.passed, f"{verdict.why} Judged by {CLOUD}.")
    except NotAsked as problem:
        note("cloud check", f"Future AGI gave no verdict on this try, so its objection to the last one stands: {problem}" if standing else f"Future AGI has no part in this answer: {problem}", not standing)
        return f"{standing} It gave no reply to the next try." if standing else ""
    if verdict.passed:
        note("cloud check", f"Future AGI's {name} finds the answer in the lines of the page", True)
        return ""
    note("cloud check", f"Future AGI's {name} objects: {verdict.why}", False)
    return f"Future AGI's {name} does not find it in the lines of the page: {verdict.why[:600] or 'it gave no reason'}"


async def stopped(question: str, answer: str, because: list[int], pages: Pages, note: Callable[..., None], standing: str = "", known: str = "") -> str:
    """objection() to an answer of the page agent, without holding up anybody else. It sees what it saw in our tests: material()."""
    return await asyncio.to_thread(lambda: objection(question, answer, material(question, answer, because, pages), note, standing, known))


def withdrawn_words(message: str) -> str:
    """What a message takes back: the first words it quotes. That is the answer as the person last read it, or the one part of it that is lost, without the lines and the frame
    around it. Those old lines are not on the page any more, so with them every answer would seem rightly taken back."""
    quoted = next((p for p in message.split("\n\n") if p.startswith(">")), "")
    return "\n".join(line.removeprefix(">").strip() for line in quoted.splitlines()).strip()


def gone(question: str, old: str, pages: Pages) -> tuple[float, str]:
    """Was an answer rightly taken back? Not if Future AGI's groundedness finds it on the page of today. A person should look then, before the message leaves."""
    found = grounded(question, old, nearby(question, old, pages))
    return float(not found.passed), found.why if not found.passed else f"Future AGI finds the old answer on the page of today, so look before you send this. {found.why}"


def score(answer: dict, row: dict, pages: Pages | None = None) -> list[dict]:
    """[{name, metric, by, score, why}] of one finished repair, and the same in the trace. A score in a ledger from before 24 December 2026 has no `by`."""
    proof, question = row["proof"], answer["question"]
    if row["status"] == "taken back" and pages and not missing_keys() and (old := withdrawn_words(row["message"])):
        return _scores(answer, [("rightly_taken_back", CLOUD, lambda: gone(question, old, pages))], question=question, answer=old)
    if row["status"] != "repaired":
        return []
    lines = [str(Statement(x["page"], x["under"], x["text"])) for x in proof.get("lines", [])]  # with its heading, which may be all that names the plan
    said = row["message"].split("\n\n")
    if lines:  # the new answer without the old words it quotes, or the part of an old one that was checked
        written = proof.get("part") if proof.get("still_true") and proof.get("part") else answer_in(row["message"])
    else:
        written = said[1] if len(said) > 1 else said[0]
    context, asked = "\n".join(lines), []
    if lines and pages and not missing_keys():
        here = {(line["under"], line["text"]) for line in proof["lines"]}
        context = material(question, written, [i for i, s in enumerate(pages.statements()) if (s.under, s.text) in here], pages)
        asked.append(("groundedness", CLOUD, lambda: astuple(grounded(question, written, context))[:2]))
    if lines and reads():
        asked.append(("faithfulness", KIT, lambda: faithful(question, written, lines)))
    if lines and proof.get("still_true") and not proof.get("tokens"):  # an old answer that stays, on other lines. Only its amounts were compared, so here the gate reads all of it
        asked.append(("stands_on_the_page", OURS, lambda: stands(question, written, lines, pages.names if pages else Names())))
    if row["method"] == "agent":
        asked.append(("second_opinion", OURS, lambda: opinion(proof)))
    return _scores(answer, asked, question=question, answer=written, proof="\n".join(lines) or row["code"], context=context, proven_by="the page" if lines else "the code")


def _scores(case: dict, asked: list[tuple[str, str, Callable]], /, **fields: str) -> list[dict]:
    with span("score the repair", "EVALUATOR", {"answer": fields["answer"]}, session=case["id"]) as s:
        s.fields(**fields)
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
