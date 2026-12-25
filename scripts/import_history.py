"""Collect one support bot's public answers from GitHub.

  uv run python scripts/import_history.py run-llama/llama_index dosubot llama_index.core 2025-01-01 2026-12-22 answers

Full text goes to .cache/ (never committed). data/<name>.jsonl keeps links, dates and import names only.
Needs the `gh` command, signed in. Reads public threads; writes nothing to GitHub.
"""
import concurrent.futures as cf
import hashlib
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from putright.snippets import answer_imports  # noqa: E402

FIELDS = """number url title body createdAt closedAt state author{login}
 comments(first:60){nodes{url createdAt author{login} authorAssociation body}}"""


def gql(query: str, **variables) -> dict:
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        args += ["-f", f"{key}={value}"]
    done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(done.stderr[:300])
    return json.loads(done.stdout)["data"]


def threads(repo: str, bot: str, window: str) -> list[dict]:
    query = f"query($q:String!,$c:String){{search(query:$q,type:ISSUE,first:25,after:$c){{pageInfo{{hasNextPage endCursor}} nodes{{... on Issue{{{FIELDS}}}}}}}}}"
    found, cursor = [], None
    while True:
        extra = {"c": cursor} if cursor else {}
        page = gql(query, q=f"repo:{repo} commenter:{bot}[bot] type:issue created:{window} sort:created-asc", **extra)["search"]
        found += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return found
        cursor = page["pageInfo"]["endCursor"]


def windows(start: str, end: str, days: int = 10) -> list[str]:
    """GitHub search stops at 1,000 results, so ask for ten days at a time."""
    first, last, out = date.fromisoformat(start), date.fromisoformat(end), []
    while first <= last:
        out.append(f"{first}..{min(first + timedelta(days - 1), last)}")
        first += timedelta(days)
    return out


def main(repo: str, bot: str, package: str, start: str, end: str, name: str) -> None:
    root = Path(__file__).resolve().parents[1]
    with cf.ThreadPoolExecutor(4) as pool:
        batches = list(pool.map(lambda w: threads(repo, bot, w), windows(start, end)))
    everything = [t for batch in batches for t in batch if t]
    (root / ".cache").mkdir(exist_ok=True)
    (root / ".cache" / f"{name}.json").write_text(json.dumps(everything), encoding="utf-8")
    people: dict[str, str] = {}
    rows, total = [], 0
    for thread in sorted(everything, key=lambda t: t["createdAt"]):
        for comment in thread["comments"]["nodes"]:
            if (comment["author"] or {}).get("login") != bot:
                continue
            total += 1
            pairs = answer_imports(comment["body"], package)
            if pairs:
                login = (thread["author"] or {}).get("login", "deleted")
                person = people.setdefault(login, f"person-{len(people) + 1:03d}")
                key = hashlib.sha256(comment["url"].encode()).hexdigest()
                rows.append({"id": key[:10], "url": comment["url"], "date": comment["createdAt"][:10], "person": person,
                             "thread_open": thread["state"] == "OPEN", "closed": (thread["closedAt"] or "")[:10] or None,
                             "imports": pairs, "locked": int(key[-4:], 16) % 10 < 4})  # fmt: skip
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(everything)} threads, {total} bot answers, {len(rows)} with {package} imports, {sum(r['locked'] for r in rows)} locked")


if __name__ == "__main__":
    main(*sys.argv[1:7])
