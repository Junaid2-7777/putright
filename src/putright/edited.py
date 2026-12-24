"""What a person may change in a message before it goes out: any words, but no figure. No AI model is called.

The recorded run without a server keeps the same rules in pages/recording.js, and tests/test_site.py holds the two together."""
from __future__ import annotations

import re

MONTHS = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
EVERY = r"(?:second|minute|hour|day|week|month|year"
# The same figures that the desk marks in red and blue: FIGURE in pages/common.js
FIGURE = re.compile(rf"{MONTHS} \d{{1,2}}(?:, \d{{4}})?|\d{{1,2}} {MONTHS}(?: \d{{4}})?|(?<![\w./])[$€£]?\d[\d,.]*(?:-{EVERY})\b)?(?:\s?(?:million|[KMGT]i?B|%|[KM]\b))?(?:(?: [A-Za-z][\w-]*){{0,6}}? (?:per|an?|every) (?:\d+ )?{EVERY}|user|seat)s?\b)?|\bunlimited\b", re.I | re.A)
RATE = re.compile(r" (?:per|an?|every) ((?:\d+ )?[a-z]+?)s?$", re.I | re.A)
SIZE = re.compile(r"[$€£]?([\d.,]*\d)\s?(million|K\b|M\b)?", re.I | re.A)
TIMES = {"million": 10**6, "m": 10**6, "k": 1000}
OPENS = re.compile(r"On \d{1,2} \w+ \d{4} I gave you ")
NOTE = re.compile(r"What (?:changed|was wrong|differs|is different): ")
CLAIM = re.compile(r"I compared every (?:number, unit and name|amount) in this answer with the lines above and with your question\.")
GREETING = re.compile(r"\A\s*(?:Hi|Hello|Hey|Dear|Good (?:morning|afternoon|evening))\b[^.,!\n\d]{0,40}[.,!]\s*")  # the name of the person is on no page
INSTEAD = "I compared the figures in this answer with the lines above. After that, a person changed the wording of this message."


def figures(text: str) -> dict[tuple, str]:
    """{(number, rate): the words}"""
    out = {}
    for found in FIGURE.findall(text):
        words = re.sub(r"[.,]+$", "", found)
        rate, size = RATE.search(words), SIZE.match(words)
        number = words.lower() if not size or re.search(MONTHS, words, re.I) or size[1].count(".") > 1 else float(size[1].replace(",", "")) * TIMES.get((size[2] or "").lower(), 1)
        out.setdefault((number, rate[1].lower() if rate else ""), words)
    return out


def answer(message: str) -> str:
    """The answer inside a message, without the greeting, the note on what changed and the lines of the page."""
    parts = message.split("\n\n")
    head = parts[: next((i for i, p in enumerate(parts) if p.startswith("The page, as it stood on ")), len(parts))]
    note = next((p for p in head if NOTE.match(p)), None)
    return "\n\n".join(p for i, p in enumerate(head) if p != note and not (i == 0 and OPENS.match(p)))


def moved(before: str, now: str) -> str:
    """Why these words cannot go out: a figure of the checked answer is gone, or there is one that it did not have. Nothing if they can."""
    had, has = figures(answer(before)), figures(answer(now))
    if gone := [words for figure, words in had.items() if figure not in has]:
        return f"The checked answer says {', '.join(gone)}. You may change the words around a figure, but the figure has to stay."
    if new := [words for figure, words in has.items() if figure not in had]:
        return f"The checked answer does not say {', '.join(new)}. You may change the words, but no figure may be added."
    return ""


def signed(message: str) -> str:
    """The message no longer claims a check that was made before a person changed it."""
    return CLAIM.sub(INSTEAD, message)
