"""Future AGI's side of Putright, as code: two evaluations of every answer that stands on a page, run by its cloud as the traces arrive.

    uv run python scripts/future_agi_setup.py            makes what is missing in the project "putright" and starts the task for new spans
    uv run python scripts/future_agi_setup.py --past     also runs it once over the spans that are already there
    uv run python scripts/future_agi_setup.py --try      tries our own evaluation here on answers whose truth is known. No key, a second, nothing is sent

One is Future AGI's `groundedness`. The other is ours, scripts/future_agi_amounts.py: every amount with its unit, its period and its plan. It took the place of one that
compared bare numbers and stopped none of the 36 false answers in data/fact-attacks-fresh.json, see evidence/amounts-check.json.

It needs FI_API_KEY and FI_SECRET_KEY, and at least one trace of Putright in the account. The scores stand in the tab "Evals" of each span.
What is there already is kept as it is, and the script says so. To use a changed check, delete its task and evaluation in the dashboard first.
These two decide nothing, because the span is sent when all is decided. What may stop an answer is asked before that: objection() in src/putright/evals.py.
"""
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from putright import settings  # noqa: F401  loads the keys
from putright.cloud import missing_keys
from putright.evals import material
from putright.libraries import LIBRARIES, from_pages

PROJECT, AMOUNTS, EARLIER = "putright", "putright_amounts_with_unit_period_plan", ("numbers on the page", "Every answer against its page")
CHECK = Path(__file__).with_name("future_agi_amounts.py")
GIVEN = {"input": "putright.question", "output": "putright.answer"}
# The shape that the dashboard itself saves. The documented `span_attributes_filters` is accepted too, and then the task fails without a reason.
ON_A_PAGE = [{"column_id": "putright.proven_by", "filter_config": {"col_type": "SPAN_ATTRIBUTE", "filter_type": "text", "filter_op": "equals", "filter_value": "the page"}}]
ABOUT = ("Does the page give every amount of the answer with the same unit, for the same period and for the same plan? Plain code, no model. "
         "It judges amounts only: a false sentence without one passes.")


def try_it() -> dict:
    """{file: how many false answers it stops, and how many true ones it lets pass}. Each answer comes with what a span of it would carry."""
    from future_agi_amounts import evaluate

    data, found = CHECK.parents[1] / "data", {}
    for file in ("fact-attacks-fresh", "fact-attacks", "fact-attacks-reviewer", "amount-attacks"):
        cases, passed = json.loads((data / f"{file}.json").read_text(encoding="utf-8")), {}
        for a in cases:
            pages = (LIBRARIES.get(a.get("service", "docker-hub")) or from_pages(data / "pages" / a["service"])).lab(a["version"])
            number = {str(s): n for n, s in enumerate(pages.statements())}
            passed[a["id"]] = evaluate(input=a["question"], output=a["answer"], context=material(a["question"], a["answer"], [number[x] for x in a["because"]], pages))["score"] >= 0.5
        false, true = ([passed[a["id"]] for a in cases if a["fit"] is fit] for fit in (False, True))
        found[file] = {"false_answers": len(false), "false_stopped": false.count(False), "true_answers": len(true), "true_passed": true.count(True)}
    return found


def main() -> None:
    if "--try" in sys.argv:
        for file, n in try_it().items():
            print(f"{file}: stops {n['false_stopped']} of {n['false_answers']} false answers, lets {n['true_passed']} of {n['true_answers']} true ones pass")
        return
    if missing := missing_keys():
        sys.exit(f"{' and '.join(missing)} missing. Put both keys of Future AGI into .env: its dashboard shows them under Settings, API Keys. Without keys only --try works.")
    api = httpx.Client(base_url=os.getenv("FI_BASE_URL") or "https://api.futureagi.com", headers={"X-Api-Key": os.environ["FI_API_KEY"], "X-Secret-Key": os.environ["FI_SECRET_KEY"]}, timeout=60)

    def call(method: str, path: str, **given) -> dict:
        reply = api.request(method, path, **given)
        if reply.status_code >= 400:
            sys.exit(f"{method} {path} answered {reply.status_code}: {reply.text[:500]}")
        return reply.json()

    def template(name: str, owner: str) -> str | None:
        found = call("POST", "/model-hub/eval-templates/list/", json={"search": name, "owner_filter": owner, "page_size": 50})["result"]["items"]
        return next((t["id"] for t in found if t["name"] == name), None)

    projects = call("GET", "/tracer/project/list_projects/", params={"page_size": 100, "project_type": "observe"})["result"]["table"]
    project = next((p["id"] for p in projects if p["name"] == PROJECT), None) or sys.exit(f"No project {PROJECT!r} yet. Run Putright once with the keys set, so that a trace arrives.")
    if (amounts := template(AMOUNTS, "user")):
        print(f"kept as it is: {AMOUNTS}")
    amounts = amounts or call("POST", "/model-hub/eval-templates/create-v2/", json={
        "name": AMOUNTS, "eval_type": "code", "code": CHECK.read_text(encoding="utf-8"), "code_language": "python", "output_type": "pass_fail", "pass_threshold": 0.5, "tags": ["Hallucination"],
        "description": ABOUT})["result"]["id"]  # fmt: skip
    here = {c["name"]: c["id"] for c in call("GET", "/tracer/custom-eval-config/", params={"project": project, "page_size": 100})["results"] if c["project"] == project}
    configs = []
    for name, made_from, model in (("amounts with unit, period and plan", amounts, None), ("groundedness", template("groundedness", "system"), "turing_flash")):
        mapping = GIVEN | {"context": "putright.context"}  # our check finds in it the lines that the answer names. The model also sees the closest other lines, as our second model does
        body = {"project": project, "eval_template": made_from, "name": name, "mapping": mapping, "config": {"mapping": mapping}} | ({"model": model} if model else {})
        if name in here:
            print(f"kept as it is: {name}")
        configs.append(here.get(name) or call("POST", "/tracer/custom-eval-config/", json=body)["result"]["id"])
    tasks = {t["name"] for t in call("GET", "/tracer/eval-task/list_eval_tasks/", params={"project_id": project})["result"]["table"]}
    today = datetime.now(UTC)
    days = [t.isoformat().replace("+00:00", "Z") for t in (today - timedelta(days=30), today + timedelta(hours=1))]
    common = {"project": project, "evals": configs, "sampling_rate": 100, "row_type": "spans", "filters": {"project_id": project, "filters": ON_A_PAGE}}
    if EARLIER[0] in here or EARLIER[1] in tasks:
        print(f'The evaluation "{EARLIER[0]}" and the task "{EARLIER[1]}" are of an earlier version. Delete both in the dashboard, or every answer is scored twice.')
    if (name := "Every answer: amounts and groundedness") not in tasks:
        print("task for new spans:", call("POST", "/tracer/eval-task/", json=common | {"name": name, "run_type": "continuous"})["result"]["id"])
    if "--past" in sys.argv and (past := f"{name}, past spans") in tasks:
        print(f'The task "{past}" is there already, and a second one would use the free evaluations twice. To run it again, delete it in the dashboard first.')
    elif "--past" in sys.argv:
        print("task for past spans:", call("POST", "/tracer/eval-task/", json=common | {"name": past, "run_type": "historical", "spans_limit": 100, "filters": common["filters"] | {"date_range": days}})["result"]["id"])
    print(f"project {project}: {len(configs)} evaluations in place")


if __name__ == "__main__":
    main()
