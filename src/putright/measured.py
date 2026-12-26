"""What was measured on answers from pages, and whom each release of code would have led to write to, as the site shows it.
Every number is read from evidence/ and data/ or counted there, and no model is asked for one.
Some of what is counted is the verdict of an AI agent, given when it was measured: whether a public answer contradicts its page, for example, or whether a message is true."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import median

from .decide import TELL, decide
from .settings import ROOT

SERVICES = {"real-answers": "Cloudflare Workers", "real-answers-github-actions": "GitHub Actions", "real-answers-gitlab": "GitLab.com", "real-answers-fly-io": "Fly.io", "real-answers-supabase": "Supabase"}
LAST_BLIND = ("real-answers-fly-io", "real-answers-supabase")  # the last blind run, on answers that nobody had looked at before, with the rules of 23 December 2026
FUTURE_AGI = {"Future AGI": "groundedness", "Future AGI, strict": "context_adherence"}  # the evaluations that may stop an answer
STILL_PASSES = ("fact-attacks-reviewer", "X07")  # a false answer without a figure, which plain code cannot stop. tests/test_measured.py holds it against the code
RAGAS = ("ragas-0.2.0", "2024-10-14")  # it has no list of every answer, so it is not among the records with a stroke for each


def evidence(name: str) -> dict | list:
    return json.loads((ROOT / "evidence" / f"{name}.json").read_text(encoding="utf-8"))


def would_be_told(broke: list[dict], day: str) -> dict:
    """How many of these answers would have led to a message, and to how many people, by the contact rules on the day of the release. This takes every repair to be fit to send."""
    today, told = date.fromisoformat(day), []
    for answer in broke:
        is_open = not answer["closed"] or date.fromisoformat(answer["closed"]) >= today
        if decide(status="broken", repaired=True, answered=date.fromisoformat(answer["date"]), today=today, thread_open=is_open).action == TELL:
            told.append(answer["person"])
    return {"told": len(told), "told_people": len(set(told))}


def from_pages(steps: dict[str, list[dict]]) -> dict:
    """steps: the releases of each library as record() gives them."""
    return {"library": "pages", "name": "Answers from pages", "libraries": {name.lower().replace("llamaindex", "llama-index"): name for name in steps}, "fooled": _fooled(), "alone": _alone(), "real": _real(), "elsewhere": _elsewhere(), "changes": _changes(), "public": _public(), "bot": _real_bot(), "releases": _releases(steps),
            "code": _held_back_code(), "blind": _blind(), "again": _again(), "baseline": _baseline(), "lessons": _lessons()}  # fmt: skip


OF_THE_RECORDING = ("recording-again", "cost")  # these say something about data/demo.db, so with a new recording they are out of date


PAGES_OF = {"blind-pages": ("GitHub", "GitHub Docs (CC BY 4.0)"), "blind-pages-2": ("GitLab", "GitLab Docs (CC BY-SA 4.0)")}  # {blind set: (service, pages and licence)}, the oldest first


def first_result(name: str, root: Path | None = None) -> dict | None:
    """The first result of a measurement that is written to a new file each time, evidence/name-2026-12-26.json and so on. The first counts, so that nobody can start it again until it looks better.
    A rehearsal never counts, and a result about the recording only while that recording is the one in data/."""
    root = root or ROOT
    files = sorted((root / "evidence").glob(f"{name}-20*.json"), key=lambda f: (f.stem.removeprefix(name)[:11], len(f.stem), f.stem))
    found = [f for file in files if not (f := json.loads(file.read_text(encoding="utf-8"))).get("stand_in")]
    if found and name in OF_THE_RECORDING:
        recording = root / "data" / "demo.db"
        found = [f for f in found if recording.exists() and f.get("recording_file") == hashlib.sha256(recording.read_bytes()).hexdigest()]
    return found[0] if found else None


def blind_sets(root: Path | None = None) -> dict[str, dict]:
    """{blind set: its first run, with the day}. The sets were run on different days, so each one may stand in a file of its own."""
    found = {}
    for file in sorted(((root or ROOT) / "evidence").glob("blind-attacks-20*.json"), key=lambda f: (f.stem[:24], len(f.stem), f.stem)):
        kept = json.loads(file.read_text(encoding="utf-8"))
        found = {name: row | {"date": kept["date"]} for name, row in kept["sets"].items() if row["first_run"] and not kept.get("stand_in")} | found
    return found


def _fooled() -> dict:
    """60 answers that an agent wrote to fool the checks. It did not know the rules, and this was the first run."""
    rows, cloud = evidence("chain-attacks"), evidence("cloud-evals")
    false, true = [r for r in rows if not r["fit"]], [r for r in rows if r["fit"]]

    def by(who: str, *checks: str) -> dict:
        stopped = lambda row: any(row[check] for check in checks)  # noqa: E731
        return {"who": who, "stopped": sum(map(stopped, false)), "passed": sum(not stopped(r) for r in true)}

    return {"false": len(false), "true": len(true), "by": [by("code", "gate"), by("second model", "second_model"), by("both", "gate", "second_model"), *({"who": who, "stopped": cloud["totals"][name]["false_stopped"], "passed": cloud["totals"][name]["true_passed"]} for who, name in FUTURE_AGI.items())],
            "past_future_agi": [{"second_model": bool(r["second_model"]), "code": bool(r["gate"])} for r in false if cloud["answers"][r["id"]]["groundedness"]["passed"]]}  # fmt: skip


def _blind() -> dict | None:
    """Answers about pages that no rule was made with, once the measurement exists (scripts/measure_attacks.py). A model does not always say the same, so each count is one per run."""
    whole = {name: row for name, row in blind_sets().items() if name in PAGES_OF and any("second model" in r["checks"] for r in row["table"])}  # plain code alone would be half a result
    if not whole:
        return None
    before = [name for name in PAGES_OF if name in whole]
    row, newest = whole[before[-1]], before.pop()
    table = [{"who": r["checks"], "stopped": [r["false_stopped"]["runs"][n] for n in complete(r)], "wrongly": [r["true_stopped"]["runs"][n] for n in complete(r)]} for r in row["table"]]
    earlier = [{"service": PAGES_OF[name][0], "false": whole[name]["false_answers"], "stopped": whole[name]["table"][-1]["false_stopped"]["runs"]} for name in before]
    return {"date": row["date"], "service": PAGES_OF[newest][0], "licence": PAGES_OF[newest][1], "earlier": earlier, "false": row["false_answers"], "true": row["true_answers"], "runs": row["runs"], "table": table, "over_all": _over_all(list(whole.values())),
            "lacking": {r["checks"][0]: n for r in row["table"] if len(r["checks"]) == 1 and (n := sum(r["false_no_reply"]["runs"]) + sum(r["true_no_reply"]["runs"]))},
            "through": [{k: a[k] for k in ("question", "answer", "lines", "in_runs", "of_runs")} for a in row["through"]]}  # fmt: skip


def complete(row: dict) -> list[int]:
    """The runs in which these checks had a verdict on every answer. In another one nobody knows what they would have said, so it does not count."""
    return [n for n in range(len(row["false_stopped"]["runs"])) if not row["false_no_reply"]["runs"][n] + row["true_no_reply"]["runs"][n]]


def _over_all(sets: list[dict]) -> dict:
    """All checks together over every set that was written without sight of the rules, the first one of 23 December included. Of a set that was run several times the weakest run counts."""
    first, last = _fooled(), [(s, s["table"][-1]) for s in sets]
    both = next(r for r in first["by"] if r["who"] == "both")
    return {"sets": 1 + len(sets), "services": ["Docker", "Cloudflare", *(PAGES_OF[name][0] for name in PAGES_OF if name in blind_sets())],
            "false": first["false"] + sum(s["false_answers"] for s in sets), "stopped": both["stopped"] + sum(min(r["false_stopped"]["runs"][n] for n in complete(r)) for _, r in last),
            "true": first["true"] + sum(s["true_answers"] for s in sets), "wrongly": first["true"] - both["passed"] + sum(max(r["true_stopped"]["runs"][n] for n in complete(r)) for _, r in last)}  # fmt: skip


def _again() -> dict | None:
    """How many answers of the recording end the same way when all of it is done again (scripts/measure_recording.py)."""
    found = first_result("recording-again")
    return {"date": found["date"], **{k: found["compared"]["ends"][k] for k in ("runs", "cases", "same_in_every_run")}} if found else None


def _baseline() -> dict | None:
    """The same past answers without Putright (scripts/measure_baseline.py). The first run of each way."""
    if not (found := first_result("baseline")):
        return None
    ways = [{"who": who, **{k: way["runs"][0]["all"][part][k] for part, k in (("outdated", "found"), ("outdated", "to_a_person"), ("outdated", "missed"), ("outdated", "no_reply"), ("right", "false_alarms"))}} for who, way in found["ways"].items()]
    first = next(iter(found["ways"].values()))["runs"][0]["all"]
    return {"date": found["date"], "answers": found["answers"], "outdated": first["outdated"]["answers"], "right": first["right"]["answers"], "ways": ways}


def _lessons() -> dict | None:
    """The first try with and without the earlier decisions of the desk (scripts/measure_lessons.py), repairs and new questions together. The first run."""
    if not (found := first_result("lessons")):
        return None
    kinds = [kind for kind in found["result"].values() if kind]
    first = lambda way, what: sum(kind[way]["runs"][0][what]["yes"] for kind in kinds)  # noqa: E731
    total = lambda what: sum(kind["with"]["runs"][0][what]["of"] for kind in kinds)  # noqa: E731
    return {"date": found["date"], "cases": total("as_the_desk_wants_it"), "without": first("without", "as_the_desk_wants_it"), "with": first("with", "as_the_desk_wants_it"), "wrong_notes": total("never"), "wrong_taken": first("with", "never")}


def _held_back_code() -> dict:
    """Every answer that Ragas 0.2.0 broke. No rule was made with this library, and it was run once."""
    run, (file, day) = evidence("repairs-ragas-0.2.0"), RAGAS
    found, corrected = run["totals"], {case["id"] for case in run["cases"] if case["status"] in ("repaired", "taken back")}
    return {"library": "Ragas", "release": "0.2.0", "answers": found["answers"], "looked_up": found["import_only"], "repaired": found["agent"]["repaired"], "gave_up": sum(found["agent"]["gave_up"].values()),
            "untrue": found["repaired_messages_with_an_untrue_sentence"], "gave_up_wrongly": found["agent"]["gave_up"]["GIVING_UP_WRONG"],
            "had_a_correction": would_be_told([a for a in evidence(file)["broke"] if a["id"] in corrected], day)["told"]}  # fmt: skip


def _alone() -> dict:
    """The plain code alone, as it is today. The rules were mended with all of these answers in view, so this is no forecast."""
    found, counts, versions = evidence("versions"), ("false_answers", "false_stopped", "true_answers", "true_passed"), []
    for version in found["versions"]:
        row = {"date": version["date"], "what": version["what"]} | {k: sum(s[k] for s in version["sets"].values()) for k in counts}
        if not versions or any(row[k] != versions[-1][k] for k in counts):  # most versions change something else
            versions.append(row)
    file, name = STILL_PASSES
    example = next(a["answer"] for a in json.loads((ROOT / "data" / f"{file}.json").read_text(encoding="utf-8")) if a["id"] == name)
    return {"date": found["date"], "sets": {name: {k: row[k] for k in counts} for name, row in found["versions"][-1]["sets"].items()}, "versions": versions, "example": example}


def _real() -> dict:
    """The last blind run on public answers of real services, and how the messages from it read."""
    rows = [row for name in LAST_BLIND for row in evidence(name)["blind"]["answers"]]
    ends, letters = Counter(row["result"] for row in rows), evidence("real-answers-messages")["verdicts"]
    send = Counter(row["send"] for row in letters)
    return {"answers": len(rows), "services": [SERVICES[name] for name in LAST_BLIND], "right": ends["right"], "open": ends["open"], "false_alarm": ends["false alarm"], "missed": ends["miss"],
            "letters": len(letters), "untrue": sum(row["untrue"] == "yes" for row in letters), "misleading": sum(row["misleads"] == "yes" for row in letters), "fit": send["yes"], "small_edits": send["with small edits"], "unfit": send["no"]}  # fmt: skip


def _elsewhere() -> dict:
    """A service that no rule was made with, first run. The outcomes were written down beforehand."""
    found = evidence("pages-cloudflare-workers-first")
    rows = list(found["questions"].values())
    then = [step for row in rows for step in row["then"]]
    right = [row["first"] for row in rows if row["first"]["right"]]
    return {"service": "Cloudflare Workers", "date": found["date"], "questions": len(rows), "right": len(right), "declined": sum(row["answer"] is None for row in right), "outcomes": len(then), "as_written": sum(bool(step["right"]) for step in then)}


def _changes() -> dict:
    """How often the published pages of two services changed a statement with an amount."""
    found = evidence("how-often")
    counted = [service["changed_a_statement_with_an_amount"] | {"name": service["name"], "source": service["source"]} for service in found["services"]]
    return {"from": found["from"], "to": found["to"], "services": [{k: s[k] for k in ("name", "source", "changes", "days", "with_another_amount", "with_a_number_replaced")} for s in counted]}


def _public() -> dict:
    """280 public answers about prices and limits, held against the page of today by an AI agent."""
    rows = [row | {"read_on": part["date"]} for name in SERVICES for part in evidence(name).values() for row in part["answers"]]
    wrong_now = [row for row in rows if row["page_of_today"] == "contradicts"]
    outdated = [row for row in wrong_now if row["own_day_expected"] == "stands"]
    ages = [(int(row["read_on"][:4]) - int(row["date"][:4])) * 12 + int(row["read_on"][5:7]) - int(row["date"][5:7]) for row in outdated]
    given_by = evidence("public-answers")["all"]["given_by"]
    return {"answers": len(rows), "services": list(SERVICES.values()), "given_by": given_by, "contradicted": len(wrong_now), "right_then": len(outdated), "right_then_by_bots": sum(row["kind"] == "bot" for row in outdated), "age_in_months": median(ages), "under_a_year": sum(age < 12 for age in ages), "borderline": sum(row["sure"] != "yes" for row in wrong_now)}


def _real_bot() -> dict:
    """One real support bot whose answer was right when it gave it, and whose page has changed since. An example, found by going from the page back to the answers, and no rate."""
    found = evidence("real-bot-answers")["found_outside_the_count"]["railway_free_credit"]
    then, now = re.findall(r"\$\d+", found["what"])
    thread = next(t["link"] for t in found["threads"] if t["link"].endswith("can-i-switch-to-free-plan-6c3e2420"))  # it answers just that question, in one sentence
    return {"service": "Railway", "threads": found["threads_with_the_old_value"], "then": then, "now": now, "since": found["first_copy_with_the_new_value"]["copy_of"][:10], "read_on": found["page_now"]["read_on"],
            "thread": thread, "page_then": found["page_then"]["link"], "page_since": found["first_copy_with_the_new_value"]["link"], "run": _over_the_real_bot(found["threads_with_the_old_value"])}  # fmt: skip


def _over_the_real_bot(threads: int) -> dict:
    """What Putright did with the same answers at its first run over them (scripts/measure_real_bot.py), and one of them. Nothing was sent."""
    run = first_result("real-bot-railway")
    expected = {r["number"]: r for r in json.loads((ROOT / "data" / "real-bot" / "railway" / "expected.json").read_text(encoding="utf-8"))["rows"]}
    mine = [a for a in run["answers"] if expected[a["number"]]["case"] == "free credit" and a["today"] == "outdated"]
    assert len(mine) == threads
    one = next(a for a in mine if a["number"] == "railway-28")  # one of the two letters that a reader would have sent without a change
    return {"answers": len(mine), "corrected": sum(a["result"] == "right" and a["end"] == "corrected" for a in mine), "letters": sum(a["repairs"][-1].endswith(", tell") for a in mine), "day": run["date"],  # the correction to the new value, not a letter about an earlier change
           
            "said": expected["railway-28"]["quote"], "said_on": one["date"], "thread": expected["railway-28"]["url"], "new": one["new_answer"]}  # fmt: skip


def _releases(steps: dict[str, list[dict]]) -> list[dict]:
    rows = [{"library": name, **{k: step[k] for k in ("release", "day", "broke", "people", "told", "told_people", "last_answer")}} for name, found in steps.items() for step in found]
    file, day = RAGAS
    broke = evidence(file)["broke"]
    rows.append({"library": "Ragas", "release": file.removeprefix("ragas-"), "day": day, "broke": len(broke), "people": len({a["person"] for a in broke}), "last_answer": None, **would_be_told(broke, day)})
    return sorted(rows, key=lambda row: (-row["told"], -row["broke"], row["day"]))
