"""A person at the desk decides otherwise than the contact rules: "Tell them anyway", or "Correct it without a letter". That is possible until the approval, and it can be undone.

The choice stands in the proof of the repair, so it lives through everything that asks the rules again: a conversation that closes, another try of the agent, a program that starts anew.
What nobody can turn round: if nothing changed there is nothing to write, whoever said that they stay on the old release gets no letter about the new one,
whoever asked the same more than once gets one letter for all of it, and nobody from a public history is written to.
And a visitor of our own page always reads the correction: it stands below the answer, writes to nobody, and without it they would go on reading what is wrong."""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

from .decide import QUIET, STILL_RIGHT, TELL, Decision
from .facts import in_words
from .store import STAYS, Store, how_many

NEEDS = "On {} I gave you an answer that needs correcting."  # above words that were written for the bot and not for the person
ON_THEIR_PAGE = "This answer stands on the visitor's own page, and the correction is shown below it. Without it they would go on reading the old answer."


def without(proof: dict, message: str) -> tuple[dict, str]:
    """The repair as it was before the choice."""
    chosen = proof.get("chosen") or {}
    proof = {k: v for k, v in proof.items() if k != "chosen"} | ({"same_for_them": chosen["same_for_them"]} if "same_for_them" in chosen else {})
    return proof, chosen.get("message", message)


def with_choice(proof: dict, message: str, action: str, answered: str) -> tuple[dict, str]:
    """The same repair with the choice in it. If a model had said that the change does not matter to this person, there was no letter yet: the text was only for the bot."""
    chosen = {"action": action}
    if action == TELL and proof.get("same_for_them", STILL_RIGHT) != STILL_RIGHT:
        chosen |= {"same_for_them": proof["same_for_them"], "message": message}
        proof = {k: v for k, v in proof.items() if k != "same_for_them"}
        message = proof.get("letter") or f"{NEEDS.format(in_words(date.fromisoformat(answered[:10])))}\n\n{message}"
    return proof | {"chosen": chosen}, message


def possible(repair: dict) -> set[str]:
    """What a person may still choose for this one: "tell", "quiet", or neither. repair: a row of the desk."""
    if repair["approval"] != "waiting" or repair["status"] not in ("repaired", "taken back") or repair["source"] == "history" or repair["blocked"]:
        return set()
    if repair["action"] == TELL:
        return {"quiet"} if repair["source"] != "live" or repair["chosen"] else set()
    from .engine import ONE_LETTER  # it needs this file

    nothing_to_tell = repair["still_true"] or repair["same_for_them"] == STILL_RIGHT or repair["stays_on_old"] or repair["action_reason"] in (ONE_LETTER, STAYS)
    return {"tell"} if repair["action"] == QUIET and not nothing_to_tell else set()


def choose(store: Store, repair: int, action: str, rules: Callable[[dict, dict], Decision]) -> list[str]:
    """One choice about a repair and its twins. Whoever the rules treat like that anyway needs none. action: empty to go back to the rules. rules: what they say about a repair with this proof.
    Returns the answers for which something is different now: none if somebody decided about the card in this very moment."""
    changed = []
    with store.lock:  # they are read here, because an approval may have come between the click and this line
        for r in store.twins(repair):
            if r["approval"] != "waiting":
                break
            proof, message = without(json.loads(r["proof"]), r["message"])
            rule = rules(r, proof)
            if action and not rule.final and rule.action in (TELL, QUIET) and rule.action != action and not (action == QUIET and r["source"] == "live"):
                proof, message = with_choice(proof, message, action, r["answered"])
            choice = rules(r, proof)
            if (choice.action, message, proof) != (r["action"], r["message"], json.loads(r["proof"])):
                store.write("update repairs set proof=?, message=?, action=?, action_reason=? where id=? and approval='waiting'", json.dumps(proof), message, choice.action, choice.reason, r["id"])
                changed.append(r["answer"])
    return changed


def logged(reason: str, action: str, answers: int) -> str:
    """The line in the log. reason: what one of the cards says now."""
    said = reason.replace("A person at this desk", "A person", 1) if action else "A person went back to what the contact rules say about who hears of this."
    return said + (f" It holds for {how_many(answers, 'answer')} with the same words." if answers > 1 else "")
