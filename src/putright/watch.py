"""Look at the live pages of a service, and keep a new version when what they say has changed.

service.json may hold "sources": {"pulls.md": "https://docs.docker.com/docker-hub/usage/pulls.md"}.
A page that is down for an hour never looks like a page that says nothing: its last copy is carried over into the new version,
and carried.json there says from which day it is.
So one dead page does not hold back the news from the others, and a letter can still say on which day each page was read.
A page that came back very different is another matter: it did change, so the new version waits until a person has looked at it.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import shutil
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Thread

import httpx

from . import webpage
from .amounts import amounts
from .pages import (
    CARRIED,
    CROSSED_OUT,
    SEEN,
    Amounts,
    Unreadable,
    _cut,
    _read,
    carried,
    counted,
    day_of,
    folder_of,
    service,
    written,
)

LARGEST, SECONDS, HOPS = 5_000_000, 30, 5  # what one page may take: bytes, time in all, and addresses it may send us on to
NAT64 = ipaddress.ip_network("64:ff9b::/96")
INSIDE = [ipaddress.ip_network(n) for n in ("168.63.129.16/32", "fec0::/10", "::/96")]  # Azure's own service, and two old kinds of private address that count as public
TEXT = {"text/html", "application/xhtml+xml", "text/markdown", "text/x-markdown", "text/plain"}
WHY = {401: " It is not open to everybody.", 403: " The site does not let a program read it.", 404: " There is no page at this address.",
       410: " The page was taken away.", 429: " The site asks for a pause."}  # fmt: skip
LEAST_SHARE, LEAST_KEPT = 0.5, 0.1  # a page with fewer statements or amounts than half, or that keeps fewer than a tenth of the old ones, waits for a person
GONE = re.compile(r"answered with (?:404|410)")
FEW = 4  # with fewer amounts than this, half of them says nothing


class TooShort(Exception):
    """The page came back with far less on it, or with other things. It may be a fault, or a page that was written anew."""


class NoPage(Exception):
    """The page could not be read. This says nothing about whether it has changed."""


@dataclass(frozen=True)
class Look:
    version: str  # the new version, or "" if none was kept
    gone: int  # with no version, these wait for a person who looks at a page in `short`
    new: int
    failed: dict[str, str]  # {file: why its page could not be read}
    short: tuple[str, ...] = ()  # those that came back much shorter, or with almost nothing they said before. A person may say that this is right
    notes: tuple[str, ...] = ()  # what happened, in sentences for the log. The first one says whether the pages have changed
    problems: tuple[str, ...] = ()  # and what went wrong
    kept: dict[str, str] = field(default_factory=dict)  # {file: the day of the copy that stands in for a page that was not read}


def fetch(url: str) -> str:
    """The page at a public address, as Markdown. It never takes longer than SECONDS, however slowly the other side sends."""
    said: list[str | Exception] = []
    with httpx.Client(timeout=20, trust_env=False, verify=httpx.create_ssl_context(), headers={"accept": "text/markdown, text/html;q=0.8, text/plain;q=0.5", "accept-encoding": "identity", "user-agent": "putright"}) as web:

        def read() -> None:
            try:
                said.append(_download(web, url))
            except Exception as error:
                said.append(error)

        reader = Thread(target=read, daemon=True)
        reader.start()
        reader.join(SECONDS)
        late = not said  # leaving this block closes the connection, and the reader then ends with an error
    if late:
        raise NoPage(f"The page took longer than {SECONDS} seconds.")
    if isinstance(said[0], (httpx.HTTPError, httpx.InvalidURL, OSError, UnicodeError)):
        raise NoPage(f"The page could not be reached: {type(said[0]).__name__}.") from said[0]
    if isinstance(said[0], Exception):
        raise said[0]
    return said[0]


def _download(web: httpx.Client, address: str) -> str:
    until = time.monotonic() + SECONDS
    for _ in range(HOPS + 1):
        url = httpx.URL(address)
        if url.scheme not in ("https", "http") or not url.host:
            raise NoPage("The address must start with https://")
        # We connect to the very number that was checked, so the name cannot mean another machine a moment later.
        there = url.copy_with(host=_public(url.host, url.port or (443 if url.scheme == "https" else 80)))
        with web.stream("GET", there, headers={"host": url.netloc.decode()}, extensions={"sni_hostname": url.host}) as reply:
            if reply.has_redirect_location:
                address = str(url.join(reply.headers["location"]))
                continue
            if reply.status_code != 200:
                raise NoPage(f"The page answered with {reply.status_code}.{WHY.get(reply.status_code, '')}")
            if reply.headers.get("content-encoding", "identity").lower() != "identity":  # a few hundred bytes can unpack to gigabytes, and we asked for none of it
                raise NoPage("The page came back packed, although we asked for it as it is.")
            body = bytearray()
            for part in reply.iter_bytes():
                body += part
                if len(body) > LARGEST:
                    raise NoPage("The page is larger than 5 MB.")
                if time.monotonic() > until:
                    raise NoPage(f"The page took longer than {SECONDS} seconds.")
            kind = reply.headers.get("content-type", "").split(";")[0].strip().lower()
            _refuse(kind, bytes(body[:1000]))
            text = _decoded(bytes(body), reply.charset_encoding)
            if "html" in kind or re.match(r"\s*(?:<!--.{0,500}?-->\s*)?<(?:!doctype|html)", text, re.I | re.S):
                if why := (page := webpage.read(text)).no_source():
                    raise NoPage(why)
                return written(page)
            return re.sub(rf"<!-- (?:{SEEN}|{CROSSED_OUT})", "<!-- ", text)  # only we may say what we saw
    raise NoPage(f"The page sent us on more than {HOPS} times.")


def _decoded(body: bytes, said: str | None) -> str:
    """The letters of a page. Older pages say only in their own first lines how they are written, and read in the wrong way a price in euros loses its sign."""
    named = re.search(rb"""<meta[^>]{0,200}?charset=["']?([\w-]{1,40})""", body[:2048], re.I)
    for letters in (said, named and named[1].decode("ascii"), "utf-8", "cp1252"):
        try:
            return body.decode(letters) if letters else body.decode("utf-8")
        except (UnicodeError, LookupError):
            continue
    return body.decode("utf-8", errors="replace")


def _refuse(kind: str, start: bytes) -> None:
    """Only text can be a source. Some servers send a page of text without saying what it is, so then its first bytes decide."""
    if kind == "application/pdf" or start.lstrip()[:5] == b"%PDF-":
        raise NoPage("This is a PDF, and Putright reads web pages. Give the address of a web page that says the same.")
    if kind not in TEXT and (kind not in ("", "application/octet-stream") or b"\0" in start):
        raise NoPage(f"This is no web page: the site sent {kind or 'a file'}. Give the address of a web page or of a Markdown file.")


def _public(host: str, port: int) -> str:
    """The number behind a name. Pages of a service are public, so an address inside this computer or this network is refused."""
    numbers = [found[4][0].split("%")[0] for found in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    for number in numbers:
        address = ipaddress.ip_address(number)
        inside = [address]  # some IPv6 numbers carry an IPv4 number, and lead there
        if address.version == 6:
            inside += filter(None, (address.ipv4_mapped, address.sixtofour, ipaddress.ip_address(address.packed[-4:]) if address in NAT64 else None))
        if any(not one.is_global or one.is_multicast or any(one in net for net in INSIDE if net.version == one.version) for one in inside):
            raise NoPage("The address leads to this computer or to a private network, so it was not read.")
    return min(numbers, key=lambda number: ":" in number)  # not every network carries IPv6


def look(folder: Path, today: date, get=fetch, again: bool = False, accept: tuple[str, ...] = (), at: str = "") -> Look:
    """Read every source once. Keeps a new version only if a statement went or came, or if a page was read for the first time.
    again: the newest version is of today and not in use yet, so it may be made anew.
    accept: files that a person says are right although they got much shorter or say other things.
    at: the time as "1530", for the name of a second version on one day."""
    sources = json.loads((folder / "service.json").read_text(encoding="utf-8")).get("sources", {})
    if not sources:
        raise NoPage("service.json names no sources.")
    if wrong := next((name for name in sources if not re.fullmatch(r"[\w-]+\.md", name)), ""):
        raise NoPage(f"{wrong!r} is not a plain file name that ends in .md.")
    versions = list(service(folder)["releases"])
    unused = versions.pop() if again and len(versions) > 1 and day_of(versions[-1]) == today.isoformat() else ""
    old_folder = folder_of(folder, versions[-1])
    new_folder = folder_of(folder, unused) if unused else folder / _named(versions[-1], today, at)
    draft = folder / f".{new_folder.name}"
    shutil.rmtree(draft, ignore_errors=True)
    draft.mkdir()
    page = _Reading(draft, old_folder, new_folder if unused else old_folder, today.isoformat())
    try:
        for name, url in sources.items():
            page.read(name, lambda url=url: get(url), name in accept)
        return page.done(new_folder, unused)
    finally:
        shutil.rmtree(draft, ignore_errors=True)
        _read.cache_clear()


async def keep_looking(look_now: Callable[[], Awaitable[None]], busy: Callable[[], bool], log: Callable[[str, str], None], hours: float, pause: float = 2) -> None:
    """The first look comes as soon as the past answers have been read, for a page may have changed while nobody was looking.
    Every other one waits for its turn in the same way."""
    while True:
        while busy():
            await asyncio.sleep(pause)
        try:
            await look_now()
        except NoPage as why:
            log("looked", f"The live pages were not read. {why}")
        except Exception as error:  # the next look must still happen
            log("error", f"The look at the live pages failed: {type(error).__name__}: {str(error)[:200]}")
        await asyncio.sleep(hours * 3600)


def _named(newest: str, today: date, at: str) -> str:
    """The first version of a day is called after the day, and a later one after the time as well."""
    if day_of(newest) < today.isoformat():
        return today.isoformat()
    if day_of(newest) > today.isoformat():
        raise NoPage(f"There is a version of {day_of(newest)} already, and that day is still to come. Look at the clock of this computer, or at the name of that folder.")
    last = (newest.split(".") + ["0000"])[3]
    hour, minute = divmod(int(last[:2]) * 60 + int(last[2:]) + 1, 60)
    if hour > 23:
        raise NoPage("The last version of this day is there already. Look again in a minute.")
    return f"{today.isoformat()}-{max(at or f'{datetime.now(UTC):%H%M}', f'{hour:02}{minute:02}')}"


class _Reading:
    """One look, page by page. A page that cannot be read says nothing about the others: its last copy stands in for it, together with the day on which that was read."""

    def __init__(self, draft: Path, old: Path, last: Path, today: str):
        self.draft, self.old, self.last, self.today = draft, old, last, today  # last: what a look earlier today brought is not lost when a page is down now
        self.before: set[tuple[str, str]] = set()  # the statements of the pages that have an older copy, as they were and as they are
        self.after: set[tuple[str, str]] = set()
        self.first: dict[str, int] = {}  # pages without an older copy, and how many statements they make. They say nothing about a change
        self.counts: dict[str, Amounts] = {}
        self.fell: dict[str, tuple[int, int]] = {}  # how many different amounts the statements of a page held at the last look, and hold now
        self.failed: dict[str, str] = {}
        self.short: list[str] = []
        self.kept: dict[str, str] = {}  # {file: the day of the copy that stands in for it}

    def read(self, name: str, get: Callable[[], str], accepted: bool) -> None:
        old = self.lines(self.old / name)
        try:
            text = get()
            (self.draft / name).write_text(text, encoding="utf-8", newline="\n")
            lines = self.lines(self.draft / name)
            if not lines:
                raise NoPage("The page came back with nothing on it.")
            count = counted(text, self.draft)
            if (odd := _odd({s for _, s in old}, {s for _, s in lines}, count, self.count(self.old / name))) and not accepted:
                self.short.append(name)
                raise TooShort(f"{odd} That can be a fault, so a person has to say that it is right.")
            self.counts[name] = count
            self.fell[name] = len(amounts(s for _, s in old)), len(amounts(s for _, s in lines))
        except Exception as problem:  # a fault of ours in one page is no reason to keep the news of the others back
            self.failed[name] = str(problem) if isinstance(problem, (NoPage, TooShort, Unreadable)) else f"The page could not be read ({type(problem).__name__})."
            (self.draft / name).unlink(missing_ok=True)
            if not (copy := next((f for f in (self.last / name, self.old / name) if f.exists()), None)):
                return
            shutil.copyfile(copy, self.draft / name)
            self.kept[name] = carried(copy.parent).get(name) or day_of(copy.parent.name.replace("-", "."))
            lines = self.lines(self.draft / name)
        if (self.old / name).exists():
            self.before |= old
            self.after |= lines
        else:
            self.first[name] = len(lines)

    def lines(self, file: Path) -> set[tuple[str, str]]:
        """A notice that is included from another file is left out: nobody reads that file any more."""
        return {(s.under, s.text) for s in _cut(file.read_text(encoding="utf-8"), self.draft)} if file.exists() else set()

    def count(self, file: Path) -> Amounts | None:
        return counted(file.read_text(encoding="utf-8"), self.draft) if file.exists() else None

    def done(self, new_folder: Path, unused: str) -> Look:
        older = {name: day for name, day in self.kept.items() if day != self.today}
        if older:
            (self.draft / CARRIED).write_text(json.dumps(older, indent=1) + "\n", encoding="utf-8", newline="\n")
        _read.cache_clear()
        now = {(s.under, s.text) for s in _read(self.draft)}
        gone, new = len(self.before - now), len(self.after - self.before)
        same = bool(unused) and now == {(s.under, s.text) for s in _read(new_folder)}  # as at the last look, which nobody has acted on yet
        waiting = [name for name in self.short if self.kept.get(name, self.today) != self.today]
        version, notes = "", [self.said(gone, new, same), *self.news(), *_told(self.counts), *self.shrunk()]
        if (gone or new or self.first) and waiting:  # that page did change, so its old copy beside the new ones could say the opposite of them
            notes.insert(1, f"No new version is kept until a person has looked at {' and '.join(waiting)}.")
        else:
            shutil.rmtree(new_folder, ignore_errors=True)  # there is one only if it is made anew
            if gone or new or self.first:
                self.draft.rename(new_folder)
                version = list(service(new_folder.parent)["releases"])[-1]
        return Look(version, gone, new, self.failed, tuple(self.short), tuple(notes), self.problems(), self.kept)

    def said(self, gone: int, new: int, same: bool) -> str:
        """The log says that the pages have changed only if one was read, and only once."""
        if not self.counts:
            return "None of the live pages could be read, so nobody knows whether they say something else now."
        if (gone or new) and not same:
            return f"The live pages have changed. Statements gone: {gone}, new: {new}."
        return f"The live pages{' that could be read' if self.failed else ''} say the same as {'at the last look' if same else 'before'}."

    def news(self) -> list[str]:
        return [f"{name} was read for the first time. Its statements ({n}) do not count as a change." for name, n in self.first.items() if name in self.counts]

    def shrunk(self) -> list[str]:
        """"12 of 12 read" sounds well, also if there were 24 the last time."""
        return [f"{name}: The number of different amounts in its statements fell from {before} to {now}." for name, (before, now) in self.fell.items() if now < before]

    def problems(self) -> tuple[str, ...]:
        kept = {name: f"Its copy of {date.fromisoformat(day).day} {date.fromisoformat(day):%B %Y} is kept" for name, day in self.kept.items()}
        gone = ", and answers are still held against it. If the page is gone for good, take it out of service.json, and the next version is made without it"
        return tuple(f"{name}: {why} {kept.get(name, 'There is no older copy of it')}{gone if name in kept and GONE.search(why) else ''}." for name, why in self.failed.items())


def _odd(had: set[str], has: set[str], count: Amounts, last: Amounts | None) -> str:
    """What is strange about a page, compared with its last copy, or nothing."""
    if len(has) < len(had) * LEAST_SHARE or len(had) >= FEW and len(has) == len(had) * LEAST_SHARE:
        return f"The page had {len(had)} statements, and now it has {len(has)}."
    if len(had) >= 3 and len(has & had) < len(had) * LEAST_KEPT:
        return f"The page came back with {len(has & had)} of the {len(had)} statements it had."
    before, now = len(amounts(had)), len(amounts(has))
    if before >= FEW and now < before * LEAST_SHARE or before and not now:
        return f"The page held {before} different amount{'s' * (before > 1)}, and now it holds {now or 'none'}."
    usual = last.kept / last.seen if last and last.seen else 1  # a page that never gave all of its amounts is not new each time
    if count.seen >= FEW and count.kept < count.seen * usual * LEAST_SHARE:
        return f"Only {count.kept} of the {count.seen} different amounts on the page could be read."
    return ""


def _told(counts: dict[str, Amounts]) -> tuple[str, ...]:
    """Whether each page was read whole. A price that the reader lost would look like a price that is not there."""
    whole = [f"{name} {c.kept} of {c.seen}" for name, c in counts.items() if not c.lost]
    old = [f"{name}: Taken for prices from before a sale, and left out: {', '.join(c.old)}." for name, c in counts.items() if c.old]
    return (*([f"Different amounts read: {', '.join(whole)}."] if whole else []), *(f"{name}: {warning}" for name, c in counts.items() if (warning := c.warning())), *old)
