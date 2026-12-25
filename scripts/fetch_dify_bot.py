"""What a real support bot told users of Dify about settings and limits: how its answers were found, and how to fetch their texts again.

  python scripts/fetch_dify_bot.py          fetches the texts of the answers named in data/pages/dify/past-answers.expected.json into .cache/dify-bot.json
  python scripts/fetch_dify_bot.py search   looks for all of them again by the rule below, and writes every candidate to .cache/dify-bot-found.json

Dify is an open source program for building AI apps. Its support bot on GitHub is called dosubot. The bot's texts have no licence to be copied, so the repository holds
the number, the link, the day and at most 25 words of each answer. The texts stay in .cache, which Git ignores. The names of the people who asked are never written down.
Needs the `gh` command, signed in. Reads public threads; writes nothing to GitHub.

The rule. It was written on 25 December 2026, before the first search:

  1. The words to search for are the names of settings on the page of 4 August 2026, the last one before the change of 25 August, whose default is a number.
     Names that end in PORT, HOST, ADDRESS, DB or PASSWORD are left out: their numbers are addresses and no limits.
  2. Every issue and discussion of langgenius/dify in which the bot wrote and one of these names stands is read in full.
  3. A candidate is a comment of the bot up to 24 December 2026, in English, with a line that holds such a name and a number. The bot's notes on old issues ("marking this
     issue as stale") are none.
  4. Then an AI agent reads the candidates. One counts if it states the default of such a setting, or the limit that holds without a change. A value that it only proposes
     to set does not count. Whether the value is right plays no part in this.
  5. Two groups. "changed": it states the default of a setting whose number differs between two versions in data/pages/dify, or that has left the page. All of these are
     taken, up to 40. "same": all others, in the order of the SHA-256 of their links, at most four for one setting, until there are as many as in the first group and at least 30.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES, CACHE = ROOT / "data" / "pages" / "dify", ROOT / ".cache"
NAMED, TEXTS, FOUND = PAGES / "past-answers.expected.json", CACHE / "dify-bot.json", CACHE / "dify-bot-found.json"
REPOSITORY, BOT, BEFORE, UNTIL = "langgenius/dify", "dosubot", "2026-08-04", "2026-12-24"

# {setting: its number on each version of the page that names it, as the pages have it. "" stands for a page that no longer names it}
CHANGED = {
    "APP_MAX_EXECUTION_TIME": "1200, 3600", "WORKFLOW_MAX_EXECUTION_TIME": "1200, 3600", "GUNICORN_TIMEOUT": "200, 360", "CELERY_WORKER_AMOUNT": "1, 4", "SERVER_WORKER_AMOUNT": "cpu cores x 2 + 1, 1",
    "POSTGRES_MAX_CONNECTIONS": "100, 200", "INDEXING_MAX_SEGMENTATION_TOKENS_LENGTH": "500, 4000", "OPENAPI_RATE_LIMIT_PER_TOKEN": "60, 500", "DIFY_AGENT_RUN_RETENTION_SECONDS": "259200, 7200",
    "CODE_MIN_NUMBER": "-9223372036854775808, -9223372036854775807", "GRAPH_ENGINE_MIN_WORKERS": "1, 3, ", "GRAPH_ENGINE_SCALE_UP_THRESHOLD": "3, 0, ", "GRAPH_ENGINE_SCALE_DOWN_IDLE_TIME": "5.0, ",
    "OPS_TRACE_RETRYABLE_DISPATCH_MAX_RETRIES": "60, 780, ", "OPS_TRACE_RETRYABLE_DISPATCH_DELAY_SECONDS": "5, ", "AGENT_BACKEND_RUN_TIMEOUT_SECONDS": "1200, ", "SANDBOX_EXPIRED_RECORDS_CLEAN_GRACEFUL_PERIOD": "21, ",
}  # fmt: skip

ROW = re.compile(r"^\|\s*`([A-Z][A-Z0-9_]+)`\s*\|\s*(.*?)\s*\|", re.M)
HEADING = re.compile(r"^#{2,4} ([A-Z][A-Z0-9_]+)\n+Default: *(.*?) *$", re.M)
NUMBER = re.compile(r"`(-?\d[\d.]*) ?[a-zA-Z]{0,2}`(?: \(.*\))?|\(empty; defaults to (\d+)\)")
NO_LIMIT = re.compile(r"(?:PORT|HOST|ADDRESS|DB|PASSWORD)$")
STALE = re.compile(r"marking this (?:issue|discussion) as stale", re.I)
FOOTER = re.compile(r"\n+(?:-{3,}\s*\n+)?\s*(?:\*?To (?:continue talking to|reply, just mention)|<sup>\s*(?:Help Dosu learn|\[?Did I)|<sub>|#{2,6} (?:About Dosu|Sources)\b|\*\*Sources\*\*).*\Z", re.S)

THREAD = """number title %s comments(first:100){nodes{url createdAt author{login} body %s}}"""
ISSUE = THREAD % ("closed", "")
DISCUSSION = THREAD % ("closed", "replies(first:60){nodes{url createdAt author{login} body}}")


def defaults(day: str) -> dict[str, str]:
    """{setting: its default, if that is a number} on the settings page of a day. The pages give them in tables since March 2026."""
    text = (PAGES / day / "settings.md").read_text(encoding="utf-8")
    return {name: m[1] or m[2] if (m := NUMBER.fullmatch(cell)) else "" for name, cell in [*ROW.findall(text), *HEADING.findall(text)]}


def names() -> list[str]:
    return sorted(name for name, number in defaults(BEFORE).items() if number and not NO_LIMIT.search(name))


def gql(query: str, **given: str) -> dict:
    words = [x for name, value in given.items() for x in ("-f", f"{name}={value}")]
    done = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}", *words], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(done.stderr[:300])
    return json.loads(done.stdout)["data"]


def numbers(kind: str, name: str) -> set[int]:
    """The threads of one kind in which the bot wrote and this name stands."""
    found, cursor, of = set(), "", "Issue" if kind == "ISSUE" else "Discussion"
    query = f"query($q:String!,$c:String){{search(query:$q,type:{kind},first:100,after:$c){{pageInfo{{hasNextPage endCursor}} nodes{{... on {of}{{number}}}}}}}}"
    while True:
        words = f'repo:{REPOSITORY} commenter:{BOT}[bot] "{name}" in:title,body,comments' + (" type:issue" if kind == "ISSUE" else "")
        page = gql(query, q=words, **({"c": cursor} if cursor else {}))["search"]
        found |= {n["number"] for n in page["nodes"] if n}
        if not page["pageInfo"]["hasNextPage"]:
            return found
        cursor = page["pageInfo"]["endCursor"]


def threads(kind: str, wanted: list[int]) -> list[dict]:
    """These threads with all their comments, ten in one request."""
    field, fields, out = ("issue", ISSUE, []) if kind == "ISSUE" else ("discussion", DISCUSSION, [])
    owner, name = REPOSITORY.split("/")
    for at in range(0, len(wanted), 10):
        some = " ".join(f"t{n}:{field}(number:{n}){{{fields}}}" for n in wanted[at : at + 10])
        out += [t for t in gql(f'query{{repository(owner:"{owner}",name:"{name}"){{{some}}}}}')["repository"].values() if t]
    return out


def as_read(body: str) -> str:
    """The text of a comment as a person reads it: without hidden notes, the marks of its sources, addresses behind links, names of people, and the lines the bot's maker puts below."""
    text = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.S)
    text = FOOTER.sub("", text)
    text = re.sub(r"\s*(?:<sup>)?(?:\[\[\d+\]\]\([^)\s]*\))+(?:</sup>)?", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)\s]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)\s]*\)", r"\1", text)
    text = re.sub(r"</?(?:sup|sub|details|summary|br|p|b|i|a|div|span)\b[^>]*>", "", text)
    text = re.sub(r",?\s*(?<![\w/`.])@[\w-]+(?:\[bot\])?", "", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()


def english(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(ord(c) > 0x24F for c in letters) < len(letters) / 20


def stated(text: str, wanted: list[str]) -> list[str]:
    """The names that share a line with a number. The number inside a name is none."""
    return [name for name in wanted if re.search(rf"(?<!\w){name}(?!\w)", text) and any(re.search(rf"(?<!\w){name}(?!\w)", line) and re.search(r"(?<![\w.])\d", line.replace(name, "")) for line in text.split("\n"))]


def comments(thread: dict) -> list[dict]:
    """In the order in which people read them: a comment, then the replies to it."""
    return [x for c in thread["comments"]["nodes"] for x in [c, *(c.get("replies") or {"nodes": []})["nodes"]]]


def answers(kind: str, thread: dict) -> list[dict]:
    """Every comment of the bot in a thread. The question is the title, and for a later answer also what somebody wrote right before it."""
    out, before = [], ""
    for comment in comments(thread):
        if (comment["author"] or {}).get("login") != BOT:
            before = as_read(comment["body"])
            continue
        question = thread["title"] + (f"\n\n{before[:600]}" if before else "")
        out.append({"thread": thread["number"], "kind": kind.lower(), "url": comment["url"], "date": comment["createdAt"][:10], "open": not thread["closed"], "question": question, "answer": as_read(comment["body"]), "stale": bool(STALE.search(comment["body"]))})
    return out


def fingerprint(text: str) -> str:
    """Tells whether a text is still the one that was read, without repeating it."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def search() -> None:
    wanted, found = names(), {"ISSUE": set(), "DISCUSSION": set()}
    for n, name in enumerate(wanted, 1):
        for kind in found:
            found[kind] |= numbers(kind, name)
        print(f"{n:4} of {len(wanted)}  {name:55} {len(found['ISSUE'])} issues, {len(found['DISCUSSION'])} discussions so far", flush=True)
    every = [a for kind, some in found.items() for thread in threads(kind, sorted(some)) for a in answers(kind, thread)]
    kept = [a | {"names": said} for a in every if a["date"] <= UNTIL and not a["stale"] and english(a["answer"]) and (said := stated(a["answer"], wanted))]
    kept.sort(key=lambda a: hashlib.sha256(a["url"].encode()).hexdigest())
    CACHE.mkdir(exist_ok=True)
    FOUND.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {"settings searched for": len(wanted), "issues": len(found["ISSUE"]), "discussions": len(found["DISCUSSION"]), "comments of the bot in them": len(every), "not in English": sum(not english(a["answer"]) for a in every),
              "notes on old issues": sum(a["stale"] for a in every), "candidates": len(kept)}  # fmt: skip
    print("\n".join(f"{n:6} {what}" for what, n in counts.items()))


def fetch() -> None:
    """The texts of the answers that were chosen. One that was edited or taken down since is named, because what was written down about it may no longer hold."""
    rows = json.loads(NAMED.read_text(encoding="utf-8"))["rows"]
    places = {(("ISSUE" if "/issues/" in r["url"] else "DISCUSSION"), int(re.search(r"/(?:issues|discussions)/(\d+)", r["url"])[1])) for r in rows}
    there = {a["url"]: a for kind in ("ISSUE", "DISCUSSION") for thread in threads(kind, sorted(n for k, n in places if k == kind)) for a in answers(kind, thread)}
    out, gone, edited = [], [], []
    for row in rows:
        if not (a := there.get(row["url"])):
            gone.append(row["number"])
            continue
        if fingerprint(a["answer"]) != row["fingerprint"]:
            edited.append(row["number"])
        out.append({"number": row["number"]} | {k: a[k] for k in ("url", "date", "open", "question", "answer")})
    CACHE.mkdir(exist_ok=True)
    TEXTS.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} of {len(rows)} answers are in {TEXTS.relative_to(ROOT).as_posix()}." + (f" No longer there: {gone}." if gone else "") + (f" Edited since they were read: {edited}." if edited else ""))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    search() if sys.argv[1:] == ["search"] else fetch()
