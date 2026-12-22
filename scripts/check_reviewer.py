"""Can the second opinion tell a repair that does the job from one that does another job?

Each proven repair is shown twice: with its own question, and with somebody else's. The second should always get "no".

  python scripts/check_reviewer.py .cache/runs/0.13.0-dev-i.json [more runs]
"""
import asyncio
import json
import sys
from pathlib import Path

from putright.engine import clean
from putright.review import review
from putright.settings import REVIEWER

comments = {c["url"]: (t, c) for name in ("year-2024", "answers") for t in json.loads(Path(f".cache/{name}.json").read_text(encoding="utf-8")) for c in t["comments"]["nodes"]}
cases = {}
for path in sys.argv[1:]:
    for case in json.loads(Path(path).read_text(encoding="utf-8"))["cases"]:
        if case["proof"].get("kind") == "ran":
            cases[case["id"]] = case


async def main() -> None:
    items, slots = sorted(cases.values(), key=lambda c: c["thread"]), asyncio.Semaphore(4)

    async def ask(asked: dict, given: dict) -> dict:
        thread, comment = comments[asked["url"]]
        async with slots:
            found = await review(f"{thread['title']}\n\n{clean(thread['body'])}", clean(comment["body"]), given["code"], [":".join(g) for g in asked["gone"]])
        return {"question": asked["thread"], "code": given["thread"], "says": found.does_the_job if found else None, "missing": found.missing if found else ""}

    # Shift by half the list, so neighbours about the same feature are less often paired.
    away = max(1, len(items) // 2)
    own, other = await asyncio.gather(asyncio.gather(*(ask(c, c) for c in items)), asyncio.gather(*(ask(c, items[(i + away) % len(items)]) for i, c in enumerate(items))))
    for title, found in (("its own question", own), ("somebody else's question", other)):
        print(f"\n{title}")
        for f in found:
            print(f"  {f['question']} with code for {f['code']}: {f['says']}  {f['missing'][:150]}")
    caught = sum(f["says"] == "no" for f in other)
    print(f"\n{REVIEWER}: refused {caught} of {len(other)} mismatches, and refused {sum(f['says'] == 'no' for f in own)} of {len(own)} matches")
    Path(".cache/runs/reviewer.json").write_text(json.dumps({"model": REVIEWER, "own": own, "other": other}, indent=1), encoding="utf-8")


asyncio.run(main())
