"""Releases of a library that are not in libraries.py: found on the public package index, and kept in the ledger, so that they are still known after a restart.

The index is asked only if the operator started the program with --look-every. What was found once is known at every start.
For a service with pages, watch.py does the same with its live pages.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace

import httpx

from .libraries import Library
from .store import Store

INDEX = "https://pypi.org/pypi/{}/json"
FINISHED = re.compile(r"\d+(?:\.\d+)*(?:\.post\d+)?")  # no alpha, no release candidate. The name goes into a command, so nothing else may stand in it
KEPT = "releases_found"


class NoIndex(Exception):
    """The package index could not be read. This says nothing about whether there is a new release."""


def number(version: str) -> tuple[int, ...]:
    """0.14.9 comes before 0.14.26, and 0.10.1 before 0.10.1.post1."""
    return tuple(int(n) for n in re.findall(r"\d+", version))


def fetch(package: str) -> dict:
    """What the package index says about every release of this package."""
    try:
        reply = httpx.get(INDEX.format(package), timeout=30, headers={"accept": "application/json", "user-agent": "putright"})
        if reply.status_code != 200:
            raise NoIndex(f"The package index answered with {reply.status_code} for {package}.")
        about = reply.json()
    except (httpx.HTTPError, ValueError) as error:
        raise NoIndex(f"The package index could not be read: {type(error).__name__}.") from error
    if not isinstance(about, dict) or not isinstance(about.get("releases"), dict):  # else silence would pass for "no newer release"
        raise NoIndex(f"The package index answered without a list of releases for {package}.")
    return about


def newer(package: str, known: dict[str, str], get: Callable[[str], dict] = fetch) -> tuple[str, str] | None:
    """The newest finished release and its day, if it is later than all we know. The ones in between are passed over: an answer has to work with what people install today.
    One that was withdrawn, or that has no ready-made package, does not count."""
    found = {}
    for version, files in get(package)["releases"].items():
        days = [f["upload_time"][:10] for f in files if f.get("packagetype") == "bdist_wheel" and not f.get("yanked")]
        if days and FINISHED.fullmatch(version):
            found[version] = min(days)
    last = max(found, key=number, default="")
    return (last, found[last]) if last and number(last) > max(map(number, known), default=()) else None


def with_found(about: Library, store: Store) -> Library:
    """The library together with the releases that an earlier look found, in a list of its own: the one in libraries.py belongs to every ledger."""
    if about.pages:
        return about
    return replace(about, releases=dict(sorted((about.releases | json.loads(store.get(KEPT) or "{}")).items(), key=lambda r: number(r[0]))))


def keep(store: Store, version: str, day: str) -> None:
    store.put(KEPT, json.dumps(json.loads(store.get(KEPT) or "{}") | {version: day}))
