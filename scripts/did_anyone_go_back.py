"""After a release broke an answer, did anyone return to that thread to correct it? Prints counts only.

  uv run python scripts/did_anyone_go_back.py

"Corrected" is counted generously: any later comment that names a replacement import path or the new release.
Threads are those returned by GitHub, with at most 60 comments each.
"""
import json
import re
from pathlib import Path

LLAMA = [("0.10.1", ["before-0.10"], "2024-02-12T18:34", r"llama_index\.core|0\.10"),
         ("0.11.0", ["year-2024", "answers"], "2024-08-22", r"\bSettings\b|0\.11"),
         ("0.12.52", ["year-2024", "answers"], "2025-07-22", r"0\.12\.\d\d"),
         ("0.13.0", ["year-2024", "answers"], "2025-07-30", r"FunctionAgent|AgentWorkflow|0\.13"),
         ("0.14.26", ["year-2024", "answers"], "2026-11-13", r"0\.14")]  # fmt: skip
CHAIN = [("1.0.0", ["langchain"], "2025-10-17", r"langchain[_-](?:classic|community|core|openai)|\b1\.0")]
root = Path(__file__).resolve().parents[1]


def count(cases: list, replay: str, out: str) -> None:
    report, answers, everyone = [], 0, set()
    for release, caches, day, needle in cases:
        broke = json.loads((root / f"evidence/{replay}-{release}.json").read_text(encoding="utf-8"))["broke"]
        threads = {t["url"]: t for c in caches for t in json.loads((root / f".cache/{c}.json").read_text(encoding="utf-8"))}
        row = {"release": release, "broken_answers": len(broke), "people": len(asked := {(threads[a["url"].split("#")[0]]["author"] or {}).get("login", "deleted") for a in broke}),
               "threads": len({a["url"].split("#")[0] for a in broke}), "bot_commented_later": 0, "bot_corrected": 0, "person_corrected": 0}  # fmt: skip
        for url in {a["url"].split("#")[0] for a in broke}:
            later = [c for c in threads[url]["comments"]["nodes"] if c["createdAt"] > day]
            bot = [c["body"] for c in later if (c["author"] or {}).get("login") == "dosubot"]
            people = [c["body"] for c in later if (c["author"] or {}).get("login") != "dosubot"]
            row["bot_commented_later"] += bool(bot)
            row["bot_corrected"] += any(re.search(needle, b) for b in bot)
            row["person_corrected"] += any(re.search(needle, b) for b in people)
        everyone |= asked
        answers += len(broke)
        report.append(row)
        print(row)
    total = {"broken_answers": answers, "people": len(everyone), "bot_corrected_threads": sum(r["bot_corrected"] for r in report), "person_corrected_threads": sum(r["person_corrected"] for r in report)}
    print(total)
    (root / f"evidence/{out}.json").write_text(json.dumps({"releases": report, "total": total}, indent=1) + "\n", encoding="utf-8", newline="\n")


count(LLAMA, "replay", "went-back")
count(CHAIN, "langchain", "langchain-went-back")
