"""PUTRIGHT_WEBHOOK: an address that is told when somebody should look at the desk. It gets three numbers and nothing else: no name, no question and no answer."""
from __future__ import annotations

import asyncio
import os

import httpx

from .shared import Shared
from .work import new_ones

EVERY = 30  # seconds between two looks at the desk


def address() -> str:
    found = os.getenv("PUTRIGHT_WEBHOOK", "").strip()
    if found and not found.startswith(("https://", "http://")):
        raise SystemExit("PUTRIGHT_WEBHOOK has to be an address that begins with https:// or http://.")
    return found


def waiting(here: Shared) -> dict[str, int]:
    """decisions: cards on the desk that a person can decide on, and answers whose repair stopped, until somebody lets it go on. questions: customers who wait for a person. unreadable_pages: the last look at the live pages could not read them."""
    cards, _ = here.one_of_each(here.repairs_shown())
    return {"decisions": sum(r["approval"] == "waiting" and not r["blocked"] for r in cards) + len(here.read_together()) + len(here.broken_together()), "questions": len(here.open_questions(guest=True)), "unreadable_pages": here.unreadable_pages}


async def tell(here: Shared, to: str, told: dict[str, int]) -> dict[str, int]:
    """Post the numbers if one of them grew since the last time, and return what the other side knows now. Nothing is posted in the middle of the work, else it would ring for every card."""
    if here.work["running"] or here.work["looking"] or new_ones(here):
        return told
    now = await asyncio.to_thread(waiting, here)
    if not any(now[name] > told.get(name, 0) for name in now):
        return {name: min(count, told.get(name, 0)) for name, count in now.items()}  # decided meanwhile. The next one counts as new again
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            (await client.post(to, json=now)).raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as why:  # the address may hold a secret, and httpx writes it into its messages
        if not told.get("failed"):
            here.store.event("error", f"PUTRIGHT_WEBHOOK could not be told that the desk waits ({type(why).__name__}). It is tried again every {EVERY} seconds.")
        return told | {"failed": 1}
    return now


async def keep_telling(here: Shared, to: str) -> None:
    told: dict[str, int] = {}
    while True:
        told = await tell(here, to, told)
        await asyncio.sleep(EVERY)
