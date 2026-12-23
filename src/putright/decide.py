"""Who hears about a broken answer. Plain rules, no model: every decision can be explained in one sentence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

TELL, QUIET, PERSON, NOTHING = "tell", "correct quietly", "needs a person", "nothing"
RECENT_DAYS = 30


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str


def decide(
    *, status: str, repaired: bool, answered: date, today: date, thread_open: bool, told_before: bool = False,
    stays_on_old: bool = False, recent_days: int = RECENT_DAYS, still_true: bool = False, same_for_them: str = "", taken_back: bool = False, only_a_past_day: bool = False,
) -> Decision:  # fmt: skip
    """status is the check result on the new release: fine, broken or unknown."""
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
        return Decision(PERSON, "The answer is broken and no repair could be proven." if live else "Broken with no proven repair. The answer is old and closed, so this can wait.")
    if still_true:
        return Decision(QUIET, "The page was reworded, but what the person was told is still true.")
    if same_for_them:
        return Decision(QUIET, f"The page changed, but not for this person. {same_for_them}")
    if taken_back and only_a_past_day:
        return Decision(QUIET, "The answer only named a day that has passed, so it is of no use to anyone now. It is taken back, and nobody is messaged.")
    if stays_on_old:
        return Decision(QUIET, "This person said they stay on the old release, where the answer still works.")
    if thread_open:
        return Decision(TELL, f"The conversation is still open, and the answer from {ago} no longer holds.")
    if age <= recent_days:
        return Decision(TELL, f"Answered {ago}, so the person may still be using it.")
    return Decision(QUIET, f"Answered {ago} and closed. The stored answer is {'taken back' if taken_back else 'corrected'}, and nobody is messaged.")
