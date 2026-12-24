"""The two calls of a bot that already exists: it reports each answer it gives, and collects what an operator approved."""
from __future__ import annotations

from datetime import date as day_type
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .engine import hand_over
from .shared import Shared, Text
from .store import today
from .work import read_new_ones


class Given(BaseModel):
    question: Text = Field(min_length=3, max_length=4000)
    answer: Text = Field(min_length=3, max_length=20_000)
    person: Text = Field(min_length=1, max_length=200)  # what the bot knows this person by
    date: day_type | None = None  # today, if left out
    open: bool = True


def routes(here: Shared) -> APIRouter:
    api, store = APIRouter(), here.store

    @api.post("/api/answers", dependencies=[Depends(here.bot), Depends(here.live_run)])
    async def take_over(given: list[Given]) -> dict:
        """For a bot that already exists: it reports each answer it gives, and Putright watches over it from then on."""
        if not 0 < len(given) <= 200:
            raise HTTPException(400, "Send between 1 and 200 answers at a time.")
        if any(g.date and g.date > today() + timedelta(days=1) for g in given):  # a day of room for clocks elsewhere
            raise HTTPException(400, "An answer is dated in the future.")
        rows = [{"question": g.question, "answer": g.answer, "person": g.person, "date": (g.date or today()).isoformat(), "open": g.open} for g in given]
        took = hand_over(store, rows, here.releases, here.roots)
        read_new_ones(here)
        return took

    @api.get("/api/corrections", dependencies=[Depends(here.bot)])
    def corrections(after: int = Query(0, le=2**53), confirmed: bool = False) -> list[dict]:
        """Approved changes that still hold, oldest first. Ask again with the last number seen. Those with send go to the person. All of them say what the bot should answer from now on.
        confirmed: also those answers that were tested and stay as they are."""
        return store.hand_out(after, confirmed, here.newest_says_so)

    return api
