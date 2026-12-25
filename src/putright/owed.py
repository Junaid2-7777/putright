"""Somebody was told not to rely on an answer, and the letter had no better one. So this desk owes them one. It stays open until a person writes it, until a correction for a later version of the pages brings it, or until somebody marks it as done."""
from __future__ import annotations

import json

from .decide import TELL
from .store import Store, how_many, now
from .twins import grouped

DONE = "owed_done"  # in the proof of the repair that took the answer back: when a person marked it as done
LAST = "r.id=(select max(l.id) from repairs l where l.answer=r.answer and l.approval='approved')"  # a later approval gave them an answer
OWED = f"r.status='taken back' and r.approval='approved' and {LAST} and json_extract(r.proof, '$.{DONE}') is null"


def still_owed(store: Store) -> list[list[dict]]:
    """The answers that were taken back and have no better one yet, each with its twins, oldest first. Only if at least one person was told: nobody waits for what they never heard about.
    waits: a better answer lies on the desk already and waits for a decision."""
    rows = store.rows(f"""select r.id, r.answer, r.action, r.after_release, coalesce(r.same_as, r.id) as first, a.person, a.source, a.question, a.answered, (select substr(d.sent, 1, 10) from deliveries d where d.repair=r.id and d.send) as told,
      exists (select 1 from repairs w where w.answer=r.answer and w.id>r.id and w.approval='waiting' and w.status='repaired') as waits
      from repairs r join answers a on a.id=r.answer where a.source!='history' and {OWED} order by a.answered, r.id""")  # fmt: skip
    return [same for same in grouped(rows, lambda r: (r["first"], r["after_release"])) if any(r["action"] == TELL for r in same)]


def is_owed(store: Store, answer: str) -> bool:
    """Was this very person told that there is no better answer?"""
    return bool(store.one(f"select 1 from repairs r join answers a on a.id=r.answer where r.answer=? and r.action='{TELL}' and a.source!='history' and {OWED}", answer))


def mark(store: Store, same: list[dict], done: bool, by: str = "") -> None:
    """A person says that nothing more is to do about it, or takes that back. same: a repair and its twins."""
    for r in same:
        proof = {k: v for k, v in json.loads(r["proof"]).items() if k != DONE} | ({DONE: now()} if done else {})
        store.write("update repairs set proof=? where id=?", json.dumps(proof), r["id"])
    many = f" It is about {how_many(len(same), 'answer')} with the same words." if len(same) > 1 else ""
    store.event("owed", ("A person marked it as done: the customer whose answer was taken back needs nothing more from here." if done else "A person opened it again: the customer whose answer was taken back still needs a better one.") + many, same[0]["answer"], by)
