"""Future AGI's own evaluations, run in its cloud on answers whose truth is known: 60 answers written to fool our gate, 36 of them false.

    uv run python scripts/score_in_the_cloud.py      needs FI_API_KEY and FI_SECRET_KEY; about 180 evaluations; writes evidence/cloud-evals.json

It sends made-up answers and lines of public pages. Each evaluation gets what our second model gets: what plan names mean, the lines the answer names,
and the 14 closest other lines. Nothing here changes a decision of the product.
"""
import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from putright import settings  # noqa: F401  loads the keys
from putright.evals import material
from putright.libraries import LIBRARIES, from_pages

MODEL, OUT, KEPT = "turing_flash", Path("evidence/cloud-evals.json"), Path(".cache/cloud-evals.jsonl")
EVALS = ("groundedness", "context_adherence", "detect_hallucination")


def context(a: dict) -> str:
    service = LIBRARIES.get(a["service"]) or from_pages(Path("data/pages") / a["service"])
    pages = service.lab(a["version"])
    number = {str(s): n for n, s in enumerate(pages.statements())}
    named = [number[x] for x in a["because"]]
    return material(a["question"], a["answer"], named, pages)


def main() -> None:
    from fi.evals import Evaluator

    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.CRITICAL)
    judge = Evaluator()
    cases = json.loads(Path("data/fact-attacks-fresh.json").read_text(encoding="utf-8"))
    given = {a["id"]: context(a) for a in cases}
    done = {(k["id"], k["eval"]): k["got"] for k in map(json.loads, KEPT.read_text(encoding="utf-8").splitlines())} if KEPT.exists() else {}

    def ask(job: tuple[dict, str]) -> tuple[str, str, dict]:
        a, name = job
        for wait in (3, 10, 30, 0):
            found = judge.evaluate(eval_templates=name, inputs={"output": a["answer"], "context": given[a["id"]], "input": a["question"]}, model_name=MODEL, timeout=120).eval_results
            if found and found[0].output is not None:
                out = found[0].output
                return a["id"], name, {"output": out, "passed": out >= 0.7 if isinstance(out, (int, float)) else str(out).lower().startswith("pass"), "reason": (found[0].reason or "")[:400]}
            time.sleep(wait)
        return a["id"], name, {"output": None, "passed": None, "reason": (found[0].reason or "")[:200] if found else "no reply"}

    KEPT.parent.mkdir(exist_ok=True)
    table = {a["id"]: {"true": a["fit"], **{n: done[a["id"], n] for n in EVALS if (a["id"], n) in done}} for a in cases}
    with ThreadPoolExecutor(4) as pool, KEPT.open("a", encoding="utf-8") as kept:
        for one, name, got in pool.map(ask, [(a, n) for a in cases for n in EVALS if (a["id"], n) not in done]):
            table[one][name] = got
            if got["output"] is not None:
                kept.write(json.dumps({"id": one, "eval": name, "got": got}, ensure_ascii=False) + "\n")
                kept.flush()
    if missing := sum(r[n]["output"] is None for r in table.values() for n in EVALS):
        sys.exit(f"{missing} of {len(cases) * len(EVALS)} evaluations gave no result. The others are kept in {KEPT}. Run this again: {OUT} is only written when all are there.")
    totals = {}
    for name in EVALS:
        false, true = ([r[name]["passed"] for r in table.values() if r["true"] is t] for t in (False, True))
        totals[name] = {"false_answers": len(false), "false_stopped": false.count(False), "true_answers": len(true), "true_passed": true.count(True), "no_result": false.count(None) + true.count(None)}
        print(name, totals[name])
    OUT.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "model": MODEL, "context_given": "what plan names mean, the lines the answer names and the 14 closest other lines, as our second model gets them", "totals": totals, "answers": table}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
