"""Dify's support bot on GitHub, dosubot: how its answers about settings and limits were found, and how to fetch their texts again.

Dify is an open source program for building AI apps. Reads public threads with the `gh` command, which must be signed in, and writes nothing to GitHub.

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

Added on 25 December 2026, after the search and before a candidate was read: only an answer counts whose value stood on a documentation page on its day or, marked as such, in the
product's own settings file (docker/.env.example of langgenius/dify) on that day. Before 30 March 2026 the page named few settings, so the file is often the only source.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess

import real_bot
from real_bot import as_read

PAGES = real_bot.pages("dify")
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

THREAD = """number title %s comments(first:100){nodes{url createdAt author{login} body %s}}"""
ISSUE = THREAD % ("closed", "")
DISCUSSION = THREAD % ("closed", "replies(first:60){nodes{url createdAt author{login} body}}")


def defaults(day: str) -> dict[str, str]:
    """{setting: its default, if that is a number} on the settings page of a day. The pages give them in tables since March 2026."""
    text = (PAGES / day / "settings.md").read_text(encoding="utf-8")
    return {name: m[1] or m[2] if (m := NUMBER.fullmatch(cell)) else "" for name, cell in [*ROW.findall(text), *HEADING.findall(text)]}


def names() -> list[str]:
    return sorted(name for name, number in defaults(BEFORE).items() if number and not NO_LIMIT.search(name))


def gql(query: str) -> dict:
    done = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}"], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(done.stderr[:300])
    return json.loads(done.stdout)["data"]


def numbers(kind: str, wanted: list[str]) -> set[int]:
    """The threads of one kind in which the bot wrote and one of these names stands. Several searches go into one request."""
    of, left, found = "Issue" if kind == "ISSUE" else "Discussion", [(name, "") for name in wanted], set()
    while left:
        now, left = left[:12], left[12:]
        some = " ".join(
            f"s{n}:search(query:{json.dumps(_words(kind, name))},type:{kind},first:100{f',after:{json.dumps(after)}' if after else ''}){{pageInfo{{hasNextPage endCursor}} nodes{{... on {of}{{number}}}}}}"
            for n, (name, after) in enumerate(now)
        )
        for (name, _), page in zip(now, gql(f"query{{{some}}}").values(), strict=True):
            found |= {n["number"] for n in page["nodes"] if n}
            if page["pageInfo"]["hasNextPage"]:
                left.append((name, page["pageInfo"]["endCursor"]))
        print(f"{len(left):4} searches left, {len(found)} {of.lower()}s so far", flush=True)
    return found


def _words(kind: str, name: str) -> str:
    return f'repo:{REPOSITORY} commenter:{BOT}[bot] "{name}" in:title,body,comments' + (" type:issue" if kind == "ISSUE" else "")


def threads(kind: str, wanted: list[int]) -> list[dict]:
    """These threads with all their comments, ten in one request."""
    field, fields, out = ("issue", ISSUE, []) if kind == "ISSUE" else ("discussion", DISCUSSION, [])
    owner, name = REPOSITORY.split("/")
    for at in range(0, len(wanted), 10):
        some = " ".join(f"t{n}:{field}(number:{n}){{{fields}}}" for n in wanted[at : at + 10])
        out += [t for t in gql(f'query{{repository(owner:"{owner}",name:"{name}"){{{some}}}}}')["repository"].values() if t]
    return out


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
        out.append({"thread": thread["number"], "kind": kind.lower(), "url": comment["url"], "date": comment["createdAt"][:10], "open": not thread["closed"], "question": real_bot.asked(thread["title"], before), "answer": as_read(comment["body"]), "stale": bool(STALE.search(comment["body"]))})
    return out


def search() -> None:
    wanted = names()
    found = {kind: numbers(kind, wanted) for kind in ("ISSUE", "DISCUSSION")}
    every = [a for kind, some in found.items() for thread in threads(kind, sorted(some)) for a in answers(kind, thread)]
    kept = [a | {"names": said} for a in every if a["date"] <= UNTIL and not a["stale"] and english(a["answer"]) and (said := stated(a["answer"], wanted))]
    kept.sort(key=lambda a: hashlib.sha256(a["url"].encode()).hexdigest())
    real_bot.save(real_bot.kept("dify") / "found.json", kept)
    counts = {"settings searched for": len(wanted), "issues": len(found["ISSUE"]), "discussions": len(found["DISCUSSION"]), "comments of the bot in them": len(every), "not in English": sum(not english(a["answer"]) for a in every),
              "notes on old issues": sum(a["stale"] for a in every), "candidates": len(kept)}  # fmt: skip
    print("\n".join(f"{n:6} {what}" for what, n in counts.items()))


def texts(rows: list[dict]) -> list[dict]:
    """All answers of the bot in the threads of these rows."""
    places = {(("ISSUE" if "/issues/" in r["url"] else "DISCUSSION"), int(re.search(r"/(?:issues|discussions)/(\d+)", r["url"])[1])) for r in rows}
    return [a for kind in ("ISSUE", "DISCUSSION") for thread in threads(kind, sorted(n for k, n in places if k == kind)) for a in answers(kind, thread)]
