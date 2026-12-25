"""Lead the whole program over what a real support bot told people in public, through real versions of the pages, and compare the end with what was written down beforehand.

    uv run python scripts/fetch_real_bot.py railway          first: the texts, which do not come with the code
    uv run python scripts/measure_real_bot.py railway        Railway's bot in its forum: plans, prices, sleeping services
    uv run python scripts/measure_real_bot.py dify           Dify's bot on GitHub: settings and their defaults
    ... --repeat 3                                           each run stands in the result by itself
    ... --stand-in                                           a rehearsal without a key, on a few made-up answers. The real ones are not shown to anything

The desk starts on the last version of the pages before the first change, and then the later versions come one by one, as in life: the program's clock stands on the day of each version,
and an answer reaches the desk only when its day has come. Each answer is read on the page of its own day. Nobody approves anything, and nothing is sent.
A run that was stopped goes on where it was when the same command is started again. It runs on committed code only, so that the result names the exact version.

data/real-bot/<service>/expected.json says what should become of each answer, and by which rule that counts. An answer that a person has to look at is counted apart, as in measure_real.py.
"""
import csv
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import measure_cost
import measure_recording
import measuring
import real_bot

from putright.decide import TELL
from putright.engine import in_force
from putright.letters import answer_in
from putright.libraries import LIBRARIES, from_pages
from putright.store import how_many

BEGIN = {"railway": "2026-08-22", "dify": "2026-08-04"}  # the last version before the first change that made one of these answers outdated
KEPT, CHANGED = ("left alone", "confirmed", "same for them"), ("corrected", "taken back")
RIGHT, MISSED, ALARM, OPEN, NOT_COUNTED = "right", "missed", "false alarm", "left open for a person", "not counted"
WORD = re.compile(r"\$?\d+(?:[.,]\d+)*%?|[a-z]+")

# For a rehearsal. Made up, and about other things than the real answers
MADE_UP = {
    "railway": [
        ("2026-08-10", True, "How many volumes may a project on Hobby have?", "A project on the Hobby plan can have up to 10 volumes.", "still true", []),
        ("2026-08-12", False, "How long are logs kept on Enterprise?", "Logs are kept for 14 days on the Enterprise plan.", "outdated", ["90 days"]),
        ("2026-09-20", False, "How fast is a volume?", "Every volume gives 3,000 read operations per second.", "still true", []),
        ("2026-11-10", True, "How much memory does a sandbox cost?", "Memory of a sandbox costs $50 per GB and month.", "outdated", ["$20"]),
    ],
    "dify": [
        ("2026-07-02", True, "How long is an invitation valid?", "By default an invitation is valid for 72 hours.", "still true", []),
        ("2026-07-10", False, "How many files can I upload at once?", "By default you can upload 50 files at once.", "outdated", ["5"]),
        ("2026-09-20", False, "How many steps can a workflow have?", "By default a workflow can have 500 steps.", "still true", []),
        ("2026-09-22", True, "How large may a file be?", "By default a file can be up to 15 MB.", "still true", []),
    ],
}


def rehearsal(service: str) -> tuple[list[dict], list[dict]]:
    """The rows and the texts of the made-up answers, in the form of the real ones."""
    rows = [{"number": f"made-up-{n}", "date": date, "today": today, "new": new, "picked": "made up", "sure": True} for n, (date, _, _, _, today, new) in enumerate(MADE_UP[service], 1)]
    return rows, [{"number": r["number"], "date": date, "open": is_open, "question": question, "answer": answer} for r, (date, is_open, question, answer, *_) in zip(rows, MADE_UP[service], strict=True)]


# Before the first request


def loose(text: str) -> str:
    """Only the words and the numbers, so that the marks of a table do not matter."""
    return f" {' '.join(WORD.findall(text.lower()))} "


def not_on_its_page(service: str, rows: list[dict]) -> list[str]:
    """Rows with a quoted line that does not stand where it should: on the page of the answer's day, or on the newest one."""
    folder, about = real_bot.pages(service), from_pages(real_bot.pages(service))
    page = {v: loose("\n".join(f.read_text(encoding="utf-8") for f in sorted((folder / day).glob("*.md")))) for v, day in about.releases.items()}
    last = list(about.releases)[-1]
    wrong = []
    for row in rows:
        for line, version in ((row.get("line_then"), in_force(about.releases, row["date"])), (row.get("line_today"), last)):
            if line and loose(line) not in page[version]:
                wrong.append(f"{row['number']}: {line!r} is not on the pages of {about.releases[version]}")
    return wrong


def ready(service: str) -> tuple[list[dict], list[dict]]:
    """The rows and the texts, or a sentence that says what is missing."""
    if changed := measuring.changed_code():
        sys.exit(f"This runs on committed code only, so that the result names the exact version. Commit or put away: {', '.join(changed[:6])}")
    rows, file = real_bot.expected(service)["rows"], real_bot.kept(service) / "answers.json"
    fetch = f"Start scripts/fetch_real_bot.py {service} first."
    if not file.exists() or not real_bot.pages(service).exists():
        sys.exit(f"The texts of these answers have no licence to be copied, so they do not come with the code. {fetch}")
    texts = {t["number"]: t for t in json.loads(file.read_text(encoding="utf-8"))}
    if other := [r["number"] for r in rows if r["number"] not in texts or real_bot.fingerprint(texts[r["number"]]["answer"]) != r["fingerprint"]]:
        sys.exit(f"Not as they were when the outcomes were written down: {', '.join(other)}. {fetch}")
    if wrong := not_on_its_page(service, rows):
        sys.exit(f"The outcomes do not fit the pages. {'; '.join(wrong[:4])}. {fetch}")
    return rows, [texts[r["number"]] for r in rows]


# One run, in a process of its own: the tracing of a program can be turned on only once


@contextmanager
def pages_until(releases: dict[str, str], version: str) -> Iterator[None]:
    """The program knows no version that comes later, as on that day."""
    every = dict(releases)
    for later in list(every)[list(every).index(version) + 1 :]:
        del releases[later]
    try:
        yield
    finally:
        releases.clear()
        releases.update(every)


def given_until(texts: list[dict], day: str, file: Path) -> Path:
    """The export of the bot on a day. The number stands where a helpdesk has the name of the person."""
    with file.open("w", encoding="utf-8", newline="") as out:
        table = csv.DictWriter(out, ["person", "date", "open", "question", "answer"])
        table.writeheader()
        table.writerows({"person": t["number"], "date": t["date"], "open": "yes" if t["open"] else "no", "question": t["question"], "answer": t["answer"]} for t in texts if t["date"] <= day)
    return file


def play(service: str, texts: list[dict], folder: Path, pause: float) -> None:
    from fastapi.testclient import TestClient

    from putright import web

    about = LIBRARIES[service] = from_pages(real_bot.pages(service))
    versions = {v: day for v, day in about.releases.items() if day >= BEGIN[service]}
    ledger, clock, began = folder / "ledger.db", folder / "seconds.json", time.time()
    took, order = json.loads(clock.read_text(encoding="utf-8")) if clock.exists() else {}, list(versions)
    for version, day in versions.items():
        reached = measure_recording.rows(ledger, "select value from settings where key='release'") if ledger.exists() else []
        if reached and order.index(reached[0]["value"]) > order.index(version):
            continue  # done before the run was stopped
        since = time.time()
        with pages_until(about.releases, version), measure_recording.on(day):
            app = web.create(ledger, library=service, answers=given_until(texts, day, folder / "answers.csv"), begin=order[0], traces=folder / "traces.jsonl")
            with TestClient(app) as client:
                client.headers["x-desk-key"] = app.state.desk_key
                desk, carry_on = lambda c=client: c.get("/api/desk").raise_for_status().json(), lambda c=client: c.post("/api/carry-on").raise_for_status()
                measure_recording.until_quiet(desk, carry_on, pause)  # what the bot said lately is read before the new pages come
                if app.state.store.get("release") != version:
                    client.post("/api/release", json={"version": version}).raise_for_status()
                    measure_recording.until_quiet(desk, carry_on, pause)
                found = Counter(a["status"] for a in app.state.store.rows("select status from answers"))
            app.state.store.db.close()
        took[version] = round(took.get(version, 0) + time.time() - since)
        clock.write_text(json.dumps(took), encoding="utf-8")
        print(f"  {(time.time() - began) / 60:5.1f} min  {day}: {', '.join(f'{n} {status}' for status, n in sorted(found.items()))}", flush=True)
    used = measure_cost.cases(measure_cost.spans([folder / "traces.jsonl"]))
    said = {"seconds": took, "requests": {kind: sum(r["requests"] for r in used if r["kind"] == kind) for kind in sorted({r["kind"] for r in used})}, "ends": ends(ledger, order[-1])}
    (folder / "ends.json").write_text(json.dumps(said, indent=1, ensure_ascii=False), encoding="utf-8")


# What became of an answer


def one_end(repair: dict) -> str:
    if repair["status"] != "repaired":
        return "taken back" if repair["status"] == "taken back" else "for a person"
    proof = json.loads(repair["proof"])
    return "confirmed" if proof.get("still_true") else "same for them" if proof.get("same_for_them") else "corrected"


def became(answer: dict, repairs: list[dict], last: str) -> str:
    """Where an answer stands on the newest page. A repair that a later page has overtaken no longer counts."""
    held = [r for r in repairs if r["approval"] in ("waiting", "approved")]
    if answer["status"] == "unknown":
        return "not settled"
    if answer["status"] == "fine":
        end = "left alone"
    elif held and (answer["status"] == "corrected" or held[-1]["after_release"] == last):
        end = one_end(held[-1])
    else:
        return "no reply"
    return "partly checked" if end in KEPT and json.loads(answer["check_data"]).get("unchecked") else end


def ends(ledger: Path, last: str) -> dict[str, dict]:
    """{number: how it ended, the way there, and for a new answer its words and whether the person would be told}"""
    repairs: dict[str, list[dict]] = {}
    for r in measure_recording.rows(ledger, "select * from repairs order by id"):
        repairs.setdefault(r["answer"], []).append(r)
    tests: dict[str, list[dict]] = {}
    for r in measure_recording.rows(ledger, "select answer, release, verdict from results order by id"):
        tests.setdefault(r["answer"], []).append(r)
    found = {}
    for a in sorted(measure_recording.rows(ledger, "select * from answers"), key=lambda a: a["person"]):
        mine, check = repairs.get(a["id"], []), json.loads(a["check_data"])
        end = became(a, mine, last)
        found[a["person"]] = {"end": end, "own_day": check.get("own_day", ""), "tests": [f"{t['release']}: {t['verdict']}" for t in tests.get(a["id"], [])], "repairs": [f"{r['after_release']}: {one_end(r)}, {r['action']}" for r in mine]}
        if end in CHANGED or end == "for a person":
            fix = [r for r in mine if r["approval"] in ("waiting", "approved")][-1]
            told = any(r["action"] == TELL and one_end(r) in CHANGED for r in mine)  # nobody approves here, so a later version decides anew. In life the first letter would have gone out
            found[a["person"]] |= {"told": told, "new_answer": answer_in(fix["message"]).strip() if end == "corrected" else "", "reason": fix["reason"], "message": fix["message"]}
    return found


def result(end: str, today: str) -> str:
    """The rule stands in expected.json, and was written before the first run."""
    if today in ("unclear", "not on the page"):
        return NOT_COUNTED
    if end not in (*KEPT, *CHANGED):
        return OPEN
    return RIGHT if (end in KEPT) == (today == "still true") else ALARM if today == "still true" else MISSED


def names_the_new_value(answer: str, new: list[str]) -> bool:
    """Only a first look. Whether the new answer is true and fit to send, a reader has to say."""
    return any(loose(value) in loose(answer) for value in new)


def judged(rows: list[dict], run: dict[str, dict]) -> list[dict]:
    """One line for each answer. The whole message stays in .cache, because it repeats the words of the bot."""
    out = []
    for row in rows:
        got = run[row["number"]]
        out.append({k: row[k] for k in ("number", "date", "picked", "today", "sure")} | {"result": result(got["end"], row["today"])} | {k: v for k, v in got.items() if k != "message"})
        if row["today"] == "outdated" and got["end"] == "corrected":
            out[-1]["names_the_new_value"] = names_the_new_value(got["new_answer"], row["new"])
    return out


def counted(some: list[dict]) -> dict:
    """The four ends, for the outdated answers and for the right ones, and what the letters are like."""
    count = lambda rows: {end: sum(r["result"] == end for r in rows) for end in (RIGHT, MISSED, ALARM, OPEN)}  # noqa: E731
    kinds = {today: [r for r in some if r["today"] == today] for today in ("outdated", "still true")}
    corrected = [r for r in kinds["outdated"] if r["end"] == "corrected"]
    return {
        "answers": len(some), **{today: {"answers": len(rows)} | count(rows) for today, rows in kinds.items()}, NOT_COUNTED: sum(r["result"] == NOT_COUNTED for r in some),
        "outdated_and_corrected": len(corrected), "of_them_with_the_new_value": sum(r["names_the_new_value"] for r in corrected),
        "would_be_told": sum(r.get("told") is True and r["end"] in CHANGED for r in some), "ends": dict(Counter(r["end"] for r in some)),
    }  # fmt: skip


def summed(rows: list[dict], run: dict) -> dict:
    """All of them, then each group by how it was picked. A share may be read only from answers that were drawn before anybody knew how they stand."""
    answers = judged(rows, run["ends"])
    groups = {picked: [r for r in answers if r["picked"] == picked] for picked in dict.fromkeys(r["picked"] for r in answers)}
    return {"seconds": run["seconds"], "requests": run["requests"], "counts": {"all": counted(answers), "only_the_sure_ones": counted([r for r in answers if r["sure"]])} | {f"picked: {name}": counted(some) for name, some in groups.items()}, "answers": answers}


def show(found: dict) -> None:
    print(f"\n{'':46}{RIGHT:>7}{MISSED:>8}{ALARM:>13}{OPEN:>25}")
    for group, count in found["counts"].items():
        for today in ("outdated", "still true"):
            if count[today]["answers"]:
                print(f"{group + ', ' + today + ' (' + str(count[today]['answers']) + ')':46}{count[today][RIGHT]:>7}{count[today][MISSED]:>8}{count[today][ALARM]:>13}{count[today][OPEN]:>25}")
    every = found["counts"]["all"]
    print(f"\nOf {every['outdated_and_corrected']} outdated answers that were corrected, {every['of_them_with_the_new_value']} new ones name the new value. {every['would_be_told']} people would get a letter.")
    for r in found["answers"]:
        if r["result"] in (MISSED, ALARM):
            print(f"  {r['number']}: {r['result']}, {r['end']}. {r.get('new_answer', '')[:200]}")


def letters(run: dict[str, dict]) -> str:
    """Every letter that a person would get, whole, for the one who judges them. It repeats the bot and the pages, which have no open licence, so it stays in .cache."""
    return "\n\n".join(f"===== {number}, {got['end']}. Why: {got['reason']}\n\n{got['message'].strip()}" for number, got in run.items() if got.get("told") and got["end"] in CHANGED) + "\n"


def begun_before(service: str, home: Path) -> dict:
    """A set is new to the program once. A run that was only begun counts as well."""
    files = [f.name for f in sorted(Path("evidence").glob(f"real-bot-{service}-*.json")) if not json.loads(f.read_text(encoding="utf-8")).get("stand_in")]
    others = [f.parent.parent.name for f in sorted(home.parent.glob("*/run-1/ledger.db")) if f.parent.parent != home]
    return {"first_run": not (files or others), "earlier_results": files, "runs_begun_with_other_code": others}


def main() -> None:
    ask = measuring.parser(__doc__)
    ask.add_argument("service", choices=real_bot.SERVICES)
    ask.add_argument("--one", type=Path, help="for this script itself: do one run in this folder")
    given = ask.parse_args()
    measuring.ready(given)
    if given.one:
        measuring.traces_here(given.one / "traces.jsonl")
        return play(given.service, json.loads((given.one / "texts.json").read_text(encoding="utf-8")), given.one, 0 if given.stand_in else measure_recording.PAUSE)
    rows, texts = rehearsal(given.service) if given.stand_in else ready(given.service)
    if not real_bot.pages(given.service).exists():
        sys.exit(f"The pages of {given.service} do not come with the code. Start scripts/fetch_real_bot.py {given.service} first.")
    out, about = measuring.result_file(given, f"real-bot-{given.service}"), measuring.made_with(given) | {"command": measuring.command("measure_real_bot")}
    home = (measuring.REHEARSALS / f"real-bot-{given.service}") if given.stand_in else real_bot.kept(given.service) / "runs" / f"{about['commit']}-{about['rules']}"
    if given.stand_in:
        shutil.rmtree(home, ignore_errors=True)
    earlier = begun_before(given.service, home)
    # Each answer is read once or twice. An outdated one is often put right twice, because the next version overtakes a correction that waits
    outdated = sum(r["today"] == "outdated" for r in rows)
    measuring.announce(given.repeat * (2 * len(rows) * measuring.EACH["reading"] + (2 * outdated + len(rows) / 5) * measuring.EACH["repair"]), f"{len(rows)} answers, {measuring.times(given.repeat)}")
    runs = []
    for n in range(given.repeat):
        folder = (home / f"run-{n + 1}").resolve()
        if not (folder / "ends.json").exists():
            print(folder.name, flush=True)
            real_bot.save(folder / "texts.json", texts)
            done = subprocess.run([sys.executable, __file__, given.service, "--one", str(folder), *(["--stand-in"] if given.stand_in else [])])
            if done.returncode or not (folder / "ends.json").exists():
                sys.exit(f"{how_many(n, 'run')} of {given.repeat} finished, and the next one stopped. The same command goes on from there.")
        run = json.loads((folder / "ends.json").read_text(encoding="utf-8"))
        (folder / "letters.txt").write_text(letters(run["ends"]), encoding="utf-8", newline="\n")
        runs.append(summed(rows, run))
    show(runs[0])
    print(f"The whole letters are in {(home / 'run-1' / 'letters.txt').as_posix()}.")
    agree = measuring.the_same([{r["number"]: r["end"] for r in run["answers"]} for run in runs]) if len(runs) > 1 else {}
    held = {} if given.stand_in else {k: v for k, v in real_bot.expected(given.service).items() if k != "rows"}
    measuring.save(out, about | {"service": given.service, **earlier, **held, "versions": [d for d in from_pages(real_bot.pages(given.service)).releases.values() if d >= BEGIN[given.service]], **runs[0], "runs_after_the_first": runs[1:], "runs_agree": agree})


if __name__ == "__main__":
    main()
