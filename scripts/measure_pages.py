"""Answers without code, measured: ask the test questions on the first version of the pages, then let the next two versions arrive.

    uv run python scripts/measure_pages.py docker-hub            all of them, writes evidence/pages-docker-hub.json
    uv run python scripts/measure_pages.py docker-hub price ...  only these

What should happen to each answer was written down before the first run, in data/pages/<service>/questions.json.
Every repair is approved, so the second version is tested against the corrected answers, as it would be in use.
"""
import asyncio
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

from putright.decide import NOTHING
from putright.engine import READY, STILL, Release, in_words, mend, retest
from putright.facts import CannotSay, state, told
from putright.libraries import LIBRARIES, from_pages
from putright.settings import MODEL, REVIEWER
from putright.store import Store
from putright.tracing import start

name = sys.argv[1]
about = LIBRARIES.get(name) or from_pages(Path("data/pages") / name)
questions = json.loads((about.pages / "questions.json").read_text(encoding="utf-8"))["questions"]
versions = list(about.releases)[: 1 + max(len(q.get("then", [])) for q in questions)]  # the ones for which an outcome was written down
holds = lambda text, says: all(re.search(p, text, re.I) for p in says or [])  # noqa: E731


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    start()
    only, began, slots, out = set(sys.argv[2:]), time.time(), asyncio.Semaphore(3), {}
    ledger = Path(f".cache/pages-{name}.db")  # can be opened with: putright serve --library docker-hub --db .cache/pages-docker-hub.db
    ledger.unlink(missing_ok=True)
    store = Store(ledger)
    store.put("library", name)
    todo = [q for q in questions if not only or q["id"] in only]
    first = about.lab(versions[0])

    async def ask(q: dict) -> None:
        async with slots:
            said = await state(q["ask"], first)
        gave = not isinstance(said.result, CannotSay)
        right = gave and holds(said.result.answer, q["says"]) if q["says"] else not gave
        out[q["id"]] = {"ask": q["ask"], "first": {"right": right, "answer": said.result.answer if gave else None, "declined": None if gave else said.result.reason, "lines": said.lines, "refused": sum(not s["ok"] for s in said.steps), "seconds": said.seconds, "tokens": said.tokens}, "then": []}
        if gave:
            store.add_answer(id=q["id"], source="history", person=q["id"], question=q["ask"], body=told(said.result.answer, said.lines, in_words(date.fromisoformat(about.releases[versions[0]])), pages=first, question=q["ask"]),
                             answered=about.releases[versions[0]], release=versions[0], check_kind="pages", check={"lines": said.lines}, thread_open=True)  # fmt: skip
        print(f"{time.time() - began:4.0f}s {versions[0]} {'ok   ' if right else 'WRONG'} {q['id']:16} {said.result.answer if gave else 'declined: ' + said.result.reason}")

    await asyncio.gather(*(ask(q) for q in todo))
    for n, version in enumerate(versions[1:]):
        release = Release(about.lab(versions[n]), about.lab(version), about.releases[version], date.fromisoformat(about.releases[version]))
        verdicts: dict[str, str] = {}
        retest(store, release, lambda a, v, kept=verdicts: kept.__setitem__(a["id"], v))

        async def follow(q: dict, n: int = n, version: str = version, release: Release = release, verdicts: dict = verdicts) -> None:
            if q["id"] not in verdicts or n >= len(q.get("then", [])):
                return
            want, row = q["then"][n], None
            waits = verdicts[q["id"]] == "already broken" or json.loads(store.one("select check_data from answers where id=?", q["id"])["check_data"]).get("taken_back")  # taken back when the version before arrived
            if verdicts[q["id"]] in ("broken", STILL):
                detail = json.loads(store.one("select detail from results where answer=? order by id desc", q["id"])["detail"])
                async with slots:
                    row = await mend(store, store.one("select * from answers where id=?", q["id"]), detail, release)
            happened = "person" if waits else "untouched" if row is None else "person" if row["status"] != "repaired" else "still true" if row["proof"]["still_true"] or row["proof"].get("same_for_them") else "corrected"
            text = "" if row is None or row["status"] != "repaired" else re.split(r"\n\nThe page, as (?:it stood|published) on ", row["message"])[0]
            right = happened in (want["is"], *want.get("or", [])) and (happened in ("untouched", "person", "still true") or holds(text, want.get("says")))
            out[q["id"]]["then"].append({"version": version, "happened": happened, "taken_back": bool(row and row["status"] == "taken back"), "wanted": [want["is"], *want.get("or", [])], "right": right, "action": row["action"] if row else NOTHING, "message": row and row["message"], "reason": row and row["reason"]})
            print(f"{time.time() - began:4.0f}s {version} {'ok   ' if right else 'WRONG'} {q['id']:16} {happened:11} {(text or (row and row['reason']) or '')[:400]!r}")
            if row and row["status"] in READY:
                store.approve(store.one("select id from repairs where answer=? and after_release=?", q["id"], version)["id"])

        store.put("release", version)
        await asyncio.gather(*(follow(q) for q in todo))

    steps = [s for q in out.values() for s in q["then"]]
    print(f"first answers: {sum(q['first']['right'] for q in out.values())} of {len(out)} right; after a change: {sum(s['right'] for s in steps)} of {len(steps)} handled as they should be; {sum(s['happened'] == 'untouched' for s in steps)} needed no model")
    if not only:
        Path(f"evidence/pages-{name}.json").write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "model": MODEL, "second_model": REVIEWER, "questions": out}, indent=1, ensure_ascii=False), encoding="utf-8")


asyncio.run(main())
