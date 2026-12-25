"""One answer, held against the lines of a page by plain code alone, and what comes out of it in words for a reader. The page /try runs this in the browser of a visitor.

It holds no rule of its own. What is wrong with an answer is found by fact_gate.py, steered.py and language.py, asked in the order in which facts.py asks them about a draft of the agent.
tests/test_try.py holds the two against each other. It may import nothing but those three: the browser has Python and these files, and no package.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from itertools import combinations

from .fact_gate import (
    CODES,
    NAMES,
    NOT_ENDLESS,
    RATE,
    VALUE,
    Names,
    another_kind,
    cells,
    clash,
    dates,
    endless_rate,
    loose,
    numbers,
    rates,
    stems,
    too_early,
    wording,
)
from .language import foreign
from .steered import steered

LONGEST = 600  # letters of an answer. The gate refuses more than 110 words anyway
MOST = 3  # reasons that a reader is shown


@dataclass(frozen=True)
class Line:
    """A line of a page as pages.py cut it: a sentence group, a bullet with its heading, or a table row with its column names."""

    page: str
    says: str

    def __str__(self) -> str:
        return self.says


def refusals(answer: str, question: str, lines: list[str], every: list[Line], day: date, names: Names) -> list[str]:
    """Why this answer may not go on, in the words the agent gets. lines: those it stands on. every: all lines of that day's pages."""
    kind, endless, other = another_kind(question, lines, names), endless_rate(answer), foreign(answer)
    out = [f'they ask about "{kind}", and none of the statements speaks of old plans'] if kind else []
    out += [f'"{endless}" makes no sense: what is unlimited has no period'] if endless else []
    out += steered(answer, lines, [str(x) for x in every])
    if other:  # and then nothing that the rules make of its words means anything
        return [f"the answer is not in English ({other}), and nobody could check it"]
    return out + (loose(answer, lines, question, names) or too_early(answer, every, day, question, names))


# The reasons are written for the agent, and tell it what to do. A reader wants to know what is wrong
ORDER = re.compile(r"^(?:Do not|Say|Find|Leave|Never do|Only say|You can only|An answer only|That a page says nothing|If the pages|The message shows)\b")
PERIOD = "second|minute|hour|day|week|month|year"
WORDS = [(re.compile(said), put) for said, put in (
    (r"^(\S+) counts per .+\. Say so$", r"the line says what \1 is counted for, and the answer does not"),  # the rules name those words cut short and in the order of the alphabet
    (r"^(\S+) does not count per .+ in the statements$", r"\1 is not counted in that way in the lines"),
    (r'^no statement counts per "\d+"$', "it counts a limit for something that no line counts it for"),
    (r"\. Say (?:so|that as well)(?:, and name that statement too)?$", ", and the answer does not say so"),
    (r"\. Say from which: (.+)$", r": \1. The answer does not say so"),
    (r"^say for whom (\S+) holds\. The statement is about (.+)$", r"the answer does not say for whom \1 holds. The line is about \2"),
    (r"^the answer says only yes or no\b", "the answer is too short to be held against a line"),
    (r"\band this sentence does not say what it is in the words of that line$", "but the answer does not use its words, so plain code cannot tell that it means the same"),
    (r"\bon the page where statement \d+ says\b", "on a page that says"), (r"\bstatement \d+ says\b", "the page says"),
    (r"\bstatement(s?)\b", r"line\1"), (r"^(no line says \S+) of ", r"\1 for "), (r"\bunauthenticated\b", "people who are not signed in"),
    (rf"\bper (\d+) ({PERIOD})\b", r"per \1 \2s"),
)]  # fmt: skip
NUMBER = re.compile(r"\d[\d.,]*\d(?: ?[KM]\b)?|\d")


def plain(reason: str, answer: str, names: Names) -> str:
    """A reason of the gate for somebody who has never heard of statements: no order to the agent, and "200 pulls per 6 hours" where the rules say "200 pull per 6 hour"."""
    quotes: list[str] = []
    if reason.startswith('only one of the two denies "unlimited"'):
        return 'The page says "unlimited", and the answer denies it.' if NOT_ENDLESS.search(answer) else 'The answer says that there is no limit, and the page denies it.'
    if m := re.match(r"the number (.+) is in none of the statements", reason):  # "for a week" is 7 days to the rules, and nobody wrote a 7
        there = [f"{int(x):,}" if x.isdigit() and len(x) > 4 else x for x in m[1].split(", ") if any(numbers(y[0]) == {x} for y in NUMBER.finditer(answer))]
        return f"The number{'s' * (len(there) > 1)} {' and '.join(there)} {'are' if len(there) > 1 else 'is'} in none of the lines." if there else "It gives an amount that is in none of the lines."

    def put_away(m: re.Match) -> str:
        quotes.append(m[1] if re.search(rf"(?<!\w){re.escape(m[1])}(?!\w)", answer, re.I) else _as_typed(m[1].strip(), answer, names) or _spoken(m[1].strip(), names))
        return f'"{len(quotes) - 1}"'

    said = re.sub(r'"([^"]*)"', put_away, reason)  # what is quoted stays as it is
    for pattern, put in WORDS:
        said = pattern.sub(put, said)
    if names.brand and names.plans:  # "for Docker Personal", where the rules say "of Personal"
        said = re.sub(rf"(?<!{re.escape(names.brand[0])} )\b({'|'.join(map(re.escape, names.plans))})\b", rf"{names.brand[0]} \1", said)
    said = " ".join(x for i, x in enumerate(re.split(r"(?<=[.!?]) (?=[A-Z])", said)) if not i or not ORDER.match(x)).rstrip(". ")
    said = re.sub(r'"(\d+)"', lambda m: f'"{quotes[int(m[1])]}"', said)
    return said[:1].upper() + said[1:] + ("" if said.endswith('."') else ".")


def _as_typed(amount: str, answer: str, names: Names) -> str:
    """The words of the answer that the rules read as this amount. Whoever wrote "200 images" did not write "200 pulls", and "as often as you like" holds no "unlimited"."""
    if amount.startswith("unlimited"):
        return "" if "unlimited" in answer.lower() else "no limit"
    spots = _amount_in(answer, amount, names) if not re.search(rf"\b(?:{CODES})\b", amount) else []
    return ("at least " if amount.startswith("at least") else "") + answer[spots[0][0] : spots[0][1]] if spots else ""


def _spoken(amount: str, names: Names) -> str:
    """ "200 pull per 6 hour" as people say it."""
    units = "|".join([*map(re.escape, names.units), PERIOD])
    amount = re.sub(rf"\b(?!1 )(\d[\d.]*|unlimited) ((?!USD|EUR|GBP|INR|JPY|CHF|AUD|CAD|SGD|AED|[KMG]i?B\b)(?:{units}))\b", lambda m: f"{m[1]} {m[2][:-1] + 'ies' if m[2].endswith('ry') else m[2] + 's'}", amount)
    return re.sub(r"(?<![\w.])\d{5,}(?![\w.])", lambda m: f"{int(m[0]):,}", amount)


# A quotation mark after one of these words opens what the page says. All others open what the answer says
ON_THE_PAGE = re.compile(r"(?:the page says|statement \d+ says|the statements say|stands in|the row|what a statement denies:) $")


def wrong_words(answer: str, reasons: list[str], names: Names) -> list[tuple[int, int]]:
    """Where an editor would strike: from which letter to which. Nothing, if no single words are at fault."""
    spots: list[tuple[int, int]] = []
    token = NAMES.set(names)
    try:
        lower, often = answer.lower(), [(m, rates(m[0])) for m in RATE.finditer(answer)]
        for reason in reasons:
            if m := re.match(r"the answer says per (.+), and none of", reason):
                wrong = {rates(f"per {x}").pop() for x in m[1].split(", per ")}
                spots += [m.span() for m, found in often if found & wrong]
            quoted = [m[1] for m in re.finditer(r'"([^"]+)"', reason) if not ON_THE_PAGE.search(reason[: m.start()])]
            if m := re.match(r"the (?:number|date|answer names|answer holds) (.+?)(?: is in none|, which)", reason):
                quoted += [x for x in m[1].split(", ") if x != "a link"]
            for words in quoted[:4]:
                if there := re.search(rf"(?<!\w){re.escape(words.lower().strip(' .'))}\w*", lower):
                    spots.append(there.span())
                elif not any(found & rates(words) for m, found in often if m.span() in spots):  # if the period is at fault, the number is not
                    spots += _amount_in(answer, words, names) or _sentence_with(answer, words)
        return _joined(spots)
    finally:
        NAMES.reset(token)


def _amount_in(answer: str, words: str, names: Names) -> list[tuple[int, int]]:
    """ "100000 pull per month" where the answer has "100,000 pulls a month". Without the word for what is counted if it does not follow the number."""
    wanted = VALUE.search(words)
    if not wanted or not (found := next((m for m in NUMBER.finditer(answer) if numbers(m[0]) == {wanted[0]}), None)):
        return []
    rest, thing = answer[found.end() :], re.match(r" (?!per\b)(\w+)", words[wanted.end() :])
    end = re.match(rf"(?:[ -][\w-]+){{0,4}}? ?(?:{RATE.pattern})", rest, re.I) if rates(words) else re.match(rf" (?:(?!that\b|which\b|who\b)[\w-]+ )?(?:{names.units.get(thing[1], thing[1])})\w*", rest, re.I) if thing else None
    return [(found.start(), found.end() + (end.end() if end else 0))]


def _sentence_with(answer: str, words: str) -> list[tuple[int, int]]:
    """ "No limit applies" is read as "unlimited applies". The rules name a word that nobody wrote, so the sentence is struck in which they read it."""
    at = 0
    for part in re.split(r"(?<=[.!?;:,]) |,? (?:while|whereas|but|and) ", answer):
        at = answer.index(part, at)
        if words.split(" ")[0].lower() in wording(part).lower():
            return [(at, at + len(part.rstrip(" .!?")))]
    return []


def _joined(spots: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in sorted(set(spots)):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


def compared(answer: str, names: Names) -> bool:
    """Does it hold a number, a period, a day or the word unlimited? Without one there is little that this check can see."""
    token = NAMES.set(names)
    try:
        return bool(VALUE.search(wording(answer)) or rates(answer) or dates(answer))
    finally:
        NAMES.reset(token)


def _figures(text: str) -> set[str]:
    """Its numbers and the word unlimited, without the 6 of "per 6 hours", which stands in every row of a table."""
    return {m[0].lower() for m in VALUE.finditer(RATE.sub(" ", wording(text)))}


# Where a reason quotes the line itself, or a figure that one line gives
QUOTES_A_LINE, HAS_A_LINE = re.compile(r'(?:the page says|stands in) "([^"]+)"'), re.compile(r'^(?:the page gives )?"([\d.]+)[^"]*"')


def decides(answer: str, question: str, lines: list[str], reasons: list[str], names: Names) -> list[int]:
    """The line that bears the answer, or the one that speaks against it. Two if one is not enough, and none if no line says anything about it."""
    token = NAMES.set(names)
    try:
        if not reasons:
            if not compared(answer, names):
                return []
            near = [i for i, line in enumerate(lines) if _figures(line) & _figures(answer)] or [i for i, line in enumerate(lines) if numbers(line) & numbers(answer)]
            return next((list(some) for many in (1, 2) for some in combinations(near, many) if not loose(answer, [lines[i] for i in some], question, names)), [])
        if against := [i for i, line in enumerate(lines) if clash(answer, [line], question, names)]:
            return against[:1]
        if named := next((m[1] for r in reasons if (m := re.match(r'no statement says "[^"]+" of ([^,]+)', r))), ""):
            # "unlimited" beside "200" is no other number to the rules, but it is what the page says of these people
            about = [(len(kinds), -len(stems(line) & stems(f"{answer} {question}")), i) for i, line in enumerate(lines) if named in (kinds := {k for c in cells(line) for k in c.about}) and VALUE.search(line)]
            return [min(about)[2]] if about else []
        for reason in reasons:
            quoted, figure = QUOTES_A_LINE.search(reason), HAS_A_LINE.match(reason)
            there = [i for i, line in enumerate(lines) if quoted and quoted[1].strip() in f"{line}\n{wording(line)}"] or [i for i, line in enumerate(lines) if figure and figure[1] in _figures(line)]
            if len(there) == 1:
                return there
        return []
    finally:
        NAMES.reset(token)


ABSENT = re.compile(r"\bnone of the statements\b|\bno statement\b|\bdoes not follow\b|\bwhich the statements do not\b")


def look(answer: str, question: str, lines: list[str], every: list[Line], day: date, names: Names) -> dict:
    """passes, why: what is wrong in plain words, wrong: the letters to strike, lines: the places of the lines that decide, absent: whether it says what no line says,
    compared: whether there was anything to hold against the page."""
    answer = " ".join(answer.split())[:LONGEST]
    if not answer:
        return {"passes": False, "why": ["There is no answer to check."], "wrong": [], "lines": [], "absent": False, "compared": False, "answer": ""}
    reasons = refusals(answer, question, lines, every, day, names)
    return {
        "passes": not reasons, "why": list(dict.fromkeys(plain(r, answer, names) for r in reasons))[:MOST], "wrong": wrong_words(answer, reasons, names),
        "lines": decides(answer, question, lines, reasons, names), "absent": bool(reasons) and all(map(ABSENT.search, reasons)), "compared": compared(answer, names), "answer": answer,
    }  # fmt: skip


def reader(about: str) -> Callable[[str, str], str]:
    """For the browser: about is the file that try_it.py wrote. Gives what checks one answer to one of its questions, text in and text out, because that passes between two languages as it is."""
    given = json.loads(about)
    names = Names.of(given["names"])
    cases = {name: (c["question"], [line["says"] for line in c["lines"]], [Line(*x) for x in c["every"]], date.fromisoformat(c["day"])) for name, c in given["cases"].items()}
    return lambda case, answer: json.dumps(look(answer, *cases[case], names), ensure_ascii=False)
