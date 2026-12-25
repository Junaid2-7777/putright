"""A figure that became five times as large or as small from one version of the pages to the next: 200 pulls, and now 20. That may be true, and it may be a slip on the page.

A correction is shown to a person before it goes out, with both figures. A first answer goes out by itself, so it may not stand on such a figure until somebody has said that the page is right:
beside the question that waits for it, or by approving a correction that stands on the same line."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Sequence
from functools import lru_cache
from itertools import pairwise

from .fact_gate import DATE, JUMP, jump, numbers, stems
from .pages import Pages, Statement
from .store import Store

ALIKE = 0.6  # a slip changes a digit and leaves the sentence as it was. A line that shares fewer of its words with an old one says something else
FIGURE = re.compile(r"(?<![\w.,])[$€£₹]?\d[\d,]*(?:\.\d+)?%?(?!\w)")


def _said(line: dict) -> str:
    return str(Statement(line["page"], line["under"], line["text"]))


@lru_cache(maxsize=4096)  # every fresh line is held against every line of the pages
def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in stems(text) if not w[0].isdigit())


def _alike(one: frozenset[str], other: frozenset[str]) -> float:
    return len(one & other) / len(one | other) if one | other else 0.0


def _with_its_word(text: str, found: re.Match) -> str:
    """ "Seats: 5" of a row of a table, and "5 people" of a sentence."""
    cell = next(c for c in re.finditer(r".+?(?:[.;](?= [A-Z])|$)", text, re.S) if c.end() >= found.end())[0].strip(" .;")
    after = re.match(r" ([a-z]{4,})\b", text[found.end() :])
    return cell if len(cell.split()) <= 8 and ": " in cell else found[0] + (f" {after[1]}" if after else "")


def _digits_only(old: str, new: str, said: str) -> dict[str, str]:
    """Two lines that differ in their figures and in nothing else: "Seats: 5." and "Seats: 50." No unit is needed to compare them. Only a figure that `said` gives counts."""
    old, new = DATE.sub("then", old), DATE.sub("then", new)
    if FIGURE.sub("#", old) != FIGURE.sub("#", new):
        return {}
    for was, now in zip(FIGURE.finditer(old), FIGURE.finditer(new), strict=True):
        one, other = (float(re.sub(r"[^\d.]", "", x[0])) for x in (was, now))
        if one and other and max(one / other, other / one) >= JUMP and numbers(now[0]) <= numbers(said):
            return {"from": _with_its_word(old, was), "to": _with_its_word(new, now)}
    return {}


def _jumped(old: Statement, line: dict, said: str, before: Pages, after: Pages) -> dict[str, str]:
    found = jump(str(old), [str(old)], said, [_said(line)], "", after.names, [str(s) for s in before.statements()])
    return found if found and all(found.values()) else _digits_only(old.text, line["text"], said)


def _like(line: dict, pages: Pages, but_not: frozenset = frozenset()) -> list[tuple[float, Statement]]:
    """The lines with a figure that say much the same as this one, the closest first."""
    mine = _words(line["text"])
    near = [(_alike(_words(s.text), mine), s) for s in pages.statements() if (s.under, s.text) not in but_not and re.search(r"\d", s.text)]
    return sorted((x for x in near if x[0] >= ALIKE), key=lambda x: -x[0])


def leap(said: str, lines: Iterable[dict], before: Pages, after: Pages, earlier: Sequence[Pages] = ()) -> dict:
    """{"from": "200 pulls per 6 hours", "to": "20 pulls per 6 hours", "line": the line of today} if a figure in these words has jumped, or nothing. lines: those of `after` that the words stand on.
    earlier: the versions before `before`. If one of them gave about the same figure as today, the slip is over."""
    today = frozenset((s.under, s.text) for s in after.statements())
    for line in lines:
        if found := next((x for _, old in _like(line, before, today) if (x := _jumped(old, line, said, before, after))), None):
            if any((near := _like(line, pages)) and not any(_jumped(old, line, said, pages, after) for much, old in near if much == near[0][0]) for pages in earlier):
                continue
            return found | {"line": {k: line[k] for k in ("page", "under", "text")}}
    return {}


def between(before: Pages, after: Pages, earlier: Sequence[Pages] = ()) -> list[dict]:
    """Every figure that jumped from one version to the next, each once."""
    fresh = before.missing([{"page": s.page, "under": s.under, "text": s.text} for s in after.statements()])
    found = [leap(_said(line), [line], before, after, earlier) for line in fresh if re.search(r"\d", line["text"])]
    return list({(x["from"], x["to"]): x for x in reversed(found) if x}.values())[::-1]


def _key(line: dict) -> str:
    return "page is right " + hashlib.sha256(f"{line['under']}|{line['text']}".encode()).hexdigest()[:24]


def looked_at(store: Store, line: dict) -> None:
    """A person says that the page is right."""
    store.put(_key(line), "yes")


def is_right(store: Store, line: dict) -> bool:
    """Has a person said so? Whoever approved a correction with this line had both figures before them. If they take that back, it is open again."""
    if store.get(_key(line)):
        return True
    approved = store.rows("select json_extract(proof, '$.lines') as lines from repairs where approval='approved' and json_extract(proof, '$.jump') is not null")
    return any((x["under"], x["text"]) == (line["under"], line["text"]) for r in approved for x in json.loads(r["lines"] or "[]"))


def unsure(store: Store, said: str, lines: list[dict], lab: Callable[[str], Pages], versions: list[str]) -> dict:
    """The figure of a first answer that has jumped and that nobody has looked at yet, or nothing. versions: from the one this ledger began with to the one the answer stands on."""
    for n, (older, newer) in enumerate(pairwise(versions)):
        before, after = lab(older), lab(newer)
        gone = after.missing(lines)
        fresh = [x for x in before.missing(lines) if x not in gone]
        if fresh and (found := leap(said, fresh, before, after, [lab(v) for v in versions[:n]])) and not is_right(store, found["line"]):
            return found
    return {}
