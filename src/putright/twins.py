"""The same answer, given to many people. It is read once, repaired once and shown once, and each of them gets a letter that names their own day.

Twins are answers with the same question and the same words on the same version, whatever the capitals and the spaces. In code those may matter, so code is compared letter by letter."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import date

from .facts import in_words
from .outbox import without_salutation
from .pages import Pages

# What a repair is made from. An answer also keeps how long the agent took and what a second model wrote, and no two are alike in that.
MADE_FROM = ("imports", "code", "setup", "check", "added", "lines", "standing", "own_day", "parts", "unchecked", "before_the_pages", "taken_back", "by_hand", "by_person", "doubted")


def words(text: str, code: bool = False) -> str:
    return text.strip() if code else " ".join(text.split()).casefold()


def _day(answered: str) -> str:
    return in_words(date.fromisoformat(answered[:10]))


def without_day(message: str, answered: str) -> str:
    """A letter begins with the day of the answer, which is another one for each of them. A person may have put a greeting before it, to one of them by name."""
    begins, letter = f"On {_day(answered)}", without_salutation(message)
    return letter[len(begins) :] if letter.startswith(begins) else message


def for_day(text: str, written: str, theirs: str, mine: str) -> str:
    """The letter to one person as another one gets it. written: how the program wrote it. If that names no day of an answer, neither does the text, and a day in it belongs to a page."""
    return text.replace(_day(theirs), _day(mine), 1) if without_salutation(written).startswith(f"On {_day(theirs)}") else text


def _key(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


def said(answer: dict) -> tuple[str, str]:
    """The question and the answer as they are compared."""
    return words(answer["question"]), words(without_day(answer["body"], answer["answered"]), answer["check_kind"] != "pages")


def reading(answer: dict, then: Pages, now: Pages, too_soon: str) -> str:
    """Everything that a reading depends on. The pages count with their text, because a version may be made anew on its day."""
    return _key(said(answer), *(hashlib.sha256("\n".join(f"{s.page}|{s.under}|{s.text}" for s in pages.statements()).encode()).hexdigest() for pages in (then, now)), too_soon)


def state(answer: dict) -> str:
    """Two answers with the same one are in the same place: same words, same version, and the same is known about them. The first answer counts as well: a letter quotes it to whoever never heard of a correction."""
    check = json.loads(answer["check_data"])
    first = answer["original_body"] and words(answer["original_body"], answer["check_kind"] != "pages")
    return _key(said(answer), answer["source"], answer["release"], answer["check_kind"], first, {k: check[k] for k in MADE_FROM if check.get(k)})


def to_repair(answer: dict, detail: dict, before: str, after: str, note: str = "", last_told: str = "") -> str:
    """Everything that a repair depends on."""
    return _key(state(answer), {k: detail.get(k) for k in ("gone", "lines", "error")}, before, after, note, without_day(last_told, answer["answered"]))


def grouped(answers: Iterable[dict], key) -> list[list[dict]]:
    """In their order. The first of each group speaks for it."""
    found: dict = {}
    for answer in answers:
        found.setdefault(key(answer), []).append(answer)
    return list(found.values())
