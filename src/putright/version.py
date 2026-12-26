"""Which Putright made this trace: its version, the state of its rules, and the commit if that can be known without Git."""
from __future__ import annotations

import hashlib
import os
import re
from functools import cache
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as installed
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The files with the two gates, with what each model is told and with what decides afterwards. First those for answers from a page, then those for code
RULES = ("fact_gate", "facts", "plan", "language", "steered", "letters", "then_and_now", "tie", "pages", "webpage", "mask", "decide", "evals", "amounts", "cloud",
         "proof", "calls", "claims", "harm", "explain", "repair", "rewrite", "review", "message", "moves", "snippets", "wording")
LATER = ("then_and_now",)  # a version from before these files keeps the stamp that it had


def rules(package: Path = HERE) -> str:
    """Eight letters that change with every change of a gate or a prompt. The same on every computer, so a trace can be tied to a row of evidence/versions.json."""
    found = hashlib.sha256()
    for name in RULES:
        file = package / f"{name}.py"
        if name in LATER and not file.exists():
            continue
        found.update(name.encode() + (file.read_bytes().replace(b"\r\n", b"\n") if file.exists() else b""))
    return found.hexdigest()[:8]


def commit(root: Path = HERE.parents[1]) -> str:
    """From PUTRIGHT_COMMIT, which whoever builds an image can set, or from the files of a clone. "" where neither exists."""
    if named := os.getenv("PUTRIGHT_COMMIT", "").strip():
        return named[:12]
    try:
        git = root / ".git"
        if git.is_file():  # a second working folder of the same repository
            git = (root / git.read_text(encoding="utf-8").partition("gitdir:")[2].strip()).resolve()
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head[:12]
        shared = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve() if (git / "commondir").exists() else git
        branch = head[4:].strip()
        for place in (git, shared):
            if (place / branch).is_file():
                return (place / branch).read_text(encoding="utf-8").strip()[:12]
        packed = re.search(rf"^([0-9a-f]{{40,64}}) {re.escape(branch)}$", (shared / "packed-refs").read_text(encoding="utf-8"), re.M)
        return packed[1][:12] if packed else ""
    except OSError:
        return ""


@cache
def stamp() -> dict[str, str]:
    """What every span carries, so that Future AGI's dashboard can compare versions."""
    try:
        number = installed("putright")
    except PackageNotFoundError:
        number = ""
    return {f"putright.{name}": value for name, value in (("version", number), ("rules", rules()), ("commit", commit())) if value}
