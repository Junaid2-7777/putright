"""Does the check of calls tell wrong from right? One trial for the calls it refuses and for the calls it takes, which are the control group. No model is asked and no answer is run.

  uv run python scripts/measure_calls_control.py

evidence/calls-compared.json counts any error at all that a refused call raises when it is made with stand-in values. But a call with stand-in values can fail for many reasons, so that
count means little without two more things: the same trial on calls that Putright says are fine, and a look at what the error says. Here an error counts only if it is about
the call itself: the name is missing, the object cannot be called, or an argument is unknown, missing or one too many. For a refused call it must also name what the check named.
Needs Docker and the threads in .cache (not part of this repository). Writes evidence/calls-control.json.
"""
import base64
import json
import re
import subprocess
import warnings
import zlib
from collections import Counter
from pathlib import Path

from putright.calls import LOOK, calls, verdicts
from putright.engine import Release, _parses, clean, look_up_moves
from putright.lab import LabError
from putright.libraries import LIBRARIES
from putright.rewrite import apply
from putright.snippets import code_blocks

STEPS = [("llama-index-2024", "0.10.1", "replay-0.10.1"), ("llama-index", "0.13.0", "replay-0.13.0"), ("langchain", "1.0.0", "langchain-1.0.0"), ("ragas", "0.2.0", "ragas-0.2.0")]
# Walks to the call as the check does, and makes it. What an earlier step hands back is stood in for by an empty object of the class the check worked out.
TRY = LOOK.split("out = []\nfor call in CALLS:")[0] + '''
from unittest.mock import MagicMock

def make(call):
    thing, owner, made = importlib.import_module(call["module"]), None, False
    thing = getattr(thing, call["name"]) if call["name"] else thing
    *way, (n, keys, open_) = call["steps"]
    for step in way:
        if isinstance(step, str):
            raw = inspect.getattr_static(thing, step, None)
            if isinstance(raw, property) and made:
                thing, made = gives(raw.fget, thing)[0], True
            else:
                thing, owner, made = getattr(object.__new__(thing) if made else thing, step), thing, False
        elif made or not inspect.isclass(thing):
            thing, made = gives(next(b.__dict__["__call__"] for b in thing.__mro__ if "__call__" in b.__dict__) if made else thing, thing if made else owner)[0], True
        else:
            made = True
    target = own_init(thing) or thing if inspect.isclass(thing) and not made else thing
    names.append(getattr(target, "__qualname__", ""))
    thing = object.__new__(thing) if made else thing
    thing(*[MagicMock() for _ in range(n)], **{k: MagicMock() for k in keys})

out = []
for call in CALLS:
    names = []
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            make(call)
        out.append(["", ""])
    except BaseException as error:
        out.append([f"{type(error).__name__}: {error}"[:2000], (names or [""])[0]])
print(base64.b64encode(zlib.compress(json.dumps(out).encode())).decode())
'''


def trial(part: list[dict], lab) -> list[list[str]]:
    """[error, the full name of what was called] for each call. If a batch stops the lab, it is cut in halves."""
    asked = [{k: c[k] for k in ("module", "name", "steps")} for c in part]
    try:
        return json.loads(zlib.decompress(base64.b64decode(lab.run(f"CALLS = {asked!r}\n{TRY}")["printed"].strip().splitlines()[-1])))
    except (LabError, ValueError, IndexError, zlib.error):
        half = len(part) // 2
        return trial(part[:half], lab) + trial(part[half:], lab) if half else [["the lab gave no answer", ""]]


def about_the_call(call: dict, error: str, target: str) -> str:
    """Which fault of the call itself the error speaks of, and "" for every other error: a stand-in value of the wrong type, no key, no network."""
    parts, keys = [s for s in call["steps"] if isinstance(s, str)], call["steps"][-1][1]
    if (m := re.match(r"AttributeError: .*has no attribute '(\w+)'", error)) and m[1] in parts:
        return f"no {m[1]}"
    if re.match(r"TypeError: '\w+' object is not callable", error) and "MagicMock" not in error:
        return "cannot be called"
    if error.startswith("ValidationError"):
        missing = re.findall(r"(?m)^(\S+)\n\s+[Ff]ield required", error)
        extra = re.findall(r"(?m)^(\S+)\n\s+[Ee]xtra (?:inputs are|fields) not permitted", error)
        return f"missing {', '.join(missing)}" if missing else f"unknown {', '.join(extra)}" if set(extra) & set(keys) else ""
    m = re.match(r"TypeError: ([\w.<>]+)\(\) (.*)", error, re.S)
    if not m or m[1].split(".")[-2:] != target.split(".")[-2:] and m[1] not in ("BaseModel.__init__", "Serializable.__init__"):  # an error of a function deeper down
        return ""
    if found := re.match(r"got an unexpected keyword argument '(\w+)'", m[2]):
        return f"unknown {found[1]}" if found[1] in keys else ""
    if m[2].startswith("missing"):
        return f"missing {', '.join(re.findall(r"'(\w+)'", m[2]))}"
    return "too many by position" if re.match(r"takes .* positional arguments? but|got multiple values", m[2]) else ""


def same_reason(why: str, fault: str) -> bool:
    """Does the error say what the check said, down to the name?"""
    name = (re.findall(r"'([^']*)'", why) or [""])[-1]
    if "positional" in why or "by position" in why or "multiple values" in why:
        return fault == "too many by position"
    if "cannot be called" in why:
        return fault == "cannot be called"
    kind = "no" if " has no " in why else "unknown" if "unexpected" in why else "missing"
    return fault.split(" ")[0] == kind and name in fault.split(" ", 1)[1].split(", ")


def repaired_code(about, replay: str, release: Release) -> list[tuple[str, str]]:
    """(old code, the same code with its imports moved) of every answer whose imports the lookup can move."""
    threads = [t for file in about.history for t in json.loads(Path(f".cache/{file}.json").read_text(encoding="utf-8"))]
    texts = {c["url"]: clean(c["body"]) for t in threads for c in t["comments"]["nodes"]}
    broke, known, pairs = json.loads(Path(f"evidence/{replay}.json").read_text(encoding="utf-8"))["broke"], {}, []
    look_up_moves(sorted({tuple(p) for a in broke for p in a["gone"]}), release, known)
    for a in broke:
        moves = {tuple(p): known[tuple(p)] for p in a["gone"]}
        if all(moves.values()):
            code = "\n\n".join(b for b in code_blocks(texts[a["url"]]) if _parses(b))
            pairs.append((code, apply(code, moves)))
    return pairs


def distinct(found: list[tuple[dict, str]]) -> list[tuple[dict, str]]:
    return list({json.dumps([c["module"], c["name"], c["steps"]]): (c, why) for c, why in found}.values())


def main() -> None:
    warnings.simplefilter("ignore", SyntaxWarning)  # an answer may hold odd escapes
    out = {"commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()}
    for name, version, replay in STEPS:
        about, versions = LIBRARIES[name], list(LIBRARIES[name].releases)
        before, after = about.lab(versions[versions.index(version) - 1]).ready(), about.lab(version).ready()
        refused, taken, unsure, every = [], [], 0, 0
        for old, new in repaired_code(about, replay, Release(before, after, about.releases[version], None)):
            was, now = calls(old, before.roots), calls(new, after.roots)
            said, then = verdicts(now, after), verdicts(was, before) if len(was) == len(now) else [None] * len(now)
            every += len(now)
            for c, no, earlier in zip(now, said, then, strict=True):
                if no == "":
                    taken.append((c, ""))
                elif no and (earlier == "" or not no.startswith("?")):
                    refused.append((c, no.removeprefix("?")))
                else:
                    unsure += 1
        row = {"calls": every, "not_compared": unsure}
        for group, found in (("refused", refused), ("taken", taken)):
            single = distinct(found)
            tried = [r for i in range(0, len(single), 30) for r in trial([c for c, _ in single[i : i + 30]], after)]
            faults = [about_the_call(c, error, target) for (c, _), (error, target) in zip(single, tried, strict=True)]
            row[group] = {"calls": len(found), "different_calls": len(single), "any_error": sum(bool(e) for e, _ in tried), "an_error_about_the_call_itself": sum(map(bool, faults)), "errors": dict(Counter(e.split(":")[0] for e, _ in tried if e).most_common())}
            if group == "refused":
                right = [same_reason(why, fault) if fault else False for (_, why), fault in zip(single, faults, strict=True)]
                row[group] |= {"the_error_the_check_named": sum(right), "others": [[f"{c['module']}:{c['name']} {c['said']}", why, e[:200]] for ok, (c, why), (e, _) in zip(right, single, tried, strict=True) if not ok]}
            else:
                row[group]["about_the_call"] = [[f"{c['module']}:{c['name']} {c['said']}", fault, e[:200]] for (c, _), fault, (e, _) in zip(single, faults, tried, strict=True) if fault]
        out[f"{name} {version}"] = row
        print(name, version, json.dumps(row, indent=1), flush=True)
    rows = [r for k, r in out.items() if k != "commit"]
    out["together"] = {g: {k: sum(r[g].get(k, 0) for r in rows) for k in ("calls", "different_calls", "any_error", "an_error_about_the_call_itself", "the_error_the_check_named") if k in rows[0][g]} for g in ("refused", "taken")}
    print(json.dumps(out["together"], indent=1))
    Path("evidence/calls-control.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
