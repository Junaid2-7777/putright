"""Who hears about a broken answer. The rules in this file hold no model, and every decision can be explained in one sentence.
One thing they are given may come from a model: same_for_them, if the page gives no other number or day for the same thing (facts.nothing_changes)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

TELL, QUIET, PERSON, NOTHING = "tell", "correct quietly", "needs a person", "nothing"
MONEY, LOWER = "money", "lowered"  # what a correction may cost the person, see fact_gate.weighs
STILL_RIGHT = "What this person read last stands on the page again, so there is nothing to tell them."
STILL_HOLDS = "All that was checked in the old answer still stands on the pages, and the new answer says nothing new about it, so there is nothing to tell this person."


@dataclass(frozen=True)
class Days:
    """How many days after an answer somebody still hears about it, if nobody says that the conversation is open. service.json may set both."""
    usual: int = 30
    costly: int = 180  # for a change of a price, and for a figure that went down

    def of(self, weighs: str) -> int:
        return max(self.usual, self.costly) if weighs else self.usual


USUAL = Days()  # for a service that says nothing about it


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    final: bool = False  # nobody at the desk can turn it round: there is nothing to tell, or the person said so


def decide(
    *, status: str, repaired: bool, answered: date, today: date, thread_open: bool | None, told_before: bool = False,
    stays_on_old: bool = False, days: Days = USUAL, weighs: str = "", still_true: bool = False, same_for_them: str = "", taken_back: bool = False, only_a_past_day: bool = False, owed: bool = False,
    broke: str = "the answer from {ago} fails on this release",
) -> Decision:  # fmt: skip
    """status is the check result on the new release: fine, broken or unknown. thread_open: None if nobody said whether the conversation is still open, and then only the age counts. weighs: MONEY, LOWER or nothing. owed: an earlier letter took this answer back and had no better one. broke: what happened to the answer, in words that are true of it."""
    if status == "fine":
        return Decision(NOTHING, "The answer still works on the new release.")
    if status == "unknown":
        return Decision(PERSON, "The answer could not be checked, so nobody is told anything until a person looks.")
    if told_before:
        return Decision(NOTHING, "This person was already told about this release.")
    age = max(0, (today - answered).days)
    ago = "today" if age == 0 else "1 day ago" if age == 1 else f"{age} days ago" if age < 730 else f"{age // 365} years ago"
    within = days.of(weighs)
    live = thread_open or age <= within
    if not repaired and not taken_back:
        return Decision(PERSON, "The answer is broken, and no repair passed the checks." if live else f"Broken, and no repair passed the checks. The answer is old{' and closed' if thread_open is False else ''}, so this can wait.")
    if still_true:
        return Decision(QUIET, "The pages still say what was checked in the answer on record, so nobody is messaged.", final=True)
    if same_for_them == STILL_RIGHT:  # code saw that, and no model was asked
        return Decision(QUIET, STILL_RIGHT, final=True)
    if same_for_them == STILL_HOLDS:  # nor here, and a person may still see it otherwise
        return Decision(QUIET, STILL_HOLDS, final=stays_on_old)
    if same_for_them:
        return Decision(QUIET, f"A second model compared the old answer with the new one, and says that the change does not matter to this person: {same_for_them}", final=stays_on_old)
    if taken_back and only_a_past_day:
        return Decision(QUIET, "The answer only said when something started or ended, and that day has passed. It is taken back, and nobody is messaged.", final=stays_on_old)
    if stays_on_old:
        return Decision(QUIET, "This person said they stay on the old release.", final=True)
    if owed and repaired:  # however long ago they asked
        return Decision(TELL, "The last letter about this said that we have no better answer. Now there is one, so this person hears it.")
    if thread_open:
        return Decision(TELL, f"The conversation is still open, and {broke.format(ago=ago)}.")
    if days.usual < age <= within:
        return Decision(TELL, f"Answered {ago}, and {'the correction is about money' if weighs == MONEY else 'a figure in it is lower now'}. People hear about that for {within} days.")
    if age <= within:
        return Decision(TELL, f"Answered {ago}, so the person may still be using it.")
    closed = " and closed" if thread_open is False else ", and nobody said whether the conversation is still open"
    after = f"After {'1 day' if within == 1 else f'{within} days'} nobody is told{', not even about money' if weighs == MONEY else ', not even about a lower figure' if weighs else ''}."
    return Decision(QUIET, f"Answered {ago}{closed}. {after} The stored answer is {'taken back' if taken_back else 'corrected'}, and nobody is messaged.")


def turned(rule: Decision, action: str) -> Decision:
    """A person at the desk chose otherwise than the rules, and the reason says both."""
    said = re.sub(r" (?:The stored answer|It) is (?:corrected|taken back), and nobody is messaged\.$", "", rule.reason)
    return Decision(action, f"A person at this desk chose to tell them. By the rules they would get no letter: {said}" if action == TELL else f"A person at this desk chose to write no letter. By the rules they would get one: {said}")
