"""How often would there be anything to do? Counts how often the public pages about limits and prices of two services changed a statement that holds an amount.

  uv run python scripts/how_often.py          (needs the GitHub command line, signed in. It only reads, and takes about five minutes)
  ... --since 2024-12-24 --until 2026-12-24   the two years of the stored result, to count them again

The pages come from the public Git history of Docker's docs (Apache 2.0) and Cloudflare's docs (CC BY 4.0).
Each change that reached the published branch is looked at once, whatever number of commits it was made of. Both sides of it are read by our own reader.
A statement went or came if its words are not on any of the watched pages on the other side, so moving a text to another page or heading does not count.
Each statement also stands for an answer that a bot could have given from it. If a change puts another number into the same sentence, that answer is wrong from then on.
Written to evidence/how-often.json: the counts, and the changed lines, shortened.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from datetime import UTC, date, datetime
from difflib import SequenceMatcher
from pathlib import Path
from statistics import mean

from putright.amounts import amounts
from putright.pages import Unreadable, _cut

ROOT = Path(__file__).resolve().parents[1]
WATCHED = [
    {"name": "Docker", "repo": "docker/docs", "branch": "main", "licence": "Apache 2.0", "folders": ["content/manuals/docker-hub/usage", "content/manuals/subscription", "content/manuals/subscription-billing"], "only": ()},
    {"name": "Cloudflare Workers", "repo": "cloudflare/cloudflare-docs", "branch": "production", "licence": "CC BY 4.0", "folders": ["src/content/docs/workers/platform"], "only": ("limits.mdx", "pricing.mdx")},
]
LONGEST, SHOWN, AT_ONCE = 200, 6, 15  # letters of a line, lines of a change (more if more numbers were replaced), and things asked for in one request
LISTED = """commits: object(expression: "%s") { ... on Commit { history(first: 100, path: "%s", since: "%s", until: "%s"%s) { pageInfo { hasNextPage endCursor }
  nodes { oid committedDate parents(first: 2) { totalCount nodes { oid } }
    associatedPullRequests(first: 1) { nodes { number mergedAt baseRefName mergeCommit { oid parents(first: 2) { totalCount nodes { oid } } } } } } } } }"""
TREE = "... on Tree { entries { name type object { oid ... on Tree { entries { name type object { oid } } } } } }"


def ask(repo: str, asked: str) -> dict:
    owner, name = repo.split("/")
    said = subprocess.run(["gh", "api", "graphql", "-F", "query=@-"], input=f'{{ repository(owner: "{owner}", name: "{name}") {{ {asked} }} }}', capture_output=True, text=True, encoding="utf-8")
    if said.returncode:
        raise SystemExit(f"GitHub did not answer: {said.stderr.strip()[:300]}")
    return json.loads(said.stdout)["data"]["repository"]


def in_parts(repo: str, wanted: list, words) -> dict:
    """{thing: what GitHub says about it}, several in one request."""
    found = {}
    for n in range(0, len(wanted), AT_ONCE):
        some = wanted[n : n + AT_ONCE]
        said = ask(repo, " ".join(f"a{i}: {words(one)}" for i, one in enumerate(some)))
        found |= {one: said[f"a{i}"] for i, one in enumerate(some)}
    return found


def changes(repo: str, branch: str, folder: str, since: str, until: str) -> dict[str, dict]:
    """{commit on the branch: when it came there, the commit before it, and the pull request}"""
    found, after = {}, ""
    while True:
        page = ask(repo, LISTED % (branch, folder, since, until, after))["commits"]["history"]
        for commit in page["nodes"]:
            pull = next((p for p in commit["associatedPullRequests"]["nodes"] if p["mergeCommit"] and p["baseRefName"] == branch), None)
            merged = pull and pull["mergeCommit"]
            if merged and (merged["parents"]["totalCount"] == 2 or merged["oid"] == commit["oid"]):  # one commit on the branch stands for the whole pull request
                found[merged["oid"]] = {"day": pull["mergedAt"][:10], "before": merged["parents"]["nodes"][0]["oid"], "pull": pull["number"]}
            elif commit["parents"]["totalCount"] == 1:
                found[commit["oid"]] = {"day": commit["committedDate"][:10], "before": commit["parents"]["nodes"][0]["oid"], "pull": pull["number"] if pull else None}
        if not page["pageInfo"]["hasNextPage"]:
            return found
        after = f', after: "{page["pageInfo"]["endCursor"]}"'


def files(tree: dict | None, folder: str, only: tuple[str, ...]) -> dict[str, str]:
    """{path: number of its content}"""
    found = {}
    for entry in (tree or {}).get("entries") or ():
        inside = [(f"{entry['name']}/{e['name']}", e) for e in entry["object"].get("entries") or ()] if entry["type"] == "tree" else [(entry["name"], entry)]
        found |= {f"{folder}/{name}": e["object"]["oid"] for name, e in inside if e["type"] == "blob" and name.endswith((".md", ".mdx")) and (not only or name in only)}
    return found


def told(text: str) -> set[str]:
    """The statements of a page that hold an amount. "<Render file=… />" is a place for a text from another file, and no statement."""
    try:
        said = [s for s in _cut(text, Path()) if amounts(s.text) and not re.match(r"<[A-Z]\w* ", s.text)]
        return {str(s) if "$" not in s.text and len(s.text.split()) < 4 else s.text for s in said}
    except Unreadable:
        return set()


def pairs(gone: set[str], new: set[str]) -> list[dict]:
    """Which new line took the place of which old one, as far as their words say it."""
    out, left = [], sorted(new)
    for old in sorted(gone):
        near = max(left, key=lambda line: SequenceMatcher(None, old, line).ratio(), default="")
        near = near if near and SequenceMatcher(None, old, near).ratio() > 0.6 else ""
        left = [line for line in left if line != near]
        out.append({"before": old, "after": near})
    return [*out, *({"before": "", "after": line} for line in left)]


def shortened(line: str) -> str:
    return line if len(line) <= LONGEST else line[: LONGEST - 1].rstrip() + "…"


def one_service(service: dict, since: str, until: str) -> dict:
    repo, found = service["repo"], {}
    for folder in service["folders"]:
        found |= changes(repo, service["branch"], folder, since, until)
    wanted = list(dict.fromkeys((commit, folder) for sha, c in found.items() for commit in (sha, c["before"]) for folder in service["folders"]))
    trees = in_parts(repo, wanted, lambda one: f'object(expression: "{one[0]}:{one[1]}") {{ {TREE} }}')
    at = lambda commit: {path: blob for folder in service["folders"] for path, blob in files(trees[commit, folder], folder, service["only"]).items()}  # noqa: E731
    sides = {sha: (at(c["before"]), at(sha)) for sha, c in found.items()}
    blobs = list(dict.fromkeys(blob for both in sides.values() for side in both for blob in side.values()))
    texts = in_parts(repo, blobs, lambda blob: f'object(oid: "{blob}") {{ ... on Blob {{ text }} }}')
    said = {blob: told((texts[blob] or {}).get("text") or "") for blob in blobs}
    rows, versions, sizes = [], Counter(), [sum(bool(said[blob]) for blob in after.values()) for _, after in sides.values()]
    for sha, change in found.items():
        before, after = sides[sha]
        versions.update(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
        old, now = (set().union(*(said[b] for b in side.values())) for side in (before, after))
        if not (gone := old - now) | (new := now - old):
            continue
        changed = pairs(gone, new)
        pages = sorted({path for side in (before, after) for path, blob in side.items() if before.get(path) != after.get(path) and said[blob] & (gone | new)})
        figures = [c for c in changed if amounts(c["before"]).keys() != amounts(c["after"]).keys()]
        figures.sort(key=lambda c: not (c["before"] and c["after"]))  # a number that was replaced says most, so it is shown first
        replaced = sum(bool(c["before"] and c["after"]) for c in figures)
        names = ["/".join(p.split("/")[-2:]) for p in pages]
        rows.append({"day": change["day"], "commit": sha[:12], "pull_request": change["pull"], "pages": names,
                     "another_amount": amounts(gone).keys() != amounts(new).keys(), "number_replaced": bool(replaced), "lines_changed": len(changed),
                     "statements_before": len(old), "statements_with_another_number": replaced,
                     "lines": [{k: shortened(v) for k, v in c.items()} for c in (*figures, *(c for c in changed if c not in figures))][: max(SHOWN, replaced)]})  # fmt: skip
    rows.sort(key=lambda r: r["day"], reverse=True)
    count = lambda some: {"changes": len(some), "with_another_amount": sum(r["another_amount"] for r in some),  # noqa: E731
                          "with_a_number_replaced": sum(r["number_replaced"] for r in some), "days": len({r["day"] for r in some})}  # fmt: skip
    years = sorted({r["day"][:4] for r in rows})
    pages = Counter(p for r in rows for p in r["pages"])
    on = lambda page: [r for r in rows if page in r["pages"]]  # noqa: E731
    return {"name": service["name"], "source": f"https://github.com/{repo}", "licence": service["licence"], "folders": service["folders"], "only": list(service["only"]),
            "pages_with_an_amount": round(mean(sizes), 1) if sizes else 0, "versions_of_a_page": sum(versions.values()), "changes_looked_at": len(found),
            "changed_a_statement_with_an_amount": count(rows), "per_year": {y: count([r for r in rows if r["day"][:4] == y]) for y in years},
            "per_page": {p: count(on(p)) for p, _ in pages.most_common()}, "changes": rows}  # fmt: skip


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--since", type=date.fromisoformat, help="the first day, as 2024-12-24. Two years ago if left out")
    options.add_argument("--until", type=date.fromisoformat, help="the last day. Today if left out")
    options.add_argument("--out", type=Path, default=ROOT / "evidence" / "how-often.json")
    args = options.parse_args()
    today = args.until or datetime.now(UTC).date()
    since = args.since or today.replace(year=today.year - 2, day=min(today.day, 28))
    services = [one_service(s, f"{since}T00:00:00Z", f"{today}T23:59:59Z") for s in WATCHED]
    args.out.write_text(json.dumps({
        "what": "Changes on the published branch that took away or brought a statement with an amount, as Putright's reader sees the pages. another_amount: the changed lines do not hold the same numbers on both sides, so it was not only the words. number_replaced: a sentence stayed much the same and its number changed. pages_with_an_amount: how many of the watched pages held such a statement, as a mean over the changes looked at. versions_of_a_page: how many times one of the files was changed at all, added up. statements_before: the different statements with an amount on all watched pages before the change. statements_with_another_number: how many of them were replaced by nearly the same sentence with another number, matched by a program and not by a person. Texts that Cloudflare keeps in other files and shows on these pages are not counted.",
        "from": since.isoformat(), "to": today.isoformat(), "services": services}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")  # fmt: skip
    for s in services:
        print(f"{s['name']}: {s['changes_looked_at']} changes looked at, {s['changed_a_statement_with_an_amount']}\n  per year {s['per_year']}\n  per page {s['per_page']}")


if __name__ == "__main__":
    main()
