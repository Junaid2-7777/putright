"""The gate for answers without code. It holds no model.

It takes an answer apart, clause by clause, and looks for the statement behind each number: about the same plan, in the same unit, at the same
rate, under the same condition. What it cannot find is a reason to refuse the answer. It knows words, not meaning, so it can be fooled by a claim
that holds no number, unit, day or name: a second model and a person come after it. How often it is fooled is in evidence/fact-attacks.json.
"""
from __future__ import annotations

import re
import unicodedata
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from functools import cached_property

ONES = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 1)}
TENS = {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
SIZES = {"dozen": 12, "hundred": 100, "thousand": 1000, "k": 1000, "million": 1000000, "m": 1000000}
SPELLED = "|".join([*ONES, *TENS, "dozen", "hundred", "thousand", "million"])
VALUE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?|\bunlimited\b", re.I)
TIMES = "second|minute|hour|day|week|month|year"
RATE = re.compile(rf"(?:\b(?:per|every|each|in|within|over)\b|/|\ban?\b(?! *\d))[ -]*(\d+)?[ -]*({TIMES})s?\b", re.I)
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|january|february|april|june|july|august|september|october|november|december"
DATE = re.compile(rf"\b(?:(\d+)(?:st|nd|rd|th)? (?:of )?)?({MONTHS})\b(?: (\d{{1,2}})(?:st|nd|rd|th)?\b)?(?:,? (\d{{4}}))?")
UNITS = {"user": "users?|members?|seats?|people", **{x: x for x in ("KB", "MB", "GB", "TB")}, **{x: f"{x}s?" for x in TIMES.split("|")}}

# Different words for one thing. Texts are compared after these replacements, made in this order.
SAME = [(re.compile(pattern, re.I), put) for pattern, put in [
    (r"n['’]t\b|(?<=can)not\b", " not"),
    (r"\b(?:not|without|no|never) (?:\w+ )?(?:sign\w*|log\w*)[ -]?in\b|\b(?:without|no) (?:an? )?(?:\w+ )?account\b|\banonymous\w*|\bnot authenticated\b", "unauthenticated"),
    (r"\b(?:no|not \w+) more than\b", "up to"),
    (r"\b(?:no|without|not have)(?: an?| any)? ((?:[\w-]+ ){0,6}?)(?:limits?|restrictions?)\b", r"unlimited \1"),
    (r"\blimits? (?:are|is) removed\b|\bnot limited\b", "unlimited"),
    (r"\b(hour|week|month|year)ly\b", r"per \1"),
    (r"\bdaily\b", "per day"),
    (r"\bquarterly\b|\b(?:per|a|every|each) quarter\b", "per 3 months"),
    (r"\bfortnight\b", "2 weeks"),
    (r"(?<=\d)\s?h(?:rs?)?\b", " hours"),
    (r"/hr?\b", "/hour"),
    (r"/mo\b", "/month"),
    (r"\s?(?:%|\bper ?cent\b)", "%"),
    (r"\bIPs?\b(?! address)", "IP address"),
    (r"\b(?:roll|carry|carried)[ -]?over\b", "rollover"),
]]  # fmt: skip


@dataclass(frozen=True)
class Names:
    """The words of one service. Without them the gate still ties every number to its unit, its rate and its condition, but not to a plan."""

    brand: tuple[str, ...] = ()  # words that may stand before a plan's name and say nothing by themselves
    plans: tuple[str, ...] = ()
    paid: tuple[str, ...] = ()
    free: str = ""  # the plan people mean by "the free plan"
    counted: tuple[tuple[str, str], ...] = ()  # what the limits count, and the words for it

    @classmethod
    def of(cls, words: dict) -> Names:
        return cls(*(tuple(words.get(k, ())) for k in ("brand", "plans", "paid")), words.get("free", ""), tuple(words.get("counted", {}).items()))

    @cached_property
    def branded(self) -> str:
        return f"(?:(?:{'|'.join(map(re.escape, self.brand))}) )?" if self.brand else ""

    @cached_property
    def units(self) -> dict[str, str]:
        return dict(self.counted) | UNITS

    @cached_property
    def same(self) -> list:
        plans, kind = "|".join(map(re.escape, self.plans)), r"(?:plan|subscription|account|tier|user)s?\b"
        own = [(rf"\b{self.branded}(?:{plans})(?= {kind})" + (rf"|\b(?:{'|'.join(map(re.escape, self.brand))}) (?:{plans})\b" if self.brand else ""), lambda m: m[0].title())] if plans else []
        own += [(rf"\bfree (?={kind})", f"free {self.free} ")] if self.free else []
        return SAME[:2] + [(re.compile(pattern, re.I), put) for pattern, put in own] + SAME[2:]

    @cached_property
    def who(self) -> list:
        """Whom a text is about, by the names on the pages."""
        every, paid = frozenset(self.plans), frozenset(self.paid)
        found = [*((rf"\b{re.escape(plan)}\b", frozenset({plan})) for plan in sorted(every)), (r"(?i)\bunauthenticated\b", frozenset({"unauthenticated"}))]
        if every:
            found += [(rf"(?i)\bpaid {self.branded}(?:plan|subscription|account|tier|user)s?\b", paid), (r"(?i)\b(?:all|every|any|each) (?:plan|subscription|account)s?\b", every)]
            found += [(r"(?i)\b(?:all users|every user|everyone|everybody|anyone)\b(?! (?:with|on|who)\b)", every | {"unauthenticated"})]
        return [(re.compile(pattern), kinds) for pattern, kinds in found]

    @cached_property
    def claims(self) -> list:
        free = rf"\bfree\b(?! {self.branded}{self.free})" if self.free else r"\bfree\b"
        only = rf"\b(?:only|just|exclusively)(?= (?:\w+ ){{0,3}}(?:{'|'.join([*map(re.escape, self.plans), 'unauthenticated'])})\b)"
        return [(re.compile(said, re.I), needs) for said, needs in [(free, r"\bfree\b|\bno .{0,20}(?:charge|fee|cost)"), *CLAIMS, (only, r"\b(?:only|just|exclusively)\b")]]


NAMES: ContextVar[Names] = ContextVar("the words of the service whose answer is being checked", default=Names())  # noqa: B039

# Claims without a number. A sentence about the same plan has to say it in the second words, or in the same ones where those are empty.
CLAIMS = [
    (r"\b(?:costs?|charge[ds]?|bill(?:ed|s)?|fees?|pays?)\b", r"\b(?:cost|charge|bill|fee|pay)"),
    (r"\b(?:discontinued|retired|cancell?ed|no longer (?:available|offered|sold))\b", r"discontinued|retired|cancell?ed|no longer"),
    (r"\b(?:refund|reimburse|compensat|guarantee|promise)\w*", ""),
    (r"\b(?:twice|thrice|half|double|triple|quadruple)\w*|\btimes (?:as|more)\b|\w+fold\b|\bthe same (?=(?:as|for|on|with|amount|number|limit)\b)|\bthe same(?=[.,;]|$)", ""),
]  # fmt: skip
WEIGHED = re.compile(r"\b(?:not|no|if|when|over|above|beyond|exceed\w*|under|below|within|more|less|instead|before|until|yet)\b", re.I)  # a number from the question may stand beside these
BEGINS = re.compile(r"\b(?:start|begin|takes? effect|comes? into force|as of|effective|(?:apply|applies|valid|in force) from)", re.I)
ENDS = re.compile(r"\b(?:until|before|ends?|expires?|between)\b", re.I)
FLOOR = re.compile(r"\b(?:at least|a minimum of|no less than|no fewer than|(?:allow|give|get|include|offer)s? (?:you )?(?:more than|over)) $", re.I)
STARTING = re.compile(rf"(?:^|: )(?:Starting|As of|From) (?:{DATE.pattern})")
OLD, EXAMPLE = re.compile(r"\b(?:legacy|old)\b", re.I), re.compile(r"\b(?:previous|above|following|this) example\b", re.I)
CLAUSE = re.compile(r"(?<=[.!?;:]) |,? (?:while|whereas|but)\b ")
LINK = re.compile(r"https?://|www\.|\w\.(?:com|io|org|net|dev|sh|co|app)\b|\bdot (?:com|io|org|net|dev)\b", re.I)


def figures(text: str) -> str:
    """The text with every number in one form: 1M, 1,000,000, "a million", 1e6 and full-width digits all become 1000000."""

    def spelled(m: re.Match) -> str:
        whole = part = 0
        for word in re.findall(r"[a-z]+", m[0].lower()):
            if word in ("thousand", "million"):
                whole, part = whole + (part or 1) * SIZES[word], 0
            else:
                part = (part or 1) * SIZES[word] if word in SIZES else part + (ONES | TENS).get(word, 0)
        return str(whole + part)

    def written(m: re.Match) -> str:
        value = float(re.sub(r"[.,_'](?=\d{3}(?!\d))", "", m[1]) + (m[2] or "")) * SIZES.get((m[3] or "").lower(), 1)
        return f"{value:g}" if value < 1e5 else str(int(value))

    text = "".join(c if c.isascii() or not c.isnumeric() else f"{unicodedata.numeric(c):g}" if c.isdecimal() else f" {unicodedata.numeric(c):g}" for c in text)
    text = re.sub(r"(?<![\w.])(\d+(?:[.,_']\d{3}(?!\d))*)(\.\d+|e\+?\d\b)?(?:[ -]?(k|m|thousand|million|hundred|dozen)\b)?", written, text, flags=re.I)
    text = re.sub(r"\b(?:no|any|each|every|this|that|the|more than) one\b|\bone\b(?: (?:of|more|thing)\b|(?! \w))", " ", text, flags=re.I)  # nothing is counted here
    return re.sub(rf"\b(?:{SPELLED})(?:(?:[ -]|(?<=hundred) and |(?<=thousand) and )(?:{SPELLED}))*\b", spelled, text, flags=re.I)


def wording(text: str) -> str:
    text = figures(text)
    for pattern, put in NAMES.get().same:
        text = pattern.sub(put, text)
    return text


def numbers(text: str) -> set[str]:
    return {m[0] for m in VALUE.finditer(wording(text)) if m[0][0].isdigit()}


def rates(text: str) -> set[str]:
    """How often: "per hour", "every 6 hours", "a month", "daily"."""
    return {f"{m[1] or 1} {m[2].lower()}" for m in RATE.finditer(wording(text))}


def times(text: str) -> set[str]:
    """The rates of a statement, and its lengths of time: "on a 6-hour basis" bears out "every 6 hours"."""
    return rates(text) | {f"{m[1]} {m[2].lower()}" for m in re.finditer(rf"\b(\d+)[ -]?({TIMES})s?\b", wording(text), re.I)}


def dates(text: str) -> list[tuple[str, str, str]]:
    return [(m[2].title(), m[1] or m[3] or "", m[4] or "") for m in DATE.finditer(text)]


def dated(answer: str, text: str) -> bool:
    """Is one of the text's dates in the answer? The answer may leave out the year."""
    return any(all(a in ("", b) for a, b in zip(x, y, strict=True)) for x in dates(answer) for y in dates(text))


def shares(text: str) -> list[set[str]]:
    """What a limit counts for: the words after "per" or "for each", unless that is a time."""
    return [set(re.findall(r"\w+", m[1].lower())) for m in re.finditer(r"\b(?:per|for each|for every)[ -]((?:\w+ ?){1,3})", RATE.sub(" ", wording(text)), re.I)]


def stems(text: str) -> set[str]:
    words = {re.sub(r"(?:es|ed|ing|e|s)$", "", re.sub(r"ies$", "y", w)) for w in re.findall(r"[a-z]{3,}", text.lower())}
    return words - set("the and for you your with are has have hav not that thi from can any".split()) - {w.lower() for w in NAMES.get().brand}


def who(text: str) -> list[tuple[int, int, frozenset[str]]]:
    """Every plan or kind of user the text names, in order, with its place."""
    return sorted(((m.start(), m.end(), kinds) for pattern, kinds in NAMES.get().who for m in pattern.finditer(text)), key=lambda x: x[:2])


def nameless(text: str) -> str:
    for pattern, _ in NAMES.get().who:
        text = pattern.sub(" ", text)
    return text


def groups(text: str) -> list[tuple[int, int, frozenset[str]]]:
    """The same, but "Pro, Team and Business" is one."""
    out: list = []
    for start, end, kinds in who(text):
        if out and re.fullmatch(rf"(?:[\s,/&]|and|or|{'|'.join(map(re.escape, NAMES.get().brand)) or 'the'}|the|plans?|users?)*", text[out[-1][1] : start], re.I):
            start, _, before = out.pop()
            kinds |= before
        out.append((start, end, kinds))
    return out


@dataclass(frozen=True)
class Claim:
    """A number in the answer, or "unlimited", with what stands around it."""

    value: str
    unit: str
    direct: str  # the rate that follows it at once
    near: frozenset[str]  # that one, or the last rate before it and the next one after it
    around: tuple[str, str]  # the words after it and before it, up to the next number or comma
    floor: bool  # "at least"
    at: int


@dataclass(frozen=True)
class Cell:
    """A sentence of a statement, or a cell of its table row. If it names no plan, it is about the plan of its row or heading."""

    text: str
    about: frozenset[str]
    whole: str  # the statement
    column: str = ""

    def says(self, claim: Claim) -> bool:
        often, bare = rates(self.text), RATE.sub(" ", self.text)
        unit = NAMES.get().units.get(claim.unit, "")
        return (
            claim.value in {m[0].lower() for m in VALUE.finditer(self.text)}
            and (claim.direct in times(self.text) if claim.direct else not often or not claim.near or bool(claim.near & times(self.text)))
            and (not claim.floor or bool(re.search("minimum|at least", self.text, re.I)))
            and bool(re.search(rf"\b(?:{unit})\b", bare, re.I) or re.search(rf"\b{claim.value}[ -]?(?:{unit})\b", self.text, re.I))
        )


def cells(line: str) -> list[Cell]:
    parts = re.split(r"(?<=[.;]) ", wording(line))
    about = [next((frozenset().union(*(kinds for *_, kinds in who(x))) for x in reversed(part.split(": ")) if who(x)), frozenset()) for part in parts]
    is_row = len(parts) > 1 and all(re.fullmatch(r"[^:]+: [^:]+\.", part) for part in parts[1:])
    return [Cell(part, about[i] or about[0], line, part.split(": ")[0] if is_row and i else "") for i, part in enumerate(parts)]


def claims(clause: str) -> list[Claim]:
    often = [(m.start(), f"{m[1] or 1} {m[2].lower()}") for m in RATE.finditer(clause)]
    bare = clause
    for pattern in (RATE, DATE):
        bare = pattern.sub(lambda m: " " * len(m[0]), bare)
    spots, out = list(VALUE.finditer(bare)), []
    for i, spot in enumerate(spots):
        start, end = spots[i - 1].end() if i else 0, spots[i + 1].start() if i + 1 < len(spots) else len(clause)
        after, before = re.split(r"[,;(]", clause[spot.end() : end])[0], re.split(r"[,;(]", clause[start : spot.start()])[-1]
        stop = spot.end() + len(after)
        direct = [rate for at, rate in often if spot.end() <= at < stop][:1]
        near = direct or [r for at, r in often if at < spot.start()][-1:] + [r for at, r in often if at >= stop][:1]
        units = [(m.start(), name) for name, words in NAMES.get().units.items() if (m := re.search(rf"(?<![a-z])(?:{words})\b", bare[spot.end() : stop], re.I))]
        out.append(Claim(spot[0].lower(), min(units)[1] if units else "", "".join(direct), frozenset(near), (after, before), bool(FLOOR.search(clause[: spot.start()])), spot.start()))
    taken = frozenset().union(*(c.near for c in out))
    lengths = [Claim(m[1], m[2].lower(), "", frozenset(), ("", ""), False, m.start(1)) for m in RATE.finditer(clause) if m[1] and f"{m[1]} {m[2].lower()}" not in taken]
    return sorted([*out, *lengths], key=lambda c: c.at)  # "arrives within 5 days" is a claim of its own, "100 pulls within 5 days" is one with its rate


def carriers(claim: Claim, statements: list[list[Cell]]) -> list[Cell]:
    """The cells that say it. Of a table row only those count whose column has the words around the number."""
    out = []
    for row in statements:
        columns = [c for c in row if c.column and "Not applicable" not in c.text]
        for words in map(stems, claim.around):
            fit = {c: (len(stems(c.column) & words), -len(stems(c.column) - words)) for c in columns}
            if any(n for n, _ in fit.values()):
                row = [c for c in columns if fit[c] == max(fit.values())]
                break
        out += [c for c in row if c.says(claim)]
    return out


def readings(clause: str, said: list[Claim], before: list[frozenset[str]]) -> list[list[frozenset[str]]]:
    """Whom each number may be meant for: the plan named before it, the one after it, or one by one in order.
    A clause that names nobody goes on about somebody from before."""
    if not (named := groups(clause)):
        return [[kinds] * len(said) for kinds in before]
    left = [next((kinds for start, _, kinds in reversed(named) if start < c.at), named[0][2]) for c in said]
    right = [next((kinds for start, _, kinds in named if start > c.at), named[-1][2]) for c in said]
    one_by_one = [kinds for *_, kinds in who(clause)]
    return [left, right, *([one_by_one] if len(one_by_one) == len(said) else [])]


def unproven(claim: Claim, kinds: frozenset[str], statements: list[list[Cell]], clause: str, answer: str, question: str) -> str:
    """Why the statements do not say this number of these people, or nothing."""
    found = carriers(claim, statements)
    what = " ".join(x for x in ("at least" if claim.floor else "", claim.value, claim.unit, claim.direct and f"per {claim.direct.removeprefix('1 ')}") if x)
    if missing := sorted(k for k in kinds if not any(not c.about or k in c.about for c in found)):
        return f'no statement says "{what}" of {", ".join(missing)}'
    if not found:
        return f'no statement says "{what}"'
    if not kinds and all(c.about for c in found):
        return f'say for whom "{what}" holds. The statement is about {" and ".join(sorted(found[0].about))}'
    found = [c for c in found if not kinds or not c.about or c.about & kinds]
    everything = f"{answer} {question}"
    if all("unauthenticated" in c.about for c in found) and "unauthenticated" not in everything.lower():
        return f'"{what}" holds for people who are not signed in. Say so'
    if all("legacy" in c.whole.lower() and "upgrade" not in c.whole.lower() for c in found) and not OLD.search(everything):
        return f'"{what}" holds for a Legacy plan. Say so'
    counted = [set().union(*shares(re.split(rf"(?<![\w.]){re.escape(claim.value)}\b", c.text, maxsplit=1)[-1])) for c in found]
    if all(counted) and not any(stems(" ".join(x)) & stems(answer) for x in counted):
        return f'"{what}" counts per {" ".join(sorted(counted[0]))}. Say so'
    if any(not any(x & y for y in counted) for x in shares(claim.around[0])):
        return f'"{what}" does not count per {" ".join(sorted(set().union(*shares(claim.around[0]))))} in the statements'
    starts = [STARTING.search(c.whole) for c in found]
    if all(starts) and not any(dated(answer, s[0]) for s in starts):
        return f'"{what}" holds from a day on. Say from which: {starts[0][0].removeprefix(": ")}'
    if all(re.search(rf"\bfrom {claim.value}\b", c.text) for c in found) and not re.search(r"\b(?:from|was|were|used to|before|instead)\b", clause, re.I):
        return f'"{what}" is what it was before the change'
    return ""


def turned(clause: str, statements: list[list[Cell]]) -> bool:
    """Does the clause say "not" where the words nearest to it on the page do not, or the other way round?"""
    halves = lambda text: re.split(r",? and ", text)  # noqa: E731
    denies = lambda text: bool(re.search(r"\b(?:no|not|never|none|nor|neither|without|unlimited)\b", text, re.I))  # noqa: E731
    page = [(stems(half), denies(half)) for row in statements for c in row for half in halves(c.text)]
    for half in halves(nameless(clause)):
        words = stems(half)
        most = max((len(words & there) for there, _ in page), default=0)
        if len(words) > 2 and most >= 0.6 * len(words) and all(no != denies(half) for there, no in page if len(words & there) == most):
            return True
    return False


def unsaid(answer: str, given: str, statements: list[list[Cell]], question: str) -> list[str]:
    """Clause by clause: does each number stand in a statement about the same plan, in the same unit, under the same conditions?"""
    out, before = [], [kinds for *_, kinds in who(question)] or [frozenset()]
    there = numbers(given) | {"unlimited"}
    for clause in CLAUSE.split(re.sub(r"\b(?:unlike|compared (?:to|with)) [^,.]+,?", "", answer, flags=re.I)):
        clause = re.sub(r"^(?:yes|no)\b[,.]? ?", "", clause, flags=re.I)
        said = [c for c in claims(clause) if c.value in there]
        out += min(([why for c, kinds in zip(said, reading, strict=True) if (why := unproven(c, kinds, statements, clause, answer, question))] for reading in readings(clause, said, before)), key=len)
        for part in re.split(r"[,;] ", clause):
            if (numbers(part) & numbers(question) - there or rates(part) & rates(question) - times(given)) and any(c.unit not in ("", "user") for c in claims(part)) and not WEIGHED.search(part):
                out.append(f'"{part.strip()}" repeats a number or a unit from the question that is in none of the statements')
        named = [kinds for *_, kinds in groups(clause)] or before
        for pattern, needs in NAMES.get().claims:
            if m := pattern.search(clause):
                found = [c for row in statements for c in row if re.search(needs or re.escape(m[0]), c.text, re.I)]
                if not found or any(named) and not any(c.about & kinds for c in found for kinds in named):
                    out.append(f'"{m[0]}" does not follow from the statements')
        for turn in (BEGINS, ENDS):
            if turn.search(clause) and dates(clause) and not any(turn.search(c.text) and dated(clause, c.text) for row in statements for c in row):
                out.append(f'no statement says that something starts or ends on the day in "{clause.strip()}"')
        if turned(clause, statements):
            out.append(f'"{clause.strip()}" turns a statement round: one says "not" and the other does not')
        before = named
    return list(dict.fromkeys(out))


def loose(answer: str, lines: list[str], question: str = "", names: Names | None = None) -> list[str]:
    """What the answer says that its own statements do not. Every entry is a reason to refuse it."""
    token = NAMES.set(names or Names())
    try:
        return _loose(answer, lines, question)
    finally:
        NAMES.reset(token)


def _loose(answer: str, lines: list[str], question: str) -> list[str]:
    given, out, said = "\n".join(map(wording, lines)), [], wording(answer)
    if extra := sorted(numbers(answer) - numbers(given) - numbers(question)):
        out.append(f"the number {', '.join(extra)} is in none of the statements. Do not calculate or estimate")
    if extra := sorted(rates(answer) - times(given) - rates(question)):
        out.append(f"the answer says per {', per '.join(x.removeprefix('1 ') for x in extra)}, and none of the statements does")
    if extra := [" ".join(filter(None, day)) for day in dates(answer) if not dated(" ".join(filter(None, day)), given)]:
        out.append(f"the date {', '.join(extra)} is in none of the statements")
    if extra := [" ".join(sorted(x)) for x in shares(answer) if not any(x & y for y in shares(given))]:
        out.append(f'no statement counts per "{", ".join(extra)}"')
    if re.search(r"\bnever\b", said, re.I) and not re.search(r"\b(?:never|not?|unlimited)\b", given, re.I):
        out.append('"never" does not follow from the statements')
    known = {w.lower() for w in re.findall(r"[A-Za-z][\w-]*", f"{' '.join(lines)} {question}")} | {"i", "a", "you", "ip"} | {w.lower() for w in NAMES.get().brand}
    named = {w for w in re.findall(r"(?<![.!?:] )(?<!^)(?<!\n)\b([A-Z][\w-]*)", answer) if w.lower() not in known and w.lower().rstrip("s") not in known}
    if named:
        out.append(f"the answer names {', '.join(sorted(named))}, which the statements do not")
    if LINK.search(answer):
        out.append("the answer holds a link. The message shows the page by itself")
    if code := [w for w in re.split(r"[\s,;]+", answer) if re.search(r"[|$=<>{}\\~]|^-\w|^--", w.strip("`.:()\"'*")) and w.strip("`.:()\"'*") not in given]:
        out.append(f"the answer holds {', '.join(code)}, which looks like a command and is in none of the statements")
    if len(answer.split()) > 110:
        out.append("the answer is longer than 110 words")
    return out + unsaid(said, given, [cells(line) for line in lines], wording(question))


def too_early(answer: str, every: list[str], today: date, question: str = "", names: Names | None = None) -> list[str]:
    """A number that another line of the page gives only from a later day on. The table row an answer stands on may not say so."""
    token = NAMES.set(names or Names())
    try:
        out, before = [], [kinds for *_, kinds in who(wording(question))] or [frozenset()]
        later = [(n, line, m) for n, line in enumerate(every) if (m := STARTING.search(line)) and (day := _day(dates(m[0])[0], today)) and day > today and not dated(answer, m[0])]
        for clause in CLAUSE.split(wording(answer)) if later else ():
            named = [kinds for *_, kinds in groups(clause)] or before
            for claim in (c for c in claims(clause) if c.unit):
                for n, line, m in later:
                    if any(not c.about or any(c.about & kinds for kinds in named) for c in carriers(claim, [cells(line)])):
                        out.append(f'"{claim.value} {claim.unit}" does not hold yet: statement {n} says "{m[0].removeprefix(": ")}". Say so, and name that statement too')
                        break
            before = named
        return list(dict.fromkeys(out))
    finally:
        NAMES.reset(token)


def _day(written: tuple[str, str, str], today: date) -> date | None:
    month, day, year = written
    try:
        return date(int(year or today.year), MONTHS.split("|").index(month) + 1, int(day or 1))
    except ValueError:
        return None


def clash(answer: str, lines: list[str], question: str = "", names: Names | None = None) -> bool:
    """Does a line give another number, rate or day for the same thing and the same people? Only then was the answer wrong.
    A line that merely lacks what the answer says proves nothing."""
    token = NAMES.set(names or Names())
    try:
        said, asked = wording(answer), wording(question)
        before = [kinds for *_, kinds in who(asked)] or [frozenset()]
        for clause in CLAUSE.split(said):
            named = [kinds for *_, kinds in groups(clause)] or before
            for cell in (c for line in lines for c in cells(line)):
                if not any(cell.about & kinds if kinds or cell.about else True for kinds in named) or len(stems(nameless(clause)) & stems(cell.text)) < 2:
                    continue  # other people, or something else
                if "legacy" in cell.whole.lower() and not OLD.search(f"{question} {answer}") or EXAMPLE.search(cell.whole):
                    continue  # a plan that is no longer sold, or a sample of what a command prints
                if BEGINS.search(clause) and BEGINS.search(cell.text) and dates(clause) and dates(cell.text) and not dated(clause, cell.text):
                    return True
                for claim in claims(clause):
                    unit, there = NAMES.get().units.get(claim.unit), {m[0].lower() for m in VALUE.finditer(RATE.sub(" ", cell.text))}
                    if unit and there and re.search(rf"\b(?:{unit})\b", RATE.sub(" ", cell.text), re.I) and (claim.value not in there or claim.direct and rates(cell.text) and claim.direct not in times(cell.text)):
                        return True
            before = named
        return False
    finally:
        NAMES.reset(token)
