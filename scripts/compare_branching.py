"""A repair is sent back. Is it better to start over, or to go on from the step before the agent wrote it?

Takes every repair in a ledger that a second model objected to, and sends each back twice with the same objection: once as a new conversation, once from
the step recorded in TrajectDB. Both pass the same gate and the same second model. Nothing is written to the ledger.

  TRAJECTDB_URL=http://127.0.0.1:4318 python scripts/compare_branching.py .cache/dev.db branching
"""
import asyncio
import json
import random
import sqlite3
import statistics
import sys
from pathlib import Path

from putright.libraries import LIBRARIES
from putright.proof import Proof
from putright.repair import Case, repair
from putright.review import review
from putright.runs import before_the_repair

ledger, name = sys.argv[1:]
base = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
base.row_factory = sqlite3.Row
lab = LIBRARIES["llama-index"].lab
busy = asyncio.Semaphore(3)


async def once(row, way: str) -> dict:
    async with busy:
        old, objection = json.loads(row["proof"]), json.loads(row["proof"])["review"]["missing"]
        gone, before, after = [tuple(p) for p in old["removed"]], lab(row["before_release"]), lab(row["after_release"])
        case = Case(row["question"], row["original_body"] or row["body"], gone, before, after, objection=objection, sent_back=row["code"])
        if way == "went on":
            case.branch, case.lookups_left = before_the_repair(row["answer"]), 8
            assert case.branch, row["answer"]
            began_with = len(case.branch.messages)
        else:
            case.proven_before, began_with = [{"removed": "the same names, but it was sent back", "code": row["code"]}], 0
        out = await repair(case)
        proof: Proof | None = out.proof
        opinion = await review(row["question"], row["original_body"] or row["body"], out.result.code, [f"{m}:{n}" for m, n in gone], proof.expects) if proof else None
        found = {"repair": row["id"], "answer": row["answer"], "release": row["after_release"], "before": old["review"]["does_the_job"], "way": way, "proven": bool(proof),
                 "second_opinion": opinion and opinion.does_the_job, "seconds": out.seconds, "tokens": out.tokens, "messages_kept": began_with,
                 "lookups": sum(s["step"] in ("search", "list", "read") for s in out.steps), "refused": sum(s["step"] == "proof" and not s["ok"] for s in out.steps)}  # fmt: skip
        print(found, flush=True)
        return found | {"code": out.result.code if proof else "", "reason": "" if proof else out.result.reason}


async def main() -> None:
    rows = [r for r in base.execute("select r.*, a.question, a.body, a.original_body from repairs r join answers a on a.id=r.answer where r.method='agent' and r.code!='' order by r.id")
            if ((json.loads(r["proof"]).get("review") or {}).get("does_the_job") in ("partly", "no"))]  # fmt: skip
    for release in {r[k] for r in rows for k in ("before_release", "after_release")}:
        lab(release).ready()
    jobs = [(r, way) for r in rows for way in ("started over", "went on")]
    random.Random(7).shuffle(jobs)  # so neither way gets the quiet minutes
    results = await asyncio.gather(*(once(*j) for j in jobs), return_exceptions=True)
    done, failed = [r for r in results if isinstance(r, dict)], [repr(r)[:200] for r in results if not isinstance(r, dict)]
    totals = {}
    for way in ("started over", "went on"):
        mine = [r for r in done if r["way"] == way]
        totals[way] = {"sent_back": len(mine), "proven": sum(r["proven"] for r in mine), "second_model_says_yes": sum(r["second_opinion"] == "yes" for r in mine),
                       "second_model_says_no": sum(r["second_opinion"] == "no" for r in mine), "seconds_median": statistics.median(r["seconds"] for r in mine), "seconds_total": round(sum(r["seconds"] for r in mine), 1),
                       "tokens_total": sum(r["tokens"] for r in mine), "lookups_total": sum(r["lookups"] for r in mine)}  # fmt: skip
        print(way, totals[way])
    print("failed:", failed)
    Path(f"evidence/{name}.json").write_text(json.dumps({"totals": totals, "failed": failed, "cases": sorted(done, key=lambda r: (r["repair"], r["way"]))}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


asyncio.run(main())
