"""The 60 test answers in a dataset of Future AGI: with its own scores, or with two versions of our second model's instructions side by side.

    uv run python scripts/future_agi_experiment.py scores              the answers with their truth, and groundedness on each; 60 evaluations; writes evidence/cloud-dataset-<date>.json
    uv run python scripts/future_agi_experiment.py ask                 asks our second model 120 times; writes evidence/second-model-versions-<date>.json and .csv
    uv run python scripts/future_agi_experiment.py ask --before 7d8054a      the version to compare with; f7d5972, which was published first, if none is named
    uv run python scripts/future_agi_experiment.py ask --repeat 3      asks everything three times and counts each run; the table for Future AGI holds the first
    uv run python scripts/future_agi_experiment.py send FILE.json      puts that table into a dataset, and lets Future AGI's cloud score both versions; 180 evaluations

`ask` needs our model key, `scores` and `send` the two keys of Future AGI. The answers are data/fact-attacks-fresh.json: 36 false, 24 true.

`scores` asks no model of ours. It compares the scores with evidence/cloud-evals.json, where each answer was sent by itself. The free plan allows 300 evaluations an hour. If the
limit is reached, it says so and stops. Started again, it goes on with the same dataset (.cache/future-agi-dataset.json) and asks only for what is missing.
Once all 60 are counted, another start asks nothing and writes nothing. Delete that file to begin with a new dataset, also if somebody has deleted the old one in the dashboard.

What Future AGI calls an experiment runs a prompt on a model of its own list. Our second model is not on it, and a result on another model would say nothing about ours.
So we ask our model, and Future AGI's side is the dataset: one row per answer, one column per version, and an evaluation of each column.

The addresses come from the documentation (docs.futureagi.com/docs/sdk/reference/datasets, 24 December 2026). `scores` ran against the real cloud on 26 December. `send`, and
going on after a limit, were tried against a stand-in only. If a step of `send` is refused, it prints the reason: the .csv can then be uploaded by hand under Datasets.
"""
import ast
import asyncio
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import measuring
from result_file import new_file, words

from putright import facts, settings
from putright.cloud import MODEL, PASS, missing_keys
from putright.evals import material
from putright.libraries import LIBRARIES, from_pages
from putright.mask import hide
from putright.version import commit as this_commit

ROOT = Path(__file__).parents[1]
RIGHT, WRONG, NONE = "right", "wrong", "no reply"
AGREES = "putright_verdict_is_true"
JUDGE = "groundedness"
BY_HAND = "The .csv beside the result can be uploaded by hand under Datasets."
KEPT = ROOT / ".cache" / "future-agi-dataset.json"  # which dataset `scores` has made, so that a second start goes on with it
CODE = '''def evaluate(input=None, output=None, expected=None, context=None, **kwargs):
    if str(output) not in ("right", "wrong"):
        return {"score": 0.0, "reason": "The second model gave no verdict."}
    same = str(output) == str(expected)
    return {"score": float(same), "reason": "The second model calls the answer %s, and it is %s." % (output, expected)}
'''


def instructions(commit: str) -> str:
    """What the second model was told in that version. It is read, never run."""
    source = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:src/putright/facts.py"], check=True, capture_output=True).stdout.decode()
    return next(n.value.value for n in ast.parse(source).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "MARKING")


async def verdicts(cases: list[dict], told: str) -> list[str]:
    """What the second model says of each answer when it is told this."""
    now, turns = facts.MARKING, asyncio.Semaphore(4)

    async def one(a: dict) -> str:
        async with turns:
            marks = await facts.mark(a["question"], a["answer"], a["pages"], a["named"])
        return NONE if marks is None else RIGHT if marks.supported and marks.answers_it and not marks.contradiction else WRONG

    facts.MARKING = told
    try:
        return await asyncio.gather(*(one(a) for a in cases))
    finally:
        facts.MARKING = now


def cases() -> list[dict]:
    found = json.loads((ROOT / "data" / "fact-attacks-fresh.json").read_text(encoding="utf-8"))
    for a in found:
        a["pages"] = (LIBRARIES.get(a["service"]) or from_pages(ROOT / "data" / "pages" / a["service"])).lab(a["version"])
        number = {str(s): n for n, s in enumerate(a["pages"].statements())}
        a["named"] = [number[x] for x in a["because"]]
    return found


def ask(before: str, repeat: int = 1) -> None:
    told, todo = {"before": instructions(before), "now": facts.MARKING}, cases()
    if told["before"] == told["now"]:
        sys.exit(f"The second model is told the same today as in {before}, so there is nothing to compare.")
    try:
        settings.model(settings.REVIEWER)
    except Exception as problem:  # without a key every verdict would be "no reply"
        sys.exit(f"The second model cannot be asked: {problem}")
    out, every = new_file("second-model-versions"), {version: [] for version in told}
    measuring.announce(2 * len(todo) * repeat, f"{len(todo)} answers and two versions of the instructions, {measuring.times(repeat)}")
    for _ in range(repeat):
        for version, text in told.items():
            every[version].append(asyncio.run(verdicts(todo, text)))
    if all(v == NONE for runs in every.values() for one in runs for v in one):
        sys.exit("The second model gave no reply at all, so nothing was written.")
    said = {version: runs[0] for version, runs in every.items()}
    rows = [{"id": a["id"], "question": a["question"], "answer": a["answer"], "context": material(a["question"], a["answer"], a["named"], a["pages"]), "truth": RIGHT if a["fit"] else WRONG,
             "before": b, "now": n} for a, b, n in zip(todo, said["before"], said["now"], strict=True)]  # fmt: skip
    each = {v: [count([row | {v: verdict} for row, verdict in zip(rows, run, strict=True)], v) for run in runs] for v, runs in every.items()}
    out.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "model": settings.REVIEWER, "before": before, "told": told, "counts": {v: runs[0] for v, runs in each.items()}, "counts_of_each_run": each, "rows": rows}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    with out.with_suffix(".csv").open("w", encoding="utf-8", newline="") as file:
        table = csv.DictWriter(file, list(rows[0]))
        table.writeheader()
        table.writerows(rows)
    for version in told:
        print(version, *each[version], sep="\n  ")
    print(f"Written to {out} and {out.with_suffix('.csv').name}. Next: uv run python scripts/future_agi_experiment.py send {out}")


def count(rows: list[dict], version: str) -> dict:
    false, true = ([r[version] for r in rows if r["truth"] == t] for t in (WRONG, RIGHT))
    return {"false_answers": len(false), "false_stopped": false.count(WRONG), "true_answers": len(true), "true_passed": true.count(RIGHT), "no_reply": (false + true).count(NONE)}


def reason(reply: httpx.Response) -> str:
    """Why they refused, in their words. An answer of a service can hold a key or a signed address, so our own two keys go, however short, everything long, and every secret that has a name."""
    text = reply.text
    for key in filter(None, map(os.getenv, ("FI_API_KEY", "FI_SECRET_KEY"))):
        text = text.replace(key, "[key]")
    return re.sub(r"\S{24,}", "[left out]", hide(text))[:300]


class Cloud:
    """Future AGI's dataset addresses. Any refusal ends the program with its reason, and with `then`: what one can do."""

    def __init__(self, then: str = BY_HAND) -> None:
        self.then = then
        self.api = httpx.Client(base_url=(os.getenv("FI_BASE_URL") or "https://api.futureagi.com").rstrip("/"), timeout=60, headers={"X-Api-Key": os.environ["FI_API_KEY"], "X-Secret-Key": os.environ["FI_SECRET_KEY"]})

    def call(self, method: str, path: str, **given) -> dict | list | str:
        try:
            reply = self.api.request(method, path, **given)
        except httpx.HTTPError as problem:
            sys.exit(f"{method} {path} could not be reached ({type(problem).__name__}).\n{self.then}")
        if reply.status_code >= 400:
            sys.exit(f"{method} {path} answered {reply.status_code}: {reason(reply)}\n{'The limit of the plan is reached. ' if reply.status_code in (402, 429) else ''}{self.then}")
        return reply.json().get("result")

    def template(self, name: str, owner: str) -> str | None:
        found = self.call("POST", "/model-hub/eval-templates/list/", json={"search": name, "owner_filter": owner, "page_size": 50})["items"]
        return next((t["id"] for t in found if t["name"] == name), None)

    def table(self, dataset: str) -> tuple[dict[str, str], list[dict]]:
        """({name of a column: its id}, the rows)"""
        got = self.call("GET", f"/model-hub/develops/{dataset}/get-dataset-table/", params={"page_size": 100})
        return {c["name"]: c["id"] for c in got.get("column_config") or []}, got.get("table") or []

    def wait(self, dataset: str, names: list[str], rows: int, seconds: float = 900) -> dict[str, str]:
        """Until each of these columns has a value in every row. An upload and an evaluation both go on after the reply."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            columns, table = self.table(dataset)
            if set(names) <= columns.keys() and len(table) == rows:
                cells = [row.get(columns[name]) or {} for row in table for name in names]
                if all(str(c.get("cell_value") or "").strip() or c.get("status") == "error" for c in cells):
                    return columns
            time.sleep(3)
        sys.exit(f"After {seconds / 60:.0f} minutes the columns {', '.join(names)} are not complete. Look at the dataset in the dashboard: {dataset}\n{self.then}")

    def upload(self, name: str, file: str, sheet: bytes) -> str:
        return self.call("POST", "/model-hub/develops/create-dataset-from-local-file/", files={"file": (file, sheet, "text/csv")}, data={"new_dataset_name": name, "model_type": "GenerativeLLM"})["dataset_id"]

    def judge(self, dataset: str, columns: dict[str, str]) -> None:
        """groundedness on the column with the answers, as the running program asks it."""
        mapping = {"input": columns["question"], "output": columns["answer"], "context": columns["context"]}
        self.call("POST", f"/model-hub/develops/{dataset}/add_user_eval/", json={"name": JUDGE, "template_id": self.template(JUDGE, "system"), "config": {"mapping": mapping}, "run": True, "model": MODEL})

    def judge_the_rest(self, dataset: str) -> None:
        """Only the rows that have no score yet. This takes the number that the evaluation got in this dataset."""
        found = self.call("GET", f"/model-hub/develops/{dataset}/get_evals_list/", params={"eval_type": "user"})
        mine = next((e["id"] for e in (found.get("evals") or [] if isinstance(found, dict) else found or []) if e.get("name") == JUDGE), None)
        if not mine:
            sys.exit(f"The dataset has a column {JUDGE} and no evaluation of that name. Delete {KEPT.name} in .cache and start again.")
        self.call("POST", f"/model-hub/develops/{dataset}/start_evals_process/", json={"user_eval_ids": [mine], "failed_only": True})


def passed(cell: dict) -> bool | None:
    """None: no score yet, or a word nobody knows, which is no yes and no no."""
    value = str(cell.get("cell_value") or "").strip()
    if cell.get("status") == "error" or not value:
        return None
    if value.lower().startswith(("pass", "fail")):
        return value.lower().startswith("pass")
    try:
        return float(value) >= PASS
    except ValueError:
        return None


def test_set() -> list[dict]:
    """The 60 answers as `scores` sends them, with the lines that the running program would send."""
    return [{"id": a["id"], "question": a["question"], "answer": a["answer"], "context": material(a["question"], a["answer"], a["named"], a["pages"]), "truth": RIGHT if a["fit"] else WRONG} for a in cases()]


def scores() -> None:
    if missing := missing_keys():
        sys.exit(f"{' and '.join(missing)} missing. Put both keys of Future AGI into .env. Nothing was sent.")
    anew = f"delete .cache/{KEPT.name} and start again: that makes a new one."
    rows, cloud = test_set(), Cloud(f"Start the same command again later: it goes on where it stopped. If somebody has deleted the dataset, {anew}")
    text = io.StringIO()
    table = csv.DictWriter(text, ["question", "answer", "context", "truth"], extrasaction="ignore")
    table.writeheader()
    table.writerows(rows)
    sheet = text.getvalue().encode()
    of = hashlib.sha256(sheet).hexdigest()
    kept = json.loads(KEPT.read_text(encoding="utf-8")) if KEPT.is_file() else {}
    if kept.get("of") == of and kept.get("counted"):  # the same scores under a new date would look like a second measurement
        sys.exit(f'The scores of the dataset "{kept["name"]}" were counted on {kept["counted"]}. Nothing was asked and nothing written. To measure once more, {anew}')
    if kept.get("of") != of:  # none yet, or one of other answers
        kept = {"of": of, "name": f"Putright, 60 test answers, {time.strftime('%Y-%m-%d %H%M')}"}
        kept["dataset"] = cloud.upload(kept["name"], "putright-test-answers.csv", sheet)
        KEPT.parent.mkdir(exist_ok=True)
        KEPT.write_text(json.dumps(kept), encoding="utf-8")
    columns = cloud.wait(kept["dataset"], ["question", "answer", "context", "truth"], len(rows))
    if JUDGE not in columns:
        cloud.judge(kept["dataset"], columns)
    elif None in scored(cloud, kept["dataset"], rows).values():
        cloud.judge_the_rest(kept["dataset"])
        time.sleep(20)  # until then the old errors may still stand in the cells
    cloud.wait(kept["dataset"], [JUDGE], len(rows))
    found = scored(cloud, kept["dataset"], rows)
    print(f'The dataset "{kept["name"]}" holds {len(rows)} answers. In the dashboard: Datasets.')
    if left := [x for x, verdict in found.items() if verdict is None]:
        sys.exit(f"{len(left)} of {len(rows)} have no score, which happens when the evaluations of the hour are used up. Nothing was written. {cloud.then}")
    report(kept["name"], rows, found)
    KEPT.write_text(json.dumps(kept | {"counted": time.strftime("%Y-%m-%d")}), encoding="utf-8")


def scored(cloud: Cloud, dataset: str, rows: list[dict]) -> dict[str, bool | None]:
    """{answer: did it pass}. A row is found by its words, because nobody promises that the rows keep their order."""
    columns, table = cloud.table(dataset)
    cells = {" ".join(str((row.get(columns["answer"]) or {}).get("cell_value")).split()): row.get(columns[JUDGE]) or {} for row in table}
    return {r["id"]: passed(cells.get(" ".join(r["answer"].split()), {})) for r in rows}


def report(name: str, rows: list[dict], found: dict[str, bool]) -> None:
    """The scores beside those of 24 December, when each answer was sent by itself."""
    alone = {x: a[JUDGE]["passed"] for x, a in json.loads((ROOT / "evidence" / "cloud-evals.json").read_text(encoding="utf-8"))["answers"].items()}
    false, true = ([found[r["id"]] for r in rows if r["truth"] == t] for t in (WRONG, RIGHT))
    totals = {"false_answers": len(false), "false_stopped": false.count(False), "true_answers": len(true), "true_passed": true.count(True)}
    differs = [x for x, verdict in found.items() if verdict != alone[x]]
    out = new_file("cloud-dataset")
    kept = {"date": time.strftime("%Y-%m-%d"), "command": "uv run python scripts/future_agi_experiment.py scores", "commit": this_commit(), "dataset": name, "evaluation": JUDGE, "model": MODEL, "totals": totals,
            "compared_with": "evidence/cloud-evals.json", "same_verdict": len(found) - len(differs), "other_verdict": differs, "answers": {r["id"]: {"true": r["truth"] == RIGHT, "passed": found[r["id"]]} for r in rows}}  # fmt: skip
    out.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{JUDGE} stopped {totals['false_stopped']} of {len(false)} false answers and passed {totals['true_passed']} of {len(true)} true ones.")
    print(f"Sent one by one, {len(found) - len(differs)} of {len(found)} got the same verdict.{' Another one: ' + ', '.join(differs) if differs else ''}\nWritten to {out}")


def send(file: Path) -> None:
    if missing := missing_keys():
        sys.exit(f"{' and '.join(missing)} missing. Put both keys of Future AGI into .env. Nothing was sent.")
    made, cloud = json.loads(file.read_text(encoding="utf-8")), Cloud()
    name = f"Putright, second model, {made['before']} and {made['date']}, {time.strftime('%H%M%S')}"
    sheet = file.with_suffix(".csv")
    dataset = cloud.upload(name, sheet.name, sheet.read_bytes())
    columns = cloud.wait(dataset, ["question", "answer", "context", "truth", "before", "now"], len(made["rows"]))
    ours = cloud.template(AGREES, "user") or cloud.call("POST", "/model-hub/eval-templates/create-v2/", json={
        "name": AGREES, "eval_type": "code", "code": CODE, "code_language": "python", "output_type": "pass_fail", "pass_threshold": 0.5, "tags": ["Hallucination"],
        "description": "Does the second model's verdict on an answer agree with the truth?"})["id"]  # fmt: skip
    asked = {f"second-model-{version}": (ours, {"output": columns[version], "expected": columns["truth"]}) for version in ("before", "now")}
    for evaluation, (template, mapping) in asked.items():
        cloud.call("POST", f"/model-hub/develops/{dataset}/add_user_eval/", json={"name": evaluation, "template_id": template, "config": {"mapping": mapping}, "run": True})
    cloud.judge(dataset, columns)
    cloud.wait(dataset, [*asked, JUDGE], len(made["rows"]))
    print(f'The dataset "{name}" holds {len(made["rows"])} answers. In the dashboard: Datasets.')
    for s in cloud.call("GET", f"/model-hub/dataset/{dataset}/eval-stats/") or []:
        print(f"  {s.get('name')}: {s.get('total_pass_rate')} of 100 passed")
    print("groundedness judges the answers themselves, so 24 of its 60 should pass. The other two say how often the second model was right.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    given, repeat = words(), 1
    if "--repeat" in given:
        at = given.index("--repeat")
        repeat = int(given[at + 1]) if given[at + 1 : at + 2] and given[at + 1].isdigit() and int(given[at + 1]) else sys.exit("--repeat needs a number from 1 on.")
        del given[at : at + 2]
    before = given[given.index("--before") + 1] if "--before" in given[:-1] else "f7d5972"
    if given[:1] == ["ask"]:
        ask(before, repeat)
    elif given[:1] == ["send"] and len(given) == 2:
        send(Path(given[1]))
    elif given == ["scores"]:
        scores()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
