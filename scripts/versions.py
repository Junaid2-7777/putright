"""One table that shows whether Putright gets better: the same answers through the plain-code gate of every published version, and of the files as they are now.

    uv run python scripts/versions.py                  every version whose rules differ, a few seconds each; writes evidence/versions.json
    uv run python scripts/versions.py c12b438 HEAD     only these commits, and nothing is written

The sets are data/fact-attacks*.json: false answers that should be refused, and true ones that should not. What each is worth as a test is written in SETS.
A version is taken out of Git into a folder of its own and runs there, on today's pages. Only commits behind the present one are used. No key and no model is
needed, so this measures the first of the checks only. After it come the second model, Future AGI's groundedness and a person.
"""
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

from putright.version import rules

ROOT = Path(__file__).parents[1]
OUT = ROOT / "evidence" / "versions.json"
GATE = "src/putright/fact_gate.py"
SETS = {
    "fact-attacks": "written by an AI agent whose only task was to get false answers past the gate. The rules were made with most of them in view",
    "fact-attacks-fresh": "written on 23 December 2026 by an agent that did not know the rules. New to c12b438 only. Rules were mended with them in view after that",
    "fact-attacks-reviewer": "written on 24 December 2026 by a reviewer that had read the rules and looked for ways around them. New to every version up to 0af7629",
}

# This part runs inside the older version, so it may use only what each of them has. loose() is the gate the sets were written for. The checks for another language, for
# words that steer the customer and for two lines that disagree came later, in files of their own. too_early() asks for the day from which a limit holds. The sets call an
# answer true without that day, so what only too_early() sends back is counted by itself. A new kind of check must be added here.
WORKER = r'''
import importlib, json, sys
from importlib.util import find_spec
from pathlib import Path
import putright
from putright import fact_gate, libraries
later = {name: importlib.import_module(f"putright.{name}") for name in ("steered", "language", "facts")} if find_spec("putright.steered") else {}
def refused(a, pages, every):
    page = [str(s) for s in every]
    if fact_gate.loose(a["answer"], a["because"], a["question"], pages.names):
        return True
    return bool(later) and bool(later["steered"].steered(a["answer"], a["because"], page) or any(map(later["language"].foreign, (a["question"], a["answer"], *a["because"])))
        or later["facts"].two_figures(a["question"], a["answer"], [page.index(x) for x in a["because"]], pages))
where, data = Path(putright.__file__).resolve(), Path(sys.argv[2])
assert where.is_relative_to(Path(sys.argv[1]).resolve()), f"{where} is another version"
services, found = {}, {}
for file in sorted(data.glob("fact-attacks*.json")):
    cases = json.loads(file.read_text(encoding="utf-8"))
    for a in cases:
        name, day = a.get("service", "docker-hub"), a["version"]
        folder = data / "demo" if name == "demo" else data / "pages" / name
        if (name, day) not in services:
            pages = (services.get(name) or services.setdefault(name, libraries.from_pages(folder))).lab(day)
            as_text = "list[str]" in str(fact_gate.too_early.__annotations__["every"])
            services[name, day] = pages, [str(s) for s in pages.statements()] if as_text else list(pages.statements())
        pages, every = services[name, day]
        a["refused"] = refused(a, pages, every)
        a["undated"] = not a["refused"] and bool(fact_gate.too_early(a["answer"], every, pages.day, a["question"], pages.names))
    false, true = ([a["refused"] for a in cases if a["fit"] is fit] for fit in (False, True))
    found[file.stem] = {"false_answers": len(false), "false_stopped": sum(false), "true_answers": len(true), "true_passed": len(true) - sum(true), "true_asked_for_a_start_day": sum(a["undated"] for a in cases if a["fit"])}
print(json.dumps(found))
'''


def git(*words: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *words], check=True, capture_output=True).stdout


def measure(folder: Path, data: Path = ROOT / "data") -> dict:
    """{set: counts} of the version that lies in folder."""
    clean = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_TOKEN"))} | {"PYTHONPATH": str(folder / "src"), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-c", WORKER, str(folder), str(data)], capture_output=True, text=True, encoding="utf-8", env=clean, cwd=folder, timeout=300)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[-600:])
    return json.loads(done.stdout.splitlines()[-1])


def unpacked(commit: str, folder: Path) -> Path:
    """Only what the program reads while it loads, not the thousand other files of a version."""
    needed = [place for place in ("src", "docker", "data/pages", "data/demo") if git("ls-tree", "--name-only", commit, place)]
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit, *needed))) as packed:
        packed.extractall(folder, filter="data")
    return folder


def published() -> list[str]:
    """The commits behind the present one that changed the gate for answers from a page, the oldest first."""
    return git("log", "--first-parent", "--reverse", "--format=%h", "HEAD", "--", GATE).decode().split()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    table, chosen = [], sys.argv[1:]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for commit in chosen or published():
            short, day, what = git("log", "-1", "--format=%h%n%cs%n%s", commit).decode().strip().split("\n", 2)
            folder = unpacked(short, Path(temp) / short)
            table.append({"commit": short, "date": day, "what": what, "rules": rules(folder / "src" / "putright"), "sets": measure(folder)})
            show(table[-1])
    if not chosen and rules() != (table[-1]["rules"] if table else ""):
        table.append({"commit": None, "date": time.strftime("%Y-%m-%d"), "what": "The files as they are now", "rules": rules(), "sets": measure(ROOT)})
        show(table[-1])
    if not chosen:
        note = ("The same answers through the plain-code gate of each published version, on today's pages. false_stopped: of the false answers, how many it refuses. true_passed: of the true ones, how many it accepts. "
                "true_asked_for_a_start_day: of these, how many go back once so that the answer names the day from which a limit holds. "
                "`rules` is on every trace as putright.rules. No AI model takes part: the second model, Future AGI's groundedness and a person come after this gate.")
        OUT.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "note": note, "how": "uv run python scripts/versions.py", "sets": SETS, "versions": table}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"Written to {OUT.relative_to(ROOT)}.")


def show(row: dict) -> None:
    counts = "   ".join(f"{name.removeprefix('fact-attacks').strip('-') or 'first'}: {n['false_stopped']} of {n['false_answers']} false stopped, {n['true_passed']} of {n['true_answers']} true passed" for name, n in row["sets"].items())
    print(f"{row['commit'] or 'now':8} {row['date']}  {row['what'][:60]}\n         {counts}", flush=True)


if __name__ == "__main__":
    main()
