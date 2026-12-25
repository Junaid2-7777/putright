"""What a person may change in a message before it goes out: the words, but no number, no quoted line, and none of the few words that turn a sentence around. No AI model is called.

It catches slips and does not judge the new words, so a changed message says that a person changed it. Whether a sentence still means the same is for that person to read.
The recorded run without a server keeps the same rules in pages/recording.js, and tests/test_edited.py holds the two together."""
from __future__ import annotations

import re

from .fact_gate import Names
from .letters import NOT_ANY_MORE, TOLD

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
DENIES = r"\b(?:not|no|never|none|neither|nor|without|nothing|nobody|cannot|unless|except|lacks?|loses?|lost)\b|n['’]t\b"
TURNS = rf"\b(?:anything but|far from|almost|nearly|hardly|barely|scarcely|rarely|seldom|den(?:y|ies|ied)|refused?|stop(?:s|ped)?|false|untrue)\b|{DENIES}"  # a text that a person writes anew is held against DENIES alone, because a page says "refused" of a single request
WEAKENS = r"\b(?:miss(?:es|ed|ing)? out|so[- ]called|(?:only|just) (?:some|certain))\b"  # counted apart, or one of these could stand in for a "no" that was taken out
COSTS = r"\b(?:pay(?:s|ing)?|buy(?:s|ing)?|costs?|charge[sd]?|billed|fees?)\b"
MONEY = r"[$€£₹]|\b(?:USD|EUR|GBP|INR|Rs)\b"
FIGURE = rf"(?=\s+(?:[$€£₹]\s?)?(?:\d|(?:{IN_WORDS})\b))"
# Whom and how much a sentence is about. What stands first is looked for first, so that "not signed in" is not taken for "signed in"
SIDES = {
    "signed out": r"\b(?:unauthenticated|(?:not|never) (?:signed|logged) in|(?:signed|logged) out|anonymous(?:ly)?)\b", "signed in": r"\b(?:authenticated|(?:signed|logged) in)\b",
    "at most": rf"\b(?:up to|at most|no more than|not more than|a maximum of){FIGURE}", "at least": rf"\b(?:at least|no less than|no fewer than|a minimum of){FIGURE}",
    "more than": rf"\b(?:more than|over|above|beyond){FIGURE}", "fewer than": rf"\b(?:fewer than|less than|under|below){FIGURE}",
}  # fmt: skip
USED_TO = r"\bused\s+to\b"
IS_USED_TO = r"\b((?:is|are|be|been|being|was|were|gets?|got)(?: (?:only|also|now|not|never|still|always|often|then|being|\w+ly))?)\s+used\s+to\b"  # "a token is used to sign in" says nothing of an earlier time
TENSES = {"now": r"\b(?:is|are|has|have)\b", "then": rf"\b(?:was|were|had)\b|{USED_TO}", "later": r"\b(?:will|shall|going to)\b"}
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
    out = []
    for found in NUMBER.findall(_own(message)):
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


def _own(message: str) -> str:
    return "\n".join(line for line in message.split("\n") if not QUOTED.match(line))


def _sides(text: str) -> tuple[dict[str, str], str]:
    """{whom or how much it is about: the words for it}, and the text without them."""
    found = {}
    for side, words in SIDES.items():
        if some := re.findall(words, text, re.I):
            found[side] = some[-1]
        text = re.sub(words, " ", text, flags=re.I)
    return found, text


def _counted(text: str, names: Names) -> list[tuple[str, str]]:
    return [(thing, m) for thing, words in names.counted for m in re.findall(rf"\b(?:{words})\b", text, re.I)]


def _beside_numbers(text: str, names: Names) -> list[tuple[str, str]]:
    """(what it counts, the word for it) of every number and of every "unlimited", from the three words after it."""
    return [next(iter(_counted(after, names)), ("", "")) for after in re.findall(r"(?:\d[\d,.]*|\bunlimited\b)(?=((?:\s+[\w-]+){0,3}))", text, re.A | re.I)]


def turned(before: str, now: str, names: Names) -> str:
    """Why these words cannot go out although every number stands: a denial, another user, another bound, a price, another time or another plan. Nothing if they can.
    These are the words by which a true sentence becomes a false one with a single stroke. It is a list and not a reader, so it says nothing about the rest."""
    for rely in ("it.", "that part."):
        if NOT_ANY_MORE + rely in before and NOT_ANY_MORE + rely not in now:
            return f"This letter takes an answer back, so “{NOT_ANY_MORE}{rely}” has to stay in it."
    (had, rest), (has, left) = _sides(_own(before)), _sides(_own(now))
    for a, b, did in ((had, has, "took out"), (has, had, "added")):
        if other := next((words for side, words in a.items() if side not in b), ""):
            return f"You {did} “{other}”. You may change the words, but not whom or how much they are about."
    for kind in (TURNS, WEAKENS):
        a, b = re.findall(kind, rest, re.I), re.findall(kind, left, re.I)
        if len(a) == len(b):
            continue
        some, others = ([w.lower() for w in words] for words in sorted((a, b), key=len, reverse=True))
        return f"You {'took out' if len(a) > len(b) else 'added'} “{next(w for w in some if some.count(w) > others.count(w))}”, and that can turn a sentence around. You may change the words, but not what they deny."
    if (price := re.search(COSTS, left, re.I)) and not re.search(rf"{COSTS}|{MONEY}", rest, re.I):
        return f"You added “{price[0]}”. You may change the words, but not what something costs."
    bodies = [re.sub(IS_USED_TO, r"\1", "\n\n".join(p for p in text.split("\n\n") if not TOLD.search(p)), flags=re.I) for text in (rest, left)]  # the first paragraph only says that we are sorry
    times = [{t: re.findall(words, body, re.I) for t, words in TENSES.items()} for body in bodies]
    if len(times[1]["now"]) < len(times[0]["now"]) and (other := next((times[1][t][-1] for t in ("then", "later") if len(times[1][t]) > len(times[0][t])), "")):
        return f"You wrote “{other}” where it said “{times[0]['now'][-1]}”. You may change the words, but not from when to when they hold."
    (used, past), (uses, still) = ([len(re.findall(words, body, re.I)) for words in (USED_TO, r"\b(?:was|were|had|said)\b")] for body in bodies)
    if uses - used > max(0, past - still):  # "the page said 40" may become "the page used to say 40"
        return "You added “used to”. You may change the words, but not from when to when they hold."
    more = lambda a, b: list(dict(sorted((key, words) for key, words in a if [k for k, _ in a].count(key) > [k for k, _ in b].count(key))).values())  # noqa: E731
    plans = [[(p, p) for p in re.findall(rf"\b(?:{'|'.join(map(re.escape, names.plans))})\b", text)] if names.plans else [] for text in (rest, left)]
    known = dict(_counted(rest, names))
    if another := [*more(plans[1], plans[0]), *{thing: words for thing, words in _counted(left, names) if thing not in known}.values()]:
        return f"You added {', '.join(another)}. You may change the words, but not which plan or which limit they are about."
    first, then = _beside_numbers(rest, names), _beside_numbers(left, names)
    if gone := next((words for (thing, words), (now_, _) in zip(first, then, strict=False) if thing and thing != now_), ""):
        return f"You took out {gone}. You may change the words, but not what a number counts."
    return ""


def signed(message: str) -> str:
    """A check that came before the change is not claimed for the new words."""
    said = CLAIM.sub(lambda m: f"Before a person changed the wording of this message, {'a program' if m[1] == 'A program' else m[1]} compared every", message)
    said = ALL_THREE.sub(lambda m: f", and a second AI model read it{m[1] or ''}. The person who changed it approved it as it is now.", said)
    return said if said != message else f"{message.rstrip()}\n\n{BY_HAND}"
