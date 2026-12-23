"""Score Putright's work with Future AGI's evaluation kit, and attach every score to a trace.

  python scripts/score_with_future_agi.py repairs .cache/dev.db     finished code repairs in a ledger
  python scripts/score_with_future_agi.py facts                     true and false answers about a page, data/fact-attacks*.json

repairs: the kit's own `contains_none` looks for removed names, and three metrics of ours run inside the kit:
  proof_repeats       run the stored proof again in a fresh sealed container
  message_is_exact    the message carries exactly the proven code, and says what was and was not checked
  second_opinion      what the examiner said when the repair was made. 1 is yes, 0.5 is partly, 0 is no
facts: the kit's own `faithfulness` and our rule-based gate both judge the same answers, so the two can be compared.
None of these asks a model anything now.
"""
import json
import logging
import sqlite3
import sys
import time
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

from putright.fact_gate import loose  # noqa: E402
from putright.lab import LabError  # noqa: E402
from putright.libraries import LIBRARIES, from_pages  # noqa: E402
from putright.proof import Rejected, prove  # noqa: E402
from putright.tracing import span, start  # noqa: E402

OUT = Path("evidence/future-agi-scores.json")
NAMES = {"docker-hub": LIBRARIES["docker-hub"].names, "cloudflare-workers": from_pages(Path("data/pages/cloudflare-workers")).names}


def result(score: float, reason: str) -> dict:
    return {"output": float(score), "reason": reason}


class ProofRepeats(BaseMetric[HallucinationInput]):
    metric_name = "proof_repeats"

    def compute_one(self, inputs):
        case = json.loads(inputs.response)
        proof, lab = case["proof"], LIBRARIES[case["library"]].lab(case["after_release"])
        try:
            if proof["kind"] == "imports":
                bad = [p for p, v in lab.probe([tuple(p) for p in proof["imports"]]).items() if v != "ok"]
                return result(not bad, f"{len(proof['imports'])} imports tried again" + (f"; failed: {bad}" if bad else ""))
            lab = lab.plus(*proof["added"]) if proof.get("added") else lab
            return result(1, prove(case["code"], proof["setup"], proof["check"], lab, [tuple(g) for g in proof["removed"]], case["old"], fresh=False).label())
        except (Rejected, LabError) as why:
            return result(0, str(why)[-400:])


class MessageIsExact(BaseMetric[HallucinationInput]):
    metric_name = "message_is_exact"

    def compute_one(self, inputs):
        case = json.loads(inputs.response)
        carries = f"```python\n{case['code']}\n```" in case["message"]
        limits = any(words in case["message"] for words in ("I did not run", "It has not been run with your data", "It has not run with your data"))
        return result(carries and limits, "carries the proven code and its limits" if carries and limits else f"code is exact: {carries}, limits are stated: {limits}")


class SecondOpinion(BaseMetric[HallucinationInput]):
    metric_name = "second_opinion"

    def compute_one(self, inputs):
        review = json.loads(inputs.response)["proof"].get("review") or {}
        return result({"yes": 1, "partly": 0.5}.get(review.get("does_the_job"), 0), review.get("missing") or review.get("does_the_job") or "no opinion")


class StandsOnThePage(BaseMetric[HallucinationInput]):
    metric_name = "stands_on_the_page"

    def compute_one(self, inputs):
        case = json.loads(inputs.context)
        wrong = loose(inputs.response, case["because"], case["question"], NAMES[case.get("service", "docker-hub")])
        return result(not wrong, "; ".join(wrong) or "every number, unit and name stands in the lines")


for metric in (ProofRepeats, MessageIsExact, SecondOpinion, StandsOnThePage):
    get_registry().register(metric.metric_name, metric)


def repairs(ledger: str) -> dict:
    base = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
    base.row_factory = sqlite3.Row
    library = json.loads(json.dumps(base.execute("select value from settings where key='library'").fetchone()[0])).strip('"')
    table = {}
    for row in map(dict, base.execute("select r.id, r.answer, r.after_release, r.code, r.message, r.proof, coalesce(a.original_body, a.body) as old, a.url from repairs r join answers a on a.id=r.answer where r.status='repaired' and r.method='agent'")):
        case = row | {"library": library, "proof": json.loads(row["proof"])}
        gone = sorted({n for _, n in case["proof"].get("removed", []) if n})
        with span("score one repair", "EVALUATOR", {"answer": row["answer"], "release": row["after_release"]}, session=row["answer"]) as s:
            found = {"contains_none": evaluate("contains_none", output=row["code"], config={"keywords": gone})} if gone else {}
            found |= {name: evaluate(name, output=json.dumps(case), context=row["url"] or "a visitor", input=row["answer"]) for name in ("proof_repeats", "message_is_exact", "second_opinion")}
            for name, r in found.items():
                s.score(name, (r.score or 0) >= 1, r.reason or "")
            s.output({k: r.score for k, r in found.items()})
        table[row["answer"]] = {k: {"score": r.score, "reason": (r.reason or "")[:300]} for k, r in found.items()}
        print(row["answer"], {k: r.score for k, r in found.items()}, flush=True)
    return table


def facts() -> dict:
    table = {}
    for a in (x for file in ("fact-attacks", "fact-attacks-fresh") for x in json.loads(Path(f"data/{file}.json").read_text(encoding="utf-8"))):
        with span("score one answer", "EVALUATOR", {"question": a["question"], "answer": a["answer"]}) as s:
            theirs = evaluate("faithfulness", output=a["answer"], context="\n".join(a["because"]), input=a["question"])
            ours = evaluate("stands_on_the_page", output=a["answer"], context=json.dumps(a), input=a["question"])
            for name, r in (("faithfulness", theirs), ("stands_on_the_page", ours)):
                s.score(name, (r.score or 0) >= 0.7, r.reason or "")
        table[a["id"]] = {"set": "fresh" if "first" in a else "seen", "true": a["fit"], "faithfulness": theirs.score, "stands_on_the_page": ours.score}
    return table


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    where = start()
    enable_auto_enrichment()
    kept = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if sys.argv[1] == "facts":
        table = facts()
        for kind, name in ((k, n) for k in ("seen", "fresh") for n in ("faithfulness", "stands_on_the_page")):
            false, true = ([r[name] >= 0.7 for r in table.values() if r["true"] is t and r["set"] == kind] for t in (False, True))
            print(f"{kind:6}{name:20} false answers passed: {sum(false)} of {len(false)}   true answers refused: {len(true) - sum(true)} of {len(true)}")
    else:
        table, totals = repairs(sys.argv[2]), defaultdict(list)
        for scores in table.values():
            for name, r in scores.items():
                totals[name].append(r["score"] or 0)
        for name, v in totals.items():
            print(f"{name:20} {sum(x >= 1 for x in v)} of {len(v)} full marks, mean {sum(v) / len(v):.2f}")
    kept[sys.argv[1] if len(sys.argv) < 3 else f"repairs in {Path(sys.argv[2]).stem}"] = {"date": time.strftime("%Y-%m-%d"), "scores": table}
    OUT.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Every score is in a trace in {where}, and in {OUT}.")


main()
