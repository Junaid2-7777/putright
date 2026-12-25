"""What every script that asks a model shares: it checks the key first, says how long it will take, reports each run by itself, and writes down which version made the result.

  --repeat N    do it N times. Every run is in the result, not only the mean
  --stand-in    a rehearsal without a key: stand_in.py plays the provider, and the result goes to .cache/stand-in/. It shows that the script works and measures nothing
  --out FILE    instead of a new file with today's date in evidence/
"""
import argparse
import asyncio
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from functools import cache
from pathlib import Path
from statistics import mean

from pydantic_ai.exceptions import UnexpectedModelBehavior
from result_file import new_file

from putright import cloud, settings
from putright.pace import PACER
from putright.version import commit, rules

ROOT = Path(__file__).resolve().parents[1]
REHEARSALS = Path(".cache/stand-in")
SLOWEST = 12  # requests a minute. The provider let between 12 and 23 through on 24 December 2026. The pacer never sends more than its own limit
EACH = {"reading": 1.6, "repair": 5.7, "question": 3}  # requests for one past answer that is read, one that is put right and one new question, counted in the traces of the recording
PAUSES, IN_A_ROW = (30, 120, 300), 6  # seconds until those without a reply are asked again. So many without one in a row mean that the provider is down
NO_KEY = "This asks a model, and no key is set. Put ADAPTION_API_KEY into .env (see .env.example) and start it again, or add --stand-in to rehearse it without one. Nothing was asked and nothing was written."


def parser(about: str, repeat: int = 1, gaps: bool = False) -> argparse.ArgumentParser:
    """The command line of a measuring script. about: its docstring, which --help shows as it is. gaps: it calls leave_open() when it is through."""
    found = argparse.ArgumentParser(description=about, formatter_class=argparse.RawDescriptionHelpFormatter)
    found.add_argument("--repeat", type=_count, default=repeat, metavar="N", help=f"how often to do all of it (default {repeat}). Each run is reported by itself")
    found.add_argument("--stand-in", action="store_true", help="rehearse it without a key. This measures nothing")
    found.add_argument("--out", default="", metavar="FILE", help="where the result goes, instead of a new file in evidence/")
    if gaps:
        found.add_argument("--with-gaps", action="store_true", help="write the result although some cases never got a reply. They are counted apart")
    return found


def leave_open(gaps: dict[str, int], given: argparse.Namespace) -> None:
    """Ends the program if cases have no reply. Nobody knows what would have become of them, and the first result of a measurement is the one that counts. gaps: {what: how many}"""
    if (gaps := {what: n for what, n in gaps.items() if n}) and not given.with_gaps:
        sys.exit(f"\nNo result was written. Without a reply, also after they were asked again: {', '.join(f'{n} in {what}' for what, n in gaps.items())}. What was said is kept, so start the same command again. "
                 "If the same cases never get a reply, add --with-gaps: then they are counted apart.")  # fmt: skip


def nobody_replied(why: str, reason: str, steps: list[dict]) -> bool:
    """Is there no answer because a model said nothing, or nothing that can be read? An answer that the gate has refused is another matter: that one was stopped.
    why, reason and steps as facts.state() and facts.correct() give them."""
    refused = any(s["step"] in ("proof", "by rule") and not s["ok"] for s in steps)
    return why in ("no model", "unchecked") or why == "stopped" and UnexpectedModelBehavior.__name__ in reason and not refused


def _count(word: str) -> int:
    if not word.isdigit() or int(word) < 1:
        raise argparse.ArgumentTypeError("a whole number from 1 on")
    return int(word)


def ready(given: argparse.Namespace) -> None:
    """Call this before anything is opened or asked. Without a key it ends the program with one clear sentence."""
    sys.stdout.reconfigure(encoding="utf-8")
    if given.stand_in:
        import stand_in

        stand_in.play()
        print("A rehearsal: no model is asked, and the numbers mean nothing.\n")
    elif not os.getenv("ADAPTION_API_KEY"):
        sys.exit(NO_KEY)


def result_file(given: argparse.Namespace, name: str) -> Path:
    """Chosen before the first question, so that nobody waits an hour and then hears that the file exists."""
    return new_file(name, REHEARSALS if given.stand_in else Path("evidence"), given.out)


def fastest() -> int:
    """Requests a minute at best. Work that nobody waits for leaves a fifth of the limit free."""
    return max(int(PACER.per_minute * (1 - PACER.kept_back)), 1)


def minutes(calls: float) -> tuple[int, int]:
    """The least and the most minutes that so many requests take."""
    return tuple(max(1, round(calls / rate)) for rate in (max(fastest(), SLOWEST), SLOWEST))


def times(count: int) -> str:
    return "once" if count == 1 else f"{count} times"


def announce(calls: float, what: str) -> None:
    """Printed before the start, so that whoever starts it can still choose a smaller part."""
    least, most = minutes(calls)
    print(f"{what}: about {calls:,.0f} requests to a model, so {least} to {most} minutes at {SLOWEST} to {max(fastest(), SLOWEST)} requests a minute.\n", flush=True)


def _git(*words: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *words], capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def changed_code() -> list[str] | None:
    """Files of the product that differ from the commit. A result with any cannot be repeated from the commit alone. None if Git cannot say."""
    found = _git("status", "--porcelain", "--", "src", "scripts", "data")
    return None if found is None else [line[2:].strip() for line in found.splitlines()]


@cache
def code() -> str:
    """Eight letters that change with every change of the program or of its models, and not with a commit that only adds a result or mends a page of the site."""
    found = hashlib.sha256(json.dumps([settings.MODEL, settings.REVIEWER]).encode())
    for file in sorted((ROOT / "src" / "putright").glob("*.py")):
        found.update(file.name.encode() + file.read_bytes().replace(b"\r\n", b"\n"))
    return found.hexdigest()[:8]


def digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def made_with(given: argparse.Namespace | None = None) -> dict:
    """The day, the hour and the version behind a result, for its first lines."""
    about = {"date": time.strftime("%Y-%m-%d"), "time": time.strftime("%H:%M %z"), "commit": (_git("rev-parse", "HEAD") or commit())[:12] or None, "changed_files": changed_code(), "rules": rules(),
             "model": settings.MODEL, "second_model": settings.REVIEWER}  # fmt: skip
    if given and given.stand_in:
        about |= {"stand_in": True, "model": "none", "second_model": "none", "rehearsal": "No model was asked. These numbers say nothing about Putright."}
    return about


def command(name: str) -> str:
    """How to repeat it: the words this run was started with, without the file it wrote to."""
    words, out = [], iter(sys.argv[1:])
    for word in out:
        if word == "--out":
            next(out, "")
        elif not word.startswith("--out="):
            words.append(word)
    return " ".join(["uv run python", f"scripts/{name}.py", *words])


A_PATH = re.compile(r"""(?<![A-Za-z])[A-Za-z]:[\\/][^\s"'<>|]*|(?<![\w./])/(?:home|Users)/[^\s"'<>|]*""")


def without_paths(found: object) -> object:
    """A result is published. The text of an error may name a folder of this computer."""
    if isinstance(found, dict):
        return {k: without_paths(v) for k, v in found.items()}
    if isinstance(found, list | tuple):
        return [without_paths(v) for v in found]
    return A_PATH.sub("(a path on this computer)", found) if isinstance(found, str) else found


def save(file: Path, result: dict | list, grown: bool = False) -> None:
    """grown: this run has begun the file itself, and now there is more to put into it."""
    file.parent.mkdir(parents=True, exist_ok=True)
    whole = json.dumps(without_paths(result), indent=1, ensure_ascii=False) + "\n"
    if grown:
        beside = file.with_suffix(".new")
        beside.write_text(whole, encoding="utf-8", newline="\n")
        beside.replace(file)  # so that a stop in this moment leaves the old one or the new one, and never half of it
    else:
        with file.open("x", encoding="utf-8", newline="\n") as new:  # "x" refuses a file that appeared in the meantime
            new.write(whole)
    print(f"\nWritten to {file.as_posix()}.")


def spread(values: list[float]) -> dict:
    """Each run, then the least, the most and the mean. A mean alone hides that one run was much worse."""
    return {"runs": values, "least": min(values), "most": max(values), "mean": round(mean(values), 3)} if values else {"runs": []}


def in_words(found: dict) -> str:
    """ "15 (15, 14, 16)" for several runs, "15" for one."""
    runs = found["runs"]
    return str(runs[0]) if len(runs) == 1 else f"{found['mean']:g} ({', '.join(f'{x:g}' for x in runs)})" if runs else "nothing"


def the_same(ends: list[dict[str, str]]) -> dict:
    """How far several runs agree. ends: for each run, what became of each case. Only cases that every run has are compared."""
    shared = [case for case in ends[0] if all(case in run for run in ends)] if ends else []
    table = {case: [run[case] for run in ends] for case in shared}
    differ = {case: found for case, found in table.items() if len(set(found)) > 1}
    usual = {case: Counter(found).most_common(1)[0] for case, found in table.items()}
    return {"runs": len(ends), "cases": len(shared), "same_in_every_run": len(shared) - len(differ), "differ": differ, "with_the_usual_end": [sum(run[case] == usual[case][0] for case in shared) for run in ends]}


class Kept:
    """What a model has said already, one line for each question, so that a run that was stopped goes on where it was. The key is made from all that the reply depends on."""

    def __init__(self, name: str, given: argparse.Namespace | None = None, folder: Path | None = None):
        rehearsal = bool(given and given.stand_in)
        self.file = (folder or (REHEARSALS if rehearsal else Path(".cache"))) / f"{name}.jsonl"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        if rehearsal:  # each rehearsal plays everything again
            self.file.unlink(missing_ok=True)
        self.found = {}
        for line in self.file.read_text(encoding="utf-8").splitlines() if self.file.exists() else ():
            with contextlib.suppress(ValueError, KeyError):  # the last line may be half written
                row = json.loads(line)
                self.found[row["of"]] = row["got"]

    @staticmethod
    def key(*parts: object) -> str:
        return hashlib.sha256(json.dumps([code(), *parts], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]

    def put(self, key: str, got: object) -> object:
        self.found[key] = got
        with self.file.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps({"of": key, "got": got}, ensure_ascii=False) + "\n")
        return got


async def replies(jobs: dict[str, Callable[[], Awaitable[dict]]], kept: Kept, at_once: int) -> dict[str, dict]:
    """{key: what was said}, for every job. What is kept already is not asked again, and each new reply is kept at once.

    A result with "no_reply" in it says nothing about the case, only that the provider was down. So it is never kept. When the others are through, the cases without a reply are
    asked again after a pause, and the pauses grow until one more brings nothing new. What has no reply then comes back with "no_reply", and the caller has to count it apart."""
    tries, lost, pauses, began = Counter(), {}, iter(PAUSES), time.time()
    said = lambda: sum(key in kept.found for key in jobs)  # noqa: E731

    async def one(key: str, turn: asyncio.Semaphore, silent: Counter) -> None:
        async with turn:
            if silent["in a row"] >= IN_A_ROW:  # the provider is down, so the rest of this round would only knock at a closed door
                return
            tries[key] += 1
            got = await jobs[key]()
        if got.get("no_reply"):
            lost[key] = got
            silent["in a row"] += 1
            return
        kept.put(key, got)
        silent["in a row"] = 0
        if (done := said()) % 25 == 0:
            print(f"{time.time() - began:6.0f} s  {done} of {len(jobs)} replies", flush=True)

    while todo := sorted((key for key in jobs if key not in kept.found), key=lambda key: tries[key]):  # those that were left out in the last round go first
        before, turn, silent = said(), asyncio.Semaphore(at_once), Counter()
        await asyncio.gather(*(one(key, turn, silent) for key in todo))
        if not (lacking := len(jobs) - said()):
            break
        if said() > before:
            pauses = iter(PAUSES)
        if (pause := next(pauses, None)) is None:
            break
        print(f"{lacking} of {len(jobs)} have no reply yet. They are asked again in {pause} seconds.", flush=True)
        await asyncio.sleep(pause)
    return {key: kept.found[key] if key in kept.found else {"no_reply": True} | lost.get(key, {}) for key in jobs}


_told = {"at": 0.0}


async def until_the_cloud_is_free() -> None:
    """Waits while Future AGI takes no more evaluations, for as long as it asked for. Their free plan has a limit for each hour."""
    if rest := cloud.resting():
        if rest > 90 and time.time() - _told["at"] > 60:  # once, and not for each of the answers that wait
            _told["at"] = time.time()
            print(f"Future AGI allows no more for now. Waiting {rest / 60:.0f} minutes.", flush=True)
        await asyncio.sleep(rest + 1)


def traces_here(path: Path) -> None:
    """Write the traces of this run to a file on this computer and to no dashboard: a measurement is no work of the desk, and would drown it there. The keys stay set for the evaluations."""
    from putright import tracing

    held = {name: os.environ.pop(name) for name in ("FI_API_KEY", "FI_SECRET_KEY", "TRAJECTDB_URL") if name in os.environ}
    try:
        tracing.start(path)
    finally:
        os.environ.update(held)
