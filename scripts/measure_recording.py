"""Do the reading and the repairs of the recorded run again, several times, and say how many of the past answers end the same way.

    uv run python scripts/measure_recording.py --repeat 5

A model does not always say the same, so one recording could be a lucky one. Each run starts the real program with an empty ledger and the same past answers, and leads it through the
same versions of the pages. Where the recording's script approved what waited, this one does so too. Nothing of the recording is touched: every run has a folder of its own in
.cache/recording/. A run that was stopped goes on where it was when the same command is started again, and a run that is finished is not done twice.

The result compares the ends (corrected, taken back, confirmed, left to a person), and for the answers that were corrected in every run also the figures in the last letter.
"""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta
from pathlib import Path

import measure_cost
import measuring

from putright import store as ledgers
from putright.letters import answer_in
from putright.libraries import LIBRARIES
from putright.store import how_many

ROOT = Path(__file__).resolve().parents[1]
RECORDING, TRACES = ROOT / "data" / "demo.db", ROOT / "data" / "demo-traces.jsonl"
ANSWERS = ROOT / "data" / "pages" / "docker-hub" / "past-answers.csv"
ENDS = ("corrected", "taken back", "confirmed", "left to a person")
TRIES, PAUSE = 6, 30.0  # how often work that stopped is taken up again, because the provider was down for a moment, and the seconds between
FIGURE = re.compile(r"\d+(?:[.,]\d+)*")


def rows(ledger: Path, words: str) -> list[dict]:
    """Read only, so that looking at the recording cannot change it."""
    db = sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in db.execute(words)]
    finally:
        db.close()


def rounds(recording: Path = RECORDING) -> list[tuple[str, str, bool]]:
    """Each version of the pages that the recording met, the day on which it worked on it, and whether its script approved what waited then.
    All of it is read from the recording, so a new one needs no change here."""
    last = rows(recording, "select value from settings where key='release'")[0]["value"]
    approved = {r["after_release"] for r in rows(recording, "select * from repairs where approval='approved'") if r.get("decided_by", ledgers.SCRIPT) == ledgers.SCRIPT}  # an older recording does not say who approved
    events, every = rows(recording, "select at, kind, text from events order by id"), list(LIBRARIES["demo"].releases)
    came = {e["text"]: e["at"][:10] for e in events if e["kind"] == "release"}
    return [(version, came.get(f"Release {version} arrived.", events[0]["at"][:10]), version in approved) for version in every[: every.index(last) + 1]]


# What became of an answer


def one_end(repair: dict) -> str:
    """The same four words as in the story of the recorded run."""
    if repair["status"] == "taken back":
        return "taken back"
    if repair["status"] != "repaired":
        return "left to a person"
    return "confirmed" if json.loads(repair["proof"]).get("still_true") else "corrected"


def in_the_end(answer: dict, repairs: list[dict]) -> str:
    """Where an answer stands when the run is over. Confirmed after a correction is a corrected answer."""
    held = [r for r in repairs if r["approval"] in ("approved", "waiting")]
    if held and held[-1]["status"] in ("repaired", "taken back"):
        changed = [end for r in held if (end := one_end(r)) in ("corrected", "taken back")]
        return changed[-1] if changed else "confirmed"
    unsettled = answer["status"] in ("unknown", "broken") or json.loads(answer["check_data"]).get("unchecked")
    return "left to a person" if held or unsettled else "confirmed"


def ends(ledger: Path) -> dict[str, dict]:
    """{person: how their answer ended, the way there, and what the last letter says}. Each of the made-up visitors asked once."""
    repairs: dict[str, list[dict]] = {}
    for r in rows(ledger, "select * from repairs order by id"):
        repairs.setdefault(r["answer"], []).append(r)
    found = {}
    for a in sorted(rows(ledger, "select * from answers"), key=lambda a: a["person"]):
        mine = repairs.get(a["id"], [])
        letters = [answer_in(r["message"]).strip() for r in mine if r["approval"] in ("approved", "waiting") and one_end(r) == "corrected" and r["message"]]
        found[a["person"]] = {"end": in_the_end(a, mine), "way": [f"{r['after_release']}: {one_end(r)}" for r in mine], "letter": letters[-1] if letters else ""}
    return found


# One run, in a process of its own: the tracing of a program can be turned on only once


@contextmanager
def pages_until(version: str) -> Iterator[None]:
    """The program knows no version that comes later, as on that day."""
    releases, every = LIBRARIES["demo"].releases, dict(LIBRARIES["demo"].releases)
    releases.clear()
    releases.update(dict(list(every.items())[: list(every).index(version) + 1]))
    try:
        yield
    finally:
        releases.clear()
        releases.update(every)


def on(day: str):
    """The program's clock stands on this day, if this version of the program has a clock that can be set. Without it the ends are the same, and some letters go out quietly instead of to the person."""
    if not hasattr(ledgers, "calendar"):
        return nullcontext()
    began, nine = time.monotonic(), datetime.fromisoformat(f"{day}T09:00:00+00:00")
    return ledgers.calendar(lambda: nine + timedelta(seconds=time.monotonic() - began))


def until_quiet(desk: Callable[[], dict], carry_on: Callable[[], object], pause: float) -> dict:
    """Wait until the program has nothing to do, and take up what stopped."""
    for left in reversed(range(TRIES)):
        time.sleep(0.2)
        while (seen := desk())["work"]["running"] or seen["work"]["again"]:
            time.sleep(0.5)
        if not seen["can_carry_on"]:
            return seen
        if left:
            time.sleep(pause)
            carry_on()
    sys.exit("The run stopped, because the models gave no reply. Nothing is lost: start the same command again later.")


def play(folder: Path, pause: float = PAUSE) -> None:
    """Lead the program through all versions, as the recording did."""
    from fastapi.testclient import TestClient

    from putright import web

    folder.mkdir(parents=True, exist_ok=True)
    began, took, todo = time.time(), json.loads((folder / "seconds.json").read_text(encoding="utf-8")) if (folder / "seconds.json").exists() else 0, rounds()
    for version, day, approves in todo:
        reached = rows(folder / "ledger.db", "select value from settings where key='release'")[0]["value"] if (folder / "ledger.db").exists() else todo[0][0]
        if [v for v, _, _ in todo].index(reached) > [v for v, _, _ in todo].index(version):
            continue  # done before the run was stopped
        with pages_until(version), on(day):
            app = web.create(folder / "ledger.db", library="demo", answers=ANSWERS, begin=todo[0][0], traces=folder / "traces.jsonl")
            with TestClient(app) as client:
                client.headers["x-desk-key"] = app.state.desk_key
                desk, carry_on = lambda c=client: c.get("/api/desk").raise_for_status().json(), lambda c=client: c.post("/api/carry-on").raise_for_status()
                if app.state.store.get("release") != version:
                    client.post("/api/release", json={"version": version}).raise_for_status()
                seen = until_quiet(desk, carry_on, pause)
                waits = [r for r in seen["repairs"] if r["approval"] == "waiting" and r["status"] in ("repaired", "taken back") and not r["blocked"]]
                for r in waits if approves else ():
                    client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()
                client.get("/api/outbox.csv").raise_for_status()  # the helpdesk collects the letters, so a later one may say that it corrects an earlier one
            app.state.store.db.close()
        (folder / "seconds.json").write_text(str(round(took + time.time() - began)), encoding="utf-8")
        print(f"  {version}: {dict(Counter(c['status'] for c in seen['cells']))}, {len(waits)} waited and the script approved {len(waits) if approves else 0}", flush=True)
    spans = measure_cost.spans([folder / "traces.jsonl"])
    used = measure_cost.cases(spans)
    said = {"minutes": round((took + time.time() - began) / 60, 1), "requests": sum(r["requests"] for r in used), "tokens": sum(sum(t.values()) for t in measure_cost.total(used).values()), "ends": ends(folder / "ledger.db")}
    (folder / "ends.json").write_text(json.dumps(said, indent=1, ensure_ascii=False), encoding="utf-8")


# All runs beside each other


def compared(runs: list[dict[str, dict]], recording: dict[str, dict]) -> dict:
    """runs: for each run, {person: how it ended}. The recording is one more look at the same answers, but it may have been made with older rules, so it is compared by itself."""
    just = [{person: one["end"] for person, one in run.items()} for run in runs]
    agree, of_the_recording = measuring.the_same(just), {person: one["end"] for person, one in recording.items()}
    always = [person for person in agree["differ"].keys() ^ just[0].keys() if just[0][person] == "corrected"]
    figures = {person: [sorted(set(FIGURE.findall(run[person]["letter"]))) for run in runs] for person in sorted(always)}
    other = {person: found for person, found in figures.items() if any(f != found[0] for f in found)}
    return {
        "ends": agree, "how_many_of_each": [{end: sum(e == end for e in run.values()) for end in ENDS} for run in just],
        "as_in_the_recording": [sum(of_the_recording.get(person) == end for person, end in run.items()) for run in just],
        "corrected_in_every_run": len(always), "with_the_same_figures": len(always) - len(other), "other_figures": other,
    }  # fmt: skip


def in_one_sentence(found: dict) -> str:
    agree = found["ends"]
    if agree["runs"] == 1:
        return f"In 1 run {found['as_in_the_recording'][0]} of {agree['cases']} answers ended as in the recording."
    return f"In {agree['runs']} runs {agree['same_in_every_run']} of {agree['cases']} answers ended the same way every time."


def requests_of_the_recording() -> int:
    return sum(r["requests"] for r in measure_cost.cases(measure_cost.spans([TRACES])))


def main() -> None:
    ask = measuring.parser(__doc__, repeat=5)
    ask.add_argument("--anew", action="store_true", help="forget the runs that are there and begin again")
    ask.add_argument("--one", type=Path, help="for this script itself: do one run in this folder")
    given = ask.parse_args()
    measuring.ready(given)
    if given.one:
        measuring.traces_here(given.one / "traces.jsonl")
        return play(given.one, 0 if given.stand_in else PAUSE)
    out, about = measuring.result_file(given, "recording-again"), measuring.made_with(given) | {"command": measuring.command("measure_recording")}
    home = measuring.REHEARSALS / "recording" if given.stand_in else Path(".cache/recording") / f"{measuring.code()}-{measuring.digest(RECORDING)[:8]}"
    if given.anew or given.stand_in:
        shutil.rmtree(home, ignore_errors=True)
    folders = [home / f"run-{n + 1}" for n in range(given.repeat)]
    todo = [f for f in folders if not (f / "ends.json").exists()]
    if len(todo) < len(folders):
        print(f"{len(folders) - len(todo)} of {len(folders)} runs are there already, made with this code and this recording.")
    measuring.announce(len(todo) * requests_of_the_recording(), f"{how_many(len(todo), 'run')} over {len(rounds())} versions of the pages")
    for folder in todo:
        folder.mkdir(parents=True, exist_ok=True)
        print(folder.name, flush=True)
        done = subprocess.run([sys.executable, __file__, "--one", str(folder), *(["--stand-in"] if given.stand_in else [])], cwd=ROOT)
        if done.returncode or not (folder / "ends.json").exists():
            sys.exit(f"{folder.name} did not finish. The same command goes on from there.")
    runs = [json.loads((f / "ends.json").read_text(encoding="utf-8")) for f in folders]
    recorded = ends(RECORDING)
    found = compared([run["ends"] for run in runs], recorded)
    print(f"\n{in_one_sentence(found)}")
    print(f"As in the recording: {', '.join(map(str, found['as_in_the_recording']))} of {len(recorded)}.")
    print(f"{found['corrected_in_every_run']} were corrected in every run, {found['with_the_same_figures']} of them with the same figures in the letter.")
    for person, some in found["ends"]["differ"].items():
        print(f"  {person}: {', '.join(some)}")
    measuring.save(out, about | {"recording_file": measuring.digest(RECORDING), "sentence": in_one_sentence(found), "versions": [v for v, _, _ in rounds()], "compared": found, "recording": recorded, "runs": runs})


if __name__ == "__main__":
    main()
