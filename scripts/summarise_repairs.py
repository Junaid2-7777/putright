"""Write the repair results to evidence/, without any text from the threads.

  python scripts/summarise_repairs.py

Reads .cache/runs/ and asks the same reviewer about the plain model's code, so both sides are judged alike.
"""
import asyncio
import json
import subprocess
from pathlib import Path

from putright.engine import clean
from putright.review import review
from putright.settings import MODEL, REVIEWER

runs = Path(".cache/runs")
ours = json.loads((runs / "0.13.0-locked-final.json").read_text(encoding="utf-8"))["cases"]
alone = json.loads((runs / "alone-0.13.0-locked-deepseek.json").read_text(encoding="utf-8"))["cases"]
broke = [a for a in json.loads(Path("evidence/replay-0.13.0.json").read_text(encoding="utf-8"))["broke"]]
locked = [a for a in broke if a["locked"]]
number = lambda a: a["url"].split("/issues/")[1].split("#")[0]  # noqa: E731
shared = {number(a) for a in broke if not a["locked"]}
comments = {c["url"]: (t, c) for name in ("year-2024", "answers") for t in json.loads(Path(f".cache/{name}.json").read_text(encoding="utf-8")) for c in t["comments"]["nodes"]}


async def opinion(row: dict, case: dict) -> str:
    if not case["ran"]:
        return "not asked"
    thread, comment = comments[row["url"]]
    found = await review(f"{thread['title']}\n\n{clean(thread['body'])}", clean(comment["body"]), case["code"], [":".join(g) for g in row["gone"]])
    return found.does_the_job if found else "no reply"


async def main() -> None:
    slots = asyncio.Semaphore(4)

    async def one(row: dict, case: dict) -> str:
        async with slots:
            return await opinion(row, case)

    said = await asyncio.gather(*(one(r, c) for r, c in zip(locked, alone, strict=True)))
    by_id = {c["id"]: c for c in ours}
    cases = []
    for row, plain, verdict in zip(locked, alone, said, strict=True):
        c = by_id[row["id"]]
        cases.append({
            "thread": number(row), "answer": row["id"], "thread_also_in_development_half": number(row) in shared,
            "putright": {"status": c["status"], "method": c["method"], "refused_attempts": sum(s["step"] == "proof" and not s["ok"] for s in c["steps"]), "seconds": c["seconds"],
                         "tokens": c["proof"].get("tokens"), "second_opinion": (c["proof"].get("review") or {}).get("does_the_job")},
            "same_model_alone": {"ran": plain["ran"], "second_opinion": verdict, "why_not": plain["why"].splitlines()[0][:160] if plain["why"] else ""},
        })  # fmt: skip
    report = {
        "release": "llama-index-core 0.12.52 to 0.13.0", "half": "held back, run once", "commit": "eb41aef", "model": MODEL, "reviewer": REVIEWER,
        "putright_repaired": sum(c["putright"]["status"] == "repaired" for c in cases), "same_model_alone_ran": sum(c["same_model_alone"]["ran"] for c in cases), "answers": len(cases),
        "notes": ["Seven of these answers sit in threads that also have an answer in the development half.", "Threads 18394 and 19151 were read while designing.",
                  "The plain model got one try, no tools, no gate, and up to 24,000 tokens. With 7,000 it gave no reply 11 times of 13."],
        "written": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(), "cases": cases,
    }  # fmt: skip
    Path("evidence/repairs-0.13.0-locked.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for c in cases:
        print(c["thread"], c["thread_also_in_development_half"], c["putright"], c["same_model_alone"])
    print({k: report[k] for k in ("putright_repaired", "same_model_alone_ran", "answers")})


asyncio.run(main())
