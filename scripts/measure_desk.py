"""How long the desk takes with many answers in the ledger. No model, no network: the ledger is made up here.

  uv run python scripts/measure_desk.py          10,000 answers in each of three states
  uv run python scripts/measure_desk.py 2000     fewer"""
import json
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from putright import web
from putright.store import Store

LIBRARY, OLD, NEW = "docker-hub", "2025.1.21", "2025.3.27"
STATES = ("broken, no repair yet", "a repair waits for each", "the same answer to all of them")


def fill(path: Path, many: int, state: str) -> None:
    store = Store(path)
    store.put("library", LIBRARY)
    store.put("release", NEW)
    line = {"page": "pulls.md", "under": "Limits", "text": "The Free plan allows 10 pulls per hour."}
    same, repaired = state == STATES[2], state != STATES[0]
    with store.lock, store.db as db:
        for n in range(many):
            question = "How many pulls?" if same else f"How many pulls for team {n}?"
            db.execute("insert into answers(id,source,person,question,body,answered,release,check_kind,check_data,thread_open,status) values(?,'file',?,?,?,?,?,'pages',?,1,'broken')", (f"a{n}", f"person {n}", question, "The Free plan allows 10 pulls per hour.", "2025-02-10", OLD, json.dumps({"lines": [line], "standing": "fine"})))
            for version, verdict in ((OLD, "fine"), (NEW, "broken")):
                db.execute("insert into results(answer,release,verdict,detail,at) values(?,?,?,?,'2025-03-27')", (f"a{n}", version, verdict, json.dumps({"gone": [], "lines": [line]})))
            if repaired:
                db.execute("insert into repairs(answer,before_release,after_release,method,status,code,message,proof,action,action_reason,at) values(?,?,?,'agent','repaired',?,?,?,'tell','The conversation is still open.','2025-03-27')",
                           (f"a{n}", OLD, NEW, line["text"], f"On 10 February 2025 I told you something else.\n\n{line['text']}", json.dumps({"lines": [line], "changed": "It was 10.", "marks": {"supported": True, "answers_it": True, "problem": ""}})))  # fmt: skip
        if same and "same_as" in {c["name"] for c in db.execute("pragma table_info(repairs)")}:
            db.execute("update repairs set same_as=1 where id>1")
    store.db.close()


def stand_still() -> None:
    web.start_tracing = lambda: "nowhere"
    web.carry_on = lambda here: None  # it would start to repair them


def measure(many: int) -> dict[str, dict]:
    out = {}
    stand_still()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for n, state in enumerate(STATES):
            path = Path(folder) / f"{n}.db"
            fill(path, many, state)
            app = web.create(path, library=LIBRARY)
            with TestClient(app, headers={"x-desk-key": app.state.desk_key}) as client:
                took = []
                for _ in range(3):
                    began = time.perf_counter()
                    reply = client.get("/api/desk").raise_for_status()
                    took.append(time.perf_counter() - began)
            app.state.store.db.close()
            seen = reply.json()
            out[state] = {"seconds_first": round(took[0], 2), "seconds_again": round(min(took[1:]), 2), "cards": len(seen["repairs"]) + len(seen["pending"]), "megabytes": round(len(reply.content) / 1e6, 1)}
            print(f"{many:,} answers, {state}: {out[state]}", flush=True)
    return out


if __name__ == "__main__":
    measure(int(sys.argv[1]) if len(sys.argv) > 1 else 10_000)
