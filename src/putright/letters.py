"""What a person reads: a first answer, a correction, or an answer taken back. No model writes the frame around it.

A letter is short. It quotes the old answer briefly, says sorry, gives the new answer, and shows the one or two lines of the page that decide it.
All other lines, and what the page said before, stay in the proof for the person at the desk."""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from itertools import combinations
from typing import TYPE_CHECKING

from .fact_gate import DATE, LEFT_OUT, dates, has_amount, loose, numbers
from .pages import Pages, Statement, addresses
from .steered import baits

if TYPE_CHECKING:
    from .facts import Said
    from .lab import Lab

# Who has read an answer, and what they looked at. It is no promise that the answer is right, and it names no reader who was not there.
COMPARED = "A program compared every number, unit and name in this answer with these lines"
READ = "a second AI model read it for missing conditions"
CHECKED = f"{COMPARED}, and {READ}. No person has read it."  # a first answer, which goes out at once
CONFIRMED = f"{COMPARED}, and {READ}."  # an old answer that still holds. Nobody needs to approve that, and somebody may
APPROVED = f"{COMPARED}, {READ}, and a person approved this message."  # a correction: none leaves without that
AMOUNTS = "A program compared every amount in this answer with these lines."  # an old answer held against lines that were only written anew
SENT = "A person approved this message."  # an answer taken back holds nothing that a program could compare
LOOK = "You can look for yourself: "
ASK, ASK_INSTEAD = "Ask a person: ", "Please ask a person instead: "  # before the contact that service.json gives, unless that is a sentence of its own. Without one nobody is promised a person
NOW = "This is what the page says about that now"
NOT_ANY_MORE = "Please do not rely on "
A_ROW = "from a table"
STILL_SAY, SAY_ABOUT_IT = "The pages still say this", "What they say about it now"
NO_ANSWER = "I found no answer on the pages to "
NOTES = ("What changed: ", "What was wrong: ", "What differs: ", "What is different: ")
OURS = ("A program compared every ", "Only this part of the answer was checked: ", "A person approved this message.", "A person wrote this answer", LOOK, NO_ANSWER)  # the sentences below an answer. The contact comes last
# How a correction begins, today and in the letters of older versions. The old answer stands between the two quotation marks, and holds none itself.
TOLD = re.compile(r'On \d{1,2} \w+ \d{4} (?:I|we) (?:told|answered) you\b[^"\n]*: "([^"\n]*)" ?')
MOST_WORDS, LONG_LINE = 40, 18  # of an old answer in a letter, and of a line of the page before the rest of its row is left out


def quoted(lines: list[dict]) -> str:
    lines = list({x["text"]: x for x in reversed(lines)}.values())[::-1]  # several pages may repeat one sentence
    return "\n>\n".join(f"> {f'{where}: ' if (where := _where(x)) else ''}{x['text']}" for x in lines)


def _where(line: dict) -> str:
    """The page and the heading. A row of a table does not stand there in these words, so it says what it is."""
    named = ", ".join(dict.fromkeys(w for w in (line["page"], line["under"]) if w))
    return (f"{named}, {A_ROW}" if named else A_ROW.capitalize()) if line.get("row") else named


def brief(text: str, most: int = MOST_WORDS, page: list[str] | None = None) -> str:
    """An old answer in one line, without its links. A long one keeps the sentences that hold a figure: a person looks for those.
    page: its lines. With them, a sentence that sends people somewhere the page does not is left out. Nothing if none is left."""
    text = re.sub(r"\[([^\]\n]*)\]\([^)\s]*\)", r"\1", re.sub(r"```.*?(?:```|\Z)", " … ", text, flags=re.S))  # a link is its words
    text = re.sub(r"<?https?://[^\s<>]*[^\s<>.,;:!?)]>?", "…", text)
    text = " ".join(re.sub(r"^\s*(?:[-*>#]+|\d+\.)\s+|[*`]", "", text, flags=re.M).split()).translate(str.maketrans('"“”', "'''"))
    every = re.split(r"(?<=[.!?]) ", text)
    if page is not None and any(baits(x, page) for x in every):
        safe = [i for i, x in enumerate(every) if not baits(x, page)]
        return brief(_joined(every, safe), most) if safe else ""
    if len(text.split()) <= most:
        return text
    first = sorted(range(len(every)), key=lambda i: (not numbers(every[i]), i))
    kept, used = [], 0
    for i in first:
        if used + len(every[i].split()) <= most:
            kept, used = [*kept, i], used + len(every[i].split())
    if not kept:
        return " ".join(every[first[0]].split()[:most]).rstrip(",;:") + " …"
    return _joined(every, sorted(kept))


def _joined(every: list[str], kept: list[int]) -> str:
    """The pieces that stay, with a mark wherever something was left out."""
    out = ["…"] if kept[0] else []
    for i, before in zip(kept, [kept[0] - 1, *kept], strict=False):
        out += [*(["…"] if i != before + 1 else []), every[i]]
    return " ".join([*out, *(["…"] if kept[-1] != len(every) - 1 else [])])


def _words(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower())}


def _figures(text: str) -> set:
    """Its numbers and its whole days. Two texts that share a year share nothing."""
    return numbers(DATE.sub(" ", text)) | set(dates(text))


def _bare(answer: str, lines: list[dict], question: str, pages: Pages | None) -> bool:
    """Do these lines bear the answer without any others? The gate decides that, as it did for all of them together."""
    return not loose(answer, [str(Statement(x["page"], x["under"], x["text"])) for x in lines], question, pages.names if pages else None)


def deciding(answer: str, lines: list[dict], question: str = "", pages: Pages | None = None, most: int = 2) -> list[dict]:
    """The one or two lines that bear the answer by themselves. If two are not enough, the two that share the most with it. The others stay in the proof."""
    lines = list({x["text"]: x for x in reversed(lines)}.values())[::-1]
    if len(lines) < 2:
        return lines
    amounts, words = _figures(answer), _words(answer)
    short = [excerpt(x, answer) for x in lines]
    size, near = [len(x["text"]) for x in short], [-len(words & _words(f"{x['under']} {x['text']}")) for x in short]
    # Two lines may give the same figure for two things: the 429 of the pull limit and the 429 of the abuse limit. The words of the answer show which one it goes by, and then the shorter one is easier to read.
    best = sorted(range(len(lines)), key=lambda i: (-len(amounts & _figures(lines[i]["text"])), near[i], size[i], i))
    for some in (x for many in range(1, most + 1) for x in combinations(best, many)):
        if _bare(answer, [lines[i] for i in some], question, pages):
            return [lines[i] for i in sorted(some)]
    return [lines[i] for i in sorted(best[:most])]


HEDGED = re.compile(r"\b(?:if|only|unless|except\w*|until|without|not)\b", re.I)


def excerpt(line: dict, answer: str) -> dict:
    """A long line without the sentences and cells that the answer does not speak of. The first cell of a table names the row. No sentence is cut in two."""
    cells = re.split(r"(?<=[.;]) (?=[A-Z])", line["text"])
    if len(line["text"].split()) <= LONG_LINE or len(cells) < 2:
        return line
    amounts, words, row = _figures(answer), _words(answer), re.match(r"[^:.]{1,60}: ", cells[0])
    kept = [i for i, cell in enumerate(cells) if row and i == 0 or amounts & _figures(cell) or len(words & _words(cell)) > 1 and (HEDGED.search(cell) or not amounts)]
    return line | {"text": _joined(cells, kept)} if kept else line


def in_words(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def day_they_were_read(lines: list[dict], pages: Pages, published: str) -> str:
    """A page that was down when this version was made stands there as its last copy, and a letter names the day of that copy."""
    read = pages.read_on(lines)
    return published if read == pages.day else in_words(read)


def _page(answer: str, lines: list[dict], on: str, question: str, pages: Pages | None) -> tuple[list[str], int, list[str]]:
    """The paragraphs that show what the page says, how many lines of the proof they leave out, and where the person can read it."""
    whole = deciding(answer, lines, question, pages)
    short = [excerpt(x, answer) for x in whole]
    shown = short if short == whole or _bare(answer, short, question, pages) or not _bare(answer, whole, question, pages) else whole
    if len({x["page"] for x in shown}) == 1:  # the address below names the page. The heading stays: a figure means little without it
        shown = [x | {"page": "", "under": "" if x["under"] == x["page"] else x["under"]} for x in shown]
    on = day_they_were_read(whole, pages, on) if pages else on  # by the lines it shows, and not by one that stays in the proof
    return [f"The page, as it stood on {on}, says:", quoted(shown)] if shown else [], len({x["text"] for x in lines}) - len(shown), _look(whole, pages)


def _look(lines: list[dict], pages: Pages | None) -> list[str]:
    """Where the person can read it: the pages these lines stand on, or all that were read if nobody knows which."""
    if not pages:
        return []
    known = addresses(pages.folder, pages.version) if (pages.folder / "service.json").is_file() else {}
    where = list(dict.fromkeys(known[x["page"]] for x in lines if x["page"] in known)) or list(pages.where)
    return [f"{LOOK}{' and '.join(where)}"] if where else []


def still_open(parts: Sequence[str], pages: Pages | None) -> list[str]:
    """What the person asked as well and the pages leave open, in the words of their own question. It says what I found, and not what the pages say: a line may well speak of it and settle nothing. Words that nobody should repeat are not quoted."""
    if not parts:
        return []
    page = [str(s) for s in pages.statements()] if pages else []
    named = [f'"{said}"' for x in parts if (said := brief(x, page=page))]
    if len(named) < len(parts):
        return [f"{NO_ANSWER}one part of your question."]
    return [f"{NO_ANSWER}{'this part' if len(named) == 1 else 'these parts'} of your question: {' and '.join(named)}"]


def ask(there: Pages | Lab | None, instead: bool = False) -> list[str]:
    """How a person is reached. Whoever loses an answer needs that most."""
    if not (there and there.contact):
        return []
    whole = re.match(r"[A-Z][\w'’]* \w", there.contact)  # "A person can help at https://..." says it all. "support@service.example" does not
    return [there.contact if whole else f"{ASK_INSTEAD if instead else ASK}{there.contact}"]


def _more(checked: str, left_out: int) -> str:
    return checked.replace("with these lines", f"with these lines and {left_out} more", 1) if left_out else checked


def told(answer: str, lines: list[dict], on: str, part: str = "", checked: str = CHECKED, pages: Pages | None = None, question: str = "", left: Sequence[str] = ()) -> str:
    """What a visitor reads: the answer, and the lines it stands on, copied by this program. part: the only words of it that were checked. left: what they asked as well, and the pages leave open."""
    shown, more, look = _page(part or answer, lines, on, question, pages)
    if part:
        checked = f'Only this part of the answer was checked: "{brief(part)}" A program compared every amount in it with these lines. That says nothing about the rest.'
    return "\n\n".join([answer, *shown, *still_open(left, pages), *look, _more(checked, more), *ask(pages)])


def _then(answered: str, old: str, part: str, earlier: str, lines: list[dict], pages: Pages | None) -> str:
    """The day, and what the person read then. lines: what the page of that day said."""
    said = brief(part or old, page=[*(x["text"] for x in lines), *(str(s) for s in (pages.statements() if pages else ()))])
    if not said:
        return f"On {answered} I gave you an answer."
    again = earlier in ("told", "both")
    how = ("answered you. My correction said" if again else "told you") + (", in part" if part else "")
    return f'On {answered} I {how}: "{said}"'


def corrected(said: Said, old_lines: list[dict], answered: str, on: str, was_wrong: bool = False, before_the_pages: bool = False, earlier: str = "", part: str = "", figures_stand: bool = False,
              old: str = "", pages: Pages | None = None, question: str = "") -> str:  # fmt: skip
    """old: what the person last read from us. old_lines: what the page said then, and says no more. Without them nobody says that the page changed.
    before_the_pages: the lines are from a later page than the answer, so we cannot say that it was wrong then.
    earlier: "told" if this person already got a correction of the answer, "quiet" if it was corrected without telling them, "both" if first the one and then the other.
    part: the words of a longer answer that this is about. figures_stand: the page still gives every number of it, so it is not called out of date."""
    answer, note = said.result.answer.strip(), said.result.changed.strip()
    fresh = numbers(DATE.sub(" ", answer)) - numbers(old)  # with a new figure beside it, the old one is out of date
    silent = not fresh and (LEFT_OUT.search(answer) or LEFT_OUT.search(note))
    if earlier in ("quiet", "both") and old:  # it was corrected since, and nobody told them. What the page said in between is no news to them, and no fault of the page
        verdict, label, note = "That does not match the page today, and I am sorry.", "", ""
    elif was_wrong:
        verdict, label = ("That does not match the page, and I am sorry.", "What differs: ") if before_the_pages else ("That was wrong, and I am sorry.", "What was wrong: ")
    elif figures_stand:
        verdict, label = f"{NOW}.", "What is different: "
    elif not old_lines:
        verdict, label = "That was not good enough, and I am sorry.", "What is different: "
    elif silent:  # a page that falls silent does not make an answer wrong
        verdict, label = "The page no longer says that, and I am sorry.", "What changed: "
    else:
        verdict, label = "That is out of date, and I am sorry.", "What changed: "
    shown, more, look = _page(answer, said.lines, on, question, pages)
    end = _more(APPROVED, more) + (" Another page may still give the figure." if silent and old_lines and not was_wrong else "")
    return "\n\n".join([f"{_then(answered, old, part, earlier, old_lines, pages)} {verdict}", answer, *([f"{label}{note}"] if note else []), *shown, *still_open(() if part else said.left, pages), *look, end, *ask(pages)])


def withdrawn(old: str, lines: list[dict], answered: str, on: str, was_wrong: bool = False, earlier: str = "", part: bool = False, then: str = "", pages: Pages | None = None, question: str = "",
              lost: list[str] = (), still: list[dict] = (), about: list[dict] = ()) -> str:  # fmt: skip
    """For an answer the page no longer bears out, when I found nothing on it that says what holds now. No model wrote a word of it.
    old: what the person last read from us, or the part of it that is gone. lines: what the page said, or says if the answer was wrong. earlier: see corrected(). then: the day of the page that held the lines.
    lost, still: the figures of the answer that are gone, and the lines of today that still give the others. about: a line that gives no figure for what is gone, and says how it is handled."""
    begin, rely = _then(answered, old, old if part else "", earlier, lines, pages), f"{NOT_ANY_MORE}{'that part' if part else 'it'}."
    if not lines:
        said = [f"{begin} A person has read it since and says that it is not right. I am sorry. {rely}", f"The pages I have of {on} do not settle your question, so I have no better answer."]
    elif was_wrong:
        said = [f"{begin} That does not match the page, and I am sorry. {rely}", *_page(old, lines, on, question, pages)[0], "That does not settle your question, so I have no better answer."]
    else:
        gone = f"The pages I have of {on} do not say so" if earlier in ("quiet", "both") else f"The page {f'of {then}' if then else 'once'} said so. The pages I have of {on} no longer do"
        found = "no other figure for it on them" if has_amount(old, pages.names if pages else None) else "nothing on them about what holds now"  # what I found, and not what they say
        said = [f"{begin} I can no longer stand behind that, and I am sorry. {rely}", f"{gone}, and I found {found}."]
        if lost and still:  # nobody has to give up what the page still says
            said[0] = f"{begin} I can no longer stand behind {' and '.join(lost)}, and I am sorry. {NOT_ANY_MORE}that part."
        if shown := [*(still if lost else ())[:2], *about][:2]:
            said += [f"{SAY_ABOUT_IT if about else STILL_SAY}:", quoted([excerpt(x, old) for x in shown])]
    return "\n\n".join([*said, *_look(lines, pages), SENT, *ask(pages, instead=True)])


def answer_in(body: str) -> str:
    """The answer inside a stored message, without the lines and the frame around it. Of an answer taken back it is the old one, which is all the person has."""
    parts = re.split(r"\n\nThe page, as (?:it stood|published) on ", body)[0].split("\n\n")
    parts = parts[: next((i for i, p in enumerate(parts) if i and p.startswith(OURS)), len(parts))]  # a letter that quotes no page ends in them as well
    if begins := TOLD.match(parts[0]):
        return begins[1] if NOT_ANY_MORE in parts[0] else "\n\n".join(p for p in parts[1:] if not p.startswith(NOTES))
    if parts[0].startswith("On ") and NOT_ANY_MORE in parts[0]:
        return ""  # taken back, and the old answer held nothing that we may repeat
    if re.fullmatch(r"On \d{1,2} \w+ \d{4} I gave you an answer that needs correcting\.", parts[0]):  # a person wrote the rest, see by_person.py
        return "\n\n".join(parts[1:])
    # Older letters. They are in the ledgers people have
    if re.match(r"On .*:$", parts[0]) and NOT_ANY_MORE in body and len(parts) > 1:  # taken back, with the old answer as a quote
        return "\n".join(line.removeprefix(">").strip() for line in parts[1].split("\n"))
    if parts[0].startswith("On ") and parts[0].endswith(("is out of date.", "is no longer borne out by the page.", "was wrong.", "does not match the page.", "was not good enough.", "about that now.", "now says more about it.", "and I am sorry.")):
        parts = [p for p in parts[1:] if not p.startswith(NOTES)]
    elif parts[0].startswith("On ") and " one part of it" in parts[0] and parts[0].endswith("I said:"):
        parts = [p for p in parts[1:] if not p.startswith((">", NOW, "The page says something else ", "The page still gives these numbers, ", *NOTES))]
    return "\n\n".join(parts)


def quotes(message: str) -> list[str]:
    """What a message quotes from the page of its day, in pieces: a mark in a line says that cells of a row were left out. That a line is a row is our own remark.
    Older letters also show what the page or the answer said before, under a line that ends in "said:"."""
    found, before = [], False
    for line in message.split("\n"):
        if line.startswith("> ") and not before:
            found += [x.strip() for x in re.sub(rf"^{A_ROW.capitalize()}: |, {A_ROW}(?=: )", "", line[2:], count=1).split("…") if x.strip()]
        elif line.strip() and not line.startswith(">"):
            before = line.rstrip().endswith("said:")
    return found
