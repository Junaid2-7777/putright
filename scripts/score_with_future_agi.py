"""Score finished repairs with Future AGI's evaluation kit, and attach the scores to traces.

  python scripts/score_with_future_agi.py .cache/runs/0.13.0-dev-e.json

Three custom metrics, none of which asks a model for its opinion:
  proof_repeats       run the stored proof again in a fresh sealed container
  nothing_removed     no removed name is left in the corrected code
  message_is_exact    the message carries exactly the proven code, and says what was and was not checked
"""
import json
import logging
import sys
import warnings
from collections import defaultdict
from pathlib import Path

warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)
from fi.alk.evals.otel import enable_auto_enrichment  # noqa: E402
from fi.evals import evaluate  # noqa: E402
from fi.evals.local.registry import get_registry  # noqa: E402
from fi.evals.metrics.base_metric import BaseMetric  # noqa: E402
from fi.evals.metrics.hallucination.types import HallucinationInput  # noqa: E402

from putright.lab import Lab  # noqa: E402
from putright.proof import Rejected, prove  # noqa: E402
from putright.snippets import imports  # noqa: E402
from putright.tracing import span, start  # noqa: E402

EXTRAS = ("llama-index-llms-openai", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")


def result(ok: bool, reason: str) -> dict:
    return {"output": float(ok), "reason": reason}


class ProofRepeats(BaseMetric[HallucinationInput]):
    metric_name = "proof_repeats"

    def compute_one(self, inputs):
        case = json.loads(inputs.response)
        lab = Lab("llama-index-core", "llama_index.core", case["release"], EXTRAS)
        if case["proof"].get("kind") == "imports":
            pairs = [tuple(m["new"]) for m in case["proof"]["moves"] if not m["package"]]
            bad = [p for p, v in lab.probe(pairs).items() if v != "ok"]
            return result(not bad, f"{len(pairs)} new imports checked again on {case['release']}" + (f"; failed: {bad}" if bad else ""))
        try:
            return result(True, prove(case["code"], case["proof"]["setup"], case["proof"]["check"], lab, [tuple(g) for g in case["gone"]]).label())
        except Rejected as why:
            return result(False, str(why)[-400:])


class NothingRemoved(BaseMetric[HallucinationInput]):
    metric_name = "nothing_removed"

    def compute_one(self, inputs):
        case = json.loads(inputs.response)
        left = {tuple(g) for g in case["gone"]} & set(imports(case["code"], "llama_index"))
        return result(not left, f"still uses {sorted(left)}" if left else "no removed import is left")


class MessageIsExact(BaseMetric[HallucinationInput]):
    metric_name = "message_is_exact"

    def compute_one(self, inputs):
        case = json.loads(inputs.response)
        carries = f"```python\n{case['code']}\n```" in case["message"]
        limits = "I did not run the rest of your code" in case["message"] or "It has not been run with your data or a real model" in case["message"]
        return result(carries and limits, "message carries the proven code and its limits" if carries and limits else "message differs from what was proven, or hides its limits")


METRICS = {"proof_repeats": ProofRepeats, "nothing_removed": NothingRemoved, "message_is_exact": MessageIsExact}
for name, metric in METRICS.items():
    get_registry().register(name, metric)

run = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
where, totals = start(), defaultdict(list)
enable_auto_enrichment()
for case in run["cases"]:
    if case["status"] != "repaired":
        continue
    with span("score one repair", "EVALUATOR", {"thread": case["thread"], "release": run["after"]}, session=case["id"]) as s:
        given = json.dumps(case | {"release": run["after"]})
        scores = {}
        for name in METRICS:
            r = evaluate(name, output=given, context=case["url"], input=f"repair for thread {case['thread']}")
            scores[name] = r.score
            totals[name].append(r.score)
            s.score(name, r.score >= 1.0, r.reason)
        s.output(scores)
    print(case["thread"], case["method"], scores)
print("\n" + "\n".join(f"{name}: {sum(v):.0f} of {len(v)}" for name, v in totals.items()) + f"\nScores were added to traces in {where}.")
