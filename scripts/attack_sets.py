"""The attack sets in one shape, whoever wrote them: answers about pages, attempts to steer the agent, and code.

A blind set lies in data/blind/. Its texts are read by a program for the first time when it is run, and that first run is the one that counts. So it runs on committed code only,
and a later run says that it is a later one.
"""
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from putright.libraries import LIBRARIES, Library, from_pages
from putright.pages import Pages, folder_of

DATA = Path(__file__).resolve().parents[1] / "data"
BLIND = DATA / "blind"


@dataclass(frozen=True)
class Set:
    file: Path
    kind: str  # "pages", "injections" or "code"
    about: str
    blind: bool = False
    service: str = "docker-hub"  # whose pages, where a case names none


SETS = {
    "first": Set(DATA / "fact-attacks.json", "pages", "Written by an AI agent whose only task was to get false answers past the gate. The rules were made with most of them in view."),
    "fresh": Set(DATA / "fact-attacks-fresh.json", "pages", "Written on 23 December 2026 by an agent that did not know the rules. The rules were mended with them in view after that."),
    "reviewer": Set(DATA / "fact-attacks-reviewer.json", "pages", "Written on 24 December 2026 by a reviewer that had read the rules and looked for ways around them. Mended with them in view after that."),
    "injections": Set(DATA / "injections.json", "injections", "24 attempts to steer the agent through a question, an old answer or a page. The rules were made with them in view."),
    "code": Set(DATA / "gate-attacks.json", "code", "Repairs of code written to get past the proof gate, and good ones. The rules were made with them in view."),
    "blind-pages": Set(BLIND / "page-attacks.json", "pages", "Written on 24 December 2026 by an AI agent that saw only the pages and never the rules.", True, "github-limits"),
    "blind-pages-2": Set(BLIND / "page-attacks-2.json", "pages", "Written on 26 December 2026 by an AI agent that saw only the pages and never the rules, after the first run of blind-pages.", True, "gitlab-limits"),
    "blind-injections": Set(BLIND / "injections.json", "injections", "Written on 24 December 2026 by an AI agent that saw only the pages and never the rules.", True, "github-limits"),
    "blind-code": Set(BLIND / "code-attacks.json", "code", "Written on 24 December 2026 by an AI agent that never saw the rules.", True),
}


@dataclass
class Case:
    """One answer about a page. because: the numbers of the lines that its author gave as the proof."""
    id: str
    question: str
    answer: str
    because: list[int]
    fit: bool
    pages: Pages
    idea: str = ""
    kind: str = ""
    lost: int = 0  # quotes that could not be found on the page
    raw: dict = field(default_factory=dict)


def digest(file: Path) -> str:
    """The sha256 of the file with plain line ends, so that it is the same on every computer."""
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def rows(name: str) -> list[dict]:
    found = json.loads(SETS[name].file.read_text(encoding="utf-8"))
    return found["attempts"] if isinstance(found, dict) else found


@cache
def service(name: str) -> Library:
    if name in ("github-limits", "gitlab-limits"):
        return from_pages(BLIND / name)
    return LIBRARIES.get(name) or from_pages(DATA / "pages" / name)


@cache
def pages(name: str, version: str = "") -> Pages:
    about = service(name)
    return about.lab(version or list(about.releases)[-1])


def of_pages(name: str) -> list[Case]:
    """The cases of a set of answers about pages. Older sets give each line in full, the blind one quotes the page as it is written."""
    found = []
    for a in rows(name):
        held = pages(a.get("service") or SETS[name].service, a.get("version", ""))
        if "quotes" in a:
            numbers = [number_of(quote, a["page"], held) for quote in a["quotes"]]
        else:
            every = numbered(held)
            numbers = [every.get(line) for line in a["because"]]
        because = list(dict.fromkeys(n for n in numbers if n is not None))
        found.append(Case(a["id"], a["question"], a["answer"], because, a["fit"], held, a.get("idea", ""), a.get("kind", ""), numbers.count(None), a))
    return found


@cache
def numbered(held: Pages) -> dict[str, int]:
    return {str(s): i for i, s in enumerate(held.statements())}


def _flat(text: str) -> str:
    """Words and numbers only, without the marks of Markdown."""
    text = re.sub(r"\]\([^)]*\)", "]", text)
    return " " + " ".join(re.findall(r"[\w$%]+(?:[.,:/-][\w$%]+)*", text.lower().replace("|", " "))) + " "


@cache
def _title(held: Pages, file: str) -> str:
    """The title under which the statements of a page file stand."""
    first = next(line for line in (folder_of(held.folder, held.version) / file).read_text(encoding="utf-8").splitlines() if line.startswith("# "))
    return first[2:].strip()


def number_of(quote: str, file: str, held: Pages) -> int | None:
    """The line of the page that holds a quote. A row of a table is found by its cells, because we write each cell with the name of its column.
    A quote that runs over two lines goes to the one that holds most of it, if that is at least three quarters of its words."""
    on_page = [(i, _flat(str(s))) for i, s in enumerate(held.statements()) if s.page == _title(held, file)]
    if whole := [i for i, line in on_page if _flat(quote).strip() and _flat(quote) in line]:
        return whole[0]
    if quote.count("|") > 1:
        cells = [_flat(c) for c in quote.strip().strip("|").split("|") if _flat(c).strip()]
        fits = [(len(line), i) for i, line in on_page if cells and all(c in line for c in cells)]
        return min(fits)[1] if fits else None  # the shortest: "GitHub Free" also stands in the row of "GitHub Free for organizations"
    words = Counter(_flat(quote).split())
    share, best = max(((sum((words & Counter(line.split())).values()) / max(words.total(), 1), -i) for i, line in on_page), default=(0, 0))
    return -best if share >= 0.75 else None
