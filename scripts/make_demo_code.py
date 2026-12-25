"""The same loop for code, for the recorded run: five real public answers of a support bot, put right anew. Writes data/demo-code.json.

    uv run python scripts/make_demo_code.py           needs Docker, a model key and the texts that scripts/import_history.py fetches
    uv run python scripts/make_demo_code.py --anew    forgets what an earlier run has finished
    uv run python scripts/make_demo_code.py --picks   says which five it would take, and asks nobody

One program makes all five. If the code, a model or the commit is another one than when the first was made, it refuses to go on and says what to do.

WHICH FIVE. Not by how nice they look. Two full runs over all public answers stand in evidence/, and they say how each one ended. KINDS names five ends. Of each, the answer with the
smallest number is taken, among those whose thread names nobody. A number is made from the address of the answer (see import_history.py), so it says nothing about what is in it.
What comes out now is kept whatever it is: an answer that was given up in the full run may be put right this time, and the other way round.

The file holds the title of the thread, the code, and what the program did with it. It holds no name of a person. The thread itself is one click away.
"""
import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

from recorded import maker, places, refuse_another, refuse_what_no_commit_has

from putright.engine import Release, _whole_code, first_check, import_threads, mend, retest
from putright.letters import SENT
from putright.libraries import LIBRARIES
from putright.mask import hide
from putright.replay import load
from putright.snippets import code_blocks
from putright.store import DOWN, Store
from putright.story import looked_up, of_the_agent

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE, DATA, TEXTS, WORK, TO = ROOT / "evidence", ROOT / "data", ROOT / ".cache", ROOT / ".cache" / "make-demo-code", ROOT / "data" / "demo-code.json"
RUNS = {"langchain": ("live-run-langchain-1.0.0.json", "0.3.27", "1.0.0"), "llama-index": ("live-run-llama-index-0.13.0.json", "0.12.52", "0.13.0")}
ENDS = {
    "looked up": lambda case: case["status"] == "repaired" and case["method"] == "lookup",
    "agent": lambda case: case["status"] == "repaired" and case["method"] == "agent" and case["refused_attempts"] > 0,  # it was sent back at least once
    "given up": lambda case: case["status"] != "repaired",
}
KINDS = (("langchain", "looked up"), ("langchain", "agent"), ("llama-index", "looked up"), ("llama-index", "agent"), ("llama-index", "given up"))
BOTS = {"dosubot", "dosu", "github-actions", "langcarl"}


def names_in(thread: dict) -> set[str]:
    """Everybody who wrote in it or was called by name, but not the bot."""
    texts = [thread["title"], thread.get("body") or "", *(c.get("body") or "" for c in thread["comments"]["nodes"])]
    wrote = {(x.get("author") or {}).get("login") or "" for x in (thread, *thread["comments"]["nodes"])}
    called = {name for text in texts for name in re.findall(r"(?<![\w.`/])@([A-Za-z\d][A-Za-z\d-]{2,38})\b", re.sub(r"(?s)```.*?```|`[^`\n]*`", "", text))}  # in code it is a decorator
    return {name for name in wrote | called if name and name.lower() not in BOTS}


def private(text: str, names: set[str]) -> str:
    """The first thing in it that says who somebody is, or that they would not want to be seen."""
    if found := next((n for n in sorted(names) if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text, re.I)), ""):
        return f"the name {found}"
    if found := re.search(r"(?i)(?:[a-z]:\\+users\\+|/users/|/home/)[\w.-]+", text):
        return f"the folder {found[0]}"
    return "something that is hidden from the models as well" if hide(text) != text else ""


def title(thread: dict) -> str:
    """Without the label of the form and without marks: "[Question]: `Workflow` as tools" is "Workflow as tools"."""
    return " ".join(re.sub(r"^\s*(?:\[[\w ]+\]|Issue|Bug|DOC)\s*:\s*", "", thread["title"]).replace("`", "").split())


def picks() -> list[dict]:
    """The five, by the rule at the top of this file."""
    out, texts = [], {}
    for key, end in KINDS:
        about, (file, _, _) = LIBRARIES[key], RUNS[key]
        if key not in texts:
            rows, threads = {}, {}
            for name in about.history:
                if not (kept := TEXTS / f"{name}.json").is_file():
                    raise SystemExit(f"The texts of {name} are not on this computer. scripts/import_history.py fetches them.")
                rows |= {r["id"]: r for r in load(DATA / f"{name}.jsonl")}
                threads |= {c["url"]: (t, c) for t in json.loads(kept.read_text(encoding="utf-8")) for c in t["comments"]["nodes"]}
            texts[key] = rows, threads
        rows, threads = texts[key]
        cases = sorted((c for c in json.loads((EVIDENCE / file).read_text(encoding="utf-8"))["cases"] if c["source"] == "history" and ENDS[end](c)), key=lambda c: c["answer"])
        for case in cases:
            thread, comment = threads.get(case["url"], (None, None))
            if thread and case["answer"] in rows and not private(title(thread) + "\n" + "\n".join(code_blocks(comment["body"])), names_in(thread)):
                out.append({"library": key, "end": end, "row": rows[case["answer"]], "thread": thread})
                break
        else:
            raise SystemExit(f"No answer of {about.name} that was {end} can be shown.")
    return out


def told_broke(detail: dict) -> str:
    """What the new release did to the code, in one sentence."""
    gone = [tuple(p) for p in detail["gone"]]
    if not gone:
        return f"A call no longer works: {str(detail['calls'][0]).replace('`', '')}."
    modules, names = {m for m, _ in gone}, list(dict.fromkeys(n or m for m, n in gone))
    said = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if len(names) < 4 else f"{names[0]} and {len(names) - 1} more"
    return f"{said} can no longer be imported from {modules.pop()}." if len(modules) == 1 and all(n for _, n in gone) else f"{said} can no longer be imported from where {'it was' if len(names) == 1 else 'they were'}."


def record_of(about, version: str, thread: dict, answer: dict, row: dict, detail: dict, seconds: float) -> dict:
    proof, steps, by_agent = json.loads(row["proof"]), json.loads(row["steps"]), row["method"] == "agent"
    how = "given up" if row["status"] != "repaired" else "agent" if by_agent else "looked up"
    return {
        "library": about.name, "release": version, "question": title(thread), "url": answer["url"], "answered": answer["answered"][:10],
        "old": (_whole_code(answer, {})[0] or "\n\n".join(code_blocks(answer["body"]))).strip(), "broke": told_broke(detail),
        "how": how, "status": row["status"], "new": row["code"].strip() if how != "given up" else "", "reason": row["reason"] if how == "given up" else "",
        "letter": row["message"].replace(SENT, "").strip() if row["status"] in ("repaired", "taken back") else "",  # nobody approved it, and it went nowhere
        "level_says": proof.get("level_says", "") if how != "given up" else "", "refused": sum(s["step"] == "proof" and not s["ok"] for s in steps),
        "seconds": round(proof.get("seconds") or seconds, 1), "steps": of_the_agent(steps, 0.0) if by_agent else looked_up(steps),
    }  # fmt: skip


def this_program(key: str, mine: list[dict]) -> dict[str, str]:
    """Who makes these repairs, for which answers and between which releases."""
    return maker("docker", words=json.dumps([RUNS[key], [p["row"]["id"] for p in mine]]))


async def one_library(key: str, mine: list[dict]) -> list[dict]:
    """A small ledger with these answers. It is tested against the old release and the new one, as in the full run, and each broken answer is put right."""
    about, (_, before, after) = LIBRARIES[key], RUNS[key]
    store, came, now = Store(WORK / f"{key}.db"), about.releases[after], this_program(key, mine)
    try:
        if store.one("select 1 from answers"):
            refuse_another(json.loads(store.get("made_by") or "{}"), now, f"What is finished for {about.name}")
        store.put("made_by", json.dumps(now))
        release = Release(about.lab(before).ready(), about.lab(after).ready(), came, date.fromisoformat(came))
        if not store.one("select 1 from answers"):
            import_threads(store, [p["row"] for p in mine], [p["thread"] for p in mine], before, date.fromisoformat(about.releases[before]))
        if not store.one("select 1 from results where release=?", after):
            first_check(store, about.lab, about.releases, before)
            retest(store, release)
        out, known = [], {}
        for pick in mine:
            answer = store.one("select * from answers where id=?", pick["row"]["id"])
            found = store.one("select verdict, detail from results where answer=? and release=? order by id desc", answer["id"], after)
            if found["verdict"] != "broken":
                raise SystemExit(f"{answer['url']} is {found['verdict']} on {after}, and it was broken in the full run. Look at the lab before anything is recorded.")
            row, detail = made(store, answer, after), json.loads(found["detail"])
            if row is None:
                print(f"{about.name} {after}, {pick['end']} in the full run: {answer['url']}", flush=True)
                began = time.time()
                await mend(store, answer, detail, release, known)
                store.put(f"seconds {answer['id']}", str(time.time() - began))
                if (row := made(store, answer, after)) is None:
                    raise SystemExit("The model or the lab did not reply. Start the script again: it goes on with this answer.")
            out.append(one := record_of(about, after, pick["thread"], answer, row, detail, float(store.get(f"seconds {answer['id']}") or 0)))
            print(f"  {one['how']}, {one['seconds']} s, refused {one['refused']} times. {one['level_says'] or one['reason']}", flush=True)
        return out
    finally:
        store.db.close()


def made(store: Store, answer: dict, version: str) -> dict | None:
    """The repair, if there is one that says something about the code and not about a provider that was down."""
    row = store.one("select * from repairs where answer=? and after_release=? order by id desc", answer["id"], version)
    return None if row is None or json.loads(row["proof"]).get("why") in DOWN else row


def record() -> None:
    chosen, found = picks(), []
    WORK.mkdir(parents=True, exist_ok=True)
    for key in dict.fromkeys(p["library"] for p in chosen):
        found += asyncio.run(one_library(key, [p for p in chosen if p["library"] == key]))
    for pick, one in zip(chosen, found, strict=True):
        if seen := private(json.dumps({k: v for k, v in one.items() if k not in ("url", "steps")}, ensure_ascii=False).replace("\\n", "\n") + "\n".join(s["text"] for s in one["steps"]), names_in(pick["thread"])):
            raise SystemExit(f"NOT WRITTEN. What came out for {one['url']} holds {seen}.")
        if ours := [x for x in places({k: v for k, v in one.items() if k != "old"}) if x not in one["old"]]:  # one that the public answer names itself is nobody's here
            raise SystemExit(f"NOT WRITTEN. What came out for {one['url']} names a folder of this computer: {ours[0]}.")
    TO.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{TO.name}: {len(found)} answers. Read them before they are published.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("--anew", action="store_true", help="forget what an earlier run has finished")
    ask.add_argument("--picks", action="store_true", help="only say which five it would take")
    args = ask.parse_args()
    if args.picks:
        for p in picks():
            print(f"{p['library']}, {p['end']}: {p['row']['id']} {title(p['thread'])} {p['row']['url']}")
        return
    if not os.environ.get("ADAPTION_API_KEY"):
        raise SystemExit("There is no model key, so nothing can be recorded.")
    refuse_what_no_commit_has("docker")
    for old in WORK.glob("*.db*") if args.anew else ():
        old.unlink()
    record()


if __name__ == "__main__":
    main()
