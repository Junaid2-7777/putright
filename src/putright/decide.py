"""Who hears about a broken answer. The rules in this file hold no model, and every decision can be explained in one sentence.
One thing they are given may come from a model: same_for_them, if the page gives no other number or day for the same thing (facts.nothing_changes)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

TELL, QUIET, PERSON, NOTHING = "tell", "correct quietly", "needs a person", "nothing"
RECENT_DAYS = 30
STILL_RIGHT = "What this person read last stands on the page again, so there is nothing to tell them."


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str


def decide(
    *, status: str, repaired: bool, answered: date, today: date, thread_open: bool | None, told_before: bool = False,
    stays_on_old: bool = False, recent_days: int = RECENT_DAYS, still_true: bool = False, same_for_them: str = "", taken_back: bool = False, only_a_past_day: bool = False,
    broke: str = "the answer from {ago} fails on this release",
) -> Decision:  # fmt: skip
    """status is the check result on the new release: fine, broken or unknown. thread_open: None if nobody said whether the conversation is still open, and then only the age counts. broke: what happened to the answer, in words that are true of it."""
    if status == "fine":
        return Decision(NOTHING, "The answer still works on the new release.")
    if status == "unknown":
        return Decision(PERSON, "The answer could not be checked, so nobody is told anything until a person looks.")
    if told_before:
        return Decision(NOTHING, "This person was already told about this release.")
    age = max(0, (today - answered).days)
    ago = "today" if age == 0 else "1 day ago" if age == 1 else f"{age} days ago" if age < 730 else f"{age // 365} years ago"
    live = thread_open or age <= recent_days
    if not repaired and not taken_back:
        return Decision(PERSON, "The answer is broken, and no repair passed the checks." if live else f"Broken, and no repair passed the checks. The answer is old{' and closed' if thread_open is False else ''}, so this can wait.")
    if still_true:
        return Decision(QUIET, "The pages still say what was checked in the answer on record, so nobody is messaged.")
    if same_for_them == STILL_RIGHT:  # code saw that, and no model was asked
        return Decision(QUIET, STILL_RIGHT)
    if same_for_them:
        return Decision(QUIET, f"A second model compared the old answer with the new one, and says that the change does not matter to this person: {same_for_them}")
    if taken_back and only_a_past_day:
        return Decision(QUIET, "The answer only said when something started or ended, and that day has passed. It is taken back, and nobody is messaged.")
    if stays_on_old:
        return Decision(QUIET, "This person said they stay on the old release.")
    if thread_open:
        return Decision(TELL, f"The conversation is still open, and {broke.format(ago=ago)}.")
    if age <= recent_days:
        return Decision(TELL, f"Answered {ago}, so the person may still be using it.")
    closed = " and closed" if thread_open is False else ", and nobody said whether the conversation is still open"
    return Decision(QUIET, f"Answered {ago}{closed}. The stored answer is {'taken back' if taken_back else 'corrected'}, and nobody is messaged.")
