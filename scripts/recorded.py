"""What the two recording scripts share: which program made a part of a recording, and what of this computer must never stand in one."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from putright import cloud, settings
from putright.evals import GUARDS
from putright.version import stamp

ROOT = Path(__file__).resolve().parents[1]
ONLY_SHOW = {"story", "site", "plain", "record", "measured", "waterfall", "try_it"}  # these read a recording that is finished, so a change in them makes no other recording


# Who made it


def judge() -> str:
    """The evaluation of Future AGI that can stop an answer here, or nothing if it has no part in this."""
    name = os.getenv("PUTRIGHT_CLOUD_CHECK", "").strip().lower()
    return "" if cloud.missing_keys() or name in ("off", "no", "false", "0") else name if name in GUARDS else GUARDS[0]


@cache  # what this program loaded when it began goes on working, whatever is saved in the meantime
def program(*folders: str, words: str = "") -> str:
    """Eight letters that change with the code, with every file in these folders and with these words. The same on every computer."""
    code = [f for f in (ROOT / "src" / "putright").glob("*.py") if f.stem not in ONLY_SHOW]
    read = [f for folder in folders for f in (ROOT / folder).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    found = hashlib.sha256(words.encode())
    for file in sorted([*code, *read, ROOT / "uv.lock"]):
        found.update(file.relative_to(ROOT).as_posix().encode() + file.read_bytes().replace(b"\r\n", b"\n"))
    return found.hexdigest()[:8]


def maker(*folders: str, words: str = "") -> dict[str, str]:
    """Who makes a part of a recording. folders: what it reads besides its own code. words: what a script asks of it.
    The commit alone would not do, because code that was changed and not committed has the commit of before."""
    marks = stamp()
    return {"commit": marks.get("putright.commit", ""), "rules": marks.get("putright.rules", ""), "program": program(*folders, words=words),
            "writer": settings.MODEL, "second": settings.REVIEWER, "provider": urlsplit(settings.BASE_URL).hostname or "", "judge": judge()}  # fmt: skip


def not_committed(*folders: str) -> list[str]:
    """The files behind a recording that are not as the commit has them, which the recording would name all the same. Without Git nobody can say, and then it is none."""
    try:
        found = subprocess.run(["git", "status", "--porcelain", "--", "src/putright", "uv.lock", *folders], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return []
    changed = [line[3:].strip('"') for line in found.stdout.splitlines()]
    return [name for name in changed if not name.startswith("src/putright/") or name.endswith(".py") and Path(name).stem not in ONLY_SHOW]


def refuse_what_no_commit_has(*folders: str) -> None:
    if names := not_committed(*folders):
        raise SystemExit(f"A recording names the commit that made it, and these files are not in it: {', '.join(names)}. Commit them first.")


CHANGED = {
    "rules": "the gate or what a model is told", "program": "the code, the pages or what the script asks", "writer": "the model that writes", "second": "the second model",
    "provider": "the provider of the models", "judge": "the part that Future AGI has", "commit": "only the commit",
}  # fmt: skip


def refuse_another(before: dict, now: dict, what: str) -> None:
    """One recording comes from one program. before: who made the parts that are finished."""
    other = [words for name, words in CHANGED.items() if before.get(name, "") != now[name]]
    if other := other[:-1] if len(other) > 1 and before.get("commit") != now["commit"] else other:  # the commit is news only if nothing else is
        was, same = before.get("commit") or "unknown", before.get("commit") == now["commit"]
        back = "undo what was changed since" if same else f"go back with git switch --detach {was}" if before.get("commit") else "go back to that program"
        raise SystemExit(
            f"{what} was made by another program: commit {was}, and this is {now['commit'] or 'unknown'}. What is different: {', '.join(other)}. "
            f"A recording is never half old and half new, and it names one commit. To finish that one, {back}. To make a new one, start again with --anew."
        )


# What stays on this computer

# A folder on a drive, a folder of a person, and what Windows keeps for each person
PLACE = re.compile(r"""(?i)(?<![a-z\d])[a-z]:(?:\\+|/(?!/))[^\\/\n"'<>|*?]+[\\/][^\n"'<>|*?]*|(?<![\w.:/-])/(?:home|users)/[^\s"'<>]+|[^\s"'<>]*[\\/]appdata\b[^\s"'<>]*""")


def every_text(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for x in value.values() if isinstance(value, dict) else value:
            yield from every_text(x)


def places(value: object) -> list[str]:
    """Folders of a computer that are named anywhere in it. They say who works there and on what."""
    out = []
    for text in every_text(value):
        if text.lstrip()[:1] in ("{", "["):  # JSON in a text. There "A:\n" is written with a backslash, and is no folder
            text = re.sub(r"\\\\|\\.", lambda m: "\\" if m[0] == "\\\\" else " ", text)
        out += [m[0] for m in PLACE.finditer(text)]
    return list(dict.fromkeys(out))


def without_places(text: str) -> str:
    return PLACE.sub("(a file on this computer)", text)
