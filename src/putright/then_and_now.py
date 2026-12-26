"""What the pages said on the day of an old answer, held against what they say today. No model is asked here.

A letter may say that something changed, or is gone, only if this file finds it in the stored pages: it stood there then, and it stands on no page now.
It may call only those passages of the old answer out of date that the pages of today do not bear out.
Whatever cannot be read off the pages counts as not found."""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from math import isclose

from .fact_gate import (
    CLAUSE,
    DATE,
    KILOBYTES,
    LEFT_OUT,
    NAMES,
    NEGATES,
    SECONDS,
    Claim,
    Names,
    bears,
    claims,
    clash,
    dates,
    gone_amounts,
    loosely,
    nameless,
    narrower,
    numbers,
    outdated,
    rates,
    stems,
    who,
    without_another,
    wording,
)
from .pages import FOLDER, Pages, day_of, time_of

SENTENCE = re.compile(r"(?<=[.!?]) ")
PIECE = re.compile(  # a colon in a quotation parts nothing
    r"""; |: (?=[^"”]*(?:["“][^"”]*["”][^"”]*)*$)|, (?:and|but|while|whereas) """
    r"""|(?<=[a-z]) (?:while|whereas|but) | and (?=(?:it |they )?(?:is|are) now\b)""")  # fmt: skip
QUOTED = re.compile(r"(?<!\w)[\"“'‘]([^\"“”\n]{2,}?)[\"”'’](?!\w)")
# "It is $5 instead of $1", "$5 (was $1)" and "$5, not $1": today's figure comes first, and the old one after these words
IN_PLACE_OF = re.compile(
    r",? \(?(?:instead of|rather than|in place of|up from|down from|replac(?:es|ing))\b|, (?:and )?not (?=[^,;.]*\d)"
    r"| \((?:was|were|before|previously|formerly|not)\b:?", re.I)  # fmt: skip
# An amount as a note gives it: "$5", "100 pulls", "5 to 10 minutes", and the number itself and how often as its two groups
AMOUNT = re.compile(
    r"([$€£₹]?\d(?:[\d.,]*\d)?(?: ?(?:to|-|–) ?\d+)?|\bunlimited\b)(?: ?[KMGT]i?B\b)?"
    r"(?:[ -](?!(?:per|an?|each|every|as|of|for|and|or|with|to|in|on|at|from|after|before|is|are)\b)[a-z]+)?"
    r"((?:/| per | an? | each | every )(?:\d+ )?(?:second|minute|hour|day|week|month|year)s?\b)?", re.I)  # fmt: skip
TWO = re.compile(r",? (?:and|or) (?:separately )?(?!\d)|, (?!\d)| \(|(?<=[a-z]) and (?=\d)")  # "900 requests and 20 days", but not "between 5 and 10 minutes"
REPLACED_BY = re.compile(r" (?:is|are|was|were|has been|have been) replaced (?:by|with) ", re.I)
FROM_TO = re.compile(r"\bfrom ([^,;]*?\d[^,;]*?) to (?=[^,;]*?\d)", re.I)
# The whole piece speaks of what the page said once. "The limit was raised to 10" does not
ONCE = re.compile(
    rf"{LEFT_OUT.pattern}|\b(?:no longer|not any ?more|gone|removed|dropped|disappeared|used to|previously|formerly"
    r"|pages? (?:said|gave|listed|stated|named|had)"
    r"|(?:was|were)(?! (?:\w+ )?(?:raised|lowered|increased|reduced|changed|cut|moved|added)))\b", re.I)  # fmt: skip
# Words that say how something changed and not what, and those that stand in every sentence
FRAME = stems("""page pages line lines figure figures number numbers wording word words sentence row section text answer answers
    say says said tell told give gives gave given state states stated list lists listed name names named show shows mention mentions mentioned
    now today new newly old earlier former formerly previous previously before longer instead rather than gone removed dropped replaced replaces
    plan plans subject still also only just used there here which its their was were been will would should does did more
    the this that these those they them you your our and for with from may can has have had are""")
WORDING = re.compile(r"\b(?:pages?|lines?|wording|words?|phrases?|text|headings?)\b", re.I)
SAID_ONCE = re.compile(r"\bpages? (?:no longer|used to|once) (?:say|state|name|mention|describe|list|give|note|explain)s?\b", re.I)
COMPARED = re.compile(
    r"\b(?:larger|bigger|higher|greater|smaller|lower|fewer|less|cheaper|shorter|stricter|looser|up|down"
    r"|rose|fell|raised|lowered|increased|decreased|reduced|doubled|halved)\b", re.I)  # fmt: skip
# Words that may limit what was said before, turn it round or put an end to it
MAY_LIMIT = re.compile(
    rf"{NEGATES.pattern}|\b(?:if|only|unless|except\w*|until|when|while|once|before|after|requires?|required|must|instead|rather|gone|removed|dropped|replaced|former\w*"
    r"|previous\w*|used to|longer|subject|different)\b", re.I)  # fmt: skip
GOES_ON = re.compile(r"(?:It|This|That|These|Those|They|Both|Then|There)\b")
SAYS_NOTHING = stems("get gets getting receive receives offer offers provide provides describe describes described")  # verbs that only carry what comes after them
MEASURES = stems("""per millisecond milliseconds second seconds minute minutes hour hours day days week weeks month months monthly year years yearly
    dollar dollars percent""")
SAME_AS_BEFORE = re.compile(r"\b(?:unchanged|reworded|rephrased)\b", re.I)
NOTHING_ASKED = re.compile(r"\bno (?:[\w-]+ ){1,3}(?:is |are )?(?:required|needed|necessary)\b", re.I)


@contextmanager
def _in_the_words_of(names: Names | None) -> Iterator[None]:
    token = NAMES.set(names or Names())
    try:
        yield
    finally:
        NAMES.reset(token)


def lines_of(pages: Pages | None) -> list[str]:
    return [str(s) for s in pages.statements()] if pages else []


def _older(pages: Pages) -> list[Pages]:
    """The versions stored before this one, oldest first."""
    at = lambda version: (day_of(version), time_of(version))  # noqa: E731
    found = [d.name.replace("-", ".") for d in pages.folder.iterdir() if d.is_dir() and FOLDER.fullmatch(d.name)] if pages.folder.is_dir() else []
    return [replace(pages, version=v) for v in sorted(found, key=at) if at(v) < at(pages.version.replace("-", "."))]


def ever_before(pages: Pages) -> list[str]:
    """Every line of every version stored before this one."""
    return list(dict.fromkeys(line for older in _older(pages) for line in lines_of(older)))


def on_the_day(day: date | None, pages: Pages) -> list[str]:
    """The lines a person could read on that day: those of the last version stored by then. None if the first copy is later."""
    return lines_of(next((older for older in reversed(_older(pages)) if day and older.day <= day), None))


def _content(text: str) -> set[str]:
    """The words that say what a text is about, without the names of plans. wording() writes "free" before the name of the free plan."""
    text, free = wording(text), re.escape(NAMES.get().free or "Free")
    return stems(nameless(re.sub(rf"\bfree (?={free}\b)", "", text))) - FRAME


def _plans(text: str) -> frozenset[str]:
    return frozenset().union(*(kinds for *_, kinds in who(wording(text))))


def _claims(text: str) -> list[Claim]:
    """The amounts of a kind that the gate can compare: with a unit, or of a thing that this service counts."""
    every, counted = [claim for clause in CLAUSE.split(wording(loosely(text))) for claim in claims(clause)], [name for name, _ in NAMES.get().counted]
    return [x for x in every if x.unit or x.noun in counted or x.value == "unlimited"]


def _has_figure(text: str) -> bool:
    return bool(_claims(text) or dates(text))


def _shared(words: set[str], lines: Sequence[str]) -> int:
    return max((len(words & _content(line)) for line in lines), default=0)


def _with_its_figures(text: str, lines: Sequence[str], plans: frozenset[str], names: Names | None, about: set[str] = frozenset()) -> list[str]:
    """The lines that give every figure of the text, for these plans or for everybody.
    about: what the figure is for, if the text is as bare as "It now says 256 KB". The row says "Log data per request: 256 KB", and the text need not repeat that."""
    theirs = [x for x in lines if not (kinds := _plans(x)) or not plans or kinds & plans]
    found = [x for x in theirs if bears(text, [x], "", names) and not gone_amounts(text, [x], names)]
    if found or not about - MEASURES or _content(text) - MEASURES or rates(text) or not _claims(text):
        return found
    return _about_it(about, frozenset(), [x for x in theirs if not gone_amounts(text, [x], names)])


def _about_it(words: set[str], plans: frozenset[str], lines: Sequence[str]) -> list[str]:
    """Those of the lines that give a figure for the thing itself. "200 ms" may stand in an example of a bill, and the note speaks of a start-up time.
    A note without a word of its own, such as "The page said 900 requests per hour", goes by the figure."""
    own = words - MEASURES
    return [x for x in lines if own & _content(x) or plans and plans & _plans(x)] if own else list(lines)


def _on_the_same_side(text: str, lines: Sequence[str]) -> list[str]:
    """Those of the lines with a word of the text that deny something if the text does, and nothing if it does not.
    "Unused credit rolls over" is not said by "Unused credit does not roll over". A long line is judged by its clause with most of the words."""
    words, denies = _content(text), bool(NEGATES.search(text))
    clause = lambda line: max(re.split(r"(?<=[.!?;:]) |, ", line), key=lambda x: len(words & _content(x)))  # noqa: E731
    return [x for x in lines if words & _content(x) and bool(NEGATES.search(clause(x))) is denies]


def _enough(words: set[str], lines: Sequence[str]) -> bool:
    """Does one of the lines have these words? All of them if they are few, and else most of them: whoever writes about a page has words of their own."""
    return bool(words) and _shared(words, lines) >= (len(words) if len(words) < 3 else 0.6 * len(words))


def _holds(text: str, line: str) -> bool:
    """Does the line say this, if no amount is in it that the gate can compare?
    "12 guests" has to stand there beside half of the words, and without a number all of them do."""
    words, figures = _content(text), numbers(text)
    shared = len(words & _content(line))
    return figures <= numbers(line) and shared * 2 >= len(words) > 0 if figures else 0 < len(words) == shared


def _literally(words: str, lines: Sequence[str]) -> bool:
    flat = lambda text: " ".join(re.sub(r"[*_`\"“”'‘’]", "", text).lower().split())  # noqa: E731
    return any(flat(words) in flat(line) for line in lines)


def _only_moved(words: str, today: Sequence[str]) -> bool:
    """Does the figure in a quotation such as "Shelves: up to 8 GB" still stand on a page, in a cell of its own? Then at most the heading above it is gone."""
    cells = [x.strip(" .") for line in today for x in re.split(r": |(?<=\.) |, ", line)]
    return any(re.search(r"\d", x) and _literally(x, cells) for x in words.split(": "))


def _was_there(once: str, told: str, then: Sequence[str], today: Sequence[str], plans: frozenset[str], names: Names | None) -> bool:
    """Did the older pages say this, and does none of today's? What stands in quotation marks has to be there word for word.
    The same figure may stand there today for another thing. Then its line has fewer words of what the person was told.
    "The pull allowance and the start date" may stand on two lines."""
    if quotes := QUOTED.findall(once):
        return all(_literally(x, then) and not _literally(x, today) and not _only_moved(x, today) for x in quotes)
    if _has_figure(once):
        words, (had, has) = _content(once) | _content(told), (_with_its_figures(once, lines, plans, names, _content(told)) for lines in (then, today))
        had = _about_it(_content(once) - MEASURES or words, plans, had)
        found = bool(had) and (not has or _shared(words, has) < _shared(words, had) or _only_an_end(once, had, today))
    elif numbers(once):
        found = any(_holds(once, line) for line in then) and not any(_holds(once, line) for line in today)
    else:
        found = _enough(_content(once), _on_the_same_side(once, then)) and not _enough(_content(once), _on_the_same_side(once, today))
    halves = [] if found else TWO.split(once, maxsplit=1)
    return found or len(halves) == 2 and all((_content(x) or _has_figure(x)) and _was_there(x, told, then, today, plans, names) for x in halves)


def _is_there(now: str, new: str, then: Sequence[str], today: Sequence[str], plans: frozenset[str], names: Names | None, news: bool) -> bool:
    """Do the pages of today say this, in one line or in two? news: nothing beside it says what is gone, so the older pages must not have said it as well."""
    if quotes := QUOTED.findall(now):
        return all(_literally(x, today) and not (news and _literally(x, then)) for x in quotes)
    words = _content(now)
    if _has_figure(now):
        has, had = (_with_its_figures(now, lines, plans, names, _content(new)) for lines in (today, then))
        found = bool(has) and not (news and had and _shared(words | _content(new), had) >= _shared(words | _content(new), has))
    else:
        has, had = (_on_the_same_side(now, [x for x in lines if numbers(now) <= numbers(x)]) for lines in (today, then))
        found = len(words) > 1 and _enough(words, has) and not (news and _shared(words, had) >= _shared(words, has))
    halves = [] if found else TWO.split(now, maxsplit=1)
    return found or len(halves) == 2 and all((_content(x) or _has_figure(x)) and _is_there(x, new, then, today, plans, names, news) for x in halves)


def _two_sides(piece: str) -> tuple[str, str]:
    """What it says of before, and what it says of today.
    "The credit is now $5 a month instead of $1" is "The credit is now $1 a month" and "The credit is now $5 a month"."""
    piece = COMPARED.sub(" ", piece) if re.search(r"\d", piece) else piece  # with two figures beside it, "doubled" or "fell" says nothing more
    if m := FROM_TO.search(piece):
        unit = AMOUNT.match(piece, m.end())
        unit = piece[m.end() + len(unit[1]) : unit.end()] if unit and re.fullmatch(r"[\d.,]*\d", m[1].strip()) else ""  # "from 20 to 14 days"
        return piece[: m.start()] + m[1] + unit, piece[: m.start()] + piece[m.end() :]
    if m := REPLACED_BY.search(piece):
        return piece[: m.start()], piece[m.end() :]
    if m := IN_PLACE_OF.search(piece):
        now, once = piece[: m.start()], piece[m.end() :].strip(" ).")
        figure = (DATE if DATE.search(once) else AMOUNT).search(now) if re.search(r"\d", once) else None
        if not figure:
            return once, now
        if AMOUNT.fullmatch(once) and AMOUNT.fullmatch(once)[1] == once:  # "$5 a month instead of $1", and the $1 is a month too
            once += figure[0][len(figure[1]) :]
        rest = "" if AMOUNT.search(once)[2] else re.sub(r" \([^)]*\)", "", now[figure.end() :])
        return f"{now[: figure.start()]}{once}{rest}", now
    return (ONCE.sub(" ", piece), "") if ONCE.search(piece) else ("", piece)


def borne_out(note: str, told: str, new: str, then: Sequence[str], today: Sequence[str], names: Names | None = None) -> bool:
    """Do the stored pages show the change that this note tells of? What it says of before has to stand on the older pages and on none of today,
    and what it says of now on the pages of today. A part that only says how things are now has to be news.
    told, new: the old answer and the new one. They name the plan if the note does not."""
    found = False
    with _in_the_words_of(names):
        plans = _plans(note) or _plans(f"{told}\n{new}")
        sentences = [[x for x in PIECE.split(s) if re.search(r"\w", x)] for s in SENTENCE.split(note.strip())]
        says_what_is_gone = any(_content(_two_sides(x)[0]) for pieces in sentences for x in pieces)
        for pieces in sentences:
            goes_on = found and bool(pieces) and bool(re.match(r"(?:It|They|The pages?) (?:now|no longer)\b", pieces[0]))  # "It now says $5."
            for piece in pieces:
                once, now = _two_sides(piece)
                says = [bool(QUOTED.search(x) or _has_figure(x) or _content(x)) for x in (once, now)]
                if not any(says) and goes_on:
                    continue  # "It no longer does."
                if not any(says) or COMPARED.search(piece) and not re.search(r"\d", piece):  # "larger than before" gives nothing to look up
                    return False
                if says[0] and not _was_there(once, told, then, today, plans, names):
                    return False
                if says[1] and not _is_there(now, new, then, today, plans, names, news=not says_what_is_gone):
                    return False
                found = True
    return found


def never_so(text: str, then: Sequence[str], today: Sequence[str], names: Names | None = None) -> str:
    """The first part of a text that calls something gone which no older page said, or says that a page has lost words which it still has.
    It goes by figures and by words in quotation marks. Other words count only where the text speaks of a page: "It is gone after 30 days" may be a rule of today."""
    with _in_the_words_of(names):
        for piece in (x for sentence in SENTENCE.split(text) for x in PIECE.split(sentence)) if then else ():
            once = _two_sides(piece)[0] if ONCE.search(piece) else ""
            if quotes := QUOTED.findall(once):
                wrong = any(bool(WORDING.search(piece)) if _literally(x, today) else not _literally(x, then) for x in quotes)
            else:
                either = [*then, *today]
                wrong = bool(gone_amounts(once, either, names)) or not numbers(once) <= {x for line in either for x in numbers(line)}
                halves = (TWO.split(once) if numbers(once) else [once]) if SAID_ONCE.search(piece) else []  # "no longer give 1200 seconds or name the code for it"
                wrong = wrong or any(_content(x) and not numbers(x) and not _enough(_content(x), then) for x in halves)
            if wrong:
                return piece.strip(" .")
    return ""


def said_so(text: str, then: Sequence[str], names: Names | None = None) -> bool:
    """Did the older pages say this, in one line or in a few? A line that gives a figure for the same thing says it in whatever words.
    Without a figure half of the words have to stand there, and so they do for a denial:
    that a limit "does not apply to live streams" is not said by a line that only gives the limit."""
    def says(part: str, lines: list[str]) -> bool:
        words, denies, figure = _content(part), bool(NEGATES.search(part)), _has_figure(part)
        lines = lines if figure else _on_the_same_side(part, lines)  # "guests may not edit" does not say that they may
        there = words & set().union(*map(_content, lines))
        enough = figure and not denies or len(there) * 2 >= len(words)
        return enough and any(NEGATES.search(x) for x in lines) >= denies and (not figure or bears(part, lines, "", names))

    with _in_the_words_of(names):
        parts = [x for x in SENTENCE.split(text) if _content(x) and not re.fullmatch(r"(?:Yes|No)\W*", x)]
        return all(any(says(part, some) for some in (*([x] for x in then), list(then))) for part in parts)


def _closest(words: set[str], lines: Sequence[str]) -> list[str]:
    """Those of the lines that share the most words."""
    most = _shared(words, lines)
    return [x for x in lines if len(words & _content(x)) == most]


def _only_an_end(text: str, gone: Sequence[str], today: Sequence[str]) -> bool:
    """Was a figure the whole rule once, and is it only one end of a range today? "10 minutes" does not hold any more beside "5 to 10 minutes"."""
    for claim in (x for x in _claims(text) if x.unit and x.value != "unlimited"):
        value = re.escape(claim.value)
        ranged = re.compile(rf"(?<![\w.])(?:[\d.]+ ?(?:[-–]|to|and) ?{value}|{value} ?(?:[-–]|to) ?[\d.]+)(?![\w.])")
        gives = lambda line, claim=claim: any((x.value, x.unit) == (claim.value, claim.unit) for x in _claims(line))  # noqa: E731
        alone = lambda line, ranged=ranged, value=value: re.search(rf"(?<![\w.]){value}(?![\w.])", ranged.sub(" ", wording(loosely(line))))  # noqa: E731
        had, has = ([bool(alone(line)) for line in _closest(_content(text), [x for x in lines if gives(x)])] for lines in (gone, today))
        if any(had) and has and not any(has):
            return True
    return False


def _a_bare_number_left(text: str, gone: Sequence[str], today: Sequence[str]) -> bool:
    """Has a number without a unit gone, as the 1,000 in "50 requests on Free and 1,000 on Hobby"? The gate compares only the 50.
    It counts as gone if a line that is gone gave it with two words of the text beside it, and the lines of today that have two of them give other numbers."""
    own, counted = _content(text) - MEASURES, {claim.value for claim in _claims(text)}
    beside = lambda n, lines: max((len(own & _content(x)) for x in lines if n in numbers(x)), default=0)  # noqa: E731
    return _shared(own, today) > 1 and any(beside(n, gone) > 1 and beside(n, today) < 2 for n in numbers(DATE.sub(" ", text)) - counted)


# A setting, as the pages and the answers write it: SERVER_WORKER_AMOUNT
SETTING = r"(?<![\w$/.-])[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![\w-])"
CODE_BLOCK = re.compile(r"```[^\n]*\n(.*?)(?:```|\Z)", re.S)
NEW_ITEM = re.compile(r"\n\s*(?:\n\s*|(?=(?:[-*>#]|\d+[.)])\s))")  # a blank line, or the next point of a list. Any other line may go on in the middle of a sentence
A_NUMBER = r"(?P<number>\d(?:[\d,]*\d)?(?:\.\d+)?)(?: ?(?P<unit>[A-Za-z]+))?\b"
DEFAULT = re.compile(rf"\b[Dd]efault(?:s|ing)?(?: value| setting)?(?: (?:of|for) (?P<own>{SETTING}))?(?: is| of| to|:)?(?: now)? *[(=]? *{A_NUMBER}")
SET_TO = re.compile(rf"(?: (?:is |are )?(?:currently )?set to |=){A_NUMBER}")
OFF = r"(?:no longer|deprecated|removed|renamed|replaced|superseded|retired|discontinued|obsolete)"
FOR_SOME = re.compile(r"(?:^|(?<=[.;:] ))For (?!example|instance|more\b|all\b|every|each|any\b|most\b|the best)([^,.;:]{3,40}), (?=\S)")


SHORT = {"s": "second", "sec": "second", "m": "minute", "min": "minute", "h": "hour", "hr": "hour", "ms": "millisecond"} | {x.lower(): x for x in (*SECONDS, *KILOBYTES)}


def points(text: str) -> list[str]:
    """The sentences of an answer one by one, in the order in which they stand there: a point of a list is one, and so is each line of code."""
    out: list[str] = []
    for i, part in enumerate(CODE_BLOCK.split(text)):
        for x in part.split("\n") if i % 2 else NEW_ITEM.split(f"\n{part}"):
            out += [" ".join(x.split())] if i % 2 else SENTENCE.split(re.sub(r"^(?:(?:[-*>#]+|\d+[.)])\s+)+", "", " ".join(x.split())))
    return [x for x in out if re.search(r"\w", x)]


def _names_in(text: str, names: Names | None) -> list[str]:
    """What a text calls by a name that a page can drop: a setting, a command between backticks, and a plan of this service.
    Not a file: many a file is there although no page speaks of it any more."""
    code = [x for x in re.findall(r"`([^`\n]{3,60})`", CODE_BLOCK.sub(" ", text)) if re.fullmatch(r"[a-z][\w.-]+(?: [\w./:@-]+)+", x)]
    plans = [x for x in (*names.plans, *names.paid) if re.search(rf"(?<![\w-]){re.escape(x)}(?![\w-])", text)] if names else []
    return list(dict.fromkeys([*re.findall(SETTING, text), *code, *plans]))


def dropped(text: str, then: Sequence[str], today: Sequence[str], names: Names | None = None) -> list[tuple[str, str]]:
    """The names in an old answer that stand on no page any more, and those that a page calls replaced or no longer in use, each with the sentence that says so.
    Whoever goes by such an answer sets something that nothing reads. Not if the answer says so itself, as our own letters do."""
    out = []
    for name in _names_in(text, names):
        plan = re.escape(name.lower()) if names and name in (*names.plans, *names.paid) else ""
        its = rf"(?:{re.escape(name)}|{plan.upper()}|{plan} (?:plan|tier|subscription)s?)" if plan else re.escape(name)  # a page may write "PRO" or "the pro plan"
        here = re.compile(rf"(?<![\w-]){its}(?![\w-])")
        says = [(line, x) for line in today if here.search(line) for x in SENTENCE.split(line) if here.search(x)]
        gap = rf"\W+(?:(?!replaces\b|{SETTING})\w+\W+|(?:and|or) {SETTING}\W+)"
        before = rf"\b(?:replac(?:es|ed(?! by| with)|ing)|supersed(?:es|ing)|renamed from|formerly|former)\W+(?:\w+\W+){{0,3}}?{here.pattern}"
        after = rf"{here.pattern}(?:{gap}{{0,3}}?(?:is|are|was|were|been|now) {OFF}|{gap}?(?:no longer|has no effect)|\W*\({OFF})\b"
        off = re.compile(rf"{before}|{after}|\bno longer names? [^.;]*?{here.pattern}", re.I if name.islower() else 0)
        if all(off.search(x) for x in points(text) if here.search(x)):
            continue
        if not says:
            out += [(name, "")] if any(here.search(line) for line in then) else []
        elif all(off.search(x) and not re.search(r"\bstill\b", x) for _, x in says):
            out.append((name, says[0][0]))
    return out


A_WORD = re.compile(r"[$€£₹]?\w+(?:['’-]\w+|[.,]\d+)*")
# What follows a passage that ends in a figure and still belongs to it: "to 15 minutes", "GB", "%", "per month"
REST_OF_A_FIGURE = re.compile(
    r"(?: ?(?:to|-|–) ?[$€£₹]?\d(?:[\d.,]*\d)?)?(?: ?%|[ -]?(?:percent|[KMGT]i?B|ms|(?:milli)?seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b)?"
    r"(?:(?:/| per | an? | each | every )(?:\d+ )?(?:second|minute|hour|day|week|month|year)s?\b)?", re.I)  # fmt: skip
TURNS = re.compile(rf"{NEGATES.pattern}|n['’]t\b|\b(?:only|unless)\b", re.I)
A_NEW_CLAUSE = re.compile(r"[.!?;:] |\n|, (?:and|but|while|so) |\b(?:Yes|No), ")


def widened(text: str, start: int, end: int) -> tuple[int, int]:
    """Where a passage of an answer begins and ends, with what it cannot lose: the rest of its first and last word, the rest of its last figure, and a "not" that stands before it in the same clause.
    "$1" out of "$1.50" and "included in Hobby" out of "not included in Hobby" say what nobody was told."""
    cut = [m.span() for m in A_WORD.finditer(text)]
    start, end = next((a for a, b in cut if a < start < b), start), next((b for a, b in cut if a < end < b), end)
    if end and text[end - 1].isdigit():
        end = REST_OF_A_FIGURE.match(text, end).end()
    clause = max((m.end() for m in A_NEW_CLAUSE.finditer(text[:start])), default=0)
    return clause if TURNS.search(text[clause:start]) else start, end


def with_its_name(passage: str, whole: str) -> str:
    """The passage with what it cannot lose, and from the name of its setting on, if that stands right before it: "**POOL_SIZE**: This sets ... The default is 30."
    The model that looked for the facts often copies only what comes after the name."""
    if (at := whole.find(passage)) < 0:
        return passage
    start, end = widened(whole, at, at + len(passage))
    before = None if re.search(SETTING, whole[start:end]) else re.search(rf"[*`]*{SETTING}[*`]*:?[*`]* *$", whole[:start])
    return whole[before.start() if before else start : end]


def first_that_says(name: str, line: str) -> str:
    """The sentence of a line that names this, with the heading of the line left out."""
    return next((x for x in SENTENCE.split(line) if name in x), line)


def _with_unit(m: re.Match) -> str:
    """The number of a default with its unit, if that is one of time or of size: "20 minute", "5 GB", and "30" for "30 connections"."""
    unit = (m["unit"] or "").lower()
    return f"{m['number']} {SHORT.get(unit) or SHORT.get(unit.removesuffix('s'), '')}".strip()


def _same_value(one: str, other: str) -> bool:
    """Is it the same default? A page gives 60000 for a setting in milliseconds or 10485760 for one in bytes, and an answer says 60 seconds or 10 MB.
    Without a unit on either side only the same number will do. Some count 1000 bytes as a kilobyte, and some 1024."""
    (a, unit), (b, its) = ((float(number.replace(",", "")), unit) for number, _, unit in (one.partition(" "), other.partition(" ")))
    if unit and its:
        size = SECONDS if unit in SECONDS else KILOBYTES
        return its in size and isclose(a * size[unit], b * size[its], rel_tol=0 if size is SECONDS else 0.1)
    if its:
        a, unit, b = b, its, a
    if unit in SECONDS:
        return b in (a, a * SECONDS[unit], a * SECONDS[unit] * 1000)
    return a == b or bool(unit) and any(isclose(a * KILOBYTES[unit] * per, b, rel_tol=0.1) for per in (1, 1000))


def _defaults(text: str, also: re.Pattern | None = None) -> list[tuple[str, re.Match]]:
    """The settings of which a text gives the default, each with the place of the number: the setting that "default of" names, or the one named last before it in the same paragraph,
    or else the first one after it in the same sentence."""
    out = []
    for m in sorted([*DEFAULT.finditer(text), *(also.finditer(text) if also else ())], key=lambda m: m.start()):
        before = re.findall(SETTING, NEW_ITEM.split(text[: m.start()])[-1])
        after = re.search(SETTING, re.split(r"[.!?;] |\n", text[m.end() :])[0])
        if name := m.groupdict().get("own") or (before[-1] if before else after and after[0]):
            out.append((name, m))
    return out


def _given_defaults(lines: Sequence[str], some: Iterable[str]) -> dict[str, list[str]]:
    """The defaults that these lines give for some settings."""
    out: dict[str, list[str]] = {}
    for line in lines:
        for name, m in _defaults(line) if "efault" in line and any(x in line for x in some) else ():
            out.setdefault(name, []).append(_with_unit(m))
    return out


def as_default(figure: str, answer: str) -> bool:
    """Does the answer give this figure as a default, in another unit or in none? For a setting in milliseconds 60000 is one minute."""
    m = re.fullmatch(A_NUMBER, figure)
    return bool(m) and any(_same_value(_with_unit(m), _with_unit(x)) for _, x in _defaults(answer.replace("`", "")))


def other_defaults(text: str, today: Sequence[str]) -> list[tuple[str, str, str]]:
    """The defaults in an old answer for which the pages of today give another number, with what the answer said: ("WORKFLOW_MAX_EXECUTION_TIME", "20 minute", "3600").
    A table gives no unit beside such a number, so the gate has nothing to compare it with. The name of the setting ties the two."""
    found = [(name, _with_unit(m)) for name, m in _defaults(text.replace("`", ""))]
    now = _given_defaults(today, {name for name, _ in found})
    return list(dict.fromkeys((name, said, now[name][0]) for name, said in found if len(set(now.get(name, []))) == 1 and not _same_value(said, now[name][0])))


def defaults_changed(text: str, then: Sequence[str], today: Sequence[str]) -> list[tuple[str, str, str]]:
    """Those of them that an older page gave as the answer did, with the number of that page: the newest, and one that is written like the number of today, because nobody compares 20 minutes with 3600."""
    other = other_defaults(text, today)
    was = _given_defaults(then, {name for name, *_ in other})
    alike = lambda x, now: x.partition(" ")[2] == now.partition(" ")[2]  # noqa: E731
    return [(name, max(same, key=lambda x: alike(x, now)), now) for name, said, now in other if (same := [x for x in reversed(was.get(name, [])) if _same_value(said, x)])]


def _row_of(name: str, value: str, pages: Pages) -> list[dict]:
    return [s.line() for s in pages.statements() if value in _given_defaults([str(s)], [name]).get(name, [])][:1]


def rows_that_gave(changed: Sequence[tuple[str, str, str]], pages: Pages) -> list[dict]:
    """The newest older lines that gave these defaults."""
    rows = ([_row_of(name, was, older) for older in reversed(_older(pages))] for name, was, _ in changed)
    return [line for some in rows for line in next(filter(None, some), [])]


def rows_that_give(changed: Sequence[tuple[str, str, str]], pages: Pages) -> list[dict]:
    return [line for name, _, now in changed for line in _row_of(name, now, pages)]


def by_default(changed: Sequence[tuple[str, str, str]]) -> str:
    """The sentence on what changed, from the two rows of the page alone."""
    said = lambda x: x if " " not in x or x.split()[0] == "1" or x.split()[1] in KILOBYTES else f"{x}s"  # noqa: E731
    was, now = (" and ".join(f"{said(x[i])} as the default of {x[0]}" if i == 1 else said(x[i]) for x in changed[:2]) for i in (1, 2))
    return f"The page gave {was}. It now gives {now}." if changed else ""


def without_held_defaults(text: str, today: Sequence[str]) -> str:
    """The text without the defaults that the pages of today still give for the same setting. "30 connections" is not gone because the page now has a 30 in one cell and the word "connections" in the next."""
    text = text.replace("`", "")
    found = _defaults(text, SET_TO)
    now = _given_defaults(today, {name for name, _ in found})
    for name, m in reversed(found):
        if any(_same_value(_with_unit(m), x) for x in now.get(name, [])):
            again = re.match(rf" ?[(/,] ?(?:(?:i\.e\.|that is|or),? )?{A_NUMBER}\)?", text[m.end() :])  # "60000 ms (60 seconds)", "60000 ms, i.e., 60 seconds"
            end = m.end() + (again.end() if again and _same_value(_with_unit(m), _with_unit(again)) else 0)
            text = f"{text[: m.start()]} {text[end:]}"
    return text


def only_for_some(text: str, then: Sequence[str], today: Sequence[str], names: Names | None = None) -> tuple[str, str]:
    """For whom a rule of the old answer holds today, if it once held for everybody, and the sentence that says so: "sync workers", because the page says "For sync workers, use ..." now.
    Nothing if the text says so itself."""
    with _in_the_words_of(names):
        figures, words = numbers(text), _content(text)
        gives = lambda lines: [x for line in lines if all(n in line for n in figures) for x in SENTENCE.split(line) if figures <= numbers(x) and len(words & _content(x)) > 1]  # noqa: E731
        has = [(x, FOR_SOME.search(x)) for x in gives(today)] if figures else []
        if not has or not all(m for _, m in has) or all(_content(m[1]) <= stems(text) for _, m in has):
            return "", ""
        return (has[0][1][1], has[0][0][has[0][1].start() :].strip()) if any(not FOR_SOME.search(x) for x in gives(then)) else ("", "")


def left_unsaid(told: str, answer: str, then: Sequence[str], today: Sequence[str], names: Names | None = None) -> str:
    """What the new answer does not put right by itself, in sentences that need no model: another default, and a rule that holds for some only.
    A letter that quotes the old words and goes on about something else leaves the customer alone with them."""
    out = [by_default([x for x in defaults_changed(told, then, today) if x[0] not in answer])]
    for x in points(told):
        some, says = only_for_some(x, then, today, names)
        if some and not stems(some) - stems(x) <= stems(answer):
            out.append(f'The page says today: "{says.rstrip(".")}."')
    return " ".join(filter(None, dict.fromkeys(out)))


def as_sentence(passage: str) -> str:
    """Run together, a passage that still holds would fall with the next one. So each is one sentence, however it was cut out of the answer."""
    text = re.sub(r"[.!?] ", "; ", passage.rstrip(" ,;:"))
    return text if re.search(r"[.!?]$", text) else f"{text}."


def by_name(passage: str, then: Sequence[str], today: Sequence[str], names: Names | None = None) -> bool:
    """Does it hold a name that is gone, another default than the pages give for that setting today, or a rule that holds for some only now?"""
    return bool(dropped(passage, then, today, names) or other_defaults(passage, today) or only_for_some(passage, then, today, names)[0])


def out_of_date(passages: Sequence[str], gone: Sequence[str], today: Sequence[str], question: str = "", names: Names | None = None, older: Sequence[str] = ()) -> list[int]:
    """Which passages of an old answer the pages of today do not bear out any more. gone: the lines that the pages have no more. older: all lines of the versions before this one."""
    alone = [as_sentence(without_held_defaults(x, today)) for x in passages]
    found = set(outdated(" ".join(alone), list(today), list(gone), question, names))
    found -= {i for i, x in enumerate(alone) if x != as_sentence(passages[i].replace("`", "")) and not numbers(x)}  # all it had to compare was a default, and that still stands
    with _in_the_words_of(names):
        found |= {i for i, x in enumerate(alone) if without_another(x, "", list(today), names, list(gone)) or _only_an_end(x, gone, today) or _a_bare_number_left(x, gone, today)}
    return [i for i, x in enumerate(passages) if i in found or by_name(x, [*older, *gone], today, names)]


def _still_says(passage: str, then: Sequence[str], today: Sequence[str]) -> bool:
    """A passage without an amount: does a page of today say as much of it as the older pages did, and for the same plans? Words that the bot had from elsewhere stand on neither."""
    words, denies = _content(passage), lambda text: bool(NEGATES.search(text))
    then, today = ([x for x in lines if numbers(passage) <= numbers(x)] for lines in (then, today))
    line = max(then, key=lambda x: len(words & _content(x)), default="")
    held, plans = words & _content(line), (frozenset(), _plans(line))
    return len(held) > 1 and denies(line) == denies(passage) and any(held <= _content(x) and denies(x) == denies(line) and _plans(x) in plans for x in today)


def _says_more(told: str, new: str, then: Sequence[str], question: str, names: Names | None) -> bool:
    """Does the new answer say anything of the thing they were told about that neither they nor the older pages had: another word, number or plan, or a word that may limit it?
    Such a word may be harmless, as in "for guests and friends", or cost them money, as in "$20 per seat". Plain code cannot tell the two apart."""
    words, theirs = _content(told), lambda x: set(gone_amounts(x, [], names)) - set(gone_amounts(x, [told], names))
    on_it = lambda x: len(words & _content(x)) >= min(2, len(words))  # noqa: E731
    limits = lambda x: MAY_LIMIT.search(x) or _plans(x) or numbers(x)  # noqa: E731
    # "The wording is gone" and "a reworded description": what they were told holds all the same, or nobody would ask here
    of_the_page = lambda x: LEFT_OUT.search(x) or WORDING.search(x) and ONCE.search(x) or SAME_AS_BEFORE.search(x) and not limits(x)  # noqa: E731
    about: list[str] = []
    for x in SENTENCE.split(new):
        if on_it(x) or theirs(x) or about and GOES_ON.match(x):
            about += [NOTHING_ASKED.sub(" ", y) for y in PIECE.split(x) if not of_the_page(y)]
    kinds = (lambda x: _content(x) - SAYS_NOTHING, _plans, numbers, lambda x: {w.lower() for w in MAY_LIMIT.findall(x)})
    return any(set().union(*map(found, about)) - set().union(*map(found, [told, question, *filter(on_it, then)])) for found in kinds)


def _reworded(passage: str, then: Sequence[str], today: Sequence[str]) -> list[str]:
    """The sentences of today that say this passage, if the pages have lost the sentence that said it. The new answer may have left out what is new in them: "for a fee"."""
    had, has = (_closest(_content(passage), [x for line in lines for x in SENTENCE.split(line) if numbers(passage) <= numbers(x)]) for lines in (then, today))
    bare = lambda lines: {x.split(": ", 1)[-1] for x in lines}  # noqa: E731  the same sentence under another heading
    return [] if bare(had) & bare(has) else has


def only_more(passages: Sequence[str], new: str, now: Sequence[str], gone: Sequence[str], then: Sequence[str], today: Sequence[str],
              question: str = "", names: Names | None = None, note: str = "") -> bool:  # fmt: skip
    """Does all that this person was told still hold, and does the new answer word it anew or add something about another thing? Then there is nothing to write to them about.
    now: the lines of the new answer. A figure or a day that the older pages did not give may matter, and so may any new word about what they were told.
    Then this says no, and a model is asked. note: what the agent says has changed. If it tells of more than the answer does, that counts as well."""
    told = " ".join(map(as_sentence, passages))
    if not told or out_of_date(passages, gone, today, question, names, then) or clash(without_held_defaults(told, today), [*now, new], question, names):
        return False
    defaults_apart = [without_held_defaults(x, today) for x in passages]
    with _in_the_words_of(names):
        for x in defaults_apart:
            if not _has_figure(x):
                if not _still_says(x, then, today):
                    return False
                continue
            was, now_is = (_closest(_content(x), _with_its_figures(x, lines, _plans(x), names)) or list(lines) for lines in (then, today))
            if not bears(x, list(today), question, names) or narrower(x, was, now_is, question, names):
                return False
        if gone_amounts(new, list(then), names) or set(dates(new)) - {day for line in then for day in dates(line)}:
            return False
        new = f"{new.rstrip()} {note}"
        others = [x for x, rest in zip(passages, defaults_apart, strict=True) if numbers(x) == numbers(rest)]  # the row of a setting was compared by its name
        return not (_says_more(told, new, then, question, names) or any(_says_more(x, line, then, question, names) for x in others for line in _reworded(x, then, today)))


MOVE = re.compile(
    r"\b(?:switch|mov|chang|downgrad|upgrad|subscrib|go|goes|return)\w*(?: \w+){0,2}? (?:to|onto|on|for)"
    r"(?: (?:the|a|an|your|our))?(?: free)? $", re.I)  # fmt: skip
A_CHOICE = re.compile(r"(?: plan)? (?:option|choice|button)s?\b", re.I)
SHUT = re.compile(rf"{NEGATES.pattern}|\b(?:missing|removed|disabled|hidden|gr[ae]yed out)\b", re.I)
BY_ITSELF = re.compile(r"\b(?:by itself|on its own|automatically)\b", re.I)


def ways(text: str, names: Names | None = None) -> dict[str, bool]:
    """The plans that a text says one can move to, and those of which it says that one cannot: {"Free": False} for "There is no Free option"."""
    out: dict[str, bool] = {}
    with _in_the_words_of(names):
        for piece in (x for sentence in SENTENCE.split(text) for x in re.split(r"; |, ", wording(sentence))):
            for start, end, kinds in who(piece):
                if len(kinds) == 1 and (MOVE.search(piece[:start]) or A_CHOICE.match(piece[end:])) and not BY_ITSELF.search(piece):
                    plan, is_open = next(iter(kinds)), not SHUT.search(piece[:start])
                    out[plan] = is_open or out.get(plan, False)
    return out


def turned_round(passage: str, today: Sequence[str], names: Names | None = None) -> str:
    """The line of today that opens a way which this passage calls closed, or closes one that it calls open, unless another line agrees with the passage."""
    said = ways(passage, names)
    there = [(line, found) for line in today if said and (found := ways(line, names))]
    turned = [plan for plan, is_open in said.items() if not any(found.get(plan) is is_open for _, found in there)]
    return next((line for plan in turned for line, found in there if plan in found), "")


def step_left_out(answer: str, lines: Sequence[str], today: Sequence[str], names: Names | None = None) -> str:
    """The sentence of a cited line that names a later step, if the answer gives the step before it alone: "switch to the Free plan, then redeploy".
    What a page puts after "then" is a step, and so is the same word after an "and"."""
    steps = {m[1] for line in today for m in re.finditer(r"(?:,|\band) then ([a-z]{4,})\b", line)} - {"they", "this", "that", "your", "there", "have", "will"}
    mine, said = ways(answer, names), stems(answer)
    for sentence in (x for line in lines for x in SENTENCE.split(line)) if steps and mine else ():
        later = re.search(rf"(?:, then|\band then|\band) ({'|'.join(sorted(steps))})\b", sentence)
        if later and not stems(later[1]) <= said and any(is_open and mine.get(plan) for plan, is_open in ways(sentence[: later.start()], names).items()):
            return sentence.strip()
    return ""


def what_is_new(answer: str, told: str, names: Names | None = None) -> str:
    """The part of the new answer that gives a figure which the old one did not: best one of the kind and for the time that the old one gave.
    "$5 each month" is new to somebody who was told of $1 each month and of a grant of $5.
    If the part does not name its plan, the last one named stands before it."""
    figure = lambda claim: (claim.value, claim.unit or claim.noun, claim.direct)  # noqa: E731
    best, found, plan = 0, "", ""
    with _in_the_words_of(names):
        had = {figure(claim) for claim in _claims(told)}
        for piece in re.split(r"(?<=[.!?;]) |, (?:(?:and|but|while) )?| and (?=(?:it|you|your|the) )", answer):
            new = {figure(claim) for claim in _claims(piece)} - had
            fits = max((3 if any(x[1:] == y[1:] for y in had) else 2 if any(x[1] == y[1] for y in had) else 1 for x in new), default=0)
            named = who(wording(piece))
            if fits > best:
                best, found = fits, piece if named or not plan else f"{plan}: {piece}"
            plan = wording(piece)[named[-1][0] : named[-1][1]] if named else plan
    return found.strip(" .;")
