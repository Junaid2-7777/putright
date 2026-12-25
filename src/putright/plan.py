"""What the page agent sets out to settle, before it writes.

It names one to four points in the same turn as its first lookups. With a draft it says of each point which cited statement settles it, or what the pages leave open.
This file holds the plan and compares the two, without a model. A draft that leaves out a point goes back once. After that the plan stops nothing: such a point is shown as open.
The agent may change its plan while it reads. The points of before are kept, with its reason."""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from textwrap import shorten
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, ValidationError, field_validator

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
    given = re.split(r"\n+|(?<=\?)\s+", given) if isinstance(given, str) else list(given.values()) if isinstance(given, dict) else given
    return [x if isinstance(x, str) else str(x.get("point") or x.get("question") or "") if isinstance(x, dict) else "" for x in given] if isinstance(given, list) else []


Points = Annotated[list[str], BeforeValidator(_texts)]
Reason = Annotated[str, BeforeValidator(lambda given: given if isinstance(given, str) else "")]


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
    """Up to four short points, each once and without the number the agent gave it. What holds no word is no point."""
    out: dict[str, str] = {}
    for x in points:
        text = shorten(re.sub(r"^\s*(?:[-*]|\d+[.):])\s+", "", x).replace(";", ","), LONGEST, placeholder=" …")
        if re.search(r"[^\W\d_]{2}", text):
            out.setdefault(text.lower().rstrip(".?! "), text)
    return [*out.values()][:MOST]


@dataclass
class Plan:
    points: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)  # [{"points": those before the change, "why": the reason the agent gave}]
    left: int = CHANGES  # how often it may still change
    became: dict[int, tuple[list[int], str]] = field(default_factory=dict)  # what the last draft says of each point: {number: (the statements it cites for it, what is left open)}
    sent_back: bool = False  # a draft went back over it

    @classmethod
    def of(cls, kept: dict) -> Plan:
        """The plan of an earlier try, as kept() wrote it down."""
        return cls([x["point"] for x in kept.get("points") or []], list(kept.get("changes") or []))

    def take(self, points: list[str], why: str = "") -> str:
        """Hold these points from now on. What happened, for the log, or nothing if the plan stays as it is."""
        points, before = _clean(points), self.points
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

    def lacks(self, settles: list[Settled], because: Collection[int]) -> list[str]:
        """What a draft does not say about the points. Only the first draft that lacks something hears about it."""
        out: list[str] = []
        self.became = {}
        for n, point in enumerate(self.points, 1):
            mine = [x for x in settles if x.point == n]
            named = list(dict.fromkeys(i for x in mine for i in x.by))
            cited, other = [i for i in named if i in because], [i for i in named if i not in because]
            self.became[n] = cited, "" if cited else next((shorten(x.open, 200, placeholder=" …") for x in mine if x.open.strip()), "")
            if other:
                out.append(f"point {n} of the plan ({point}) goes by {' and '.join(f'statement {i}' for i in other[:3])}, which the answer does not cite")
            elif not any(self.became[n]):
                out.append(f"point {n} of the plan ({point}) is not accounted for. Name the statement that settles it, or say what the pages leave open")
        out = [] if self.sent_back else out
        self.sent_back = self.sent_back or bool(out)
        return out

    def kept(self, texts: list[str], plainly: Callable[[str], str] = str) -> dict:
        """For the ledger, the trace and the desk: each point with the lines that settle it, or what the pages leave open. Neither means that the agent did not say. Empty without a plan."""
        if not self.points:
            return {}
        became = [self.became.get(n, ([], "")) for n in range(1, len(self.points) + 1)]
        return {"points": [{"point": plainly(x), "by": [texts[i] for i in by if 0 <= i < len(texts)], "open": plainly(left)} for x, (by, left) in zip(self.points, became, strict=True)],
                "changes": [{"points": [plainly(x) for x in c["points"]], "why": plainly(c["why"])} for c in self.changes]}  # fmt: skip

    def left_of(self, question: str) -> tuple[str, ...]:
        """The parts of a question that the agent found nothing about, in the words of the person who asked. A point belongs to the part it shares the most words with.
        A part that another point settles is answered, and so is a question that asks only one thing."""
        parts = asked_for(question)
        if len(parts) < 2:
            return ()
        settled = {_nearest(x, parts) for n, x in enumerate(self.points, 1) if self.became.get(n, ([], ""))[0]}
        left = {_nearest(x, parts) for n, x in enumerate(self.points, 1) if self.became.get(n, ([], ""))[1]} - settled - {None}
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
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in EVERYDAY}


def _nearest(point: str, parts: list[str]) -> int | None:
    """The one part that shares the most words with the point. None if there is none, or if two are as close."""
    shared = [len(_stems(point) & _stems(p)) for p in parts]
    return shared.index(max(shared)) if max(shared) and shared.count(max(shared)) == 1 else None
