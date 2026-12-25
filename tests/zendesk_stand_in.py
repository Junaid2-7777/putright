"""A small stand-in for Zendesk. It holds a few tickets in memory and answers as the public API documents say (read on 25 December 2026). It is no copy of Zendesk: what the documents leave open is a guess, and marked as one.

https://developer.zendesk.com/api-reference/ticketing/tickets/tickets/ and .../ticket_audits/, .../ticket_comments/, .../incremental_exports/
https://developer.zendesk.com/documentation/ticketing/managing-tickets/creating-and-updating-tickets/ (follow-ups, metadata, 409)
https://developer.zendesk.com/api-reference/ticketing/introduction/ (the key that opens a ticket only once)
https://developer.zendesk.com/documentation/authentication/oauth-migration/ (the token)
"""
from __future__ import annotations

import html
import json
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from urllib.parse import parse_qs, urlsplit

CLIENT, SECRET, AGENT = "putright-client", "test-secret", 9
STALE = {"description": "Safe Update prevented the update due to outdated ticket data. Please fetch the latest ticket data and try again.", "error": "UpdateConflict"}  # word for word
CLOSED = {"error": "RecordInvalid", "description": "Record validation errors", "details": {"status": [{"description": "Status: closed prevents ticket update"}]}}  # a guess at the words. That a closed ticket takes no update is documented


class Zendesk:
    """trouble: what happens to the next writes, one after the other: "429", "500", "break before", "break after", or a function that gets the ticket first and may return one of these.
    trouble_reading: the same for the next questions, only "503"."""

    def __init__(self):
        self.tickets: dict[int, dict] = {}
        self.audits: dict[int, list[dict]] = {}
        self.users: dict[int, dict] = {AGENT: {"id": AGENT, "email": "agent@example.com"}}
        self.trouble: list = []
        self.trouble_reading: list[str] = []
        self.asked: list[tuple[str, str]] = []
        self.keys: dict[str, tuple[dict, tuple[int, dict]]] = {}  # what was asked with a key, and the reply. After two hours a key is forgotten
        self.clock, self.page, self.lock = 0, 100, Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), type("Handler", (Handler,), {"zendesk": self}))
        self.server.daemon_threads = True
        Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def now(self) -> str:
        self.clock += 1
        return f"2026-06-02T{self.clock // 3600:02}:{self.clock // 60 % 60:02}:{self.clock % 60:02}Z"

    def ticket(self, number: int, requester: int, *said: tuple[int, str], status: str = "solved", day: str = "2026-01-06", **more) -> dict:
        """said: who wrote what. A third part False makes it a note among colleagues."""
        self.users.setdefault(requester, {"id": requester, "email": f"person-{requester}@example.com"})
        self.tickets[number] = {"id": number, "subject": "Exports", "description": said[0][1] if said else "", "requester_id": requester, "assignee_id": AGENT, "status": status, "support_type": "agent",
                                "created_at": f"{day}T09:00:00Z", "updated_at": f"{day}T09:30:00Z", "external_id": None, "followup_ids": []} | more  # fmt: skip
        self.audits[number] = []
        for n, (who, text, *public) in enumerate(said):
            self._add(number, who, text, public != [False], {}, f"{day}T09:{n:02}:00Z")
        return self.tickets[number]

    def _add(self, number: int, who: int, text: str, public: bool, custom: dict, at: str) -> None:
        self.audits[number].append({"id": 1000 * number + len(self.audits[number]), "ticket_id": number, "created_at": at, "author_id": who, "metadata": {"custom": custom, "system": {}}, "events": [{"type": "Comment", "author_id": who, "public": public, "html_body": text.encode()[:65_536].decode(errors="ignore")}]})  # "Any characters exceeding this limit are truncated. No error is reported."

    def comments(self, number: int) -> list[dict]:
        return [{"id": a["id"], "author_id": e["author_id"], "public": e["public"], "created_at": a["created_at"], "html_body": e["html_body"], "plain_body": plain(e["html_body"])} for a in self.audits[number] for e in a["events"]]

    def replies(self, number: int) -> list[str]:
        """What the customer reads that came through the API."""
        return [plain(e["html_body"]) for a in self.audits[number] if a["metadata"]["custom"] for e in a["events"] if e["public"]]

    # What the API does

    def update(self, number: int, given: dict) -> tuple[int, dict]:
        ticket = self.tickets.get(number)
        if ticket is None:
            return 404, {"error": "RecordNotFound", "description": "Not found"}
        if ticket["status"] == "closed":
            return 422, CLOSED
        if ticket["support_type"] == "ai_agent":
            return 422, {"error": "RecordInvalid", "description": "Record validation errors"}  # a guess. That it takes no public reply is documented
        if given.get("safe_update") and given.get("updated_stamp", "") < ticket["updated_at"]:
            return 409, STALE
        ticket["updated_at"] = self.now()
        self._add(number, AGENT, given["comment"]["html_body"], given["comment"]["public"], given.get("metadata", {}), ticket["updated_at"])
        return 200, {"ticket": ticket, "audit": self.audits[number][-1]}

    def create_once(self, given: dict, key: str) -> tuple[int, dict]:
        """The same request with the same key gets the first reply again, and no new ticket."""
        if key in self.keys and self.keys[key][0] != given:
            return 400, {"error": "IdempotentRequestError", "description": "Request parameters don't match the given idempotency key"}
        if key not in self.keys:
            reply = self.create(given)
            if not key:
                return reply
            self.keys[key] = given, reply
        return self.keys[key][1]

    def create(self, given: dict) -> tuple[int, dict]:
        source, number = self.tickets.get(given.get("via_followup_source_id")), max(self.tickets) + 1
        made = self.ticket(number, given["requester_id"], status="new", subject=given["subject"], external_id=given.get("external_id"), created_at=self.now())
        self._add(number, AGENT, given["comment"]["html_body"], given["comment"]["public"], given.get("metadata", {}), made["created_at"])
        if source and source["status"] == "closed":  # "The parameter only works with closed tickets. It has no effect with other tickets."
            source["followup_ids"].append(number)
        return 201, {"ticket": made, "audit": self.audits[number][-1]}


def plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br>|</p>|</blockquote>|</pre>", "\n", text))).strip()


class Handler(BaseHTTPRequestHandler):
    zendesk: Zendesk
    protocol_version = "HTTP/1.1"

    def log_message(self, *_) -> None:
        pass

    def answer(self, status: int, body: dict, **headers) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        for name, value in ({"content-type": "application/json", "content-length": str(len(data))} | {k.replace("_", "-"): v for k, v in headers.items()}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def hang_up(self) -> None:
        self.close_connection = True
        self.connection.shutdown(socket.SHUT_RDWR)

    def signed_in(self, write: bool) -> bool:
        scope = self.headers.get("authorization", "").removeprefix("Bearer token for ")
        if not self.headers.get("authorization", "").startswith("Bearer token for "):
            self.answer(401, {"error": "Couldn't authenticate you"})
        elif ("tickets:write" if write else "tickets:read") not in scope.split():
            self.answer(403, {"error": "Forbidden", "description": "You do not have access to this page. Please contact the account owner of this help desk for further help."})
        else:
            return True
        return False

    def do_GET(self) -> None:
        with self.zendesk.lock:
            here, url = self.zendesk, urlsplit(self.path)
            asked = {k: v[0] for k, v in parse_qs(url.query).items()}
            here.asked.append(("GET", url.path))
            if not self.signed_in(write=False):
                return
            if here.trouble_reading and here.trouble_reading.pop(0) == "503":
                return self.answer(503, {"error": "DatabaseError"}, retry_after="7")
            if url.path == "/api/v2/incremental/tickets/cursor":
                kinds = {"all": ("agent", "ai_agent")}.get(scope := asked.get("support_type_scope", "agent"), (scope,))
                found, begin = [t for t in here.tickets.values() if t["support_type"] in kinds], int(asked.get("cursor", 0))
                return self.answer(200, {"tickets": found[begin : begin + here.page], "after_cursor": str(begin + here.page), "end_of_stream": begin + here.page >= len(found)})
            number = int(m[1]) if (m := re.fullmatch(r"/api/v2/tickets/(\d+)(?:/(comments|audits))?", url.path)) else 0
            if number not in here.tickets:
                return self.answer(404, {"error": "RecordNotFound", "description": "Not found"})
            if not m[2]:
                return self.answer(200, {"ticket": here.tickets[number]} | ({"users": list(here.users.values())} if asked.get("include") == "users" else {}))
            whole, begin = here.comments(number) if m[2] == "comments" else here.audits[number], int(asked.get("page[after]", 0))
            end = begin + min(here.page, int(asked["page[size]"]))
            self.answer(200, {m[2]: whole[begin:end], "meta": {"has_more": end < len(whole)}, "links": {"next": f"{here.url}{url.path}?page[size]={asked['page[size]']}&page[after]={end}"}})

    def write(self) -> None:
        given = json.loads(self.rfile.read(int(self.headers["content-length"])))
        with self.zendesk.lock:
            here = self.zendesk
            here.asked.append((self.command, self.path))
            if self.path == "/oauth/tokens":
                right = (given["grant_type"], given["client_id"], given["client_secret"]) == ("client_credentials", CLIENT, SECRET)
                return self.answer(200, {"access_token": f"token for {given['scope']}", "token_type": "bearer", "scope": given["scope"], "expires_in": given["expires_in"]}) if right else self.answer(401, {"error": "invalid_client", "error_description": "Client authentication failed"})
            if not self.signed_in(write=True):
                return
            number = int(self.path.rsplit("/", 1)[1]) if self.command == "PUT" else given["ticket"].get("via_followup_source_id")
            trouble = here.trouble.pop(0) if here.trouble else ""
            if callable(trouble):
                trouble = trouble(here.tickets[number])
            if trouble == "429":
                return self.answer(429, {"error": "APIRateLimitExceeded", "description": "Number of allowed API requests per minute exceeded"}, retry_after="93")
            if trouble == "500":
                return self.answer(500, {"error": "InternalError"})
            if trouble == "break before":
                return self.hang_up()
            status, body = here.update(number, given["ticket"]) if self.command == "PUT" else here.create_once(given["ticket"], self.headers.get("idempotency-key", ""))
            self.hang_up() if trouble == "break after" else self.answer(status, body)

    do_PUT = do_POST = write
