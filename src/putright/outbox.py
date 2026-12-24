"""What a connected bot or a helpdesk takes along: one row for each approved change of an answer that came from there.

A letter goes to a person, and only if the contact rules say so. The clean answer goes into the bot for every change, so that it stops repeating the old one."""
from __future__ import annotations

import json

from .edited import GREETING
from .facts import answer_in
from .pages import Statement, day_of

# Of the list for a bot and of the file for a helpdesk. The first seven are as old as the file, so they stay where they are
COLUMNS = ("number", "person", "question", "message", "approved", "repair", "collected", "send", "kind", "old_answer", "new_answer", "part", "lines", "page", "release", "sent_by")
TAKEN_BACK, CONFIRMED, CORRECTED = "taken back", "confirmed", "corrected"


def kind(status: str, proof: dict) -> str:
    return TAKEN_BACK if status == "taken back" else CONFIRMED if proof.get("still_true") else CORRECTED


def clean(message: str, code: str, on_pages: bool) -> str:
    """The answer in a letter, without the letter around it: what the bot can say to the next person who asks."""
    message = message.replace("\r\n", "\n")
    if on_pages:
        return answer_in(GREETING.sub("", message)).strip()
    block = f"```python\n{code}\n```"
    needs = [p for p in message.replace(block, "").split("\n\n") if "`pip install " in p]
    return "\n\n".join([*needs, block])


def now_says(repair: dict) -> str:
    """The clean answer of an approved repair. Nothing if it took the answer back."""
    proof = json.loads(repair["proof"])
    if proof.get("by_person"):
        return proof["text"]
    return "" if repair["status"] == "taken back" else clean(repair["message"], repair["code"], "lines" in proof)


def row(delivery: dict, approved: list[dict], had: list[dict]) -> dict:
    """approved: every approved repair of this answer, oldest first. had: those among them that this bot has collected or gets just before this one."""
    proof = json.loads(delivery["proof"])
    lines, version = proof.get("lines"), delivery["after_release"]
    whole = not proof.get("part")
    goes = bool(delivery["send"]) and not delivery["sent_by"]  # nobody gets the same letter through two channels
    return {k: delivery[k] for k in ("answer", "number", "person", "question", "approved", "repair", "collected", "sent_by")} | {
        "send": goes, "kind": kind(delivery["status"], proof), "message": delivery["message"] if goes else "",
        "old_answer": next((said for r in reversed(had) if (said := now_says(r))), delivery["first"]),
        "new_answer": now_says(approved[-1] if whole else delivery),  # an answer that was corrected twice since has one text that holds now
        "part": proof.get("part", ""), "lines": [str(Statement(x["page"], x["under"], x["text"])) for x in lines or []],
        "page": day_of(version) if lines is not None else "", "release": "" if lines is not None else version,
    }  # fmt: skip
