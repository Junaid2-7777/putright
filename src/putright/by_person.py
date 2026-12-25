"""What a person at the desk writes: the answer to a question that stayed open, or an answer of their own instead of a correction.

Nothing here is proven, and whoever reads it is told so. The pages are compared with it for a warning, never for a refusal: the person may know what no page says."""
from __future__ import annotations

import json
import re

from .edited import DENIES, SIDES
from .edited import numbers as written
from .fact_gate import ALONE, ONES, TENS, TIMES, Names, clash, loose, numbers
from .lab import Lab, LabDown
from .letters import answer_in, deciding
from .pages import Pages, Statement
from .snippets import answer_imports, blocks_to_use, choices, one_is_enough
from .store import Store
from .tie import FINE as STANDS
from .tie import around

MARK = "A person wrote this answer. No program has checked it."
NEEDS = "I gave you an answer that needs correcting."


def signed(text: str) -> str:
    return f"{text.strip()}\n\n{MARK}"


def letter(text: str, answered: str) -> str:
    return f"On {answered} {NEEDS}\n\n{signed(text)}"


def plain(body: str) -> str:
    """The person's own words, without what this program wrote around them. Any other text is returned as it is."""
    if not body.rstrip().endswith(MARK):
        return body
    text = body.rstrip().removesuffix(MARK).rstrip()
    first, _, rest = text.partition("\n\n")
    return rest if first.endswith(NEEDS) else text


def check(text: str, version: str, roots: tuple[str, ...]) -> tuple[str, dict]:
    """What is watched from now on: like an answer that was settled by hand, it is read again as soon as the pages say something new about it. Of code, the imports are looked up on each release."""
    if roots:
        return "imports", {"imports": answer_imports(text, roots), "by_person": True}
    return "pages", {"lines": [], "standing": STANDS, "why": "", "by_hand": version, "by_person": True}


ENDLESS = re.compile(r"\bunlimited\b|\bnot limited\b|\b(?:no|without|not have)(?: an?| any)? (?:[\w-]+ ){0,6}?(?:limits?|restrictions?|caps?)\b(?! of \d)|\blimits? (?:are|is) removed\b", re.I)
NOT_ENDLESS = re.compile(r"(?:\b(?:not|no|never)|n['’]t)(?: \w+){0,3} unlimited\b", re.I)
A_LIMIT = re.compile(rf"\d[\d,.]*(?: [\w-]+){{0,4}}? (?:per|an?|every) (?:\d+ )?(?:{TIMES})s?\b|\bper (?:\d+ )?(?:{TIMES})s?[^.:]{{0,20}}: ?\d", re.I)
REFUSES = re.compile(r"\bnever\b|\b(?:do|does|did|can|will|would)(?: not|n['’]t)\b|\bcannot\b", re.I)
FORMER = re.compile(r"\((?:lowered|raised|increased|reduced|up|down) from [^)]*\)")  # "The minimum is 1 (lowered from 5)"
# The gate also looks for plans, denials and names. Of a person's few words these say little: a signature is a name, and a denial beside a line about something else is none of its business
NOT_FOR_A_PERSON = re.compile(r"^the answer (?:names|holds a link)|only one of the two denies")


def endless(text: str) -> bool:
    return bool(ENDLESS.search(NOT_ENDLESS.sub(" ", text)))


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if s.strip()]


def whom(text: str, names: Names) -> set[str]:
    """The plans and the kinds of user that a text names. "All plans" names every one."""
    return {kind for pattern, kinds in names.who for _ in pattern.finditer(text) for kind in kinds} | ({"unauthenticated"} if re.search(SIDES["signed out"], text, re.I) else set())


def counted(text: str, names: Names) -> set[str]:
    return {thing for thing, words in names.counted if re.search(rf"\b(?:{words})\b", text, re.I)}


def for_the_browser(there: Pages) -> dict:
    """The rules below for pages/recording.js, which looks over what a visitor writes in the recorded run. Without a server it has no gate behind them."""
    plain = lambda pattern: pattern.pattern.removeprefix("(?i)")  # noqa: E731
    return {"endless": plain(ENDLESS), "not_endless": plain(NOT_ENDLESS), "a_limit": plain(A_LIMIT), "refuses": plain(REFUSES), "former": plain(FORMER), "numbers": {**ONES, **TENS, "hundred": 100, "thousand": 1000},
            "who": [[plain(p), "i" if p.flags & re.I else "", sorted(kinds)] for p, kinds in there.names.who], "limits": limits(there)}  # fmt: skip


def limits(there: Pages) -> list[dict]:
    """The lines that give a plan or a kind of user so many per hour, day or month. Whoever writes "unlimited" of them is asked to look again."""
    every = [line for s in there.ready().statements() if "legacy" not in (line := str(s)).lower()]
    free = [(whom(s, there.names), counted(s, there.names)) for line in every for s in _sentences(line) if endless(s)]  # the next sentence of the same line may be about somebody else
    out = []
    for line in every:
        counts = counted(line, there.names)
        about = {kind for kind in whom(line, there.names) if not any(kind in kinds and counts & things for kinds, things in free)}  # of Docker Business one line says "no limits", and another speaks of abuse
        if about and A_LIMIT.search(line) and not endless(line):
            out.append({"about": sorted(about), "counts": sorted(counts), "text": line})
    return out


def line_that_decides(store: Store, answer: str, question: str, there: Pages) -> list[str]:
    """What the card shows as the line that decides it: of the correction for this version, or else of the answer as it stands. Only a line that is still on the pages counts."""
    row = store.one("select body, check_data from answers where id=?", answer)
    last = store.one("select message, proof from repairs where answer=? and after_release=? and status='repaired' and json_array_length(proof, '$.lines')>0 order by id desc", answer, there.version)
    if not row:
        return []
    now, lines = (answer_in(last["message"]), json.loads(last["proof"])["lines"]) if last else (row["body"], json.loads(row["check_data"]).get("lines") or [])
    every = {str(s) for s in there.ready().statements()}
    return [line for x in deciding(now, lines, question, there, most=1) if (line := str(Statement(x["page"], x["under"], x["text"]))) in every]


def _beside(sentence: str, line: str, others: list[str], question: str, names: Names) -> str:
    """What stands against one sentence in the line that decides the question. Nothing if the two agree, or speak of different things."""
    words = lambda text: set(re.findall(r"[a-z]{4,}", text.lower()))  # noqa: E731
    figures, alike = numbers(sentence) & numbers(line), len(words(sentence) & words(line)) > 2
    if clash(sentence, [line], question, names):
        given = {key: words for key, words in written(sentence) if key.isdigit() and key not in numbers(line)}
        other = next((x for x in others if x != line and given and set(given) <= numbers(FORMER.sub("", x))), "")
        return f'{f"you write {' and '.join(given.values())}, and " if given else ""}the line for this question says: "{line}"' + (f"{'' if line.endswith('.') else '.'} What you write is in another line: \"{other}\"{'' if other.endswith('.') else '.'} Which of the two is about this customer?" if other else "")
    if endless(sentence) != endless(line) and (endless(sentence) and numbers(line) or alike and re.search(r"\blimit", sentence, re.I)):
        return f'the page seems to say the opposite: "{line}"'
    sides = [{side for side in ("signed out", "signed in") if re.search(SIDES[side], re.sub(SIDES["signed out"], " ", text, flags=re.I) if side == "signed in" else text, re.I)} for text in (sentence, line)]
    if figures and all(sides) and not sides[0] & sides[1]:
        return f'the line for this question is about somebody else: "{line}"'
    denies, parts = lambda text: bool(re.search(DENIES, NOT_ENDLESS.sub(" ", text), re.I)), re.split(r"[,;:] (?:(?:and|but|or) )?", sentence)  # noqa: E731  "5 a day, and we do not count failed ones" denies nothing of the 5
    said = [p for p in parts if len(words(p) & words(line)) > 2 or figures & numbers(p) and REFUSES.search(p)]
    if said and any(denies(p) for p in said) != denies(line) and not endless(line) and not endless(sentence):
        return f'the page seems to say the opposite: "{line}"'
    return ""


def doubts(text: str, question: str, there: Lab | Pages, roots: tuple[str, ...], decides: list[str] | tuple[str, ...] = ()) -> list[str]:
    """What the person should look at once more before it goes out, in plain words. An empty list says nothing about whether the text is right.
    That something does not exist is on no page, and it is what most open questions are about, so a person may say it without a warning.
    decides: the line that decides the question, if one is known. It speaks of the plan and the kind of user that was asked about, and so it goes before every other line."""
    if roots:
        try:
            found = one_is_enough(choices(blocks_to_use(text), roots), there.ready().probe(answer_imports(text, roots)))
        except LabDown:
            return ["the test lab is down, so the imports could not be looked up"]
        return [f"{name or module} is not in {module} on {there.version}" if name else f"{module} is not there on {there.version}" for (module, name), verdict in found.items() if verdict == "missing"]
    every, names = there.ready().statements(), there.names
    people = limits(there)
    near, found, settled = list(dict.fromkeys([*decides, *(str(every[i]) for i in around(question, text, there))])), [], set()
    for sentence in _sentences(text):
        against = next((why for line in decides if (why := _beside(sentence, line, [x["text"] for x in people] + near, question, names))), "")
        if not against and endless(sentence) and (about := whom(sentence, names) or whom(question, names)):
            what = counted(sentence, names)
            limit = next((x["text"] for x in people if about & set(x["about"]) and (not what or what & set(x["counts"]))), "")
            against = f'the page gives a limit there: "{limit}"' if limit and not (decides and endless(decides[0])) else ""
        if against:
            found.append(against)
            settled |= numbers(sentence)
    if decides and not found and not loose(text, list(decides), question, names):
        return []
    plain_words = lambda reason: reason.split(". ")[0].replace("none of the statements", "none of the lines I compared it with").replace("no statement", "no line I compared it with").replace("the statements", "the lines")  # noqa: E731
    said_already = lambda reason: bool(found) and (not (its := numbers(reason)) or its <= settled)  # noqa: E731
    denied = lambda reason: "does not follow" in reason and re.search(DENIES, text, re.I)  # noqa: E731
    best_fit = lambda reason: decides and "best gives another number" in reason  # noqa: E731  the line that decides it is the better judge of that
    return found + [plain_words(reason) for reason in loose(text, near, question, names) if ALONE not in reason and not NOT_FOR_A_PERSON.search(reason) and not said_already(reason) and not denied(reason) and not best_fit(reason)]


def warning(found: list[str]) -> str:
    return f"Please look at this once more: {'; '.join(found)}. If you know that it is right, send it anyway."
