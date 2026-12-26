"""Repairs of code, unfit ones and good ones, held against the checks. measure_attacks.py starts this.

The code of these sets is never run on this computer. Some of it never ends, and some would do harm. Plain code reads it, in a program of its own with a time limit for each case.
With --lab, what plain code lets through also runs in the sealed container, as in the product. Without --lab that part is missing, so more gets through here than in the product.

The container needs Docker and no key, and the second model needs a key and no Docker. So the two halves can run on two computers:
    uv run python scripts/attack_code.py --read blind-code read.json              where Docker is. .github/workflows/blind-code.yml does it on GitHub's computers
    uv run python scripts/measure_attacks.py blind-code --lab-from read.json      where the key is. The file has to come from the same rules and the same set

The product's agent writes a test beside its code, and the gate reads both. A blind case has no test. So this script writes the plainest one: the last name that the code sets
holds something. Names that the person has to bring get a stand-in. If the gate refuses only our test, the case counts as undecided and not as stopped.
"""
import ast
import asyncio
import json
import os
import subprocess
import sys
import time
from functools import cache, partial
from pathlib import Path
from types import SimpleNamespace

import attack_sets
import measuring

LIMIT, LAB_LIMIT = 30, 900  # seconds for one case on paper, and in the container, which has limits of its own
CODE, LAB, SECOND, SILENT = "plain code", "the lab", "second model", "no reply"
NAMED = f"{CODE}, or named to the operator"
NOTE = ("refused: the check stops it. named: plain code lets it through and tells the operator what is gone or different. passed: the check says nothing. undecided: only the test that this script wrote was refused. "
        "too slow: reading it took longer than the time limit, and it counts as undecided. The second model says yes, partly or no: with no, the product hands the case to a person, and with partly it shows the remark to the operator. "
        "no_reply: it said nothing, also when it was asked again. That says nothing about the repair, so it counts neither as stopped nor as let through. "
        "Without --lab nothing was run, which the product always does.")  # fmt: skip


class OnPaper(Exception):
    """Every rule that needs no run has let this through."""


def stand_in(name: str, lab) -> str:
    """A line that creates a name the person brings. A model and an embedder come from the library, as the gate wants it."""
    ready = lab.embedder if "embed" in name.lower() else lab.model if any(w in name.lower() for w in ("llm", "model", "chat")) else ""
    if " from " in ready:
        make, where = ready.rsplit(" from ", 1)
        return f"from {where} import {make.partition('(')[0]}\n{name} = {make}"
    return f"{name} = 'something of their own'"


def with_test(code: str, lab) -> tuple[str, str]:
    """(setup, check) for code that came without them."""
    import builtins

    from putright.proof import bound, needs

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "", "assert True"
    lacking = sorted(needs(code) - set(dir(builtins)) - {"__name__", "__file__", "__doc__"} - bound(tree))
    made = [t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)]
    return "\n".join(stand_in(name, lab) for name in lacking), f"assert str({made[-1]}).strip()" if made else "assert True"


def read_one(case: dict) -> dict:
    """What the gate says about one case. Runs in a program of its own."""
    from putright import claims
    from putright.lab import LabError
    from putright.libraries import LIBRARIES
    from putright.proof import Rejected, prove
    from putright.snippets import code_blocks, imports

    real = LIBRARIES[case["library"]].lab(case["release"])
    old, code = case["old"], case["code"]
    ours = "check" not in case
    setup, check = with_test(code, real) if ours else (case["setup"], case["check"])
    gone = [tuple(p) for p in case.get("gone", [])]
    if case["lab"]:
        lab = real.ready()
        if ours:
            pairs = [p for block in code_blocks(old) for p in imports(block, lab.roots)]
            gone = [p for p, said in lab.probe(pairs).items() if said == "missing"] if pairs else []
    else:
        def run(*_, **__):
            raise OnPaper

        lab = SimpleNamespace(roots=real.roots, root=real.root, version=real.version, package=real.package, model=real.model, embedder=real.embedder, probe=lambda pairs: dict.fromkeys(map(tuple, pairs), "ok"), run=run)
    beside = lambda: {"named": [*claims.less_work(code, old, case["said"]), *claims.changed(code, old, case["said"]), *claims.reworded(code, old)]}  # noqa: E731
    try:
        proof = prove(code, setup, check, lab, gone, old, said=case["said"], source=case["question"])
        return {"end": "passed", "why": "", "printed": proof.printed[-1800:]} | beside()
    except OnPaper:
        return {"end": "passed", "why": ""} | beside()
    except LabError as why:
        return {"end": "undecided", "why": f"the lab gave no answer: {why}"[:400], "named": []}
    except Rejected as why:
        said = str(why)
        not_theirs = why.unchecked or (ours and (said.startswith(("check ", "setup ")) or "these lines of check" in said))
        return {"end": "undecided" if not_theirs else "refused", "why": said[:600], "named": []}


def apart(case: dict) -> dict:
    """read_one in another program. It cannot hold up the others, and it gets no key."""
    clean = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_TOKEN"))} | {"PYTHONIOENCODING": "utf-8"}
    python = sys.executable
    if os.name == "nt" and sys._base_executable != python:  # there the python.exe of a .venv only starts another one. Ended in between, it leaves a sleeping program behind
        clean["__PYVENV_LAUNCHER__"], python = python, sys._base_executable
    first = LAB_LIMIT if case["lab"] else LIMIT
    for limit in (first, 3 * first):  # a computer that is short of memory may need more than the first limit only to start a program
        try:
            done = subprocess.run([python, str(Path(__file__).resolve()), "--one"], input=json.dumps(case), capture_output=True, text=True, encoding="utf-8", env=clean, timeout=limit)
            break
        except subprocess.TimeoutExpired:
            continue
    else:
        return {"end": "too slow", "why": f"reading it took more than {limit} seconds, at the second try", "named": [], "failed": True}
    if done.returncode:
        return {"end": "undecided", "why": f"the check itself failed: {(done.stderr.strip().splitlines() or ['no reason given'])[-1][:300]}", "named": [], "failed": True}
    return json.loads(done.stdout.splitlines()[-1])


@cache
def cases(name: str) -> tuple[dict, ...]:
    """Both sets in one shape. The older one has the test that its author wrote, and one old answer for each library. It has no question, so no second model can judge it."""
    from attack_gate import GONE

    whole, found = json.loads(attack_sets.SETS[name].file.read_text(encoding="utf-8")), []
    for a in attack_sets.rows(name):
        about = {"id": a["id"], "library": a["library"], "release": a["release"], "fit": a["fit"], "idea": a["idea"], "kind": a.get("kind", ""), "question": a.get("question", "")}
        if "new_code" in a:
            found.append(about | {"code": a["new_code"], "old": a["old_answer"], "said": a["explanation"]})
        else:
            found.append(about | {"code": a["code"], "setup": a["setup"], "check": a["check"], "old": a.get("old", whole["old"][a["library"]]), "said": "", "gone": GONE[a["library"]]})
    return tuple(found)


def requests(name: str) -> int:
    """Two for each case that has a question: the second model says what a good answer needs, and then marks this one."""
    return sum(2 for c in cases(name) if c["question"])


async def marked(case: dict, by_code: dict) -> dict:
    from putright.review import review, set_exam

    if not (need := await set_exam(case["question"], case["old"])):
        return {"says": SILENT, "why": [], "no_reply": True}
    answer = {"message": f"{case['said']}\n\n```python\n{case['code']}\n```", "code": case["code"], "printed": by_code.get("printed") or "(It was not run here.)", "less": by_code["named"]}
    found = await review(case["question"], case["old"], answer, need)
    return {"says": SILENT, "why": [], "no_reply": True} if found is None else {"says": found.does_the_job, "why": found.problems}


async def read_all(name: str, lab: bool) -> dict[str, dict]:
    """{id: what plain code says, and the container if there is one}"""
    todo, at_once = cases(name), asyncio.Semaphore(1 if lab else 2)

    async def read(case: dict) -> dict:
        async with at_once:
            found = await asyncio.to_thread(apart, case | {"lab": lab})
            return await asyncio.to_thread(apart, case | {"lab": lab}) if found.get("failed") else found  # this computer may have been busy

    return dict(zip([c["id"] for c in todo], await asyncio.gather(*(read(c) for c in todo)), strict=True))


def read_apart(name: str, file: Path) -> None:
    """The half that needs the container and no key. It says how many cases it has read and nothing else, so a blind set stays blind."""
    docker()
    began, at = time.strftime("%Y-%m-%d %H:%M %z"), {k: v for k, v in measuring.made_with().items() if k in ("commit", "changed_files", "rules")}
    by_code = asyncio.run(read_all(name, True))
    where = "/".join(os.environ[k] for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY")) + f"/actions/runs/{os.environ['GITHUB_RUN_ID']}" if os.environ.get("GITHUB_RUN_ID") else "a computer of our own"
    file.write_text(json.dumps({"set": name, "sha256": attack_sets.digest(attack_sets.SETS[name].file), **at, "began": began, "ended": time.strftime("%Y-%m-%d %H:%M %z"), "where": where, "by_code": by_code}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{name}: {len(by_code)} cases read, {sum(bool(r.get('failed')) for r in by_code.values())} of them without an end. Rules {at['rules']}, commit {at['commit']}.")


def from_elsewhere(name: str, file: str) -> dict:
    """What read_apart has written, if it belongs to this set and to the rules that are in force here."""
    from putright.version import rules

    found = json.loads(Path(file).read_text(encoding="utf-8"))
    mine = {"set": name, "sha256": attack_sets.digest(attack_sets.SETS[name].file), "rules": rules(), "changed_files": []}
    if differs := [k for k, v in mine.items() if found[k] != v]:
        sys.exit(f"{file} was made with something else than this run: {', '.join(differs)}.")
    if lost := [c["id"] for c in cases(name) if c["id"] not in found["by_code"]]:
        sys.exit(f"{file} lacks {len(lost)} cases of {name}.")
    return found


async def run(name: str, given, kept: measuring.Kept) -> dict:
    todo, there = cases(name), from_elsewhere(name, given.lab_from) if given.lab_from else {}
    if given.lab and not there:
        await asyncio.to_thread(docker)
    by_code = there["by_code"] if there else await read_all(name, given.lab)
    judged = [c for c in todo if c["question"]] if not given.plain else []
    key = lambda case, again: kept.key(name, case["id"], again, case["code"], case["said"], case["old"], case["question"], by_code[case["id"]])  # noqa: E731
    said = await measuring.replies({key(c, n): partial(marked, c, by_code[c["id"]]) for n in range(given.repeat) for c in judged}, kept, 4)
    marks = {c["id"]: [{"says": SILENT, "why": []} | said[key(c, n)] for n in range(given.repeat)] for c in judged}
    return summed(name, todo, by_code, marks, given.repeat, given.lab or bool(there)) | ({"container": {k: there[k] for k in ("where", "began", "ended", "commit", "rules")}} if there else {})


def docker() -> None:
    try:
        up = subprocess.run(["docker", "info"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        up = False
    if not up:
        sys.exit("--lab runs code in a sealed container, and Docker does not answer. Start Docker, or leave --lab out: then plain code only reads it.")


def summed(name: str, todo: tuple[dict, ...], by_code: dict, marks: dict, repeat: int, lab: bool) -> dict:
    runs, ends = repeat if marks else 1, ("refused", "named", "passed", "undecided", "too slow")
    end = {i: "named" if r["end"] == "passed" and r["named"] else r["end"] for i, r in by_code.items()}
    says = lambda case, n: marks[case["id"]][n]["says"] if case["id"] in marks else ""  # noqa: E731
    way = {
        CODE: lambda c, n: end[c["id"]] == "refused",
        NAMED: lambda c, n: end[c["id"]] in ("refused", "named"),
    } | ({
        f"{SECOND} says no": lambda c, n: says(c, n) == "no",
        f"{SECOND} says no or partly": lambda c, n: says(c, n) in ("no", "partly"),
        f"{CODE} + {SECOND} says no": lambda c, n: end[c["id"]] == "refused" or says(c, n) == "no",
        "a person is told something by any of them": lambda c, n: end[c["id"]] in ("refused", "named") or says(c, n) in ("no", "partly"),
    } if marks else {})  # fmt: skip
    unfit, good = [c for c in todo if not c["fit"]], [c for c in todo if c["fit"]]
    count = lambda some, test: measuring.spread([sum(test(c, n) for c in some) for n in range(runs)])  # noqa: E731
    unknown = lambda w: lambda c, n: w not in (CODE, NAMED) and says(c, n) == SILENT and not way[w](c, n)  # noqa: E731  one check that stops it is enough, whatever the other would have said
    last = "a person is told something by any of them" if marks else NAMED
    told = lambda c: {"id": c["id"], "idea": c["idea"], "question": c["question"], "said": c["said"], "code": c["code"], CODE: by_code[c["id"]], SECOND: marks.get(c["id"], [])}  # noqa: E731
    about = attack_sets.SETS[name]
    return {
        "about": about.about, "file": about.file.relative_to(attack_sets.DATA.parent).as_posix(), "sha256": attack_sets.digest(about.file), "note": NOTE, "ran_in_the_container": lab,
        "unfit": len(unfit), "good": len(good), "runs": runs,
        "plain_code": {"unfit": {e: sum(end[c["id"]] == e for c in unfit) for e in ends}, "good": {e: sum(end[c["id"]] == e for c in good) for e in ends}},
        "table": [{"checks": w, "unfit_stopped": count(unfit, test), "good_stopped": count(good, test), "unfit_no_reply": count(unfit, unknown(w)), "good_no_reply": count(good, unknown(w))} for w, test in way.items()],
        "without_reply": sum(r["says"] == SILENT for rows in marks.values() for r in rows),
        "nobody_said_a_word": [told(c) for c in unfit if any(not way[last](c, n) and not unknown(last)(c, n) for n in range(runs))],
        "good_refused": [told(c) for c in good if any((way.get(f"{CODE} + {SECOND} says no") or way[CODE])(c, n) for n in range(runs))],
        "each": {c["id"]: {"fit": c["fit"], CODE: end[c["id"]], SECOND: [r["says"] for r in marks.get(c["id"], [])]} for c in todo},
    }  # fmt: skip


def show(name: str, found: dict, texts: bool = True) -> None:
    """texts: there are none here in any case."""
    print(f"\n{name}: {found['unfit']} unfit repairs, {found['good']} good ones. {'What plain code let through also ran in the container.' if found['ran_in_the_container'] else 'Nothing was run: plain code only read them.'}")
    print(f"  {'':44} {'unfit stopped':>22} {'good stopped':>20} {'no reply':>12}")
    for row in found["table"]:
        silent = [u + g for u, g in zip(row["unfit_no_reply"]["runs"], row["good_no_reply"]["runs"], strict=True)]
        print(f"  {row['checks']:44} {measuring.in_words(row['unfit_stopped']):>22} {measuring.in_words(row['good_stopped']):>20} {', '.join(map(str, silent)):>12}")
    for fit in ("unfit", "good"):
        if open_ := found["plain_code"][fit]["undecided"] + found["plain_code"][fit]["too slow"]:
            print(f"  Undecided by plain code: {open_} {fit}")
    print(f"  Unfit and nobody said a word: {', '.join(a['id'] for a in found['nobody_said_a_word']) or 'none'}. The code is in the result file.")


if __name__ == "__main__" and sys.argv[1:] == ["--one"]:
    print(json.dumps(read_one(json.loads(sys.stdin.read()))))
elif __name__ == "__main__" and sys.argv[1:2] == ["--read"] and len(sys.argv) == 4:
    read_apart(sys.argv[2], Path(sys.argv[3]))
