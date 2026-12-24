"""Past answers from the files that other programs write: a table (CSV), JSON, or an export of Zendesk, Slack or GitHub.

Every reader gives rows with a question, an answer, a day, a person and whether the conversation is still open.
A conversation is not a question with an answer. Of each one we take what the customer wrote first, and the first public reply to it by the bot or an agent.
A row that cannot be used is left out and named with its reason. Whatever a file does not say is written down as a note, and never guessed in silence.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

NAMES = {  # {what we need: the names a column may have, the plainest first}
    "question": ("question", "customer question", "asked", "ask", "query", "prompt", "customer message", "user message"),
    "answer": ("answer", "bot answer", "reply", "response", "bot reply", "bot response", "agent reply"),
    "date": ("date", "answered at", "answered", "answer date", "replied at", "created at", "created", "createdat", "timestamp", "sent at", "day", "time", "asked at"),
    "person": ("person", "customer", "customer id", "customer email", "email", "user", "user id", "user email", "requester", "contact", "name"),
    "open": ("open", "is open", "status", "state"),
}
NEEDED = ("question", "answer", "date")
OPEN = {"yes", "true", "1", "open", "new", "pending", "hold", "on hold", "on-hold", "waiting", "active", "reopened"}
ORDERS = {"day-first": "03/02/2025 is 3 February", "month-first": "03/02/2025 is 2 March"}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


class Answers(list):
    """The rows, and what the person who gave the file should know about them."""

    def __init__(self, rows: list[dict], skipped: list[str] | None = None, notes: list[str] | None = None):
        super().__init__(rows)
        self.skipped, self.notes = skipped or [], notes or []

    def told(self) -> list[str]:
        if not self.skipped:
            return self.notes
        more = f" And {len(self.skipped) - 5} more." if len(self.skipped) > 5 else ""
        return [*self.notes, f"{len(self.skipped)} {'row was' if len(self.skipped) == 1 else 'rows were'} left out. {' '.join(f'{s}.' for s in self.skipped[:5])}{more}"]


class _Skip(ValueError):
    """This one cannot be used, and the others can."""


def read(file: Path, order: str = "") -> Answers:
    """order: "day-first" or "month-first", for days such as 03/02/2025, which can be read in both ways."""
    if not file.exists():
        raise ValueError(f"There is no file {file}. Look at the name and the folder.")
    if file.is_dir():
        found = _conversations(slack(file), "conversation")
        found.notes.append("Slack does not say who works for you, so the first reply was taken that a bot or somebody else than the asker wrote.")
    else:
        text = _text(file)
        objects, broken = _objects(text) if text[:1] in ("{", "[") else (None, [])
        found = _table(file.name, text, order) if objects is None else _json(file.name, objects, broken, order)
    if not found:
        raise ValueError(f"{file.name} holds no answer that can be used. {' '.join(found.told())}".strip())
    return found


def _text(file: Path) -> str:
    """The letters of a file. Excel writes UTF-16 or the older Windows letters, and says so only by its first bytes, or not at all."""
    data = file.read_bytes()
    if data[:4] == b"PK\x03\x04":
        raise ValueError(f"{file.name} is a packed file, such as an Excel workbook or a ZIP. Save the sheet as CSV, or unpack it first.")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace").strip("\ufeff \r\n")
    if data[1:200:2].count(0) > 20:  # every second byte is empty: the same without the sign at its start
        return data.decode("utf-16-le", errors="replace").strip()
    try:
        return data.decode("utf-8-sig").strip("\r\n ")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace").strip("\r\n ")


# Tables


def _table(name: str, text: str, order: str) -> Answers:
    marked = re.match(r"sep=(.)\r?\n", text)  # Excel writes this line for itself
    text = text[marked.end() :] if marked else text
    header = text.split("\n", 1)[0]
    by = marked[1] if marked else max(",;\t|", key=lambda mark: (len(_columns(next(csv.reader([header], delimiter=mark), []))), header.count(mark)))
    lines, rows, last = csv.reader(io.StringIO(text, newline=""), delimiter=by), [], 0
    try:
        names = next(lines, [])
        for cells in lines:
            first, last = max(last, 1) + 1, lines.line_num  # a cell may hold several lines, so a row begins behind the end of the one before
            if any(c.strip() for c in cells):
                rows.append((f"Line {first + bool(marked)}", dict(zip(names, cells, strict=False))))
    except csv.Error as problem:
        raise ValueError(f"{name} cannot be read as a CSV: {problem}") from None
    return _rows(name, names, rows, order)


def _columns(names: list[str]) -> dict[str, str]:
    """{what we need: the column that holds it}"""
    there = {re.sub(r"[\s_-]+", " ", n).strip().lower(): n for n in reversed(names)}
    return {need: there[found] for need, known in NAMES.items() if (found := next((k for k in known if k in there), ""))}


def _rows(name: str, names: list[str], rows: list[tuple[str, dict]], order: str) -> Answers:
    columns = _columns(names)
    if lacking := [need for need in NEEDED if need not in columns]:
        raise ValueError(f"{name} needs the columns {', '.join(NEEDED)}; missing: {', '.join(lacking)}. It has: {', '.join(n for n in names if n)[:300] or 'nothing'}.")
    if not rows:
        raise ValueError(f"{name} needs the columns {', '.join(NEEDED)}; it is empty")
    guessed = any(need != column.strip().lower() for need, column in columns.items())
    notes = [f'Columns taken: {", ".join(f"{need} from {column!r}" for need, column in columns.items())}.'] if guessed else []
    order, note = _order(name, [(where, _plain(row.get(columns["date"]))) for where, row in rows], order)
    found, skipped = [], []
    for where, row in rows:
        said = {need: _plain(row.get(column)) for need, column in columns.items()}
        try:
            if empty := [need for need in ("question", "answer") if not said[need]]:
                raise _Skip(f"the {' and the '.join(empty)} {'is' if len(empty) == 1 else 'are'} empty")
            found.append(said | {"date": _day(said["date"], order), "person": said.get("person", ""), "open": said.get("open", "").lower() in OPEN})
        except _Skip as why:
            skipped.append(f"{where}: {why}")
    return Answers(_named(found), skipped, [*notes, *note])


def _named(rows: list[dict]) -> list[dict]:
    """Someone without a name is called after what they asked and not after the line, so a file may grow at either end."""
    seen: Counter = Counter()
    for row in rows:
        same = hashlib.sha256("\0".join((row["question"], row["answer"], row["date"])).encode("utf-8", "replace")).hexdigest()[:6]
        seen[same] += 1
        row["person"] = row["person"] or f"person-{same}" + (f"-{seen[same]}" if seen[same] > 1 else "")
    return rows


def _plain(value: object) -> str:
    """A person may stand there as {"name": …, "email": …}."""
    if isinstance(value, dict):
        value = next((value[k] for k in ("email", "id", "login", "name") if value.get(k)), "")
    return "" if value is None else str(value).strip()


# Days

SLASHED = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d\d)\b")


def _order(name: str, days: list[tuple[str, str]], order: str) -> tuple[str, list[str]]:
    """Which number of 03/02/2025 is the day. Another row can settle it, for 25/02/2025 can be read in one way only. If none does, a person has to say it."""
    both, sure = "", {}
    for where, text in days:
        if m := SLASHED.match(text):
            first, second = int(m[1]), int(m[2])
            if first > 12 or second > 12:
                sure.setdefault("day-first" if first > 12 else "month-first", f"{where} says {m[0]}")
            elif first != second:
                both = both or f"{where} says {m[0]}, and that can be read in two ways"
    if order or not both:
        return order, []
    if len(sure) == 1:
        found, why = next(iter(sure.items()))
        return found, [f"Days are read {found}, because {why[0].lower()}{why[1:]}."]
    raise ValueError(f"{name}: {both}. Start again with " + " or ".join(f"--dates {key} ({meaning})" for key, meaning in ORDERS.items()) + ".")


def _day(text: str, order: str = "") -> str:
    """The day as 2025-02-03. Read are 2025-02-03 with or without a time, 3 Feb 2025, Feb 3, 2025, 03.02.2025, seconds since 1970, and 03/02/2025 in the order given."""
    try:
        if m := re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", text):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := re.fullmatch(r"(\d{10})(?:\d{3})?(?:\.\d+)?", text):
            return datetime.fromtimestamp(int(m[1]), UTC).date().isoformat()
        if m := re.match(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\b", text):  # with dots, the day always comes first
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        if m := SLASHED.match(text):
            first, second, year = int(m[1]), int(m[2]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            day_first = first > 12 or second <= 12 and order != "month-first"
            return date(year, *((second, first) if day_first else (first, second))).isoformat()
        words = re.match(r"(?:[A-Za-z]{3,9},? )?(?:(\d{1,2})(?:st|nd|rd|th)?[ -]([A-Za-z]{3,9})\.?,?|([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,?)[ -](\d{4})\b", text)
        if words and (month := (words[2] or words[3])[:3].lower()) in MONTHS:
            return date(int(words[5]), MONTHS.index(month) + 1, int(words[1] or words[4])).isoformat()
    except ValueError:
        pass
    raise _Skip(f"the date {text!r} is not YYYY-MM-DD" if text else "the date is empty")


# JSON and exports


def _objects(text: str) -> tuple[list | None, list[str]]:
    """The objects of a JSON file, or of one with an object on each line (JSON Lines, NDJSON), and the lines that are broken."""
    try:
        whole = json.loads(text)
    except ValueError:
        found, broken = [], []
        for n, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    found.append(json.loads(line))
                except ValueError:
                    broken.append(f"Line {n}: this is no JSON")
        return (found, broken) if found else (None, [])
    if isinstance(whole, dict):  # {"tickets": […]}
        whole = next((v for v in whole.values() if isinstance(v, list)), [whole])
    return whole, []


def _json(name: str, objects: list, broken: list[str], order: str) -> Answers:
    objects = [o for o in objects if isinstance(o, dict)]
    if any("ticket" in o or "requester_id" in o for o in objects):
        found = _conversations(zendesk(objects), "ticket")
    elif any("title" in o and isinstance(o.get("comments"), list) for o in objects):
        found = _conversations(github(objects), "issue")
    elif any("title" in o and "comments_url" in o for o in objects):
        raise ValueError(f"{name} holds issues without their comments. Export them with: {ISSUES}")
    elif any("ts" in o for o in objects):
        raise ValueError(f"{name} looks like one day of a Slack channel. Give the folder of the channel, because an answer may stand in the file of another day.")
    else:
        found = _rows(name, list(dict.fromkeys(k for o in objects for k in o)), [(f"Object {n}", o) for n, o in enumerate(objects, 1)], order)
    found.skipped = broken + found.skipped
    return found


def _conversations(each: Iterator[tuple[str, dict | str]], one: str) -> Answers:
    """Each reader gives (its number, a row) or (its number, why there is none)."""
    rows, skipped = [], []
    for number, row in each:
        if isinstance(row, dict) and row["question"] and row["answer"]:
            rows.append(row)
        else:
            skipped.append(f"{one.capitalize()} {number}: {row if isinstance(row, str) else 'the question or the answer is empty'}")
    return Answers(_named(rows), skipped)


NOBODY = "no public reply to the customer"


def zendesk(objects: list[dict]) -> Iterator[tuple[str, dict | str]]:
    """The full JSON export: {"ticket": {…}} on each line, or the same in a list called tickets.
    A ticket has a requester, and comments with an author. A comment that is not public is a note among colleagues.
    A ticket of more than 1 MB comes without its comments. Zendesk leaves out the tickets of its own AI agents, so the answers of that bot need another way."""
    for one in objects:
        ticket = one.get("ticket", one)
        number, asker, comments = str(ticket.get("id", "?")), _who(ticket, "requester"), ticket.get("comments")
        if not isinstance(comments, list):
            yield number, "it holds no comments"
            continue
        others = {str(i) for i in ticket.get("collaborator_ids") or ()} | {str(i) for i in ticket.get("follower_ids") or ()}
        public = sorted((c for c in comments if c.get("public", True)), key=lambda c: str(c.get("created_at", "")))
        asked = [c for c in public if _who(c, "author") == asker]
        begin = str(asked[0].get("created_at", "")) if asked else str(ticket.get("created_at", ""))
        reply = next((c for c in public if _who(c, "author") not in {asker, *others} and _role(c) != "end-user" and str(c.get("created_at", "")) >= begin), None)
        if not reply:
            yield number, NOBODY
            continue
        said = _body(asked[0]) if asked else str(ticket.get("description") or "")
        yield number, _row(ticket.get("subject"), said, _body(reply), reply.get("created_at"), asker, str(ticket.get("status", "")).lower() in OPEN)


def _who(thing: dict, role: str) -> str:
    return str(thing.get(f"{role}_id") or _plain(thing.get(role) or ""))


def _role(comment: dict) -> str:
    author = comment.get("author")
    return str(author.get("role", "")) if isinstance(author, dict) else ""


def _body(comment: dict) -> str:
    return str(comment.get("plain_body") or comment.get("body") or html.unescape(re.sub(r"<[^>]+>", " ", str(comment.get("html_body") or ""))))


ISSUES = "gh issue list --state all --limit 1000 --json number,title,body,author,comments,createdAt,state"
STAFF = {"OWNER", "MEMBER", "COLLABORATOR"}


def github(objects: list[dict]) -> Iterator[tuple[str, dict | str]]:
    """What the command in ISSUES writes. Each comment says whether its author belongs to the project."""
    for issue in objects:
        number = str(issue.get("number", "?"))
        if "pull_request" in issue:
            yield number, "it is a pull request"
            continue
        author, comments = issue.get("author") or issue.get("user") or {}, issue.get("comments")
        asker = str(author.get("login", ""))
        reply = next((c for c in comments if isinstance(c, dict) and not c.get("isMinimized") and _answers(c, asker)), None) if isinstance(comments, list) else None
        if not reply:
            yield number, "no reply by a bot or by somebody who belongs to the project"
            continue
        clean = lambda text: re.sub(r"<!--.*?-->", "", str(text or ""), flags=re.S).strip()  # noqa: E731
        day, still_open = reply.get("createdAt") or reply.get("created_at"), str(issue.get("state", "")).lower() in OPEN
        yield number, _row(issue.get("title"), clean(issue.get("body")), clean(reply.get("body")), day, asker, still_open)


def _answers(comment: dict, asker: str) -> bool:
    author = comment.get("author") or comment.get("user") or {}
    login = str(author.get("login", ""))
    bot = login.endswith("[bot]") or author.get("type") == "Bot" or bool(author.get("is_bot"))
    return login != asker and (bot or str(comment.get("authorAssociation") or comment.get("author_association") or "") in STAFF)


def slack(folder: Path) -> Iterator[tuple[str, dict | str]]:
    """The folder of one channel, with a file for each day, or the whole export with a folder for each channel.
    A thread is a message with a thread_ts of its own, and its replies carry the same one.
    Messages outside a thread are left alone, because nothing says what they reply to."""
    days = sorted(f for f in folder.rglob("*.json") if re.fullmatch(r"\d{4}-\d\d-\d\d", f.stem))
    if not days:
        raise ValueError(f"{folder} holds no files such as 2025-02-03.json, so it is no export of a Slack channel.")
    channels: dict[Path, list[dict]] = {}
    for file in days:
        try:
            channels.setdefault(file.parent, []).extend(m for m in json.loads(file.read_text(encoding="utf-8")) if isinstance(m, dict))
        except ValueError:
            yield f"in {file.name}", "the file is no JSON"
    for channel, messages in channels.items():
        threads: dict[str, list[dict]] = {}
        for m in messages:
            if m.get("thread_ts") and m.get("subtype") in (None, "bot_message", "thread_broadcast", "file_share"):
                threads.setdefault(m["thread_ts"], []).append(m)
        for ts, said in threads.items():
            first = next((m for m in said if m.get("ts") == ts), None)
            if not first or _is_bot(first):
                continue  # a bot that starts a thread has not been asked anything
            replies = sorted((m for m in said if float(m["ts"]) > float(ts) and (_is_bot(m) or m.get("user") != first.get("user"))), key=lambda m: float(m["ts"]))
            number = f"{channel.name} {ts}"
            yield number, _row("", _said(first), _said(replies[0]), replies[0]["ts"], str(first.get("user", "")), False) if replies else NOBODY


def _is_bot(message: dict) -> bool:
    return bool(message.get("bot_id")) or message.get("subtype") == "bot_message"


def _said(message: dict) -> str:
    """Slack writes a link as <https://…|its words>, a person as <@U123>, and three signs as HTML does."""
    text = re.sub(r"<(?:https?:|mailto:)[^|>]*\|([^>]*)>", r"\1", str(message.get("text", "")))
    return html.unescape(re.sub(r"<([^>|]*)(?:\|[^>]*)?>", lambda m: "" if m[1][:1] in "@!" else m[1], text)).strip()


def _row(subject: object, question: str, answer: str, day: object, person: str, still_open: bool) -> dict | str:
    subject, question = str(subject or "").strip(), question.strip()
    if subject and subject.lower() not in question.lower():
        question = f"{subject}\n\n{question}".strip()
    try:
        return {"question": question, "answer": answer.strip(), "date": _day(str(day or "")), "person": person, "open": still_open}
    except _Skip as why:
        return str(why)
