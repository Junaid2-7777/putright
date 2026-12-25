"""What a connected bot or a helpdesk takes along: one row for each approved change of an answer that came from there.

A letter goes to a person, and only if the contact rules say so. The clean answer goes into the bot for every change, so that it stops repeating the old one."""
from __future__ import annotations

import json
import re
from datetime import date

from .edited import OPENS
from .letters import NOTES, NOW, answer_in, in_words
from .pages import Statement, day_of

# Of the list for a bot and of the file for a helpdesk. The first seven are as old as the file, so they stay where they are
COLUMNS = ("number", "person", "question", "message", "approved", "repair", "collected", "send", "kind", "old_answer", "new_answer", "part", "lines", "page", "release", "sent_by", "ticket")
TAKEN_BACK, CONFIRMED, CORRECTED = "taken back", "confirmed", "corrected"

_HELLO, _NAME = r"(?i:hi|hello|hey|dear|greetings|good (?:morning|afternoon|evening|day))(?=[\s,.!:])", r"(?!(?:Yes|No|Sorry|Thanks|Please|Note)\b)[^\W\d_a-z][\w.'’-]*"
# "Hi Ann," and "Hello there!" at the very beginning, or a first line that is nothing but a greeting or a name. No figure is ever part of one
SALUTATION = re.compile(rf"\s*(?:{_HELLO}(?:,? (?:(?i:there|all|again|everyone|everybody)|{_NAME})){{0,4}}(?: ?[,.!:]| [-–—])(?=\s)\s*|{_HELLO}[^\n\d.:;?]{{0,40}}\n\s*|{_NAME}(?: {_NAME}){{0,2}},[ \t\r]*\n\s*)")
TO_ANYBODY = re.compile(rf"\s*{_HELLO}(?:,? (?i:there|all|again|everyone|everybody|customers?|users?|team|sir|madam|or))*[\s,.!:]*")


def without_salutation(text: str) -> str:
    """Whoever is greeted at the beginning is one person, and what follows may be for many."""
    return SALUTATION.sub("", text, count=1) if SALUTATION.match(text) and SALUTATION.sub("", text, count=1).strip() else text


def for_somebody_else(text: str) -> str:
    """The same letter for another person: the name of the first one stays out of it."""
    found = SALUTATION.match(text)
    return text if not found or TO_ANYBODY.fullmatch(found[0]) else f"Hello,\n\n{text[found.end():]}"


def kind(status: str, proof: dict) -> str:
    return TAKEN_BACK if status == "taken back" else CONFIRMED if proof.get("still_true") else CORRECTED


def _without_opening(text: str, day: str) -> str:
    """A person may have written the first sentence of a letter anew: "On 6 January 2026 we told you an old figure, sorry." It still names the day, because no day can be taken out, and it speaks to this one customer."""
    parts = text.split("\n\n")
    sentences = re.split(r"(?<=[.!?:])\s+", parts[0])
    if (at := next((i for i, s in enumerate(sentences) if day in s and re.search(r"\byou\b", s, re.I)), None)) is None:
        return text
    rest = [p for p in (" ".join(sentences[at + 1 :]), *parts[1:]) if p and p != "I said:" and not p.startswith((">", NOW, "The page says something else ", *NOTES))]
    return "\n\n".join(rest) or text


def clean(message: str, code: str, on_pages: bool, answered: str = "") -> str:
    """The answer in a letter, without the letter around it: what the bot can say to the next person who asks. answered: the day of the old answer, if a person may have changed the wording."""
    message = message.replace("\r\n", "\n")
    if on_pages:
        parts = without_salutation(message).split("\n\n")
        parts = parts[next((i for i, part in enumerate(parts) if OPENS.match(part)), 0) :]  # whatever a person wrote above the letter belongs to it
        found = answer_in("\n\n".join(parts)).strip()
        return _without_opening(found, in_words(date.fromisoformat(answered[:10]))) if answered and found.startswith(parts[0]) else found
    block = f"```python\n{code}\n```"
    needs = [line.removeprefix("- ") for line in message.replace(block, "").split("\n") if "`pip install " in line]  # one remark among others is a point of a list
    return "\n\n".join([*needs, block])


def now_says(repair: dict, answered: str = "") -> str:
    """The clean answer of an approved repair. Nothing if it took the answer back."""
    proof = json.loads(repair["proof"])
    if proof.get("by_person"):
        return proof["text"]
    return "" if repair["status"] == "taken back" else clean(repair["message"], repair["code"], "lines" in proof, answered if proof.get("edited") else "")


def row(delivery: dict, approved: list[dict], had: list[dict]) -> dict:
    """approved: every approved repair of this answer, oldest first. had: those among them that this bot has collected or gets just before this one."""
    proof = json.loads(delivery["proof"])
    lines, version = proof.get("lines"), delivery["after_release"]
    whole = not proof.get("part")
    goes = bool(delivery["send"]) and not delivery["sent_by"]  # nobody gets the same letter through two channels
    what = kind(delivery["status"], proof)
    if what == CONFIRMED and had and had[-1]["status"] == "taken back":
        what = CORRECTED  # the bot has dropped the answer, and has to say it again
    return {k: delivery[k] for k in ("answer", "number", "person", "question", "approved", "repair", "collected", "sent_by", "ticket")} | {
        "send": goes, "kind": what, "message": delivery["message"] if goes else "",
        "old_answer": next((said for r in reversed(had) if (said := now_says(r, delivery["answered"]))), delivery["first"]),
        "new_answer": now_says(approved[-1] if whole else delivery, delivery["answered"]),  # an answer that was corrected twice since has one text that holds now
        "part": proof.get("part", ""), "lines": [str(Statement(x["page"], x["under"], x["text"])) for x in lines or []],
        "page": day_of(version) if lines is not None else "", "release": "" if lines is not None else version,
    }  # fmt: skip
