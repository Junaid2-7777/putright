"""What the pages said on the day of an old answer, held against what they say today. No model is asked here.

A letter may say that something changed, or is gone, only if this file finds it in the stored pages: it stood there then, and it stands on no page now.
It may call only those passages of the old answer out of date that the pages of today do not bear out.
Whatever cannot be read off the pages counts as not found."""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import date

from .fact_gate import (
    CLAUSE,
    DATE,
    LEFT_OUT,
    NAMES,
    NEGATES,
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
TWO = re.compile(r",? (?:and|or) (?:separately )?(?!\d)|, (?!\d)| \(")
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
COMPARED = re.compile(
    r"\b(?:larger|bigger|higher|greater|smaller|lower|fewer|less|cheaper|shorter|stricter|looser|up|down"
    r"|rose|fell|raised|lowered|increased|decreased|reduced|doubled|halved)\b", re.I)  # fmt: skip
CONDITION = re.compile(r"\b(?:if|only|unless|except\w*|until|without|requires?|must)\b", re.I)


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


def _with_its_figures(text: str, lines: Sequence[str], plans: frozenset[str], names: Names | None) -> list[str]:
    """The lines that give every figure of the text, for these plans or for everybody."""
    theirs = [x for x in lines if not (kinds := _plans(x)) or not plans or kinds & plans]
    return [x for x in theirs if bears(text, [x], "", names) and not gone_amounts(text, [x], names)]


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
    """Does the figure in a quotation such as "Projects: up to 5 GB" still stand on a page, in a cell of its own? Then at most the heading above it is gone."""
    cells = [x.strip(" .") for line in today for x in re.split(r": |(?<=\.) |, ", line)]
    return any(re.search(r"\d", x) and _literally(x, cells) for x in words.split(": "))


def _was_there(once: str, told: str, then: Sequence[str], today: Sequence[str], plans: frozenset[str], names: Names | None) -> bool:
    """Did the older pages say this, and does none of today's? What stands in quotation marks has to be there word for word.
    The same figure may stand there today for another thing. Then its line has fewer words of what the person was told.
    "The pull allowance and the start date" may stand on two lines."""
    if quotes := QUOTED.findall(once):
        return all(_literally(x, then) and not _literally(x, today) and not _only_moved(x, today) for x in quotes)
    if _has_figure(once):
        words, (had, has) = _content(once) | _content(told), (_with_its_figures(once, lines, plans, names) for lines in (then, today))
        found = bool(had) and (not has or _shared(words, has) < _shared(words, had) or _only_an_end(once, had, today))
    elif numbers(once):
        found = any(_holds(once, line) for line in then) and not any(_holds(once, line) for line in today)
    else:
        found = _enough(_content(once), then) and not _enough(_content(once), today)
    halves = [] if found else TWO.split(once, maxsplit=1)
    return found or len(halves) == 2 and all(_content(x) and _was_there(x, told, then, today, plans, names) for x in halves)


def _is_there(now: str, new: str, then: Sequence[str], today: Sequence[str], plans: frozenset[str], names: Names | None, news: bool) -> bool:
    """Do the pages of today say this, in one line or in two? news: nothing beside it says what is gone, so the older pages must not have said it as well."""
    if quotes := QUOTED.findall(now):
        return all(_literally(x, today) and not (news and _literally(x, then)) for x in quotes)
    words = _content(now)
    if _has_figure(now):
        has, had = (_with_its_figures(now, lines, plans, names) for lines in (today, then))
        found = bool(has) and not (news and had and _shared(words | _content(new), had) >= _shared(words | _content(new), has))
    else:
        has, had = ([x for x in lines if numbers(now) <= numbers(x)] for lines in (today, then))
        found = len(words) > 1 and _enough(words, has) and not (news and _shared(words, had) >= _shared(words, has))
    halves = [] if found else TWO.split(now, maxsplit=1)
    return found or len(halves) == 2 and all(_content(x) and _is_there(x, new, then, today, plans, names, news) for x in halves)


def _two_sides(piece: str) -> tuple[str, str]:
    """What it says of before, and what it says of today.
    "The credit is now $5 a month instead of $1" is "The credit is now $1 a month" and "The credit is now $5 a month"."""
    if m := FROM_TO.search(piece):
        return piece[: m.start()] + m[1], piece[: m.start()] + piece[m.end() :]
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
    It goes by figures and by words in quotation marks, because other words prove nothing. "It is gone after 30 days" may be a rule of today."""
    with _in_the_words_of(names):
        for piece in (x for sentence in SENTENCE.split(text) for x in PIECE.split(sentence)) if then else ():
            once = _two_sides(piece)[0] if ONCE.search(piece) else ""
            if quotes := QUOTED.findall(once):
                wrong = any(bool(WORDING.search(piece)) if _literally(x, today) else not _literally(x, then) for x in quotes)
            else:
                either = [*then, *today]
                wrong = bool(gone_amounts(once, either, names)) or not numbers(once) <= {x for line in either for x in numbers(line)}
            if wrong:
                return piece.strip(" .")
    return ""


def said_so(text: str, then: Sequence[str], names: Names | None = None) -> bool:
    """Did the older pages say this, in one line or in a few? A line that gives a figure for the same thing says it in whatever words.
    Without a figure half of the words have to stand there, and so they do for a denial:
    that a limit "does not apply to live streams" is not said by a line that only gives the limit."""
    def says(part: str, lines: list[str]) -> bool:
        words, denies, figure = _content(part), bool(NEGATES.search(part)), _has_figure(part)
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


def as_sentence(passage: str) -> str:
    """Run together, a passage that still holds would fall with the next one. So each is one sentence, however it was cut out of the answer."""
    text = re.sub(r"[.!?] ", "; ", passage.rstrip(" ,;:"))
    return text if re.search(r"[.!?]$", text) else f"{text}."


def out_of_date(passages: Sequence[str], gone: Sequence[str], today: Sequence[str], question: str = "", names: Names | None = None) -> list[int]:
    """Which passages of an old answer the pages of today do not bear out any more. gone: the lines that the pages have no more."""
    alone = [as_sentence(x) for x in passages]
    found = set(outdated(" ".join(alone), list(today), list(gone), question, names))
    with _in_the_words_of(names):
        return [i for i, x in enumerate(alone) if i in found or without_another(x, "", list(today), names, list(gone)) or _only_an_end(x, gone, today)]


def _still_says(passage: str, then: Sequence[str], today: Sequence[str]) -> bool:
    """A passage without an amount: does a page of today say as much of it as the older pages did? Words that the bot had from elsewhere stand on neither."""
    words, denies = _content(passage), lambda text: bool(NEGATES.search(text))
    then, today = ([x for x in lines if numbers(passage) <= numbers(x)] for lines in (then, today))
    line = max(then, key=lambda x: len(words & _content(x)), default="")
    held = words & _content(line)
    return len(held) > 1 and denies(line) == denies(passage) and any(held <= _content(x) and denies(x) == denies(line) for x in today)


def only_more(passages: Sequence[str], new: str, now: Sequence[str], gone: Sequence[str], then: Sequence[str], today: Sequence[str],
              question: str = "", names: Names | None = None) -> bool:  # fmt: skip
    """Does all that this person was told still hold, and does the new answer only add to it or word it anew? Then there is nothing to write to them about.
    now: the lines of the new answer. A figure or a day that the older pages did not give may matter, and so may a new condition on what they were told.
    Then this says no, and a model is asked."""
    told = " ".join(map(as_sentence, passages))
    if not told or out_of_date(passages, gone, today, question, names) or clash(told, [*now, new], question, names):
        return False
    with _in_the_words_of(names):
        for x in passages:
            if not _has_figure(x):
                if not _still_says(x, then, today):
                    return False
                continue
            was, now_is = (_closest(_content(x), _with_its_figures(x, lines, _plans(x), names)) or list(lines) for lines in (then, today))
            if not bears(x, list(today), question, names) or narrower(x, was, now_is, question, names):
                return False
        if gone_amounts(new, list(then), names) or set(dates(new)) - {day for line in then for day in dates(line)}:
            return False
        words = _content(told)
        their_figure = lambda x: set(gone_amounts(x, [], names)) - set(gone_amounts(x, [told], names))  # noqa: E731
        conditions = lambda texts: {x.lower() for text in texts for x in CONDITION.findall(text)}  # noqa: E731
        about = [x for x in SENTENCE.split(new) if len(words & _content(x)) > 1 or their_figure(x)]
        return not conditions(about) - conditions([told, *(x for x in then if len(words & _content(x)) > 1)])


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
