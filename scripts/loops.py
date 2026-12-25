"""The whole loop on its own, several times in a row: a real question, past answers, Docker's pages as they stand now, re-test, repairs, approval, delivery.

    uv run python scripts/loops.py 3                       needs a key, and reads docs.docker.com. Each loop took 9 to 19 minutes on 23 December 2026
    uv run python scripts/loops.py 3 --first 4             begins with the fourth pair of questions
    uv run python scripts/loops.py 1 --stored 2025.3.27    the later page is a stored one, and nothing is read from the internet

Each loop starts the real program with an empty ledger. It begins on the pages of 21 January 2025 on purpose, not on today's: the loop is there to show what happens when the pages
change, so the first answer has to be right on the old page and wrong on the new one. The script does what people do in a browser, and nothing else: one person asks, another asks
something the pages do not settle, an operator reads the live pages, loads them, approves, and the first person reads. Every loop asks another pair of questions.

A live page that says something very different waits for a person, and the script then confirms it without reading it. The result counts the loops in which it did, and those with an error
in the log of the desk. If the program does not come up at all, no result is written: that says nothing about the loop.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx
import measuring

ROOT = Path(__file__).resolve().parents[1]
PAGES, PORT, BEGIN = ROOT / "data" / "pages" / "docker-hub", 8041, "2025.1.21"
REQUESTS = 170  # for one loop: 24 answers read, about 20 repairs and two questions, counted from the traces of the recording
WHY_OLD = "On purpose. The loop shows a change of the pages, so it begins on an old copy, and today's page arrives in the middle of it."
# The first of each pair is answered by the page of January 2025 and has another answer on the page of December 2026. The second is in neither.
QUESTIONS = [
    ("I have a free Docker account. How many images can I pull?", "What uptime does Docker Hub guarantee?"),
    ("How many images can I pull without signing in?", "Can I pay for Docker Pro with PayPal?"),
    ("How many pulls per month does Docker Pro include?", "Is there a discount for students?"),
    ("How much private repository storage comes with Docker Team?", "In which city are the servers of Docker Hub?"),
    ("Our company has Docker Business. How many pulls per month are included?", "Can I pull images with Podman?"),
]


class NeverStarted(Exception):
    """The program did not come up, for a reason that lies in this computer and not in the loop."""


def is_free(port: int) -> bool:
    with socket.socket() as place:
        try:
            place.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def in_short(problem: Exception) -> str:
    """What stopped a loop, for the result, which is published. Only what this script says itself is repeated: the text of another error may hold a path or a part of the log."""
    if type(problem) in (TimeoutError, AssertionError):
        return f"{type(problem).__name__}: {problem}"
    status = getattr(getattr(problem, "response", None), "status_code", None)
    return type(problem).__name__ + (f": the program answered {status}" if status else "")


def summed(found: list[dict]) -> dict:
    """ran_to_the_end: the person read a correction, and the other question was left open. The other two counts say what that alone does not."""
    ran = [x for x in found if x["ok"]]
    return {"ran_to_the_end": len(ran), "of": len(found), "without_an_error": sum(not x.get("errors") for x in ran), "with_pages_confirmed_by_the_script": sum(bool(x.get("pages_a_person_had_to_confirm")) for x in ran)}


def in_one_sentence(all_of_them: dict) -> str:
    confirmed = all_of_them["with_pages_confirmed_by_the_script"]
    return f"{all_of_them['ran_to_the_end']} of {all_of_them['of']} loops ran to the end, {all_of_them['without_an_error']} of them without an error." + (f" In {confirmed} the script confirmed pages that a person should have looked at." if confirmed else "")


def wait(what: str, ready, seconds: float):
    until = time.time() + seconds
    while time.time() < until:
        if (found := ready()) is not None:
            return found
        time.sleep(1)
    raise TimeoutError(f"{what} took more than {seconds:.0f} s")


def pages_for(home: Path, stored: str) -> Path:
    """A copy of the service that holds the old page, and the stored later one if the loop does not read the live pages. Without the price page: it was copied on another day, so
    its figures may disagree with the old page, and then a question about them goes to a person."""
    keep = {BEGIN, "service.json", "past-answers.csv", *([stored] if stored else [])}
    shutil.copytree(PAGES, home / "docker-hub", ignore=lambda folder, names: [x for x in names if Path(folder) == PAGES and x not in keep])
    file = home / "docker-hub" / "service.json"
    about = json.loads(file.read_text(encoding="utf-8"))
    about["sources"].pop("pricing.md", None)
    file.write_text(json.dumps(about, indent=1), encoding="utf-8")
    for version in (BEGIN, stored):
        if version:
            (home / "docker-hub" / version / "pricing.md").unlink(missing_ok=True)
    return home / "docker-hub"


def loop(n: int, asked: str, not_there: str, stored: str, port: int, played: bool) -> dict:
    home, began, steps = ROOT / ".cache" / "loops" / str(n), time.time(), {}
    shutil.rmtree(home, ignore_errors=True)
    folder = pages_for(home, stored)
    log = (home / "server.log").open("w", encoding="utf-8")
    program = [str(ROOT / "scripts" / "stand_in.py")] if played else ["-m", "putright.cli"]
    server = subprocess.Popen([sys.executable, *program, "serve", "--port", str(port), "--pages", str(folder), "--db", str(home / "ledger.db"), "--from", BEGIN, "--answers", str(folder / "past-answers.csv")],
                              cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=os.environ | {"PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})  # fmt: skip
    done = lambda name: steps.__setitem__(name, round(time.time() - began, 1))  # noqa: E731

    address = f"http://127.0.0.1:{port}"

    def key() -> str | None:
        said = (home / "server.log").read_text(encoding="utf-8")
        if server.poll() is not None:
            raise NeverStarted(f"the program ended by itself. The last it said: {said.strip()[-300:]}")
        try:
            there = httpx.get(address, timeout=30).is_success
        except httpx.HTTPError:
            there = False
        return (m := re.search(r"/desk\?key=(\S+)", said)) and m[1] if there else None

    try:
        try:
            key_of_the_desk = wait("Starting", key, 60)
        except TimeoutError as late:
            raise NeverStarted(str(late)) from late
        with httpx.Client(base_url=address, timeout=120) as person, httpx.Client(base_url=address, timeout=300, headers={"x-desk-key": key_of_the_desk}) as operator:

            def call(client: httpx.Client, path: str, body: dict | None = None) -> dict:
                reply = client.post(path, json=body or {}) if body is not None else client.get(path)
                reply.raise_for_status()
                return reply.json()

            desk = lambda: call(operator, "/api/desk")  # noqa: E731

            def quiet(version: str = "") -> dict | None:
                now = desk()
                return None if now["work"]["running"] or now["pending"] or version not in ("", now["release"]) else now

            person.get("/")
            for question in (asked, not_there):
                call(person, "/api/ask", {"question": question})
            mine = lambda: call(person, "/api/me")  # noqa: E731

            def settled(question: str) -> dict | None:
                """The person's own page, once the question waits for nobody but a person at the desk."""
                now = mine()
                return now if any(a["question"] == question for a in now["answers"]) or any(w["question"] == question and w["state"] == "failed" for w in now["waiting"]) else None

            first = wait("The answer", lambda: settled(asked), 600)
            answered = next((a for a in first["answers"] if a["question"] == asked), None)
            done("first question answered")
            declined = wait("The other answer", lambda: settled(not_there), 600)
            wait("Reading the past answers", quiet, 900)
            done("24 past answers read")

            def approve_all() -> list[dict]:
                """The operator's part."""
                ready = [r for r in desk()["repairs"] if r["approval"] == "waiting" and r["status"] in ("repaired", "taken back") and not r.get("blocked")]
                for r in ready:
                    call(operator, f"/api/approve/{r['id']}", {})
                return ready

            wrong_from_the_start = len(approve_all())
            before = Counter(c["status"] for c in desk()["cells"])

            confirmed: list[str] = []
            if stored:
                later = stored
            else:
                seen = call(operator, "/api/look", {})
                confirmed = list(seen["short"])
                if confirmed:  # a page that says very different things waits for a person
                    seen = call(operator, "/api/look", {"accept": confirmed})
                assert seen["version"], "The live pages brought no new version."
                later = seen["version"]
            done("later pages read")
            call(operator, "/api/release", {"version": later})
            after = wait("Re-test and repairs", lambda: quiet(later), 2400)
            done("re-tested and repaired")

            fix = answered and next((r for r in after["repairs"] if r["answer"] == answered["id"]), None)
            ready = approve_all()
            read = next((a for a in mine()["answers"] if answered and a["id"] == answered["id"]), {"corrections": []})["corrections"]
            done("approved and read by the person")
            silent = next((w["reason"] for w in declined["waiting"] if w["question"] == not_there), "")
            return {
                "ok": bool(fix and fix["status"] in ("repaired", "taken back") and read and silent), "steps": steps, "later_pages": later,
                "asked": asked, "answer": answered["body"].split("\n\n")[0] if answered else f"None. {next((w['reason'] for w in first['waiting'] if w['question'] == asked), '')}",
                "correction": (read[-1]["message"].split("\n\nThe page, as")[0] if read else None),
                "asked_what_the_pages_do_not_settle": not_there, "said_to_that": silent or "It gave an answer.",
                "pages_a_person_had_to_confirm": confirmed, "past_answers_before": before, "wrong_from_the_start": wrong_from_the_start, "changed_by_the_new_pages": Counter(r["status"] for r in after["repairs"] if r["after_release"] == later),
                "people_told": sum(r["action"] == "tell" for r in ready), "for_a_person": [r["reason"][:200] for r in after["repairs"] if r["status"] == "needs a person"],
                "errors": [e["text"] for e in after["events"] if e["kind"] == "error"],
            }  # fmt: skip
    finally:
        server.terminate()
        server.wait(20)
        log.close()


def main() -> None:
    ask = measuring.parser(__doc__, repeat=1)
    ask.add_argument("loops", nargs="?", type=int, default=3, help="how many loops, each with another pair of questions (default 3)")
    ask.add_argument("--first", type=int, default=1, metavar="N", help=f"the pair of questions to begin with, from 1 to {len(QUESTIONS)}")
    ask.add_argument("--stored", default="", metavar="VERSION", help="take a stored later version of the pages and read nothing from the internet")
    ask.add_argument("--port", type=int, default=PORT)
    given = ask.parse_args()
    if not 1 <= given.first <= len(QUESTIONS):
        ask.error(f"--first goes from 1 to {len(QUESTIONS)}")
    measuring.ready(given)
    stored = given.stored or ("2025.3.27" if given.stand_in else "")
    if stored and not (PAGES / stored).is_dir():
        ask.error(f"There is no stored version {stored}. There are {', '.join(sorted(p.name for p in PAGES.iterdir() if p.is_dir()))}.")
    if not is_free(given.port):
        sys.exit(f"Another program uses port {given.port}. Stop it, or choose another one with --port. Nothing was asked and nothing was written.")
    out, about, found = measuring.result_file(given, "loops"), measuring.made_with(given), []
    todo = [QUESTIONS[(given.first - 1 + n) % len(QUESTIONS)] for n in range(given.loops)] * given.repeat
    measuring.announce(REQUESTS * len(todo), f"{len(todo)} loop{'s' if len(todo) > 1 else ''}")
    if given.loops > len(QUESTIONS):
        print(f"There are {len(QUESTIONS)} pairs of questions, so some are asked twice.")
    for n, (asked, not_there) in enumerate(todo, 1):
        began = datetime.now().astimezone().isoformat(timespec="seconds")
        try:
            result = loop(n, asked, not_there, stored, given.port, given.stand_in)
        except NeverStarted as why:
            sys.exit(f"Loop {n} never began: {why}\nThat says nothing about the loop, so no result was written.")
        except Exception as problem:  # a loop that fails is a result too
            print(f"{type(problem).__name__}: {str(problem)[:400]}")
            result = {"ok": False, "asked": asked, "asked_what_the_pages_do_not_settle": not_there, "stopped": in_short(problem)}
        found.append({"loop": n, "began": began} | result)
        print(json.dumps(found[-1], ensure_ascii=False, indent=1), flush=True)
    print(in_one_sentence(all_of_them := summed(found)))
    measuring.save(out, about | {"command": measuring.command("loops"), "starts_on": BEGIN, "why_that_page": WHY_OLD, **all_of_them, "loops": found})


if __name__ == "__main__":
    main()
