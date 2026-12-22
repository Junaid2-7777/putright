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
    """At most `per_minute` requests in any minute. After a 429, everybody waits, and the same request is sent again."""

    def __init__(self, per_minute: int = 20, max_waits: int = 4):
        self.per_minute, self.max_waits = per_minute, max_waits
        self.sent: deque[float] = deque()
        self.blocked_until = 0.0

    def delay(self, now: float) -> float:
        while self.sent and now - self.sent[0] >= 60:
            self.sent.popleft()
        full = self.sent[0] + 60 - now if len(self.sent) >= self.per_minute else 0.0
        return max(full, self.blocked_until - now, 0.0)

    async def turn(self) -> None:
        while (wait := self.delay(time.monotonic())) > 0:
            await asyncio.sleep(min(wait + 0.05, 5))
        self.sent.append(time.monotonic())

    def block(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)

    @property
    def waiting(self) -> int:
        return round(max(self.blocked_until - time.monotonic(), 0))


PACER = Pacer()


class PacedClient(httpx.AsyncClient):
    async def send(self, request: httpx.Request, **options) -> httpx.Response:
        for attempt in range(PACER.max_waits + 1):
            await PACER.turn()
            response = await super().send(request, **options)
            if response.status_code != 429 or attempt == PACER.max_waits:
                return response
            text = (await response.aread()).decode("utf-8", "replace")
            asked = re.search(r"after (\d+) sec", text)
            log.warning("provider limit reached after %d requests in the last minute; waiting", len(PACER.sent))
            PACER.block(min(float(asked.group(1)) if asked else 30.0, 90.0) + 1)
        return response
