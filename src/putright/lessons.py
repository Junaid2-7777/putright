"""What the desk decided before, for the agent's next try at something alike.

A lesson is what a person did with an answer: declined it and said why, changed its words, sent it back with a note, called it wrong, or wrote it themselves.
The two closest ones are given to the agent. They say how to answer. What is true still comes from the page, and the gate checks it as before.
Kept for the next prompt are the words of the desk and the answer they are about: one of our agent, or an old one of the bot that the desk called wrong.
Never the question of the customer: that is used here to find what is alike."""
from __future__ import annotations

import difflib
import math
import re
from datetime import date

from .facts import in_words
from .outbox import clean, without_salutation
from .store import Store, now

DECLINED, REWORDED, SENT_BACK, CALLED_WRONG, WRITTEN = "declined", "reworded", "sent back", "called wrong", "written"
SAYS = {
    DECLINED: 'they declined this answer: "{given}" They said: "{said}"',
    REWORDED: 'they changed the words of an answer. They took out: "{given}" They wrote: "{said}"',
    SENT_BACK: 'they sent this answer back: "{given}" They said: "{said}"',
    CALLED_WRONG: 'they called this answer wrong: "{given}" They said: "{said}"',
    WRITTEN: 'they wrote the answer themselves: "{said}"',
}
LONGEST = 500
# Words that two questions share without being about the same thing
EVERYDAY = frozenset("""about after all also and any are because been before but can could did does each for from get gets give given has have here how into its just like
 many may more most much must need not now off one only other our out over per please should some such than that the their them then there these they this those too under use used using very want
 was way were what when where which while who why will with without work would you your""".split())


def alike_questions(question: str, rows: list[dict], everyday: frozenset[str] = frozenset()) -> list[tuple[float, dict]]:
    """The rows whose question shares at least two words with this one. A word that few of them hold counts for more. everyday: words that do not count."""
    words = lambda text: set(re.findall(r"[a-z][a-z_]{2,}", text.lower())) - everyday  # noqa: E731
    asked_for, docs = words(question), [(r, words(r["question"])) for r in rows]
    seen: dict[str, int] = {}
    for _, has in docs:
        for w in has:
            seen[w] = seen.get(w, 0) + 1
    weight = lambda shared: sum(math.log((len(docs) + 1) / seen[w]) + 0.1 for w in shared)  # noqa: E731
    return [(weight(shared) / (len(has) ** 0.5 + 1), row) for row, has in docs if len(shared := asked_for & has) >= 2]


def _short(text: str) -> str:
    text = " ".join(text.split()).replace('"', "'")
    return text if len(text) <= LONGEST else text[:LONGEST].rsplit(" ", 1)[0] + " ..."


def bare_answer(message: str, answered: str = "") -> str:
    """The answer in a letter, without the greeting, the day and the lines of the page. answered: see outbox.clean."""
    return clean(message, "", True, answered)


def what_changed(before: str, after: str) -> tuple[str, str]:
    """The sentences that a person took out of an answer, and those they put in."""
    old, new = (re.split(r"(?<=[.!?])\s+|\n+", text.strip()) for text in (before, after))
    blocks = [b for b in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes() if b[0] != "equal"]
    return " ".join(s for _, i, j, _, _ in blocks for s in old[i:j]), " ".join(s for _, _, _, i, j in blocks for s in new[i:j])


def learn(store: Store, kind: str, answer: str, question: str, given: str, said: str, repair: int | None = None, by: str = "") -> None:
    """Keep one decision. Without words of the desk there is nothing to learn from it, and the name of a customer is not for the answers of others."""
    if (said := without_salutation(said)).strip():
        store.write("insert into lessons(at,kind,answer,repair,question,given,said,by) values(?,?,?,?,?,?,?,?)", now(), kind, answer, repair, question, given.strip(), said.strip(), by)


def forget(store: Store, repairs: list[int]) -> None:
    """The decision about these repairs was undone, so nothing follows from it. A note to the agent was no decision, and stays."""
    store.write(f"delete from lessons where kind in (?,?,?) and repair in ({','.join('?' * len(repairs))})", DECLINED, REWORDED, WRITTEN, *repairs)


def closest(store: Store, question: str, answer: str = "", note: str = "", most: int = 2) -> list[dict]:
    """The decisions closest to this question, newest first. What was decided about this very answer comes before all others. What a person wrote as this very answer is left out, like the note:
    the agent is told both anyway."""
    rows = store.rows("select id, at, kind, answer, question, given, said, by from lessons where not (kind=? and answer=?) order by id desc", WRITTEN, answer)
    mine = [r for r in rows if answer and r["answer"] == answer]
    near = [r for _, r in sorted(alike_questions(question, [r for r in rows if r not in mine], EVERYDAY), key=lambda found: (-found[0], -found[1]["id"]))]
    out: dict[tuple, dict] = {}
    for r in [*mine, *near]:
        if " ".join(r["said"].split()) != " ".join(note.split()):
            out.setdefault((r["kind"], " ".join(r["said"].lower().split())), {k: r[k] for k in ("id", "at", "kind", "by", "given", "said")})
    return sorted([*out.values()][:most], key=lambda r: -r["id"])


def for_the_agent(lessons: list[dict]) -> tuple[str, ...]:
    """In words, with the day, because the pages may have changed since."""
    return tuple(f"On {in_words(date.fromisoformat(r['at'][:10]))} {SAYS[r['kind']].format(given=_short(r['given']), said=_short(r['said']))}" for r in lessons)
