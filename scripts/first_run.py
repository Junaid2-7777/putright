"""The first run of a blind set is the one that counts. evidence/first-run-SET.json says that it has begun, and it is written before the first request.

So no second run can call itself the first one, also if the first was stopped before it had a result. A run that was stopped may go on, but only with the same commit, the same
rules, the same models and the same options. Commit the note together with the result.
Only a start that ended before any model had said a word may be made anew with other code. The note keeps such a start too.
"""
import json
import time
from pathlib import Path

import attack_sets

SAME = ("commit", "rules", "model", "second_model", "sha256", "options")


def folder() -> Path:
    return attack_sets.DATA.parent / "evidence"


def _file(name: str) -> Path:
    return folder() / f"first-run-{name}.json"


def note(name: str) -> dict | None:
    """What is known about the first run of this set, or None if it has not begun."""
    return json.loads(_file(name).read_text(encoding="utf-8")) if _file(name).exists() else None


def of(name: str, about: dict, options: dict) -> dict:
    """What a run of this set goes by. Two runs in which all of this is the same are one run."""
    return {k: about[k] for k in ("commit", "rules", "model", "second_model")} | {"sha256": attack_sets.digest(attack_sets.SETS[name].file), "options": options}


def other(name: str, mine: dict) -> list[str]:
    """In what the first run of this set, which has replies and no result yet, differs from this one."""
    began = note(name)
    return [k for k in SAME if began[k] != mine[k]] if began and began["first_reply"] and not began["finished"] else []


def begin(name: str, mine: dict, result: Path) -> dict:
    """Before the first request. A run that goes on finds its note and changes nothing in it."""
    began = note(name)
    if began and (began["first_reply"] or all(began[k] == mine[k] for k in SAME)):
        return began
    before = [*began["starts_without_a_reply"], {k: began[k] for k in ("began", *SAME)}] if began else []
    return _write(name, {"set": name, "began": _now(), "first_reply": None, "finished": None, "result": result.name, **mine, "starts_without_a_reply": before})


def heard(name: str) -> None:
    """From the first reply on, this is the first run, whatever becomes of it."""
    if not (began := note(name))["first_reply"]:
        _write(name, began | {"first_reply": _now()})


def end(name: str) -> None:
    """When its result is written."""
    _write(name, note(name) | {"finished": _now()})


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M %z")


def _write(name: str, found: dict) -> dict:
    _file(name).parent.mkdir(parents=True, exist_ok=True)
    new = _file(name).with_suffix(".new")
    new.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
    new.replace(_file(name))
    return found
