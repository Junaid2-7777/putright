"""Stay inside the model provider's limits. One pacer is shared by everything in the program."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque

import httpx

log = logging.getLogger("putright")


class Pacer:
    """At most so many requests and tokens in any minute. After a 429, everybody waits, and the same request is sent again.

    Measured on 23 December 2026 with Adaption: 25 requests per clock minute, and a block at 219,000 to 226,000 tokens a minute when
    the reserved reply (max_tokens) is counted in full, used or not. So the pacer counts what is reserved.
    """

    def __init__(self, per_minute: int = 23, tokens_per_minute: int = 200_000, max_waits: int = 5):
        self.per_minute, self.budget, self.max_waits = per_minute, tokens_per_minute, max_waits
        self.sent: deque[float] = deque()
        self.used: deque[tuple[float, int]] = deque()
        self.blocked_until = 0.0

    def delay(self, now: float, size: int = 0) -> float:
        while self.sent and now - self.sent[0] >= 60:
            self.sent.popleft()
        full = self.sent[0] + 60 - now if len(self.sent) >= self.per_minute else 0.0
        while self.used and now - self.used[0][0] >= 60:
            self.used.popleft()
        spend, over = sum(n for _, n in self.used) + size, 0.0
        for at, tokens in self.used:  # wait until enough old tokens are more than a minute old
            if spend <= self.budget:
                break
            spend, over = spend - tokens, at + 60 - now
        return max(full, over, self.blocked_until - now, 0.0)

    async def turn(self, size: int = 0) -> None:
        """Wait for room, then reserve it."""
        while (wait := self.delay(time.monotonic(), size)) > 0:
            await asyncio.sleep(min(wait + 0.05, 3))
        now = time.monotonic()
        self.sent.append(now)
        self.used.append((now, size))

    def tokens(self) -> int:
        """Tokens used in the last minute."""
        now = time.monotonic()
        while self.used and now - self.used[0][0] >= 60:
            self.used.popleft()
        return sum(n for _, n in self.used)

    def read(self, headers: httpx.Headers) -> None:
        """Follow the provider's own counter when it sends one. Its window ends at a clock time, not a minute after we began."""
        left, reset = headers.get("x-ratelimit-remaining"), headers.get("x-ratelimit-reset")
        log.debug("remaining %s reset %s now %.0f status tokens %d requests %d", left, reset, time.time(), self.tokens(), len(self.sent))
        if left is not None and reset and left.isdigit() and reset.isdigit() and int(left) <= 1:
            self.block(min(max(int(reset) - time.time(), 0.0), 90.0) + 0.5)

    def block(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)

    @property
    def waiting(self) -> int:
        return round(max(self.blocked_until - time.monotonic(), 0))


PACER = Pacer()


def reserved(body: bytes) -> int:
    found = re.search(rb'"max_(?:completion_)?tokens"\s*:\s*(\d+)', body)
    return int(found.group(1)) if found else 4000


class PacedClient(httpx.AsyncClient):
    async def send(self, request: httpx.Request, **options) -> httpx.Response:
        for attempt in range(PACER.max_waits + 1):
            await PACER.turn(len(request.content) // 5 + reserved(request.content))
            response = await super().send(request, **options)
            PACER.read(response.headers)
            if response.status_code != 429 or attempt == PACER.max_waits:
                return response
            text = (await response.aread()).decode("utf-8", "replace")
            asked = re.search(r"after (\d+) sec", text)
            log.warning("provider limit reached after %d requests and %d tokens in the last minute; waiting (%s)", len(PACER.sent), PACER.tokens(), text[:160])
            PACER.block(min(float(asked.group(1)) if asked else 30.0, 90.0) + 1)
        return response
