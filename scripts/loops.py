"""The whole loop on its own, several times in a row: a real question, past answers, Docker's pages as they stand now, re-test, repairs, approval, delivery.

    uv run python scripts/loops.py 3      asks the models and reads docs.docker.com, about ten minutes each; writes evidence/loops.json

Each loop starts the real program with an empty ledger and only the pages of January 2025. The script does what people do in a browser, and nothing else:
one person asks, another asks something the pages do not settle, an operator reads the live pages, loads them, approves, and the first person reads.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PAGES, PORT = ROOT / "data" / "pages" / "docker-hub", 8041
ASKED, NOT_THERE = "I have a free Docker account. How many images can I pull?", "What uptime does Docker Hub guarantee?"


def wait(what: str, ready, seconds: float):
    until = time.time() + seconds
    while time.time() < until:
        if (found := ready()) is not None:
            return found
        time.sleep(1)
    raise TimeoutError(f"{what} took more than {seconds:.0f} s")


def loop(n: int) -> dict:
    home, began, steps = ROOT / ".cache" / "loops" / str(n), time.time(), {}
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(PAGES, home / "docker-hub", ignore=lambda folder, names: [x for x in names if Path(folder) == PAGES and x not in ("2025.1.21", "service.json", "past-answers.csv")])
    log = (home / "server.log").open("w", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "-m", "putright.cli", "serve", "--port", str(PORT), "--pages", str(home / "docker-hub"), "--db", str(home / "ledger.db"), "--answers", str(home / "docker-hub" / "past-answers.csv")],
                              cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=os.environ | {"PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})  # fmt: skip
    done = lambda name: steps.__setitem__(name, round(time.time() - began, 1))  # noqa: E731
    try:
        key = wait("Starting", lambda: (m := re.search(r"/desk\?key=(\S+)", (home / "server.log").read_text(encoding="utf-8"))) and m[1], 60)
        address = f"http://127.0.0.1:{PORT}"
        with httpx.Client(base_url=address, timeout=120) as person, httpx.Client(base_url=address, timeout=300, headers={"x-desk-key": key}) as operator:

            def call(client: httpx.Client, path: str, body: dict | None = None) -> dict:
                reply = client.post(path, json=body or {}) if body is not None else client.get(path)
                reply.raise_for_status()
                return reply.json()

            desk = lambda: call(operator, "/api/desk")  # noqa: E731

            def quiet(version: str = "") -> dict | None:
                now = desk()
                return None if now["work"]["running"] or now["pending"] or version not in ("", now["release"]) else now

            person.get("/")
            for question in (ASKED, NOT_THERE):
                call(person, "/api/ask", {"question": question})
            mine = lambda: call(person, "/api/me")  # noqa: E731
            answered = wait("The answer", lambda: next((a for a in mine()["answers"] if a["question"] == ASKED), None), 600)
            done("first question answered")
            declined = wait("The other answer", lambda: None if any(w["question"] == NOT_THERE and w["state"] != "failed" for w in mine()["waiting"]) else mine(), 600)
            wait("Reading the past answers", quiet, 900)
            done("24 past answers read")

            def approve_all() -> list[dict]:
                """The operator's part. A new version is not loaded while corrections wait for a decision."""
                ready = [r for r in desk()["repairs"] if r["approval"] == "waiting" and r["status"] in ("repaired", "taken back")]
                for r in ready:
                    call(operator, f"/api/approve/{r['id']}", {})
                return ready

            wrong_from_the_start = len(approve_all())
            before = Counter(c["status"] for c in desk()["cells"])

            seen = call(operator, "/api/look", {})
            confirmed = seen["short"]
            if confirmed:  # a page that says very different things waits for a person
                seen = call(operator, "/api/look", {"accept": confirmed})
            assert seen["version"], f"The live pages brought no new version: {seen}"
            done("live pages read")
            call(operator, "/api/release", {"version": seen["version"]})
            after = wait("Re-test and repairs", lambda: quiet(seen["version"]), 2400)
            done("re-tested and repaired")

            fix = next((r for r in after["repairs"] if r["answer"] == answered["id"]), None)
            ready = approve_all()
            read = next(a for a in mine()["answers"] if a["id"] == answered["id"])["corrections"]
            done("approved and read by the person")
            return {
                "ok": bool(fix and fix["status"] in ("repaired", "taken back") and read and any(NOT_THERE == w["question"] for w in declined["waiting"])), "steps": steps,
                "asked": ASKED, "answer": answered["body"].split("\n\n")[0], "correction": (read[-1]["message"].split("\n\nThe page, as")[0] if read else None),
                "question_the_pages_do_not_settle": next((w["reason"] for w in declined["waiting"] if w["question"] == NOT_THERE), "It gave an answer."),
                "pages_a_person_had_to_confirm": list(confirmed), "past_answers_before": before, "wrong_from_the_start": wrong_from_the_start, "changed_by_the_new_pages": Counter(r["status"] for r in after["repairs"] if r["after_release"] == seen["version"]),
                "people_told": sum(r["action"] == "tell" for r in ready), "for_a_person": [r["reason"][:200] for r in after["repairs"] if r["status"] == "needs a person"],
                "errors": [e["text"] for e in after["events"] if e["kind"] == "error"],
            }  # fmt: skip
    finally:
        server.terminate()
        server.wait(20)
        log.close()


def main() -> None:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    changed = bool(subprocess.run(["git", "status", "--porcelain", "src"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    found = []
    for n in range(1, int(sys.argv[1]) + 1):
        began = datetime.now().astimezone().isoformat(timespec="seconds")
        try:
            result = loop(n)
        except Exception as problem:  # a loop that fails is a result too
            result = {"ok": False, "stopped": f"{type(problem).__name__}: {str(problem)[:400]}"}
        found.append({"loop": n, "began": began} | result)
        print(json.dumps(found[-1], ensure_ascii=False, indent=1), flush=True)
        (ROOT / "evidence" / "loops.json").write_text(json.dumps({"commit": commit, "changed_code": changed, "loops": found}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(x['ok'] for x in found)} of {len(found)} loops ran to the end without help.")


main()
