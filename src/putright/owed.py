"""Somebody was told not to rely on an answer, and the letter had no better one. So this desk owes them one. It stays open until a person writes it, until a correction for a later version of the pages brings it, or until somebody marks it as done."""
from __future__ import annotations

import json

from .decide import TELL
from .store import Store, how_many, now, replaces
from .twins import grouped

DONE = "owed_done"  # in the proof of the repair that took the answer back: when a person marked it as done
A_PERSON_WRITES = {"by_person": True}  # the proof of an answer that a person gives themselves, as far as it matters here
# When the letter reached them, as far as we know: it was taken along and not given back, or it stands on their own page
REACHED = "select case when a.source='file' then d.collected else d.sent end from deliveries d where d.repair=r.id and d.send and (a.source!='file' or d.collected>'') and not d.unsent"
OWED = f"""select r.id, r.answer, r.action, r.after_release, r.proof, coalesce(r.same_as, r.id) as first, a.person, a.source, a.question, a.answered, coalesce(substr(({REACHED}), 1, 10), '') as told
  from repairs r join answers a on a.id=r.answer where r.status='taken back' and r.approval='approved' and a.source!='history' and json_extract(r.proof, '$.{DONE}') is null"""


def _open(store: Store, answer: str = "") -> list[dict]:
    """The approvals that took an answer back and that nothing has made good since, one row for each person. answer: only this one."""
    rows, later = store.rows(f"{OWED} and (r.answer=? or ?='') order by a.answered, r.id", answer, answer), {}
    for r in store.rows(f"select id, answer, approval, status, action, proof from repairs where approval in ('approved', 'waiting') and answer in ({', '.join('?' * len(rows))}) order by id", *(r["answer"] for r in rows)) if rows else []:
        later.setdefault(r["answer"], []).append(r)
    found = []
    for r in rows:
        taken, since = json.loads(r["proof"]), [x for x in later[r["answer"]] if x["id"] > r["id"]]
        gives = [x for x in since if replaces(json.loads(x["proof"]), taken)]
        if not any(x["approval"] == "approved" and (x["status"] == "repaired" or x["action"] == TELL) for x in gives):  # a second letter without an answer takes the place of the first
            found.append(r | {"proof": taken, "waits": any(x["approval"] == "waiting" and x["status"] == "repaired" for x in gives), "last": all(x["approval"] == "waiting" for x in since)})
    return found


def still_owed(store: Store) -> list[list[dict]]:
    """The answers that were taken back and have no better one yet, each with its twins, oldest first. Only if at least one person is told: nobody waits for what they never heard about.
    told: the day on which the letter reached them, or nothing if no bot and no file has taken it along yet. waits: a better answer lies on the desk already and waits for a decision.
    last: nothing about this answer was approved since. Else another part of it was put right, and the agent, which goes by the last letter, does not look for this one."""
    return [same for same in grouped(_open(store), lambda r: (r["first"], r["after_release"])) if any(r["action"] == TELL for r in same)]


def is_owed(store: Store, answer: str, proof: dict | None = None) -> bool:
    """Has this very person read that there is no better answer, and does a repair with this proof bring one? A correction of another part of a long answer does not. proof: left out if a person writes the answer."""
    return any(r["told"] and r["action"] == TELL and replaces(proof or A_PERSON_WRITES, r["proof"]) for r in _open(store, answer))


def part_of(store: Store, answer: str) -> str:
    """Which words of a longer answer the last approval took back, or nothing if it was the whole answer."""
    last = store.one("select proof from repairs where answer=? and approval='approved' order by id desc", answer)
    return json.loads(last["proof"]).get("part", "") if last else ""


def taken_back(store: Store, answer: str) -> list[str]:
    """The passages of a longer answer that were taken back already. The customer knows of them, so the letter about another part leaves them out."""
    rows = store.rows("select proof from repairs where answer=? and approval='approved' and status='taken back'", answer)
    return [part for r in rows if (part := json.loads(r["proof"]).get("part"))]


def mark(store: Store, same: list[dict], done: bool, by: str = "") -> None:
    """A person says that nothing more is to do about it, or takes that back. same: a repair and its twins."""
    for r in same:
        proof = {k: v for k, v in json.loads(r["proof"]).items() if k != DONE} | ({DONE: now()} if done else {})
        store.write("update repairs set proof=? where id=?", json.dumps(proof), r["id"])
    many = f" It is about {how_many(len(same), 'answer')} with the same words." if len(same) > 1 else ""
    store.event("owed", ("A person marked it as done: the customer whose answer was taken back needs nothing more from here." if done else "A person opened it again: the customer whose answer was taken back still needs a better one.") + many, same[0]["answer"], by)
