"""Published pages, cut into statements: a sentence group, a bullet with its heading, or a table row with its column names.

A service is a folder. It holds service.json, and one folder of Markdown files for each day on which the pages changed (2025-01-21 or 2025.1.21).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from html import unescape
from pathlib import Path

from .fact_gate import Names


@dataclass(frozen=True)
class Statement:
    page: str  # the page's title
    under: str  # the heading it stands under
    text: str

    def __str__(self) -> str:
        return f"{self.under}: {self.text}" if self.under and self.under != self.page else self.text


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
        return _read(next((d for d in (self.folder / self.version, self.folder / day_of(self.version)) if d.is_dir()), self.folder / self.version))

    def missing(self, lines: list[dict]) -> list[dict]:
        """The statements among these that this version no longer makes. The page may have been renamed, so only heading and text count."""
        here = {(s.under, s.text) for s in self.statements()}
        return [line for line in lines if (line["under"], line["text"]) not in here]


def day_of(version: str) -> str:
    """2025.1.21 is 2025-01-21."""
    parts = version.split(".")
    return "{}-{:0>2}-{:0>2}".format(*parts) if len(parts) == 3 else version


def service(folder: Path) -> dict:
    """What service.json says, and the versions of the pages, oldest first."""
    about = json.loads((folder / "service.json").read_text(encoding="utf-8"))
    days = {".".join(str(int(n)) for n in re.split(r"[.-]", d.name)): d for d in folder.iterdir() if d.is_dir() and re.fullmatch(r"\d{4}-\d\d-\d\d|\d{4}\.\d{1,2}\.\d{1,2}", d.name)}
    versions = sorted(days, key=day_of)
    if not versions:
        raise ValueError(f"{folder} holds no folder named after a day, such as 2025-01-21")
    return {"name": about["name"], "example": about.get("example", ""), "releases": {v: day_of(v) for v in versions}, "names": Names.of(about.get("words", {})), "live": bool(about.get("sources"))}


# A sentence that ends in a colon and holds a day, a number or a condition belongs to every item of the list below it.
CONDITION = re.compile(r"\d|^(?:if|when|while|on|with|without|starting|from|until|before|after|only|unless)\b|^for (?!(?:more|further|details|help|example|information)\b)", re.I)


def _plain(text: str) -> str:
    text = re.sub(r"\{\{.*?\}\}|\[\^[\w-]+\]:?|<sup>\s*[\d*†]+\s*</sup>", "", unescape(unescape(text)))  # a footnote mark is not a number
    text = re.sub(r"\s*<br ?/?>\s*(?=\d)", "; ", text)
    text = re.sub(r"</?[a-zA-Z][\w-]*(?:\s[^<>]*)?/?>", " ", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # a link becomes its words
    return re.sub(r"\s+(?=[,.;:)]( |$))|(?<=\()\s+", "", re.sub(r"\s+", " ", text.replace("**", "").replace("`", ""))).strip()


@lru_cache(maxsize=64)
def _read(folder: Path) -> tuple[Statement, ...]:
    found: dict[Statement, None] = {}
    for file in sorted(f for f in folder.glob("*.md") if f.stem != "notice"):  # a notice is read where a page includes it
        found |= dict.fromkeys(_cut(file.read_text(encoding="utf-8"), folder))
    return tuple(found)


def _cut(text: str, folder: Path) -> list[Statement]:
    head = re.match(r"---\n(.*?)\n?---\n", text, re.S)
    title = re.search(r"(?m)^title: *(.+)$", head[1]) if head else None
    title, tab, heading, lead, item, code = title[1].strip().strip('"') if title else "", "", "", "", False, False
    out, rows, block = [], [], []
    where = lambda: " / ".join(x for x in (tab, heading) if x) or title  # noqa: E731
    body = re.sub(r"\{\{[<%] *include \"([\w.-]+)\" *[>%]\}\}", lambda m: "\n\nNotice.\n\n" + _notice(folder, m[1]) + "\n\n", text[head.end() if head else 0 :])

    def close() -> None:
        nonlocal lead, item
        said = _plain(" ".join(block))
        block.clear()
        if len(said.split()) > 2 or item and re.search(r"\d", said):
            out.append(Statement(title, where(), f"{lead} {said}" if item and lead else said))
        if said and not item:  # "Starting April 1, you have these limits:" is a condition of every item below it
            lead = said if said.endswith(":") and CONDITION.search(said) else ""
        item = False

    for line in [*body.splitlines(), ""]:
        bare = re.sub(r"^> ?", "", line).strip()
        if bare.startswith(("```", "~~~", ":::")):
            close()
            code = not code and not bare.startswith(":::")
            lead = "" if bare.startswith(":::") else lead
            continue
        if code:  # a comment in a sample is not a heading
            block.append(bare)
            continue
        if bare.startswith("|"):
            close()
            cells = [_plain(c) for c in bare.strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            rows.append(cells)
            if len(rows) > 1:  # the column names belong to every row: a new unit in the header changes what the row says
                row = ". ".join(f"{k}: {v}" for k, v in zip(rows[0], cells, strict=False)) + "."
                out.append(Statement(title, where(), f"{lead} {row}" if lead else row))
            continue
        rows = []
        if named := re.search(r"\{\{< *tab name=\"([^\"]+)\"", bare):
            close()
            tab, heading, lead = named[1], "", ""
        elif bare.startswith("#"):
            close()
            heading, lead = _plain(re.sub(r"\{#[\w-]+\}\s*$", "", bare.lstrip("# "))), ""
        elif not bare or bare.startswith(("[!", "{{")):
            close()
        elif re.match(r"([-*]|\d+\.) ", bare):
            close()
            item = True
            block.append(re.sub(r"^([-*]|\d+\.) +", "", bare))
        else:
            block.append(bare)
    return out


def _notice(folder: Path, name: str) -> str:
    file = folder / "notice.md"
    return file.read_text(encoding="utf-8").split("---")[-1] if name == "hub-limits.md" and file.exists() else ""
