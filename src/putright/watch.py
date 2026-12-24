"""Look at the live pages of a service, and keep a new version when what they say has changed.

service.json may hold "sources": {"pulls.md": "https://docs.docker.com/docker-hub/usage/pulls.md"}. Every look starts from a copy of the newest version.
Only the pages that came back are replaced, so a page that is down for an hour never looks like a page that says nothing.
A new version says how the pages stood on its day, so it holds only pages that were read on that day. If another page has changed while one is down, the new version waits.
"""
from __future__ import annotations

import ipaddress
import json
import re
import shutil
import socket
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from threading import Thread

import httpx

from . import webpage
from .amounts import amounts
from .pages import CROSSED_OUT, SEEN, Amounts, Unreadable, _cut, _read, counted, day_of, service, written

LARGEST, SECONDS, HOPS = 5_000_000, 30, 5  # what one page may take: bytes, time in all, and addresses it may send us on to
NAT64 = ipaddress.ip_network("64:ff9b::/96")
INSIDE = [ipaddress.ip_network(n) for n in ("168.63.129.16/32", "fec0::/10", "::/96")]  # Azure's own service, and two old kinds of private address that count as public
TEXT = {"text/html", "application/xhtml+xml", "text/markdown", "text/x-markdown", "text/plain"}
WHY = {401: " It is not open to everybody.", 403: " The site does not let a program read it.", 404: " There is no page at this address.", 410: " The page was taken away.", 429: " The site asks for a pause."}
LEAST_SHARE, LEAST_KEPT = 0.5, 0.1  # a page with fewer statements or amounts than half, or that keeps fewer than a tenth of the old ones, waits for a person
FEW = 4  # with fewer amounts than this, half of them says nothing


class TooShort(Exception):
    """The page came back with far less on it, or with other things. It may be a fault, or a page that was written anew."""


class NoPage(Exception):
    """The page could not be read. This says nothing about whether it has changed."""


@dataclass(frozen=True)
class Look:
    version: str  # the new version, or "" if none was kept
    gone: int  # without a new version: 0 and 0 if the pages still say the same, and more if one of them has to be read first
    new: int
    failed: dict[str, str]  # {file: why its page could not be read}
    short: tuple[str, ...] = ()  # those that came back much shorter, or with almost nothing they said before. A person may say that this is right
    notes: tuple[str, ...] = ()  # what happened, in sentences for the log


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
            text = body.decode(reply.encoding or "utf-8", errors="replace")
            if "html" in kind or re.match(r"\s*(?:<!--.{0,500}?-->\s*)?<(?:!doctype|html)", text, re.I | re.S):
                if why := (page := webpage.read(text)).no_source():
                    raise NoPage(why)
                return written(page)
            return re.sub(rf"<!-- (?:{SEEN}|{CROSSED_OUT})", "<!-- ", text)  # only we may say what we saw
    raise NoPage(f"The page sent us on more than {HOPS} times.")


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


def look(folder: Path, today: date, get=fetch, again: bool = False, accept: tuple[str, ...] = ()) -> Look:
    """Read every source once. Keeps a folder named after today only if a statement went or came.
    again: today's version is not in use yet, so it may be made anew. accept: files that a person says are right although they got much shorter or say other things."""
    sources = json.loads((folder / "service.json").read_text(encoding="utf-8")).get("sources", {})
    if not sources:
        raise NoPage("service.json names no sources.")
    versions = list(service(folder)["releases"])
    if again and len(versions) > 1 and day_of(versions[-1]) == today.isoformat():
        versions.pop()
    newest = versions[-1]
    if day_of(newest) >= today.isoformat():
        raise NoPage(f"There is a version of {day_of(newest)} already. A day has one version.")
    old_folder = next(d for d in (folder / newest, folder / day_of(newest)) if d.is_dir())
    new_folder, draft = folder / today.isoformat(), folder / f".{today.isoformat()}"
    kept = new_folder if new_folder.is_dir() else old_folder  # what a look earlier today brought is not lost when a page is down now
    shutil.rmtree(draft, ignore_errors=True)
    shutil.copytree(old_folder, draft)
    failed, short, stale, counts = {}, [], [], {}
    try:
        for file in draft.glob("*.md"):
            if file.name not in sources:  # nobody reads it any more, so nobody can say how it stands today
                file.unlink()
        _read.cache_clear()
        old = {(s.under, s.text) for s in _read(draft)}
        for name, url in sources.items():
            if not re.fullmatch(r"[\w-]+\.md", name):
                raise NoPage(f"{name!r} is not a plain file name that ends in .md.")
            try:
                text = get(url)
                had = _said(draft / name)
                (draft / name).write_text(text, encoding="utf-8", newline="\n")
                _read.cache_clear()
                if not (has := _said(draft / name)):
                    raise NoPage("The page came back with nothing on it.")
                counts[name] = counted(text, draft)
                if (odd := _odd(had, has, counts[name])) and name not in accept:
                    short.append(name)
                    raise TooShort(f"{odd} That can be a fault, so a person has to say that it is right.")
            except (NoPage, TooShort, Unreadable) as problem:
                failed[name] = str(problem)
                if last := next((f for f in (kept / name, old_folder / name) if f.exists()), None):
                    shutil.copyfile(last, draft / name)
                    stale += [name] if last.parent == old_folder else []
                else:
                    (draft / name).unlink(missing_ok=True)
        _read.cache_clear()
        new = {(s.under, s.text) for s in _read(draft)}
        if stale and old != new:  # what we have of these is of an older day
            if short:
                return Look("", len(old - new), len(new - old), failed, tuple(short), _told(counts))
            raise NoPage("The live pages have changed, but no new version was kept, because a version holds the pages of one day. " + " ".join(f"{name} could not be read. {failed[name]}" for name in stale) + " Take a page that is gone for good out of service.json.")
        shutil.rmtree(new_folder, ignore_errors=True)  # there is one only if it is made anew
        if old == new:
            return Look("", 0, 0, failed, tuple(short), _told(counts))
        draft.rename(new_folder)
        return Look(list(service(folder)["releases"])[-1], len(old - new), len(new - old), failed, tuple(short), _told(counts))
    finally:
        shutil.rmtree(draft, ignore_errors=True)
        _read.cache_clear()


def _odd(had: set[str], has: set[str], count: Amounts) -> str:
    """What is strange about a page, compared with its last copy, or nothing."""
    if len(has) < len(had) * LEAST_SHARE:
        return f"The page had {len(had)} statements, and now it has {len(has)}."
    if len(had) >= 3 and len(has & had) < len(had) * LEAST_KEPT:
        return f"The page came back with {len(has & had)} of the {len(had)} statements it had."
    before, now = len(amounts(had)), len(amounts(has))
    if before >= FEW and now < before * LEAST_SHARE:
        return f"The page held {before} different amounts, and now it holds {now}."
    if count.seen >= FEW and count.kept < count.seen * LEAST_SHARE:
        return f"Only {count.kept} of the {count.seen} different amounts on the page could be read."
    return ""


def _told(counts: dict[str, Amounts]) -> tuple[str, ...]:
    """Whether each page was read whole. A price that the reader lost would look like a price that is not there."""
    whole = [f"{name} {c.kept} of {c.seen}" for name, c in counts.items() if not c.lost]
    return (*([f"Different amounts read: {', '.join(whole)}."] if whole else []), *(f"{name}: {warning}" for name, c in counts.items() if (warning := c.warning())))


def _said(file: Path) -> set[str]:
    """What a page says, whatever its headings are called."""
    return {s.text for s in _cut(file.read_text(encoding="utf-8"), file.parent)} if file.exists() else set()
