"""Connect Zendesk. It hands the past answers of your tickets to Putright, and puts each letter that a person approved on the ticket it belongs to.

    uv run --env-file .env python examples/zendesk.py --take 2026-01-01     takes over the first answer on every ticket that changed since that day. Or give the file of a JSON export
    uv run --env-file .env python examples/zendesk.py                       shows what it would post, and posts nothing
    uv run --env-file .env python examples/zendesk.py --send                posts each letter as a public reply. With --follow-up it opens a new ticket where the old one is closed

.env.example names the keys it needs. It was tested against a stand-in that behaves as Zendesk's documents say, and never against Zendesk itself. Try it in a sandbox of yours first,
with a ledger of its own (`serve --db sandbox.db`), because a letter that was posted there counts as sent.
Let one computer send. A second one is noticed almost always, and not in every second.
Whether a reply goes out as an e-mail is up to the triggers in your Zendesk. Those it comes with send one.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime
from itertools import groupby
from pathlib import Path

import httpx

from putright import imports

CHANNEL, MARK, TICKETS = "zendesk", "putright", "/api/v2/tickets"
MOST = 64_000  # bytes of a comment. Zendesk cuts what is longer, and says nothing
NOTES = Path("zendesk-posted.db")  # numbers of letters and tickets, and nothing else
putright = httpx.Client(base_url=os.getenv("PUTRIGHT", "http://127.0.0.1:8017"), headers={"x-bot-key": os.getenv("PUTRIGHT_BOT_KEY", "")}, timeout=60)
zendesk = httpx.Client(timeout=60)


# Zendesk


def sign_in(scope: str) -> None:
    """A fresh access token for this run. Zendesk makes no new API tokens since October 2026 and ends the old ones in April 2027, so it takes an OAuth client."""
    url, client, secret = (os.getenv(f"ZENDESK_{name}", "").strip() for name in ("URL", "CLIENT_ID", "CLIENT_SECRET"))
    if not (url and client and secret):
        raise SystemExit("Set ZENDESK_URL, ZENDESK_CLIENT_ID and ZENDESK_CLIENT_SECRET. .env.example says where they come from.")
    if not url.startswith("https://") and httpx.URL(url).host not in ("127.0.0.1", "localhost"):
        raise SystemExit("ZENDESK_URL has to begin with https://, or others can read the secret on its way.")
    zendesk.base_url = url
    reply = ask("POST", "/oauth/tokens", json={"grant_type": "client_credentials", "client_id": client, "client_secret": secret, "scope": scope, "expires_in": 86_400})
    if not reply.is_success:
        raise SystemExit(f"Zendesk does not let this program in: {complaint(reply)}. Look at ZENDESK_CLIENT_ID and ZENDESK_CLIENT_SECRET.")
    zendesk.headers["authorization"] = f"Bearer {reply.json()['access_token']}"


def ask(method: str, path: str, **more) -> httpx.Response:
    """429 means that too much was asked, that nothing was done, and how many seconds to wait. 503 can mean the same, but then nobody knows whether something was done, so only a question is asked again."""
    for _ in range(10):
        reply = zendesk.request(method, path, **more)
        if reply.status_code != 429 and not (reply.status_code == 503 and method == "GET" and "retry-after" in reply.headers):
            break
        pause(reply)
    return reply


def pause(reply: httpx.Response) -> None:
    seconds = int(said) if (said := reply.headers.get("retry-after", "")).isdigit() else 60
    print(f"Zendesk asks for a pause of {seconds} seconds.", flush=True)
    time.sleep(seconds)


def complaint(reply: httpx.Response) -> str:
    """What Zendesk says is wrong, in its own words."""
    try:
        said = reply.json()
        words = said.get("error_description") or said.get("description") or said.get("error")
        details = [d.get("description", "") for some in (said.get("details") or {}).values() for d in some]
    except (ValueError, AttributeError, TypeError):
        words, details = "", []
    return " ".join(str(w) for w in (reply.status_code, words, *details) if w)[:300]


def read(path: str, **params) -> dict:
    """Nothing, if there is no such thing."""
    reply = ask("GET", path, params=params or None)
    if reply.status_code == 404:
        return {}
    if not reply.is_success:
        raise SystemExit(f"Zendesk does not show {path.split('?')[0]}: {complaint(reply)}")
    return reply.json()


def every(path: str, what: str) -> list[dict]:
    found, page = [], read(path, **{"page[size]": 100})
    while page:
        found += page.get(what) or []
        page = read(page["links"]["next"]) if (page.get("meta") or {}).get("has_more") else {}
    return found


# Past answers


def changed_since(day: date) -> Iterator[dict]:
    """Every ticket with its comments, as it stands in an export. The tickets of Zendesk's AI agents are among them, which an export leaves out."""
    path, start = "/api/v2/incremental/tickets/cursor", int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())
    page = read(path, start_time=start, support_type_scope="all", exclude_deleted="true")
    while page:
        for ticket in page["tickets"]:
            yield ticket | {"comments": every(f"{TICKETS}/{ticket['id']}/comments", "comments")}
        page = {} if page["end_of_stream"] else read(path, cursor=page["after_cursor"], support_type_scope="all", exclude_deleted="true")


def take(what: str) -> None:
    """In parts, so that a run that stops halfway has not worked for nothing. What Putright has already is kept once."""
    if Path(what).is_file():
        try:
            found = imports.read(Path(what))
        except ValueError as why:
            raise SystemExit(str(why)) from None
        print(*found.told(), sep="\n")
        rows: Iterator = ((row.get("ticket", ""), row) for row in found)
    else:
        try:
            day = date.fromisoformat(what)
        except ValueError:
            raise SystemExit(f"{what} is neither a file nor a day such as 2026-01-01.") from None
        sign_in("tickets:read")
        rows = imports.zendesk(changed_since(day))
    counts, left_out, part = Counter(), Counter(), []
    for number, row in rows:
        why = row if isinstance(row, str) else "the question or the answer is too short or too long" if not (3 <= len(row["question"]) and 3 <= len(row["answer"]) <= 20_000) else ""
        if why:
            left_out[why] += 1
            continue
        part.append(row | {"question": row["question"][:4000], "ticket": number})
        if len(part) == 100:
            counts.update(hand_over(part))
            part = []
    counts.update(hand_over(part) if part else {})
    print(f"Putright took {counts['taken']} new answers, and had {counts['known']} already.")
    for why, n in [*left_out.most_common(), *((f"Putright counts them as {kind.replace('_', ' ')}", counts[kind]) for kind in ("too_old", "without_code", "forgotten") if counts[kind])]:
        print(f"Left out: {n}. {why[0].upper()}{why[1:]}.")


def hand_over(rows: list[dict]) -> dict:
    return putright.post("/api/answers", json=rows).raise_for_status().json()


# Letters


def letters() -> list[dict]:
    """All approved corrections that hold. To look at them changes nothing."""
    return putright.get("/api/corrections", params={"look": True}).raise_for_status().json()


def mine(number: int, sent: bool = True) -> bool:
    """Ask for a letter just before sending it. If your bot has it or the page has changed since, the answer is no. sent=False gives it back."""
    return number in putright.post("/api/sent", json={"numbers": [number], "channel": CHANNEL, "sent": sent}).raise_for_status().json()["yours"]


def mark(letter: dict) -> str:
    """Stands on the ticket beside the reply, where only your own people and programs see it. By this a later run knows the letter again.
    The second at which it was approved tells it from the letter with the same number in another ledger."""
    return f"{letter['repair']}-{letter['approved']}"


def as_html(message: str) -> str:
    """The letter word for word. In plain text Zendesk drops what looks like HTML and fills in {{what stands in such braces}}, and an answer may hold both. It leaves alone what is marked as code."""
    out = []
    for n, piece in enumerate(re.split(r"```[^\n`]*\n(.*?)\n?```", message.replace("\r\n", "\n"), flags=re.S)):
        if n % 2:
            out.append(f"<pre><code>{html.escape(piece, quote=False)}</code></pre>")
            continue
        for block in filter(None, re.split(r"\n{2,}", piece.strip("\n"))):
            for quote, lines in groupby(block.split("\n"), key=lambda line: line.startswith(">")):  # what we say right below a quotation is not part of it
                words = "<br>".join(html.escape(re.sub(r"^> ?", "", line) if quote else line, quote=False) for line in lines)
                words = re.sub(r"`([^`<]+)`|(\{\{.*?\}\}|\{%.*?%\})", lambda m: f"<code>{m[1] or m[2]}</code>", words)
                out.append(f"<blockquote>{words}</blockquote>" if quote else f"<p>{words}</p>")
    return "".join(out)


def find(number: str, person: str = "") -> dict:
    """The ticket, and who asked there: by number, and by e-mail address if the letter knows its person by one, as after an export."""
    found = read(f"{TICKETS}/{number}", **({"include": "users"} if "@" in person else {}))
    if not found:
        return {}
    ticket = found["ticket"]
    address = [user["email"].lower() for user in found.get("users") or [] if user.get("id") == ticket["requester_id"] and user.get("email")]
    return ticket | {"asked_by": [str(ticket["requester_id"]), *address]}


def in_the_way(ticket: dict, letter: dict, follow_up: bool) -> str:
    """Why this letter cannot go on this ticket, or nothing."""
    if not ticket or ticket["status"] == "deleted":
        return "Zendesk has no such ticket any more"
    if letter["person"].lower() not in ticket["asked_by"]:  # the number may come from another helpdesk, or the ticket belongs to somebody else by now
        return "the ticket belongs to somebody else than the letter"
    if ticket.get("from_messaging_channel"):
        return "it was a chat, and Zendesk's documents do not say whether a reply that comes this way reaches the person there"
    if len(as_html(letter["message"]).encode()) > MOST:
        return "it is longer than Zendesk takes, and Zendesk would cut it without a word"
    if ticket["status"] == "closed":
        return "" if follow_up else "the ticket is closed, and Zendesk takes no reply on it. With --follow-up the letter opens a new one"
    if ticket.get("support_type") == "ai_agent":
        return "the ticket is in the hands of your AI agent, and Zendesk takes no reply on it until a person takes over"
    return ""


def is_there(ticket: dict, sign: str) -> bool:
    """Is this letter on the ticket, or on one that follows it up?"""
    return any((change.get("metadata") or {}).get("custom", {}).get(MARK) == sign for number in (ticket["id"], *(ticket.get("followup_ids") or ())) for change in every(f"{TICKETS}/{number}/audits", "audits"))


def post(ticket: dict, letter: dict, sign: str) -> httpx.Response:
    """Two runs at the same time cannot both reply. If anything has happened on the ticket since it was read, Zendesk answers 409 and takes nothing.
    A new ticket is opened once for each key, however often it is asked for within two hours, and after that it stands under the old one."""
    reply = {"comment": {"html_body": as_html(letter["message"]), "public": True}, "metadata": {MARK: sign}}
    if ticket["status"] != "closed":
        return zendesk.request("PUT", f"{TICKETS}/{ticket['id']}", json={"ticket": reply | {"safe_update": True, "updated_stamp": ticket["updated_at"]}})
    new = reply | {"via_followup_source_id": ticket["id"], "requester_id": ticket["requester_id"], "subject": ticket.get("subject") or "", "external_id": f"{MARK}-{sign}"}
    return zendesk.request("POST", TICKETS, json={"ticket": new}, headers={"idempotency-key": f"{MARK}-{sign}"})


def deliver(letter: dict, notes: sqlite3.Connection, follow_up: bool) -> str:
    """Nothing if the letter is on its ticket now, and else why it is not. Whatever makes us wait, the ticket is read and the letter asked for once more before it is posted."""
    number, sign, claimed, why = letter["number"], mark(letter), False, ""
    for _ in range(10):
        ticket = find(letter["ticket"], letter["person"])
        there = bool(ticket) and is_there(ticket, sign)  # also asked before the first try, in case the ledger was put back to an older day
        if not there and (stop := in_the_way(ticket, letter, follow_up)):
            why = stop
            break
        if not claimed:
            if letter["message"] not in [now["message"] for now in letters() if now["number"] == number]:
                return "it was changed or taken back on the desk just now"
            notes.execute("insert or replace into letters values (?, ?, ?, 0)", (sign, number, letter["ticket"]))  # before it is claimed, so that a run that stops here is noticed by the next one
        ours = mine(number)
        claimed = claimed or ours
        if not ours:
            why = "another channel has it, or the page has changed since"
            break
        if sign not in [mark(now) for now in letters() if now["number"] == number]:  # taken back a moment ago, and its number went to another letter. From now on it cannot be taken back any more
            why = "it was changed or taken back on the desk just now"
            break
        if not there:
            try:
                reply = post(ticket, letter, sign)
            except httpx.TransportError:
                reply = None
            if reply is None or reply.status_code >= 500:  # Zendesk may have taken it all the same
                there = is_there(find(letter["ticket"]) or ticket, sign)
                if not there:
                    return "Zendesk broke off, and the reply is not on the ticket so far. The next run looks again before it posts anything"
            elif reply.status_code == 429:
                why = "Zendesk is too busy. The next run tries again"
                pause(reply)
                continue
            elif reply.status_code == 409:
                why = "somebody else was at work on the ticket. The next run tries again"
                continue
            elif not reply.is_success:
                why = f"Zendesk does not take it: {complaint(reply)}"
                break
        notes.execute("update letters set posted=1 where sign=?", (sign,))
        return ""
    if claimed:
        mine(number, sent=False)
    notes.execute("delete from letters where sign=?", (sign,))
    return why


def open_notes(file: Path) -> sqlite3.Connection:
    """Which letters arrived, and which one is on its way. Only one run at a time can have it open. If the file is lost, Zendesk is asked about every letter once more, and nobody is written to twice."""
    notes = sqlite3.connect(file, timeout=0, isolation_level=None)
    try:
        notes.execute("pragma locking_mode=exclusive")
        notes.execute("create table if not exists letters(sign text primary key, number integer, ticket text, posted integer)")
        notes.execute("delete from letters where sign=''")  # the first write takes the lock, and it stays until the program ends, however it ends
    except sqlite3.OperationalError:
        notes.close()
        raise SystemExit("Another run is still at work. This one stops.") from None
    return notes


def settle(notes: sqlite3.Connection) -> None:
    """Letters that were claimed when a run stopped. Zendesk knows which of them arrived. The others are given back, and go out like any other.
    One that this computer has no note of may be in the hands of another computer right now, or the file with the notes was lost. It is noted, and given back by the next run if it has not arrived by then."""
    now, waiting = letters(), notes.execute("select sign, number, ticket from letters where not posted").fetchall()
    known, standing = {sign for sign, in notes.execute("select sign from letters")}, {one["number"]: mark(one) for one in now}
    strange = [(mark(one), one["number"], one["ticket"]) for one in now if one["sent_by"] == CHANNEL and mark(one) not in known]
    for sign, number, ticket in [*waiting, *strange]:
        if (found := find(ticket)) and is_there(found, sign):
            notes.execute("insert or replace into letters values (?, ?, ?, 1)", (sign, number, ticket))
        elif (sign, number, ticket) in strange:
            notes.execute("insert into letters values (?, ?, ?, 0)", (sign, number, ticket))
            print(f"Not on ticket {ticket} yet: another run took the letter. If it has not arrived when you start this again, it goes out then.", flush=True)
        else:
            if standing.get(number, sign) == sign:  # else the letter was taken back before it was claimed, and the number belongs to another one by now
                mine(number, sent=False)
            notes.execute("delete from letters where sign=?", (sign,))


def show(some: list[dict], follow_up: bool) -> None:
    ready = 0
    for one in some:
        ticket = find(one["ticket"], one["person"])
        if why := in_the_way(ticket, one, follow_up):
            print(f"Not ready for ticket {one['ticket']}: {why}.\n")
        else:
            ready += 1
            print(f"{'In a new ticket after' if ticket['status'] == 'closed' else 'On'} ticket {one['ticket']}:\n\n{one['message']}\n")
    print(f"Nothing was posted. With --send {ready} of {len(some)} letters would be.")


def send(some: list[dict], notes: sqlite3.Connection, follow_up: bool) -> None:
    posted = 0
    for one in some:
        if why := deliver(one, notes, follow_up):
            print(f"Not on ticket {one['ticket']}: {why}.", flush=True)
        else:
            posted += 1
            print(f"On ticket {one['ticket']}.", flush=True)
    print(f"Posted {posted} of {len(some)} letters.")


def main(said: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Connect Zendesk to Putright. Without --take and --send it only shows which letters it would post.")
    parser.add_argument("--take", metavar="DAY or FILE", help="hand the past answers of all tickets that changed since this day to Putright, or those in a JSON export")
    parser.add_argument("--send", action="store_true", help="post the approved letters")
    parser.add_argument("--follow-up", action="store_true", help="open a new ticket for a letter about a closed one")
    chosen = parser.parse_args(said)
    try:
        if chosen.take:
            return take(chosen.take)
        sign_in("tickets:read tickets:write" if chosen.send else "tickets:read")
        if chosen.send:
            with closing(open_notes(NOTES)) as notes:
                settle(notes)
                return send(of_zendesk(), notes, chosen.follow_up)
        return show(of_zendesk(), chosen.follow_up)
    except httpx.HTTPStatusError as no:
        raise SystemExit(f"Putright answers {no.response.status_code}: {no.response.text[:300]}") from None
    except httpx.TransportError as gone:
        raise SystemExit(f"{gone.request.url.host} cannot be reached ({type(gone).__name__}). Start this again later, and it goes on from here.") from None


def of_zendesk() -> list[dict]:
    """The letters that wait for this channel. One without the number of a ticket belongs to your bot, or to the file on the desk."""
    waiting = [one for one in letters() if one["send"]]
    some = [one for one in waiting if re.fullmatch(r"[0-9]+", one["ticket"])]
    if len(some) < len(waiting):
        print(f"Left alone, because they name no ticket: {len(waiting) - len(some)}.")
    return some


if __name__ == "__main__":
    main()
