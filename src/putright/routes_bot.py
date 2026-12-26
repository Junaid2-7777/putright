"""The calls of a bot that already exists: it reports each answer it gives, collects what an operator approved, asks for each letter before it sends it,
passes on what a customer has against a correction, and reads what became of that."""
from __future__ import annotations

from datetime import date as day_type
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, BeforeValidator, Field

from .engine import hand_over
from .keep import without_old
from .routes_visitor import OBJECTED, Typed
from .shared import Shared, Text
from .store import today
from .work import read_new_ones

Number = Annotated[Text, BeforeValidator(lambda said: "" if said is None else str(said) if type(said) is int else said)]  # most helpdesks give the number of a ticket as a number


class Given(BaseModel):
    """Kept to the letter, blanks as well, because the bot looks for the old answer among its own. Blanks alone are refused."""

    question: Text = Field(min_length=3, max_length=4000, pattern=r"\S")
    answer: Text = Field(min_length=3, max_length=20_000, pattern=r"\S")
    person: Text = Field(min_length=1, max_length=200, pattern=r"\S")  # what the bot knows this person by
    date: day_type | None = None  # today, if left out
    ticket: Number = Field("", max_length=200)  # the number of the conversation in a helpdesk. It comes back with the letter, so that the letter finds its way there
    open: bool | None = None  # is the conversation still going on? Left out, nobody knows, and only the age of the answer decides who is told


class Complaint(BaseModel):
    number: int = Field(ge=1, le=2**53)
    note: Typed = Field(min_length=3, max_length=1000)


class Sent(BaseModel):
    numbers: list[Annotated[int, Field(ge=1, le=2**53)]] = Field(min_length=1, max_length=1000)
    channel: Text = Field(min_length=1, max_length=40, pattern=r"\S")  # what sends them, such as "chat" or "helpdesk"
    sent: bool = True


def routes(here: Shared) -> APIRouter:
    api, store = APIRouter(), here.store

    def day(given: Given) -> str:
        """Today, if the bot gives no day. If all it says is that a conversation is over, the last answer with these words is meant, however long ago that was."""
        if given.date is None and given.open is False:
            last = store.one("select answered from answers where source='file' and person=? and question=? and coalesce(original_body, body)=? order by answered desc", given.person, given.question, given.answer)
            if last:
                return last["answered"]
        return (given.date or today()).isoformat()

    @api.post("/api/answers", dependencies=[Depends(here.bot), Depends(here.live_run)])
    async def take_over(given: list[Given]) -> dict:
        """For a bot that already exists: it reports each answer it gives, and Putright watches over it from then on. The same answer reported again is kept once, and what it says about open is taken over.
        With a ticket, the letter about it says to which conversation it belongs."""
        if not 0 < len(given) <= 200:
            raise HTTPException(400, "Send between 1 and 200 answers at a time.")
        if any(g.date and g.date > today() + timedelta(days=1) for g in given):  # a day of room for clocks elsewhere
            raise HTTPException(400, "An answer is dated in the future.")
        rows = [{"question": g.question, "answer": g.answer, "person": g.person, "date": day(g), "open": g.open, "ticket": g.ticket.strip()} for g in given]
        took = hand_over(store, new := without_old(here, rows), here.releases, here.roots, here.who_hears_now)
        read_new_ones(here)
        return took | ({"too_old": len(rows) - len(new)} if len(new) < len(rows) else {})  # see PUTRIGHT_KEEP_DAYS

    @api.get("/api/corrections", dependencies=[Depends(here.bot)])
    def corrections(after: int = Query(0, le=2**53), confirmed: bool = False, look: bool = False) -> list[dict]:
        """Approved changes that still hold, oldest first. Ask again with the last number seen. Those with send go to the person. All of them say what the bot should answer from now on.
        confirmed: also those answers that were tested and stay as they are. look: only to see them. Nothing counts as collected, so every decision can still be undone.
        Then the number may go to another letter. So whoever claims one after a look compares repair and approved once more before sending it."""
        return store.hand_out(after, confirmed, here.newest_says_so, look)

    @api.post("/api/sent", dependencies=[Depends(here.bot_or_desk), Depends(here.live_run)])
    def take_letters(body: Sent) -> dict:
        """Ask for letters just before sending them. "yours" are the numbers this channel may send. "others" went to somebody already, through another channel.
        "outdated" must not be sent: the page has changed since they were collected, or another correction has replaced them.
        From then on /api/corrections and the file for the helpdesk say send: false for them, and sent_by says who has them. sent: false gives a letter back that could not be sent."""
        yours, others, outdated = store.claim(body.numbers, body.channel.strip(), body.sent, here.newest_says_so)
        return {"yours": yours, "others": others, "outdated": outdated}

    @api.post("/api/objections", dependencies=[Depends(here.bot), Depends(here.live_run)])
    def object_to(body: Complaint) -> dict:
        """Somebody told the bot that a correction is not right. number is the one from /api/corrections. It waits on the desk, and nothing changes until a person decides."""
        if not (taken := store.one("select * from deliveries where id=? and collected is not null", body.number)):
            raise HTTPException(404, "No correction with this number was collected.")
        if not (key := store.object_to(taken, body.note, OBJECTED)):
            raise HTTPException(409, "An objection to this correction is on the desk already.")
        return {"id": key}

    @api.get("/api/objections", dependencies=[Depends(here.bot)])
    def objections() -> list[dict]:
        """What became of them. state: open, replied (reply holds what a person wrote for this customer), closed (the correction stays), or corrected (the new answer comes with /api/corrections)."""
        return store.rows("select q.id, d.id as number, q.person, q.question, q.reason as note, q.asked, q.state, coalesce(q.reply, '') as reply, q.replied from questions q join deliveries d on d.repair=q.repair join answers a on a.id=q.answer where q.kind='objection' and a.source='file' order by q.rowid")

    return api
