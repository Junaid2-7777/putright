"""Stay inside the model provider's limits. One pacer is shared by every program that runs from this folder.
A copy of Putright in another folder counts for itself, even with the same key, unless PUTRIGHT_PACE names one file for both."""
from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import sqlite3
import time
from contextvars import ContextVar
from pathlib import Path

import httpx
from opentelemetry import trace

from .settings import ROOT, at_openai

log = logging.getLogger("putright")
URGENT: ContextVar[bool] = ContextVar("urgent", default=False)  # True while a person is waiting for the result


class Pacer:
    """At most so many requests and tokens in any minute. After a 429, everybody waits, and the same request is sent again.

    Measured on 23 December 2026 with Adaption: 25 requests per clock minute, and a block at 219,000 to 226,000 tokens a minute when
    the reserved reply (max_tokens) is counted in full, used or not. So the pacer counts what is reserved.
    Work nobody is waiting for leaves a fifth of both limits free, so a visitor's question can start at once.
    """

    def __init__(self, per_minute: int = 23, tokens_per_minute: int = 200_000, max_waits: int = 5, shared: Path | None = None, kept_back: float = 0.2):
        self.per_minute, self.budget, self.max_waits, self.kept_back = per_minute, tokens_per_minute, max_waits, kept_back
        self.held: dict[object, float] = {}  # requests of this program that wait because the provider asked for a pause, and when it ends
        if shared:
            shared.parent.mkdir(parents=True, exist_ok=True)
        self.base = sqlite3.connect(shared or ":memory:", timeout=20, isolation_level=None, check_same_thread=False)
        self.base.execute("create table if not exists sent(at real, tokens integer)")
        self.base.execute("create table if not exists blocked(id integer primary key check(id=1), until real)")
        self.base.execute("insert or ignore into blocked values(1, 0)")

    def delay(self, now: float, size: int = 0, urgent: bool = True) -> float:
        """Seconds until a request of this size may go out."""
        sent = self.base.execute("select at, tokens from sent where at > ? and at <= ? order by at", (now - 60, now)).fetchall()
        share = 1.0 if urgent else 1 - self.kept_back
        most, budget = max(int(self.per_minute * share), 1), self.budget * share
        full = sent[len(sent) - most][0] + 60 - now if len(sent) >= most else 0.0
        spend, over = sum(n for _, n in sent) + size, 0.0
        for at, tokens in sent:  # wait until enough old tokens are more than a minute old
            if spend <= budget:
                break
            spend, over = spend - tokens, at + 60 - now
        return max(full, over, min(self.base.execute("select until from blocked").fetchone()[0] - now, 91.0), 0.0)

    async def turn(self, size: int = 0) -> None:
        """Wait for room, then reserve it. The lock keeps two programs from taking the same room."""
        me = object()
        try:
            while True:
                now = time.time()
                self.base.execute("begin immediate")
                try:
                    wait, until = self.delay(now, size, URGENT.get()), self.base.execute("select until from blocked").fetchone()[0]
                    if wait <= 0:
                        self.base.execute("delete from sent where at < ?", (now - 120,))
                        self.base.execute("insert into sent values(?, ?)", (now, size))
                finally:
                    self.base.execute("commit")
                if wait <= 0:
                    return
                self.held[me] = until
                await asyncio.sleep(min(wait + 0.05, 3))
        finally:
            self.held.pop(me, None)

    def pause(self) -> int:
        """In how many seconds the work goes on, if a request of this program waits now because the provider asked for a pause. Else 0.
        The short waits between requests, which this pacer decides on itself, do not count."""
        return max(math.ceil(max(tuple(self.held.values()), default=0) - time.time()), 0)

    def spent(self) -> tuple[int, int]:
        """Requests and tokens in the last minute."""
        return self.base.execute("select count(*), coalesce(sum(tokens), 0) from sent where at > ?", (time.time() - 60,)).fetchone()

    def read(self, headers: httpx.Headers) -> None:
        """Follow the provider's own counter when it sends one. Its window ends at a clock time, not a minute after we began."""
        left, reset = headers.get("x-ratelimit-remaining"), headers.get("x-ratelimit-reset")
        log.debug("remaining %s reset %s now %.0f requests %d tokens %d", left, reset, time.time(), *self.spent())
        if left is not None and reset and left.isdigit() and reset.isdigit() and int(left) <= 1:
            self.block(min(max(int(reset) - time.time(), 0.0), 90.0) + 0.5)

    def block(self, seconds: float) -> None:
        self.base.execute("update blocked set until = max(until, ?)", (time.time() + seconds,))


PACER = Pacer(int(os.getenv("PUTRIGHT_PER_MINUTE", "23")), int(os.getenv("PUTRIGHT_TOKENS_PER_MINUTE", "200000")), shared=Path(os.getenv("PUTRIGHT_PACE") or ROOT / ".cache" / "pace.db"))


def pause() -> int:
    return PACER.pause()


# The most seconds for one request, with all pieces of its reply together. httpx counts the wait for each piece anew, so a provider that sends an empty line now and then would hold it for ever.
# The longest of 166 replies in the recording of 23 December 2026 took 59 seconds, and a silence of 120 seconds ends a request in any case: see settings.py
WHOLE = 150.0

FIRST_TRY = 6500  # nine in ten replies fit in this, and the provider counts what is reserved, not what is used
ROOM = re.compile(rb'("max_(?:completion_|output_)?tokens"\s*:\s*)(\d+)')
CUT_OFF = re.compile(rb'"finish_reason"\s*:\s*"length"|"reason"\s*:\s*"max_output_tokens"')  # in a chat completion, and in a response of OpenAI


def reserved(body: bytes) -> int:
    found = ROOM.search(body)
    return int(found[2]) if found else 4000


class PacedClient(httpx.AsyncClient):
    async def send(self, request: httpx.Request, **options) -> httpx.Response:
        """Ask for a short reply first. Only one that was cut off is asked for again, with all the room the caller gave it."""
        if reserved(request.content) > FIRST_TRY and not re.search(rb'"stream"\s*:\s*true', request.content):
            small = ROOM.sub(lambda m: m[1] + str(FIRST_TRY).encode(), request.content, count=1)
            headers = {k: v for k, v in request.headers.items() if k != "content-length"}
            response = await self._paced(httpx.Request(request.method, request.url, headers=headers, content=small, extensions=request.extensions), **options)
            if response.status_code != 200 or not CUT_OFF.search(await response.aread()):
                return response
        return await self._paced(request, **options)

    async def _paced(self, request: httpx.Request, **options) -> httpx.Response:
        waited = 0.0
        for attempt in range(PACER.max_waits + 1):
            asked_at = time.monotonic()
            await PACER.turn(len(request.content) // 5 + reserved(request.content))
            waited += time.monotonic() - asked_at
            if waited >= 1:  # else a trace shows a slow model where the request only stood in our own line
                trace.get_current_span().set_attribute("putright.waited_in_line_seconds", round(waited, 1))
            try:
                async with asyncio.timeout(WHOLE) as clock:
                    response = await super().send(request, **options)
            except TimeoutError:
                if not clock.expired():
                    raise
                raise httpx.ReadTimeout(f"no whole reply within {WHOLE:g} seconds", request=request) from None
            PACER.read(response.headers)
            if response.status_code != 429 or attempt == PACER.max_waits or at_openai() and b"insufficient_quota" in await response.aread():  # said of an account without credit, and no pause helps there. Others say it of a limit too
                return response
            text = (await response.aread()).decode("utf-8", "replace")
            asked = re.search(r"after (\d+) sec", text)
            log.warning("provider limit reached after %d requests and %d tokens in the last minute; waiting (%s)", *PACER.spent(), text[:160])
            PACER.block(min(float(asked.group(1)) if asked else 30.0, 90.0) + 1)
        return response
