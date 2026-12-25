"""Published pages, cut into statements: a sentence group, a bullet with its heading, or a table row with its column names.

A service is a folder. It holds service.json, and one folder of Markdown files for each day on which the pages changed (2025-01-21 or 2025.1.21).
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

from . import webpage
from .amounts import (
    ASKS,
    COUNT,
    LIMIT,
    MONEY,
    NAME,
    NUMBER,
    QUALIFIES,
    SIGNS,
    _whole,
    amounts,
    are_cents,
    kind_of,
    lines,
    old_prices,
    short,
    tidy,
)
from .decide import USUAL, Days
from .fact_gate import Names


@dataclass(frozen=True)
class Statement:
    page: str  # the page's title
    under: str  # the heading it stands under
    text: str
    row: bool = field(default=False, compare=False)  # put together from the cells of a table and the names of its columns. Nobody finds these words on the page, so whoever quotes them says so

    def __str__(self) -> str:
        return f"{self.under}: {self.text}" if self.under and self.under != self.page else self.text

    def line(self) -> dict:
        """As the ledger, the letters and the desk's data hold it."""
        return {"page": self.page, "under": self.under, "text": self.text} | ({"row": True} if self.row else {})


@dataclass(frozen=True)
class Pages:
    """One published version of a set of pages. It stands where a Lab stands for a library, so the loop is the same."""

    package: str
    folder: Path
    version: str
    names: Names = field(default_factory=Names)
    roots: tuple[str, ...] = ()
    family: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    where: tuple[str, ...] = ()  # the addresses at which a person can read these pages
    contact: str = ""  # how a customer reaches a person at this service, in words that end a letter. service.json says it
    days: Days = USUAL  # how long after an answer somebody still hears about it
    greeting: str = ""  # what stands above and below every correction. service.json says these as well
    signature: str = ""

    def ready(self) -> Pages:
        if not self.statements():
            raise FileNotFoundError(f"There are no pages of {self.version} in {self.folder}")
        return self

    @property
    def day(self) -> date:
        """The day this version was published or read."""
        return date.fromisoformat(day_of(self.version))

    def probe(self, _pairs: list) -> dict:  # it holds no imports
        return {}

    def statements(self) -> tuple[Statement, ...]:
        return _read(folder_of(self.folder, self.version))

    def read_on(self, lines: Iterable[dict]) -> date:
        """The day on which the pages of these lines were read. It is earlier than the day of this version if one of them was down then, and its last copy was kept."""
        there = folder_of(self.folder, self.version)
        if not (copies := carried(there)):
            return self.day
        held: dict[tuple[str, str], str] = {}  # {a line: the last day on which a page that holds it was read}. Two pages may have one title, so the title does not tell
        for file in there.glob("*.md"):
            for s in _cut(file.read_text(encoding="utf-8"), there):
                held[s.under, s.text] = max(held.get((s.under, s.text), ""), copies.get(file.name) or self.day.isoformat())
        return min([self.day, *(date.fromisoformat(held[at]) for line in lines if (at := (line["under"], line["text"])) in held)])

    def missing(self, lines: list[dict]) -> list[dict]:
        """The statements among these that this version no longer makes. The page may have been renamed, so only heading and text count."""
        here = {(s.under, s.text) for s in self.statements()}
        return [line for line in lines if (line["under"], line["text"]) not in here]


CARRIED = "carried.json"  # in the folder of a version: {"limits.md": "2026-01-05"}, the pages that could not be read that day, and from which day their copy is
FOLDER = re.compile(r"\d{4}-\d\d-\d\d(?:-\d{4})?|\d{4}\.\d{1,2}\.\d{1,2}")


def day_of(version: str) -> str:
    """2025.1.21 is 2025-01-21, and so is 2025.1.21.1530, the version of half past three."""
    parts = version.split(".")
    return "{}-{:0>2}-{:0>2}".format(*parts) if len(parts) in (3, 4) else version


def time_of(version: str) -> str:
    """15:30, or nothing for the first version of a day."""
    at = version.split(".")[3:]
    return f"{at[0][:2]}:{at[0][2:]}" if at else ""


def folder_of(folder: Path, version: str) -> Path:
    """Where the pages of a version are. The folder is called 2025.1.21, 2025-01-21 or, if it is not the first one of its day, 2025-01-21-1530."""
    return next((d for name in (version, "-".join([day_of(version), *version.split(".")[3:]])) if (d := folder / name).is_dir()), folder / version)


def carried(folder: Path) -> dict[str, str]:
    return json.loads(file.read_text(encoding="utf-8")) if (file := folder / CARRIED).is_file() else {}


def _version(name: str) -> str:
    year, month, day, *time = re.split(r"[.-]", name)
    return ".".join([str(int(year)), str(int(month)), str(int(day)), *time])


def _days(about: dict, file: Path) -> Days:
    """How long people are told, if service.json says so. A word or a minus there would be found out only when the first letter is decided on."""
    found = {name: about[key] for name, key in (("usual", "tell_within_days"), ("costly", "tell_within_days_if_it_costs")) if key in about}
    if any(type(days) is not int or days < 0 for days in found.values()):
        raise ValueError(f"{file}: tell_within_days and tell_within_days_if_it_costs are whole numbers of days, such as 30 and 180.")
    return Days(**found)


def service(folder: Path) -> dict:
    """What service.json says, and the versions of the pages, oldest first."""
    file = folder / "service.json"
    try:
        about = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"There is no file {file}. Look at the name of the folder, or set up a new one with uv run putright new.") from None
    except ValueError as why:  # people fill in its words by hand
        raise ValueError(f"{file} is not valid JSON. {why}") from why
    versions = sorted((_version(d.name) for d in folder.iterdir() if d.is_dir() and FOLDER.fullmatch(d.name)), key=lambda v: (day_of(v), v.split(".")[3:]))
    if not versions:
        raise ValueError(f"{folder} holds no folder named after a day, such as 2025-01-21")
    return {"name": about["name"], "example": about.get("example", ""), "releases": {v: day_of(v) for v in versions}, "names": Names.of(about.get("words", {})), "contact": str(about.get("contact", "")).strip(), **_voice(about.get("letters", {}), file), "live": bool(about.get("sources")), "days": _days(about, file),
            "where": tuple(re.sub(r"(?:/index)?\.md$", "/", url) for url in about.get("sources", {}).values())}  # fmt: skip


NOBODY_FILLS_IT = re.compile(r"[{}<>\[\]_]|%\w|\$\w|\b(?:your|first|last|customer|company|agent) name\b", re.I)
MOST_OF_A_VOICE = {"greeting": (1, 6), "signature": (2, 12)}  # lines and words. A letter has 120 words, and these are among them


def _voice(said: dict, file: Path) -> dict[str, str]:
    """The greeting and the signature of all letters, from "letters" in service.json. They go out as they stand there, so what cannot go out is said when the folder is read, and not by a customer."""
    if not isinstance(said, dict) or not all(what in MOST_OF_A_VOICE and isinstance(words, str) for what, words in said.items()):
        raise ValueError(f'{file}: "letters" may hold a "greeting" and a "signature", each as text, and nothing else.')
    from .outbox import TO_ANYBODY  # it reads pages as well

    out = {}
    for what, (most_lines, most_words) in MOST_OF_A_VOICE.items():
        lines = [line.strip() for line in said.get(what, "").splitlines() if line.strip()]
        out[what] = "\n".join(lines)
        why = ("holds a placeholder, and nothing fills it in" if NOBODY_FILLS_IT.search(out[what]) else
               f"is longer than {most_words} words or {most_lines} line{'s' if most_lines > 1 else ''}" if len(lines) > most_lines or len(out[what].split()) > most_words else
               'holds an address or a number. How to reach a person belongs in "contact"' if re.search(r"https?:|www\.|@|\d", out[what]) else
               "holds a quotation mark, and in a letter those stand around the old answer" if '"' in out[what] else
               'has to fit everybody, like "Hi," or "Dear customer,", because it stands above every letter' if what == "greeting" and out[what] and not TO_ANYBODY.fullmatch(out[what]) else "")  # fmt: skip
        if why:
            raise ValueError(f"{file}: the {what} of the letters {why}.")
    return out


def addresses(folder: Path, version: str) -> dict[str, str]:
    """{title of a page: where a person can read it today}"""
    about, found = folder / "service.json", {}
    sources = json.loads(about.read_text(encoding="utf-8")).get("sources", {}) if about.is_file() else {}
    of = folder_of(folder, version)
    for name, url in sources.items():
        if (of / name).is_file() and (lines := _cut((of / name).read_text(encoding="utf-8"), of)):
            found[lines[0].page] = re.sub(r"(?:/index)?\.md$", "/", url)
    return found


# A sentence that ends in a colon and holds a day, a number or a condition belongs to every item of the list below it.
CONDITION = re.compile(r"\d|^(?:if|when|while|on|with|without|starting|from|until|before|after|only|unless)\b|^for (?!(?:more|further|details|help|example|information)\b)", re.I)
NOT_THERE = re.compile(r"(?i)\b(?:not|\w+n['\u2019]t) (?:be )?(?:includ|avail|support|cover|offer|possible|allow|refund|part\b|have\b|has\b|get\b|come\b)|\b(?:exclud\w+|unavailable|unsupported|missing|lacks?|no access|without)\b")
DENIES = re.compile(r"\b(?:not(?! only\b)|no(?! matter\b)|never|none|nothing|without|cannot|\w+n['\u2019]t|except|excluding|excluded|unavailable|unsupported|lacks?|loses?|only)\b", re.I)
HAS = re.compile(  # "The Business plan also has:" says for whom the list holds. "You can:" does not
    r"(?:(?:the|our|an?|all|each|every) )?(?!(?:you|we|it|he|she|they|this|that|these|those|there|here|following|what|which|to|in|for|see|use)\b)(\w[^,.;:]{0,60}?) (?:(?:also|only|additionally|then|still) )?"
    r"(?:has|have|gets?|receives?|includes?|comes? with|offers?|adds?|gives?(?: you)?|provides?|covers?|costs?|pays?|needs?|requires?|allows?|supports?|lets? you|can(?: also)?(?: (?:use|have|do|get|send|make|create|access|see|invite))?|(?:is|are) \w+ (?:to|by|with|in|for|at))"
    r"(?: [^\s,.;:]+){0,4}:", re.I)  # fmt: skip
NO_NAME = re.compile(  # "Resulting in the following costs", "Trusted by", "Everything from Free, plus": it does not say what the list is about
    r"(?:to|you|your|we|it|its|he|she|they|their|this|that|these|those|here|there|see|use|follow|such|note|and|or|also|no|for|in|by|with|as|how|please|everything|every|\w+ing (?:in|with|from|the|a)|\w+ly:?$)\b"
    r"|.*(?:\b(?:following|below|above|at|by|from|in|for|with|to|of|and|plus)|\+):?$|.*\b(?:following|these)\b", re.I)  # fmt: skip
FREE = re.compile(r"(?:the )?free(?: (?:plan|tier|account|version|edition|user|customer|member|team)s?)?:?", re.I)
FILLERS = set(  # say nothing about whom or what a list is about
    "the a an all our each every of from for on in and or with plan plans account accounts subscription subscriptions key main top core feature features include includes included available "
    "what s you get benefits highlights pricing price prices detail details overview summary example examples notes important good know tip tips more".split())  # fmt: skip
PARSER = MarkdownIt("commonmark").enable(["table", "strikethrough"])
MARK, BREAK, BLOCK = "\ue000", "\ue001", "\ue002"  # signs of our own, from a range that no page uses: a shortcode, a <br>, a block inside a line of text
SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "button", "form", "template", "iframe", "select"}
BLOCKS = {"p", "div", "section", "ul", "ol", "li", "table", "tr", "td", "th", "blockquote", "figure", "main", "article", "details", "summary"}
STRUCK = {"del", "s", "strike"}  # what a page has crossed out, it no longer says


READ: dict[Path, str] = {}  # {the folder of a version: its lines, each with a line end}. Everybody can read them, so mask.py leaves them as they are


@lru_cache(maxsize=64)
def _read(folder: Path) -> tuple[Statement, ...]:
    found: dict[Statement, None] = {}
    for file in sorted(f for f in folder.glob("*.md") if f.stem != "notice"):  # a notice is read where a page includes it
        found |= dict.fromkeys(_cut(file.read_text(encoding="utf-8"), folder))
    READ[folder] = "".join(f"{words}\n" for words in dict.fromkeys(words for s in found for words in (str(s), s.text)))
    return tuple(found)


HEAD = re.compile(r"---\n(.*?)\n?---(?:\n|\Z)", re.S)  # the title and other notes above a Markdown page


def _cut(text: str, folder: Path) -> list[Statement]:
    text = re.sub(rf"\r\n?|[{MARK}{BREAK}{BLOCK}]", lambda m: "\n" if m[0][0] == "\r" else "", text)
    head = HEAD.match(text)
    title = re.search(r"(?m)^title: *(.+)$", head[1]) if head else None
    body = re.sub(r"\{\{[<%] *include \"([\w.-]+)\" *[>%]\}\}", lambda m: "\n\nNotice.\n\n" + _notice(folder, m[1]) + "\n\n", text[head.end() if head else 0 :])
    tokens = _under_their_names(_bold_names(PARSER.parse(_prepared(body))))
    first = [_words(tokens[n + 1].children) for n, t in enumerate(tokens) if t.type == "heading_open" and t.tag == "h1"]
    cutter = _Cutter(title[1].strip().strip('"') if title else first[0] if len(first) == 1 else "", len(first) == 1)
    cutter.walk(tokens)
    cutter.alone()
    return cutter.out


def _bold_names(tokens: list[Token]) -> list[Token]:
    """Two or more short lines in bold, each with something below it, are headings that somebody did not mark as such: "**Free plan**", "100 requests per hour", "**Pro plan**". In the box of a plan they are not."""
    found: list[list[int]] = [[]]
    cards = 0
    for n, t in enumerate(tokens):
        if t.type == "heading_open" and not t.level:
            found.append([])
        elif t.type == "inline" and t.content.startswith(MARK):
            cards = max(0, cards + (t.content[1:5] == "card") - (t.content[1:] == "end"))
            found.append([])
        elif t.type == "inline" and t.level == 1 and not cards and tokens[n - 1].type == "paragraph_open" and _is_bold(t.children):
            words = _words(t.children).rstrip(":")
            below = tokens[n + 2] if n + 2 < len(tokens) else None
            if _is_name(words, "") and below and below.type != "heading_open" and not (below.type == "paragraph_open" and _is_bold(tokens[n + 3].children)):
                found[-1].append(n)
    for n in (n for names in found if len(names) > 1 for n in names):
        for part in tokens[n].children:
            part.content = part.content.rstrip(":")
        for at, kind in ((n - 1, "heading_open"), (n + 1, "heading_close")):
            tokens[at] = Token(kind, "h7", tokens[at].nesting, level=0)
    return tokens


def _is_bold(tokens: list[Token] | None) -> bool:
    told = [t for t in tokens or () if t.type != "text" or t.content.strip(" :")]
    return len(told) > 2 and told[0].type == "strong_open" and told[-1].type == "strong_close" and sum(t.type == "strong_open" for t in told) == 1


def _under_their_names(tokens: list[Token]) -> list[Token]:
    """Some pages write the price above the name of the plan. Read in order, each price would belong to the plan before it, so it is moved below its own.
    Only if this holds for all plans of a section: the first one has a price above it, the last one has none below it, and no price stands right below a name."""
    blocks = []  # [first token, last token, level of the heading or 0, does it begin with a price]
    for n, t in enumerate(tokens):
        if t.type in ("heading_open", "paragraph_open") and not t.level:
            blocks.append([n, n + 2, int(t.tag[1]) if t.type == "heading_open" else 0, t.type == "paragraph_open" and kind_of(_words(tokens[n + 1].children)) == "price"])
        elif not t.level and t.nesting >= 0:
            blocks.append([n, n, 0, False])
    names = [n for n, b in enumerate(blocks) if b[2]]
    order = list(range(len(tokens)))
    for level in range(2, 7):
        for group in _siblings(blocks, names, level):
            end = next((n for n in names if n > group[-1] and blocks[n][2] <= level), len(blocks))
            above = [n for n in group if n and blocks[n - 1][3]]
            below = any(blocks[n][3] and n + 1 not in above for n in range(group[0], end))
            if len(above) > 1 and above[0] == group[0] and not below and not any(blocks[n - 2][2] == level for n in above[1:]):
                for n in above:
                    price, name = blocks[n - 1], blocks[n]
                    order[price[0] : name[1] + 1] = [*range(name[0], name[1] + 1), *range(price[0], price[1] + 1)]
    return [tokens[n] for n in order]


def _siblings(blocks: list[list], names: list[int], level: int) -> list[list[int]]:
    """The headings of one level, in groups that stand under the same heading."""
    groups: list[list[int]] = [[]]
    for n in names:
        if blocks[n][2] < level:
            groups.append([])
        elif blocks[n][2] == level:
            groups[-1].append(n)
    return [g for g in groups if len(g) > 1]


def _notice(folder: Path, name: str) -> str:
    file = folder / "notice.md"
    return file.read_text(encoding="utf-8").split("---")[-1] if name == "hub-limits.md" and file.exists() else ""


def _prepared(text: str) -> str:
    """What is not plain Markdown: shortcodes of Hugo, ::: boxes, footnotes and HTML tables. Samples of code are left as they are."""
    text = re.sub(r"\{/\*.{0,400}?\*/\}", "", text)
    text = re.sub(r"(?:!?\[\^?){20,}", "[", text)  # nobody reads that, and the parser is slow at it
    out, fence, table = [], "", None
    for line in text.split("\n"):
        bare = line.lstrip(" \t>")
        if table is not None:
            table.append(line)
        elif fence:
            out.append(line)
            fence = "" if bare.startswith(fence) and not bare.strip(fence[0] + " \t") else fence
            continue
        elif opened := re.match(r"(?:(?:[-*+]|\d{1,9}[.)])\s+)?(`{3,}|~{3,})([^`]*)$", bare):
            fence = opened[1]
            out.append(line)
            continue
        elif re.match(r"(?:<[^<>]{0,300}>\s*)*<table\b", bare, re.I):
            table = [line]
        else:
            before = line[: len(line) - len(bare)]
            if re.fullmatch(r"\{\{[<%][^\n]{0,300}[>%]\}\}\s*", bare) or bare.startswith(":::"):
                tab = re.search(r"\{\{< *tab name=\"([^\"]+)\"", bare)
                card = re.match(r":::card (.{1,200})", bare)
                sign = f"tab {tab[1]}" if tab else f"card {card[1]}" if card else "tabs" if re.match(r"\{\{< */ *tabs", bare) else "gap" if bare.strip() == ":::gap" else "end" if bare.startswith(":::") else ""
                out += [before.rstrip(), f"{before}{MARK}{sign}" if sign else before.rstrip(), before.rstrip()]
                continue
            line = re.sub(r"\{\{[<%][^{}]{0,300}[>%]\}\}", "", line)
            if "|" in bare and "-" in bare and not bare.strip("|-: \t") and out and "|" in out[-1] and _columns(bare) != (names := _columns(out[-1])):
                line = before + "|" + "---|" * names  # a slip in the line of dashes: people still mean a table
            if note := re.match(r"\[\^[\w-]{1,40}\]:\s*", bare):
                line = f"{before.rstrip()}\n{before}{bare[note.end() :]}"
            out.append(re.sub(r"\[\^[\w-]{1,40}\]", "", line))  # a footnote mark is not a number
            continue
        if re.search(r"</table\s*>", line, re.I):
            out.append(_as_markdown(table))
            table = None
    return "\n".join([*out, _as_markdown(table)] if table else out)


def _columns(row: str) -> int:
    row = row.replace("\\|", "").strip(" \t>")
    return row.count("|") + 1 - row.startswith("|") - (len(row) > 1 and row.endswith("|"))


def _as_markdown(table: list[str]) -> str:
    indent = re.match(r"[ \t>]*", table[0])[0]
    return "\n".join(f"{indent}{line}".rstrip() for line in ["", *markdown("\n".join(line.lstrip(" \t>") for line in table), piece=True).splitlines(), ""])


DEEPEST = 40  # lists inside lists
GLUED = re.compile(r"(?<=[a-z0-9+)])(?: ?(?:Most [Pp]opular|Best [Vv]alue|Recommended))$")  # a badge behind the name of a plan. It may move to another plan, and changes nothing


class _Cutter:
    """Goes through a parsed page and writes down what each block says, together with everything above it that it depends on."""

    def __init__(self, title: str, one_h1: bool):
        self.title, self.one_h1, self.out = title, one_h1, []
        self.tab, self.path, self.above = "", [], []  # path: (level, words) of the headings we are under. above: the path outside the tabs
        self.lead = ""  # the sentence above a list that holds for all of it
        self.listed = False  # its list has ended, so a table behind that is another matter
        self.items: list[list] = []  # for each bullet we are inside: its own words, the last lead-in sentence within it, and the headings within it
        self.cards: list[tuple] = []  # what held before each price card we are inside, and does it have a name
        self.parts: list[str] = []  # short blocks that wait for the ones behind them, because they may be one line
        self.heads: tuple[str, int, str] = ("", 0, "")  # the last heading with an amount, how much had been said before it, and where it stands
        self.period: tuple[int, str] = (0, "")  # "billed yearly", and the level of the heading below which it stands

    def under(self) -> str:
        path = [words for level, words in self.path if words]
        if self.one_h1 and len(path) > 1 and self.path[0][0] == 1:  # the only heading of the first level is the name of the page
            path = path[1:]
        return " / ".join(dict.fromkeys([self.tab, *path] if self.tab else path)) or self.title

    def walk(self, tokens: list[Token]) -> None:
        """tokens is a flat list: each block opens, may hold others, and closes."""
        table: dict = {}
        for i, t in enumerate(tokens):
            if t.type in ("bullet_list_open", "ordered_list_open"):
                self.name_of_list()
            elif t.type not in ("inline", "paragraph_open", "paragraph_close", "heading_open", "heading_close"):  # "$5" as a heading, and "per month" below it
                self.together()
            if t.type == "inline" and table:
                table["row"].append(_words(t.children))
            elif t.type == "inline" and tokens[i - 1].type == "heading_open":
                self.heading(int(tokens[i - 1].tag[1]), re.sub(r"\s*\{#[\w-]+\}$", "", _words(t.children)))
            elif t.type == "inline":
                self.sign(t.content[1:]) if t.content.startswith(MARK) else self.say(re.sub(r"^\[!\w+\]\s*", "", _words(t.children)))
            elif t.type in ("fence", "code_block"):
                self.say(" ".join(re.sub(f"{MARK}.*", "", t.content).split()))
            elif t.type == "html_block":
                self.walk(PARSER.parse(markdown(re.sub(f"{MARK}.*", "", t.content), piece=True)))
            elif t.type == "list_item_open":
                self.items.append([None, "", []])
            elif t.type == "list_item_close":
                self.items.pop()
            elif t.type in ("blockquote_close", "hr"):
                self.lead = ""
            elif t.type in ("bullet_list_close", "ordered_list_close"):
                self.listed = self.listed or not self.items
            elif t.type == "table_open":
                self.lead = "" if self.listed else self.lead
                table = {"names": None, "group": "", "first": "", "row": [], "under": ""}
            elif t.type == "tr_open":
                table["row"] = []
            elif t.type == "tr_close":
                self.row(table)
            elif t.type == "table_close":
                table = {}
        self.together()

    def alone(self) -> None:
        """A heading that holds an amount and has nothing below it, such as "Up to 100 free seats", says it itself."""
        words, before, under = self.heads
        if words and len(self.out) == before and not self.parts:
            self.out.append(Statement(self.title, under, words))
        self.heads = ("", 0, "")

    def heading(self, level: int, words: str) -> None:
        self.alone()
        words = GLUED.sub("", words)
        name = self.parts[-1] if self.parts and kind_of(self.parts[-1]) == "label" else ""
        if price := (kind_of(words) == "price" and (not (rest := MONEY.sub("", words, count=1).strip()) or QUALIFIES.match(rest))):
            self.parts = self.parts[:-1] if name else self.parts  # "$15 per user" in large letters is no name. The small words above it are
        self.together()
        if not self.items:
            self.path = [h for h in self.path if h[0] < level or not h[0]] + ([(level, name if price else words)] if name or not price else [])
            self.period = self.period if self.period[0] < level else (0, "")
            self.lead = ""
        elif self.items[-1][0] is None and not price:  # the heading of a bullet is what the bullet says first
            return self.say(words)
        else:
            self.items[-1][1:] = ["", [h for h in self.items[-1][2] if h[0] < level] + ([(level, name if price else words)] if name or not price else [])]
        if price:
            self.parts.append(words)
        elif not self.items and amounts(words):
            self.heads = (words, len(self.out), self.under())

    def together(self) -> None:
        """The short blocks up to here are complete. An amount among them is kept however short it is, with the words that belong to it."""
        if not (parts := self.parts):
            return
        self.parts, period = [], self.period[1]
        inside = any(words for words, *_ in self.items)
        in_card = self.in_a_plan() and self.path[-1][0] == 0
        now = period
        for some in _features_apart(parts):
            told, now = lines(some, now, inside, 2 if in_card else NAME)
            for said, _ in told:
                self.out.append(Statement(self.title, self.under(), f"{self.around()} {said}".strip() if self.items else said))
                if self.items:
                    self.items[-1][1] = ""
        if now != period:  # right below the name of the page it is a switch, and holds for nothing that stands under a name of its own
            self.period = (9 if self.one_h1 and len(self.path) < 2 else max((level for level, _ in self.path), default=0), now)
        self.lead = "" if not self.items else self.lead

    def sign(self, sign: str) -> None:
        self.together()
        self.lead = ""
        if sign.startswith("card"):
            level = len(re.match(r"card (#*)", sign)[1])
            self.path = [h for h in self.path if not level or h[0] < level]
            name = GLUED.sub("", _unescaped(sign[5:].lstrip("# ")))
            self.cards.append((self.path, self.period, bool(name)))
            self.path = [*self.path, (0, name)]
        elif sign == "end" and self.cards:
            self.path, self.period, _ = self.cards.pop()
        if sign.startswith("tab "):
            self.above = self.above if self.tab else self.path
            self.tab, self.path = sign[4:], []
        elif sign == "tabs" and self.tab:
            self.tab, self.path, self.above = "", self.above, []

    def in_a_plan(self) -> bool:
        """A box without a name only says how far its headings hold."""
        return any(named for *_, named in self.cards)

    def around(self) -> str:
        """What stands above a block and holds for it: the sentence before the list, then the bullets we are inside."""
        said = self.lead
        for words, lead, heads in self.items:
            for more in (words, *(head for _, head in heads), lead):
                if more:
                    said = f"{said} {_ended(more)}".strip()
        return said

    def name_of_list(self) -> None:
        """A short line right above a list says what it is a list of: Free plan, or Not included. In the box of a plan the name is known, so there only a denial counts."""
        names: list[str] = []
        while self.parts and (NOT_THERE.search(self.parts[-1]) or not self.in_a_plan() and _is_name(self.parts[-1], self.under())):
            names.insert(0, self.parts.pop())
        self.together()
        if names and self.items:
            self.items[-1][1] = _ended(": ".join(names))
        elif names:
            self.lead, self.listed = _ended(": ".join(names)), False

    def say(self, said: str) -> None:
        if not said:
            return
        bullet = bool(self.items) and self.items[-1][0] is None
        if bullet and re.match(r"[\u2715-\u2718\u274c]\ufe0f? *(?!(?i:do|don.t|never|no|not|avoid)\b)\w", said):
            said = f"Not included: {said}"
        if not bullet and short(said):
            self.parts.append(said)
            return
        self.together()
        above, inside = self.around(), any(words for words, *_ in self.items)  # under another bullet two words can say a lot: "Free: Unlimited"
        if len(said.split()) > 2 or inside or bullet and above or re.match(r"\w[^:]*: \w", said) or MONEY.search(said) or LIMIT.search(said) or self.items and re.search(r"\d", said):
            self.out.append(Statement(self.title, self.under(), f"{above} {said}".strip() if self.items else said))
        lead = _lead(said, self.under(), self.in_a_plan())
        if bullet:
            self.items[-1][0] = _short(said)
        elif self.items:
            self.items[-1][1] = lead
        else:
            self.lead, self.listed = lead, False

    def row(self, table: dict) -> None:
        """The column names belong to every row: a new unit in the header changes what the row says."""
        cells = table["row"]
        if table["names"] is None and len(cells) == 2 and cells[0] and re.fullmatch(rf"{NUMBER}|{MONEY.pattern}.*", cells[1]):  # Markdown knows no table without names, so some write the first value there
            table["names"], table["under"] = ["", ""], self.under()
        if table["names"] is None:
            table["names"], table["under"] = self.names(cells), self.under()
            plans = {name.lower() for name in table["names"][1:] if name}
            if at := next((n for n, (_, words) in enumerate(self.path) if n and words.lower() in plans), 0):  # it compares the plan of this heading with others, so it is not about that plan
                last, self.path = self.path, self.path[:at]
                table["under"], self.path = self.under(), last
            return
        if not any(cells):
            return
        if table["names"][:1] != [""] and not cells[0]:  # an empty first cell stands for the one above it
            cells[0] = table["first"]
        table["first"] = cells[0]
        if len(cells) > 1 and cells[0] and len(set(cells)) == 1:  # one cell across the whole table is a heading for the rows below it
            table["group"] = _ended(cells[0])
            return
        said = [f"{name}: {cell}" if name else cell for name, cell in zip(table["names"], (c.rstrip(".") for c in cells), strict=False) if cell]
        if said and not any(table["names"]):  # no column names: the first cell names the row
            said = [": ".join(said[:2]), *said[2:]]
        if said:  # a single cell without a column name is on the page as it is
            self.out.append(Statement(self.title, table["under"], " ".join(x for x in (self.around(), table["group"], ". ".join(said) + ".") if x), row=any(table["names"]) or sum(map(bool, cells)) > 1))

    def names(self, cells: list[str]) -> list[str]:
        """A column called "Pro $12/mo" is the plan Pro, and its price is a line of its own. Else a new price would look like news in every row."""
        names = []
        for cell in cells:
            price = MONEY.search(cell)
            before, behind = (cell[: price.start()].strip(" (:;"), cell[price.end() :].strip()) if price else ("", "")
            if price and re.search(r"[a-zA-Z]", before) and kind_of(cell) != "price" and (not behind or QUALIFIES.match(behind) or cell[price.start() - 1] == "("):
                self.out.append(Statement(self.title, self.under(), f"{before}: {cell[price.start() :].strip(' ()')}", row=True))
                cell = before
            names.append(cell)
        return names


def _lead(said: str, under: str, in_card: bool) -> str:
    """What the sentence above a list says about each of its items: a condition, a denial, or for whom they hold. Nothing if it only says that a list comes, or repeats the heading."""
    if not said.endswith(":"):
        return ""
    if CONDITION.search(said):
        return said
    last = re.split(r"(?<=[.!?]) (?=[A-Z])", said)[-1]
    if DENIES.search(re.sub(r"\b(?:while|until|when|because|since|as long as)\b.*", "", re.sub(r".*\bbut\b ", "", last))):
        return last
    if has := HAS.fullmatch(last):
        return last if not NO_NAME.match(has[1]) and _says_more(has[1], under) else ""
    return last if not in_card and _is_name(last[:-1], under) else ""


def _is_name(words: str, under: str) -> bool:
    """Is this short line the name of what stands below it: a plan, or a kind of customer?"""
    return bool(FREE.fullmatch(words)) and "free" not in under.lower() or kind_of(words) == "label" and not NO_NAME.match(words) and not ASKS.match(words) and _says_more(words, under)


def _says_more(name: str, under: str) -> bool:
    """More than the heading above it does?"""
    return bool(set(re.findall(r"\w+", name.lower())) - set(re.findall(r"\w+", under.lower())) - FILLERS)


def _features_apart(parts: list[str]) -> list[list[str]]:
    """The short lines below the price of a plan are its features, and the first of them is no label of that price: "$29", "Phone support", "Daily backups".
    Words behind a price are its label only in a list of extras, where each price has some: "$5", "Extra seat", "$2", "Extra storage"."""
    blocks = _whole(parts)
    told = [(n, kind) for n, block in enumerate(blocks) if (kind := kind_of(block)) in ("price", "label")]
    prices = [n for n, (_, kind) in enumerate(told) if kind == "price"]
    if not prices or told[0][1] == "label" or prices[-1] + 1 == len(told) or len(prices) > 1 and all(told[n + 1][1] == "label" for n in prices):
        return [parts]
    first = next(at for at, kind in told if kind == "label")
    first -= first > 1 and bool(COUNT.fullmatch(blocks[first - 1]))  # "$9", "5", "Users"
    return [blocks[:first], blocks[first:]]


def _unescaped(words: str) -> str:
    return re.sub(r"\\([\\`*<>|~])", r"\1", words)


def _ended(words: str) -> str:
    return words if words.endswith((".", ":", ";", "!", "?")) else words + ":"


def _short(said: str) -> str:
    """What a bullet passes on to what stands inside it: its last sentence if that leads in, its label, or a first sentence short enough to be a name."""
    sentences = re.split(r"(?<=[.!?]) (?=[A-Z])", said)
    if said.endswith(":"):
        return sentences[-1]
    label = said.split(": ", 1)[0] if ": " in said else sentences[0]
    return label if len(label.split()) <= 10 else ""


def _words(tokens: list[Token] | None, tidied: bool = True) -> str:
    """One line of text as a reader sees it, without its marks."""
    out: list[str] = []
    struck, raised = 0, None
    for t in tokens or ():
        tag = re.match(r"<(/?)([a-zA-Z][\w.-]*)", t.content) if t.type == "html_inline" else None
        if t.type in ("s_open", "s_close") or tag and tag[2].lower() in STRUCK:
            struck = max(0, struck + (-1 if t.type == "s_close" or tag and tag[1] else 1))
        elif struck:
            continue
        elif tag and tag[2].lower() == "sup":
            if tag[1] and raised is not None:
                mark, out = "".join(out[raised:]), out[:raised]
                out.append(_raised(mark, "".join(out[-3:])))
            raised = None if tag[1] else len(out)
        elif tag:
            out.append(BREAK if tag[2].lower() == "br" else BLOCK if tag[2].lower() in BLOCKS else "")
        elif t.type in ("text", "code_inline"):
            out.append(t.content)
        elif t.type == "image":
            out.append(_words(t.children, tidied))
        elif t.type in ("softbreak", "hardbreak"):
            out.append(" " if t.type == "softbreak" else BREAK)
    said = _plain("".join(out))
    return tidy(said) if tidied else said


def _raised(mark: str, before: str) -> str:
    """A footnote mark is not a number and goes away. Other raised text stays: 1st, 10^6."""
    mark = mark.strip()
    if are_cents(mark, before):
        return f".{mark}"
    if re.search(r"(?<![\d.,])10$", before) and mark in ("6", "9", "12"):
        return "^" + mark
    if mark.startswith(("-", "\u2212")):
        return "^" + mark
    return "" if re.fullmatch(r"[\s\d,*†‡§¶()\[\]®™]*|\(?[a-z]\)?", mark) else mark


def _plain(text: str) -> str:
    """A break becomes a semicolon where two numbers or two points would otherwise run together."""

    def between(m: re.Match) -> str:
        before, after = m.string[max(0, m.start() - 1) : m.start()], m.string[m.end() : m.end() + 1]
        return "" if not before or not after else "; " if before not in ".,;:!?" and (BLOCK in m[0] or after.isdigit() or after in SIGNS and before.isdigit()) else " "

    text = re.sub(rf" ?(?:[{BREAK}{BLOCK}] ?)+", between, re.sub(r"\s+", " ", webpage.one_number(text)))
    return re.sub(r" (?=[,.;:)](?: |$))|(?<=\() ", "", text).strip()


class Unreadable(ValueError):
    """A page no person would write. Nothing is said about what stands on it."""


class _Html(HTMLParser):
    """Writes the main part of a web page as Markdown: headings, paragraphs, nested bullets, tables and code. Everything else on it is furniture."""

    def __init__(self, inside: str, waits: bool = True):
        super().__init__(convert_charrefs=True)
        self.inside, self.depth = inside, int(not inside or not waits)  # without a tag to wait for, it is a piece of HTML in a Markdown page, and may hold Markdown
        self.skip = SKIP - ({"header"} if inside in ("main", "article") else set())  # there it holds the title of the page
        self.skipped, self.code = 0, False
        self.out: list[str] = []
        self.text: list[str] = []  # what the block or the cell being read has said so far
        self.start = ""  # how that block begins: "## ", "- "
        self.lists: list[str] = []  # the lists we are inside, outermost first. A <dd> counts as a list inside its <dl>
        self.rows: list[list[tuple[str, int, int, bool]]] | None = None  # of the table being read: words, columns and rows covered, is it a name
        self.cell: tuple[int, int, bool] | None = None
        self.nested, self.names = 0, False  # tables inside a cell; inside <thead>
        self.bold_cells: set[tuple[int, int]] = set()  # the row and the place of each cell of the table that is all in bold
        self.bold, self.plain = 0, False  # inside <strong>; the block has words outside it
        self.head: tuple[int, list] = (0, [])  # a table of one row, which may hold the names for the next table, and how much had been written then

    def flush(self) -> None:
        said, self.text = "".join(self.text), []
        bold, self.plain = not self.plain and not self.start and not self.lists, False
        indent = "  " * len(self.lists)
        if self.code and said.strip():
            self.out.append("\n".join(f"{indent}{line}" for line in ["~~~~~", *said.strip("\n").split("\n"), "~~~~~"]))
        elif re.sub(r"</?\w+>|\s", "", said := re.sub(r"\s+", " ", said).strip()):  # a tag alone on its line would be read as HTML again, for ever
            said = f"**{said}**" if bold and re.fullmatch(r"\w[^<>]*[\w:)]", said) else said
            said = re.sub(r"^(\d{1,9})([.)])(?= |$)", r"\1\\\2", re.sub(r"^(?=[-+=:#])", r"\\", said))  # it only looks like Markdown
            self.out.append((indent[2:] if self.start.startswith("- ") else indent) + self.start + said)
        else:
            return  # nothing was said yet, so the next block still begins the bullet
        self.start = ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self.depth += tag == self.inside
        self.skipped += tag in self.skip or tag in STRUCK
        if not self.depth or self.skipped:
            return
        self.bold += tag in ("strong", "b")
        if self.cell and tag in ("td", "th", "tr") and not self.nested:
            self.end_cell()
        if self.cell:
            self.nested += tag == "table"
            self.text.append({"br": "<br>", "sup": "<sup>"}.get(tag, "<p>" if tag in BLOCKS else ""))
            return
        if tag in BLOCKS or tag in ("pre", "dl", "dt", "dd", "caption") or re.fullmatch(r"h[1-6]", tag):
            self.flush()
        if tag in ("dt", "dd") and self.lists and self.lists[-1] == "dd":  # it was not closed
            self.lists.pop()
        if tag == "table":
            self.rows = []
        elif tag == "thead":
            self.names = True
        elif tag == "tr" and self.rows is not None:
            self.rows.append([])
        elif tag in ("td", "th") and self.rows is not None:
            size = {k: int(v) for k, v in attrs if re.fullmatch(r"\d{1,3}", v or "")}
            self.rows = self.rows or [[]]
            self.cell = max(1, size.get("colspan", 1)), size.get("rowspan", 1) or 999, tag == "th" or self.names
            self.plain = False
        elif tag in ("ul", "ol", "dl", "dd"):
            self.lists.append(tag)
            if len(self.lists) > DEEPEST:  # each level costs more than the last, so a small page could keep us busy for a day
                raise Unreadable(f"The page has lists inside lists, more than {DEEPEST} deep.")
        if tag in ("li", "dt", "dd"):
            self.start = "- "
        elif re.fullmatch(r"h[1-6]", tag):
            self.start += "#" * int(tag[1]) + " "
        elif tag == "pre":
            self.code = True
        elif tag in ("br", "sup"):
            self.text.append("\n" if self.code else f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.inside:
            self.finish()
            self.depth -= 1
        if tag in self.skip or tag in STRUCK:
            self.skipped = max(0, self.skipped - 1)
        elif not self.depth or self.skipped:
            return
        elif tag in ("strong", "b"):
            self.bold = max(0, self.bold - 1)
        elif self.cell and self.nested:
            self.nested -= tag == "table"
            self.text.append("</sup>" if tag == "sup" else "<p>" if tag in BLOCKS else "")
        elif self.cell and tag in ("td", "th", "tr", "thead", "tbody", "table"):
            self.end_cell()
            self.end_table(tag)
        elif tag == "sup":
            self.text.append("</sup>")
        elif self.cell:
            self.text.append("<p>" if tag in BLOCKS else "")
        elif tag in BLOCKS or tag in ("pre", "dl", "dt", "dd", "thead") or re.fullmatch(r"h[1-6]", tag):
            self.end_table(tag)
            self.flush()
            self.code = self.code and tag != "pre"
            if tag in ("li", "dt", "dd") or tag[0] == "h":
                self.start = ""
            if tag in self.lists:
                del self.lists[len(self.lists) - 1 - self.lists[::-1].index(tag) :]

    def handle_data(self, data: str) -> None:
        if self.depth and not self.skipped:
            self.plain = self.plain or not self.bold and bool(data.strip())
            if not self.code:
                data = webpage.one_number(data)
                special = r"[\\`*\[\]<>|~]|(?<![a-zA-Z0-9])_|_(?![a-zA-Z0-9])|&(?=#?\w+;)" if self.inside else r"[<>]|&(?=#?\w+;)" + (r"|(?<!\\)\|" if self.cell else "")
                data = re.sub(special, r"\\\g<0>", data)
            self.text.append(data)

    def mark(self, sign: str) -> None:
        """Where the box of a plan begins and ends."""
        if self.depth and not self.cell and self.rows is None:
            self.flush()
            self.out.append(f"{'  ' * len(self.lists)}:::{re.sub(r'([\\`*<>|~])', r'\\\1', sign)}")

    def end_cell(self) -> None:
        said, self.text = re.sub(r"\s+", " ", "".join(self.text)), []
        words, (wide, high, name) = re.sub(r"^(?: |<p>|<br>)+|(?<![ >])(?: ?<(?:p|br)>)+ ?$", "", said).strip(), self.cell
        if words and not name and not self.plain:
            self.bold_cells.add((len(self.rows) - 1, len(self.rows[-1])))
        self.rows[-1].append((words, wide, high, name))
        self.cell = None

    def end_table(self, tag: str) -> None:
        self.names = self.names and tag not in ("thead", "table")
        if tag == "table" and self.rows is not None:
            self.flush()
            indent = "  " * len(self.lists)
            some_plain = {(n, at) for n, row in enumerate(self.rows) for at, cell in enumerate(row) if cell[0]} != self.bold_cells  # where all is bold, that marks nothing
            if some_plain and not any(words and name for row in self.rows for words, _, _, name in row):  # no cell is marked as a name, so bold letters are the mark
                self.rows = [[(*cell[:3], cell[3] or (n, at) in self.bold_cells) for at, cell in enumerate(row)] for n, row in enumerate(self.rows)]
            self.bold_cells = set()
            written, head = self.head
            wide = lambda row: sum(cell[1] for cell in row)  # noqa: E731
            if head and written == len(self.out) and self.rows and wide(head) == wide(self.rows[0]) and not all(cell[3] for cell in self.rows[0]):  # it stays in sight while one scrolls, so it is a table of its own
                self.out.pop()
                self.rows = [head, *self.rows]
            alone = self.rows[0] if len(self.rows) == 1 and not any(_is_value(cell[0]) for cell in self.rows[0]) else []
            if rows := _grid(self.rows):
                self.out.append("\n".join(f"{indent}| {' | '.join(row)} |" for row in rows))
                self.head = len(self.out), [(words, wide, 1, name) for words, wide, _, name in alone]
            self.rows = None

    def finish(self) -> None:
        if self.cell:
            self.end_cell()
        self.end_table("table")
        self.flush()


def _grid(rows: list[list[tuple[str, int, int, bool]]]) -> list[list[str]]:
    """A table with one cell for each place, its column names, and the line of dashes below them. A cell that covers several places stands in each."""
    grid, below = [], {}
    empty_head = False
    for row in rows:
        line: list[tuple[str, bool]] = []
        cells = iter(row)
        while len(line) < 60:  # wider tables are not for reading
            if (at := len(line)) in below:
                left, words, name = below.pop(at)
                line.append((words, name))
                below |= {at: (left - 1, words, name)} if left > 1 else {}
            elif cell := next(cells, None):
                words, wide, high, name = cell
                for place in range(at, min(60, at + wide)):
                    line.append((words, name))
                    below |= {place: (high - 1, words, name)} if high > 1 else {}
            else:
                break
        if any(words for words, _ in line):
            grid.append(line)
        elif not grid and line and all(name for _, name in line):  # Markdown knows no table without a head, so some leave it empty. Then the first row is a row like the others
            empty_head = True
    if not grid:
        return []
    width = max(map(len, grid))
    if len(grid) == 1 and _are_plans([words for words, _ in grid[0]]):  # the boxes of the plans beside each other. In one line it would be open which price is whose
        return [[""], ["---"], *([words] for words in dict.fromkeys(words for words, _ in grid[0]) if words)]
    grid = [line + [("", False)] * (width - len(line)) for line in grid]
    named = 0
    while named < len(grid) - 1 and any(name for _, name in grid[named]) and all(name or not words for words, name in grid[named]):
        if named and grid[named][0][0] not in ("", grid[0][0][0]):  # a row that has a name of its own, such as "Price", is no second line of column names
            break
        named += 1
    if not named and len(grid) > 1 and _begins_with_names(grid, empty_head):  # one row alone says something itself
        named = 1
    across = [line for line in grid[:named] if width > 1 and len(set(line)) == 1]  # one cell over all columns is a heading, not a name
    top = [line for line in grid[:named] if line not in across] or [[("", False)] * width]
    names = [" / ".join(dict.fromkeys(line[place][0] for line in top if line[place][0])) for place in range(width)]
    return [names, ["---"] * width, *([words for words, _ in line] for line in [*across, *grid[named:]])]


def _is_value(cell: str) -> bool:
    return bool(re.match(rf"(?i)(?:(?:up to|from|over|more than|at least|about|max\w*\.?) )?(?:[<>~+\u2264\u2265] ?)?(?:{NUMBER}|{MONEY.pattern})", cell)) and bool(amounts(cell))


def _settles(cell: str) -> bool:
    """Does the cell only make sense with the name of its column: a value, a yes, a no, or a price on request?"""
    return bool(_is_value(cell) or LIMIT.match(cell) or webpage.SAYS_YES.fullmatch(cell) or webpage.SAYS_NO.fullmatch(cell) or re.match(r"(?i)(?:contact|talk to|ask) ", cell))


def _are_plans(cells: list[str]) -> bool:
    """Do several cells hold a name and a price behind it, as in "Hobby $5 a month", and none a price alone?"""
    before = [re.sub(r"<\w+>", "", cell[: price.start()]) for cell in cells if (price := MONEY.search(cell))]
    return len(before) > 1 and all(re.search(r"[^\W\d_]{2}", words) for words in before)


# What names a column rather than says something: "Resource | Limit", "Max file size", "Price per month". No other word may stand before it, because "Setup | No fee" and "Billing | Flat rate" are facts
OF_WHICH = r"(?:(?:max(?:imum)?|min(?:imum)?|default|base|list|unit|file|total|usage|rate|monthly|yearly|annual|hourly|daily|included|number of) ){0,2}"
IN_WHAT = r"(?: (?:per|for|in|an?|/) ?\w+(?: \w+)?)?(?: ?\(.{1,30}\))?:?"
SAYS_WHAT = re.compile(rf"(?i){OF_WHICH}(?:price|pricing|cost|fee|charge|rate|limit|quota|allowance|default|value|amount|max(?:imum)?|min(?:imum)?|number|total|size|duration|meaning|description)s?{IN_WHAT}")
IS_COUNTED = re.compile(rf"(?i){OF_WHICH}(?:seat|user|member|project|replica|request|call|credit|storage|disk(?: space)?|memory|ram|v?cpu|bandwidth|traffic|retention)s?{IN_WHAT}")
A_THING = re.compile(r"(?i)(?:plan|tier|package|edition|feature|item|setting|option|parameter|variable|resource|endpoint|metric|what)(?: name)?s?:?")


def _names_two(first: list[str], below: list[str]) -> bool:
    """Do these two cells name their columns? In doubt they are a fact like the others: "Support | In the forum" above "Memory | 8 GB". A name read as a fact says too little, and a fact read as a name makes every row below it wrong."""
    thing, what = (re.sub(r"<\w+>", "", cell).strip() for cell in first)
    if not thing or _settles(what):
        return not thing
    return bool(SAYS_WHAT.fullmatch(what)) or bool(A_THING.fullmatch(thing) or IS_COUNTED.fullmatch(what)) and bool(below) and all(map(_settles, below))


def _begins_with_names(grid: list[list[tuple[str, bool]]], empty_head: bool = False) -> bool:
    """Is the first row the names of the columns, although it is not marked as that? Not if values stand in it, as in "Price | $10 per month" or "First 10,000 requests | Free", or a yes, a no or a whole sentence."""
    first, *rest = ([words for words, _ in line] for line in grid)
    if any(len(cell.split()) > webpage.LINE for cell in first) or any(re.fullmatch(r"(?i)\W*yes\W*|[\u2713\u2714\u2705]", cell) or webpage.SAYS_NO.fullmatch(cell) for cell in first[1:]):
        return False
    if _are_plans(first):
        return not all(map(_are_plans, rest))
    below = [cell for line in rest for cell in line[1:] if cell]
    if any(map(_is_value, first[1:])):  # "5 seats | 10 seats" above a price in every cell are names all the same
        return bool(below) and all(map(MONEY.search, below)) and not any(map(MONEY.search, first[1:]))
    if amounts(first[0]) and any(amounts(line[0]) for line in rest):
        return False
    if not empty_head and not any(name for line in grid for _, name in line):
        return len(first) != 2 or _names_two(first, below)
    # Only the first cell of each row is marked as a name. Then "Plan | Free | Pro" is known by what stands below it
    return not first[0] or not (grid[0][0][1] or empty_head) or len(first) > 2 and any(map(_settles, below))


def markdown(html: str, piece: bool = False) -> str:
    """A web page as Markdown. piece: a table or a few tags inside a page that is Markdown already."""
    if piece:
        parser = _Html("")
        parser.feed(html)
        parser.close()
        parser.finish()
        return "\n\n".join(parser.out) + "\n"
    return written(webpage.read(html))


def written(page: webpage.Read) -> str:
    """Two comments at the end say which amounts could be seen on the web page, so that anybody can tell later what the reader lost."""
    parser = _Html(page.inside or "html", bool(page.inside))
    for kind, words, attrs in page.events:
        if kind == "open":
            parser.handle_starttag(words, attrs)
        elif kind == "close":
            parser.handle_endtag(words)
        elif kind == "text":
            parser.handle_data(words)
        else:
            parser.mark(words)
    parser.finish()
    notes = [f"<!-- {note} {' | '.join(what)} -->" for note, what in ((SEEN, page.seen.values()), (CROSSED_OUT, page.old)) if what]
    return "\n\n".join([*parser.out, *notes]) + "\n"


SEEN, CROSSED_OUT = "putright saw these amounts:", "putright took these for old prices:"


@dataclass(frozen=True)
class Amounts:
    """How many of the different prices, limits and other numbers that a person can see on a page stand in its statements."""

    seen: int
    kept: int
    lost: tuple[str, ...]  # as they stand on the page
    old: tuple[str, ...]  # prices that are crossed out there, which no statement repeats

    def __str__(self) -> str:
        return f"amounts seen: {self.seen}, kept: {self.kept}" + (f". Taken for prices from before a sale, and left out: {', '.join(self.old)}" if self.old else "")

    def warning(self) -> str:
        """For the person who set the page up. Nothing if every amount was kept."""
        if not self.lost:
            return ""
        named = ", ".join(self.lost[:8]) + (f" and {len(self.lost) - 8} more" if len(self.lost) > 8 else "")
        stand, them = ("stands", "it") if len(self.lost) == 1 else ("stand", "them")
        return f"{len(self.lost)} of the {self.seen} different amounts on the page {stand} in no statement: {named}. No answer can be checked against {them}."


def counted(text: str, folder: Path = Path()) -> Amounts:
    noted = {note: m[1].split(" | ") for note in (SEEN, CROSSED_OUT) if (m := re.search(rf"<!-- {note} (.*?) -->", text))}
    kept = amounts(str(s) for s in _cut(text, folder))
    if SEEN in noted:
        seen, old = amounts(noted[SEEN]), noted.get(CROSSED_OUT, [])
    else:
        said = _all_of_it(PARSER.parse(_prepared(text[head.end() if (head := HEAD.match(text)) else 0 :])))
        seen, old = amounts(said), [price for words in said for price in old_prices(words)]
    lost = tuple(words for amount, words in seen.items() if amount not in kept)
    return Amounts(len(seen), len(seen) - len(lost), lost, tuple(dict.fromkeys(old)))


def _all_of_it(tokens: list[Token]) -> list[str]:
    """Every text of a Markdown page, whether the reader makes a statement of it or not."""
    out: list[str] = []
    for t in tokens:
        if t.type == "html_block":
            out += _all_of_it(PARSER.parse(markdown(re.sub(f"{MARK}.*", "", t.content), piece=True)))
        elif t.type in ("inline", "fence", "code_block") and not t.content.startswith(MARK):
            words = re.sub(f"[{BREAK}{BLOCK}]", " ", _words(t.children, tidied=False)) if t.type == "inline" else t.content
            if out and re.search(rf"(?:^|\s)[{SIGNS}]$", out[-1]):  # the sign of a price and its number may be two blocks
                words = out.pop() + words
            out.append(words)
    return out
