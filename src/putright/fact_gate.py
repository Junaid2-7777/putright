"""The gate for answers without code. It holds no model.

It takes an answer apart, clause by clause, and looks for the statement behind each number: about the same plan, in the same unit, at the same
rate, under the same condition. What it cannot find is a reason to refuse the answer. It knows words, not meaning, so it can be fooled by a claim
that holds no number, unit, day or name: a second model and a person come after it. How often it is fooled is in evidence/fact-attacks-first.json.
"""
from __future__ import annotations

import re
import unicodedata
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import date
from functools import cache, cached_property, lru_cache
from itertools import combinations

ONES = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 1)}
TENS = {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
SIZES = {"dozen": 12, "hundred": 100, "thousand": 1000, "k": 1000, "lakh": 100000, "lac": 100000, "million": 1000000, "m": 1000000, "crore": 10000000}
SPELLED = "|".join([*ONES, *TENS, "dozen", "hundred", "thousand", "lakh", "million", "crore"])
VALUE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?|\bunlimited\b", re.I)
TIMES = "second|minute|hour|day|week|month|year"
RATE = re.compile(rf"(?:\b(?:per|every|each|in|within|over)\b|/|\ban?\b(?! *\d))[ -]*(\d+)?[ -]*({TIMES})s?\b", re.I)
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|january|february|april|june|july|august|september|october|november|december"
DATE = re.compile(rf"\b(?:(\d+)(?:st|nd|rd|th)? (?:of )?)?({MONTHS})\b(?: (\d{{1,2}})(?:st|nd|rd|th)?\b)?(?:,? (\d{{4}}))?")
SECONDS = {"millisecond": 0.001, "second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800, "month": 2592000, "year": 31536000}
KILOBYTES = {"KB": 1, "KiB": 1.024, "MB": 1e3, "MiB": 1048.576, "GB": 1e6, "GiB": 1073741.824, "TB": 1e9}
UNITS = {"millisecond": "milliseconds?", "USD": "USD", "EUR": "euros?|EUR", "GBP": "pounds?|GBP", "INR": "rupees?|INR", "JPY": "yen|JPY", **{x: x for x in ("CHF", "AUD", "CAD", "SGD", "AED")}, "MiB": "MiB", "KiB": "KiB", "GiB": "GiB", "user": "users?|members?|seats?|people", **{x: x for x in ("KB", "MB", "GB", "TB")}, **{x: f"{x}s?" for x in TIMES.split("|")}}
MONEY = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY"}
CODES = "USD|EUR|GBP|INR|JPY|CHF|AUD|CAD|SGD|AED"  # $20 in one of them is not $20 in another

STEPS = {"millisecond": (1000, "second"), "second": (60, "minute"), "minute": (60, "hour"), "hour": (24, "day"), "month": (12, "year")}


def _length(m: re.Match) -> str:
    """300 seconds is 5 minutes, 24 hours are 1 day, and 2 weeks are 14 days."""
    n, unit = int(m[1]), m[2].lower()
    if unit == "week":
        return f"{n * 7} days"
    while unit in STEPS and n and n % STEPS[unit][0] == 0:
        n, unit = n // STEPS[unit][0], STEPS[unit][1]
    return f"{n} {unit}s"


# Different words for one thing. Texts are compared after these replacements, made in this order.
SAME = [(re.compile(pattern, re.I), put) for pattern, put in [
    (r"n['’]t\b|(?<=can)not\b", " not"),
    (r"\b(?:not|without|no|never) (?:\w+ )?(?:sign\w*|log\w*)[ -]?in\b|\b(?:without|no) (?:an? )?(?:\w+ )?account\b|\banonymous\w*|\bnot authenticated\b", "unauthenticated"),
    (r"\b(?:no|not \w+) more than\b", "up to"),
    (r"\b(?:no|without|not have)(?: an?| any)? ((?:[\w-]+ ){0,6}?)(?:limits?|restrictions?|caps?)\b(?! of \d)", r"unlimited \1"),  # "no longer a limit of 5" may mean one of 20
    (r"\blimits? (?:are|is) removed\b|\bnot limited\b", "unlimited"),
    (r"\b(hour|week|month|year)ly\b", r"per \1"),
    (r"\bas (?:many|much) ((?:[\w-]+ ){0,3}?)as (?:you|they|we|I) (?:like|want|need|wish)\b", r"unlimited \1"),
    (r"\bdaily\b", "per day"),
    (r"\bquarterly\b|\b(?:per|a|every|each) quarter\b", "per 3 months"),
    (r"\bfortnight\b", "2 weeks"),
    (r"(?<=\d)\s?h(?:rs?)?\b", " hours"),
    (r"/hr?\b", "/hour"),
    (r"(?<=\d)\s?(?:ms|msecs?)\b", " milliseconds"),
    (r"(?<=\d)\s?s(?:ecs?)?\b", " seconds"),
    (r"(?<=\d)\s?mins?\b", " minutes"),
    (rf"\bfor an? (?={TIMES})", "for 1 "),
    (rf"\b(?:an? )?1[ -]({TIMES})(?=[ -]\w)", r"1 \1"),
    (r"(?<![\w.])(\d+)[ -]?(millisecond|second|minute|hour|week|month)s?\b", _length),
    (r"\bkilobytes?\b", "KB"),
    (r"\bmegabytes?\b", "MB"),
    (r"\bgigabytes?\b", "GB"),
    (r"\bterabytes?\b", "TB"),
    (r"(?<=\d)[ -]?([kmgt])bytes?\b", lambda m: f" {m[1].upper()}B"),
    (r"\b(?:A|AU)\$ ?(\d+(?:\.\d+)?)", r"\1 AUD"),
    (r"\b(?:C|CA)\$ ?(\d+(?:\.\d+)?)", r"\1 CAD"),
    (r"\bS\$ ?(\d+(?:\.\d+)?)", r"\1 SGD"),
    (rf"(?<![\w.])({CODES}) ?(\d+(?:\.\d+)?)(?![\w.]*\d)", r"\2 \1"),
    (r"(?:\bUS)?\$ ?(\d+(?:\.\d+)?)(?: ?(?:USD|dollars?)\b)?", r"\1 USD"),
    (r"(?<=\d) ?dollars?\b", " USD"),
    (r"(?<=\d) ?Rs\b\.?", " INR"),
    (r"(?<=USD|EUR|GBP|INR)(?:/-)? p\.? ?m\b(?:\.(?! ?$))?", " per month"), (r"(?<=USD|EUR|GBP|INR)(?:/-)? p\.? ?a\b(?:\.(?! ?$))?", " per year"),  # "Rs 500 p.m."
    *((rf"{sign} ?(\d+(?:\.\d+)?)|(?<![\w.])(\d+(?:\.\d+)?) ?{sign}", lambda m, code=code: f"{m[1] or m[2]} {code}") for sign, code in MONEY.items() if sign != "$"),
    (r"/mo\b", "/month"),
    (r"/mins?\b", "/minute"),
    (r"/secs?\b", "/second"),
    (r" ?/ ?(?=1000(?:000)?\b)", " per "),
    (r"\s?(?:%|\bper ?cent\b)", "%"),
    (r"\bIPs?\b(?! address)", "IP address"),
    (r"\b(?:rolls?|carry|carries|carried)[ -]?over\b", "rollover"),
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
        own = [(rf"\b{self.branded}(?:{plans})(?= {kind})" + (rf"|\b(?:{'|'.join(map(re.escape, self.brand))}) (?:{plans})\b" if self.brand else ""), self.spelled)] if plans else []
        own += [(rf"\bfree (?={self.branded}{kind}|(?:and|or) (?:the |a )?paid {self.branded}{kind})", f"free {self.free} ")] if self.free else []
        return SAME[:2] + [(re.compile(pattern, re.I), put) for pattern, put in own] + SAME[2:]

    def first(self, text: str) -> set[str]:
        """The plans that open a sentence. Any word begins with a capital there, so "Free pulls are counted" and "Team members can" name none, and "Pro costs" does."""
        if not self.plans:
            return set()
        speaks = r"(?:plan|account|subscription|tier|user|customer)s?|costs?|ha[sd]|have|is|are|was|were|gets?|includes?|allows?|gives?|comes|offers?|lets|can|cannot|will|may|must|does|do|starts?|needs?|requires?|supports?|pays?|adds?|and|or"
        plans = "|".join(map(re.escape, sorted(self.plans, key=len, reverse=True)))
        return {m[1] for m in re.finditer(rf"(?:^|(?<=[.!?:;] )|(?<=\n))(?:[-*] |Yes, |No, )?{self.branded}({plans})(?=:|,| (?:{speaks})\b)", text)}

    def spelled(self, m: re.Match) -> str:
        """The plan as its pages spell it: "docker pro" is Docker Pro, and "ai pro" is AI Pro."""
        plan = max((x for x in self.plans if m[0].lower().endswith(x.lower())), key=len)
        return m[0][: -len(plan)].title() + plan

    @cached_property
    def who(self) -> list:
        """Whom a text is about, by the names on the pages."""
        short = {plan: next((x for x in self.plans if x != plan and re.fullmatch(self.branded + re.escape(x), plan)), plan) for plan in (*self.plans, *self.paid)}  # "Workers Free" is Free
        every, paid = frozenset(short[x] for x in self.plans), frozenset(short[x] for x in self.paid)
        found = [*((rf"(?<!\w){re.escape(plan)}(?!\w)", frozenset({plan})) for plan in sorted(every)), (r"(?i)\bunauthenticated\b", frozenset({"unauthenticated"}))]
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
    (r"\b(?:costs?|charge[ds]?|bill(?:ed|s)?|fees?|pays?)\b", r"\b(?:cost|charge|bill|fee|pay)|\b(?:" + CODES + r")\b"),
    (r"\b(?:discontinued|retired|cancell?ed|no longer (?:available|offered|sold))\b", r"discontinued|retired|cancell?ed|no longer"),
    (r"\b(?:refund|reimburs)\w*", r"refund|reimburs|money.*back"), *((rf"\b{word}\w*", word) for word in ("compensat", "guarantee", "promis")),
    (r"\b(?:vouchers?|coupons?|discounts?|gifts?|bonus(?:es)?|rebates?|cashback)\b|\bis on (?:us|the house)\b|\bmoney (?:\w+ ){0,3}?(?:back|returned)\b|\b(?:get|receive|give|offer)s? (?:you )?(?:an? |some |extra )?credits?\b", r"voucher|coupon|discount|\bgift|bonus|rebate|cash ?back|credit|money.*(?:back|return)|refund|\d% off"),
    (r"\b(?:twice|thrice|half|double|triple|quadruple)\w*|\btimes (?:as|more)\b|\w+fold\b|\bthe same (?=(?:as|for|on|with|amount|number|limit)\b)|\bthe same(?=[.,;]|$)", ""),
]  # fmt: skip
TURNED = [("before", "after"), ("incoming", "outgoing"), ("inbound", "outbound"), ("minimum", "maximum"), ("private", "public"), ("read", "write"), ("upload", "download"), ("first", "last"), ("monthly", "yearly")]
NEEDS = re.compile(r"\b(?:only available|available only|requires?|exclusive to)\b", re.I)
DENIES = re.compile(r"\b(?:no|not|never|cannot|without|only|requires?|needs?)\b", re.I)
WEIGHED = re.compile(r"\b(?:not|no|if|when|over|above|beyond|exceed\w*|under|below|within|more|less|instead|before|until|yet)\b", re.I)  # a number from the question may stand beside these
BEGINS = re.compile(r"\b(?:start|begin|takes? effect|comes? into force|as of|effective|(?:apply|applies|valid|in force) from)", re.I)
ENDS = re.compile(r"\b(?:until|before|ends?|expires?|between)\b", re.I)
FLOOR = re.compile(r"\b(?:at least|a minimum of|no less than|no fewer than|(?:(?:allow|give|get|include|offer|have|ha|cover|need)s?|(?:can|may)(?: \w+)?) (?:you )?(?:more than|over|fewer than|less than|under)) $", re.I)
BEGINNING = r"takes? effect|comes? into (?:force|effect)|go(?:es)? into effect"
STARTING = re.compile(rf"(?:^|: )(?:Starting|As of|From) (?:{DATE.pattern})")
OPENING = re.compile(rf"(?:^|: )(?:Starting|Beginning|Effective|As of|From|After)(?: on)? (?:{DATE.pattern})")
LATER = re.compile(rf"(?:\b(?:[Ss]tarting|[Bb]eginning|[Ee]ffective|[Aa]s of|[Ff]rom|{BEGINNING})(?: on)?|\b(?:[Oo]n|After)) (?:{DATE.pattern})")
UNTIL = re.compile(rf"\b[Uu]ntil (?:{DATE.pattern})")
NOTICE = re.compile(rf"(?:^|[:.] )([^:.]+?) (?:(?:will|shall) )?(?:{BEGINNING}|starts?|begins?|appl(?:y|ies))(?: on| from)? (?:{DATE.pattern})")
NOT_LATER = re.compile(r"\b(?:legacy|old|current|currently|today|now|until|previous|previously)\b", re.I)
OLDER = r"(?:legacy|old|older|former|previous|earlier|grandfathered|original|discontinued)"
OLD, EXAMPLE = re.compile(r"\b(?:legacy|old)\b", re.I), re.compile(r"\b(?:previous|above|following|this) example\b|(?:^|: |^# )Example\b|\bestimated costs?\b", re.I)
CLAUSE = re.compile(r"(?<=[.!?;:]) |,? (?:while|whereas|but)\b ")
LINK = re.compile(r"https?://|www\.|\w\.(?:com|io|org|net|dev|sh|co|app)\b|\bdot (?:com|io|org|net|dev)\b", re.I)


EURO = re.compile(r"(?<![\w.,])([1-9]\d{0,2}(?:\.\d{3})+|\d+)(,\d\d)?(?= ?(?:€|euros?\b|EUR\b))", re.I)  # 1.500 € and 19,99 €, as pages write it that put the sign last


def figures(text: str) -> str:
    """The text with every number in one form: 1M, 1,000,000, 10,00,000, "10 lakh", "a million", 1e6 and full-width digits all become 1000000. $3.836 is no 3,836: one dot separates thousands only in 10.000."""

    def spelled(m: re.Match) -> str:
        whole = part = 0
        for word in re.findall(r"[a-z]+", m[0].lower()):
            if word in ("thousand", "lakh", "million", "crore"):
                whole, part = whole + (part or 1) * SIZES[word], 0
            else:
                part = (part or 1) * SIZES[word] if word in SIZES else part + (ONES | TENS).get(word, 0)
        return str(whole + part)

    def written(m: re.Match) -> str:
        if len(m[1]) > 25:
            return m[0]  # no price or limit is this long
        size = (m[3] or "").lower()
        value = float(re.sub(r"[.,_'](?=\d{3}(?!\d))", "", m[1]) + (m[2] or "")) * (SIZES.get(size) or SIZES.get(size.rstrip("s"), 1))
        value = round(value, 6)  # 1.15 lakh is 115000 and not 114999.99999999999
        return f"{value:g}" if value < 1e5 else str(int(value))

    text = re.sub(r"\b(?:Rs\.? ?|INR ?)(?=\d)", "₹", text, flags=re.I)  # "Rs.500"
    text = re.sub(r"(?<=₹)( ?\d[\d,.]*) ?cr\b", r"\1 crore", text, flags=re.I)
    text = re.sub(r"(?<![\w.,])\d{1,2}(?:,\d\d)+,\d{3}(?![\d,]*\d)", lambda m: m[0].replace(",", ""), text)  # 1,20,000, as people in India write 120,000
    text = EURO.sub(lambda m: m[1].replace(".", "") + (m[2] or "").replace(",", "."), text)
    text = "".join(c if c.isascii() or not c.isnumeric() else f"{unicodedata.numeric(c):g}" if c.isdecimal() else f" {unicodedata.numeric(c):g}" for c in text)
    text = re.sub(r"(?<![\w.])(0(?=\.)|\d{1,3}(?:\.\d{3}(?!\d)){2,}|\d{1,3}\.000(?!\d)|\d+(?:[,_']\d{3}(?!\d))*)(\.\d+|e\+?\d\b)?(?:[ -]?(k|m|thousand|lakhs?|lacs?|million|crores?|hundred|dozen)\b)?", written, text, flags=re.I)
    text = re.sub(r"\b(?:no|any|each|every|this|that|the|more than) one\b|\bone\b(?: (?:of|more|thing|that|which|who|is|runs)\b|(?![ -]\w))", " ", text, flags=re.I)  # nothing is counted here
    return re.sub(rf"\b(?:{SPELLED})(?:(?:[ -]|(?<=hundred) and |(?<=thousand) and )(?:{SPELLED}))*\b", spelled, text, flags=re.I)


def wording(text: str) -> str:
    return _worded(text, NAMES.get())


@lru_cache(maxsize=20_000)  # the same lines of a page are read again for every answer
def _worded(text: str, names: Names) -> str:
    text = figures(spelled_out(re.sub(r"(?<![\d.,])(\d{1,3})(?:[\u00a0\u202f](?=\d{3}\b)| (?=000\b))", r"\1,", text)))  # "10 000 MB" is not 0 MB
    for pattern, put in names.same:
        text = pattern.sub(put, text)
    for name, words in names.counted:  # "you can pull 200 times every 6 hours" gives the figure of "200 pulls every 6 hours"
        text = re.sub(rf"\b((?:{words})(?:e?d|ing)?(?: (?!not\b|never\b)[a-z]+){{0,3}}) (\d[\d,]*) times\b", rf"\1 \2 {name}s", text, flags=re.I)
    return re.sub(r"\b[Nn]on[- ]?([a-z]{3,}[ai]ble)\b", r"not \1", text)  # "non-refundable" is a denial like "not refundable"


def numbers(text: str) -> set[str]:
    return {m[0] for m in VALUE.finditer(wording(text)) if m[0][0].isdigit()}


def rates(text: str) -> set[str]:
    """How often: "per hour", "every 6 hours", "a month", "daily"."""
    return {f"{m[1] or 1} {m[2].lower()}" for m in RATE.finditer(wording(text))}


def times(text: str) -> set[str]:
    """The rates of a statement, and its lengths of time: "on a 6-hour basis" bears out "every 6 hours"."""
    return rates(text) | {f"{m[1]} {m[2].lower()}" for m in re.finditer(rf"\b(\d+)[ -]?({TIMES})s?\b", wording(text), re.I)}


def spelled_out(text: str) -> str:
    """2025-04-01 and "1 Apr 2025" as people read them aloud. 04/01/2025 stays: it is April in one country and January in another."""
    months = MONTHS.split("|")[:12]
    text = re.sub(r"\b(\d{4})-(0[1-9]|1[0-2])-([0-2]\d|3[01])\b", lambda m: f"{months[int(m[2]) - 1]} {int(m[3])}, {m[1]}", text)
    return re.sub(r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\b\.?(?= \d)", lambda m: next(x for x in months if x.startswith(m[1][:3])), text)


def dates(text: str) -> list[tuple[str, str, str]]:
    text = spelled_out(text)
    return [(m[2].title(), m[1] or m[3] or "", m[4] or "") for m in DATE.finditer(text)]


def dated(answer: str, text: str) -> bool:
    """Is one of the text's dates in the answer? The answer may leave out the year."""
    return any(all(a in ("", b) for a, b in zip(x, y, strict=True)) for x in dates(answer) for y in dates(text))


def shares(text: str) -> list[set[str]]:
    """What a limit counts for: the words after "per" or "for each", unless that is a time."""
    return [set(re.findall(r"\w+", m[1].lower())) for m in re.finditer(r"(?:\b(?:per|for each|for every)[ -]|(?:(?<=\d)|(?<=" + CODES + r"))/ ?)(?!\d)((?:\w+ ?){1,3})", RATE.sub(" ", wording(text)), re.I)]


def stems(text: str) -> set[str]:
    words = {re.sub(r"(?:es|ed|ing|e|s)$", "", re.sub(r"ies$", "y", w)) for w in re.findall(r"[a-z]{3,}", text.lower())}
    return words - set("the and for you your with are has have hav ar not that thi from can any".split()) - {w.lower().rstrip("s") for w in NAMES.get().brand}


def who(text: str) -> list[tuple[int, int, frozenset[str]]]:
    """Every plan or kind of user the text names, in order, with its place."""
    return list(_named(text, NAMES.get()))


@lru_cache(maxsize=20_000)
def _named(text: str, names: Names) -> tuple[tuple[int, int, frozenset[str]], ...]:
    found = sorted(((m.start(), m.end(), kinds) for pattern, kinds in names.who for m in pattern.finditer(text)), key=lambda x: x[:2])
    found = [x for x in found if not any(len(y[2]) == 1 and y[0] <= x[0] and x[1] <= y[1] and y[:2] != x[:2] for y in found)]  # in "Pro+" and "Team Plus" there is no Pro and no Team
    return tuple(x for x in found if len(x[2]) == 1 or not any(len(y[2]) == 1 and y[0] < x[1] and x[0] < y[1] and x[0] >= y[0] for y in found))


def nameless(text: str) -> str:
    for pattern, _ in NAMES.get().who:
        text = pattern.sub(" ", text)
    return text


def groups(text: str) -> list[tuple[int, int, frozenset[str]]]:
    """The same, but "Pro, Team and Business" is one."""
    out: list = []
    for start, end, kinds in who(text):
        if out and re.fullmatch(rf"(?:[\s,/&]|and|or|{''.join(re.escape(b) + '|' for b in NAMES.get().brand)}the|plans?|users?)*", text[out[-1][1] : start], re.I):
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
    noun: str = ""  # the word right after it, where that is no unit we know: "500 Workers"


@dataclass(frozen=True)
class Cell:
    """A sentence of a statement, or a cell of its table row. If it names no plan, it is about the plan of its row or heading."""

    text: str
    about: frozenset[str]
    whole: str  # the statement
    column: str = ""
    label: str = ""  # what the row is about: "Number of Cron Triggers per account"

    def whose(self, claim: Claim) -> frozenset[str]:
        """Of two plans in one sentence, the one this number is given for: the plan before it, or the one after it if the number comes first."""
        part = next((x for x in reversed(self.text.split(": ")) if who(x)), "")
        named, spots = groups(part), list(VALUE.finditer(part))
        mine = [m for m in spots if m[0].lower() == claim.value]
        if len(named) < 2 or not mine or len({m[0] for m in spots}) < 2:
            return self.about
        if named[0][0] > spots[0].start():
            return frozenset().union(*(next((k for s, _, k in named if s > m.start()), named[-1][2]) for m in mine))
        return frozenset().union(*(next((k for s, _, k in reversed(named) if s < m.start()), named[0][2]) for m in mine))

    def says(self, claim: Claim) -> bool:
        often, bare = rates(self.text), RATE.sub(" ", self.text)
        unit = NAMES.get().units.get(claim.unit, "")
        return (
            claim.value in {m[0].lower() for m in VALUE.finditer(self.text)}
            and (claim.direct in times(self.text) or claim.value == "unlimited" and not often if claim.direct else not often or not claim.near or bool(claim.near & times(self.text)))
            and (not claim.floor or bool(re.search("minimum|at least", self.text, re.I)))
            and bool(re.search(rf"\b(?:{unit})\b", bare, re.I) or re.search(rf"\b{claim.value}[ -]?(?:{unit})\b", self.text, re.I) or claim.unit and claim.value in self.bare(unit))
        )

    def bare(self, words: str) -> list[str]:
        """The numbers of a cell that have no unit of their own, if its row counts these things: "Number of Cron Triggers per account. Paid: 250"."""
        if not self.label or not re.search(rf"\b(?:{words})$", re.split(r" *(?:\bper\b|\bfor each\b|\bfor every\b|\()", self.label)[0], re.I):
            return []
        return unitless(self.text)

    def by_plan(self) -> list[Cell]:
        """ "128 on the Paid plan, and 64 on the Free plan" is two cells."""
        named, spots = groups(self.text), list(VALUE.finditer(self.text))
        if self.column or len(named) < 2 or len(spots) != len(named):
            return [self]
        first = named[0][0] > spots[0].start()  # the number stands before its plan
        if any((n[0] > s.start()) != first for n, s in zip(named, spots, strict=True)):
            return [self]
        cuts = [0, *((n[1] for n in named[:-1]) if first else (n[0] for n in named[1:])), len(self.text)]
        return [Cell(self.text[a:b], n[2], self.whole, "", self.label) for a, b, n in zip(cuts, cuts[1:], named, strict=False)]


def unitless(text: str) -> list[str]:
    text = RATE.sub(" ", text)
    return [m[0] for m in VALUE.finditer(text) if not any(re.match(rf"[ -]?(?:{unit})\b", text[m.end() :], re.I) for unit in NAMES.get().units.values())]


def cells(line: str) -> list[Cell]:
    parts = re.split(r"(?<=[.;]) ", wording(line))
    bare = [x if who(x := re.sub(r"\b(?:the same as|unlike|other than) [^,.:]*", " ", part)) else part for part in parts]  # "If you are on Bundled, your limits are the same as on Paid except" is about Bundled
    about = [next((frozenset().union(*(kinds for *_, kinds in who(x))) for x in reversed(part.split(": ")) if who(x)), frozenset()) for part in bare]
    is_row = len(parts) > 1 and all(re.fullmatch(r"[^:]+: [^:]+\.", part) for part in parts[1:])
    for i in range(1, len(parts)):
        about[i] = about[i] or (about[i - 1] if parts[i - 1].endswith(";") else frozenset())
    return [Cell(part, about[i] or about[0], line, part.split(": ")[0] if is_row and i else "", parts[0].rstrip(".").split(": ")[-1] if is_row and i else "") for i, part in enumerate(parts)]


def noun_after(text: str) -> str:
    m = re.match(r" ([A-Za-z]{4,}s)\b", text)
    return m[1].lower().rstrip("s") if m and m[1].lower() not in ("times", "less", "dollars", "others", "plus", "always") else ""


A_CODE = "response code"
REPLY_CODE = re.compile(r"\s*(?:[a-z]+ )?(?:response|status|error|http) (?:[a-z]+ )?code\b|\s*error\b(?! [a-z]+s\b)", re.I), re.compile(r"\b(?:http|status|error|response code|status code|error code)(?: of)?\s*$", re.I)


def reply_code(value: str, before: str, after: str) -> bool:
    """429 in "a 429 response code when you are over the pull limit" is a name and no amount: nobody has 429 pulls."""
    return bool(re.fullmatch(r"[1-5]\d\d", value) and (REPLY_CODE[0].match(after) or REPLY_CODE[1].search(before)))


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
        near = direct or [] if spot[0].lower() == "unlimited" else direct or [r for at, r in often if at < spot.start()][-1:] + [r for at, r in often if at >= stop][:1]
        code = reply_code(spot[0], clause[: spot.start()], clause[spot.end() :])
        units = [] if code else [(m.start(), name) for name, words in NAMES.get().units.items() if (m := re.search(rf"(?<![a-z])(?:{words})\b", bare[spot.end() : stop], re.I))]
        noun = "" if units else A_CODE if code else noun_after(bare[spot.end() :])
        out.append(Claim(spot[0].lower(), min(units)[1] if units else "", "".join(direct), frozenset(near), (after, before), bool(FLOOR.search(clause[: spot.start()])), spot.start(), noun))
    taken = frozenset().union(*(c.near for c in out))
    lengths = [Claim(m[1], m[2].lower(), "", frozenset(), ("", ""), False, m.start(1)) for m in RATE.finditer(clause) if m[1] and f"{m[1]} {m[2].lower()}" not in taken]
    return sorted([*out, *lengths], key=lambda c: c.at)  # "arrives within 5 days" is a claim of its own, "100 pulls within 5 days" is one with its rate


_SAME_HALF = r"(?:(?!\b(?:and|but|while|although)\b)[^,;()])*"  # "never pay extra and get unlimited pulls" denies nothing about the pulls
NOT_ENDLESS = re.compile(rf"\b(?:not|never|no longer|nor)\b{_SAME_HALF}\bunlimited\b|\bwithout (?:\w+ )?unlimited\b|\bunlimited\b{_SAME_HALF}\b(?:not|never|no longer) (?:\w+ )?(?:included|available|offered|allowed|supported|part)\b", re.I)
WAS = r"\b(?:(?:was|were)(?: (?:only|just|limited to|up to|at|about))*|(?:previously|formerly|used to)(?: (?!(?:now|and|but|is|are)\b)[^\W\d][\w-]*){0,4}?)"  # "was raised to 10" is what it is now
SPEAKS_OF_THEN = re.compile(r"\b(?:was|were|previously|formerly|used to|before|no longer|instead)\b", re.I)
ABOUT_THE_PAGE = re.compile(r"\bonly (?:appears?|occurs?|shows? up|mentioned|(?:in|as|for) an example)\b|\b(?:appears?|occurs?|shows? up|(?:is|are) mentioned) (?:\w+ ){0,2}(?:only|nowhere|just)\b|\bnowhere (?:else )?(?:on|in) the pages?\b", re.I)
NO_SUBJECT = {"dollar", "usd", "euro", "eur", "pound", "gbp", "rupe", "inr", "month", "hour", "minut", "second", "year", "week", "day", "per", "plan", "every", "each", "allow", "includ", "get", "giv", "same", "appli", "apply", "hold"}


PRICE_TALK = stems("price cost pay how much what does do would will was the you now today current currently still only just instead before from until since start account subscription tier user")


def carriers(claim: Claim, statements: list[list[Cell]], said: str = "") -> list[Cell]:
    """The cells that say it. Of a table row only those count whose column has the words around the number, and only if the row is about something the answer or the question names."""
    out = []
    for row in statements:
        columns = [c for c in row if c.column and "Not applicable" not in c.text]
        label = row[0].text.rstrip(".").split(": ")[-1]
        if said and columns and not who(label) and stems(label) and not {x[:4] for x in stems(label)} & {x[:4] for x in stems(said)}:
            continue
        for words in map(stems, claim.around):
            fit = {c: (len(stems(c.column) & words), -len(stems(c.column) - words)) for c in columns}
            if any(n for n, _ in fit.values()):
                row = [c for c in columns if fit[c] == max(fit.values())]
                both = {c: len(stems(c.column) & stems(" ".join(claim.around))) for c in row}
                row = [c for c in row if both[c] == max(both.values())]
                if len({frozenset(m[0].lower() for m in VALUE.finditer(c.text)) for c in row}) > 1 and len(row) < len(columns):
                    row = []  # two columns fit equally well and differ: the answer has to say which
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


def _its_price(claim: Claim, cell: Cell, clause: str, question: str) -> bool:
    """"Plan: Pro. Price: $25" is what the plan costs, and nothing else. A setup fee, an add-on or one more seat is another thing, whether the row, the heading, the answer or the question names it."""
    clause = DATE.sub(" ", clause)
    plain = lambda text: stems(nameless(text)) - NO_SUBJECT <= PRICE_TALK  # noqa: E731
    named = who(clause)
    if not plain(clause) or not plain(question) and not (named and re.fullmatch(rf"\W*(?:(?:the|an?|your|our|now|today|currently|from|since|until|starting|as|of)\W+)*{NAMES.get().branded}", clause[: named[0][0]], re.I)):
        return False  # "The Pro plan costs $25" is true whatever they asked. "On Pro it costs $25" is not, if they asked about a static address
    column, row = stems(cell.column) - NO_SUBJECT, stems(nameless(re.split(r"(?<=[.;]) ", cell.whole)[0])) - NO_SUBJECT
    return claim.unit in MONEY.values() and bool(column) and column <= {"pric", "cost"} and row <= {"pric", "cost", "tier", "subscription", "compar", "limit", "overview"}


def unproven(claim: Claim, kinds: frozenset[str], statements: list[list[Cell]], clause: str, answer: str, question: str) -> str:
    """Why the statements do not say this number of these people, or nothing."""
    found = carriers(claim, statements, f"{answer} {question}")
    what = " ".join(x for x in ("at least" if claim.floor else "", claim.value, claim.unit, claim.direct and f"per {claim.direct.removeprefix('1 ')}") if x)
    if missing := sorted(k for k in kinds if not any(not c.about or k in c.whose(claim) for c in found)):
        return f'no statement says "{what}" of {", ".join(missing)}'
    if not found:
        return f'no statement says "{what}"'
    if not kinds and all(c.about for c in found):
        return f'say for whom "{what}" holds. The statement is about {" and ".join(sorted(found[0].about))}'
    found = [c for c in found if not kinds or not c.about or c.about & kinds]
    words = stems(" ".join(claim.around))
    fits = lambda c: len(words & stems(c.whole if c.column else c.text))  # noqa: E731
    others = [c for row in statements for c in row if not c.column and c not in found and any(_amounts(c.text, claim)) and (not kinds or not c.about or c.about & kinds)] if claim.unit else []
    if others and max(map(fits, others)) > max(map(fits, found)):
        return f'the statement that fits "{what}" best gives another number'
    everything = f"{answer} {question}"
    subject = stems(nameless(clause if len(stems(nameless(clause)) - NO_SUBJECT) > 2 else everything)) - NO_SUBJECT  # "$1 of credit" does not follow from "Wildcard certificates: $1/mo"
    subject -= {"unlimit"}  # two things without a limit are still two things
    if subject and all((here := stems(nameless(wording(c.whole))) - NO_SUBJECT) and not subject & here and not _its_price(claim, c, clause, question) for c in found):
        return f'"{what}" stands in "{found[0].whole.strip()[:80]}", and this sentence does not say what it is in the words of that line'
    if claim.value == "unlimited" and all(bool(NOT_ENDLESS.search(c.text)) != bool(NOT_ENDLESS.search(clause)) for c in found):
        return f'only one of the two denies "unlimited": the page says "{found[0].whole.strip()[:80]}"'
    if all(re.search(rf"{WAS} {re.escape(claim.value)}\b", c.text, re.I) for c in found) and not SPEAKS_OF_THEN.search(clause):
        return f'"{what}" is what it was before'
    if all("unauthenticated" in c.about for c in found) and "unauthenticated" not in everything.lower():
        return f'"{what}" holds for people who are not signed in. Say so'
    if all("legacy" in c.whole.lower() and "upgrade" not in c.whole.lower() for c in found) and not OLD.search(everything):
        return f'"{what}" holds for a Legacy plan. Say so'
    counted = [set().union(*shares(claim.value + re.split(rf"(?<![\w.]){re.escape(claim.value)}\b", c.text, maxsplit=1)[-1])) for c in found]
    plans = stems(" ".join(NAMES.get().plans))
    if all(stems(" ".join(x)) for x in counted) and not any((stems(" ".join(x)) - plans or stems(" ".join(x))) & stems(answer) for x in counted):
        return f'"{what}" counts per {" ".join(sorted(counted[0]))}. Say so'
    if any(not any(x & (y | set().union(*shares(c.label))) for y, c in zip(counted, found, strict=True)) for x in shares(claim.around[0])):
        return f'"{what}" does not count per {" ".join(sorted(set().union(*shares(claim.around[0]))))} in the statements'
    only = [frozenset().union(*(k for *_, k in who(m[1]))) if (m := re.search(rf"(?<![\w.]){re.escape(claim.value)}\b[^,;()]*\(([^)]*)\)", c.text)) else frozenset() for c in found]
    if all(only) and not any(x & (kinds | frozenset().union(*(k for *_, k in who(everything)))) for x in only):
        return f'"{what}" holds for {" and ".join(sorted(only[0]))}. Say so'
    sizes = [re.search(rf"(?<![\w.]){re.escape(claim.value)}\b\D{{0,8}}(?:/|\b(?:per|for every|for each|every|each)\b) ?(?:additional )?(\d{{3,}})\b", c.text, re.I) for c in found]
    if all(sizes) and not any(m[1] in numbers(answer) for m in sizes):
        return f'"{what}" is for every {int(sizes[0][1]):,}. Say so'
    usual = [re.search(r"\bdefault(?:s to|:| is| of)? *(\d+(?:\.\d+)?)", c.text, re.I) for c in found]
    if all(usual) and re.search(r"\bdefault", clause, re.I) and not any(m[1] in numbers(clause) for m in usual):
        return f'"{what}" is not the default, {usual[0][1]} is'
    if all(usual) and not re.search(r"\bdefault", answer, re.I) and all(m[1] == claim.value for m in usual):
        return f'"{what}" is only the default. Say so'
    starts = [STARTING.search(c.whole) for c in found if not _ending(claim, c)]
    if starts and all(starts) and not any(dated(answer, s[0]) for s in starts):
        return f'"{what}" holds from a day on. Say from which: {starts[0][0].removeprefix(": ")}'
    if all(re.search(rf"\bfrom {claim.value}\b", c.text) for c in found) and not re.search(rf"\bfrom {claim.value}\b|\b(?:was|were|used to|before|instead)\b", clause, re.I):
        if all(re.search(rf"\bfrom {claim.value}\b.*?\bto \d|\b(?:up|down|went|cut|(?:lower|rais|increas|reduc|decreas|chang|dropp?)\w*)\b[^.;]*?\bfrom {claim.value}\b", c.text, re.I) for c in found):
            return f'"{what}" is what it was before the change'
        if not re.search(r"\b(?:start|begin|at least|minimum|or more)", clause, re.I):
            return f'"{what}" is only where it starts: the page says "from". Say so'
    if re.search(rf"\bfrom {claim.value}\b", clause, re.I) and all(re.search(r"\bfrom \d", c.text) and not re.search(rf"\bfrom {claim.value}\b", c.text) for c in found):
        return f'"{what}" is what it became, not what it was'
    return ""


def turned(clause: str, statements: list[list[Cell]]) -> str:
    """The words on the page nearest to the clause, if one of the two says "not" and the other does not."""
    halves = lambda text: re.split(r",? (?:and|but|while|although) ", text)  # noqa: E731
    denies = lambda text: bool(re.search(r"\b(?:no|not(?! [^.]*\buntil\b)|never|none|nor|neither|without|unlimited)\b", text, re.I))  # noqa: E731  "not started until" is "waits until"
    goes_on = re.compile(r"\W*(?:do(?:es)?|is|are|was|were|will|can|may|must|has|have|not|never|cannot|unlimited)\b", re.I)
    mixed = [stems(c.text) for row in statements for c in row if any(goes_on.match(half) and denies(half) for half in halves(c.text)[1:])]
    clause = re.sub(rf",? not (?=(?:the |an? )?(?:\d|(?:{MONTHS})\b))[^,;]*", "", clause)  # "April 1, not March 1" denies the old day
    page = [(stems(half), None if re.search(r"\bonly\b", half, re.I) else denies(half), half) for row in statements for c in row for half in halves(c.text)]
    for half in halves(nameless(clause)):
        words = stems(half)
        most = max((len(words & there) for there, *_ in page), default=0)
        near = [(no, text) for there, no, text in page if len(words & there) == most]
        if any(len(words & there) > most for there in mixed):
            continue  # "Unused minutes are lost and do not roll over": what the second half denies is said of the first one's subject
        if len(words) > 2 and most >= 0.6 * len(words) and all(no is not None and no != denies(half) for no, _ in near):
            return near[0][1].strip()
    return ""


# A sentence that only says what the page leaves out: "the page no longer states a storage limit". That is not the same as "there is no storage limit".
LEFT_OUT = re.compile(r"\bpages? (?:\w+ ){0,2}?(?:(?:give|state|list|name|mention|say)s? (?:no|nothing)\b|(?:no longer|(?:do(?:es)?|did)(?: not|n['’]t)(?: any ?more)?) (?:\w+ )?(?:state|give|list|say|mention|name|specify|show|include|contain|speak|describe|set|answer)|(?:is|are) silent)|\b(?:they|it) (?:no longer|(?:do(?:es)?|did)(?: not|n['’]t)) (?:\w+ )?(?:state|say|mention|name|specify)\b|\bno (?:longer )?(?:stated|mentioned|listed|given)\b|\bnot (?:stated|given|listed|mentioned)\b|\bno (?:[\w-]+ ){1,5}(?:is|are) (?:now )?(?:stated|given|listed|mentioned)\b", re.I)
NEGATES = re.compile(r"\b(?:not|no|never|none|neither|nor|without|nothing|nobody|cannot)\b", re.I)
HOLDS_BACK = re.compile(r"\b(?:not|no|never|none|neither|nor|without|nothing|nobody|cannot|only|until|unless|except\w*|exclud\w*|requires?|required|instead|rather than|up to|at most|maximum|limited|unavailable|unsupported|disabled|disallowed|prohibited|forbidden|blocked|prevents?|avoid\w*|discontinued|retired|removed|stops?|ends?|expires?|fails?|error|ignored|lost|must|non-?\w+)\b|\bn/a\b|\bNot applicable\b|: (?:no|none|-|–|—|✗|✕|❌)\.", re.I)
# The same without a "not": "the charges were removed", "you avoid a fee". A figure that is gone is no such denial, and neither is what is gone from the page.
UNDONE = re.compile(r"\b(?:avoid(?:s|ed|ing)?|exempt(?:s|ed)?(?: from)?)\b|\b(?:charges?|fees?|costs?|surcharges?|penalt(?:y|ies)|limits?|caps?|restrictions?)\b[^,.;:]*?\b(?:is|are|was|were|been|being|got) (?:\w+ )?(?:removed|dropped|gone|abolished|scrapped|eliminated|waived|lifted)\b(?! from (?:the|this|that) pages?)|\bwaives?\b", re.I)
MONEY_TALK = re.compile(r"\b(?:costs?|charge[ds]?|charging|bill(?:ed|ing|s)?|fees?|pa(?:y|ys|id|yments?)|pric(?:e|es|ed|ing)|free)\b", re.I)
_EMPTY = stems("how many much the its this these those there here one any all more much also just will would does did been being way time when while because only even either both such some other still yet anything something thing them they their you your our get gets have has own")


ALIKE = [(MONEY_TALK, "money"), (re.compile(r"\b(?:(?:un)?limit(?:s|ed)?|caps?|capped|ceilings?|quotas?|restrictions?)\b", re.I), "limit"), (re.compile(r"\b(?:buy\w*|bought|purchas\w*|order\w*|sell\w*|sold)\b", re.I), "buy"), (re.compile(r"\b(?:recover|restor)", re.I), "restore"), (re.compile(r"\b(?:refund|reimburs)", re.I), "refund"), (re.compile(r"\b(?:non-?)?(?:chang(?:e|es|ed|ing|eable)|configur\w*|adjust\w*)\b", re.I), "change")]


def _denied(text: str) -> set[str]:
    """The words of a denial that say what is denied, with one word for all that cost money, for all that set a limit, and so on."""
    return {next((put for pattern, put in ALIKE if pattern.search(w)), x) for w in re.findall(r"[a-z]{3,}", nameless(text).lower()) for x in stems(w)} - _EMPTY - {x[:-1] if x.endswith("s") else x for x in NO_SUBJECT} - stems("not never none neither nor without nothing nobody cannot longer")


# "Refunds are not possible" denies refunds, and a line that calls something else impossible says nothing about them.
POSSIBLE = stems("possible impossible available unavailable offered provided permitted allowed given granted supported included after before within")
ALONE = "denies something that no statement denies"


def denies_alone(answer: str, statements: list[list[Cell]], question: str = "") -> list[str]:
    """What the answer denies although no statement does. "The page no longer mentions a charge" does not mean that there is no charge: another page, or the invoice, may say otherwise."""
    held = [(c, _denied(" ".join((c.text, c.column, c.label)))) for row in statements for c in row if HOLDS_BACK.search(c.text)]
    out = []
    clauses = re.split(r"(?<=[.!?;:]) |,? (?:while|whereas|but|although|though|and|so|therefore|thus|hence|meaning|(?:which|that) means)\b (?:that )?", answer)
    for clause, before in zip(clauses, ["", *clauses], strict=False):
        clause = re.sub(r"^\W*(?:yes|no)\b(?:[,.:;!]+ ?|$)", "", clause, flags=re.I)
        said = re.sub(r"\b(?:if|when|unless|whether|in case|as long as|until) [^,]*,?", " ", clause, flags=re.I)  # a condition denies nothing
        undone = UNDONE.search(said) if not VALUE.search(said) else None
        if LEFT_OUT.search(clause) or not (m := NEGATES.search(said) or undone):
            continue
        if re.search(r"\bnot(?: only| just|e\b)|\bno (?:more than|less than)\b|\bnot? matter\b|\bnot (?:more|less|fewer|over|above|(?:the |an? |on |from |by |in )?(?:\w+ )?(?:\d|(?:" + MONTHS + r")\b))", said, re.I):
            continue  # "no more than 5" is a limit, "not March 1" names the old day, and numbers and days are compared elsewhere
        what, thing = _denied(m[0]) | _denied(said[m.end():]), _denied(said[: m.start()])
        what = (what - POSSIBLE or thing or what) if len(said.split()) > 2 or undone else set()  # "Sorry, no." answers, and the next sentence says what
        if not what and m[0].lower() in ("none", "nothing"):  # "On-demand charges: none."
            what = _denied(before)
        about = what | thing
        if not what:
            continue
        enough = 1 if len(what) < 4 else 2
        if any(len(what & there) >= enough or len(what & there) and len(about & there) > 1 for _, there in held):
            continue
        there = lambda c, word: not what - {word} or len(about & (_denied(c.whole) | {word})) > 1  # noqa: E731, B023
        if any(word in what and re.search(says, c.text, re.I) and there(c, word) for word, says in (("money", r"\bfree\b"), ("limit", r"\bunlimited\b")) for row in statements for c in row):
            continue  # what is free costs nothing, and what is unlimited has no cap
        out.append(f'"{clause.strip()}" {ALONE}. That a page says nothing about it does not mean that it is so. If the pages have dropped it, write "the page no longer states ...", or else leave it out')
    return out


def endless_rate(text: str) -> str:
    """ "Unlimited pulls per 6 hours": what is unlimited has no period, and a customer asks what the 6 hours are for. "No hourly limit" says something, and so does "unlimited pulls for $9 a month"."""
    for m in re.finditer(rf"\bunlimited\b{_SAME_HALF}", spelled_out(text), re.I):
        rate = RATE.search(m[0]) or re.search(r"\b(?:hour|week|month|year|dai)ly\b", m[0], re.I)
        if rate and not VALUE.search(m[0][len("unlimited") : rate.start()]):
            return m[0][: rate.end()].strip()
    return ""


def another_kind(question: str, lines: list[str], names: Names) -> str:
    """ "My old Docker Pro plan": what the page says of Docker Pro today need not hold for it, so a statement has to speak of old plans."""
    asked = re.search(rf"\b{OLDER} (?:{names.branded})(?:{'|'.join(map(re.escape, (*names.plans, 'free', 'paid')))})\b(?: (?:plan|subscription|account|tier))?", question, re.I) if names.plans else None
    return asked[0] if asked and not any(re.search(rf"\b{OLDER}\b", line, re.I) for line in lines) else ""


def unsaid(answer: str, given: str, statements: list[list[Cell]], question: str) -> list[str]:
    """Clause by clause: does each number stand in a statement about the same plan, in the same unit, under the same conditions?"""
    out, before = [], [kinds for *_, kinds in who(question)] or [frozenset()]
    there = numbers(given) | {"unlimited"}
    for clause in CLAUSE.split(re.sub(r"\b(?:unlike|compared (?:to|with)) [^,.]+,?", "", answer, flags=re.I)):
        clause = re.sub(r"^(?:yes|no)\b(?:[,.:;!] ?| (?=(?:you|it|the|there|they|this|that|we|I)\b)|$)", "", clause, flags=re.I)  # "No charges until March" keeps its "no"
        said = [c for c in claims(clause) if c.value in there]
        out += min(([why for c, kinds in zip(said, reading, strict=True) if (why := unproven(c, kinds, statements, clause, answer, question))] for reading in readings(clause, said, before)), key=len)
        for part in re.split(r"[,;] ", clause):
            if (numbers(part) & numbers(question) - there or rates(part) & rates(question) - times(given)) and any(c.unit not in ("", "user") for c in claims(part)) and not WEIGHED.search(part):
                out.append(f'"{part.strip()}" repeats a number or a unit from the question that is in none of the statements')
        named = [kinds for *_, kinds in groups(clause)] or before
        about = [c.about for row in statements for c in row]
        if not said and all(about) and (absent := sorted(k for *_, kinds in groups(clause) for k in kinds if not any(k in x for x in about))):
            out.append(f'no statement is about {", ".join(absent)}')
        for pattern, needs in NAMES.get().claims:
            if m := pattern.search(clause):
                found = [c for row in statements for c in row if re.search(needs or re.escape(m[0]), c.text, re.I)]
                if not found or any(named) and not any(c.about & kinds or not c.about and "retired" not in needs for c in found for kinds in named):
                    out.append(f'"{m[0]}" does not follow from the statements')
        for turn in (BEGINS, ENDS):
            if turn.search(clause) and dates(clause) and not any(turn.search(c.text) and dated(clause, c.text) for row in statements for c in row):
                out.append(f'no statement says that something starts or ends on the day in "{clause.strip()}"')
        for one, other in (*TURNED, *(pair[::-1] for pair in TURNED)):
            for m in re.finditer(rf"\b{one} ([a-z]{{4,}})\b", clause, re.I):
                if re.search(rf"\b{other} {m[1]}\b", given, re.I) and not re.search(rf"\b{one} {m[1]}\b", f"{given} {question}", re.I):
                    out.append(f'the statements say "{other} {m[1]}", not "{m[0]}"')
        if re.search(r"\b(?:is|are) (?:\w+ )?(?:available|supported|included|offered)\b", clause, re.I) and all(re.search(r"\bin the future|\bcoming soon|\bis planned|\bnot yet\b", c.whole, re.I) for row in statements for c in row):
            out.append("the statements say that this is still to come")
        if near := turned(clause, statements):
            out.append(f'"{clause.strip()}" turns a statement round: the page says "{near}", and only one of the two denies something')
        before = named
    return list(dict.fromkeys(out))


def loose(answer: str, lines: list[str], question: str = "", names: Names | None = None) -> list[str]:
    """What the answer says that its own statements do not. Every entry is a reason to refuse it."""
    token = NAMES.set(names or Names())
    try:
        return _as_written(_loose(answer, lines, question), answer)
    finally:
        NAMES.reset(token)


def _as_written(reasons: list[str], answer: str) -> list[str]:
    """The rules read "no limit applies" as "unlimited applies". Whoever gets a reason, the agent or a person, looks for the words that were written."""
    if any('"' in reason for reason in reasons):
        clauses = [clause.strip() for clause in CLAUSE.split(answer)]
        for clause in (*clauses, *(re.sub(r"^(?:yes|no)[,.] ", "", clause, flags=re.I) for clause in clauses)):  # the rules leave out a yes or a no before it
            if (read := wording(clause).strip()) != clause:
                reasons = [reason.replace(f'"{read}"', f'"{clause}"') for reason in reasons]
    return reasons


def _loose(answer: str, lines: list[str], question: str) -> list[str]:
    given, out, said = "\n".join(map(wording, lines)), [], wording(answer)
    for m in re.finditer(r"\b(\d+) (?:\w+ ){0,2}\w+: ([^.:;]+)", said):  # "three tools: curl, grep and jq" counts its own list
        if len([x for x in re.split(r",(?: and| or)?| and | or ", m[2]) if x.strip()]) == int(m[1]):
            said = said.replace(m[0], m[0].removeprefix(m[1]))
    if not re.search(r"(?<![\w.])1(?![\w.])", answer) and not any(c.value == "1" and c.unit for c in claims(said)):
        said = re.sub(r"(?<![\w.])1(?![\w.])", " ", said)  # "one unit covers 4 KB" counts nothing
    if extra := sorted(numbers(said) - numbers(given) - numbers(question)):
        out.append(f"the number {', '.join(extra)} is in none of the statements. Do not calculate or estimate")
    if extra := sorted(rates(answer) - times(given) - rates(question)):
        out.append(f"the answer says per {', per '.join(x.removeprefix('1 ') for x in extra)}, and none of the statements does")
    if extra := [" ".join(filter(None, day)) for day in dates(answer) if not dated(" ".join(filter(None, day)), given)]:
        out.append(f"the date {', '.join(extra)} is in none of the statements")
    if extra := [" ".join(sorted(x)) for x in shares(answer) if not any(x & y for y in shares(given))]:
        out.append(f'no statement counts per "{", ".join(extra)}"')
    if re.search(r"\bnever\b", said, re.I) and not re.search(r"\b(?:never|not?|unlimited)\b", given, re.I):
        out.append('"never" does not follow from the statements')
    if m := ABOUT_THE_PAGE.search(said):  # "100 appears only in an example" was untrue: another line of the page gave it to people who are not signed in
        out.append(f'"{m[0]}" is a claim about all of the pages, and a few statements cannot bear it out. Leave it out')
    known = {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z][\w-]*", ' '.join(lines))} | {"i", "a", "you", "ip", *CODES.lower().split("|")} | {w.lower().rstrip("s") for w in NAMES.get().brand}
    named = {w for w in re.findall(r"(?<![.!?:] )(?<!^)(?<!\n)\b(?!(?:AU?|CA?|US|S)\$|Rs\b)([A-Z][\w-]*)", spelled_out(answer)) if w.lower().rstrip("s") not in known}
    spoken = frozenset().union(*(kinds for *_, kinds in who(given)))  # "each plan" speaks of Pro without naming it
    named |= {plan for plan in NAMES.get().first(answer) if plan not in spoken and any(w.lower().rstrip("s") not in known for w in plan.split())}
    if named:
        out.append(f"the answer names {', '.join(sorted(named))}, which the statements do not")
    if not stems(re.sub(r"^(?:yes|no)\b", "", said, flags=re.I)) - {"they", "do", "yes"}:
        out.append('the answer says only yes or no. Say what the page says')
    own = "|".join(re.escape(b) for b in NAMES.get().brand if LINK.search(b))  # GitLab.com is a name, and GitLab.com/login is a link
    if LINK.search(re.sub(rf"(?<![\w./@-])(?:{own})(?![\w/@:-]|\.\w)", "it", answer) if own else answer):
        out.append("the answer holds a link. The message shows the page by itself")
    if code := [w for w in re.split(r"[\s,;]+", answer) if re.search(r"[|$=<>{}\\~]|^-\w|^--", w.strip("`.:()\"'*")) and w.strip("`.:()\"'*") not in given and not re.fullmatch(r"(?:AU?|CA?|US|S)?\$\d+(?:[.,]\d+)*[.,]?", w)]:
        out.append(f"the answer holds {', '.join(code)}, which looks like a command and is in none of the statements")
    if len(answer.split()) > 110:
        out.append("the answer is longer than 110 words")
    rows = [cells(line) for line in lines]
    return out + unsaid(said, given, rows, wording(question)) + denies_alone(said, rows, wording(question)) + promises_alone(said, rows)


def loosely(text: str) -> str:
    """People write MB for MiB."""
    return re.sub(r"\b([KMG])iB\b", r"\1B", text)


def gone_amounts(text: str, lines: list[str], names: Names | None = None) -> list[str]:
    """The amounts of the text that no line gives, for any plan or thing: "2 GB". A reader who sees a few lines cannot know that, and this has read them all."""
    token = NAMES.set(names or Names())
    try:
        amounts = [(claim, clause) for clause in CLAUSE.split(wording(loosely(text))) for claim in claims(clause) if claim.unit and claim.value != "unlimited"]
        rows = [piece for line in lines for c in cells(loosely(line)) for piece in c.by_plan()] if amounts else []
        return list(dict.fromkeys(f"{claim.value} {claim.unit}" for claim, clause in amounts if not any(gives(claim, clause, c) for c in rows)))
    finally:
        NAMES.reset(token)


def same_amounts(text: str, lines: list[str], names: Names | None = None, most: int = 12) -> list[int]:
    """The lines that give an amount of the text, in any unit: those first that share the most words with the sentence it stands in. A search for words alone loses
    "Worker size: 10 MB" among a hundred lines that speak of Workers."""
    token = NAMES.set(names or Names())
    try:
        found: dict[int, float] = {}
        amounts = [(claim, clause) for clause in CLAUSE.split(wording(loosely(text))) for claim in claims(clause) if claim.unit]
        rows = [[piece for c in cells(loosely(line)) for piece in c.by_plan()] for line in lines] if amounts else []
        for claim, clause in amounts[:8]:
            words = stems(nameless(clause))
            for i, row in enumerate(rows):
                if not EXAMPLE.search(lines[i]) and any(gives(claim, clause, c) for c in row):
                    there = stems(nameless(lines[i]))
                    found[i] = max(found.get(i, 0), (1 + len(words & there)) / (3 + len(there)) ** 0.5)
        return sorted(found, key=lambda i: -found[i])[:most]
    finally:
        NAMES.reset(token)


def bears(said: str, lines: list[str], question: str = "", names: Names | None = None) -> bool:
    """Do the lines carry this part of an old answer? Every amount, rate and day in it has to stand in them, in any unit. It may be less exact than they are,
    for example leave out the plan: it is only tied to the lines here, and nobody is sent it."""
    token = NAMES.set(names or Names())
    try:
        lines = [loosely(line) for line in lines]
        text, given = wording(re.sub(rf"\bone (?!{TIMES})", "a ", loosely(said))), "\n".join(map(wording, lines))  # "on behalf of one incoming request" counts nothing
        here, asked = [piece for line in lines for c in cells(line) for piece in c.by_plan()], _asked(question)
        amounts = [(claim, clause) for clause in CLAUSE.split(text) for claim in claims(clause)]
        found = [{gives(claim, clause, cell) for cell in here} for claim, clause in amounts]
        held = [(True in some or False not in some and claim.value in numbers(given), _theirs(claim, asked)) for (claim, _), some in zip(amounts, found, strict=True)]
        if not all(there or theirs for there, theirs in held) or held and not any(there for there, _ in held):  # a number of the question needs no line, but one has to stand on the page
            return False
        if any(_apart(clause, [c for c, spoken in amounts if spoken == clause and c.unit and not _theirs(c, asked)], here, lines) for clause in dict.fromkeys(c for _, c in amounts)):
            return False
        alike = len(stems(nameless(text)) & stems(given))  # an amount with its unit says more than a word
        return all(dated(" ".join(filter(None, day)), given) for day in dates(said)) and alike > (0 if any(claim.unit for claim, _ in amounts) else 1)
    finally:
        NAMES.reset(token)


def _asked(question: str) -> list[Claim]:
    return [claim for clause in CLAUSE.split(wording(loosely(question))) for claim in claims(clause)]


def _theirs(claim: Claim, asked: list[Claim]) -> bool:
    """Is it the person's own figure? "2 projects" in the question is not the 2 GB of the answer."""
    return any(claim.value == x.value and ((x.unit, x.noun) == (claim.unit, claim.noun) or not x.unit and not x.noun) for x in asked)


def _near(claim: Claim, part: str) -> bool:
    return bool(stems(" ".join(claim.around)) & stems(wording(part))) or not stems(" ".join(claim.around))


def _kind_of(claim: Claim) -> str:
    """Amounts are only compared within one kind: seconds with minutes, KB with GB, pulls with pulls."""
    return next((name for name, table in (("time", SECONDS), ("size", KILOBYTES)) if claim.unit in table), claim.unit or claim.noun)


def _grouped(value: str, unit: str) -> str:
    whole, _, part = value.partition(".")
    if unit == "INR" and len(whole) > 3:  # as people in India write it: 1,20,000
        whole = re.sub(r"(?<=\d)(?=(?:\d\d)+$)", ",", whole[:-3]) + "," + whole[-3:]
    else:
        whole = f"{int(whole):,}"
    return f"{whole}.{part:<02}" if part and unit in MONEY.values() else f"{whole}.{part}" if part else whole


def in_words(claim: Claim, behind: str | None = None) -> str:
    """The amount as a letter says it: "40 pulls per hour", "$9 per month", "unlimited pulls". behind: what it counts for, in the words of a page, see on_page()."""
    sign = next((s for s, code in MONEY.items() if code == claim.unit), "")
    value = claim.value if claim.value == "unlimited" else f"{sign}{_grouped(claim.value.rstrip('%'), claim.unit)}{'%' if claim.value.endswith('%') else ''}"
    one, unit = claim.value == "1", "" if sign else claim.unit or claim.noun
    if unit and unit not in KILOBYTES and not one and unit not in CODES.split("|"):
        unit = f"{unit[:-1]}ies" if re.search(r"[^aeiou]y$", unit) else f"{unit}s"
    return " ".join(x for x in (value, unit, claim.value != "unlimited" and (_per(claim.direct) if behind is None else behind)) if x)


def _per(rate: str) -> str:
    count, _, length = rate.partition(" ")
    return f"per {length}" if count == "1" else f"per {rate}s" if rate else ""


@dataclass(frozen=True)
class Amount:
    claim: Claim
    clause: str
    cell: Cell  # the place on the page that gives it
    whose: frozenset[str]
    line: str = ""  # the whole line, with its own units


# What a page writes behind an amount and says for how much of it: "$20 per user per month", "$0.50 per additional million requests", "$6 each".
_NO_THING = rf"per|each|every|and|or|but|for|on|in|of|to|with|when|if|is|are|was|were|max|plus|includ\w*|after|up|(?:{TIMES})s?"
_THING = rf"(?:\b(?:per|for each|for every)\b|/) ?((?:(?:additional|extra|further) )?(?:\d+\b)?(?: ?(?!(?:{_NO_THING})\b)[A-Za-z][\w-]*){{0,3}})(?=$|[.,;:)(+/]| (?:{_NO_THING})\b| /)"
_BEHIND = re.compile(rf"(?P<time>{RATE.pattern})|{_THING}|\b(?P<each>each)\b(?=$|[ .,;:)])", re.I)


def _counts_for(text: str, money: bool) -> tuple[list[str], str] | None:
    """The things and the period that an amount counts for, read from the words behind it, or from the heading of its column. None if they cannot be read."""
    things, often, at = [], "", 0
    while m := _BEHIND.search(text, at):
        if VALUE.search(text[at : m.start()]):
            break  # another amount comes first, and the rest is about that one
        if m["time"] and not (money and re.match(r"(?:in|within|over)\b", m["time"], re.I)):  # "$5 back within 30 days" is no price for 30 days
            often = often or next(iter(rates(m["time"])))
        elif not m["time"]:
            things += ["each" if m["each"] else "per " + re.sub(r"\d+", _many, m[4].strip())]
        at = m.end()
    return None if re.search(r"/|\b(?:per|for each|for every)\b", text[at:]) or "per " in things else (things, often)


def _many(m: re.Match) -> str:
    n = int(m[0])
    size, word = next(((size, word) for size, word in ((10**9, "billion"), (10**6, "million")) if n and n % size == 0), (0, ""))
    return f"{n:,}" if not word else word if n == size else f"{n // size:,} {word}"


def _behind(x: Amount) -> tuple[list[str], str] | None:
    """What this amount counts for on its page. A period that stands elsewhere in the sentence belongs to another amount, unless the answer gives this one the same period:
    "100 GB per month are included, and each extra GB costs $0.07" is no price per month."""
    text, money, value = x.cell.text, x.claim.unit in MONEY.values(), x.claim.value
    after = [re.split(r"[,;(+]|\.(?!\d)| (?:and|or|but|while)\b", text[m.end() :], maxsplit=1)[0] for m in VALUE.finditer(_undated(text)) if m[0].lower() == value]
    read = [_counts_for(rest, money) for rest in after]
    if not read or None in read or any(found != read[0] for found in read):
        return None
    things, often = read[0]
    if x.cell.column:
        heading, label = _counts_for(x.cell.column, money), _counts_for(x.cell.label, money)
        if not heading or not label:
            return None
        return [*dict.fromkeys([*things, *heading[0], *label[0]])], often or heading[1]
    others = rates(text) - {f"{value} {x.claim.unit}"} - {c.direct for c in claims(text) if c.value != value}
    if not often and others:
        return (things, x.claim.direct) if x.claim.direct in others else None
    return things, often


def on_page(x: Amount) -> str:
    """The amount as its page gives it, with all that it counts for and in the unit of the page: "$20 per user per month", "64 MiB".
    Nothing if that cannot be read off the line. Then no program writes a sentence about it, because nobody checks what a program writes."""
    if x.claim.value == "unlimited":
        return in_words(x.claim)
    if not (found := _behind(x)) or f"per {x.claim.unit}" in found[0]:
        return ""
    binary = f"{x.claim.unit[:1]}iB"
    claim = replace(x.claim, unit=binary) if x.claim.unit in KILOBYTES and re.search(rf"(?<![\w.]){re.escape(x.claim.value)}[ -]?{binary}\b", wording(x.line)) else x.claim
    return in_words(claim, " ".join([*found[0], _per(found[1])]).strip())


def _stands(text: str, lines: list[str], question: str) -> list[Amount]:
    """The amounts of an answer, each with the cell of these lines that gives it. One that no line gives, or that the person named in the question, is left out."""
    rows, asked, out = {piece: line for line in lines for c in cells(loosely(line)) for piece in c.by_plan()}, _asked(question), []
    before = [frozenset()]
    for clause in CLAUSE.split(wording(loosely(text))):
        named = [kinds for *_, kinds in groups(clause)] or before
        for claim in claims(clause):
            if not (claim.unit or claim.noun) or claim.noun == A_CODE or _theirs(claim, asked):
                continue
            places = [c for c in rows if gives(claim, clause, c) and (not c.about or not any(named) or any(c.whose(claim) & kinds for kinds in named))]
            if places:
                words = stems(nameless(clause))
                best = max(places, key=lambda c: (len(words & stems(c.column or c.text)), len(words & stems(c.whole))))
                out.append(Amount(claim, clause, best, best.whose(claim), rows[best]))
        before = named
    return out


def _same_people(one: frozenset[str], other: frozenset[str]) -> bool:
    return bool(one & other) or not one or not other


def _subject(cell: Cell) -> set[str]:
    """What a cell counts, without the number, the period and the plan: a "Pull rate limit per hour" is one thing, and "Pulls per month" is another."""
    return stems(nameless(RATE.sub(" ", cell.column or VALUE.sub(" ", cell.text)))) - NO_SUBJECT


def _alike(one: Cell, other: Cell) -> float:
    mine, theirs = _subject(one), _subject(other)
    return len(mine & theirs) / len(mine | theirs) if mine | theirs else 0.0


def _pieces(lines: list[str]) -> list[Cell]:
    return [piece for line in lines for c in cells(loosely(line)) for piece in c.by_plan()]


def _own_half(x: Amount) -> Cell:
    """The part of the sentence that holds the amount: in "Pro costs $12 per month, and builds are included" the price is not one for builds."""
    halves = [part for part in re.split(r"(?:,? (?:and|or|but|while)|[,;])(?= )", x.cell.text) if x.claim.value in {m[0].lower() for m in VALUE.finditer(_undated(part))}]
    return replace(x.cell, text=halves[0]) if len(halves) == 1 and not x.cell.column else x.cell


def _same_matter(was: Amount, now: Amount) -> bool:
    """Is the new figure given for what the old one was given for? On one plan a price may be for the plan, or for one more seat."""
    def about(x: Amount) -> set[str]:
        half = _own_half(x)
        return _topic(half, x.claim.unit) or (set() if x.claim.unit in MONEY.values() and who(half.text) else _topic(x.cell, x.claim.unit))  # "Pro costs $12" is all there is to say

    def bracketed(x: Amount) -> set[str]:
        return stems(" ".join(re.findall(r"\(([^()]*)\)", f"{x.cell.label} {x.cell.column}"))) & stems(x.clause)

    if was.claim.unit in MONEY.values() and now.claim.value != "unlimited" and bool(rates(_own_half(was).text)) != bool(rates(_own_half(now).text)):
        return False  # so much each, and so much a month
    if bracketed(was) != bracketed(now):
        return False  # "64 MB, uncompressed" did not take the place of 3 MB, if the page and the answer both say that it is another measure
    mine, theirs = about(was), about(now)
    return bool(mine & theirs) or not mine and not theirs


def pairs(old: str, old_lines: list[str], new: str, new_lines: list[str], question: str = "", before: list[str] = ()) -> list[tuple[Amount, Amount]]:
    """The amounts of an old answer beside those of the new one that took their place: the same kind of thing, for the same people, and in the lines both times.
    before: all lines of the page then. An amount of today that it gave already took nobody's place."""
    then, today, out = _stands(old, old_lines, question), _stands(new, new_lines, question), []
    were, are = _pieces([line for line in before if not EXAMPLE.search(line)] or old_lines), _pieces(new_lines)
    kin = {i: [(c, held) for c in were if (held := gives(x.claim, x.clause, c)) is not None and _same_people(x.whose, c.about)] for i, x in enumerate(today)}  # the cells of then that speak of the same kind of thing
    halves = [_own_half(x) for x in today]
    for was in then:
        ours_then = _own_half(was)
        fits = [i for i, x in enumerate(today) if _kind_of(x.claim) == _kind_of(was.claim) and _same_people(was.whose, x.whose) and _same_matter(was, x)]
        if any(gives(was.claim, was.clause, c) and _same_people(was.whose, c.about) for c in are):
            continue  # the page still says it
        others = {i: [c for c, held in kin[i] if not gives(was.claim, was.clause, c)] for i in fits}
        ours = {i: max([_alike(halves[i], ours_then), *(_alike(halves[i], c) for c, _ in kin[i] if gives(was.claim, was.clause, c))]) for i in fits}  # a page says one thing in several places, and one of them is worded like today's
        news = lambda i, ours=ours: today[i].claim.value == "unlimited" or not any(held and _alike(halves[i], c) >= ours[i] for c, held in kin[i])  # noqa: E731
        fits = [i for i in fits if news(i) and all(_alike(halves[i], c) <= ours[i] for c in others[i])]  # else a closer relative of our amount stood on that page, and this took its place
        closest = max((_alike(ours_then, halves[i]) for i in fits), default=0)
        fits = [today[i] for i in fits if _alike(ours_then, halves[i]) == closest]
        said = lambda x: on_page(x) or in_words(x.claim)  # noqa: E731
        if len({said(x) for x in fits}) == 1 and said(was) != said(fits[0]):
            out.append((was, fits[0]))
    return out


def _of_what(amount: Amount) -> str:
    """ "5 GB" alone says little. The heading of its column says of what: "for private repository storage"."""
    column = RATE.sub("", amount.cell.column).strip()
    if not column or amount.claim.unit not in {*KILOBYTES, *SECONDS} or len(_subject(amount.cell)) < 2 or who(column) or re.search(r"\d|[(/]", column):
        return ""
    return f" for {column[0].lower() if column[1:2].islower() else column[0]}{column[1:]}"


def what_changed(old: str, old_lines: list[str], new: str, new_lines: list[str], question: str = "", names: Names | None = None, before: list[str] = (), after: list[str] = (), told: bool = True) -> str:
    """The sentence on what changed, from the lines alone: "The page said 40 pulls per hour. It now says 200 pulls per 6 hours." Empty if no two amounts belong together.
    old_lines: empty if the page never said it. Then the sentence sets our own words against the page, unless the person did not read them (told is False).
    before, after: all lines of the page then and today. An amount that none of today's gives is gone, and that can be said without a counterpart."""
    token = NAMES.set(names or Names())
    try:
        if not old_lines:
            today, asked = _stands(new, new_lines, question), _asked(question)
            said = [(claim, clause) for clause in CLAUSE.split(wording(loosely(old))) for claim in claims(clause) if claim.noun != A_CODE and not _theirs(claim, asked)]
            alone = lambda some, x: sum(_kind_of(c) in (_kind_of(x), "") for c in some) == 1  # noqa: E731  "100 or 200 pulls": nobody knows which one was meant
            one = [(c, x) for x in today for c, clause in said if _kind_of(c) == _kind_of(x.claim) and not gives(c, clause, x.cell) and alone([c for c, _ in said], x.claim) and alone([y.claim for y in today], x.claim)]
            return f"I told you {in_words(one[0][0])}. The page says {there}." if len(one) == 1 and told and (there := on_page(one[0][1])) else ""
        found = [(a, b) for a, b in dict.fromkeys((on_page(a), on_page(b)) for a, b in pairs(old, old_lines, new, new_lines, question, before)) if a and b][:2]
        if found:
            return f"The page said {' and '.join(a for a, _ in found)}. It now says {' and '.join(b for _, b in found)}."
        rows = _pieces(after)
        lost = [x for x in _stands(old, old_lines, question) if x.claim.unit and x.claim.value != "unlimited" and not any(gives(x.claim, x.clause, c) for c in rows)] if after else []
        gone = list(dict.fromkeys(said + _of_what(x) for x in lost if (said := on_page(x))))[:2]
        had = _pieces([old])
        if gone and any(not any(gives(x.claim, x.clause, c) for c in had) for x in _stands(new, new_lines, question)):  # beside a new figure "it no longer gives one" would read as if the page had fallen silent
            return f"The page said {' and '.join(gone)}. It no longer does."
        return f"The page said {' and '.join(gone)}. It no longer gives {'those figures' if len(gone) > 1 else 'that figure'}." if gone else ""
    finally:
        NAMES.reset(token)


JUMP = 5  # five times as much, or a fifth. Limits do change like that, and a page with a slip in it looks the same


def _size(amount: Amount) -> tuple[float, tuple[list[str], bool]] | None:
    """The amount in one base unit and per second, so that 100 per hour and 600 per 6 hours are the same, and what it counts for. Only two that count for the same can be compared."""
    if amount.claim.value == "unlimited" or not float(amount.claim.value.strip("%")) or not (behind := _behind(amount)):
        return None
    things, often = behind
    size = float(amount.claim.value.strip("%")) * next((t[amount.claim.unit] for t in (SECONDS, KILOBYTES) if amount.claim.unit in t), 1)
    return size / _span(often) if often else size, (things if amount.claim.unit in MONEY.values() else [], bool(often))  # "per request" and "per invocation" are two names, and a price per seat is another price


def jump(old: str, old_lines: list[str], new: str, new_lines: list[str], question: str = "", names: Names | None = None, before: list[str] = ()) -> dict[str, str]:
    """{"from": "$12 per month", "to": "$1.20 per month"} if a figure became five times as large or as small from one version of the page to the next. That may be true, and it may be a slip on the page."""
    token = NAMES.set(names or Names())
    try:
        for was, now in pairs(old, old_lines, new, new_lines, question, before):
            one, other = _size(was), _size(now)
            if one and other and one[1] == other[1] and max(one[0] / other[0], other[0] / one[0]) >= JUMP * 0.999:
                return {"from": on_page(was), "to": on_page(now)}
        return {}
    finally:
        NAMES.reset(token)


def another_matter(old: str, new: str, question: str = "", names: Names | None = None) -> bool:
    """Does the old answer give an amount, a plan or a subject that the new one is silent about? "Version checks do not count towards usage pricing" and "do not count towards pull rate limits" are two rules.
    What the new answer only adds is no such difference."""
    token = NAMES.set(names or Names())
    try:
        rows, asked = _pieces([new]), _asked(question)
        said = [(claim, clause) for clause in CLAUSE.split(wording(loosely(old))) for claim in claims(clause) if (claim.unit or claim.noun) and not _theirs(claim, asked)]
        if any(not any(gives(claim, clause, c) for c in rows) for claim, clause in said):
            return True
        had, has = (frozenset().union(*(kinds for *_, kinds in who(wording(text)))) for text in (old, new))
        return bool(had and has and not had & has) or any(subject.search(old) and not subject.search(new) for subject in HARMFUL[:3])
    finally:
        NAMES.reset(token)


def replaced_by(old: str, old_lines: list[str], every: list[str], question: str = "", names: Names | None = None, before: list[str] = ()) -> list[int]:
    """The lines of today that give another figure for the same thing and the same people as a figure that is gone: "Pull rate limit per 6 hours: 200" for 40 per hour."""
    token = NAMES.set(names or Names())
    try:
        lost = [x for x in _stands(old, old_lines, question) if not any(gives(x.claim, x.clause, c) and _same_people(x.whose, c.about) for c in _pieces(every))]
        fits = lambda x, c: gives(x.claim, x.clause, c) is False and _same_people(x.whose, c.about) and (_alike(x.cell, c) >= 0.6 or bool(x.whose & c.about) and _one_topic(x, c))  # noqa: E731
        there = set(before)  # a line that stood beside the old one took nobody's place
        return [i for i, line in enumerate(every) if line not in there and not EXAMPLE.search(line) and any(fits(x, c) for x in lost for c in _pieces([line]))][:3]
    finally:
        NAMES.reset(token)


NO_TOPIC = NO_SUBJECT | stems("account user customer member limit limits rate rates maximum number total amount up to authenticated signed anonymous personal use free paid basic has have had make offer receive come be is are can may")
PEOPLE = re.compile(r"\b(?:users?|members?|seats?|persons?|people)\b", re.I)
SCHEDULED = re.compile(r"\b(?:until|before|starting|from|as of|effective|after|will|was|were|previously|legacy|additional|extra|beyond|above|over|overage|further|trial|promotion\w*|discount\w*)\b", re.I)


# Words that do not say what a figure is for: "we keep logs for 14 days" and "logs are kept for 30 days" are both about logs.
SMALL_WORDS = stems("following our its their they only when while also now all with within into using possible available keep kept large largest size hrs") | {"th"}  # "the", as stems() cuts it


def _topic(cell: Cell, unit: str = "") -> set[str]:
    """What it is about, without the words that any limit has and without the name of the service: "100 Docker Hub pulls an hour" and "Pull rate limit per 6 hours" are both about pulls.
    What the service counts has one name, so "100 image pulls" are pulls. A price needs no word that says it is one."""
    words = (_subject(cell) | stems(nameless(cell.label))) - NO_TOPIC - SMALL_WORDS - stems(" ".join(NAMES.get().brand))
    whole = lambda w, pattern: any(re.fullmatch(pattern, w + end, re.I) for end in ("", "e", "s", "es"))  # a stem has lost its ending  # noqa: E731
    named = lambda w: next((name for name, pattern in NAMES.get().counted if whole(w, pattern)), w)  # noqa: E731
    return {x for w in words if not (unit in MONEY.values() and whole(w, MONEY_TALK.pattern)) for x in stems(named(w)) or {w}}


def _one_topic(x: Amount, c: Cell) -> bool:
    """Are both about the same thing? A price or a number of users may stand beside the plan with no other word, and then the plan has to be the same."""
    mine, theirs = _topic(x.cell, x.claim.unit), _topic(c, x.claim.unit)
    if re.search(r"\brate\b", c.text) and not re.search(r"\d", c.text) and not re.search(r"\brate\b", x.cell.text):
        return False  # "no pull rate limit" says how fast, and not how many in a month
    letter = lambda cell: set(re.findall(r"\b[Cc]lass ([A-Z]|\d+)\b", cell.whole))  # "Class A operations" are other ones than "Class B operations"  # noqa: E731
    return mine == theirs and letter(x.cell) == letter(c) and (bool(mine) or bool(x.whose & c.about) and (x.claim.unit in MONEY.values() or bool(PEOPLE.fullmatch(x.claim.unit or x.claim.noun))))


def _row(cell: Cell) -> dict[str, str]:
    """The other cells of its row, by their columns: the machine and its memory for a price."""
    parts = re.split(r"(?<=[.;]) ", wording(loosely(cell.whole)))
    return dict(part.rstrip(".;").split(": ")[-2:] for part in parts if ": " in part and cell.text not in part)


def _another_row(one: Cell, other: Cell, elsewhere: bool) -> bool:
    """Are these two rows about two things? A machine with 2 GB costs less than the same machine with 4 GB, and "Personal (authenticated)" and "Personal" are the same people.
    On two pages the first cell alone says what a row is about: another word in the cell on support is no reason for another price."""
    mine, theirs = _row(one), _row(other)
    kinds = lambda text: frozenset().union(*(found for *_, found in who(text)))  # noqa: E731
    same = lambda a, b: bool(kinds(a) & kinds(b)) or not (kinds(a) and kinds(b)) and re.findall(r"[^\W_]+", a.lower()) == re.findall(r"[^\W_]+", b.lower())  # noqa: E731
    shared = [column for column in (list(mine)[:1] if elsewhere else mine) if column in theirs]
    return any(not same(mine[column], theirs[column]) for column in shared)


def _halves(cell: Cell) -> list[Cell]:
    """ "Growth costs $29 per month and allows 25 seats" gives two things, and each is compared for itself."""
    parts = re.split(r",? and |, ", cell.text)
    return [cell] if cell.column or len(parts) < 2 or not all(VALUE.search(RATE.sub(" ", part)) for part in parts) else [replace(cell, text=part) for part in parts]


def _figures(cell: Cell) -> set[str]:
    return {m[0].lower() for m in VALUE.finditer(RATE.sub(" ", cell.text))}


def _two_things(x: Amount, piece: Cell) -> bool:
    """Within one page two figures with two periods are two limits, and so are two under two headings, and two that stand beside other figures:
    "$42 a year for $5 of usage" and "$420 a year for $50 of usage"."""
    heading = lambda cell: cell.whole.split(": ")[0]  # noqa: E731
    beside = _figures(x.cell) - {x.claim.value}
    return rates(x.cell.whole) != rates(piece.whole) or heading(x.cell) != heading(piece) or bool(beside) and len(_figures(piece)) > 1 and not beside <= _figures(piece)


def _disagrees(x: Amount, piece: Cell, named: set[str]) -> bool:
    """Does the piece give another figure than this amount for the same thing and the same people? named: every figure of the answer."""
    if not (x.whose & piece.about or not x.whose and not piece.about):
        return False
    mine = next((half for half in _halves(x.cell) if x.claim.value in _figures(half)), x.cell)
    another_offer = lambda c: x.claim.unit in MONEY.values() and rates(mine.text) and rates(c.text) and not rates(mine.text) & rates(c.text)  # "$29 per month" and "$290 per year": who pays for a year pays less  # noqa: E731
    return any(gives(x.claim, x.clause, c) is False and not another_offer(c) and _one_topic(replace(x, cell=mine), c) and not named & (set(VALUE.findall(c.text)) - set(VALUE.findall(mine.text))) for c in _halves(piece))


def rival(answer: str, given: list[str], every: list[str], question: str = "", names: Names | None = None, pages: list[str] = ()) -> list[int]:
    """The lines that give another figure for the same thing and the same people as the answer does, on any page. Then two pages of one service disagree, and a person has to say which one holds.
    pages: the page of each line. The writers of two pages do not see each other's, so there two periods or two headings are no excuse."""
    token = NAMES.set(names or Names())
    try:
        mine, out = [x for x in _stands(answer, given, question) if not SCHEDULED.search(x.cell.text)], []
        home = {c.whole: pages[i] for i, line in enumerate(every) if pages and line in given for c in _pieces([line])}  # an answer may stand on two pages, and each figure on one of them
        named = {c.value for clause in CLAUSE.split(wording(loosely(answer))) for c in claims(clause)}
        for i, line in enumerate(every):
            if line in given or not mine or EXAMPLE.search(line) or re.search(r"\bexample \d", line, re.I) or SCHEDULED.search(line) or DATE.search(line):
                continue
            elsewhere = lambda x, i=i: bool(home) and pages[i] != home.get(x.cell.whole, pages[i])  # noqa: E731
            if any(_disagrees(x, c, named) and not _another_row(x.cell, c, elsewhere(x)) and (elsewhere(x) or not _two_things(x, c)) for c in _pieces([line]) for x in mine):
                out.append(i)
        return out
    finally:
        NAMES.reset(token)


ASKS = {"bytes": re.compile(r"\bhow (?:big|large)\b|\bsize\b|\bhow much (?:\w+ ){0,3}(?:storage|space|memory|data|disk)\b", re.I), "time": re.compile(r"\bhow long\b|\btime ?out\b|\bduration\b", re.I)}


# A sentence that settles a matter without a figure: "refunds are not possible", "it is free now", "extra pulls are blocked".
SETTLES = re.compile(r"\b(?:no|not|never|none|nobody|nothing|cannot|without|discontinued|retired|cancell?ed|ended|removed|deleted|blocked|refused|rejected|disabled|unavailable|immediately|at once|as (?:many|much)|only (?:for|on|available|with|in|to)|available only|only(?=[.,;]|$)|(?:billed|charged|priced) (?:by|for)|(?:is|are|be) (?:\w+ )?(?:free|sold|optional)|free of charge|add-?ons?|separately|on (?:request|demand)|(?:extra|additional) (?:cost|charge|fee))\b", re.I)


def _rule_instead(old: str, new: str, before: list[str]) -> bool:
    """Does the new answer say a rule about the same thing that holds in place of the figure? A rule that the page gave before as well is no news.
    "The pages no longer state how many. The minutes reset every month" gives none."""
    about = lambda text: _denied(PEOPLE.sub(" people ", wording(text)))  # noqa: E731
    subject, silent = about(VALUE.sub(" ", RATE.sub(" ", wording(old)))), LEFT_OUT.search(new)
    there = [about(x) for x in before if SETTLES.search(nameless(wording(x)))]
    for part in re.split(r"(?<=[.!?;:]) |,? (?:and|but|while|which|that|so)\b ", wording(new)):
        words = about(part)
        if LEFT_OUT.search(part) or re.search(r"\bfigures?\b|\bnumbers? of\b", part, re.I) or not SETTLES.search(nameless(part)) or any(words <= x for x in there):
            continue
        if words & subject or not silent and re.match(r"(?:no, )?(?:it|this|that|they|these)\b", part, re.I):
            return True
    return False


def nothing_instead(old: str, new: str, every: list[str], question: str = "", names: Names | None = None, before: list[str] = ()) -> bool:
    """Is a figure of the old answer on no page any more, and does the new answer bring neither a figure nor a rule in its place? Then there is nothing to correct it with, and it is taken back.
    A figure that the old answer gave as well is no new one: "1 private repository" is no answer to somebody who asked how big it may get. before: all lines of the page then."""
    token = NAMES.set(names or Names())
    try:
        if not gone_amounts(old, every, names) or set(dates(new)) - set(dates(old)):
            return False
        had, today, asked = _pieces([old]), [(claim, clause) for clause in CLAUSE.split(wording(loosely(new))) for claim in claims(clause) if claim.unit or claim.noun or claim.value == "unlimited"], _asked(question)
        # "The old 200-minute figure is not present" brings no figure
        today = [(claim, clause) for claim, clause in today if not (re.search(r"\b(?:old|earlier|previous|former)\b|\b(?:gone|not (?:present|there))\b", clause, re.I) and any(gives(claim, clause, c) for c in had))]
        if any(not _theirs(claim, asked) and not (any(gives(claim, clause, c) for c in had) or claim.value == "unlimited" and "unlimited" in wording(old)) for claim, clause in today):
            return False
        if not today and _rule_instead(old, new, before):
            return False
        lost = {("bytes" if unit in KILOBYTES else "time" if unit in SECONDS else unit) for unit in (x.split(" ", 1)[1] for x in gone_amounts(old, every, names))}
        return not today or bool(LEFT_OUT.search(new)) and any(kind in lost and words.search(question) for kind, words in ASKS.items())
    finally:
        NAMES.reset(token)


def what_still_holds(old: str, old_lines: list[str], every: list[str], question: str = "", names: Names | None = None) -> tuple[list[str], list[int]]:
    """Of an old answer with several figures: those that no page gives any more, and the lines of today that still give another one for the same thing and the same people.
    Whoever was told "3 projects with up to 500 MB each" need not give up the 3 projects because the 500 MB are gone."""
    token = NAMES.set(names or Names())
    try:
        then, rows = _stands(old, old_lines, question), {c: i for i, line in enumerate(every) if not EXAMPLE.search(line) for c in _pieces([line])}
        lost, held = [x for x in then if not any(gives(x.claim, x.clause, c) for c in rows)], []
        for x in then:
            there = [c for c in rows if gives(x.claim, x.clause, c) and _same_people(x.whose, c.about) and _same_matter(x, replace(x, cell=c))]
            held += [rows[max(there, key=lambda c, x=x: _alike(x.cell, c))]] if there else []
        return list(dict.fromkeys(in_words(x.claim) for x in lost)), list(dict.fromkeys(held)) if lost else []
    finally:
        NAMES.reset(token)


# What costs somebody money, data or an account if the answer about it is wrong. Each entry is one subject: a line about refunds speaks about a refund and not about a fee.
HARMFUL = [re.compile(words, re.I) for words in (
    r"\b(?:refund\w*|reimburs\w*|money[ -]?back|money (?:\w+ )?back|credited back|paid back|pays? (?:\w+ ){0,3}back|chargebacks?)\b", r"\b(?:charge[ds]?|charging|bill(?:ed|ing|s)?|fees?|costs?|pric(?:e|es|ed|ing)|pay|pays|paid|payments?|free of charge)\b",
    r"\b(?:delet\w*|eras\w*|wiped?|purg\w*|los[et]s?|losing|recover\w*|restor\w*|backups?|retention)\b", r"\b(?:secur\w*|encrypt\w*|passwords?|two-factor|2fa|mfa|sso|private|public|access|permissions?|vulnerab\w*|leak\w*|exposed?)\b",
)]  # fmt: skip


# What an answer may promise and a page deny, or the other way round. To delete and to restore are two things: "deleted projects cannot be restored" does not deny that they are deleted.
PROMISED = [HARMFUL[0], *(re.compile(words, re.I) for words in (r"\b(?:delet|eras|wip|purg)\w*", r"\b(?:recover|restor)\w*", r"\bback(?:ed|s)? ?ups?\b"))]
ALREADY_GONE = re.compile(r"(?:^|(?<=[,.:;] )|\b(?:a|an|the|any|your|of|from|all|no) )(?:deleted|erased|purged|wiped) (?=[a-z])", re.I)  # "deleted images stay for 30 days" speaks of images


def _denies(text: str, subject: re.Pattern) -> bool:
    """Does it deny this very thing? A refund is denied by any "not" beside it, and the rest only by one that stands right before the word."""
    text = re.sub(r"\bnot only\b", "", text)
    return bool(NEGATES.search(text) or re.search(r"\b(?:exclud\w*|impossible|unavailable|refused|rejected)\b", text, re.I)) if subject is PROMISED[0] else bool(re.search(rf"{NEGATES.pattern}(?: [\w'-]+){{0,3}}? {subject.pattern}", text, re.I))


def _another_case(clause: str, cell: str) -> bool:
    """Does the clause hold on a condition that the line does not name?"""
    m = re.search(r"\b(?:if|when|unless|until) ([^,.;]*)", clause, re.I)
    return bool(m and not stems(m[1]) & stems(cell))


def _clauses(answer: str) -> list[str]:
    """The answer in pieces that promise or deny one thing, without a leading yes or no and without what it says is missing on the page."""
    bare = re.sub(r"^(?:yes|no)\b(?:[,.:;!]+ ?| (?=(?:you|it|the|there|they|this|that|we|I)\b)|$)", "", wording(answer), flags=re.I)  # "No refunds are given" keeps its "no"
    return [ALREADY_GONE.sub(" ", c) for c in CLAUSE.split(bare) if not LEFT_OUT.search(c)]


def promises_alone(answer: str, statements: list[list[Cell]]) -> list[str]:
    """What the answer promises about money or data although its own statements only deny it: "you can get a refund" beside "payments are not refundable".
    A clause with a number or a condition may speak of the time or the case that the denial leaves open, and is compared elsewhere."""
    out, there = [], [ALREADY_GONE.sub(" ", c.text) for row in statements for c in row]
    for clause in _clauses(answer):
        if VALUE.search(clause) or HOLDS_BACK.search(clause):
            continue
        for subject in PROMISED:
            about = [text for text in there if subject.search(text)] if subject.search(clause) else []
            if about and all(_denies(text, subject) and not _another_case(clause, text) for text in about):
                out.append(f'"{clause.strip()}" promises what a statement denies: "{about[0].strip()}"')
                break
    return out


def against(answer: str, lines: list[str], question: str = "", names: Names | None = None) -> list[int]:
    """The lines that deny what the answer promises about money or data, or promise what it denies: "you get a full refund" beside "the unused portion is not refundable".
    That settles nothing by itself, because the two may speak of different cases. But a person has to see it first."""
    token = NAMES.set(names or Names())
    try:
        clauses, out = _clauses(answer), []
        for i, line in enumerate(lines):
            for cell in (ALREADY_GONE.sub(" ", c.text) for c in cells(line)):
                for subject in PROMISED:  # a price or an access rule is denied in too many ways to be read off two sentences
                    if subject.search(cell) and any(subject.search(c) and _denies(c, subject) != _denies(cell, subject) and not _another_case(c, cell) for c in clauses):
                        out.append(i)
        return list(dict.fromkeys(out))
    finally:
        NAMES.reset(token)


def harmful(answer: str, lines: list[str], names: Names | None = None) -> bool:
    """Is it money, data, security or a lower limit that these lines and the answer differ about?"""
    if any(subject.search(answer) and any(subject.search(line) for line in lines) for subject in HARMFUL):
        return True
    token = NAMES.set(names or Names())
    try:
        rows = _pieces(lines)
        promised = [(claim, clause) for clause in CLAUSE.split(wording(loosely(answer))) for claim in claims(clause) if claim.unit or claim.noun]
        return any(_lower(claim, c) for claim, clause in promised for c in rows if gives(claim, clause, c) is False)
    finally:
        NAMES.reset(token)


def _lower(claim: Claim, cell: Cell) -> bool:
    """Does the cell give less of the same thing than the claim promises? Compared per second where both have a period."""
    there, endless = _amounts(cell.text, claim) if claim.unit else ([float(m[1]) for m in re.finditer(rf"(?<![\w.])(\d+(?:\.\d+)?) {claim.noun}s?\b", RATE.sub(" ", cell.text), re.I)], False)
    if endless or not there:
        return False
    if claim.value == "unlimited":
        return True
    mine = float(claim.value.strip("%")) * next((t[claim.unit] for t in (SECONDS, KILOBYTES) if claim.unit in t), 1)
    often = [_span(rate) for rate in rates(cell.text)]
    return min(there) / often[0] < mine / _span(claim.direct) if often and claim.direct else min(there) < mine


def has_amount(said: str, names: Names | None = None) -> bool:
    token = NAMES.set(names or Names())
    try:
        return any(claim.unit for clause in CLAUSE.split(wording(said)) for claim in claims(clause) if claim.value != "unlimited")
    finally:
        NAMES.reset(token)


def _apart(clause: str, spoken: list[Claim], cells_now: list[Cell], lines: list[str]) -> bool:
    """"2 CPU, 7 GB" is not borne out by a row with 2 CPU and 8 GB and another row with 3 CPU and 7 GB. True if lines speak of both things and none gives both amounts."""
    for one, other in combinations(spoken, 2):
        if one.unit == other.unit and len(groups(clause)) > 1:
            continue
        found = []
        for whole in dict.fromkeys(c.whole for c in cells_now if one.unit != other.unit or c.column):
            there = [[gives(claim, clause, c) for c in cells_now if c.whole == whole] for claim in (one, other)]
            if any(True in some for some in there) and any(set(some) == {None} for some in there):
                break  # this line speaks of one of them alone, so the two need not stand together
            if all(any(x is not None for x in some) for some in there):
                found.append(all(True in some for some in there))
        else:
            if found and not any(found):
                return True
    return False


def unchecked(answer: str, parts: list[str], lines: list[str], question: str = "", names: Names | None = None) -> list[str]:
    """The amounts of a longer answer that none of its checked parts speaks of. Nobody looked at them, and the operator has to know which."""
    token = NAMES.set(names or Names())
    try:
        asked = _asked(question)
        amounts = lambda text: [(claim, clause) for clause in CLAUSE.split(wording(loosely(text))) for claim in claims(clause) if (claim.unit or claim.noun) and not _theirs(claim, asked)]  # noqa: E731
        looked_at, here = {(c.value, c.unit) for part in parts for c, _ in amounts(part)}, [piece for line in lines for c in cells(loosely(line)) for piece in c.by_plan()]
        out = []
        for claim, clause in amounts(answer):
            near = re.match(rf"[ -]?(?:[\w-]+ ){{0,2}}(?:{NAMES.get().units.get(claim.unit, f"{claim.noun}s?")})\b", clause[claim.at + len(claim.value) :], re.I)  # "3 systems x 3 versions, burning minutes" is no 3 minutes
            about = stems(" ".join(claim.around)) or stems(clause)
            if near and not any((claim.value, claim.unit) in looked_at and _near(claim, part) for part in parts) and not any(gives(claim, clause, cell) and about & stems(cell.whole) for cell in here):
                out.append(f"{claim.value}{near[0]}")
        return list(dict.fromkeys(out))
    finally:
        NAMES.reset(token)


def narrower(said: str, before: list[str], now: list[str], question: str = "", names: Names | None = None) -> bool:
    """Is an amount of the old answer now given for fewer plans than it was? "10 GB per repository" is no longer the whole truth once the page gives 10 GB for the free plan alone."""
    token = NAMES.set(names or Names())
    try:
        spoken = frozenset().union(*(kinds for *_, kinds in who(wording(f"{said}\n{question}"))))
        for clause in CLAUSE.split(wording(loosely(said))):
            for claim in claims(clause):
                named = stems(claim.around[0])  # "500 active projects": the page counts something this service does not list
                says = lambda c, claim=claim, named=named, clause=clause: gives(claim, clause, c) if claim.unit or claim.noun else claim.value in numbers(c.text) and bool(named & stems(c.text))  # noqa: E731
                then, today = ([c.whose(claim) for line in lines for cell in cells(loosely(line)) for c in cell.by_plan() if says(c)] for lines in (before, now))
                if not today or not all(today) or spoken and spoken <= frozenset().union(*today):  # for everybody, or for the plan they spoke of
                    continue
                if not then or not all(then) or not frozenset().union(*then) <= frozenset().union(*today):
                    return True
        return False
    finally:
        NAMES.reset(token)


# Words around an amount that say it is gone from that day on: "will no longer include 5 GB", "the limit of 5 projects is removed", "5 GB grow to 10 GB".
# What is not in these lists counts as an amount that begins, and the answer is asked to name the day.
_GAP, _SHORT_GAP = (rf"(?: (?!(?:{stop})\b)[^\W\d][\w-]*){{0,5}} $" for stop in (r"and|but|over|above|beyond|than|exceed\w*", r"and|but|over|above|beyond|than|exceed\w*|with|by|for|after|within"))
_ENDING = r"end(?:s|ed)?|expires?|stops?|ceases?|lapses?|go(?:es)? away|(?:is|are|was|were|be|been|being|gets?)(?: \w+)? (?:removed|lifted|dropped|ended|retired|discontinued|withdrawn|abolished|replaced|scrapped|cancell?ed|phased out)(?! to\b)"
_CHANGING = r"(?:grow|ris|increas|go|mov|drop|fall|chang|rais|lower|cut|reduc|decreas|replac|upgrad|switch|becom)\w*(?: \w+){0,2}? (?:to|by|with|into)(?: \w+){0,2}? \d+"
STOPS_BEFORE = re.compile(rf"\b(?:(?:no longer|not (?:be |also )?(?:limited|capped|restricted|appl|includ|offer|cost|have|get|give|allow|provide|cover|come|available)\w*){_GAP}|(?:remove|lift|drop|end|retire|discontinue|withdraw|abolish|replace|scrap|cancel)s?{_SHORT_GAP})", re.I)
STOPS_AFTER = re.compile(rf"^(?:(?!, |; | (?:and|but|while|whereas|or) (?!\d)).)*?\b(?:no longer|not (?:be )?(?:appl|includ|offer|available)\w*|{_ENDING}|{_CHANGING})\b", re.I)
STAYS = re.compile(rf"\b(?:keep|continue|remain|stay)s?{_SHORT_GAP}", re.I)


def _stops(text: str, at: int, value: str) -> bool:
    """Does the sentence say that this amount ends, and not that it begins? "Images over 5 GB are removed" begins a limit of 5 GB."""
    before, after = text[:at], text[at + len(value) :]
    return bool(STOPS_BEFORE.search(before) or STOPS_AFTER.search(after) and not re.search(r"\b(?:for|after|over|above|beyond|than|within|exceed\w*)(?: (?:the|a|this) limit of)? $", before, re.I))


def _spots(claim: Claim, text: str) -> list[int]:
    return [x.start() for x in VALUE.finditer(_undated(text)) if x[0].lower() == claim.value]


def _ending(claim: Claim, cell: Cell) -> bool:
    text = _undated(cell.text)
    return bool(at := _spots(claim, cell.text)) and all(_stops(text, x, claim.value) for x in at)


def _undated(text: str) -> str:
    return DATE.sub(lambda d: " " * len(d[0]), text)  # the 1 of "April 1" is no amount


def too_early(answer: str, every: list, today: date, question: str = "", names: Names | None = None) -> list[str]:
    """An amount that the page gives only from a later day on, or gave only until a day that has passed. The table row an answer stands on may not say so.
    every: the statements of all pages. today: the day of the pages."""
    token = NAMES.set(names or Names())
    try:
        out, before, said = [], [kinds for *_, kinds in who(wording(question))] or [frozenset()], f"{answer} {question}"
        lines = [spelled_out(str(x)) for x in every]
        row = cache(lambda n: cells(lines[n]))
        ahead = lambda m: (day := written_day(dates(m[0])[-1], today)) and day > today and not dated(said, m[0])  # noqa: E731
        over = lambda m: (written := dates(m[0])[-1])[2] and (day := written_day(written, today)) and (day < today if written[1] else (day.year, day.month) < (today.year, today.month)) and not dated(said, m[0])  # noqa: E731  "until March 2025" is not over in March
        days = [(n, m) for n, x in enumerate(lines) for m in LATER.finditer(x)]
        later, ended = list(dict.fromkeys(n for n, m in days if ahead(m))), [n for n, x in enumerate(lines) if any(map(over, UNTIL.finditer(x))) or any(over(m) for i, m in days if i == n)]
        told = [] if OLD.search(said) else [(n, m) for n, x in enumerate(lines) for m in NOTICE.finditer(x) if ahead(m) and not numbers(DATE.sub(" ", m[0]))]
        for clause in CLAUSE.split(wording(answer)) if days or ended or told else ():
            named = [kinds for *_, kinds in groups(clause)] or before
            for claim in (c for c in claims(clause) if c.unit):
                giving = lambda n, claim=claim, named=named: [c for c in carriers(claim, [row(n)]) if (claim.near or not rates(c.text)) and (not c.about or any(c.about & kinds for kinds in named))]  # noqa: E731
                done = lambda n, c, claim=claim: _put_off(claim, "", c, over, UNTIL) or any(over(m) for x, m in days if x == n) and _ending(claim, c)  # noqa: E731
                what = f"{claim.value} {claim.unit}"
                if found := next(((n, day) for n in later for c in giving(n) if (day := _put_off(claim, lines[n], c, ahead))), None):
                    out.append(f'"{what}" does not hold yet: statement {found[0]} says "{found[1]}". Say so, and name that statement too')
                elif claim.value != "unlimited" and (found := next(((n, m) for n, m in told for i, x in enumerate(lines) if _same_page(every, n, i) and re.search(r"\blimit", x, re.I) and not NOT_LATER.search(x)
                                                                    for c in giving(i) if _meant(m[1], c)), None)):  # fmt: skip
                    out.append(f'"{what}" is a limit on the page where statement {found[0]} says "{found[1][0].lstrip(":. ")}". Say that as well, and name that statement too')
                elif found := next((lines[n] for n, m in days if LATER.search(clause) and dated(clause, m[0]) for c in giving(n) if _ending(claim, c) and not any(_stops(_undated(clause), x, claim.value) for x in _spots(claim, clause))), None):
                    out.append(f'"{what}" does not begin on that day: the page says "{found.strip()[:120]}"')
                elif ended and not SPEAKS_OF_THEN.search(clause) and any(done(n, c) for n in ended for c in giving(n)) and all(done(n, c) for n in range(len(lines)) for c in giving(n)):
                    out.append(f'"{what}" held only until a day that has passed')
            before = named
        return list(dict.fromkeys(out))
    finally:
        NAMES.reset(token)


ANY_LIMIT = stems("the our these all new updated following usage rate limits account plan user subscription tier customer")  # "the new usage limits" are all of them, "the storage limits" are not


def _meant(subject: str, cell: Cell) -> bool:
    """Is this cell one of "the plan limits" that a notice speaks of? "The storage limits" are no pull limits, and those for Team accounts are not the ones of Pro.
    Prices are left out: a page that announces new ones often still shows today's."""
    words, plans = stems(nameless(subject)) - NO_SUBJECT, frozenset().union(*(kinds for *_, kinds in who(subject)))
    return "limit" in words and "limit" in stems(cell.column or cell.text) and words - ANY_LIMIT <= stems(cell.whole) and (not plans or bool(plans & cell.about))


def _same_page(every: list, one: int, other: int) -> bool:
    return getattr(every[one], "page", "") == getattr(every[other], "page", "")


def _put_off(claim: Claim, line: str, cell: Cell, when, words: re.Pattern = LATER) -> str:
    """The day that this amount waits for, or that it ended on, in the page's words. A day at the start of the line holds for all of it, and one at the start of a sentence for
    the sentence. Elsewhere it holds for what comes after it in its clause, or else for the last amount before it: "$20 now and $25 from January 15"."""
    held_then = lambda text, at: re.search(r"\b(?:instead of|rather than|not|from) $", text[:at]) or words is LATER and (STAYS.search(text[:at]) or _stops(_undated(text), at, claim.value))  # noqa: E731  in "from $20 to $25" the 20 is what holds until then
    if (m := OPENING.search(line)) and when(m) and not re.search(r"\b(?:until|currently|today)\b", cell.text, re.I):
        return "" if all(held_then(cell.text, at) for at in _spots(claim, cell.text)) else m[0].removeprefix(": ")
    for i, text in enumerate([cell.text, *re.split(r"(?<=,) (?=and |but |while |whereas )", cell.text)]):
        for m in filter(when, words.finditer(text)):
            if (first := not text[: m.start()].split(": ")[-1].strip()) != (i == 0):
                continue
            there = [x for x in claims(text) if x.unit == claim.unit] or [x for x in claims(text) if not x.unit]
            before, after = [x for x in there if x.at < m.start()][-1:], [x for x in there if x.at >= m.end()]
            if words is UNTIL:
                held = after[:1] if first else before
            else:
                held = there if first else after or before
            if m[0][:3].lower() == "on " and not first:
                held = [x for x in held if text[: x.at].endswith(" to ")]  # "goes up to $25 on January 15", but not "the trial of 30 days ends on"
            if any(x.value == claim.value and not held_then(text, x.at) for x in held):
                return m[0]
    return ""


def written_day(written: tuple[str, str, str], today: date) -> date | None:
    month, day, year = written
    try:
        return date(int(year or today.year), MONTHS.split("|").index(month) + 1, int(day or 1))
    except ValueError:
        return None


def _amounts(text: str, claim: Claim) -> tuple[list[float], bool]:
    """The amounts in a cell of the same kind as the claim's, in one base unit, and whether the cell says "unlimited" of them."""
    units, table = NAMES.get().units, next((t for t in (SECONDS, KILOBYTES) if claim.unit in t), {claim.unit: 1})
    if table is SECONDS and len(re.findall(r"\d+(?:\.\d+)?", text)) == 1:  # with no other number, "within 14 days" is a deadline and not a rate
        text = re.sub(r"\bwithin (?=\d)", "", text, flags=re.I)
    bare, there = RATE.sub(" ", text), []
    for unit in table:
        there += [float(m[0]) * table[unit] for m in re.finditer(rf"(?<![\w.])\d+(?:\.\d+)?(?=[ -]?(?:{units[unit]})\b)", bare, re.I)]
    named = [unit for unit in table if re.search(rf"\b(?:{units[unit]})\b", bare, re.I)]
    if not there and named:  # "CPU time in seconds: 30"
        there = [float(x.strip("%")) * table[named[0]] for x in unitless(bare) if x[0].isdigit()]
    return there, bool(named and re.search(r"\bunlimited\b", bare, re.I))


def gives(claim: Claim, clause: str, cell: Cell) -> bool | None:
    """Does the cell give this amount? 300 seconds is 5 minutes, and 2,400 a year is 200 a month. None if it gives no amount of this kind."""
    if not claim.unit:
        there = ([m[1] for m in re.finditer(rf"(?<![\w.])(\d+(?:\.\d+)?) {claim.noun}s?\b", RATE.sub(" ", cell.text), re.I)] or cell.bare(f"{claim.noun}s?")) if claim.noun else []
        return claim.value in there if there else None
    there, endless = _amounts(cell.text, claim)
    if not there and not endless:
        there = [float(x.strip("%")) for x in cell.bare(NAMES.get().units[claim.unit]) if x[0].isdigit()][:1]
    slack = 0.1 if re.search(r"\b(?:about|around|roughly|approximately|nearly|almost)\b", clause, re.I) else 0.03  # 0.5 GB for 512 MB is not wrong
    near = lambda x, y: abs(x - y) <= slack * max(x, y)  # noqa: E731
    mine, often = claim.direct and _span(claim.direct), [_span(rate) for rate in rates(cell.text)]
    if often and not there and claim.unit in SECONDS and re.search(r"\bevery $", clause[: claim.at], re.I):  # "every 24 hours" is "daily"
        return any(near(float(claim.value) * SECONDS[claim.unit], x) for x in often)
    if claim.value == "unlimited" or endless and not there:
        if not there and not endless or mine and often and not any(near(mine, x) for x in often):
            return None
        return (claim.value == "unlimited") == endless
    if not there:
        return None
    value = float(claim.value.strip("%")) * next((t[claim.unit] for t in (SECONDS, KILOBYTES) if claim.unit in t), 1)
    if more := re.search(r"\b(?:(more than|over|above|at least|exceed\w*)|fewer than|less than|under|below) $", clause[: claim.at], re.I):
        return any(x >= value for x in there) if more[1] else any(x <= value for x in there)
    return any(near(value / mine, x / y) for x in there for y in often) if mine and often else any(near(value, x) for x in there)


def _span(rate: str) -> float:
    return (float(rate.split()[0]) or 1) * SECONDS[rate.split()[1]]  # "per 0 days" is no rate, and nothing is divided by it


def clash(answer: str, lines: list[str], question: str = "", names: Names | None = None, page: list[str] = ()) -> bool:
    """Does a line give another number, rate or day for the same thing and the same people? Only then was the answer wrong.
    A line that merely lacks what the answer says proves nothing, and neither does one that another line of the page, closer to the answer, speaks against."""
    token = NAMES.set(names or Names())
    try:
        said, asked = wording(answer), wording(question)
        legacy = lambda text: bool(re.search(r"\blegacy\b", text, re.I))  # noqa: E731
        skip = lambda line: EXAMPLE.search(line) or (legacy(line) and "upgrade" not in line.lower()) != legacy(f"{question} {answer}")  # noqa: E731  a plan that is no longer sold, or a sample of what a command prints
        meets = lambda kinds, about: bool(about & kinds) if kinds or about else True  # noqa: E731
        rows, others = [cells(line) for line in lines if not skip(line)], [piece for line in page if not skip(line) for c in cells(line) for piece in c.by_plan()]
        before = [kinds for *_, kinds in who(asked)] or [frozenset()]
        for clause in CLAUSE.split(said):
            mine, words, named = claims(clause), stems(nameless(clause)), [kinds for *_, kinds in groups(clause)] or before
            ways = readings(clause, mine, before)
            if len(words) < 4 or re.match(r"(?:they|it|that|this|these|those)\b", clause, re.I):
                words |= stems(nameless(asked))  # "That starts on March 1" speaks of what the person asked
            for row in rows:
                for cell in (c for c in row if groups(clause) and NEEDS.search(c.text) and not DENIES.search(clause) and words & stems(nameless(re.split(r"\b(?:do|does|but)\b", c.text)[0]))):
                    if cell.about and any(not kinds <= cell.about for *_, kinds in who(clause)):
                        return True  # "included in the Free plan", where the page says that it requires the Paid one
                for cell in (piece for c in row if len(words & stems(c.text)) > 1 or c.label and len(words & stems(c.whole)) > 1 for piece in c.by_plan()):  # else it speaks of something else
                    if any(meets(kinds, cell.about) for kinds in named) and all(BEGINS.search(x) and dates(x) for x in (clause, cell.text)) and not dated(clause, cell.text) and not re.search(r"\bafter\b", clause, re.I):
                        return True
                    for i, claim in enumerate(mine):
                        if gives(claim, clause, cell) is not False or not all(meets(way[i], cell.about) for way in ways) or claim.value in numbers(asked) and WEIGHED.search(clause):
                            continue  # "35 an hour is within the limit" speaks of what the person does
                        if len(words & stems(cell.text)) < 2 and not cell.bare(NAMES.get().units.get(claim.unit, f"{claim.noun}s?")) and len((words - stems(claim.unit)) & stems(cell.whole)) < 2:
                            continue  # "7 days" in a row that shares one word with the answer
                        if any(gives(claim, clause, c) and any(meets(way[i], c.about) for way in ways) for other in row for c in other.by_plan()):
                            continue  # another column of the same row says it
                        near = words - {claim.value}
                        if any(gives(claim, clause, c) and any(not way[i] or not c.about or way[i] & c.about for way in ways) and len(near & stems(c.whole)) >= len(near & stems(cell.text)) for c in others):
                            continue  # another line says it, in as many of the answer's own words
                        return True
            before = named
        return False
    finally:
        NAMES.reset(token)
