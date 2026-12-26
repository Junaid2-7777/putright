"""How much of a person's attention a finished repair needs. The three levels are a rule in plain code.
Some of what the rule goes by is the word of a model: that an answer still holds, that a change does not matter to somebody, and what the second model remarked.

1. An answer that was only confirmed closes itself. Nothing changes, nobody is messaged, and a person can undo it.
2. A correction that messages nobody can be approved together with others like it.
3. What a customer will read needs a click of its own, or one for all who got the same answer. So does everything with a flag, and an answer that is taken back, because the bot has none then."""
from __future__ import annotations

import json

from .decide import QUIET, TELL
from .facts import nothing_wrong
from .store import Store

ALONE, TOGETHER, BY_ITSELF = "alone", "together", "by itself"
PASS = 0.7
SAME_DISPUTED = "Somebody else got this same correction and said that something is wrong with it."


def _figures(jump: object) -> str:
    """The figure before and after, however the check wrote them down."""
    values = list(jump.values()) if isinstance(jump, dict) else list(jump) if isinstance(jump, (list, tuple)) else [jump]
    return " to ".join(str(v) for v in values[:2]) if jump is not True else ""


def flags(proof: dict, check: dict, objected: bool = False) -> list[str]:
    """What a person should look at before this is approved, in plain words. check: what is known about the answer that was repaired. objected: the customer says that something is wrong."""
    found, marks, review = [], proof.get("marks") or {}, proof.get("review") or {}
    if jump := proof.get("jump"):
        found.append(f"A figure on the page changed by a lot{': ' + told if (told := _figures(jump)) else ''}. Look whether the page is right.")
    if proof.get("harm") or check.get("harm"):
        found.append("The page points the other way about something that can do harm, such as money, a refund, deletion or security.")
    if fails := proof.get("fails"):
        found.append(f"The new code still holds a call that fails: {fails if isinstance(fails, str) else '; '.join(map(str, fails[:3]))}.")
    remarks = [marks.get("problem"), marks.get("contradiction"), review.get("missing")]
    if remark := " ".join(x.strip() for x in remarks if x and not nothing_wrong(x)):
        found.append(f"The second model remarked: {remark}")
    elif marks and not (marks.get("supported") and marks.get("answers_it")) or review and review.get("does_the_job") != "yes":
        found.append("The second model did not fully agree.")
    elif proof.get("kind") == "ran" and "review" in proof and not review:  # no opinion is not a yes, so this one is not approved together with others
        found.append("The second model gave no reply about this code, so read it closely.")
    if low := [e["name"].replace("_", " ") for e in proof.get("evals") or [] if e["name"] in ("groundedness", "rightly_taken_back", "stands_on_the_page") and e["score"] < PASS]:
        found.append(f"A check of the finished text failed: {', '.join(low)}.")
    if left := proof.get("unchecked"):
        found.append(f"The answer also says something that no line of the page settles: {', '.join(map(str, left[:3]))}.")
    if check.get("doubted") or proof.get("note"):
        found.append("You had said that something is wrong with this answer.")
    if objected:
        found.append("The person who got this answer said that something is wrong with it.")
    if proof.get("undone"):
        found.append("You took an approval of this back.")
    return found


def flags_of(store: Store, repair: int = 0) -> dict[int, list[str]]:
    """The flags of every repair that waits, or of one."""
    disputed: dict[str, set[str]] = {}  # what a correction was made from, and whose answers it is wrong for, as they say
    for q in store.rows("select r.alike, q.answer from questions q join repairs r on r.id=q.repair where q.kind='objection' and q.state='open' and r.alike!=''"):
        disputed.setdefault(q["alike"], set()).add(q["answer"])
    found = store.rows("""select r.id, r.answer, r.alike, r.proof, a.check_data, exists (select 1 from repairs report where report.answer=a.id and report.method='none' and report.approval='waiting' and report.id!=r.id)
        or exists (select 1 from questions q where q.answer=a.id and q.kind='objection' and q.state='open') as objected
      from repairs r join answers a on a.id=r.answer where r.approval='waiting' and (r.id=? or ?=0)""", repair, repair)  # fmt: skip
    return {r["id"]: flags(json.loads(r["proof"]), json.loads(r["check_data"]), bool(r["objected"])) + [SAME_DISPUTED] * bool(disputed.get(r["alike"], set()) - {r["answer"]}) for r in found}


def level(status: str, action: str, still_true: bool, flagged: bool) -> str:
    if status != "repaired" or action != QUIET or flagged:
        return ALONE
    return BY_ITSELF if still_true else TOGETHER


def of_group(repairs: list[dict]) -> str:
    """One click decides about all twins, so the one that needs most attention speaks for them. Each repair has a level."""
    levels = {r["level"] for r in repairs}
    return ALONE if ALONE in levels or any(r["action"] == TELL for r in repairs) else TOGETHER if TOGETHER in levels else BY_ITSELF
