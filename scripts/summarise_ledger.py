"""Write what the web app did with one release to evidence/, without any text from the threads.

  uv run python scripts/summarise_ledger.py .cache/dev.db live-run-llama-index-0.13.0
"""
import collections
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ledger, name = sys.argv[1:]
base = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
base.row_factory = sqlite3.Row
release = base.execute("select value from settings where key='release'").fetchone()["value"]
verdicts = collections.Counter(r["verdict"] for r in base.execute("select verdict from results where release=?", (release,)))
arrived = base.execute("select at from events where kind='release' order by id desc").fetchone()["at"]
cases, last = [], arrived
for r in base.execute("select r.*, a.url, a.source, a.answered from repairs r join answers a on a.id=r.answer where r.after_release=? order by r.id", (release,)):
    proof, steps = json.loads(r["proof"] or "{}"), json.loads(r["steps"])
    cases.append({"answer": r["answer"], "url": r["url"], "source": r["source"], "answered": r["answered"], "status": r["status"], "method": r["method"], "action": r["action"], "approval": r["approval"],
                  "proof": proof.get("kind"), "second_opinion": (proof.get("review") or {}).get("does_the_job"), "refused_attempts": sum(s["step"] == "proof" and not s["ok"] for s in steps),
                  "seconds": proof.get("seconds"), "tokens": proof.get("tokens")})  # fmt: skip
    last = max(last, r["at"])
minutes = (datetime.fromisoformat(last) - datetime.fromisoformat(arrived)).total_seconds() / 60
count = collections.Counter(f"{c['status']} by {c['method']}" for c in cases)
report = {"release": release, "arrived": arrived, "minutes_to_last_repair": round(minutes, 1), "answers_retested": sum(verdicts.values()), "verdicts": verdicts, "repairs": count,
          "who_hears": collections.Counter(c["action"] for c in cases), "second_opinion": collections.Counter(str(c["second_opinion"]) for c in cases if c["method"] == "agent"), "cases": cases}  # fmt: skip
Path(f"evidence/{name}.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
print({k: v for k, v in report.items() if k != "cases"})
