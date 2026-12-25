"""What a person may change in a message before it goes out: the words, but no number and no quoted line. No AI model is called.

It catches slips and does not judge the new words, so a changed message says that a person changed it.
The recorded run without a server keeps the same rules in pages/recording.js, and tests/test_edited.py holds the two together."""
from __future__ import annotations

import re

from .letters import TOLD

MONTH = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
SPAN = "(?:second|minute|hour|day|week|month|year)"
IN_WORDS = "two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|lakh|million|crore|billion|dozen|half|twice|double|unlimited"
# The month of a date, a number with its currency, unit and span, "per hour", or a number in words
NUMBER = re.compile(rf"{MONTH}(?= \d)|(?<=\d ){MONTH}\b|(?:[$€£₹]|\bRs\.? ?)?\d[\d,.]*(?:\s?(?:%|million|billion|thousand|lakhs?|crores?|[KMGT]i?B|[KM])(?!\w))?(?:[ -]{SPAN}s?\b)?|\b(?:per|an?|every|each)[ -]{SPAN}\b|\b(?:{IN_WORDS})\b", re.I | re.A)
QUOTED = re.compile(r">|(?:The page|Before that)\b.*:$")
OPENS = re.compile(rf"{TOLD.pattern}|On \d{{1,2}} \w+ \d{{4}} (?:I|we) gave you ")  # the letters of today, and those of older versions
NOTE = re.compile(r"What (?:changed|was wrong|differs|is different): ")
GREETING = re.compile(r"^(?:Hi|Hello|Hey|Dear|Good (?:morning|afternoon|evening))(?: [A-Z][\w'’-]*){0,3}[.,!]\s*", re.M)  # the name of the person is on no page
CLAIM = re.compile(r"\b(I|[Ww]e|A program) compared every\b")
ALL_THREE = re.compile(r", a second AI model read it( for missing conditions)?, and a person approved this message\.")  # how a correction ends, today and in older letters
BY_HAND = "A person changed the wording of this message."


def quoted(message: str) -> list[str]:
    """The lines of the pages, and the lines that say which page they are from."""
    return [line.strip() for line in message.split("\n") if QUOTED.match(line)]


def old_words(message: str) -> list[str]:
    """What the letter says that the person was told."""
    return TOLD.findall(message)


def numbers(message: str) -> list[tuple[str, str]]:
    """Every number outside the quoted lines, in its order: (what is compared, how it is written)."""
    text, out = "\n".join(line for line in message.split("\n") if not QUOTED.match(line)), []
    for found in NUMBER.findall(text):
        words = re.sub(r"[.,\s]+$", "", found)
        key = re.sub(r"^(?:per|an?|every|each)[ -]|[,\s-]", "", words.lower())
        out.append((re.sub(rf"({SPAN})s$", r"\1", key), words))
    return out


def answer(message: str) -> str:
    """What a message says before the lines of the page, without the greeting, "On 5 March 2025 I told you" with the old answer, and the note on what changed."""
    parts = GREETING.sub("", message).split("\n\n")
    parts = parts[next((i for i, p in enumerate(parts[:2]) if OPENS.match(p)), 0) :]  # the greeting of a service may be any words
    head = parts[: next((i for i, p in enumerate(parts) if p.startswith("The page, as it stood on ")), len(parts))]
    return OPENS.sub("", "\n\n".join(p for p in head if not NOTE.match(p)), count=1)


def moved(before: str, now: str) -> str:
    """Why these words cannot go out: a quoted line or a number is not what it was. Nothing if they can."""
    if quoted(before) != quoted(now):
        return "The wording may be changed, but the lines from the page must stay exactly as they were published."
    if old_words(before) != old_words(now):
        return "The wording may be changed, but the old answer has to be quoted as it was."
    had, has = numbers(before), numbers(now)
    keys, more = lambda these: [key for key, _ in these], lambda a, b: ", ".join({key: words for key, words in a if keys(a).count(key) > keys(b).count(key)}.values())
    if keys(had) == keys(has):
        return ""
    if gone := more(had, has):
        return f"You took out {gone}. You may change the words around a number, but the number has to stay."
    if new := more(has, had):
        return f"You added {new}. You may change the words, but no number may be added."
    return "The numbers have to stay in their order, or one may end up beside the wrong thing."


def signed(message: str) -> str:
    """A check that came before the change is not claimed for the new words."""
    said = CLAIM.sub(lambda m: f"Before a person changed the wording of this message, {'a program' if m[1] == 'A program' else m[1]} compared every", message)
    said = ALL_THREE.sub(lambda m: f", and a second AI model read it{m[1] or ''}. The person who changed it approved it as it is now.", said)
    return said if said != message else f"{message.rstrip()}\n\n{BY_HAND}"
