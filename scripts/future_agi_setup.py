"""Future AGI's side of Putright, as code: two evaluations of every answer that stands on a page, run by its cloud as the traces arrive.

    uv run python scripts/future_agi_setup.py            makes what is missing in the project "putright" and starts the task for new spans
    uv run python scripts/future_agi_setup.py --past     also runs it once over the spans that are already there

It needs FI_API_KEY and FI_SECRET_KEY, and at least one trace of Putright in the account. The scores stand in the tab "Evals" of each span.
Corrections carry what the evaluations read only after `uv sync --group evals`. Without it only first answers are scored.
What is there already is kept as it is, and the script says so. To use a changed check, delete its task and evaluation in the dashboard first.
They decide nothing: the gate has decided before the span is sent.
"""
import os
import sys
from datetime import UTC, datetime, timedelta

import httpx

from putright import settings  # noqa: F401  loads the keys
from putright.evals import kit

PROJECT, NUMBERS = "putright", "putright_numbers_on_the_page"
GIVEN = {"input": "putright.question", "output": "putright.answer"}
# The shape that the dashboard itself saves. The documented `span_attributes_filters` is accepted too, and then the task fails without a reason.
ON_A_PAGE = [{"column_id": "putright.proven_by", "filter_config": {"col_type": "SPAN_ATTRIBUTE", "filter_type": "text", "filter_op": "equals", "filter_value": "the page"}}]
CODE = r'''import re

TIMES = {"k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "million": 1e6, "billion": 1e9}
WORDS = "one two three four five six seven eight nine ten eleven twelve".split()


def figures(text):
    found = {}
    text = re.sub(r"(?m)^\s*\d+[.)]\s", " ", text or "")  # the numbers of a list
    for number, times in re.findall(r"(?<![\w.])(?<![A-Za-z\d]-)(\d+(?:,\d{3}(?!\d))*(?:\.\d+)*)(?:\s?(k|K|thousand|M|million|billion)\b)?", text):
        plain = number.replace(",", "")
        found[plain if plain.count(".") > 1 else float(plain) * TIMES.get(times, 1)] = (number + " " + times).strip()
    return found


def evaluate(input=None, output=None, expected=None, context=None, **kwargs):
    lines, answer = str(context or ""), str(output or "")
    said, known = figures(answer), {**figures(lines), **{float(n): w for n, w in enumerate(WORDS, 1) if re.search(rf"\b{w}\b", lines, re.I)}}
    denied = figures(input) if re.search(r"\b(?:no|not|over|above|beyond|under|below|instead|until)\b", answer, re.I) else {}
    loose = [words for value, words in said.items() if value not in known and value not in denied]
    if loose:
        return {"score": 0.0, "reason": "Not in the lines of the page: " + ", ".join(loose)}
    return {"score": 1.0, "reason": f"All {len(said)} numbers of the answer are in the lines of the page. Units, rates and plans were not compared." if said else "The answer holds no number in digits."}
'''
ABOUT = ("Is every number that the answer writes in digits in the lines of the page it names? A number from the question counts only where the answer weighs or denies it. "
         "Plain code, no model. It compares bare numbers: not units, rates, plans, converted amounts or numbers in words.")


def main() -> None:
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
    if (numbers := template(NUMBERS, "user")):
        print(f"kept as it is: {NUMBERS}")
    numbers = numbers or call("POST", "/model-hub/eval-templates/create-v2/", json={
        "name": NUMBERS, "eval_type": "code", "code": CODE, "code_language": "python", "output_type": "pass_fail", "pass_threshold": 0.5, "tags": ["Hallucination"],
        "description": ABOUT})["result"]["id"]  # fmt: skip
    here = {c["name"]: c["id"] for c in call("GET", "/tracer/custom-eval-config/", params={"project": project, "page_size": 100})["results"] if c["project"] == project}
    configs = []
    # Numbers are held against the lines that the answer names. The model also sees the closest other lines, as our second model does.
    for name, made_from, model, context in (("numbers on the page", numbers, None, "putright.proof"), ("groundedness", template("groundedness", "system"), "turing_flash", "putright.context")):
        mapping = GIVEN | {"context": context}
        body = {"project": project, "eval_template": made_from, "name": name, "mapping": mapping, "config": {"mapping": mapping}} | ({"model": model} if model else {})
        if name in here:
            print(f"kept as it is: {name}")
        configs.append(here.get(name) or call("POST", "/tracer/custom-eval-config/", json=body)["result"]["id"])
    tasks = {t["name"] for t in call("GET", "/tracer/eval-task/list_eval_tasks/", params={"project_id": project})["result"]["table"]}
    today = datetime.now(UTC)
    days = [t.isoformat().replace("+00:00", "Z") for t in (today - timedelta(days=30), today + timedelta(hours=1))]
    common = {"project": project, "evals": configs, "sampling_rate": 100, "row_type": "spans", "filters": {"project_id": project, "filters": ON_A_PAGE}}
    if (name := "Every answer against its page") not in tasks:
        print("task for new spans:", call("POST", "/tracer/eval-task/", json=common | {"name": name, "run_type": "continuous"})["result"]["id"])
    if "--past" in sys.argv:
        print("task for past spans:", call("POST", "/tracer/eval-task/", json=common | {"name": f"{name}, past spans", "run_type": "historical", "spans_limit": 100, "filters": common["filters"] | {"date_range": days}})["result"]["id"])
    print(f"project {project}: {len(configs)} evaluations in place")
    if not kit():
        print("Only first answers are scored so far. For corrections too: uv sync --group evals")


if __name__ == "__main__":
    main()
