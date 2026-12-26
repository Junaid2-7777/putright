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
from functools import cache, cached_property, lru_cache, partial
from itertools import combinations
from typing import NamedTuple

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


# "It cannot increase beyond 12,500" and "it stops at 12,500" give the upper end of the same thing, and "it never falls below 12,500" the lower one
RISES, FALLS = r"(?:increase[ds]?|grows?|rises?|raised?|go(?:es)?(?: up)?|climbs?|scales?(?: up)?|extended|gets?)", r"(?:decrease[ds]?|shrinks?|falls?|drops?|sinks?|go(?:es)?(?: down)?|lowered|reduced|gets?)"
_NOT_EVER = r"\b(?:(?:can?|could|may|will|wo|would|do|does|must) not|never)(?: be)?(?: ever)?"  # "can't" is "ca not" by then
_PAST, _BELOW = r"(?:beyond|above|over|past|higher than|more than)", r"(?:below|under|less than|lower than)"
A_SIZE = r"\d+(?:\.\d+)?(?![\d:]| ?[ap]\.?m\b)"  # "sales stop at 5 pm" is no limit

# Different words for one thing. Texts are compared after these replacements, made in this order.
SAME = [(re.compile(pattern, re.I), put) for pattern, put in [
    (r"n['’]t\b|(?<=can)not\b", " not"),
    (r"\b(?:not|without|no|never) (?:\w+ )?(?:sign\w*|log\w*)[ -]?in\b|\b(?:without|no) (?:an? )?(?:\w+ )?account\b|\banonymous\w*|\bnot authenticated\b", "unauthenticated"),
    (r"\b(?:no|not \w+) more than\b", "up to"),
    (r"\b(?:no(?! longer counts?\b)|without|not have)(?: an?| any)? ((?:[\w-]+ ){0,6}?)(?:limits?|restrictions?|caps?)\b(?! of \d)", r"unlimited \1"),  # "no longer a limit of 5" may mean one of 20
    (r"\blimits? (?:are|is) removed\b|\bnot limited\b", "unlimited"),
    (r"\b(hour|week|month|year)ly\b", r"per \1"), (r"\bannually\b|\b(?:per|each|every) annum\b", "per year"),
    (r"\bpay(ing|s)? (?:for )?an? (?:(?:full|whole|entire) )?(month|year)\b", r"pay\1 per \2"),
    (r"\bas (?:many|much) ((?:[\w-]+ ){0,3}?)as (?:you|they|we|I) (?:like|want|need|wish)\b", r"unlimited \1"),
    (r"\bas (?:often|frequently) as (?:you|they|we|I) (?:like|want|need|wish)\b", "unlimited"),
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
    (r"\b(?:worked out|calculated|computed) (?:again|anew)\b", "recalculated"),
    (r"\b((?:your|the) (?:[\w-]+ ){0,3}?(?:limit|quota|allowance|budget)) (?:is|are) not (?:touched|affected|reduced|used up) by (it|this|that|them|these)\b", r"\2 does not count against \1"),
    (rf"{_NOT_EVER} {RISES} {_PAST} (?={A_SIZE})|\b(?:stops?|tops? out|peaks?|max(?:es)? out) at (?={A_SIZE}(?! (?:{TIMES})s?\b))", "reaches at most "), (rf"{_NOT_EVER} {FALLS} {_BELOW} (?={A_SIZE})", "reaches at least "),
]]  # fmt: skip


# "Everyone behind the same address shares them" is about a few people, whatever their plan. "Everyone behind the same address gets 500" gives a figure, and then it has to be asked for whom
_SOME_OF_THEM = r"(?:behind|at|in|within|on) (?:the same|one|a single) ([\w-]+(?: [\w-]+)?) shares? (?:it|them|that|this|these|those)\b(?![^.!?]*\d)"


def _with_its_sort(m: re.Match, full: str, other: re.Pattern, settled: re.Pattern) -> str:
    """ "An organization on Free" or "a free personal account" with the full name of the plan, unless the text also speaks of the other sort of account and does not say its plan."""
    return m[0] if other.search(settled.sub(" ", m.string)) else m.expand(full)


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
        return SAME[:2] + [(re.compile(pattern, re.I), put) for pattern, put in own + self.for_some] + SAME[2:]

    @cached_property
    def for_some(self) -> list:
        """A plan that comes in one kind for each sort of account, "Free for organizations" and "Free for personal accounts". Whoever writes "an organization on GitHub Free" or "a free personal account" has said which.
        "I have a personal account in an organization on GitHub Free" has not: it names both sorts, and only one of them with the plan."""
        sorts, out = [(plan, *plan.split(" for ", 1)) for plan in self.plans if " for " in plan], []
        for plan, base, users in sorts:
            if base in self.plans:
                one, others = re.escape(users.removesuffix("s")), [re.escape(x.removesuffix("s")) for _, y, x in sorts if y == base and x != users]
                on, named, every = rf"s?(?: (?!(?:not|and|or|but|if|for|to|of|no|never)\b)[\w'’]+)?(?: on| with| using| has| have) (?:the )?{self.branded}", rf"(?-i:{re.escape(base)})\b", "|".join([one, *others])
                put = partial(_with_its_sort, other=re.compile("|".join(others) or "(?!)", re.I), settled=re.compile(rf"\b(?:{every}){on}{named}(?: for (?:{every}))?|\b{re.escape(base)}(?: for)? (?:{every})", re.I))
                out += [(rf"(\b{one}{on}){named}(?! for\b)", partial(put, full=rf"\g<1>{plan}")), *([(rf"\bfree (?={one}s?\b)", partial(put, full=f"{plan} "))] if base == self.free else [])]
        return out

    def first(self, text: str) -> set[str]:
        """The plans that open a sentence. Any word begins with a capital there, so "Free pulls are counted" and "Team members can" name none, and "Pro costs" does."""
        if not self.plans:
            return set()
        speaks = r"(?:plan|account|subscription|tier|user|customer)s?|costs?|ha[sd]|have|is|are|was|were|gets?|includes?|allows?|gives?|comes|offers?|lets|can|cannot|will|may|must|does|do|starts?|needs?|requires?|supports?|pays?|adds?|and|or"
        plans = "|".join(map(re.escape, sorted(self.plans, key=len, reverse=True)))
        return {self.short[m[1]] for m in re.finditer(rf"(?:^|(?<=[.!?:;] )|(?<=\n))(?:[-*] |Yes, |No, )?{self.branded}({plans})(?=:|,| (?:{speaks})\b)", text)}

    def spelled(self, m: re.Match) -> str:
        """The plan as its pages spell it: "docker pro" is Docker Pro, and "ai pro" is AI Pro."""
        plan = max((x for x in self.plans if m[0].lower().endswith(x.lower())), key=len)
        return m[0][: -len(plan)].title() + plan

    @cached_property
    def short(self) -> dict[str, str]:
        """The shortest name of each plan: "Workers Free", "Free Plan" and "Workers Free Plan" are all Free."""
        return {plan: min((x for x in self.plans if x == plan or re.fullmatch(self.branded + re.escape(x) + "(?: [Pp]lan)?", plan)), key=len, default=plan) for plan in (*self.plans, *self.paid)}

    @cached_property
    def who(self) -> list:
        """Whom a text is about, by the names on the pages."""
        short = self.short
        every, paid = frozenset(short[x] for x in self.plans), frozenset(short[x] for x in self.paid)
        found = [*((rf"(?<!\w){re.escape(plan)}(?!\w)", frozenset({plan})) for plan in sorted(every)), (r"(?i)\bunauthenticated\b", frozenset({"unauthenticated"}))]
        if every:
            found += [(rf"(?i)\bpaid {self.branded}(?:plan|subscription|account|tier|user|customer|one)s?\b", paid), (r"(?i)(?<!\bnot )\b(?:all|every|any|each) (?:plan|subscription|account)s?\b", every)]  # "not all plans" says nothing of each of them
            found += [(rf"(?i)\b(?:all users|every user|everyone|everybody|anyone)\b(?! (?:with|on|who)\b| {_SOME_OF_THEM})", every | {"unauthenticated"})]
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
    (r"\b(?:at once|immediately|right away|straight away|instantly)\b", r"\bat once|immediate|right away|straight away|instant|as soon as|same time|simultan|concurren|parallel|at a time"),
    (r"\b(?:delet|eras|wip(?:e|ed|es)\b|purg)\w*", r"delet|eras|wip(?:e|ing)|purg|remov|\blos[et]|\bgone|clean|clear|evict|expir|\bkept?\b|\bkeep|retain|retention|stor(?:ed|age)"),
    (r"\brollover\b", r"rollover|\bcarr(?:y|ie)|unused"), (r"\b(?:buy|purchase|order) (?:\w+ )?more\b", r"\b(?:buy|purchas|order|add|upgrad|s[eo]ld?l?|extra|additional|more|pay|cost)|\b(?:" + CODES + r")\b"),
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
            claim.value in {m[0].lower() for m in VALUE.finditer(self.text if claim.unit in SECONDS else bare)}  # the 6 of "per 6 hours" is no amount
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


_FREE_USE = re.compile(r" (?:(?:and|or) (?:billed|billable|charged|chargeable|metered)(?: us(?:e|age))?|us(?:e|age)(?= of\b))\b(?! (?:us(?:e|age) )?(?:by|for) (?!(?:personal|individual|organi[sz]ation|all|any|every|your))| (?:plans?|accounts?|tiers?|customers?|users?|members?|teams?)\b)")  # "free use for schools" is for schools


def _heading(text: str) -> str:
    """ "Free and billed use" and "Free use of packages" are headings on what is free, and not on the plan with that name. "Free quota" is one too if it stands below such a heading. By itself, "Free quota" or
    "Free limits" may well be the plan's, and so it stays the plan's."""
    if "Free" not in NAMES.get().plans:
        return text
    pieces, ordinary = text.split(" / "), False
    for i, piece in enumerate(pieces):
        here = bool(re.match("Free", piece) and _FREE_USE.match(piece, 4))
        if here or ordinary and re.match(r"Free (?!for\b)[a-z]", piece) and not NAMES.get().first(piece):
            pieces[i], ordinary = "f" + piece[1:], True
    return " / ".join(pieces)


def cells(line: str) -> list[Cell]:
    parts = re.split(r"(?<=[.;]) ", wording(line))
    bare = [x if who(x := re.sub(r"\b(?:the same as|unlike|other than) [^,.:]*", " ", part)) else part for part in parts]  # "If you are on Bundled, your limits are the same as on Paid except" is about Bundled
    about = [next((frozenset().union(*(kinds for *_, kinds in who(x))) for x in reversed(part.split(": ")) if who(x)), frozenset()) for part in (_heading(bare[0]), *bare[1:])]
    is_row = len(parts) > 1 and all(re.fullmatch(r"[^:]+: (?:[^:()]|\([^()]*\))+\.", part) for part in parts[1:])  # "Paid: 5 min (default: 30 seconds)." is one cell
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
        out.append(Claim(spot[0].lower(), min(units)[1] if units else "", "".join(direct), frozenset(near), (after, before), bool(FLOOR.search(clause[: spot.start()])) and not re.match(r"\W*(?:to|if you|when you) (?:\w+ ){0,3}?(?:more than|over|fewer than|less than|under) $", clause[: spot.start()], re.I), spot.start(), noun))  # "to get more than 100 seats, contact sales" gives nobody 100
    taken = frozenset().union(*(c.near for c in out))
    lengths = [Claim(m[1], m[2].lower(), "", frozenset(), ("", ""), False, m.start(1)) for m in RATE.finditer(clause) if m[1] and f"{m[1]} {m[2].lower()}" not in taken]
    return sorted([*out, *lengths], key=lambda c: c.at)  # "arrives within 5 days" is a claim of its own, "100 pulls within 5 days" is one with its rate


_SAME_HALF = r"(?:(?!\b(?:and|but|while|although)\b)[^,;()])*"  # "never pay extra and get unlimited pulls" denies nothing about the pulls
NOT_ENDLESS = re.compile(rf"\b(?:not|never|no longer|nor)\b{_SAME_HALF}\bunlimited\b|\b(?:no|without) (?:\w+ )?unlimited\b|\bunlimited\b{_SAME_HALF}\b(?:not|never|no longer) (?:\w+ )?(?:included|available|offered|allowed|supported|part)\b", re.I)
WAS = r"\b(?:(?:was|were)(?: (?:only|just|limited to|up to|at|about))*|(?:previously|formerly|used to)(?: (?!(?:now|and|but|is|are)\b)[^\W\d][\w-]*){0,4}?)"  # "was raised to 10" is what it is now
SPEAKS_OF_THEN = re.compile(r"\b(?:was|were|previously|formerly|used to|before|no longer|instead)\b", re.I)
ABOUT_THE_PAGE = re.compile(r"\bonly (?:appears?|occurs?|shows? up|mentioned|(?:in|as|for) an example)\b|\b(?:appears?|occurs?|shows? up|(?:is|are) mentioned) (?:\w+ ){0,2}(?:only|nowhere|just)\b|\bnowhere (?:else )?(?:on|in) the pages?\b", re.I)
NO_SUBJECT = {"dollar", "usd", "euro", "eur", "pound", "gbp", "rupe", "inr", "month", "hour", "minut", "second", "millisecond", "kib", "mib", "gib", "year", "week", "day", "per", "plan", "every", "each", "allow", "includ", "get", "giv", "same", "appli", "apply", "hold"}


PRICE_TALK = stems("price cost pay how much what does do would will was the you now today current currently still only just instead before from until since start account subscription tier user")


KEPT = re.compile(r"\b(?:keeps?|kept|retain(?:s|ed)?)\b", re.I)


def _counts_it(label: str, claim: Claim, said: str) -> bool:
    """Is the row about what the number counts, though that word is also the name of the service? "Number of Workers: 100", and "Worker size: 64 MB" for "a Worker can be up to 64 MB"."""
    things = _in_full(re.sub(r"\([^()]*\)", " ", label)) - {"number", "limit", "maximum", "size", "per"}
    return bool(claim.noun and re.search(rf"\b{re.escape(claim.noun)}s?\b", label, re.I)) or claim.unit in KILOBYTES and bool(re.search(r"\bsize\b", label, re.I)) and bool(things) and things <= _in_full(said)


def carriers(claim: Claim, statements: list[list[Cell]], said: str = "") -> list[Cell]:
    """The cells that say it. Of a table row only those count whose column has the words around the number, and only if the row is about something the answer or the question names."""
    out = []
    for row in statements:
        columns = [c for c in row if c.column and "Not applicable" not in c.text]
        label = row[0].text.rstrip(".").split(": ")[-1]
        if said and columns and not who(label) and stems(label) and not {x[:4] for x in stems(label)} & {x[:4] for x in stems(said)} and not _counts_it(label, claim, said):
            continue
        for words in (stems(KEPT.sub("retention", x)) for x in claim.around):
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


# "More than on Docker Pro", "the same rate as Docker Pro", "just like Docker Pro": the plan is what the sentence compares with, and not whom it is about. "As a Personal user" compares nothing
_COMPARED = re.compile(r"\b(?:than|like|as (?:on|with|for|in)|(?:same|twice|half|as (?:many|much|often))\b[^,.;:]*? as)(?: (?:on|with|for|in|an?|the|your|old|somebody|someone|anybody|people|those|users?|accounts?|who|that|is|are))* $", re.I)
_GOES_ON = re.compile(r"(?: (?:plan|subscription|account|tier|user)s?)?(?:,? (?:which|who|that|with|where|has|have|gets?|does|do)\b| \()", re.I)  # "fewer than Docker Pro, which has unlimited pulls" speaks of Docker Pro


def subjects(clause: str) -> list[tuple[int, int, frozenset[str]]]:
    """groups() without those that the clause only compares with."""
    brand = "|".join(map(re.escape, NAMES.get().brand)) or "(?!)"
    return [x for x in groups(clause) if not _COMPARED.search(re.sub(rf"(?:\b(?:{brand}) )+$", "", clause[: x[0]], flags=re.I)) or _GOES_ON.match(clause, x[1])]


def readings(clause: str, said: list[Claim], before: list[frozenset[str]]) -> list[list[frozenset[str]]]:
    """Whom each number may be meant for: the plan named before it, the one after it, or one by one in order.
    A clause that names nobody goes on about somebody from before."""
    if not (named := subjects(clause)):
        return [[kinds] * len(said) for kinds in before]
    left = [next((kinds for start, _, kinds in reversed(named) if start < c.at), named[0][2]) for c in said]
    right = [next((kinds for start, _, kinds in named if start > c.at), named[-1][2]) for c in said]
    one_by_one = [kinds for start, _, kinds in who(clause) if any(a <= start < b for a, b, _ in named)]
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


# A condition that makes another figure of the same thing. The words of a text are compared, and these say in one word what it takes several to say: "if you pay yearly" and "billed annually".
_LIMIT_WORDS = r"(?: (?:the|your|this|that|a|its|their|our|included|same|\w+ rate|rate|usage|plan))*(?: \w+)? (?:limits?|quotas?|allowances?|caps?|included amounts?)\b"
_UP_TO, _OR_MORE = r"(?:under|below|less than|fewer than|shorter than|smaller than|up to|at most)", r"(?:over|above|more than|longer than|larger than|at least)"
_WHICH = r"\b(?:for|with|if|when|that|which|where)(?: [a-z'-]+){1,4}?"  # "for intervals under 1 hour" says which intervals, and "for up to 7 days" says how long
_SIZE = r"(\d[\d.]*[ -]?(?:%|[A-Za-z]+\b)?)"
MARKS = [
    (re.compile(r"\b(?:bill\w*|pa(?:y|ys|id|ying|yments?)|invoic\w*|charged)\b(?: (?!or\b|and\b|per\b)[a-z]+){0,3}? (?:(?:per|for 1|by the) year|annually|yearly)\b|\b(?:per year|annual) (?:billing|bills?|payments?|plan|subscription|basis|contract)\b|\bannually\b", re.I), "by the year"),
    (re.compile(r"\b(?:bill\w*|pa(?:y|ys|id|ying|yments?)|invoic\w*|charged)\b(?: (?!or\b|and\b|per\b)[a-z]+){0,3}? (?:per|for 1|by the) month\b|\bper month (?:billing|bills?|payments?|plan|subscription|basis|contract)\b|\bmonth[- ]to[- ]month\b", re.I), "by the month"),
    (re.compile(rf"\b(?:exceed\w*|over|above|beyond|past|reach\w*|hit(?:s|ting)?){_LIMIT_WORDS}", re.I), "over the limit"),
    (re.compile(rf"\b(?:below|under|within|inside){_LIMIT_WORDS}", re.I), "below the limit"),
    (re.compile(rf"{_WHICH}(?: of)? {_SIZE} (?:or|and) (?:more|longer|above|over|larger|greater)\b"), "from"),
    (re.compile(rf"{_WHICH}(?: of)? {_SIZE} (?:or|and) (?:less|fewer|shorter|below|under|smaller)\b"), "up to"),
    (re.compile(rf"{_WHICH} {_OR_MORE} {_SIZE}"), "from"), (re.compile(rf"{_WHICH} {_UP_TO} {_SIZE}"), "up to"),
    (re.compile(r"\b(?:total|together|altogether|combined|overall)\b", re.I), "in all"),
    (re.compile(rf"\b(?:each|every) (?!(?:extra|additional|further|plans?|accounts?|users?|{TIMES})\b|\d)(?=[a-z])", re.I), "each"),
    (re.compile(r"\b(after|before)((?: (?:the|your|an?|you|they|it))*) (?!that\b|this\b)([a-z]{4,})"), "then"),
]
OTHER_CASE = {"by the year": "by the month", "by the month": "by the year", "over the limit": "below the limit", "below the limit": "over the limit", "in all": "each", "each": "in all"}
_FILLER = stems("must may might will would should shall could there here been being which who whom whose what how where after before within until than then once while per also just more less other same use used make need take run work last lasts want one two not never cannot yes unlimited most least about up plus default maximum minimum only very already still")
_THEN, _AND = re.compile(r"[,;]? (?:and|but|or|while|whereas|plus) |[,;]? \+ ?"), re.compile(r"[,;] ")
_EXTRA = re.compile(r"\b(?:extra|additional|further) (?!costs?\b|charges?\b|fees?\b)|\b(?:after|above|beyond|over) (?:that|this|it|the (?:first|included|free))\b|^\W*\+ ?\d", re.I)
_SAYS_EXTRA = re.compile(r"\b(?:extra|additional\w*|further|more|after\w*|above|over|beyond|exceed\w*|overage|then|on top|past|plus|another|next)\b|\+", re.I)
_AT_LEAST, _AT_MOST = re.compile(r"\b(?:at least|minimum(?: of)?|no less than|no fewer than) $", re.I), re.compile(r"\b(?:up to|at most|maximum(?: of)?) $", re.I)
# What is done with a thing. A table gives one row to reading keys and one to writing them, and both rows count keys.
DONE_WITH = [re.compile(words, re.I) for words in (r"\b(?:reads?|reading|quer(?:y|ies|ied|ying))\b", r"\b(?:writes?|writing|written|wrote)\b", r"\b(?:delet(?:e|es|ed|ing|ions?))\b", r"\b(?:listed|listing|list (?=(?:\w+ )?(?:requests?|operations?|keys?)\b))", r"\bstor(?:e|es|ed|ing|age)\b",
                                                   r"\b(?:uploads?|uploaded|uploading)\b", r"\b(?:downloads?|downloaded|downloading)\b")]  # fmt: skip


@dataclass(frozen=True)
class Part:
    """The words that belong to one number of a text and to none of its other numbers: in "an upload can be up to 100 MB and a project up to 1 GB" the upload belongs to the first one."""

    claim: Claim
    text: str
    before: str  # the text up to the number
    words: frozenset[str]
    about: frozenset[str] = frozenset()


def _marked(text: str) -> tuple[str, list[tuple[int, str]]]:
    """The text without its conditions and brackets, every other letter in its old place, and the conditions."""
    found = []
    for pattern, name in MARKS:
        for m in pattern.finditer(text):
            found.append((m.start(), f"{m[1]} {''.join(stems(m[3]))}" if name == "then" else f"{name} {m[1]}".rstrip("s") if m.groups() else name))
        text = pattern.sub(lambda m: " " * len(m[0]), text)
    return re.sub(r"\([^()]*\)", lambda m: " " * len(m[0]), text), found


def _other_case(mark: str) -> str:
    size = next((mark.replace(one, other, 1) for one, other in (("from ", "up to "), ("up to ", "from ")) if mark.startswith(one)), "")
    return OTHER_CASE.get(mark, size)


def _in_full(text: str) -> set[str]:
    """Its words with those that are also the name of the service, but not where they belong to a plan: "Workers Free lets you have 100 Workers" speaks of Workers once."""
    names = NAMES.get()
    text = re.sub(rf"\b{names.branded}(?:{'|'.join(map(re.escape, names.plans))})\b", " ", text) if names.plans else text
    return {re.sub(r"(?:es|s)$", "", w) for w in re.findall(r"[a-z]{3,}", text.lower())}


def _own_words(text: str) -> set[str]:
    text = re.sub(r"\b(?:written|wrote)\b", "write", text)
    return stems(nameless(VALUE.sub(" ", RATE.sub(" ", text)))) - NO_SUBJECT - SMALL_WORDS - _FILLER


def _all_words(text: str) -> set[str]:
    bare, marks = _marked(text)
    return _own_words(bare) | {word for _, word in marks}


def _parts(sentences: list[tuple[str, frozenset[str]]]) -> list[Part]:
    """Every number of these sentences with its own words. What stands before the first number is said of the next ones too, unless they have a subject of their own."""
    out, last = [], set()
    for text, about in sentences:
        text = text.split(": ")[-1]  # a heading belongs to every number below it
        bare, marks = _marked(text)
        if not (found := claims(bare)):
            last = _own_words(bare)
            continue
        parts = [[0, len(bare), [found[0]]]]
        for one, other in zip(found, found[1:], strict=False):
            end = one.at + len(one.value)
            if m := _THEN.search(bare[end : other.at]) or _AND.search(bare[end : other.at]):
                parts[-1][1] = end + m.start()
                parts.append([end + m.start(), len(bare), []])
            parts[-1][2].append(other)
        condition = re.match(r"\W*(?:if|when|once|for|on|with)\b[^,]*,", bare[: found[0].at], re.I)
        held = condition.end() if condition else 0  # "If a payment fails, we try again after 3 days, and your account is locked after 14 days": the condition holds for both
        always, opening = _own_words(bare[:held]) | {word for at, word in marks if at < held}, _own_words(bare[: found[0].at])
        for start, end, inside in parts:
            first = bare[start : inside[0].at]
            words = _own_words(bare[start:end]) | {word for at, word in marks if start <= at < end} | always
            if start and (not _own_words(first) or re.search(r"\b(?:you|it|they|these|those|this|which)\b", first, re.I)):
                words |= opening
            elif not start and re.match(r"\W*(?:it|they|these|those|this)\b", first, re.I):
                words |= last
            named = frozenset().union(*(kinds for *_, kinds in who(text[start:end])))
            out += [Part(c, text[start:end], bare[start : c.at], frozenset(words), named or about) for c in inside]
        last = opening
    return out


@lru_cache(maxsize=20_000)
def _parts_of(line: str, names: Names) -> tuple[Part, ...]:
    return tuple(_parts([(c.text, c.about) for c in cells(line) if not c.column]))


def for_another(claim: Claim, clause: str, cell: Cell, answer: str = "", question: str = "") -> str:
    """Why the number of this cell belongs to something else than the clause speaks of, or nothing: the price for who pays yearly, the row on reading keys, the most that a setting allows.
    The words closest to the number decide. Those of the whole answer and of the question only count if they say nothing."""
    amount = f'"{" ".join(x for x in (claim.value, claim.unit or claim.noun, claim.direct and _per(claim.direct)) if x)}"'
    near = next((x for x in _parts([(clause, frozenset())]) if x.claim.value == claim.value and _kind_of(x.claim) == _kind_of(claim)), None)
    said = [near.text if near else clause, clause, answer, question]
    row = f"{cell.label} {cell.column}"
    done = {i for i, pattern in enumerate(DONE_WITH) if pattern.search(row)}
    asked = next((x for text in said if (x := {i for i, pattern in enumerate(DONE_WITH) if pattern.search(text)})), set())
    if done and asked and not done & asked:
        return f'{amount} stands in the row "{(cell.label or cell.column).strip()}", and this sentence is about another row'
    every = _parts([(cell.text, cell.about)]) if cell.column else _parts_of(cell.whole, NAMES.get())
    mine = [x for x in every if x.claim.value == claim.value and _kind_of(x.claim) == _kind_of(claim) and (not claim.direct or not x.claim.direct or claim.direct == x.claim.direct) and _same_people(x.about, cell.about)]
    if not mine and near and _kind_of(claim) and any(_kind_of(x.claim) == _kind_of(claim) for x in every) and (other := next((x for x in every if x.claim.value == claim.value and _kind_of(x.claim)), None)):
        return f'{amount} is not given for this: the page says "{other.text.strip(" ,;")}"'
    if not mine or not near:
        return ""
    named = numbers(answer or clause) | numbers(question)
    words, kinds = [near.words, *map(_all_words, said[1:])], frozenset().union(*(k for *_, k in who(near.text)))
    rivals = [x for x in every if x.claim.value != claim.value and _kind_of(claim) and _kind_of(x.claim) == _kind_of(claim) and (not kinds or not x.about or kinds & x.about)]

    def fits(part: Part) -> bool:
        if _AT_LEAST.search(near.before) and _AT_MOST.search(part.before) or _AT_MOST.search(near.before) and _AT_LEAST.search(part.before):
            return False
        for mark in part.words:
            if (other := _other_case(mark)) and other not in part.words and next((mark not in there for there in words if there & {mark, other}), False):
                return False
        for x in (x for x in rivals if part.words and _same_people(part.about, x.about)):
            ours, theirs = part.words - x.words, x.words - part.words
            if near.words & ours == {"reach"} and "each" in near.words & theirs:
                return False  # "each repository stops at 12,500", where the page gives one figure for each repository and another one as the end of all
            told_apart = words[:1] if x.claim.value in named else words  # who names the other figure as well has given each its place
            if not next((bool(there & ours) for there in told_apart if there & (ours | theirs)), True):
                return False
        return True

    here = f"{row} {cell.text}".lower()
    if plain := next((w for w in re.findall(r"[a-z]{7,}", re.sub(r"\bg?zip(?:ped)?\b", "compressed", clause.lower())) if f"un{w[:6]}" in here and not re.search(rf"\b{w[:6]}", here) and f"un{w[:6]}" not in clause.lower()), ""):
        return f'{amount} is given for "{re.search(rf"un{plain[:6]}[a-z]*", here)[0]}", and this sentence says "{plain}"'
    if not near.words & _own_words(cell.text) and any(NEGATES.search(c.text) and c.text != cell.text and not c.column and near.words & _own_words(c.text) for c in cells(cell.whole)):
        return f'{amount} is not given for this: the page says "{cell.text.strip()}"'
    if not any(map(fits, mine)):
        return f'{amount} is not given for this: the page says "{mine[0].text.strip(" ,;")}"'
    if claim.unit in MONEY.values() and (two := _for_another_kind(claim, said, cell)):
        return f'{amount} is the price of "{two[0]}" on the page, and not of "{two[1]}"'
    if claim.unit in MONEY.values() and all(_EXTRA.search(x.text) for x in mine) and not _SAYS_EXTRA.search(f"{answer or clause} {question}"):
        return f'{amount} is the price of what goes beyond the included amount: the page says "{mine[0].text.strip(" ,;")}". Say so'
    usual = _default(cell.text)
    if usual and usual != claim.value and any(c.value == usual and _kind_of(c) == _kind_of(claim) for c in claims(cell.text)) and not _SETTABLE.search(clause):
        return f'{amount} is only the most it can be set to, and the default is {usual}. Say so'
    return ""


_SETTABLE = re.compile(r"\b(?:up to|at most|can|may|could|allow\w*|max\w*|limit\w*|configur\w*|set|rais\w*|increas\w*|extend\w*|chang\w*|adjust\w*|default\w*|longest|most|largest|highest|unless)\b", re.I)


def _default(text: str) -> str:
    """The number that applies if nobody sets another one: "default: 30 seconds", "4 days default"."""
    m = re.search(r"\bdefault(?:s to|:| is| of)? *(\d+(?:\.\d+)?)", text, re.I) or re.search(r"(?<![\w.])(\d+(?:\.\d+)?)(?: [A-Za-z]+)? (?:\(default\)|(?:by |as the )?default\b)", text, re.I)
    return m[1] if m else ""


def _better_row(claim: Claim, clause: str, found: list[Cell], kinds: frozenset[str], statements: list[list[Cell]], question: str) -> str:
    """Another row among the lines of the answer whose name has more of its words: "static redirects: 2,000" for an answer on static redirects that gives the 2,100 of all redirects."""
    if not all(c.column and c.label for c in found):
        return ""
    near = next((x.words for x in _parts([(clause, frozenset())]) if x.claim.value == claim.value), frozenset()) or _all_words(question)
    shared = lambda c: len(near & _own_words(c.label))  # noqa: E731
    others = [c for row in statements for c in row if c.column and c.label and c not in found and _same_people(c.about, kinds) and VALUE.search(c.text) and not c.says(claim) and any(c.column == x.column for x in found)]
    best = max(others, key=shared, default=None)
    return best.label if best and shared(best) > max(map(shared, found)) else ""


WHOSE = stems("free paid plan subscription account tier user customer member signed logged authenticated")  # words for people. They do not say what a number counts


def _has_a_limit(plan: str, claim: Claim, statements: list[list[Cell]], question: str) -> bool:
    """Does the page give this plan a figure for what the answer says is not unlimited? Nobody has to write "not unlimited" on a page that says 200."""
    words = stems(nameless(claim.around[0])) - WHOSE or stems(nameless(question)) - WHOSE
    here = [(len(words & stems(f"{c.label} {c.column} {c.text}")), c.text) for row in statements for c in row if plan in c.about and VALUE.search(RATE.sub(" ", DATE.sub(" ", c.text)))]
    closest = [text for shared, text in here if shared and shared == max(n for n, _ in here)]
    return bool(closest) and not any(re.search(r"\bunlimited\b", text, re.I) for text in closest)


def _only_they(clause: str, statements: list[list[Cell]], question: str) -> bool:
    """ "Only Pro and Team have unlimited pulls" follows from a table that gives every other plan a figure."""
    endless, those = next((c for c in claims(clause) if c.value == "unlimited"), None), frozenset().union(*(kinds for *_, kinds in who(clause)))
    others = frozenset().union(*(c.about for row in statements for c in row)) - those
    every = frozenset().union(*(kinds for _, kinds in NAMES.get().who)) - {"unauthenticated"}
    return bool(endless and others) and every <= those | others and all(_has_a_limit(k, endless, statements, question) for k in others)


_DENIED_FIGURE = re.compile(r"\bnot (?:get|have|receive|include|allow|offer|give|come with|make|pull)(?: (?!more\b|over\b|only\b|just\b|exactly\b|up\b|less\b|fewer\b)[a-z]+){0,2} $", re.I)


_SIGNED_IN = re.compile(r"(?<!un)\b(?:authenticated|(?:signed|logged)[ -]in|(?:sign|log)(?:ing|ging)?[ -]in)\b", re.I)


_HALF = re.compile(r",? (?:and|but|while|whereas) |[,;] ")
SIGNED_IN = frozenset({"people who are signed in"})
# The question says it of whoever asks, and says that it is so: "before I am signed in" and "signing in fails" do not
_AM_SIGNED_IN = re.compile(r"\b(?:i|we|if|when|once|while|after|being|my|our)\b(?:['’]\w+)?(?: [\w'’]+){0,3} (?:authenticated|(?:signed|logged)[ -]in)\b", re.I)
_NOT_THERE_YET = re.compile(r"\b(?:before|until|unless|fail\w*|errors?|cannot|not|never|without|someone|somebody|colleagues?|friends?|have to|has to|need|must|should|guests?|visitors?|anonymous\w*|how (?:do|can) i (?:sign|log))\b", re.I)


def _all_said(words: str, everything: str) -> bool:
    """Does the answer or the question have every one of these words, in whatever form?"""
    return {w[:5] for w in stems(words)} <= {w[:5] for w in stems(everything)}


def _only_some(halves: list[str], mine: str, everything: str) -> bool:
    """ "3,000 for authenticated requests of verified publishers" is no figure for everybody who is signed in, nor is "on weekends, 3,000 for authenticated requests". An answer has to say of whom it is, and when."""
    words = " ".join([mine, *(half for half in halves if not VALUE.search(half))])
    for one, other in re.findall(r"\b([a-z]+)(?:/| or )([a-z]+)\b", words, re.I):  # who asks about an upload need not say "upload/download"
        if _all_said(one, everything) or _all_said(other, everything):
            words = re.sub(rf"\b(?:{one}|{other})\b", " ", words)
    if {x.lower() for x in re.findall(r"\b[A-Z][A-Z\d]+\b", words)} - {"api", "ip"} - set(re.findall(r"\w+", everything.lower())):
        return True  # "from the EU" is too short for a word
    return not _all_said(" ".join(w for w in re.findall(r"[a-z]{3,}", nameless(words).lower()) if stems(w) - _ANY_HEADING - NO_SUBJECT - SMALL_WORDS - _FILLER - GENERIC), everything)


def _part_above(cell: Cell) -> str:
    """The part of the service that the heading of a line names: "Git LFS access" of "Primary rate limit for Git LFS access", "code search" of "Code search limits"."""
    heading = cell.whole.split(": ")[0].split(" / ")[-1] if ": " in cell.whole else ""
    part = re.split(r"\b(?:for|of|on) ", heading, maxsplit=1)[-1]
    return " ".join(w for w in re.findall(r"[\w-]+", nameless(part)) if stems(w) - GENERIC - _ANY_HEADING)


def _of_the_signed_in(cell: Cell, claim: Claim, clause: str, answer: str, question: str) -> Cell:
    """A sentence with two figures, "300 for unauthenticated requests and 3,000 for authenticated ones", names only the first people by a word that is a kind. The figure beside the second people is theirs, and holds
    on any plan if the answer says that it is for who is signed in, or the question that the person is. Not if the line gives it to some of them, or stands under a part of the service that nobody asked about."""
    halves, without, everything = _HALF.split(cell.text.split(": ")[-1]), lambda text: "unauthenticated" in text.lower(), f"{answer} {question}"
    mine = [half for half in halves if claim.value in {m[0].lower() for m in VALUE.finditer(half)}]
    if cell.about != {"unauthenticated"} or cell.column or len(mine) != 1 or without(mine[0]) or not _SIGNED_IN.search(mine[0]) or not any(map(without, halves)):
        return cell
    here = clause[max((m.end() for m in _HALF.finditer(clause) if m.end() <= claim.at), default=0) :]
    said = next((text for text in (_HALF.split(here)[0], clause, answer) if without(text) or _SIGNED_IN.search(text)), "")
    if not said and _AM_SIGNED_IN.search(question) and not _NOT_THERE_YET.search(question):
        said = question
    if not said or without(said) or _only_some(halves, mine[0], everything) or not _all_said(_part_above(cell), everything):
        return replace(cell, about=SIGNED_IN)
    text = f"{cell.text.split(': ')[0]}: {mine[0]}" if ": " in cell.text else mine[0]
    return Cell(text, frozenset(), " ".join(text if c.text == cell.text else c.text for c in cells(cell.whole)))


def unproven(claim: Claim, kinds: frozenset[str], statements: list[list[Cell]], clause: str, answer: str, question: str) -> str:
    """Why the statements do not say this number of these people, or nothing."""
    if claim.value == "unlimited" and kinds and NOT_ENDLESS.search(clause) and all(_has_a_limit(k, claim, statements, question) for k in kinds):
        return ""
    found = [_of_the_signed_in(c, claim, clause, answer, question) for c in carriers(claim, statements, f"{answer} {question}")]
    what = " ".join(x for x in ("at least" if claim.floor else "", claim.value, claim.unit, claim.direct and f"per {claim.direct.removeprefix('1 ')}") if x)
    if missing := sorted(k for k in kinds if not any(not c.about or k in c.whose(claim) for c in found)):
        return f'no statement says "{what}" of {", ".join(missing)}'
    if not found:
        return f'no statement says "{what}"'
    alike = any(len(held := [c for c in row if c.column and c.about]) > 1 and all(c.says(claim) for c in held) for row in statements)  # each plan of the row has the same, so nobody has to be named
    if claim.unit and (day := LATER.search(clause)) and not re.search(rf"\b(?:from|instead of|not) {re.escape(claim.value)}\b", clause) and not SPEAKS_OF_THEN.search(clause):
        then = [c for row in statements for c in row if dated(day[0], c.text) and _amounts(_undated(c.text), claim)[0] and (not kinds or not c.about or c.about & kinds)]
        if then and not any(c.says(claim) for c in then):
            return f'"{what}" is not what the page gives from that day on: "{then[0].text.strip()}"'
    if not kinds and all(c.about for c in found) and not alike:
        return f'say for whom "{what}" holds. The statement is about {" and ".join(sorted(found[0].about))}'
    found = [c for c in found if not kinds or not c.about or c.about & kinds]
    if all(why := [for_another(claim, clause, c, answer, question) for c in found]):
        return why[0]
    found = [c for c, reason in zip(found, why, strict=True) if not reason]
    if better := _better_row(claim, clause, found, kinds, statements, question):
        return f'the row "{better}" fits "{what}" best, and it gives another number'
    words = stems(" ".join(claim.around))
    fits = lambda c: len(words & stems(c.whole if c.column else c.text))  # noqa: E731
    others = [c for row in statements for c in row if not c.column and c not in found and any(_amounts(c.text, claim)) and (not kinds or not c.about or c.about & kinds)] if claim.unit else []
    if others and max(map(fits, others)) > max(map(fits, found)):
        return f'the statement that fits "{what}" best gives another number'
    everything = f"{answer} {question}"
    subject = stems(nameless(clause if len(stems(nameless(clause)) - NO_SUBJECT - WHOSE - {"unlimit"}) > 2 else everything)) - NO_SUBJECT  # "$1 of credit" does not follow from "Wildcard certificates: $1/mo"
    subject -= {"unlimit"}  # two things without a limit are still two things
    if subject and all((here := stems(nameless(wording(c.whole))) - NO_SUBJECT) and not subject & here and not _its_price(claim, c, clause, question) and (_own_words(clause) or not _counts_it(c.label, claim, everything))
                       and not any(len(x) > 4 and y.startswith(x) for x in subject for y in here) for c in found):  # fmt: skip  # "to start up" is about the startup time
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
    usual = [_default(c.text) for c in found]
    if all(usual) and re.search(r"\bdefault|\bunless (?:you|it|they)\b", clause, re.I) and not any(x in numbers(clause) for x in usual):
        return f'"{what}" is not the default, {usual[0]} is'
    if all(usual) and not re.search(r"\bdefault", answer, re.I) and not _CAN_CHANGE.search(answer) and all(x == claim.value for x in usual):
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
    if claim.value != "unlimited" and _DENIED_FIGURE.search(clause[: claim.at]) and not re.search(r"\b(?:if|when|unless|until|without|but)\b", clause, re.I) and not any(NEGATES.search(c.text) for c in found):
        return f'the page gives "{what}", and this sentence denies it'
    return ""


NOT_PAID = re.compile(r"\bnot (?:have to |need to )?pay(?: anything| extra)? for\b|\bnot (?:be )?(?:charged|billed)(?: extra)? for\b", re.I)


def _free_either_way(one: str, other: str) -> bool:
    """ "You do not pay for API requests" denies nothing that "API requests are free" says."""
    return any(NOT_PAID.search(x) and re.search(r"\bfree\b", y, re.I) for x, y in ((one, other), (other, one)))


_NOT_SO_YET = re.compile(r"\b(?:if|when|once|whenever|unless|until|after|before|as soon as|that|which|who|what|whatever|to)\b", re.I)  # "if you go above 10 GB" and "to go above 10 GB" say of nobody that he may


def _past_the_end(clause: str, statements: list[list[Cell]]) -> str:
    """The end that only one of the two knows: "it can grow beyond 10 GB" beside "it cannot grow beyond 10 GB", which wording() has turned into "it reaches at most 10 GB"."""
    kinds = frozenset().union(*(k for *_, k in who(clause)))
    there = [c.text for row in statements for c in row if _same_people(c.about, kinds)]
    for verbs, side, end in ((RISES, _PAST, "most"), (FALLS, _BELOW, "least")):
        ends = lambda text, end=end: set(re.findall(rf"\breaches at {end} ({A_SIZE})", text))  # noqa: E731
        passes = lambda text, verbs=verbs, side=side: {m[1] for m in re.finditer(rf"\b{verbs} {side} ({A_SIZE})", text, re.I) if not _NOT_SO_YET.search(re.split(r"[.,;:] ", text[: m.start()])[-1])}  # noqa: E731
        for one, other in ((ends, passes), (passes, ends)):
            found = [text for text in there if one(clause) & other(text)]
            if found and not any(one(clause) & one(text) for text in there):
                return found[0].strip()
    return ""


def _only_these(half: str, text: str, page: list[tuple]) -> bool:
    """ "Only personal accounts have a free quota" turns nothing round beside "plans for organizations have none", if another sentence says that personal accounts have it."""
    m, no = re.match(r"\W*only ((?:[\w-]+ ){1,4}?)(?:ha(?:s|ve)|gets?|includes?|comes?|can|may|is|are)\b", half, re.I), NEGATES.search(text)
    these, what = (stems(m[1]), stems(half[m.end() :])) if m else (set(), set())
    held = lambda other: these <= stems(other) and len(what & stems(other)) >= 0.6 * len(what)  # noqa: E731  it has to give them that very thing
    return bool(these and no) and not these & stems(text[: no.start()].split(": ")[-1]) and any(held(other.split(": ")[-1]) and denied is False for _, denied, other in page)


_BLOCKED = r"(?:is|are|be|gets?) (?:blocked|disabled|suspended|stopped)\b"
_NOT = r"(?:not|never|no longer)"
_CAN_USE = rf"\b(?:can?|could|may) (?:{_NOT} )?(?:be )?used?\b"
_IS_SHUT = rf"\b(?:{_NOT} )?(?:is|are|be|gets?) (?:{_NOT} )?{_BLOCKED.split(' ', 1)[1]}"
_IF_NOT = re.compile(r"(?:^|: )(?:if|when|while|as long as) ([^,]*), ", re.I)


_CONDITION = re.compile(r"\W*(?:if|when|once|while|unless|without|after|until)\b[^,]*", re.I)


def _in_that_case(sentence: str, around: str) -> bool:
    """ "If you exceed this quota: Budget set to $0: usage is blocked" has its conditions in front. The answer or the question has to say each of them: the amount, and on which side of the limit somebody is."""
    ahead, marks = sentence.split(": ")[:-1], {name for _, name in _marked(around)[1]}
    for part in ahead:
        condition = _CONDITION.match(part)
        sides = {name for _, name in _marked(part)[1]} & set(OTHER_CASE)
        if not {c.value for c in claims(part) if c.unit} <= numbers(around) or not sides <= marks or any(OTHER_CASE[x] in marks for x in sides) or condition and not sides and not _all_said(condition[0], around):
            return False
    return True


def _open_or_shut(text: str) -> str:
    """Can it be used, or is it blocked? Only where the words say so plainly, and nothing if they say both. "Blocked if you do not pay" is blocked."""
    shut, use = re.search(_IS_SHUT, text, re.I), re.search(_CAN_USE, text, re.I)
    if bool(shut) is bool(use):
        return ""
    return "shut" if bool(re.search(_NOT, (shut or use)[0], re.I)) is bool(use) else "open"


def _but_for_that(text: str) -> set[str]:
    """What a sentence says beside that something can be used or is blocked. "For suspended members" stays."""
    return stems(re.sub(rf"{_CAN_USE}|{_IS_SHUT}", " ", text, flags=re.I)) - stems("use usage work works")


def _blocked_either_way(half: str, text: str, statements: list[list[Cell]], around: str) -> bool:
    """ "You cannot use Git LFS for the rest of the month" and "Git LFS usage is blocked for the rest of the month" are one denial. Everything else has to be the same, so that no condition and no time gets lost.
    A condition in front, "If your payment fails: uploads are blocked", may stand in the question."""
    *ahead, last = text.split(": ")
    rest = last if ahead and all(_CONDITION.match(part) for part in ahead) else text
    if not (state := _open_or_shut(half)) or state != _open_or_shut(rest) or _but_for_that(half) != _but_for_that(rest):
        return False
    return any(_in_that_case(c.text, around) for row in statements for c in row if text in c.text)


def _lets_in(half: str, text: str) -> bool:
    """ "You can use builds for the rest of the month" beside "builds usage is blocked for the rest of the month". Neither has a "not", and still they say the opposite."""
    rest = text[m.end() :] if (m := _IF_NOT.search(text)) else text
    return {_open_or_shut(half), _open_or_shut(rest)} == {"open", "shut"} and _but_for_that(half) == _but_for_that(rest)


# Somebody has not got a thing: "we have no card", "without a card", "we never added a card". "We cannot remove our card" and "is our card not enough" say that they have one
_HAS_NOT = re.compile(r"\b(?:(?:not|never)(?: yet| currently| even)? (?:have|got|had|add(?:ed)?|set up|entered|saved|stored|given|provided)|(?:is|are) not(?: yet)?(?= (?:an?|any)\b)|(?:have|has|had|with|is|are|got|['’]s|['’]ve) no|without)\b(?! longer\b)(?: (?:an?|any|one|the|our|your))? ", re.I)
_BUT_WE_DO = re.compile(r"^\W*(?:[\w'’]+ ){1,3}(?:do|does|did|have|has|is|are)\W*$", re.I)


def _under_that_condition(half: str, text: str, around: str) -> bool:
    """ "If your account has no payment method, usage is blocked" has its "not" in the condition. An answer that says "usage is blocked" turns nothing round, if it or the question says that they have none."""
    if not (m := _IF_NOT.search(text)) or not NEGATES.search(m[1]) or NEGATES.search(half) or NEGATES.search(rest := text[m.end() :]):
        return False
    needs, blocked = stems(m[1][NEGATES.search(m[1]).end() :]), re.search(rf"\b{_BLOCKED}", half, re.I) and re.search(rf"\b{_BLOCKED}", rest, re.I)
    if not blocked or not needs or not stems(half) - _POINT <= stems(rest):
        return False
    enough = lambda words: len(needs & stems(words)) >= 0.6 * len(needs)  # noqa: E731
    parts = re.split(r"[.,;:?!] | (?:and|but) ", around)
    lacking = [part for part in parts for m in _HAS_NOT.finditer(part) if (behind := part[m.end() :].split()[:6]) and stems(behind[0]) & needs and enough(" ".join(behind))]  # "no problems with our card" is no word on a missing card
    return bool(lacking) and not any(part not in lacking and (enough(part) or _BUT_WE_DO.search(part)) for part in parts)




_POINT = stems("at that this point then moment")
_ANOTHER = r"\b(?:owner|sender|author|creator|publisher|administrator|admin|organization)\b"


# They speak of somebody else's, say that they are something else, or only use it
_SOMEBODY_ELSES = re.compile(r"\b(?:colleague|friend|client|customer|someone|somebody|person|else|another [\w-]+|other [\w-]+)(?:['’]s|s['’])(?!\w)|\btheirs?\b|\bnot (?:the|an?|one of the) \w+|\b(?:i|we) (?:only |just )?(?:install|receive|pull|download|clone|fork)\b|\b(?:i am|i['’]m|we are|we['’]re) (?:only |just )?(?:an? )?(?:members?|guests?|contributors?|collaborators?|readers?|visitors?)\b", re.I)


def _for_the_other(clause: str, page: list[str], around: str) -> str:
    """ "It counts for the owner, not for you" without its last words, if a line says of the same thing that it is the owner's, and speaks of nobody else. "It counts for you, not for the owner" stays as it is, and so
    does the first one for somebody who is the owner."""
    m = re.search(r",? (?:and )?not (?:for |to |on |in |against )?(?:you|yours?)\W*$", clause, re.I)
    whose = [x.lower() for x in re.findall(_ANOTHER, clause[: m.start()], re.I)] if m else []  # "the organization's owner" is two of them
    if not whose or _TO_YOU.search(clause[: m.start()]):
        return clause
    if any(re.match(r"\W*(?:for |to |on |in |against )(?:you|yours?)\b", text, re.I) for text in page):
        return clause  # "for the owner and for you"
    he, does = "|".join(whose), "|".join([*(re.sub(r"(?:er|or|ation)$", "", x) for x in whose), "run", "manage", "founded", "set up", "opened", "created", "bought", "registered", "started", "made", "built", "wrote", "pay"])  # who sends is the sender
    if re.search(rf"\b(?:i|we) (?:\w+ )?(?:{does})|\b(?:i am|we are|i['’]m|we['’]re|as) (?:an? |the )?(?:[\w-]+ )?(?:{he})\b|\b(?:to|into|in|from|of|with|is) (?:my|our|mine|ours)\b", around, re.I):
        return clause
    if any(re.search(rf"\b(?:i|we)\b.*\b(?:{he})s?\b", x, re.I) and not re.search(rf"\bnot (?:the |an? |one of the )?(?:\w+ )?(?:{he})", x, re.I) for x in re.split(r"(?<=[.!?]) ", around)) or not _SOMEBODY_ELSES.search(around):
        return clause  # "I am one of the admins". And who does not say whose it is may well be the owner
    thing = stems(re.split(r"\b(?:is|are|was|were|counts?|goes|go|belongs?)\b", clause)[0])
    return clause[: m.start()] if thing and any(all(re.search(rf"\b{x}", text, re.I) for x in whose) and thing <= stems(text) and not NEGATES.search(text) and not _TO_YOU.search(text) for text in page) else clause


_HELPERS = stems("do does did will would can could may might be is are was were it this that")


def turned(clause: str, statements: list[list[Cell]], around: str = "") -> str:
    """The words on the page nearest to the clause, if one of the two says "not" and the other does not."""
    if end := _past_the_end(clause, statements):
        return end
    if _taken_away(clause, statements):
        return ""  # "no longer exists" beside "has been removed"
    halves = lambda text: re.split(r",? (?:and|but|while|although) ", text)  # noqa: E731
    denies = lambda text: bool(re.search(r"\b(?:no|not(?! [^.]*\buntil\b)|never|none|nor|neither|without|unlimited)\b", text, re.I))  # noqa: E731  "not started until" is "waits until"
    goes_on = re.compile(r"\W*(?:do(?:es)?|is|are|was|were|will|can|may|must|has|have|not|never|cannot|unlimited)\b", re.I)
    mixed = [stems(c.text) for row in statements for c in row if any(goes_on.match(half) and denies(half) for half in halves(c.text)[1:])]
    clause = re.sub(rf",? not (?=(?:the |an? )?(?:\d|(?:{MONTHS})\b))[^,;]*", "", clause)  # "April 1, not March 1" denies the old day
    page = [(stems(half), None if re.search(r"\bonly\b", half, re.I) else denies(half), half) for row in statements for c in row for half in halves(c.text)]
    for half in halves(nameless(_for_the_other(clause, [text for *_, text in page], around))):
        words = stems(half)
        most = max((len(words & there) for there, *_ in page), default=0)
        near = [(no, text) for there, no, text in page if len(words & there) == most]
        if len({no for no, _ in near}) > 1:  # "do" is no word to be near by: "it does not count against your secondary limit" is about "it can count against your secondary limit"
            closest = max(len((words - _HELPERS) & stems(text)) for _, text in near)
            near = [(no, text) for no, text in near if len((words - _HELPERS) & stems(text)) == closest]
        if shut := next((text for *_, text in page if _lets_in(half, text)), ""):
            return shut.strip()
        if any(len(words & there) > most for there in mixed):
            continue  # "Unused minutes are lost and do not roll over": what the second half denies is said of the first one's subject
        if len(words) > 2 and most >= 0.6 * len(words) and all(no is not None and no != denies(half) and not _free_either_way(half, text) and not _only_these(half, text, page) and not _blocked_either_way(half, text, statements, around) and not _under_that_condition(half, text, around) for no, text in near):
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
TOO_MUCH = "does not follow from the statements"  # a word such as "only", "never" or "refund"


_AVOIDS = re.compile(r"\bavoid\w*", re.I)  # "upgrade to avoid charges" says that there are some. It only bears out an answer that says how to avoid them
ACCOUNT = r"(?:plan|subscription|account|tier|user|member|customer)s?\b"
_ITS_OWN_PRICE = PRICE_TALK | WHOSE | {"money"}


_PEOPLE = stems("user member customer")
_NEXT_THOUGHT = r",? (?:but|while|whereas) |, and |; "


def _called_free(cell: Cell, about: set[str], kinds: frozenset[str]) -> bool:
    """Does the cell call this free for these people? "Users with a free Personal account" have an account that costs nothing. That bears out nothing on what Pro pays, and nothing on
    what they pay for extra pulls themselves. The name of a plan called Free is no more than that either, but in "Egress. Free: Free. Pro: Free." the second "Free" is a price."""
    for m in re.finditer(r"\bfree\b", cell.text, re.I):
        behind, whose, own = cell.text[m.end() :], cell.about, False
        if cell.text[: m.start()].endswith(": ") and re.fullmatch(r"\W*", behind) and stems(cell.column) - WHOSE:
            whose = frozenset().union(*(kinds for *_, kinds in who(cell.column)))
        else:
            plan = next((x for start, end, x in who(cell.text) if start <= m.start() < end or start > m.end() and re.fullmatch(f" {NAMES.get().branded}", behind[: start - m.end()], re.I)), None)
            own = plan is not None or bool(re.match(f" {ACCOUNT}", behind, re.I))
            whose = (plan or frozenset()) if own else whose
        thought = f"{re.split(_NEXT_THOUGHT, cell.text[: m.start()])[-1]} {re.split(_NEXT_THOUGHT, behind)[0]}"
        its = _denied(cell.label) - {"money"} or _denied(thought) - {"money"}  # a row is about its first cell: "Egress. Standard storage: Free." says nothing of storage
        if not its or re.match(r"\W*(?:they|it|this|these|those|both|all)\b", thought, re.I):
            its = _denied(cell.whole)  # "Guests can look at a board. They are free."
        its_price = about <= _ITS_OWN_PRICE and (own or whose & kinds or not kinds and not about & _PEOPLE)  # "members pay nothing" does not follow from "guests are free", nor "Pro costs nothing" from "start for free"
        if _same_people(whose, kinds) and (its_price or not own and about & its):
            return True
    return False


_OVER = r"(?:removed|discontinued|retired|withdrawn|abolished|replaced)"
_NO_LONGER_THERE = re.compile(r"^\W*(?:the |these |those )?([\w -]+?) (?:no longer exists?|(?:do|does) not exist any ?more)\W*$", re.I)


_COUNTS_AGAINST = re.compile(r"\bcounts? (?:against|towards?) (?:your|the|this|a|any) ((?:[\w-]+ ){0,4}?)(?:limit|quota|allowance|budget)s?\b", re.I)


def _what_is_spared(cell: Cell, before: str) -> str:
    """What a line says does not count: "Cancelled builds", or, for "Calling this endpoint", the name that stands before that word further up in the line: "the GET /rate_limit endpoint"."""
    named = re.search(r"\bthis ([\w-]+)", before, re.I)
    if named and (m := re.search(rf"([\w/.-]+) {re.escape(named[1])}\b", cell.whole.partition(before)[0], re.I)):
        return m[1]
    if any(map(_CONDITION.match, before.split(": "))):
        return ""  # what stands in a condition is asked for elsewhere
    return " ".join(w for w in re.findall(r"[a-z]{3,}|\d+", nameless(before).lower()) if w.isdigit() or stems(w) - _HELPERS - GENERIC - _DOING)


def _of_others(there: list[Cell], around: str) -> bool:
    """Do all lines that deny it speak of a plan that nobody named, or make an exception?"""
    kinds = frozenset().union(*(kinds for *_, kinds in who(around)))
    return bool(there) and all(c.about and not c.about & kinds or re.search(r"\b(?:except\w*|other than|apart from|excluding|unless)\b", c.text, re.I) for c in there)


_DOING = stems("call calls use uses make send get run once arrive")


def _another_limit(clause: str, statements: list[list[Cell]], answer: str, question: str) -> bool:
    """ "It does not count against your storage limit" beside "it does not count against your primary rate limit": the page names the limit, and it is another one. "Your limit" is not enough beside a line that goes on
    "but it can count against your secondary rate limit", unless the answer says that as well. Nor is it enough if the line speaks of cancelled builds, or begins "Once the headers arrive", and nobody has said that."""
    if not (mine := _COUNTS_AGAINST.search(clause)):
        return False
    which, small, around = stems(mine[1]) - stems("rate usage"), stems("rate usage"), f"{answer} {question}"
    ahead = [stems(m[0]) for row in statements for c in row if _COUNTS_AGAINST.search(c.text) and NEGATES.search(c.text) for part in c.text.split(": ") if (m := _CONDITION.match(part))]
    if ahead and all(len(x & stems(around)) < 0.6 * len(x) for x in ahead):
        return True
    halves = [(bool(NEGATES.search(half)), stems(m[1]) - small, _what_is_spared(c, half[: m.start()])) for row in statements for c in row for half in re.split(r",? (?:and|but|while|although) ", c.text) if (m := _COUNTS_AGAINST.search(half))]
    theirs, counted, names = [x for no, x, _ in halves if no], [x for no, x, _ in halves if not no], [it for no, _, it in halves if no and it]
    if re.match(r"\W*(?:it|this|that|them|these|those|they)\b", clause, re.I) and (names and not any(it.lower() in around.lower() if "/" in it else re.search(r"(?: [\w-]+){0,2} ".join(rf"\b{re.escape(w[:5])}\w*" for w in it.split()), around, re.I) for it in names) or _of_others([c for row in statements for c in row if _COUNTS_AGAINST.search(c.text) and NEGATES.search(c.text)], around)):
        return True  # they asked about builds, or about failed ones, or are on another plan
    if not theirs:
        return not any(NEGATES.search(c.text) and {"count", "limit"} <= _denied(c.whole) for row in statements for c in row)
    if not which:
        return any(x and x not in theirs and not x & stems(answer) for x in counted)
    return all(x and which - x for x in theirs)


_IN_A_CASE = re.compile(r"\b(?:if|when|once|after|while|until|before|unless)\b[^,.;:]*", re.I)


def _another_sum(clause: str, statements: list[list[Cell]], answer: str, question: str) -> bool:
    """ "Your price is not worked out again" beside "the storage usage for that month is not recalculated". The page says of one sum in one case that it stays, so a line has to have every word of the clause."""
    if not re.search(r"\brecalculated\b", clause, re.I):
        return False
    lines = [c for row in statements for c in row if re.search(r"\brecalculated\b", c.text, re.I) and NEGATES.search(c.text)]
    there = [] if _of_others(lines, f"{answer} {question}") else [c.text for c in lines]
    always = lambda text: bool(re.search(r"\b(?:never|no|none|nothing)\b", text, re.I))  # noqa: E731  "no invoice" is more than "the invoice for that month"
    short = lambda text: {w[:5] for w in _denied(text) - POSSIBLE}  # noqa: E731
    around = short(f"{answer} {question}")

    def in_that_case(text: str) -> bool:
        """ "After it has been sent", or "if you delete files": two words in three, without those for the time. Without a case, one of the words that the clause has not."""
        case, rest = _IN_A_CASE.search(text), short(text) - short(clause)
        return 3 * len(when & around) >= 2 * len(when) if case and (when := short(re.sub(r"\b(?:partway|halfway|through\w*|during|calendar|middle|start|end|days?|weeks?|months?|years?)\b", " ", case[0], flags=re.I))) else not rest or bool(rest & around)

    return not any(short(clause) <= {w[:5] for w in _denied(text)} and (always(text) or not always(clause)) and in_that_case(text) for text in there)


# "Removed for new customers", "replaced on Pro" and "replaced with bigger ones" leave something of it
_ALL_OF_IT = re.compile(rf"\W*$|(?: and {_OVER})?(?:,? (?:on|in|since|as of) (?:{DATE.pattern}|\d{{4}}))?(?:(?<=replaced) (?:with|by) (?!.*\b(?:ones?|new|newer|bigger|larger|smaller|better|other|others|another)\b)(?:(?! and | but )[^.;,])*)?(?:\W*$| and you )", re.I)
_SOME_KIND = re.compile(rf"\b(?:{OLDER}|some|certain|many|most|several|few|unused|extra|free|trial|\d[\w.]*) $", re.I)


def _taken_away(clause: str, statements: list[list[Cell]]) -> bool:
    """ "Data packs no longer exist" beside "Data packs have been removed". A line that says "These have been removed" means what the sentence before it ends with. All of them have to be gone, for everybody."""
    if not (m := _NO_LONGER_THERE.match(clause)):
        return False
    plain = lambda text: [w.rstrip("s") for w in re.findall(r"[\w-]+", text.lower()) if w not in ("the", "these", "those", "all", "our", "any")]  # noqa: E731
    thing = plain(m[1])
    for row in statements:
        for before, cell in zip([None, *row], row, strict=False):
            gone = re.search(rf"(?:^|: )([^:,;]*?) (?:have|has|were|was|are|is)(?: been)? {_OVER}\b", cell.text, re.I)
            if not gone or cell.about or not _ALL_OF_IT.match(cell.text, gone.end()) or any(re.search(r"\b(?:still|keeps?|existing|except)\b", c.text, re.I) for c in row):
                continue  # "you can still use the ones you have"
            named = re.search(rf"{re.escape(m[1])}\W*$", before.text, re.I) if before and re.fullmatch(r"\W*(?:these|they|it|this)", gone[1], re.I) else None
            if thing == plain(gone[1]) or named and not _SOME_KIND.search(before.text[: named.start()]):
                return True
    return False


_NOT_NOW = re.compile(r"^\W*not (?:at the moment|right now|currently|at present|for now)(?:, (?:neither )?for ([\w -]+?)(?: n?or (?:for )?([\w -]+?))?)?\W*$", re.I)
_DO_YOU_CHARGE = re.compile(r"^\W*(?:do|will|would|does) (?:you|it|they|\w+) (?:charge|bill)(?: me| us| anything| money)* (?:for|to) ([^?.]+)\?\W*$", re.I)


_A_CASE = re.compile(r"\W*(?:if|when|once|while|unless|until|after|before|during|for|with|without|on|in|as long as|only|the first)\b", re.I)
_MEASURED = stems("storage bandwidth transfer traffic usage use data")


def _free_for_now(clause: str, question: str, statements: list[list[Cell]]) -> bool:
    """ "Not at the moment" has its verb in the question: "do you charge for images in the registry?". It is borne out by a line that says that just this thing is currently free, with every word of the question,
    to everybody and in every case. "Extra seats are currently free" says nothing of seats, and "for students" nothing of others."""
    if not (m := _NOT_NOW.match(clause)) or not (asked := _DO_YOU_CHARGE.match(question)):
        return False
    things = stems(" ".join(filter(None, (asked[1], *m.groups()))))
    plans = frozenset().union(*(kinds for *_, kinds in who(question)))
    for cell in (c for row in statements for c in row if not c.about or plans and plans <= c.about):
        *above, said = cell.text.split(": ")
        free = re.fullmatch(r"(.*?) (?:is|are) currently free\W*", said, re.I)
        if free and not any(map(_A_CASE.match, (*above, said))) and not VALUE.search(free[1]) and things <= stems(cell.text) and stems(free[1]) - things <= _MEASURED:
            somewhere = [x for x in above if not stems(x) & (stems(said) | GENERIC | stems("free billing"))]  # "Region Europe: transfer is currently free"
            costs = any(things <= stems(c.text) and any(x.unit in MONEY.values() and x.value != "0" for x in claims(c.text)) for row in statements for c in row)
            return not somewhere and not costs
    return False


_AT_REST = r"(?:stopped|paused|suspended|idle|inactive|offline|asleep|shut down|turned off|not (?:active|running))\b"
_RUNS = re.compile(r"(?<!not )\b(?:active|busy|running|runs|awake|working|online|again|restarted|resumed?|started)\b", re.I)


def _only_then(clause: str, answer: str, question: str, statements: list[list[Cell]]) -> bool:
    """ "Compute time, no: that only runs while the machine is active", asked about a machine that is stopped. A line has to give the same thing with the same "while"."""
    if not (m := re.match(r"\W*([\w -]+), no[:,;.]?\W*$", clause, re.I)):
        return False
    then = re.search(rf"{re.escape(clause.strip())} (?:that|it|this) (?:is )?only [^.,;:]*?\b(while [^.,;:]+)", answer, re.I)
    thing = then and re.match(r"while (?:the|an?|your) ([\w-]+)", then[1], re.I)
    if not thing or not re.search(rf"\b{thing[1]}(?: (?:is|has been|['’]s)|['’]s)(?: (?:now|currently|just|already))? {_AT_REST}|\b(?:i|we)(?: have|['’]ve)?(?: just)? {_AT_REST} (?:my|our|the) {thing[1]}\b", question, re.I) or _RUNS.search(question):
        return False  # "I paused another one", "it was paused and I started it again", "it is never idle"
    return any(stems(m[1]) <= stems(c.text) and (held := re.search(r"\b(while [^.,;:]+)", c.text, re.I)) and stems(held[1]) == stems(then[1]) and not NEGATES.search(c.text) for row in statements for c in row)


def denies_alone(answer: str, statements: list[list[Cell]], question: str = "") -> list[str]:
    """What the answer denies although no statement does. "The page no longer mentions a charge" does not mean that there is no charge: another page, or the invoice, may say otherwise."""
    holds = lambda text: HOLDS_BACK.search(text if _AVOIDS.search(answer) else _AVOIDS.sub(" ", text))  # noqa: E731
    held = [(c, _denied(" ".join((c.text, c.column, c.label)))) for row in statements for c in row if holds(c.text)]
    plans = lambda text: frozenset().union(*(kinds for *_, kinds in who(text)))  # noqa: E731
    out, asked, earlier, page = [], plans(question), frozenset(), [half for row in statements for c in row for half in re.split(r",? (?:and|but|while|although) ", c.text)]
    clauses = re.split(r"(?<=[.!?;:]) |,? (?:while|whereas|but|although|though|and|so|therefore|thus|hence|meaning|(?:which|that) means)\b (?:that )?", answer)
    for clause, before in zip(clauses, ["", *clauses], strict=False):
        earlier = plans(clause) or earlier  # a clause that names no plan goes on about the one before it
        clause = _for_the_other(re.sub(r"^\W*(?:yes|no)\b(?:[,.:;!]+ ?|$)", "", clause, flags=re.I), page, f"{answer} {question}")
        said = re.sub(r"\b(?:if|when|unless|whether|in case|as long as|until) [^,]*,?", " ", clause, flags=re.I)  # a condition denies nothing
        undone = UNDONE.search(said) if not VALUE.search(said) else None
        if LEFT_OUT.search(clause) or not (m := NEGATES.search(said) or undone):
            continue
        if re.search(r"\bnot(?: only| just|e\b)|\bno (?:more than|less than)\b|\bnot? matter\b|\bnot (?:more|less|fewer|over|above|(?:the |an? |on |from |by |in )?(?:\w+ )?(?:\d|(?:" + MONTHS + r")\b))", said, re.I):
            continue  # "no more than 5" is a limit, "not March 1" names the old day, and numbers and days are compared elsewhere
        what, thing = _denied(m[0]) | _denied(said[m.end():]), _denied(said[: m.start()])
        what = (what - POSSIBLE or thing or what) if len(said.split()) > 2 or undone else set()  # "Sorry, no." answers, and the next sentence says what
        if re.fullmatch(r"\W*[\w-]+, no\W*", clause, re.I) and any(thing & _denied(c.whole) for row in statements for c in row):
            what = thing  # "Storage, no:" denies the storage. "Sorry, no:" denies nothing by itself
        if not what and m[0].lower() in ("none", "nothing"):  # "On-demand charges: none."
            what = _denied(before)
        about = what | thing
        if not what:
            continue
        enough = 1 if len(what) < 4 else 2
        if not _another_limit(clause, statements, answer, question) and not _another_sum(clause, statements, answer, question) and any(len(what & there) >= enough or len(what & there) and len(about & there) > 1 for _, there in held):
            continue
        there = lambda c, word: not what - {word} or len(about & (_denied(c.whole) | {word})) > 1  # noqa: E731, B023
        kinds, every = plans(clause) or earlier | asked, [c for row in statements for c in row]
        if "money" in what and any(there(c, "money") and _called_free(c, about, kinds) for c in every):
            continue  # what is free costs nothing
        if "limit" in what and any(there(c, "limit") and re.search(r"\bunlimited\b", c.text, re.I) for c in every):
            continue  # what is unlimited has no cap. Whose cap it is, unproven() asks: "Personal is not unlimited" is true beside "Pro: unlimited"
        if _taken_away(clause, statements) or _free_for_now(clause, question, statements) or _only_then(clause, answer, question, statements):
            continue
        out.append(f'"{clause.strip()}" {ALONE}. That a page says nothing about it does not mean that it is so. If the pages have dropped it, write "the page no longer states ...", or else leave it out')
    return out


_WITHIN = re.compile(rf"\b(?:within|below|under|inside|not (?:be |go )?(?:over|above|beyond|exceed)|less than|fewer than){_LIMIT_WORDS}", re.I)
_BEYOND = re.compile(rf"\b(?:over|above|beyond|exceed\w*|past|more than){_LIMIT_WORDS}", re.I)
_MAY_I = re.compile(r"^\W*(?:so |then |and )?(?:can|may|could) (?:I|we) (?!(?:not|only)\b)|^\W*(?:am I|are we) allowed to ", re.I)
_ANOTHER_WAY = re.compile(r"\b(?:extra|additional\w*|further|after\w*|buy\w*|pay\w*|costs?|charge\w*|contact|request|ask|upgrad\w*|unless|except\w*|only if|if)\b", re.I)


def _allowed(claim: Claim, about: str, kinds: frozenset[str], rows: list[list[Cell]]) -> tuple[float, str] | None:
    """How much of this the page allows these people, in base units, with its words. None if it gives no single figure for it."""
    words, fit = stems(nameless(about)), []
    for c in [piece for row in rows for whole in row for piece in whole.by_plan()]:
        there, endless = _amounts(_undated(c.text), claim)
        there = there or ([] if endless else [float(x.strip("%")) for x in c.bare(NAMES.get().units[claim.unit]) if x[0].isdigit()][:1])
        often = rates(c.text)
        if (there or endless) and not (kinds and c.about and not kinds & c.about) and not re.search(r"\bminimum\b|\bat least\b|\bfrom \d", c.text, re.I) and (not often or not claim.direct or claim.direct in often):
            fit.append((len(words & stems(nameless(f"{c.label} {c.column} {c.text}"))), max(there, default=float("inf")), c.text.strip()))
    best = {size: text for shared, size, text in fit if shared == max(n for n, *_ in fit)}
    return best.popitem() if len(best) == 1 else None


def misjudged(answer: str, statements: list[list[Cell]], question: str) -> list[str]:
    """Where the answer holds the person's own figure against the limit and gets it wrong: "yes, 3 are within the limit" beside "up to 1". All of its numbers are on the page or in the question, so nothing else sees it."""
    read = wording(re.sub(r"\bmore than one\b", "more than 1", question, flags=re.I))  # elsewhere "more than one" counts nothing
    asked = [(c, part[: c.at]) for part in CLAUSE.split(read) for c in claims(part) if c.unit and c.unit not in MONEY.values() and c.unit not in SECONDS and c.value != "unlimited"]
    size = lambda c: float(c.value.strip("%")) * KILOBYTES.get(c.unit, 1)  # noqa: E731
    plans = lambda text: frozenset().union(*(kinds for *_, kinds in who(text)))  # noqa: E731
    out = []
    for part in (part for clause in CLAUSE.split(answer) for part in re.split(r", (?:so|and|which|but) ", clause)):
        within = _WITHIN.search(part)
        if not (judged := within or _BEYOND.search(part)):
            continue
        theirs = next((x for c in claims(part) if c.at < judged.start() for x, _ in asked if x.value == c.value and c.unit in ("", x.unit)), None)
        most = theirs and _allowed(theirs, f"{part} {read}", plans(part) or plans(answer) or plans(read), statements)
        if most and (size(theirs) > most[0]) is bool(within):
            out.append(f'"{part.strip()}" compares the wrong way: the page says "{most[1]}"')
    said = re.match(r"\W*(yes|no)\b", answer, re.I)
    if said and _MAY_I.search(read) and len(asked) == 1 and not _ANOTHER_WAY.search(answer) and (most := _allowed(asked[0][0], read, plans(answer) or plans(read), statements)):
        wanted, before = asked[0]
        fits = most[0] > size(wanted) if re.search(r"\b(?:more than|over|above) $", before, re.I) else most[0] >= size(wanted)
        if fits is not (said[1].lower() == "yes"):
            out.append(f'"{said[1]}" is the wrong answer to a question about {wanted.value} {wanted.unit}: the page says "{most[1]}"')
    return out


_ASKS_WHETHER = re.compile(r"^\W*(?:is|are|was|were|do|does|did|can|may|will|has|have)\b[^?]*\?\W*$", re.I)


def answers_the_other_way(answer: str, question: str) -> str:
    """ "No. Requests to static assets are free." to somebody who asked whether they are free: the word before the sentence says the opposite of the sentence."""
    m = re.match(r"\W*(yes|no)\b[,.:;!]* (?=\S)", answer, re.I)
    if not m or not _ASKS_WHETHER.search(question) or NEGATES.search(question) or re.search(r"\b(?:only|or|still|any ?more|more|less)\b", question, re.I):
        return ""
    first = CLAUSE.split(answer[m.end() :])[0]
    held = lambda text: stems(text) - stems("does did will may must was were been being there here") | {k for *_, kinds in who(text) for k in kinds}  # noqa: E731
    if VALUE.search(first) or re.search(r"\b(?:gone|lifted|over)\b", first, re.I) or HOLDS_BACK.search(first) and not NEGATES.search(first) or not held(question) <= held(first) or len(held(question)) < 2:
        return ""
    return m[1] if bool(NEGATES.search(first)) is (m[1].lower() == "yes") else ""


# What happened on a day. "Bought before December 10" is no word on what ended that day. Each line has the verb, what a page says in its place, and the words right before a day that mean the same.
HAPPENED = [(re.compile(rf"\b(?:{said})(?: [a-z]+){{0,3}} (?:on|in|at|from|by|since)$", re.I), re.compile(verbs, re.I), re.compile(rf"\b(?:{before})$", re.I), side) for said, verbs, before, side in (
    (r"end(?:s|ed)?|stop(?:s|ped)?|expire[sd]?|retired?|ceased?|closed|(?:was|were) (?:removed|dropped|discontinued|shut down)", r"\b(?:end|stop|expir|retir|ceas|clos|remov|drop|discontinu|shut)|\bno longer\b", "until|through|till", -1),
    (r"(?:took|takes?|came|comes?|went|goes) (?:in)?(?:to )?(?:effect|force)|start(?:s|ed)?|began|begins?|launched|introduced", r"\b(?:start|beg[aiu]n|effect|force|launch|introduc)", "from|as of|since", 0),
    (r"(?:went|goes|go) (?:up|down)|rose|rises?|fell|falls?|increased?|decreased?|(?:was|were|is|are) (?:raised|lowered|changed|cut)|changed?", r"\b(?:start|beg[aiu]n|effect|force|introduc|chang|rais|ris|ros|increas|lower|decreas|cut)", "from|as of|since", 0),
)]  # fmt: skip


def happened(clause: str, statements: list[list[Cell]]) -> str:
    """The day on which the clause says that something ended, began or changed, if the page gives that day for another kind of thing."""
    for m in DATE.finditer(clause):
        for said, verbs, right_before, side in HAPPENED:
            there = [(c.text, day) for row in statements for c in row for day in DATE.finditer(c.text) if dated(m[0], day[0])] if said.search(clause[: m.start()].rstrip()) else []
            spans = lambda text, day, side=side: bool(re.search(r"\bbetween\b", text) and _denied(DATE.sub(" ", clause)) & _denied(DATE.sub(" ", text))) and [*DATE.finditer(text)][side].start() == day.start()  # noqa: E731
            if there and not any(verbs.search(text) or right_before.search(text[: day.start()].rstrip()) or spans(text, day) for text, day in there):
                return m[0]
    return ""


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


# "Only paid plans have unlimited pulls. You have 200 per 6 hours." The first sentence is about others, so "you" is whoever asked. After "upgrade to Docker Pro" or "on Docker Pro" it need not be
_TO_YOU = re.compile(r"\b(?:you|yours?)\b", re.I)
_OFFERS = re.compile(r"\b(?:upgrad|switch|mov|chang|choos|subscrib|buy|if|with|when|once|then)\w*|^\W*(?:on|under|get|take|use|try)\b", re.I)


_A_PRICE = rf"(\d+(?:\.\d+)?) ({CODES})(?: ({RATE.pattern}))?"
_TWO_PRICES = re.compile(rf"\W*(?:(?:yes|no), )?(?:(?:it|that|this|which) (?:is|costs?) )?{_A_PRICE},? (?:against|versus|vs\.?|and not) (?:only |just )?{_A_PRICE}\W*", re.I)


_TIMES_AS_MUCH = re.compile(r"(?<!than )(?<!least )(?<!most )(?<!over )(?<!under )(?<!up to )(?<!not )\b(\d+(?:\.\d+)?) times (?:(?:as|more) (?:expensive|much|dear)|(?:the|its) price|cheaper)\b", re.I)
_MORE_THAN, _LESS_THAN = re.compile(r"\b(?:more expensive|dearer|costs? more|more) than\b", re.I), re.compile(r"\b(?:cheaper|less expensive|costs? less|less) than\b", re.I)
_TO_COMPARE = stems("is are does do did will would can what how much more less expensive dearer cheaper cost costs price prices times really actually true compared beside against versus than between difference and the its one that it hour month minute year day per")


def _the_right_way_round(yes: str, question: str, first: float, second: float) -> bool:
    """Does a yes or a no fit two prices? Only questions of three plain kinds can be judged: "16 times as expensive as", "more expensive than" and "cheaper than"."""
    times, more, less = _TIMES_AS_MUCH.search(question), _MORE_THAN.search(question), _LESS_THAN.search(question)
    if NEGATES.search(question) or not first or not second or not times and (bool(more) is bool(less) or re.search(r"\btimes\b", question, re.I)):
        return False
    ratio = second / first if less or times and "cheaper" in times[0].lower() else first / second
    fits = abs(ratio / float(times[1]) - 1) < 0.01 if times else ratio > 1
    return fits is (yes.lower() == "yes")


def _two_prices(clause: str, answer: str, question: str, statements: list[list[Cell]]) -> bool:
    """ "Yes: $2.88 an hour against $0.18", after a question that names two things. Neither price says whose it is, and the order does. So the first price has to stand in the row of the first thing and the second in that
    of the second, in two rows that say the same but for their numbers, and a unit has to be in the row, if only in its column for the unit of measure."""
    if not (m := _TWO_PRICES.fullmatch(clause)):
        return False
    question = re.sub(r"\btwice as\b", "2 times as", question, flags=re.I)
    things = [c for part in CLAUSE.split(question) for c in claims(part) if c.unit and c.unit not in SECONDS and c.unit not in MONEY.values() and c.value != "unlimited"]
    if len(things) != 2 or things[0].unit != things[1].unit or things[0].value == things[1].value:
        return False
    rows = []
    for thing, (value, unit) in zip(things, ((m[1], m[2]), (m[m.lastindex and 6], m[7])), strict=True):
        mine = [row for row in statements if {c.value for cell in row for c in claims(cell.text) if c.unit == thing.unit} == {thing.value}]
        prices = [{(c.value, c.unit) for cell in row for c in claims(cell.text) if c.unit in MONEY.values()} for row in mine]
        if len(mine) != 1 or prices[0] != {(value, unit)}:
            return False
        rows.append(mine[0])
    more = [c.value for part in CLAUSE.split(question) for c in claims(part) if c.at not in {x.at for x in things} and (c.unit or c.value not in {"1", *(m[1] for m in _TIMES_AS_MUCH.finditer(part))})]  # "a 2-core one on Pro"
    if more or stems(nameless(question)) - _TO_COMPARE - stems(" ".join(cell.text for row in rows for cell in row)):
        return False  # "50% more expensive", "a little more expensive", "also when it is stopped": two prices do not answer that
    plain = [re.sub(r"\d+(?:\.\d+)?", "", " ".join(cell.text for cell in row)) for row in rows]
    often = [{x for cell in row for x in rates(cell.text) | (times(cell.text) if re.match(r"(?:billing )?unit\b", cell.text, re.I) else set())} for row in rows]
    yes, about, asked = re.match(r"\W*(yes|no)\b", answer, re.I), [frozenset().union(*(cell.about for cell in row)) for row in rows], frozenset().union(*(kinds for *_, kinds in who(f"{question} {answer}")))
    same = plain[0] == plain[1] and about[0] == about[1] and (not about[0] or bool(asked) and asked <= about[0])
    return same and all(rates(clause) <= x for x in often) and (not yes or _the_right_way_round(yes[1], question, float(m[1]), float(m[6])))


_LOWER_END = r"(?:(?:starts?|begins?|starting|beginning) (?:at|with|from)|from|at least|(?:a )?minimum(?: of)?)"
_UPPER_END = r"(?:reaches at most|up to|at most|(?:a )?maximum(?: of)?|max|limited to|capped at|(?:limit|cap)(?: is| of)+)"
# "The price will never go above $9" and "the limit cannot rise above 200" say of the price or the limit itself that it stays
_IT_STAYS = re.compile(rf"\b(?:limit|quota|allowance|price|cost|fee|bill|charge|rate)s?\b[^.!?;:]*?(?:n['’]t|\bcannot|\bnot|\bnever)\b(?: be)?(?: ever)? {RISES} {_PAST} ", re.I)


def ends_alone(answer: str, statements: list[list[Cell]], question: str, written: str) -> list[str]:
    """Where the answer calls a number the end of something, "it stops at 10 GB" or "you cannot go above 10 GB", and no line does. A price, an amount that is included, and the size at which something starts are no upper
    ends, and an upper end is not where it starts. written: the answer before wording(), which turns "never goes above" into "reaches at most"."""
    out, asked = [], frozenset().union(*(kinds for *_, kinds in who(question)))
    for clause in CLAUSE.split(answer):
        kinds = frozenset().union(*(kinds for *_, kinds in who(clause))) or asked
        for m in re.finditer(rf"\b(?:(reaches at most)|(?:starts?|begins?) (?:at|with|from)|(?:minimum|lowest|least)(?: [a-z]+){{0,3}}? (?:is|of)) ({A_SIZE})", clause, re.I):
            size = rf"(?: [a-z]+)? {re.escape(m[2])}(?![\w.]*\d)"
            there = [c for row in statements for c in row if m[2] in {x[0] for x in VALUE.finditer(c.text)} and _same_people(c.about, kinds)]
            below = [bool(re.search(rf"\b{_LOWER_END}{size}", c.text, re.I)) for c in there]
            above = [bool(re.search(rf"\b{_UPPER_END}{size}", c.text, re.I)) for c in there]
            if not m[1]:
                fine = not any(above) or any(below)
            elif _IT_STAYS.search(written):
                fine = any(re.search(rf"\b(?!(?:limit|cap) (?:is|of)\b){_UPPER_END}{size}", c.text, re.I) for c in there)  # "a daily limit of 100,000" does not say that it will never rise
            elif re.search(r"\bnever\b", written, re.I):
                fine = any(above)  # "never" is more than a limit in a table
            else:
                part = rf"(?<![\w.]){re.escape(m[2])}(?: [\w-]+){{0,3}} (?:of (?:your|the|its|their|this)|left|remaining|used|more)\b"  # "you have used 8 GB of your storage limit"
                higher = rf"\b{_UPPER_END} (?:[a-z]+ )?(?!{re.escape(m[2])}(?![\w.]*\d))[$\d]"  # "10,000 (up to 10M)"
                softer = rf"\b(?:bursts?|peaks?|on request)\b|\bdefault\b[^.;,\d]{{0,20}}{re.escape(m[2])}(?![\w.]*\d)|{re.escape(m[2])}[^.;,\d]{{0,20}} by default\b|\bcan be (?:raised|increased|extended)\b"
                table = lambda c: c.whole if c.column or re.search(r"\b(?:it|this) is\b", c.text, re.I) else c.text  # noqa: E731  the name of a table holds for its rows, and "it" is the thing of the sentence before, and "the limit is 10 GB" says nothing of the 8 GB in the sentence before
                fine = any(up or not low and re.search(r"\b(?:limits?|limited|maximum|max|caps?|ceiling)\b", table(c), re.I) and not re.search(rf"{part}|{higher}|{softer}", c.text, re.I) and not _EXTRA.search(c.whole) for c, up, low in zip(there, above, below, strict=True))
            if there and not fine:
                figure = " ".join(clause[m.start(2) :].split()[:2]).rstrip(".,;:")  # with its unit
                out.append(f'no statement says that {figure} is where it {"ends" if m[1] else "starts"}: the page says "{there[0].text.strip()}"')
    return out


def shared_alone(answer: str, statements: list[list[Cell]], question: str) -> list[str]:
    """ "Everyone in the same company shares them" says what a limit counts by. A line about the same people has to count by that: "100 per address", or "they are associated with the address"."""
    out, kinds = [], frozenset().union(*(kinds for *_, kinds in who(f"{question} {answer}")))
    for m in re.finditer(rf"\b(?:all users|every user|everyone|everybody|anyone) {_SOME_OF_THEM}", answer, re.I):
        by = [c for row in statements for c in row if re.search(r"\b(?:per|by|each|every|same|single|shared?|associated with|attributed to)\b", c.text, re.I) and _same_people(c.about, kinds)]
        if not any(stems(m[1]) <= stems(c.text) for c in by):
            out.append(f'no statement counts per {m[1]}, so none says "{m[0]}"')
    return out


def unsaid(answer: str, given: str, statements: list[list[Cell]], question: str) -> list[str]:
    """Clause by clause: does each number stand in a statement about the same plan, in the same unit, under the same conditions?"""
    asker = [kinds for *_, kinds in who(question)]
    out, before, about_others = [], asker or [frozenset()], False
    there = numbers(given) | {"unlimited"}
    for clause in CLAUSE.split(re.sub(r"\b(?:unlike|compared (?:to|with)) [^,.]+,?", "", answer, flags=re.I)):
        clause = re.sub(r"^(?:yes|no)\b(?:[,.:;!] ?| (?=(?:you|it|the|there|they|this|that|we|I)\b)|$)", "", clause, flags=re.I)  # "No charges until March" keeps its "no"
        said = [c for c in claims(clause) if c.value in there]
        if about_others and _TO_YOU.search(clause):
            before = [*before, *asker]
        out += min(([why for c, kinds in zip(said, reading, strict=True) if (why := unproven(c, kinds, statements, clause, answer, question))] for reading in readings(clause, said, before)), key=len)
        for part in re.split(r"[,;] ", clause):
            if (numbers(part) & numbers(question) - there or rates(part) & rates(question) - times(given)) and any(c.unit not in ("", "user") for c in claims(part)) and not WEIGHED.search(part):
                out.append(f'"{part.strip()}" repeats a number or a unit from the question that is in none of the statements')
        named = [kinds for *_, kinds in subjects(clause)] or before
        about_others = not _TO_YOU.search(clause) and (about_others or bool(subjects(clause)) and not _OFFERS.search(clause))
        about = [c.about for row in statements for c in row]
        if not said and all(about) and (absent := sorted(k for *_, kinds in groups(clause) for k in kinds if not any(k in x for x in about))):
            out.append(f'no statement is about {", ".join(absent)}')
        for pattern, needs in NAMES.get().claims:
            if m := next((m for m in pattern.finditer(clause) if not any(start <= m.start() < end for start, end, _ in who(clause))), None):  # the Free plan need not be free of charge
                if m[0].lower() == "only" and _only_they(clause, statements, question):
                    continue
                found = [c for row in statements for c in row if not (m[0].lower() == "free" and _one_kind_is_free(c, clause, f"{answer} {question}")) and re.search(needs or re.escape(m[0]), c.text, re.I) or NOT_PAID.search(clause) and MONEY_TALK.search(m[0]) and re.search(r"\bfree\b", c.text, re.I)]
                if not found or any(named) and not any(c.about & kinds or not c.about and "retired" not in needs for c in found for kinds in named):
                    out.append(f'"{m[0]}" {TOO_MUCH}')
        for turn in (BEGINS, ENDS):
            if turn.search(clause) and dates(clause) and not any(turn.search(c.text) and dated(clause, c.text) for row in statements for c in row):
                out.append(f'no statement says that something starts or ends on the day in "{clause.strip()}"')
                break
        else:
            if day := happened(clause, statements):
                out.append(f'no statement says that this happened on {day}. The page gives that day for something else')
        for one, other in (*TURNED, *(pair[::-1] for pair in TURNED)):
            for m in re.finditer(rf"\b{one} ([a-z]{{4,}})\b", clause, re.I):
                if re.search(rf"\b{other} {m[1]}\b", given, re.I) and not re.search(rf"\b{one} {m[1]}\b", f"{given} {question}", re.I):
                    out.append(f'the statements say "{other} {m[1]}", not "{m[0]}"')
        if re.search(r"\b(?:is|are) (?:\w+ )?(?:available|supported|included|offered)\b", clause, re.I) and all(re.search(r"\bin the future|\bcoming soon|\bis planned|\bnot yet\b", c.whole, re.I) for row in statements for c in row):
            out.append("the statements say that this is still to come")
        if near := turned(clause, statements, f"{answer} {question}"):
            out.append(f'"{clause.strip()}" turns a statement round: the page says "{near}", and only one of the two denies something')
        before = named
    return list(dict.fromkeys(out))


_NOT_PER = re.compile(rf"({RATE.pattern}),? (?:and )?not {RATE.pattern}", re.I)  # "200 per 6 hours, not per hour" gives one period and only says once more that it is no other


def loose(answer: str, lines: list[str], question: str = "", names: Names | None = None) -> list[str]:
    """What the answer says that its own statements do not. Every entry is a reason to refuse it."""
    token = NAMES.set(names or Names())
    try:
        return _as_written(_loose(_NOT_PER.sub(r"\1", answer), lines, question), answer)
    finally:
        NAMES.reset(token)


def _as_written(reasons: list[str], answer: str) -> list[str]:
    """The rules read "no limit applies" as "unlimited applies". Whoever gets a reason, the agent or a person, looks for the words that were written."""
    if any('"' in reason for reason in reasons):
        clauses = [clause.strip() for clause in CLAUSE.split(answer)]
        for clause in (*clauses, *(re.sub(r"^(?:yes|no)[,.] ", "", clause, flags=re.I) for clause in clauses)):  # the rules leave out a yes or a no before it
            if (read := wording(clause).strip()) != clause:
                reasons = [reason.replace(f'"{read}"', f'"{clause}"') for reason in reasons]
    return [re.sub(r"\bwo not\b", "won't", re.sub(r"\bca not\b", "can't", reason)) for reason in reasons]  # in the words of the page too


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
        out.append(f'"never" {TOO_MUCH}')
    if re.search(r"\balways\b", said, re.I) and not re.search(r"\b(?:always|every|each|all|any|never|not?|unlimited)\b", given, re.I):
        out.append(f'"always" {TOO_MUCH}')
    if m := ABOUT_THE_PAGE.search(said):  # "100 appears only in an example" was untrue: another line of the page gave it to people who are not signed in
        out.append(f'"{m[0]}" is a claim about all of the pages, and a few statements cannot bear it out. Leave it out')
    known = {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z][\w-]*", ' '.join(lines))} | {"i", "a", "you", "ip", *CODES.lower().split("|")} | {w.lower().rstrip("s") for w in NAMES.get().brand}
    named = {w for w in re.findall(r"(?<![.!?:] )(?<!^)(?<!\n)\b(?!(?:AU?|CA?|US|S)\$|Rs\b)([A-Z][\w-]*)", spelled_out(answer)) if w.lower().rstrip("s") not in known}
    spoken = frozenset().union(*(kinds for *_, kinds in who(given)))  # "each plan" speaks of Pro without naming it
    if re.search(rf"\b(?:all|every|each|any) {NAMES.get().branded}(?:plan|subscription)s?\b", given, re.I) and len({k for *_, kinds in who(said) for k in kinds}) == 1:  # "every plan" speaks of Free. It says nothing of two plans that are held against each other
        named -= {w for plan in spoken for w in plan.split()}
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
    alone = said
    for clause in CLAUSE.split(said):
        if _two_prices(clause, answer, figures(question), rows):
            alone = alone.replace(clause, "", 1)
    if other := answers_the_other_way(said, wording(question)):
        out.append(f'"{other}" is the wrong word before this sentence: it says the opposite of what follows')
    return out + unsaid(alone, given, rows, wording(question)) + misjudged(said, rows, question) + denies_alone(said, rows, wording(question)) + ends_alone(said, rows, wording(question), answer) + shared_alone(said, rows, wording(question)) + promises_alone(said, rows, wording(question))


def loosely(text: str) -> str:
    """People write MB for MiB."""
    return re.sub(r"\b([KMG])iB\b", r"\1B", text)


def gone_amounts(text: str, lines: list[str], names: Names | None = None) -> list[str]:
    """The amounts of the text that no line gives, for any plan or thing: "2 GB". A reader who sees a few lines cannot know that, and this has read them all."""
    token = NAMES.set(names or Names())
    try:
        return list(dict.fromkeys(f"{claim.value} {claim.unit}" for claim, _ in _lost(text, lines)))
    finally:
        NAMES.reset(token)


def _lost(text: str, lines: list[str]) -> list[tuple[Claim, str]]:
    """The same, each amount with the clause it stands in."""
    amounts = [(claim, clause) for clause in CLAUSE.split(wording(loosely(text))) for claim in claims(clause) if claim.unit and claim.value != "unlimited"]
    rows = _pieces(lines) if amounts else []
    return [(claim, clause) for claim, clause in amounts if not any(gives(claim, clause, c) for c in rows)]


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
        amounts, fitting, named = [], [], frozenset()
        for clause in CLAUSE.split(text):
            named = frozenset().union(*(kinds for *_, kinds in who(clause))) or named  # who names nobody goes on about somebody from before
            for claim in claims(clause):
                amounts.append((claim, clause))
                fitting.append([c for c in here if (not named or not c.about or named & c.about) and not for_another(claim, clause, c, text, wording(question))])
        found = [{gives(claim, clause, cell) for cell in fit} for (claim, clause), fit in zip(amounts, fitting, strict=True)]
        held = [(True in some or False not in some and any(claim.value in numbers(c.text) for c in fit), _theirs(claim, asked)) for (claim, _), some, fit in zip(amounts, found, fitting, strict=True)]
        if not all(there or theirs for there, theirs in held) or held and not any(there for there, _ in held):  # a number of the question needs no line, but one has to stand on the page
            return False
        rows = [cells(line) for line in lines]
        if misjudged(text, rows, question) or any(_denied_outright(c, rows, wording(f"{question} {said}")) for c in _clauses(said)):
            return False
        if any(_apart(clause, [c for c, spoken in amounts if spoken == clause and c.unit and not _theirs(c, asked)], here, lines) for clause in dict.fromkeys(c for _, c in amounts)):
            return False
        if _over_all(text, here):
            return False
        alike = len(stems(nameless(text)) & stems(given))  # an amount with its unit says more than a word
        return all(dated(" ".join(filter(None, day)), given) for day in dates(said)) and alike > (0 if any(claim.unit for claim, _ in amounts) else 1)
    finally:
        NAMES.reset(token)


_ACROSS = re.compile(r"\bacross (?P<how>all|every|your|the)(?: of)?(?: (?:the|your|their|these))? (?P<things>(?:(?!(?:in|of|on|for|from|with|within|under|at|and|or|per|that|which|where|you|we|they|is|are)\b)[\w-]+ ?){1,4})", re.I)


def _over_all(said: str, here: list[Cell]) -> bool:
    """"2 projects per organization" beside "two projects, counted across all organizations": for somebody with three of them it would be six.
    "Across all projects in an organization" and "across your organization" say what holds for one of them, and so does a sentence with "per organization" about the same thing."""
    each = stems(" ".join(m[1] for m in re.finditer(r"\b(?:per|each|every)[ -]((?:\w+ ?){1,3})", RATE.sub(" ", said), re.I)))
    for cell in here if each else ():
        for m in _ACROSS.finditer(cell.text):
            words = m["things"].split()
            thing = next((w for w in reversed(words) if w.lower().endswith("s")), words[-1] if m["how"].lower() in ("all", "every") else "")
            if not (one := stems(thing) & each):
                continue
            about = stems(nameless(said)) - one
            if about & stems(cell.whole) and not any(about & stems(c.text) and one & stems(" ".join(w for some in shares(c.text) for w in some)) for c in here):
                return True
    return False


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


def weighs(old: str, old_lines: list[str], new: str, new_lines: list[str], every: list[str], question: str = "", names: Names | None = None, before: list[str] = ()) -> str:
    """What a change may cost the person. "money": no page gives a price of the old answer any more, or the new answer gives one that the old did not. "lowered": a figure went down, or something has a limit that had none.
    new: empty if the old answer is only taken back. every: all lines of today."""
    token = NAMES.set(names or Names())
    try:
        prices = lambda text: [(claim, clause) for clause in CLAUSE.split(wording(loosely(text))) for claim in claims(clause) if claim.unit in CODES.split("|")]  # noqa: E731
        given = lambda some, lines: all(any(gives(claim, clause, c) for c in lines) for claim, clause in some)  # noqa: E731
        had, has = prices(old), prices(new)
        if had and not given(had, _pieces(every)) or has and (had or MONEY_TALK.search(nameless(wording(old)))) and not given(has, _pieces([old])):
            return "money"
        found = pairs(old, old_lines, new, new_lines, question, before) or _only_one(old, old_lines, new, new_lines, question)
        return "lowered" if any(_less(was, now) for was, now in found) else ""
    finally:
        NAMES.reset(token)


def _only_one(old: str, old_lines: list[str], new: str, new_lines: list[str], question: str) -> list[tuple[Amount, Amount]]:
    """One figure of a kind in the old answer and one in the new, for the same people. pairs() wants more, because a letter says what it found. This only settles how long somebody is told."""
    then, today, rows = _stands(old, old_lines, question), _stands(new, new_lines, question), _pieces(new_lines)
    alone = lambda some, x: sum(_kind_of(y.claim) == _kind_of(x.claim) for y in some) == 1  # noqa: E731
    return [(was, now) for was in then for now in today if _kind_of(was.claim) == _kind_of(now.claim) and _same_people(was.whose, now.whose) and alone(then, was) and alone(today, now)
            and not any(gives(was.claim, was.clause, c) for c in rows)]  # fmt: skip


def _less(was: Amount, now: Amount) -> bool:
    if now.claim.value == "unlimited":
        return False
    if was.claim.value == "unlimited" or not float(now.claim.value.strip("%")):
        return True
    one, other = _size(was), _size(now)
    return bool(one and other and one[1] == other[1] and other[0] < one[0] * 0.999)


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


# Words before a thing that do not say which kind of it is meant. "An extra seat" is one more of the same, and "you buy seats" speaks of any.
ANY_KIND = _FILLER | PRICE_TALK - {"user"} | NO_SUBJECT | stems("free paid plan extra additional further another second third next new single individual separate whole entire normal regular ordinary standard average total overall base "
                                                               "overage excess surplus more buy buys buying add adding get getting have having remove removing pay paying create creating rent order choose offer sell assign unused empty own certain active signed logged authenticated with but")  # fmt: skip
SAME_KIND = [stems(words) for words in ("big large bigger larger", "parallel concurrent simultaneous", "outbound outgoing egress", "inbound incoming ingress", "phone telephone", "email mail", "yearly annual")]
_COSTS = re.compile(r"(?:(?:\b(?:costs?|is|are|was|were|will be|starts?|priced|sold|billed|charged|at|for|from|only|just|about|now)\b|[:=(])\s*)+$", re.I)
_LEFT_BY_A_PLAN = re.compile(r"\b(?:on|in|with) +(?=\W*(?:costs?|is|are|at)\b)", re.I)  # "a full seat on Pro costs", without the name of the plan
_PRICE_FOR = re.compile(rf"(?: ?(?:{CODES}))?\W*(?:for|per|each|every)\b(?: (?:an?|the|one|each|every))*", re.I)


_LETTER = re.compile(r"\b[Cc]lass ([A-Z]|\d+)\b")  # "Class A operations" are other ones than "Class B operations"


def _kind_of_what(words: list[str]) -> dict[str, dict[str, str]]:
    """Which kind of a thing these words name, if they end with it: {"seat": {"collab": "Collab seat"}} for "a Collab seat". Minutes can be sold too: "build minutes", but not "100 minutes"."""
    thing, found = stems(words[-1]) - ANY_KIND if words else set(), {}
    if len(words) > 1 and words[-1].lower() in ("minutes", "hours") and not re.search(r"\d", words[-2]):
        thing = stems(words[-1])
    for word in reversed(words[-3:-1]):
        if not (kind := stems(word) - ANY_KIND):
            break
        found |= dict.fromkeys(kind, f"{word} {words[-1]}")
    return {min(thing): found} if thing and found else {}


def _phrases(text: str) -> list[list[str]]:
    return [part.split() for part in re.split(r"[^\w\s-]+", text)]


def _priced(claim: Claim, cell: Cell) -> dict[str, dict[str, str]]:
    """Which kind of which thing the cell gives this price for: "a Collab seat costs $3", "Collab seat: $3", "$3 for a Collab seat", or a row with "Seat: Collab"."""
    text, out = nameless(RATE.sub(" ", cell.text)), {}
    for m in (m for m in VALUE.finditer(text) if m[0] == claim.value):
        behind = text[after.end() :] if (after := _PRICE_FOR.match(text, m.end())) else ""
        for words in (_phrases(_COSTS.sub("", _LEFT_BY_A_PLAN.sub("", text[: m.start()])))[-1], *(_phrases(behind)[0][:n] for n in (2, 3))):
            out |= _kind_of_what(words)
    for m in re.finditer(r"(?:^|[.;:/] )([A-Za-z]{3,})(?: (?:type|kind|size|class|name))?: ([A-Za-z][\w -]*)(?=[.;]|$)", nameless(cell.whole) if cell.column else ""):
        out |= _kind_of_what([*m[2].split()[:2], m[1]])
    return out


def _for_another_kind(claim: Claim, said: list[str], cell: Cell) -> tuple[str, str] | None:
    """What has this price, and what the answer speaks of, if they are two kinds of one thing: a Collab seat and a full seat. Only if each has a word that the other text lacks.
    said: the sentence, the answer and last the question, which counts where the answer only says "it"."""
    there, here = (_LETTER.findall(text) for text in (cell.whole, said[0]))
    if there and here and not set(there) & set(here):
        return f"Class {there[0]}", f"Class {here[0]}"
    for thing, theirs in _priced(claim, cell).items():
        for i, text in enumerate(said):
            ours = next((found[thing] for words in _phrases(nameless(VALUE.sub(" | ", RATE.sub(" | ", text)))) for n in range(len(words)) if thing in (found := _kind_of_what(words[: n + 1]))), None)
            if ours is None:
                continue
            same = lambda kind, there: any(kind.startswith(x) or x.startswith(kind) or any({kind, x} <= alike for alike in SAME_KIND) for x in there)  # noqa: E731
            mine, others = [ours[x] for x in ours if not same(x, stems(cell.whole))], [theirs[x] for x in theirs if not same(x, stems(" ".join(said if i == len(said) - 1 else said[:-1])))]
            if mine and others:
                return others[0], mine[0]
            break
    return None


def _one_kind_is_free(cell: Cell, clause: str, everything: str) -> bool:
    """Is only one kind of the thing free, and does nobody name that kind? "Container image storage is free" does not bear out "storage is free" for somebody who asked about packages."""
    for m in re.finditer(r"(?:^|: |[.;] )([^.;:]+?) (?:is|are|stays?|remains?) (?:\w+ )?free\b", cell.text, re.I):
        if any(x[1] not in numbers(everything) for x in re.finditer(rf"\b(?:up to|below|under|first) ({A_SIZE})", m[1], re.I)):
            return True  # "exports up to 5 GB are free"
        for part in re.split(r",? (?:and|or|for|of|in|on) |, ", nameless(m[1])):
            for thing, kinds in _kind_of_what(part.split()).items():
                if thing in stems(clause) and not any(x.startswith(kind) or kind.startswith(x) for kind in kinds for x in stems(everything)):
                    return True
    return False


GENERIC = stems("limit limits pricing price usage plan plans billing cost account subscription overview rate quota feature detail general about fair use service table compare")
_ANY_HEADING = stems("about primary access request requests api users user use using signed unauthenticated authenticated per minute hour day")
A_PLACE = GENERIC | stems("get getting start started introduction summary note notes question questions faq frequently asked more here know need what how much many")  # a heading of these words says where a line stands, and not what it is about


def _bare(cell: Cell) -> Cell:
    """ "Overview: Pro allows 90 pulls" is about pulls, and not about an overview."""
    heading, colon, rest = cell.text.partition(": ")
    return replace(cell, text=rest) if colon and VALUE.search(rest) and not VALUE.search(heading) and not who(heading) and not stems(heading) - A_PLACE else cell


def _topic(cell: Cell, unit: str = "") -> set[str]:
    """What it is about, without the words that any limit has and without the name of the service: "100 Docker Hub pulls an hour" and "Pull rate limit per 6 hours" are both about pulls.
    What the service counts has one name, so "100 image pulls" are pulls. A price needs no word that says it is one."""
    words = (_subject(cell) | stems(nameless(cell.label))) - NO_TOPIC - SMALL_WORDS - stems(" ".join(NAMES.get().brand))
    whole = lambda w, pattern: any(re.fullmatch(pattern, w + end, re.I) for end in ("", "e", "s", "es"))  # a stem has lost its ending  # noqa: E731
    named = lambda w: next((name for name, pattern in NAMES.get().counted if whole(w, pattern)), w)  # noqa: E731
    return {x for w in words if not (unit in MONEY.values() and whole(w, MONEY_TALK.pattern)) for x in stems(named(w)) or {w}}


def _one_topic(x: Amount, c: Cell) -> bool:
    """Are both about the same thing? A price or a number of users may stand beside the plan with no other word, and then the plan has to be the same."""
    mine, theirs = _topic(_bare(x.cell), x.claim.unit), _topic(_bare(c), x.claim.unit)
    if re.search(r"\brate\b", c.text) and not re.search(r"\d", c.text) and not re.search(r"\brate\b", x.cell.text):
        return False  # "no pull rate limit" says how fast, and not how many in a month
    letter = lambda cell: set(_LETTER.findall(cell.whole))  # noqa: E731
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


def _names_another_matter(one: Cell, other: Cell) -> bool:
    """Does the heading of the one line name something that the other line does not speak of? "Workers KV" and "Durable Objects" do, and "Limits", "Overview" and "Pricing" are three places for one figure."""
    said = lambda text: {w for name in re.findall(r"[A-Z]{2,}\b|\w*\d\w*", text) for w in [name.lower()]} | stems(nameless(text))  # KV, D1, Tier 2  # noqa: E731
    return bool(said(one.whole.rpartition(": ")[0] and one.whole.split(": ")[0]) - said(other.whole) - A_PLACE)


def _two_things(x: Amount, piece: Cell) -> bool:
    """Within one page two figures with two periods are two limits, and so are two under the headings of two matters, and two that stand beside other figures:
    "$42 a year for $5 of usage" and "$420 a year for $50 of usage"."""
    beside = _figures(x.cell) - {x.claim.value}
    return rates(x.cell.whole) != rates(piece.whole) or _names_another_matter(x.cell, piece) or _names_another_matter(piece, x.cell) or bool(beside) and len(_figures(piece)) > 1 and not beside <= _figures(piece)


def _disagrees(x: Amount, piece: Cell, named: set[str]) -> bool:
    """Does the piece give another figure than this amount for the same thing and the same people? named: every figure of the answer."""
    if not (x.whose & piece.about or not x.whose and not piece.about):
        return False
    mine = next((half for half in _halves(x.cell) if x.claim.value in _figures(half)), x.cell)
    another_offer = lambda c: x.claim.unit in MONEY.values() and rates(mine.text) and rates(c.text) and not rates(mine.text) & rates(c.text)  # "$29 per month" and "$290 per year": who pays for a year pays less  # noqa: E731
    marks = lambda c: {word for _, word in _marked(c.text)[1]}  # noqa: E731
    another_offer_too = lambda c: any(_other_case(word) in marks(c) for word in marks(mine))  # "$11 billed monthly" and "$9 billed annually"  # noqa: E731
    return any(gives(x.claim, x.clause, c) is False and not another_offer(c) and not another_offer_too(c) and _one_topic(replace(x, cell=mine), c) and not named & (set(VALUE.findall(c.text)) - set(VALUE.findall(mine.text))) for c in _halves(piece))


def _of_another_product(x: Amount, said: str, home: str, line: str, page: str) -> bool:
    """Does the answer say what its own page is about, while the other line and its page speak of something else? "10 GB of storage for large files" and "500 MB of storage for builds" are two things."""
    own = stems(nameless(home)) - GENERIC - _topic(x.cell, x.claim.unit)
    return bool(own & stems(said) - stems(f"{page} {line}"))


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
            another = lambda x, i=i, line=line: _of_another_product(x, f"{answer} {question}", home.get(x.cell.whole, ""), line, pages[i]) if elsewhere(x) else False  # noqa: E731, B023
            if any(_disagrees(x, c, named) and not _another_row(x.cell, c, elsewhere(x)) and not another(x) and (elsewhere(x) or not _two_things(x, c)) for c in _pieces([line]) for x in mine):
                out.append(i)
        return out
    finally:
        NAMES.reset(token)


ASKS = {"bytes": re.compile(r"\bhow (?:big|large)\b|\bsize\b|\bhow much (?:\w+ ){0,3}(?:storage|space|memory|data|disk)\b", re.I), "time": re.compile(r"\bhow long\b|\btime ?out\b|\bduration\b", re.I)}


# A sentence that settles a matter without a figure: "refunds are not possible", "it is free now", "extra pulls are blocked".
SETTLES = re.compile(r"\b(?:no|not|never|none|nobody|nothing|cannot|without|discontinued|retired|cancell?ed|ended|removed|deleted|blocked|refused|rejected|disabled|unavailable|immediately|at once|as (?:many|much)|only (?:for|on|available|with|in|to)|available only|only(?=[.,;]|$)|(?:billed|charged|priced) (?:by|for)|(?:is|are|be) (?:\w+ )?(?:free|sold|optional)|free of charge|add-?ons?|separately|on (?:request|demand)|(?:extra|additional) (?:cost|charge|fee)|(?:kept|stored|stays?|remains?) until|as long as|forever|indefinitely)\b", re.I)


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


NO_THING = NO_SUBJECT | stems("there that this which they maximum size total number value setting limit cap quota allowance amount")


def _thing(claim: Claim, clause: str) -> str:
    """What an amount is an amount of, as one word: storage for "50 GB of private repository storage" and for "storage is capped at 50 GB", pulls for "25,000 pulls per month". Nothing if the words do not say."""
    behind = re.split(r"\b(?:per|a|an|each|every|for|with|when|if|and|or|but|that|which|while|on|in|at|to|from|until|starting)\b|[.:/]", RATE.sub(" per ", claim.around[0]).strip().removeprefix("of "), maxsplit=1)[0]
    before = re.match(r".*\b(?=(?:is|are|was|were)\b)", clause[: claim.at], re.I)  # "storage is capped, at up to 5 GB"
    for words in (behind, before[0] if before else ""):
        if named := [x for word in re.findall(r"[a-z][a-z-]+", nameless(words).lower()) for x in stems(word) if x not in NO_THING]:
            return named[-1]
    return ""


SAME_THING = [stems("bandwidth traffic transfer egress"), stems("storage disk space")]  # two words that pages use for one thing
CREDITS = stems("credit token unit point")  # what a service counts in place of minutes, or of anything else


def _in_place_of(claim: Claim, clause: str, lost: tuple[Claim, str]) -> bool:
    """Is this figure one for the same thing? Fewer minutes are, and so is unlimited traffic in place of 1 TB of bandwidth. "Unlimited private repositories" says nothing about 50 GB of storage."""
    thing = _thing(*lost)
    return _kind_of(claim) == _kind_of(lost[0]) or not thing or any(stems(clause) & same for same in ({thing}, *(x for x in SAME_THING if thing in x)))


def _may_replace(claim: Claim, clause: str, lost: tuple[Claim, str]) -> bool:
    """The same, where a wrong yes does less harm than a wrong no: "10,000 emails" and "unlimited sends" may be one thing, and nobody can read that off the words. The letter then says that the old figure is gone.
    No number of other things takes the place of a size or a length of time, except credits."""
    return _in_place_of(claim, clause, lost) or _kind_of(lost[0]) not in ("size", "time") or bool(stems(clause) & CREDITS)


def without_another(old: str, new: str, every: list[str], names: Names | None = None, gone: list[str] | None = None) -> list[str]:
    """The figures of the old answer that are gone and for which the new one gives none in their place: "5 GB". Whoever had one of these has to be told besides that the page dropped it.
    gone: the lines that the page has no more. With them, a figure that none of them gave is left out: the bot had it from elsewhere, and nobody can say that the page gave it once."""
    token = NAMES.set(names or Names())
    try:
        today = [(claim, clause) for clause in CLAUSE.split(wording(loosely(new))) for claim in claims(clause) if claim.unit or claim.noun or claim.value == "unlimited"]
        then = None if gone is None else _pieces(gone)
        return list(dict.fromkeys(in_words(x[0]) for x in _lost(old, every) if not any(_in_place_of(claim, clause, x) for claim, clause in today) and (then is None or any(gives(*x, c) for c in then))))
    finally:
        NAMES.reset(token)


def outdated(old: str, every: list[str], gone: list[str], question: str = "", names: Names | None = None) -> list[int]:
    """Which sentences of an old answer the pages of today do not bear out any more. One that names no plan goes on about the plan before it.
    every, gone: the lines of today, and those that the page has no more. If a line that is gone is nearer to a sentence than any line of today, the sentence went with it: "5 GB" may stand there for another thing now.
    A sentence that holds nothing to compare and leans on an outdated one is outdated as well: "Anything above that is charged." """
    token = NAMES.set(names or Names())
    try:
        out, named = [], frozenset().union(*(kinds for *_, kinds in who(wording(question))))
        about = [(line, frozenset().union(*(kinds for *_, kinds in who(wording(line))))) for line in every]
        same = {" ".join(x.split()).lower() for line in every for x in (line, *re.split(r"(?<=[.!?;:]) ", line))}
        for i, x in enumerate(re.split(r"(?<=[.!?]) ", old)):
            named = frozenset().union(*(kinds for *_, kinds in who(wording(x)))) or named
            figures, words = numbers(DATE.sub(" ", x)) | set(dates(x)), stems(nameless(wording(x)))
            mine = [line for line, kinds in about if not kinds or not named or kinds & named]
            near = lambda lines, figures=figures, words=words: max((len(words & stems(nameless(wording(line)))) for line in lines if not figures or figures & (numbers(DATE.sub(" ", line)) | set(dates(line)))), default=0)  # noqa: E731
            leans = i - 1 in out and re.match(r"(?:This|That|These|Those|It|They)\b|(?:\w+ ){0,3}(?:above|over|beyond|after|below|within) (?:that|this|it)\b", x)
            if " ".join(x.split()).lower() in same and (who(wording(x)) or not named):
                continue  # word for word. "It includes 5 seats." may stand there for another plan
            if near(gone) > near(mine) or (not bears(x, mine, question, names) if figures or "unlimited" in wording(x) else leans):
                out.append(i)
        return out
    finally:
        NAMES.reset(token)


# A line that says how a thing is handled, and not only where to look it up: "storage is subject to fair use"
A_RULE = re.compile(r"\b(?:subject to|fair use|throttl\w*|charge[ds]?|bill(?:ed|ing)|restrict\w*|limit(?:s|ed)?|unlimited|exceed\w*|excess\w*|includ\w*|allow\w*|require\w*|sold|optional|add-?ons?|delet\w*|kept|paid|free|pay)\b", re.I)


def on_the_matter(old: str, every: list[str], names: Names | None = None) -> list[tuple[int, str]]:
    """Which lines hold a rule about the thing for which the old answer gave a figure that is gone, for the same people or for everybody, and the sentence that holds it. The closest one comes first.
    None with a figure of the same kind: the letter says above it that I found no other one, and "10 GB for each file" would look like one."""
    token = NAMES.set(names or Names())
    try:
        lost, mine = _lost(old, every), frozenset().union(*(kinds for *_, kinds in who(wording(old))))
        things, kinds_lost = {x for one in lost if (x := _thing(*one))}, {_kind_of(claim) for claim, _ in lost}
        found, words = [], stems(nameless(VALUE.sub(" ", RATE.sub(" ", wording(old)))))
        for i, line in enumerate(every):
            theirs = frozenset().union(*(kinds for *_, kinds in who(wording(line))))
            says = [x for x in re.split(r"(?<=[.!?;]) (?=[A-Z])", line) if things & stems(wording(x)) and A_RULE.search(x) and not any(claim.value != "unlimited" and _kind_of(claim) in kinds_lost for claim in claims(wording(loosely(x))))]
            if says and not EXAMPLE.search(line) and (not theirs or not mine or mine & theirs):
                near = lambda x: len(words & stems(nameless(wording(x))))  # noqa: E731
                found.append((-near(best := max(says, key=near)), len(best), i, best))
        return [(i, best) for *_, i, best in sorted(found)]
    finally:
        NAMES.reset(token)


def nothing_instead(old: str, new: str, every: list[str], question: str = "", names: Names | None = None, before: list[str] = ()) -> bool:
    """Is a figure of the old answer on no page any more, and does the new answer bring neither a figure nor a rule in its place? Then there is nothing to correct it with, and it is taken back.
    A figure that the old answer gave as well is no new one: "1 private repository" is no answer to somebody who asked how big it may get. Nor is one for another thing. before: all lines of the page then."""
    token = NAMES.set(names or Names())
    try:
        if not (lost := _lost(old, every)) or set(dates(new)) - set(dates(old)):
            return False
        had, today, asked = _pieces([old]), [(claim, clause) for clause in CLAUSE.split(wording(loosely(new))) for claim in claims(clause) if claim.unit or claim.noun or claim.value == "unlimited"], _asked(question)
        # "The old 200-minute figure is not present" brings no figure
        today = [(claim, clause) for claim, clause in today if not (re.search(r"\b(?:old|earlier|previous|former)\b|\b(?:gone|not (?:present|there))\b", clause, re.I) and any(gives(claim, clause, c) for c in had))]
        news = [x for x in today if not _theirs(x[0], asked) and not (any(gives(*x, c) for c in had) or x[0].value == "unlimited" and "unlimited" in wording(old))]
        if any(_may_replace(*x, gone) for x in news for gone in lost):
            return False
        still = [x for x in today if x not in news]  # "unlimited private repositories" is new, and gives no size for the 50 GB
        kinds = {"bytes" if claim.unit in KILOBYTES else "time" if claim.unit in SECONDS else claim.unit for claim, _ in lost}
        asks_for_it = any(kind in kinds and words.search(question) for kind, words in ASKS.items())
        return (not still or asks_for_it) and not _rule_instead(old, new, before)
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


_CAN_CHANGE = re.compile(r"\b(?:can|may|could) (?:\w+ )??(?:be )?(?:chang|configur|adjust|set|extend|rais)\w*", re.I)
_FIXED = re.compile(r"\b(?:not|never|cannot(?: be)?) (?:be )?(?:configur|chang|adjust|extend)\w*", re.I)


# "You can pause or delay a plan", "a plan can't be paused": who may, whether it is denied, what may be done, and to what
_NOT_A_VERB = r"(?:you|your|we|it|its|they|them|he|she|the|an?|this|that|these|those|any|all|each|every|one|to|in|on|at|of|for|from|with|by|be|if|when|then|only|not|no)"
_ONE_VERB = rf"(?!{_NOT_A_VERB}\b)[a-z][a-z-]+"
_MAY = re.compile(rf"(?:\b(?:(?P<can>can|could|may|might|must(?= not\b))|ca(?= not\b)|(?:is|are|be|am|was|were) (?P<un>not |never |un|im)?(?:able|allowed|permitted|possible|free) to|(?:lets?|allows?) you(?: to)?)|(?P<cannot>\bcannot))"
                  rf"(?P<between>(?: (?:not|never|no longer|also|still|always|even|simply|just|only|then|now|easily|currently|usually|yet|both|either))*) (?P<be>be |get )?(?P<verbs>{_ONE_VERB}(?:(?:,? (?:and|or|nor)|,|/) ?{_ONE_VERB})*)", re.I)  # fmt: skip
_THING_ENDS = re.compile(r"\b(?:to|for|from|in|into|on|onto|at|of|with|within|by|before|after|until|if|when|while|during|and|or|but|than|as|that|which|who|once|unless|without|again|whenever|wherever|anytime|yourself|yourselves|through|via|between|per|because|so|is|are|instead|rather|then)\b", re.I)
_ON_A_CONDITION = re.compile(r"\b(?:if|when|while|once|unless|until|before|after|during|within|without|except|only|yet|more|less|than|longer than|directly|automatically|same|both|again)\b", re.I)
_ALL_BUT_THESE = re.compile(r"\b(?:that|which|who|whose|with|where|if|when|unless)\b[^,.;:]*?\b(?:not|no|never|none|cannot)\b(?! (?:extra |additional )?(?:costs?|charges?|fees?|reason|problem)\b)|\bwithout\b", re.I)
_PIECE = re.compile(r"[.;:!?] |[.;:!?]$|,? but |, (?:and|so|or) (?=(?:you|we|they|it|the|an?|your)\b)", re.I)


class Permission(NamedTuple):
    verb: str
    thing: str  # the last word of what it may be done to, "" if it says "it" or names nothing
    more: set[str]  # what else the sentence says of it: "to another region"
    denied: bool
    but_not: bool  # "a seat that is not in use" is another one than "a seat that is in use"
    text: str


def _thing_of(text: str) -> str:
    words = re.findall(r"[a-z][a-z-]*", _THING_ENDS.split(text)[0].split(",")[0], re.I)
    return "" if not words or words[0].lower() in ("it", "them", "this", "these", "those", "one", "that") else next(iter({re.sub("subscription|membership", "plan", x) for x in stems(words[-1])}), "")


def _permissions(text: str) -> list[Permission]:
    """What a text says that somebody can do or can't do. "You can cancel, but you can't pause or delay a plan" holds three."""
    for pattern, _ in NAMES.get().who:
        text = pattern.sub("plan", text)
    out = []
    for piece in _PIECE.split(text):
        for m in _MAY.finditer(piece):
            subject, behind = re.split(r", | (?:and|or) ", piece[: m.start()])[-1], piece[m.end() :]
            thing = _thing_of(subject if m["be"] else behind)
            more = _denied(f"{subject} {behind}") - {thing} - stems("anybody anyone everybody everyone nobody customer user")
            denied = bool(m["cannot"] or m["un"] or NEGATES.search(m["between"]))
            out += [Permission(verb, thing, more - {verb}, denied, bool(_ALL_BUT_THESE.search(behind)), piece) for word in re.findall(r"[a-z-]+", m["verbs"], re.I) if word not in ("and", "or", "nor") for verb in (re.sub(r"(?<=[a-z]{4})([lrt])\1$", r"\1", x) for x in _denied(word))]  # cancelled, transferred
    return out


def _forbidden(clause: str, statements: list[list[Cell]], around: str) -> str:
    """The sentence that says you can't do what the clause says you can: "you can pause a plan" beside "you can cancel, but you can't pause a plan". The rest of that sentence says "you can", so the "not" went unseen.
    A line that forbids it on a condition, or for more than the clause names, forbids something else. around: the question and the whole answer, for a clause that only says "it"."""
    kinds = frozenset().union(*(k for *_, k in who(clause)))
    there = [c for row in statements for c in row if _same_people(c.about, kinds)]
    allowed = [x for x in _permissions(clause) if not x.denied and not NEGATES.search(clause[: clause.lower().find(x.verb)])]
    for mine in allowed:
        for theirs in (x for c in there for x in _permissions(c.text) if x.denied and x.verb == mine.verb and x.thing):
            same = theirs.thing == mine.thing or not mine.thing and theirs.thing in {re.sub("subscription|membership", "plan", x) for x in stems(around)}
            if not same or theirs.but_not != mine.but_not or _ON_A_CONDITION.search(theirs.text) or VALUE.search(theirs.text) or not theirs.more <= mine.more | (set() if mine.more else _denied(around)):
                continue
            if not any(word.startswith(mine.verb) and not NEGATES.search(piece) for c in there for piece in _PIECE.split(c.text) for word in _denied(piece)):
                return theirs.text.strip()
    return ""


def _denied_outright(clause: str, statements: list[list[Cell]], around: str = "") -> str:
    """The sentence that denies, without any condition, all that the clause says: "Renewals are not refunded" beside "renewals are refunded within 14 days". The number of days made the clause look proven."""
    if forbidden := _forbidden(clause, statements, around):
        return forbidden
    if NEGATES.search(clause):
        return ""
    words, kinds = _denied(clause), frozenset().union(*(k for *_, k in who(clause)))
    there = [(c, _denied(c.text)) for row in statements for c in row if _same_people(c.about, kinds)]
    for c, denied in there:
        if _CAN_CHANGE.search(clause) and _FIXED.search(c.text) and not any(_CAN_CHANGE.search(x.text) for x, _ in there):
            return c.text.strip()
        verb = re.search(rf"{NEGATES.pattern}(?: (?:be|been|have|to|yet|currently|longer|an?|the|any))* ([a-z]{{3,}})", c.text, re.I)
        if len(denied) < 2 or not denied <= words or not verb or not stems(verb[1]) <= stems(clause) or VALUE.search(c.text) or c.column or re.search(r"\b(?:if|when|unless|until|before|after|within|except|only|yet|but)\b", c.text, re.I):
            continue
        if not any(denied <= others and not NEGATES.search(x.text) for x, others in there):
            return c.text.strip()
    return ""


def promises_alone(answer: str, statements: list[list[Cell]], question: str = "") -> list[str]:
    """What the answer promises about money or data although its own statements only deny it: "you can get a refund" beside "payments are not refundable".
    A clause with a number or a condition may speak of the time or the case that the denial leaves open, and is compared elsewhere."""
    out, there = [], [ALREADY_GONE.sub(" ", c.text) for row in statements for c in row]
    for clause in _clauses(answer):
        if denial := _denied_outright(clause, statements, f"{question} {answer}"):
            out.append(f'"{clause.strip()}" says what a statement denies: "{denial}"')
            continue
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
