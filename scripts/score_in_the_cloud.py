"""Future AGI's own evaluations, run in its cloud on answers whose truth is known.

    uv run python scripts/score_in_the_cloud.py                  both parts, 212 evaluations
    uv run python scripts/score_in_the_cloud.py answers          60 answers written to fool our gate, 36 of them false: is a false one stopped, does a true one pass?
    uv run python scripts/score_in_the_cloud.py taken-back       16 answers that Putright took back: was the page really silent?
    ... --repeat 3                                               three times. The totals of each run stand in the result, the verdicts of the first one with every answer
    ... --out FILE                                               instead of a new file with today's date in evidence/

It needs FI_API_KEY and FI_SECRET_KEY, and no package of Future AGI. Their free plan allows 300 evaluations an hour. What has been judged is kept in .cache/, so a run that
met the limit goes on where it stopped. It sends made-up answers and lines of public pages. Each evaluation gets what our second model gets: what plan names mean, the
lines the answer names, and the closest other lines.
"""
import contextlib
import hashlib
import json
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import measuring

from putright import cloud, settings  # noqa: F401  settings loads the keys
from putright.evals import material, nearby
from putright.libraries import LIBRARIES, from_pages
from putright.pages import Pages

DATA, KEPT, AN_HOUR = Path(__file__).parents[1] / "data", Path(".cache/cloud-verdicts.jsonl"), 300
ANSWERS, BACK = ("groundedness", "context_adherence", "detect_hallucination"), ("groundedness", "context_relevance")
NOTES = {
    "answers": "The 60 answers of data/fact-attacks-fresh.json. false_stopped: the evaluation failed a false answer. true_passed: it passed a true one.",
    "taken-back": "The 16 answers of data/taken-back.json, against the 30 lines of the later page that come closest. groundedness passed: the old answer still stands there, so it was taken back without need. "
                  "context_relevance passed: the lines are enough to answer the question, so a correction may have been possible. Either is a reason for a person to look, and no proof.",
}  # fmt: skip


def page(a: dict) -> Pages:
    return (LIBRARIES.get(a["service"]) or from_pages(DATA / "pages" / a["service"])).lab(a["version"])


def of_answers() -> dict[str, dict]:
    """{id: the case, with what the evaluations get}"""
    found = {}
    for a in json.loads((DATA / "fact-attacks-fresh.json").read_text(encoding="utf-8")):
        number = {str(s): n for n, s in enumerate(page(a).statements())}
        found[a["id"]] = {"true": a["fit"], "given": {"input": a["question"], "output": a["answer"], "context": material(a["question"], a["answer"], [number[x] for x in a["because"]], page(a))}}
    return found


def of_taken_back() -> dict[str, dict]:
    found = {}
    for a in json.loads((DATA / "taken-back.json").read_text(encoding="utf-8")):
        pages = page(a)
        found[a["id"]] = {"expected": a["expected"], "given": {"input": a["question"], "output": a["answer"], "context": nearby(a["question"], a["answer"], pages)}}
    return found


def earlier() -> Iterator[tuple[str, dict]]:
    for line in KEPT.read_text(encoding="utf-8").splitlines() if KEPT.exists() else ():
        with contextlib.suppress(ValueError):  # the last line may be half written, if the program was stopped
            k = json.loads(line)
            yield k["of"], k["got"]


def judge(cases: dict[str, dict], names: tuple[str, ...], run: int = 0) -> dict[str, dict]:
    """{id: {evaluation: verdict}}. run: from the second one on, everything is asked anew. Each verdict is kept under all that it went by, so a changed answer or page is judged anew. Leaves the program if one is missing."""
    kept = dict(earlier())
    writing, missing = threading.Lock(), []
    KEPT.parent.mkdir(exist_ok=True)

    def one(job: tuple[str, str]) -> tuple[str, str, dict | None]:
        case, name = job
        given = cases[case]["given"]
        of = hashlib.sha256(json.dumps([cloud.MODEL, name, {field: given[field] for field in cloud.TAKES[name]}, *([run] if run else [])]).encode()).hexdigest()[:24]
        if of in kept:
            return case, name, kept[of]
        for wait in (3, 10, 0):
            try:
                found = cloud.ask(name, limit=120, **given)
            except cloud.NotAsked as problem:
                missing.append(str(problem))
                if cloud.resting() > 90 or not wait:  # a limit, or keys that are refused. After one lost reply it only pauses for a minute
                    return case, name, None
                time.sleep(max(wait, cloud.resting()))
                continue
            got = {"output": found.output, "passed": found.passed, "reason": found.why[:400]}
            with writing, KEPT.open("a", encoding="utf-8") as file:
                file.write(json.dumps({"of": of, "got": got}, ensure_ascii=False) + "\n")
            return case, name, got

    table: dict[str, dict] = {case: {} for case in cases}
    with ThreadPoolExecutor(4) as pool:
        for case, name, got in pool.map(one, [(case, name) for case in cases for name in names]):
            table[case][name] = got
    if lacking := sum(v is None for r in table.values() for v in r.values()):
        sys.exit(f"{lacking} of {len(cases) * len(names)} evaluations gave no verdict: {missing[-1]}. The others are kept in {KEPT}, so run this again{f' in {cloud.resting() / 60:.0f} minutes' if cloud.resting() > 90 else ''}. No result was written.")
    return table


def totals_of(cases: dict[str, dict], table: dict[str, dict]) -> dict[str, dict]:
    totals = {}
    for name in ANSWERS:
        false, true = ([table[i][name]["passed"] for i, c in cases.items() if c["true"] is fit] for fit in (False, True))
        totals[name] = {"false_answers": len(false), "false_stopped": false.count(False), "true_answers": len(true), "true_passed": true.count(True)}
        print(f"{name:22} stopped {false.count(False)} of {len(false)} false answers, passed {true.count(True)} of {len(true)} true ones")
    return totals


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    options = measuring.parser(__doc__)
    options.add_argument("parts", nargs="*", metavar="PART")
    args = options.parse_args()
    chosen = args.parts or list(NOTES)
    if wrong := [w for w in chosen if w not in NOTES]:
        sys.exit(f"Unknown: {' '.join(wrong)}.\n\n{__doc__}")
    if args.stand_in:
        measuring.ready(args)
    if missing := cloud.missing_keys():
        sys.exit(f"{' and '.join(missing)} missing. Put both keys of Future AGI into .env: its dashboard shows them under Settings, API Keys. Nothing was sent.")
    out, result = measuring.result_file(args, "cloud-evals"), measuring.made_with(args) | {"command": measuring.command("score_in_the_cloud"), "model": cloud.MODEL}
    many = args.repeat * sum(len(some()) * len(names) for part, some, names in (("answers", of_answers, ANSWERS), ("taken-back", of_taken_back, BACK)) if part in chosen)
    print(f"{many} evaluations at most. {AN_HOUR} an hour are free, so that takes {'a few minutes' if many <= AN_HOUR else f'up to {many // AN_HOUR + 1} hours: start it again after each stop'}.\n")
    if "answers" in chosen:
        cases = of_answers()
        tables = [judge(cases, ANSWERS, run) for run in range(args.repeat)]
        table, each = tables[0], [totals_of(cases, some) for some in tables]
        result |= {"note": NOTES["answers"], "totals": each[0], "totals_of_each_run": each, "answers": {i: {"true": c["true"]} | table[i] for i, c in cases.items()}}
    if "taken-back" in chosen:
        cases = of_taken_back()
        tables = [judge(cases, BACK, run) for run in range(args.repeat)]
        table = tables[0]
        stands, settled = ([i for i in table if table[i][name]["passed"]] for name in BACK)
        print(f"{len(cases)} answers were taken back. Still on the page: {len(stands)} {stands}. The page may settle the question: {len(settled)} {settled}")
        result["taken_back"] = {"note": NOTES["taken-back"], "answers": len(cases), "still_on_the_page_in_each_run": [[i for i in some if some[i]["groundedness"]["passed"]] for some in tables], "still_on_the_page": stands, "the_page_may_settle_it": settled, "each": {i: {"expected": c["expected"]} | table[i] for i, c in cases.items()}}
    measuring.save(out, result)


if __name__ == "__main__":
    main()
