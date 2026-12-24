"""Score Putright's work as the product does it, and attach every score to a trace.

  uv run python scripts/score_with_future_agi.py repairs .cache/dev.db     finished repairs in a ledger
  uv run python scripts/score_with_future_agi.py facts                     true and false answers about a page, data/fact-attacks*.json

repairs: the scores that every repair gets inside the product (src/putright/evals.py), and for code one more: `proof_repeats` runs the
  stored proof again in a fresh sealed container. With the keys of Future AGI set, its cloud judges `groundedness` as well.
facts: our gate, and Future AGI's kit with `faithfulness` where its language model is installed, judge the same answers. Both run on this computer.
  The cloud's evaluations on such answers are in scripts/score_in_the_cloud.py.
Without its language model the kit only counts shared words, and we do not call that `faithfulness`: the script then says what to install.
No model of ours is asked anything. Each run writes a new file in evidence/, or the one behind --out.
"""
import json
import logging
import sqlite3
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path

from result_file import new_file, words

from putright import evals
from putright.lab import LabError
from putright.libraries import LIBRARIES, from_pages
from putright.proof import Rejected, prove
from putright.tracing import span, start

DATA = Path(__file__).parents[1] / "data"
INSTALL = 'uv sync --group evals && uv pip install "agent-learning-kit[nli]==0.3.9"'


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
    return {"name": "proof_repeats", "metric": "proof_repeats", "by": evals.OURS, "score": float(points), "why": why}


def repairs(ledger: str) -> dict:
    base = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
    base.row_factory = sqlite3.Row
    library = base.execute("select value from settings where key='library'").fetchone()[0].strip('"')
    about, table = LIBRARIES[library], {}
    for row in map(dict, base.execute("select a.id, a.question, r.status, r.method, r.after_release, r.code, r.message, r.proof, coalesce(a.original_body, a.body) as old from repairs r join answers a on a.id=r.answer where r.status='repaired' and r.method='agent' order by r.id")):
        row["proof"] = json.loads(row["proof"])
        found = evals.score(row, row, about.lab(row["after_release"]) if about.pages else None) + ([] if about.pages else [proof_repeats(row, library)])
        table[f"{row['id']} on {row['after_release']}"] = {f["name"]: {"by": f["by"], "score": f["score"], "reason": f["why"]} for f in found}
        print(row["id"], {f["name"]: f["score"] for f in found}, flush=True)
    return table


def facts(files: tuple[str, ...] = ("fact-attacks", "fact-attacks-fresh", "fact-attacks-reviewer"), understands: bool | None = None) -> dict:
    """{id: what each judge said}. understands: whether the kit has its language model."""
    table, understands = {}, evals.reads() if understands is None else understands
    for file in files:
        for a in json.loads((DATA / f"{file}.json").read_text(encoding="utf-8")):
            service = LIBRARIES.get(a.get("service", "docker-hub")) or from_pages(DATA / "pages" / a["service"])
            given = a["question"], a["answer"], a["because"]
            table[a["id"]] = {"set": file, "true": a["fit"], "stands_on_the_page": evals.stands(*given, service.lab(a["version"]).names)[0]}
            if understands:
                table[a["id"]]["faithfulness"] = evals.faithful(*given)[0]
    return table


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)
    what, *ledger = words() or [""]
    if what not in ("facts", "repairs") or (what == "repairs") != bool(ledger):
        sys.exit(__doc__)
    if understands := bool(evals.reads() and evals.kit(wait=1800)):  # the first time it fetches 740 MB
        print("faithfulness is judged by the kit's language model.")
    else:
        print(f"faithfulness is left out: the kit's language model is not on this computer. To add it: {INSTALL}")
    where, out = start(), new_file("future-agi-scores")
    if what == "facts":
        table = facts(understands=understands)
        for file, name in dict.fromkeys((r["set"], n) for r in table.values() for n in r if n not in ("set", "true")):
            false, true = ([r[name] >= evals.PASS for r in table.values() if r["true"] is t and r["set"] == file] for t in (False, True))
            print(f"{file:24}{name:20} false answers passed: {sum(false)} of {len(false)}   true answers refused: {len(true) - sum(true)} of {len(true)}")
    else:
        table, totals = repairs(ledger[0]), defaultdict(list)
        for scores in table.values():
            for name, r in scores.items():
                totals[f"{r['by']}: {name}"].append(r["score"])
        for name, v in totals.items():
            print(f"{name:36} {sum(x >= 1 for x in v)} of {len(v)} full marks, mean {sum(v) / len(v):.2f}")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "of": " ".join([what, *(Path(x).stem for x in ledger)]), "faithfulness_by": "the kit's language model" if understands else None, "scores": table}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Every score is in a trace in {where}, and in {out}.")


if __name__ == "__main__":
    main()
