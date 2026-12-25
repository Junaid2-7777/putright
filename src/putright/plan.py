"""What the page agent sets out to settle, before it writes.

It names one to four points in the same turn as its first lookups. With a draft it says of each point which cited statement settles it, or what the pages leave open.
This file holds the plan and compares the two, without a model. A draft goes back once if it leaves out a point, if a line named for a point holds no number or no day although the point asks for one,
or if a point is called open while the agent has not seen the lines closest to it. After that the plan stops nothing: such a point is shown as open, with what is wrong about it.
The agent may change its plan while it reads. The points of before are kept, with its reason."""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from textwrap import shorten
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, SkipValidation, ValidationError, field_validator

from .fact_gate import DATE, RATE, SPELLED, TIMES

MOST, LONGEST, CHANGES = 4, 120, 3  # points in a plan, letters in a point, and how often one run may change them
SAYS_NOTHING = re.compile(r"\W*(?:n/?a|no|none|nothing|null|not applicable|settled|open|unknown)?\W*", re.I)


def _held(given: object) -> object:
    """Some models write a list as a text that holds one."""
    if isinstance(given, str) and given.lstrip()[:1] in ("[", "{"):
        try:
            return json.loads(given)
        except ValueError:
            return given
    return given


def _texts(given: object) -> list[str]:
    """The points, however they were sent."""
    given = _held(given)
    if isinstance(given, dict):
        given = [y for x in given.values() for y in (x if isinstance(x, list) else [x])]
    given = re.split(r"\n+|(?<=\?)\s+", given) if isinstance(given, str) else given
    return [x if isinstance(x, str) else str(x.get("point") or x.get("question") or "") if isinstance(x, dict) else "" for x in given] if isinstance(given, list) else []


Anything = Annotated[object, SkipValidation]
# What a provider is told about the tool. What comes back is read and not refused: a draft that came in the same turn would be lost with it.
SHAPE = {"type": "object", "additionalProperties": False, "required": ["points"], "properties": {
    "points": {"type": "array", "items": {"type": "string"}, "description": f"One to {MOST} short questions"},
    "why": {"type": "string", "description": "Only to change the plan: what you read that changes it"}}}  # fmt: skip


def sent(given: dict) -> tuple[list[str], str]:
    """The points and the reason in a call, under these names or others."""
    why = next((x for x in (given.get("why"), given.get("reason")) if isinstance(x, str)), "")
    return next((found for x in (given.get("points"), *(v for k, v in given.items() if k not in ("points", "why", "reason"))) if any(found := _texts(x))), []), why


class Settled(BaseModel):
    point: int = Field(description="Its number in the plan, from 1")
    by: list[int] = Field(default_factory=list, description="The numbers from `because` that settle it")
    open: str = Field(default="", description="Only if no statement settles it: what the pages leave open")

    @field_validator("by", mode="before")
    @classmethod
    def as_a_list(cls, given: object) -> object:
        return [] if given is None else given if isinstance(given, list) else [given]

    @field_validator("open", mode="before")
    @classmethod
    def in_words(cls, given: object) -> object:
        """"None" beside a statement that settles the point leaves nothing open."""
        return "" if given is None or isinstance(given, str) and SAYS_NOTHING.fullmatch(given) else given


def _readable(given: object) -> list[Settled]:
    """What can be read of it. The rest counts as not said, because a slip in the plan is no reason to lose an answer."""
    given, out = _held(given), []
    for x in given if isinstance(given, list) else [given]:
        try:
            out.append(Settled.model_validate(x))
        except ValidationError:
            continue
    return out


Accounts = Annotated[list[Settled], BeforeValidator(_readable)]


def _clean(points: list[str]) -> list[str]:
    """Short points, each once and without the number the agent gave it. What holds no word is no point. They hold no semicolon and no double quotation mark:
    the pages part the reasons of a refusal at the one, and strike the words between the others out of the draft."""
    out: dict[str, str] = {}
    for x in points:
        text = shorten(re.sub(r"^\s*(?:[-*]|\d+[.):])\s+", "", x).translate(str.maketrans(';"“”', ",'''")), LONGEST, placeholder=" …")
        if re.search(r"[^\W\d_]{2}", text):
            out.setdefault(text.lower().rstrip(".?! "), text)
    return [*out.values()]


A_NUMBER = re.compile(rf"\d|\b(?:{SPELLED}|unlimited|limitless|no|none|nothing|without|free|included|half|once|twice|double|single|as (?:many|much)|any (?:number|amount)|an? (?:{TIMES}))\b", re.I)
A_DAY = re.compile(rf"{DATE.pattern}|\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}|\d{{4}}-\d\d|\b(?:today|tomorrow|now|already|immediately|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:day|week|month|year)s?)\b", re.I)


def lacking(point: str, lines: list[str]) -> str:
    """What the point asks for and none of its lines holds, or nothing. A line without a day settles no "from which day". Whether it is the right day is for the second model."""
    text = "\n".join(lines)
    if re.search(r"\bhow (?:many|much)\b", point, re.I) and not A_NUMBER.search(text):
        return "a number"
    asks_for_a_day = re.search(r"\b(?:what|which) (?:day|date)\b|\b(?:since|until) when\b", point, re.I)
    return "a day" if asks_for_a_day and not A_DAY.search(RATE.sub(" ", text)) else ""  # "40 per day" names no day


def shares(line: str, point: str) -> bool:
    """Does this line hold half of the words of the point, or more? One word of many, such as "pull", stands in most lines of a page about pulls."""
    words = _stems(point)
    return bool(words) and 2 * len(words & _stems(line)) >= len(words)


def speaks_of(line: str, point: str) -> bool:
    """Does this line hold all the words of the point that count, with the names in it?"""
    words, names = _stems(point), re.findall(r"(?<=\s)[A-Z][\w-]*", point)
    return bool(words) and words <= _stems(line) and all(re.search(rf"(?<![\w-]){re.escape(x)}(?![\w-])", line, re.I) for x in names)


@dataclass
class Became:
    """What a draft says of a point. Neither lines nor "open" means that it says nothing."""
    by: list[int] = field(default_factory=list)  # the statements it cites for it
    open: str = ""  # what the pages leave open
    but: str = ""  # what plain code has against that


@dataclass
class Plan:
    points: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)  # [{"points": those before the change, "why": the reason the agent gave}]
    left: int = CHANGES  # how often it may still change
    became: dict[int, Became] = field(default_factory=dict)  # by the number of the point, for the last draft
    sent_back: bool = False  # a draft went back over it

    @classmethod
    def of(cls, kept: dict) -> Plan:
        """The plan of an earlier try, as kept() wrote it down."""
        return cls([x["point"] for x in kept.get("points") or []], list(kept.get("changes") or []))

    def take(self, points: list[str], why: str = "") -> str:
        """Hold these points from now on. What happened, for the log, or nothing if the plan stays as it is."""
        points, before = _clean(points)[:MOST], self.points
        if not points or points == before or before and not self.left:
            return ""
        self.points, self.became = points, {}
        if not before:
            return self.words()
        why = re.sub(r"^because\s+", "", shorten(why, 160, placeholder=" …"), flags=re.I).rstrip(". ")
        why = why[:1].lower() + why[1:] if why[1:2].islower() else why
        self.changes, self.left = [*self.changes, {"points": before, "why": why}], self.left - 1
        return f"changed {f'because {why}' if why else 'without a reason'}: {self.words()}"

    def words(self, between: str = " ") -> str:
        return between.join(f"{n}. {x}" for n, x in enumerate(self.points, 1))

    def again(self) -> str:
        """For a prompt that begins anew, while the plan is there already."""
        return f"\n\nYour plan from before. Keep it, or call plan with other points and the reason:\n<plan>\n{self.words(chr(10))}\n</plan>" if self.points else ""

    def account(self, settles: list[Settled], because: Collection[int], lines: list[str], unseen: Callable[[str], Collection[int]]) -> list[str]:
        """What this draft makes of each point, and what is wrong with that. lines: every statement. unseen: which of the statements closest to a point the agent has not had."""
        out: list[str] = []
        self.became = {}
        for n, point in enumerate(self.points, 1):
            mine, about = [x for x in settles if x.point == n], f"point {n} of the plan ({point})"
            named = list(dict.fromkeys(i for x in mine for i in x.by))
            cited, other = [i for i in named if i in because and 0 <= i < len(lines)], [i for i in named if i not in because]
            now = self.became[n] = Became(cited, "" if cited else next((shorten(x.open, 200, placeholder=" …") for x in mine if x.open.strip()), ""))
            if other:
                out.append(f"{about} goes by {' and '.join(f'statement {i}' for i in other[:3])}, which the answer does not cite")
                now.but = "" if cited or now.open else "The agent named a line that the answer does not cite."
            if cited and (what := lacking(point, [lines[i] for i in cited])):
                out.append(f"{about} asks for {what}, and what you name for it gives none")
                now.but = f"This asks for {what}, and the line gives none."
            elif now.open and (known := next((i for i in because if 0 <= i < len(lines) and speaks_of(lines[i], point)), None)) is not None:
                out.append(f"{about} is called open, and statement {known}, which you cite, speaks of it")
                now.but = "But a line that the answer cites speaks of it."
            elif now.open and unseen(point):
                out.append(f"{about} is called open before you have seen the statements closest to it")
                now.but = "But the agent had not seen all the lines closest to it."
            elif not (other or cited or now.open):
                out.append(f"{about} is not accounted for. Name the statement that settles it, or say what the pages leave open")
        return out

    def lacks(self, *draft) -> list[str]:
        """See account(). Only the first draft that lacks something hears about it."""
        wrong = self.account(*draft)
        out = [] if self.sent_back else wrong
        self.sent_back = self.sent_back or bool(out)
        return out

    def called_open(self) -> list[str]:
        return [x for n, x in enumerate(self.points, 1) if n in self.became and self.became[n].open]

    def kept(self, texts: list[str], plainly: Callable[[str], str] = str) -> dict:
        """For the ledger, the trace and the desk: each point with the lines that settle it, or what the pages leave open, and what plain code has against that. Empty without a plan."""
        if not self.points:
            return {}
        became = [self.became.get(n, Became()) for n in range(1, len(self.points) + 1)]
        return {"points": [{"point": plainly(x), "by": [texts[i] for i in now.by], "open": plainly(now.open)} | ({"but": now.but} if now.but else {}) for x, now in zip(self.points, became, strict=True)],
                "changes": [{"points": [plainly(x) for x in c["points"]], "why": plainly(c["why"])} for c in self.changes]}  # fmt: skip

    def left_of(self, question: str) -> tuple[str, ...]:
        """The parts of a question that the agent found no answer to, in the words of the person who asked. A point belongs to the part it shares the most words with.
        A part that another point settles is answered, and so is a question that asks only one thing. Where plain code has something against the word "open", the person is not told it."""
        parts = asked_for(question)
        if len(parts) < 2:
            return ()
        became = [(_nearest(x, parts), self.became.get(n, Became())) for n, x in enumerate(self.points, 1)]
        left = {part for part, now in became if now.open and not now.but} - {part for part, now in became if now.by or now.but} - {None}
        return tuple(parts[i] for i in sorted(left)) if len(left) < len(parts) else ()


HELPS = r"(?:if so,? )?(?:is|are|do|does|did|can|could|will|would|should|may|must|has|have)\b"  # "are getting 429s" begins with one of these too, and asks nothing
ASKS = rf"(?:(?:(?:at|by|for|from|in|on|since|to|until|under|with|if so,?) )?(?:how|what|when|where|which|who|whom|whose|why|whether)\b|{HELPS})"
EVERYDAY = frozenset("what when where which does have your that this they them there with from about will would could should many much long more less some into than then page pages answer".split())


def asked_for(question: str) -> list[str]:
    """The questions in a text, one by one: "How many pulls do I get, and at what time does it reset?" asks two."""
    out = []
    for x in re.split(r"(?<=[.?!])\s+|\n+", question):
        whole = re.sub(r"^(?:(?:and|or|but|also)\s+)+", "", x.strip(), flags=re.I)
        asks = whole.endswith("?") or re.match(ASKS, whole, re.I)
        for piece in map(str.strip, re.split(rf"[,;]?\s+(?:and|or|but)\s+(?:also\s+)?(?={ASKS})", whole, flags=re.I)):
            if _stems(piece) and (piece.endswith("?") or re.match(ASKS, piece, re.I) and (asks or not re.match(HELPS, piece, re.I))):
                out.append(piece)
    return out


def _stems(text: str) -> set[str]:
    """Its longer words by their beginning, and without the "s" of many: "image" and "images" are one, and so are "last" and "lasts"."""
    return {w.rstrip("s")[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in EVERYDAY}


def _nearest(point: str, parts: list[str]) -> int | None:
    """The one part that shares the most words with the point. None if there is none, or if two are as close."""
    shared = [len(_stems(point) & _stems(p)) for p in parts]
    return shared.index(max(shared)) if max(shared) and shared.count(max(shared)) == 1 else None
