"""Look inside a published package without installing or running it."""
from __future__ import annotations

import ast
import io
import json
import re
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta
from functools import lru_cache

MAX_BYTES = 30_000_000


@lru_cache(maxsize=512)
def _published(package: str) -> tuple:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,80}", package):
        return ()
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/json", timeout=30) as page:
            releases = json.load(page)["releases"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return ()
        raise
    return tuple(
        sorted((f["upload_time"], version, f["url"]) for version, files in releases.items() for f in files if f["packagetype"] == "bdist_wheel" and f["size"] < MAX_BYTES)
    )


@lru_cache(maxsize=512)
def names_in(package: str, on: str, grace_days: int = 14) -> tuple[str, dict[str, set[str]]] | None:
    """(version, {module: names it defines or re-exports}) for the wheel people could install around that date.

    `on` is the release date. An add-on may appear a few days later, so the newest wheel up to the end of the grace period counts.
    """
    limit = (datetime.fromisoformat(on) + timedelta(days=grace_days)).isoformat()
    wheels = [w for w in _published(package) if w[0] <= limit]
    if not wheels:
        return None
    _, version, url = wheels[-1]
    with urllib.request.urlopen(url, timeout=60) as page:
        archive = zipfile.ZipFile(io.BytesIO(page.read(MAX_BYTES)))
    found: dict[str, set[str]] = {}
    for file in archive.namelist():
        if not file.endswith(".py"):
            continue
        module = file[:-3].replace("/", ".").removesuffix(".__init__")
        try:
            tree = ast.parse(archive.read(file).decode("utf-8", "replace"))
        except SyntaxError:
            continue
        names: set[str] = set()
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            elif isinstance(node, (ast.ImportFrom, ast.Import)):
                names.update(a.asname or a.name for a in node.names)
            elif isinstance(node, ast.Assign):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        found[module] = names
    return version, found
