"""Score Putright's work with Future AGI's evaluation kit, and attach every score to a trace. Needs: uv sync --group evals

  python scripts/score_with_future_agi.py repairs .cache/dev.db     finished repairs in a ledger
  python scripts/score_with_future_agi.py facts                     true and false answers about a page, data/fact-attacks*.json

repairs: the scores that every repair gets inside the product (src/putright/evals.py), and for code one more: `proof_repeats` runs the
  stored proof again in a fresh sealed container.
facts: the kit's own `faithfulness` and our metric `stands_on_the_page` both judge the same answers, so the two can be compared.
  Without the extra agent-learning-kit[nli], `faithfulness` compares words instead of asking a language model. The result says which it was.
No model of ours is asked anything.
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
from putright import evals  # noqa: E402
from putright.lab import LabError  # noqa: E402
from putright.libraries import LIBRARIES, from_pages  # noqa: E402
from putright.proof import Rejected, prove  # noqa: E402
from putright.tracing import span, start  # noqa: E402

OUT = Path("evidence/future-agi-scores.json")
if not evals.kit():
    raise SystemExit("Future AGI's kit is not installed. Run: uv sync --group evals")


def proof_repeats(row: dict, library: str) -> dict:
    proof, lab = row["proof"], LIBRARIES[library].lab(row["after_release"])
    try:
        if proof["kind"] == "imports":
            bad = [p for p, v in lab.probe([tuple(p) for p in proof["imports"]]).items() if v != "ok"]
            points, why = not bad, f"{len(proof['imports'])} imports tried again" + (f"; failed: {bad}" if bad else "")
        else:
            lab = lab.plus(*proof["added"]) if proof.get("added") else lab
            points, why = True, prove(row["code"], proof["setup"], proof["check"], lab, [tuple(g) for g in proof["removed"]], row["old"], fresh=False).label()
    except (Rejected, LabError) as problem:
        points, why = False, str(problem)[-400:]
    with span("score the proof by repeating it", "EVALUATOR", {"answer": row["id"]}, session=row["id"]) as s:
        s.score("proof_repeats", points, why)
    return {"name": "proof_repeats", "metric": "proof_repeats", "score": float(points), "why": why}


def repairs(ledger: str) -> dict:
    base = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
    base.row_factory = sqlite3.Row
    library = base.execute("select value from settings where key='library'").fetchone()[0].strip('"')
    about, table = LIBRARIES[library], {}
    for row in map(dict, base.execute("select a.id, a.question, r.status, r.method, r.after_release, r.code, r.message, r.proof, coalesce(a.original_body, a.body) as old from repairs r join answers a on a.id=r.answer where r.status='repaired' and r.method='agent' order by r.id")):
        row["proof"] = json.loads(row["proof"])
        found = evals.score(row, row, about.lab(row["after_release"]) if about.pages else None) + ([] if about.pages else [proof_repeats(row, library)])
        table[f"{row['id']} on {row['after_release']}"] = {f["name"]: {"score": f["score"], "reason": f["why"]} for f in found}
        print(row["id"], {f["name"]: f["score"] for f in found}, flush=True)
    return table


def facts() -> dict:
    table, services = {}, {"docker-hub": LIBRARIES["docker-hub"], "cloudflare-workers": from_pages(Path("data/pages/cloudflare-workers"))}
    for a in (x for file in ("fact-attacks", "fact-attacks-fresh") for x in json.loads(Path(f"data/{file}.json").read_text(encoding="utf-8"))):
        row = {"status": "repaired", "method": "lookup", "code": "", "message": f"\n\n{a['answer']}", "proof": {"lines": [{"text": x} for x in a["because"]]}}
        found = {f["name"]: f["score"] for f in evals.score({"id": a["id"], "question": a["question"]}, row, services[a.get("service", "docker-hub")], in_cloud=False)}
        table[a["id"]] = {"set": "fresh" if "first" in a else "seen", "true": a["fit"], "faithfulness": found["faithfulness"], "stands_on_the_page": found["stands_on_the_page"]}
    return table


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    where = start()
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
                totals[name].append(r["score"])
        for name, v in totals.items():
            print(f"{name:26} {sum(x >= 1 for x in v)} of {len(v)} full marks, mean {sum(v) / len(v):.2f}")
    kept[sys.argv[1] if len(sys.argv) < 3 else f"repairs in {Path(sys.argv[2]).stem}"] = {"date": time.strftime("%Y-%m-%d"), "faithfulness_by": evals.faithfulness_by(), "scores": table}
    OUT.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"faithfulness was measured by {evals.faithfulness_by()}. Every score is in a trace in {where}, and in {OUT}.")


main()
