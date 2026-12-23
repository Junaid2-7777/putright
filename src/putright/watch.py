"""Look at the live pages of a service, and keep a new version when what they say has changed.

service.json may hold "sources": {"pulls.md": "https://docs.docker.com/docker-hub/usage/pulls.md"}. Every look starts from a copy of the newest version.
Only the pages that came back are replaced, so a page that is down for an hour never looks like a page that says nothing.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from .pages import Pages, _read, day_of, service

LARGEST, LEAST_SHARE = 5_000_000, 0.5
SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "button", "form", "template", "iframe", "select"}
BLOCKS = {"p", "div", "section", "ul", "ol", "table", "blockquote", "dl", "dt", "dd", "figure", "main", "article", "details", "summary"}


class TooShort(Exception):
    """The page came back with far less on it. It may be a fault, or a page that was cleaned up."""


class NoPage(Exception):
    """The page could not be read. This says nothing about whether it has changed."""


@dataclass(frozen=True)
class Look:
    version: str  # the new version, or "" if the pages still say the same
    gone: int
    new: int
    failed: dict[str, str]  # {file: why its page could not be read}
    short: tuple[str, ...] = ()  # those that came back much shorter. A person may say that this is right


class _Markdown(HTMLParser):
    """Headings, paragraphs, bullets and tables of the main part of a page. Everything else on it is furniture."""

    def __init__(self, inside: str):
        super().__init__(convert_charrefs=True)
        self.inside, self.depth, self.skipped, self.out, self.row, self.cell, self.columns = inside, 0, 0, [], None, None, 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == self.inside:
            self.depth += 1
        if tag in SKIP:
            self.skipped += 1
        if not self.depth or self.skipped:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.out.append(f"\n\n{'#' * int(tag[1])} ")
        elif tag == "li":
            self.out.append("\n\n- ")
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
        elif tag == "table":
            self.columns = 0
        if tag in BLOCKS and self.cell is None and not (tag in ("p", "div") and self.out and self.out[-1].endswith("- ")):
            self.out.append("\n\n")
        elif tag == "br":
            self.write(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.inside:
            self.depth -= 1
        if tag in SKIP:
            self.skipped = max(0, self.skipped - 1)
        elif not self.depth or self.skipped:
            return
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip().replace("|", "/"))
            self.cell = None
        elif tag == "tr" and self.row:
            self.out.append(f"{'' if self.columns else chr(10)}\n| {' | '.join(self.row)} |" + ("" if self.columns else "\n|" + "---|" * len(self.row)))
            self.columns, self.row = len(self.row), None
        elif re.fullmatch(r"h[1-6]|li|table|p", tag) and self.cell is None:
            self.out.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self.depth and not self.skipped:
            self.write(data)

    def write(self, text: str) -> None:
        if self.cell is not None:
            self.cell.append(text)
        elif text.strip() or (self.out and not self.out[-1].endswith(("\n", " "))):
            self.out.append(re.sub(r"\s+", " ", text))


def markdown(html: str) -> str:
    inside = next((t for t in ("main", "article", "body") if re.search(rf"<{t}[\s>]", html, re.I)), "html")
    parser = _Markdown(inside)
    parser.feed(html)
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.out)).strip() + "\n"


def fetch(url: str) -> str:
    import httpx

    if not url.startswith(("https://", "http://")):
        raise NoPage("The address must start with https://")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=20, headers={"accept": "text/markdown, text/html;q=0.8, text/plain;q=0.5", "user-agent": "putright"}) as reply:
            if reply.status_code != 200:
                raise NoPage(f"The page answered with {reply.status_code}.")
            body = b""
            for part in reply.iter_bytes():
                body += part
                if len(body) > LARGEST:
                    raise NoPage("The page is larger than 5 MB.")
            text, kind = body.decode(reply.encoding or "utf-8", errors="replace"), reply.headers.get("content-type", "")
    except httpx.HTTPError as error:
        raise NoPage(f"The page could not be reached: {type(error).__name__}.") from error
    return markdown(text) if "html" in kind or re.match(r"\s*<(?:!doctype|html)", text, re.I) else text


def look(folder: Path, today: date, get=fetch, again: bool = False, accept: tuple[str, ...] = ()) -> Look:
    """Read every source once. Keeps a folder named after today only if a statement went or came.
    again: today's version is not in use yet, so it may be made anew. accept: files that a person says are right although they got much shorter."""
    sources = json.loads((folder / "service.json").read_text(encoding="utf-8")).get("sources", {})
    if not sources:
        raise NoPage("service.json names no sources.")
    versions = list(service(folder)["releases"])
    if again and len(versions) > 1 and day_of(versions[-1]) == today.isoformat():
        versions.pop()
    newest = versions[-1]
    before = Pages("", folder, newest)
    if day_of(newest) >= today.isoformat():
        raise NoPage(f"There is a version of {day_of(newest)} already. A day has one version.")
    old_folder = next(d for d in (folder / newest, folder / day_of(newest)) if d.is_dir())
    new_folder, draft = folder / today.isoformat(), folder / f".{today.isoformat()}"
    shutil.rmtree(draft, ignore_errors=True)
    shutil.copytree(old_folder, draft)
    failed, short = {}, []
    try:
        for name, url in sources.items():
            if not re.fullmatch(r"[\w-]+\.md", name):
                raise NoPage(f"{name!r} is not a plain file name that ends in .md.")
            try:
                text = get(url)
                had = _count(draft / name)
                (draft / name).write_text(text, encoding="utf-8", newline="\n")
                _read.cache_clear()
                if (has := _count(draft / name)) < 1:
                    raise NoPage("The page came back with nothing on it.")
                if has < had * LEAST_SHARE and name not in accept:
                    short.append(name)
                    raise TooShort(f"The page came back with {has} statements where it had {had}. That can be a fault, so a person has to say that it is right.")
            except (NoPage, TooShort) as problem:
                failed[name] = str(problem)
                if (old_folder / name).exists():
                    shutil.copyfile(old_folder / name, draft / name)
                else:
                    (draft / name).unlink(missing_ok=True)
        _read.cache_clear()
        old, new = ({(s.under, s.text) for s in found} for found in (before.statements(), _read(draft)))
        shutil.rmtree(new_folder, ignore_errors=True)  # there is one only if it is made anew
        if old == new:
            return Look("", 0, 0, failed, tuple(short))
        draft.rename(new_folder)
        return Look(list(service(folder)["releases"])[-1], len(old - new), len(new - old), failed, tuple(short))
    finally:
        shutil.rmtree(draft, ignore_errors=True)
        _read.cache_clear()


def _count(file: Path) -> int:
    from .pages import _cut

    return len(_cut(file.read_text(encoding="utf-8"), file.parent)) if file.exists() else 0
