"""What a person reads: a first answer, a correction, or an answer taken back. No model writes the frame around it.

A letter is short: at most 120 words. It quotes what was wrong in the old answer, says sorry, gives the new answer, and shows the line of the page that decides it, or two if it has two figures.
All other lines, and what the page said before, stay in the proof for the person at the desk."""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import date
from itertools import combinations, product
from typing import TYPE_CHECKING

from .fact_gate import (
    DATE,
    LEFT_OUT,
    clash,
    dates,
    has_amount,
    loose,
    numbers,
    rates,
    without_another,
    wording,
)
from .pages import Pages, Statement, addresses
from .steered import NOT_MEANT, baits, not_meant, without_traps
from .then_and_now import (
    NEW_ITEM,
    SENTENCE,
    SETTING,
    as_default,
    dropped,
    ever_before,
    lines_of,
    out_of_date,
    said_so,
    turned_round,
    ways,
    what_is_new,
    widened,
    without_held_defaults,
)

if TYPE_CHECKING:
    from .facts import Said
    from .lab import Lab

# Who has read an answer, and what they looked at. It is no promise that the answer is right, and it names no reader who was not there.
COMPARED = "A program compared every figure with the page"
READ = "a second AI model read it"
CHECKED = f"{COMPARED}, and {READ}. No person has read it."  # a first answer, which goes out at once
CONFIRMED = f"{COMPARED}, and {READ}."  # an old answer that still holds. Nobody needs to approve that, and somebody may
APPROVED = f"{COMPARED}, {READ}, and a person approved this message."  # how a correction ended in older letters. Today it says SENT, because the second model reads the new answer and not the whole letter
AMOUNTS = "A program compared every amount with the page."  # an old answer held against lines that were only written anew
SENT = "A person approved this message."  # an answer taken back holds nothing that a program could compare. Also in a letter that has no room for more
SCRIPTED = "The script of this recording approved this message."  # in a recorded run, where no person did
LOOK = "You can look for yourself: "
ASK, ASK_INSTEAD = "Ask a person: ", "Please ask a person instead: "  # before the contact that service.json gives, unless that is a sentence of its own. Without one nobody is promised a person
NOW = "This is what the page says about that now"
NOT_ANY_MORE = "Please do not rely on "
A_ROW = "from a table"  # what older letters wrote in front of a row
PLAIN_TEXT = ("Description", "Notes", "Note", "Details", "Definition", "Meaning")  # a column of this name holds sentences, which speak for themselves
STILL_SAY, SAY_ABOUT_IT = "The pages still say this", "What they say about it now"
NO_ANSWER = "I found no answer on the pages to "
NOTES = ("What changed: ", "What was wrong: ", "What differs: ", "What is different: ")
OURS = ("A program compared every ", "Only this part of the answer was checked: ", SENT, SCRIPTED, "A person wrote this answer", LOOK, NO_ANSWER)  # the sentences below an answer. The contact comes last
# How a correction begins, today and in the letters of older versions. The old answer stands between the two quotation marks, and holds none itself.
TOLD = re.compile(r'On \d{1,2} \w+ \d{4} (?:I|we) (?:told|answered) you\b[^"\n]*: "([^"\n]*)" ?')
BEGINS = re.compile(r"On \d{1,2} \w+ \d{4} (?:I|we) (?:told|answered|gave) you\b")
CORRECTED_BEFORE = "answered you. My correction said"  # what a letter quotes is not what they were told on the day it names
TAKEN, TAKEN_AFTER_ALL = "taken back", "told, and then taken back"  # what the person heard before, see corrected()
MOST_WORDS, LONG_LINE = 40, 18  # of an old answer in a letter, and of a line of the page before the rest of its row is left out
MOST_OF_A_LETTER, MOST_OF_A_LINE = 120, 35  # words. A person in a hurry reads that much


def quoted(lines: list[dict]) -> str:
    lines = list({x["text"]: x for x in reversed(lines)}.values())[::-1]  # several pages may repeat one sentence
    return "\n>\n".join(f"> {f'{where}: ' if (where := _where(x)) else ''}{cells(x['text']) if x.get('row') else x['text']}" for x in lines)


def _where(line: dict) -> str:
    return ", ".join(dict.fromkeys(w for w in (line["page"], line["under"]) if w))


def cells(row: str) -> str:
    """A row of a table as a person would read it out: "SERVER_WORKER_AMOUNT: default 1. The number of workers." for "Variable: SERVER_WORKER_AMOUNT. Default: 1. Description: The number of workers."
    The first cell names the row, and the name of its column says nothing more. A column with a longer name keeps it apart: "Pulls per 6 hours: 200"."""
    first, *others = re.split(r"(?<=[.…]) (?=[A-Z][^.:;…]{0,60}: |…(?: |$))", row)
    name = re.fullmatch(r"[^:.;…]{1,40}: ((?:(?!: ).)*[^\W\d_](?:(?!: ).)*)\.", first)  # a figure alone does not say what it is
    if not name or not (re.fullmatch(SETTING, name[1]) or any(": " in x for x in others)):  # "Hobby: For small studios" is all there is, and "Hobby" may be the name of the row
        return row
    pairs = []
    while others and (pair := re.fullmatch(r"([^\s:.;…\d]+(?: [^\s:.;…\d]+)?): (\S+(?: \S+){0,5})\.", others[0])) and (pair[1] == "Default" or re.search(r"\d", pair[2])):
        pairs, others = [*pairs, f"{pair[1].lower() if pair[1] == 'Default' else pair[1]} {pair[2]}"], others[1:]
    rest = [re.sub(rf"^(?:{'|'.join(PLAIN_TEXT)}): (?=[^\W\d_])", "", x) for x in others]
    return " ".join([f"{name[1]}: {', '.join(pairs)}." if pairs else f"{name[1]}.", *rest])


def brief(text: str, most: int = MOST_WORDS, page: list[str] | None = None) -> str:
    """An old answer in one line, without its links. A long one keeps the sentences that hold a figure: a person looks for those.
    page: its lines. With them, a sentence that sends people somewhere the page does not is left out. Nothing if none is left."""
    text = re.sub(r"\[([^\]\n]*)\]\([^)\s]*\)", r"\1", re.sub(r"```.*?(?:```|\Z)", " … ", text, flags=re.S))  # a link is its words
    text = re.sub(r"<?https?://[^\s<>]*[^\s<>.,;:!?)]>?|`?\b\w+(?:\.\w+)+\([^()\s]*\)`?", "…", text)  # "AppQueueManager.listen()" looks like an address as well, and tells a customer nothing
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
    return {w[:5].removesuffix("s") for w in re.findall(r"[a-z]{4,}", text.lower())}  # "pulls" and "pull" are one word


def _figures(text: str) -> set:
    """Its numbers and its whole days. Two texts that share a year share nothing."""
    return numbers(DATE.sub(" ", text)) | set(dates(text))


def _bare(answer: str, lines: list[dict], question: str, pages: Pages | None) -> bool:
    """Do these lines bear the answer without any others? The gate decides that, as it did for all of them together."""
    return not loose(answer, [str(Statement(x["page"], x["under"], x["text"])) for x in lines], question, pages.names if pages else None)


def _given(text: str) -> set:
    """What a text settles: its figures, its days, how often they count, and that something has no limit."""
    said = wording(text)
    return _figures(text) | rates(text) | ({"unlimited"} if re.search(r"\bunlimited\b", said, re.I) else set())


def _core(answer: str) -> str:
    """The sentences of an answer that decide: each that gives a figure or a day which none before it gave. If none does, the first that says more than yes or no."""
    every, had, kept = re.split(r"(?<=[.!?]) +|\n+", answer.strip()), set(), []
    for x in every:
        if new := _given(x) - had:
            kept, had = [*kept, x], had | new
    return " ".join(kept or [x for x in every if len(x.split()) > 2][:1] or every[:1])


def _nearest(answer: str, lines: list[dict]) -> list[int]:
    """The lines, those first that share the most with the answer.
    Two lines may give the same figure for two things: the 429 of the pull limit and the 429 of the abuse limit. The words of the answer show which one it goes by, and then the shorter one is easier to read."""
    amounts, words = _figures(answer), _words(answer)
    return sorted(range(len(lines)), key=lambda i: (-len(amounts & _figures(lines[i]["text"])), -len(words & _words(f"{lines[i]['under']} {lines[i]['text']}")), len(excerpt(lines[i], answer)["text"]), i))


def deciding(answer: str, lines: list[dict], question: str = "", pages: Pages | None = None, most: int = 2) -> list[dict]:
    """The one or two lines that bear the answer by themselves. If two are not enough, the two that share the most with it. The others stay in the proof."""
    lines = list({x["text"]: x for x in reversed(lines)}.values())[::-1]
    if len(lines) < 2:
        return lines
    best = _nearest(answer, lines)
    for some in (x for many in range(1, most + 1) for x in combinations(best, many)):
        if _bare(answer, [lines[i] for i in some], question, pages):
            return [lines[i] for i in sorted(some)]
    return [lines[i] for i in sorted(best[:most])]


HEDGED = re.compile(r"\b(?:if|only|unless|except\w*|until|without|not)\b", re.I)
IF = re.compile(r"\b(?:if|only|unless|except\w*|until|without)\b", re.I)
WHOSE = r"\b(?:requires?|required|must|subject to|exclud\w*|before|after)\b|\b(?:existing|earlier|older|old|legacy|current|new) (?:\w+ )?(?:customers?|accounts?|users?|subscribers?|subscriptions?|teams?|workspaces?|plans?)\b"  # for whom or from when something holds
LIMITS = re.compile(rf"{HEDGED.pattern}|{WHOSE}|\b(?:but|when|while|per|for|no|never|provided|as long as|up to|at most|at least|then)\b", re.I)  # a clause with one of these may limit the one beside it, or be the next step
LEANS = re.compile(rf"{HEDGED.pattern}|{WHOSE}", re.I)  # and so may a sentence that begins with "It" or "This"
OLD_TERMS = re.compile(r"\b(?:existing|earlier|older|legacy) (?:customers?|accounts?|users?|subscribers?)\b|\b(?:customers?|accounts?|users?|subscribers?) (?:\w+ ){0,4}before\b|\bkeeps? (?:the|their|your) (?:old|earlier|current|existing)\b", re.I)  # the reader may be one of them
NOT_FROM_THAT_DAY = re.compile(r"\b(?:already|always|since|still|today|currently|unchanged|(?:remain|stay|continue)s?)\b", re.I)  # "Pro still has 100 pulls": right behind the day of another sentence that would read as if it began then
NO_NAME_OF_ITS_OWN = _words("number total maximum limit rate allowed included")  # "Number of private repositories: Unlimited" is about private repositories
DAY_FIRST = re.compile(rf"(?:Starting|Beginning|Effective|From|Since|As of|On|Until)(?: on)? (?:{DATE.pattern}),? ", re.I)


def excerpt(line: dict, answer: str) -> dict:
    """A long line without the sentences and cells that the answer does not speak of. The first cell of a table names the row. No sentence is cut in two."""
    cells = re.split(r"(?<=[.;]) (?=[A-Z])", line["text"])
    if len(line["text"].split()) <= LONG_LINE or len(cells) < 2:
        return line
    amounts, words, row = _figures(answer), _words(answer), re.match(r"[^:.]{1,60}: ", cells[0])
    free, near = "unlimited" in _given(answer), [len(words & _words(cell)) for cell in cells]

    def speaks_of(i: int) -> bool:
        name, _, value = cells[i].partition(": ")
        if row and value.strip(".").lower() == "unlimited":  # of the many cells that say so, those whose name the answer has
            return free and _words(name) - NO_NAME_OF_ITS_OWN <= words
        if amounts & _figures(cells[i]) or free and not row and re.search(r"\bunlimited\b", cells[i], re.I):
            return True
        return near[i] > 1 and bool(HEDGED.search(cells[i]) or (near[i] > 3 and near[i] * 4 >= max(near) * 3 if amounts else near[i] == max(near)))

    kept = []
    for i, cell in enumerate(cells):
        leans = i - 1 in kept and (re.match(r"(?:This|That|These|Those|It|They|Both)\b", cell) and LEANS.search(cell) or not row and OLD_TERMS.search(cell))  # "This applies only to ..." limits the sentence before it
        kept += [i] if row and i == 0 or speaks_of(i) or leans else []
    return line | {"text": _joined(cells, kept)} if kept and (not row or len(kept) > 1) else line


def _tighter(line: dict, answer: str) -> dict:
    """The same with two cuts inside a sentence. A sentence that is there for its day alone keeps its beginning, and a very long one loses the clauses that the answer does not speak of. No clause goes that may limit another one."""
    cells, words, days = re.split(r"(?<=[.;…]) (?=[A-Z…])", line["text"]), _words(answer), set(dates(answer))
    for i, cell in enumerate(cells):
        begins = DAY_FIRST.match(cell)
        if len(cells) > 1 and begins and set(dates(cell)) & days and not (_given(cell) - _given(begins[0])) & _given(answer) - {"unlimited"} and not LEANS.search(cell[begins.end() :]):
            if any(_given(answer) & _given(x) - set(dates(answer)) - {"unlimited"} and not NOT_FROM_THAT_DAY.search(x) for j, x in enumerate(cells) if j != i):  # another one gives the figure
                cells[i] = f"{begins[0].strip()} …"
        elif len(cell.split()) > MOST_OF_A_LINE:
            clauses = re.split(r"(?<=[;,]) (?=(?:and|but|while|which|so|or) )|(?<=;) ", cell)
            kept = [j for j, x in enumerate(clauses) if j == 0 or _given(x) & _given(answer) or len(words & _words(x)) > 1 or LIMITS.search(x)]
            cells[i] = _joined(clauses, kept)
    return line | {"text": re.sub(r"…(?: …)+", "…", " ".join(cells))}


def _only_what_decides(text: str, said: str) -> str:
    """A line of the page cut to the sentence that gives the figure, with a mark where the others were. For a letter that is too long with the whole line, because nobody reads that one.
    The first cell of a row stays, and so does a sentence that limits the one before it, and one with a condition if the words name one. Without a figure it is the sentence that shares the most with them.
    What holds for people from before a day stays as well: the reader may be one of them, and then a letter that is a little too long is the smaller fault."""
    cells = re.split(r"(?<=[.;…]) (?=[A-Z…])", text)
    needs, words, row = _given(said) & _given(text), _words(said), re.match(r"[^:.]{1,60}: ", cells[0])
    kept, best = {0} if row and len(cells) > 2 else set(), sorted(range(len(cells)), key=lambda i: (-len(needs & _given(cells[i])), -len(words & _words(cells[i])), i))
    for i in best:
        if not kept - {0} and not needs or needs & _given(cells[i]) - set().union(*(_given(cells[j]) for j in kept)):
            kept.add(i)
    if IF.search(said) and not any(IF.search(cells[i]) for i in kept):
        kept |= set([i for i in best if IF.search(cells[i])][:1])
    kept |= {i for i, cell in enumerate(cells) if i - 1 in kept and (re.match(r"(?:This|That|These|Those|It|They|Both)\b", cell) and LEANS.search(cell) or not row and (OLD_TERMS.search(cell) or re.search(rf"\bbefore (?:{DATE.pattern})", cell, re.I)))}
    return re.sub(r"…(?: …)+", "…", _joined(cells, sorted(kept))) if kept else text


def cut_to(line: dict, sentence: str) -> dict:
    """The line with this one of its sentences, and a mark where the others were."""
    before, found, after = line["text"].partition(sentence.removeprefix(f"{line['under']}: "))
    return line | {"text": " ".join([*(["…"] if before.strip() else []), found, *(["…"] if after.strip() else [])])} if found else line


def _size(lines: list[dict]) -> int:
    return sum(len(x["text"].split()) for x in lines)


def _shown(said: str, lines: list[dict], question: str, pages: Pages | None) -> list[tuple[dict, str]]:
    """The lines that a letter shows for these words, each with as much of its text as the words need, in the order of the proof: one line, or two if they are shorter together or if one is not enough.
    The gate reads every choice: a line may only be cut if what is left still bears the words, or if the whole of it does not either."""
    lines = list({x["text"]: x for x in reversed(lines)}.values())[::-1]
    best, bears = _nearest(said, lines), lambda some: _bare(said, some, question, pages)
    forms = {i: _forms(lines[i], said) for i in best}
    chosen = next(({i: x} for i in best for x in forms[i] if bears([x])), None)  # the nearest line, and not the shortest one
    if chosen is None or _size([*chosen.values()]) > MOST_OF_A_LINE:
        pairs = sorted(({i: x, j: y} for i, j in combinations(best[:6], 2) for x, y in product(forms[i], forms[j])), key=lambda p: _size([*p.values()]))
        chosen = next((p for p in pairs if (chosen is None or _size([*p.values()]) < _size([*chosen.values()])) and bears([p[i] for i in sorted(p)])), chosen)  # the shortest is tried first, because the gate takes its time
    if chosen is None:  # more than two would be needed. What is cut may then hold nothing that the words give
        whole = lambda i: next(x for x in forms[i] if _given(said) & _given(lines[i]["text"]) <= _given(x["text"]))  # noqa: E731
        chosen = {i: whole(i) for i in best[:2]}
    return [(lines[i], chosen[i]["text"]) for i in sorted(chosen)]


def _forms(line: dict, said: str) -> list[dict]:
    """The line in three lengths, the shortest first."""
    return list({x["text"]: x for x in (_tighter(excerpt(line, said), said), excerpt(line, said), line)}.values())


def _one(said: str, shown: list[tuple[dict, str]], leave: set = frozenset()) -> list[tuple[dict, str]]:
    """Of two lines the one that decides, if it gives all figures and days of the answer. The other one was there for a word such as "throttling". leave: what may go without a line."""
    needs = _given(said) - leave
    for i in _nearest(said, [line for line, _ in shown]):
        if IF.search(said) and any(IF.search(text) for j, (_, text) in enumerate(shown) if j != i) and not IF.search(shown[i][1]):
            continue  # the other line holds the condition that the answer names
        if fits := [x["text"] for x in _forms(shown[i][0], said) if needs <= _given(x["text"]) and _size([x]) <= sum(len(text.split()) for _, text in shown)]:
            return [(shown[i][0], fits[0])]
    return shown


def _proves(news: str, line: dict, text: str, question: str, pages: Pages | None) -> bool:
    return _bare(news, [line | {"text": text}], question, pages) and _figures(news) <= _figures(text)


def _line_with(news: str, shown: list[tuple[dict, str]], lines: list[dict], question: str, pages: Pages | None) -> list[tuple[dict, str]]:
    """The line that bears out what is new in the answer by itself, cut to that: one of those that are shown anyway, or else any.
    A letter without it proves something else: the trial's $5 in place of the monthly $5."""
    if not news:
        return []
    others = ((lines[i], x["text"]) for i in _nearest(news, lines) for x in _forms(lines[i], news))
    return next(([(line, text)] for line, text in (*shown, *others) if _proves(news, line, text, question, pages)), [])


def _with_the_news(shown: list[tuple[dict, str]], news: list[tuple[dict, str]], core: str, most: int = 2) -> list[tuple[dict, str]]:
    """The lines of a letter with the one that holds the new figure among them, in place of the one that says least."""
    if not news or news[0] in shown:
        return shown
    others = [x for x in shown if x[0]["text"] != news[0][0]["text"]]
    kept = [others[i] for i in _nearest(core, [line for line, _ in others])[: most - 1]] if others else []
    return [*news, *kept]


def _by_its_name(told: str, lines: list[dict], pages: Pages | None, unsaid: str = "") -> list[tuple[dict, str]]:
    """The line of the proof that calls a setting or a command of the old answer replaced, cut to that sentence. It holds no figure of the answer, so nothing else would show it.
    Or else the row of a setting that only the sentence of the program speaks of."""
    out = [(x, excerpt(x, unsaid)["text"]) for name in re.findall(SETTING, unsaid) for x in lines if name in x["text"]]
    for name, _ in dropped(told, ever_before(pages), lines_of(pages), pages.names) if pages else ():
        if line := next((x for x in lines if name in x["text"]), None):
            every = re.split(r"(?<=[.;]) (?=[A-Z])", line["text"])
            at = next((i for i, x in enumerate(every) if name in x), 0)
            out.insert(0, (line, _joined(every, sorted({0, at}) if line.get("row") else [at])))
    return out[:1]


def in_words(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def day_they_were_read(lines: list[dict], pages: Pages, published: str) -> str:
    """A page that was down when this version was made stands there as its last copy, and a letter names the day of that copy."""
    read = pages.read_on(lines)
    return published if read == pages.day else in_words(read)


def _page(shown: list[tuple[dict, str]], on: str, pages: Pages | None) -> list[str]:
    """The paragraphs that show what the page says."""
    if not shown:
        return []
    on = day_they_were_read([line for line, _ in shown], pages, on) if pages else on  # by the lines it shows, and not by one that stays in the proof
    return [f"The page, as it stood on {on}, says:", quoted(_named(shown))]


def _on_one_page(shown: list[tuple[dict, str]], pages: Pages | None) -> list[tuple[dict, str]]:
    """Pages repeat each other. If the page of one line holds the other one as well, the letter needs one address, and no names of pages."""
    if not pages or len({line["page"] for line, _ in shown}) < 2:
        return shown
    every = pages.statements()
    for page in dict.fromkeys(line["page"] for line, _ in shown):
        there = [next((s.line() for s in every if s.page == page and s.text == line["text"]), None) for line, _ in shown]
        if all(there):
            return [(line, text) for line, (_, text) in zip(there, shown, strict=True)]
    return shown


def _named(shown: list[tuple[dict, str]]) -> list[dict]:
    """The lines as they are quoted. If they are from one page, the address below names it. The heading stays: a figure means little without it."""
    alone = len({line["page"] for line, _ in shown}) == 1
    said = [line | {"text": text, "under": _heading(line["under"])} for line, text in shown]
    return [x | {"page": "", "under": "" if x["under"] == x["page"] else x["under"]} for x in said] if alone else said


def _heading(under: str) -> str:
    """The headings above a line from the last one that is no slogan: "Pay less. We only charge you for what you use. / Free" is "Free"."""
    named = under.split(" / ")
    slogans = [i for i, x in enumerate(named) if re.search(r"[.!](?: |$)", x) and len(x.split()) > 5]
    return " / ".join(named[slogans[-1] + 1 :]) if slogans else under


def _look(lines: list[dict], pages: Pages | None, most: int = 1) -> list[str]:
    """Where the person can read it: the page that the first of these lines stands on, or all that were read if nobody knows which. A first answer names the pages of both of its lines."""
    if not pages:
        return []
    known = addresses(pages.folder, pages.version) if (pages.folder / "service.json").is_file() else {}
    on = [[x["page"]] if x["page"] in known else [p for p in _with_the_same(x, pages) if p in known] if known else [] for x in lines]  # service.json may not say where the page of a line is. Another one may hold the same
    there = [max(those, key=lambda page: sum(page in x for x in on)) for those in on if those]  # if several do, the one with the other line as well
    where = list(dict.fromkeys(known[page] for page in there))[:most]
    return [f"{LOOK}{' and '.join(where or pages.where)}"] if where or pages.where else []


def _with_the_same(line: dict, pages: Pages) -> list[str]:
    """The other pages with a line that says all this one says: every sentence of it, or every cell of a row for the same name."""
    first, *cells = [x.strip(" .") for x in re.split(r"…|(?<=[.;]) (?=[A-Z])", line["text"]) if x.strip(" .…")]
    named = first.partition(": ")[2] if cells and line.get("row") else first  # "Plan: Pro" is "User type: Pro (authenticated)" on the next page
    return [s.page for s in pages.statements() if s.page != line["page"] and all(re.search(rf"(?<!\w){re.escape(x)}(?!\w)", s.text) for x in (named, *cells) if x)]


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


def no_longer_named(names: Sequence[str]) -> str:
    """What stands behind an answer if the old one named something that is on no page any more. No line could bear that out, and this program has read them all."""
    return f"The pages no longer name {' and '.join(filter(None, [', '.join(names[:-1]), names[-1]]))}." if names else ""


def told(answer: str, lines: list[dict], on: str, part: str = "", checked: str = CHECKED, pages: Pages | None = None, question: str = "", left: Sequence[str] = (), unnamed: str = "", unsaid: str = "") -> str:
    """What a visitor reads: the answer, and the lines it stands on, copied by this program. part: the only words of it that were checked. left: what they asked as well, and the pages leave open.
    unnamed: see no_longer_named(). unsaid: see left_unsaid()."""
    shown = _on_one_page(_shown(part or answer, lines, question, pages), pages)
    if part:
        checked = f'Only this part of the answer was checked: "{brief(part)}" A program compared every amount in it with these lines. That says nothing about the rest.'
    return "\n\n".join([" ".join(filter(None, [unsaid, answer, unnamed])), *_page(shown, on, pages), *still_open(left, pages), *_look([line for line, _ in shown], pages, 2), checked, *ask(pages)])


def _read_then(lines: list[dict], pages: Pages | None) -> tuple[list[str], tuple[str, ...]]:
    """Every line that an old answer may repeat, of that day and of today, with the contact of the service, and the addresses of the pages."""
    return [*(x["text"] for x in lines), *((*map(str, pages.statements()), pages.contact) if pages else ())], pages.where if pages else ()


def _then(answered: str, old: str, part: str, earlier: str, lines: list[dict], pages: Pages | None, now: str = "", question: str = "", whole: str = "", checked: str = "") -> str:
    """The day, and what the person read then. lines: what the page of that day said. now: the new answer, if there is one. Then only what it changes is quoted.
    part: the passages of the old answer that this is about, one on each line. whole: that answer, which shows their order and which of them stand side by side.
    checked: the same passages if they are all of the answer that matters. Then they are quoted by themselves only if one of them still holds."""
    page, own = _read_then(lines, pages)
    held = part or checked or old
    old, part, whole, checked = (without_traps(x, page, own) for x in (old, part, whole, checked))
    left = [x for line in (part or checked or old).split("\n") for x in SENTENCE.split(line) if re.search(r"\w", x)]
    went_with_it = held != (part or checked or old) and _speaks_against(left, lines, pages, question, now) == set()  # the outdated words stood in the sentence that nobody should repeat, and the others are true
    passages = [x for line in (part or checked).split("\n") for x in SENTENCE.split(line) if re.search(r"\w", x)]
    outdated = _outdated_of(passages, lines, pages, question, now)
    if part or len(outdated) < len(passages):
        part, said = part or checked, in_pieces(outdated, whole or part or old, page)
    else:
        every = brief(old, 10_000, page)
        said = brief(_changed_by(now, every, lines, pages, question), page=page) if now and every else brief(old, page=page)  # first what changed, or a long answer loses that
    if went_with_it or not re.search(r"\w", said):  # it held something that nobody should repeat. The name of a setting says at least what this is about
        about = list(dict.fromkeys(re.findall(SETTING, part or old)))[:2]
        return f"On {answered} I gave you an answer{f' about {" and ".join(about)}' if about else ''}."
    again = earlier in ("told", "both", TAKEN_AFTER_ALL)
    how = (CORRECTED_BEFORE if again else "told you") + (", in part" if part else "")
    return f'On {answered} I {how}: "{said}"'


def _plain(lines: list[dict]) -> list[str]:
    return [str(Statement(x["page"], x["under"], x["text"])) for x in lines]


def _speaks_against(passages: list[str], gone: list[dict], pages: Pages | None, question: str, now: str = "") -> set[int] | None:
    """Which of the passages the pages of today do not bear out, or the new answer speaks against. None without pages.
    A way that the pages have opened or closed since then counts only if the new answer says so too. Else the letter would leave the person without one."""
    if not (today := lines_of(pages)):
        return None
    passages, told = [x.strip("… ") for x in passages], ways(now, pages.names)  # with the mark before it, a sentence of the page is not found there word for word
    out = set(out_of_date(passages, _plain(gone), today, question, pages.names, ever_before(pages)))
    out |= {i for i, x in enumerate(passages) if any(plan in told for plan in ways(x, pages.names)) and turned_round(x, today, pages.names)}
    return out | {i for i, x in enumerate(passages) if now and clash(without_held_defaults(x, today), [now], question, pages.names, today)}  # "100 pulls" on the free plan, beside a new answer with 200, because the page has a 100 for others


def _outdated_of(passages: list[str], gone: list[dict], pages: Pages | None, question: str, now: str = "") -> list[str]:
    """Those of the passages that do not hold any more. All of them if that cannot be read off the pages."""
    out = _speaks_against(passages, gone, pages, question, now) if len(passages) > 1 else None
    return [x for i, x in enumerate(passages) if i in out] if out else passages


def _ended(passage: str, mark: str) -> str:
    """The passage with a full stop, or with the mark that stood behind it in the answer. Without one the next words of the letter ran into it."""
    return passage if passage[-1] in ".!?…" else passage.rstrip(",;:") + (mark if mark in ("!", "?") else ".")


def in_pieces(passages: list[str], whole: str, page: list[str] | None = None, most: int = MOST_WORDS) -> str:
    """Passages of an old answer as one quotation, in the order in which they stood there.
    Two that stand side by side stay in one piece, and a mark parts the others. If they are too long together, those without a figure go first. page: see brief()."""
    plain = lambda text: " ".join(re.sub(r"[*`]|(?<!\w)_(?!_)|(?<!_)_(?!\w)", "", text).split())  # noqa: E731  the "_" in SERVER_WORKER_AMOUNT is a part of its name
    text, spots = "\n".join(map(plain, NEW_ITEM.split(whole))), []
    flat = text.replace("\n", " ")  # a passage may have been copied over the end of a paragraph
    for said in filter(None, map(plain, passages)):
        whole_words = re.search(rf"(?<!\w){re.escape(said)}(?!\w)", flat, re.I)
        if (at := whole_words.start() if whole_words else flat.lower().find(said.lower())) >= 0:
            start, end = widened(text, at, at + len(said))
            spots.append((start, end, flat[start:end]))
        else:
            spots.append((len(text) + len(spots), 0, said))
    pieces: list[tuple[int, int, str]] = []
    for start, end, said in sorted(spots):
        between = text[pieces[-1][1] : start] if pieces and end and pieces[-1][1] else None
        if between is not None and re.fullmatch(r"[\s.!?]*", between) and ("\n" not in between or re.search(r"[.!?:]\s*$", text[:start])):
            pieces[-1] = (pieces[-1][0], max(end, pieces[-1][1]), flat[pieces[-1][0] : max(end, pieces[-1][1])])
        elif not (pieces and end and end <= pieces[-1][1]):
            pieces.append((start, end, said))
    said = [x for _, end, words in pieces if (x := brief(_ended(words, text[end : end + 1] if end else ""), 10_000, page))]
    kept: list[int] = []
    for i in sorted(range(len(said)), key=lambda i: (not numbers(said[i]), i)):
        if sum(len(said[j].split()) for j in [*kept, i]) <= most:
            kept.append(i)
    return " … ".join(said[i] for i in sorted(kept)) if kept else brief(said[0], most) if said else ""


def _changed_by(now: str, old: str, gone: list[dict], pages: Pages | None, question: str) -> str:
    """The sentences of an old answer that the pages of today do not bear out, because the letter calls them wrong or out of date. All of it if every sentence still stands. The "Yes." before them stays, because the new answer may turn it round.
    Without pages, those with a figure, a day, a rate or a limit that the new answer does not give."""
    every = SENTENCE.split(old)
    if lines_of(pages):
        some = _outdated_of(every, gone, pages, question, now)
        out = [i for i, x in enumerate(every) if x in some] if len(some) < len(every) else []
    else:
        out = [i for i, x in enumerate(every) if _given(x) - _given(now)]
    kept = sorted({*out, *([0] if re.fullmatch(r"(?:Yes|No)[.!]", every[0]) else [])}) if out else [*range(len(every))]
    return re.sub(r"…(?: …)+", "…", _joined(every, kept))


KNOWN = _words("page pages says said told give gives given figure figures start started moved date changed instead rather than just from gone states stated longer limit that this those these does there with were have")
SAYS_GONE = re.compile(rf"{LEFT_OUT.pattern}|\b(?:no longer|gone|dropped)\b", re.I)


def _adds(note: str, old: str, answer: str, question: str, pages: Pages | None, gone: list[dict] | None = None) -> bool:
    """Does the note on what changed say anything that the old answer and the new one do not say already? A figure that is gone, with none in its place, is such a thing."""
    both = f"{old} {answer}"
    days = [x for x in dates(note) if not any(all(a in ("", b) for a, b in zip(x, y, strict=True)) for y in dates(both))]  # "from March 1 to April 1, 2025" names the year once
    if days or numbers(DATE.sub(" ", note)) - numbers(DATE.sub(" ", both)) or {x.lower() for x in IF.findall(note)} - {x.lower() for x in IF.findall(answer)}:
        return True
    if _dropped(old, answer, pages, gone):
        return True
    return bool(_words(note) - _words(f"{both} {question}") - KNOWN)


def _dropped(old: str, answer: str, pages: Pages | None, gone: list[dict] | None = None) -> list[str]:
    """The figures that no page gives any more, with none in their place and no word about that in the answer. gone: the lines that the page has no more. A figure that none of them gave never stood on the page."""
    lines = None if gone is None else [str(Statement(x["page"], x["under"], x["text"])) for x in gone]
    today = lines_of(pages)
    return [] if LEFT_OUT.search(answer) else [x for x in without_another(without_held_defaults(old, today), answer, today, pages.names if pages else None, lines) if not as_default(x, answer)]


def length(letter: str) -> int:
    """Its words, without the old answer that it quotes."""
    old = TOLD.search(letter)
    return sum(word != ">" for word in (letter.replace(old[1], "", 1) if old and old[1] else letter).split())


def _signed(parts: list[str], pages: Pages | None) -> str:
    """The letter with the greeting and the signature that service.json names. Without them nothing stands there."""
    return "\n\n".join([*filter(None, [pages.greeting if pages else ""]), *parts, *filter(None, [pages.signature if pages else ""])])


def _short_enough(ways: Iterable[str]) -> str:
    """The first of these letters that is short enough, or the shortest. They say the same with less and less around it."""
    ways = list(ways)
    return next((x for x in ways if length(x) <= MOST_OF_A_LETTER), min(ways, key=length))


def corrected(said: Said, old_lines: list[dict], answered: str, on: str, was_wrong: bool = False, before_the_pages: bool = False, earlier: str = "", part: str = "", figures_stand: bool = False,
              old: str = "", pages: Pages | None = None, question: str = "", whole: str = "", checked: str = "", unnamed: str = "", unsaid: str = "") -> str:  # fmt: skip
    """old: what the person last read from us. old_lines: what the page said then, and says no more. Without them nobody says that the page changed.
    before_the_pages: the lines are from a later page than the answer, so we cannot say that it was wrong then.
    earlier: "told" if this person already got a correction of the answer, "quiet" if it was corrected without telling them, "both" if first the one and then the other, TAKEN if the last letter had no better answer, TAKEN_AFTER_ALL if that letter took a correction back.
    part: the passages of a longer answer that this is about, one on each line, and whole: that answer, if it is the one they hold. They hold all of it, so what it wanted of them is looked for in all of it. checked: see _then().
    figures_stand: the page still says what they were told, so it is not called out of date. unnamed: see no_longer_named(). unsaid: see left_unsaid()."""
    answer, note = said.result.answer.strip(), said.result.changed.strip()
    fresh = numbers(DATE.sub(" ", answer)) - numbers(old)  # with a new figure beside it, the old one is out of date
    silent = not fresh and (LEFT_OUT.search(answer) or LEFT_OUT.search(note))
    if earlier in (TAKEN, TAKEN_AFTER_ALL):
        verdict, label, note = "Later I took that back and had no better answer. The pages give one now.", "", ""
    elif earlier in ("quiet", "both") and old:  # it was corrected since, and nobody told them. What the page said in between is no news to them, and no fault of the page
        verdict, label, note = "That does not match the page today, and I am sorry.", "", ""
    elif was_wrong:
        verdict, label = ("That does not match the page, and I am sorry.", "What differs: ") if before_the_pages else ("That was wrong, and I am sorry.", "What was wrong: ")
    elif figures_stand:
        verdict, label = f"{NOW}.", "What is different: "
    elif not old_lines:
        verdict, label = "That was not good enough, and I am sorry.", "What is different: "
    elif silent or unnamed and not (fresh or unsaid):  # a page that falls silent does not make an answer wrong
        verdict, label = "The page no longer says that, and I am sorry.", "What changed: "
    else:
        verdict, label = "That is out of date, and I am sorry.", "What changed: "
    if old_lines and pages and not (was_wrong or figures_stand or earlier in ("quiet", "both")) and (gone := [x for x in _dropped(part or old, answer, pages, old_lines) if not (SAYS_GONE.search(note) and numbers(x) <= numbers(note))]):
        note = f"{note} The page no longer gives {' and '.join(gone)}.".strip()  # a model wrote the note, or nobody did. A sentence on another thing does not tell the person that their figure is gone
    begin, core = f"{_then(answered, old, part, earlier, old_lines, pages, answer, question, whole, checked)} {verdict}{not_meant(whole or part or old, *_read_then(old_lines, pages))}", _core(answer)
    notes = [f"{label}{note}"] if note and _adds(note, part or old, answer, question, pages) else []
    two = _shown(core, said.lines, question, pages)
    two = _one(core, two) if len(two) > 1 else two
    fact = what_is_new(answer, part or old, pages.names if pages else None)
    news = _line_with(fact, two, said.lines, question, pages)
    two, by_name = _with_the_news(two, news, core), _by_its_name(part or old, said.lines, pages, unsaid)
    and_that = lambda shown: [*shown, *(x for x in by_name if x[0]["text"] not in [line["text"] for line, _ in shown])]  # noqa: E731
    last = by_name if unsaid and by_name else news or [two[i] for i in _nearest(core, [line for line, _ in two])[:1]]  # what stays if there is room for one line only: the row that the first sentence of the letter speaks of
    decides = last[0][0]["text"] if last else ""
    figure = not (part or old) or has_amount(part or old, pages.names if pages else None) or numbers(DATE.sub(" ", part or old))
    elsewhere = " Another page may still give the figure." if silent and figure and old_lines and not was_wrong else ""

    def written(shown: list[tuple[dict, str]], bare: bool = False) -> str:
        """bare: without the heading above the line, and with the shorter excuse."""
        shown = [(line | {"under": line["page"]}, text) for line, text in _on_one_page(shown, pages)] if bare else _on_one_page(shown, pages)
        look = _look([line | {"text": text} for line, text in sorted(shown, key=lambda x: x[0]["text"] != decides)], pages)
        return _signed([begin.replace(", and I am sorry.", ". I am sorry.") if bare else begin, " ".join(filter(None, [unsaid, answer, unnamed])), *notes, *_page(shown, on, pages), *still_open(() if part else said.left, pages), *look, SENT + elsewhere, *ask(pages)], pages)

    one = _with_the_news(_one(core, two, set() if numbers(DATE.sub(" ", core)) else rates(core)), news, core, 1)  # the line that says "unlimited" need not say that there is no limit per hour either
    cut = lambda shown: [(line, _only_what_decides(text, unsaid if unsaid and (line, text) in by_name else f"{core} {fact}" if (line, text) in news else core)) for line, text in shown]  # noqa: E731
    return _short_enough([written(and_that(two)), written(and_that(one)), written(last), written(last, bare=True), written(and_that(cut(two))), written(and_that(cut(one))), written(cut(last)), written(cut(last), bare=True)])


def _can_stand_alone(text: str) -> bool:
    """A rule that a letter shows by itself. Not if it goes on about a sentence that was cut off, and not if it is a whole list of them."""
    return len(text.split()) <= MOST_OF_A_LINE and not re.match(r"… (?:This|That|These|Those|It|They|Both)\b", text)


def withdrawn(old: str, lines: list[dict], answered: str, on: str, was_wrong: bool = False, earlier: str = "", part: bool = False, then: str = "", pages: Pages | None = None, question: str = "",
              lost: list[str] = (), still: list[dict] = (), about: list[dict] = (), whole: str = "", checked: str = "") -> str:  # fmt: skip
    """For an answer the page no longer bears out, when I found nothing on it that says what holds now. No model wrote a word of it.
    old: what the person last read from us, or the part of it that is gone. lines: what the page said, or says if the answer was wrong. earlier: see corrected(). then: the day of the page that held the lines.
    lost, still: the figures of the answer that are gone, and the lines of today that still give the others. about: what the page says about the thing that has no figure any more, already cut to that."""
    begin, rely, shorter = _then(answered, old, old if part else "", earlier, lines, pages, question=question, whole=whole, checked=checked), f"{NOT_ANY_MORE}{'that part' if part else 'it'}.", None
    rely += (trap := not_meant(whole or old, *_read_then(lines, pages)))
    if not lines:
        said = [f"{begin} A person has read it since and says that it is not right. I am sorry. {rely}", f"The pages I have of {on} do not settle your question, so I have no better answer."]
    elif was_wrong:
        shown = _on_one_page(_shown(old, lines, question, pages), pages)
        said, shorter = ([f"{begin} That does not match the page, and I am sorry. {rely}", *_page(some, on, pages), "That does not settle your question, so I have no better answer."] for some in (shown, [(line, _only_what_decides(text, old)) for line, text in shown]))
    else:
        once = earlier not in ("quiet", "both") and said_so(old, _plain(lines), pages.names if pages else None)
        gone = f"The page {f'of {then}' if then else 'once'} said so. The pages I have of {on} no longer do" if once else f"The pages I have of {on} do not say so"
        found = "no other figure for it on them" if has_amount(old, pages.names if pages else None) else "nothing on them about what holds now"  # what I found, and not what they say
        said = [f"{begin} I can no longer stand behind that, and I am sorry. {rely}", f"{gone}, and I found {found}."]
        if lost and still:  # nobody has to give up what the page still says
            said[0] = f"{begin} I can no longer stand behind {' and '.join(lost)}, and I am sorry. {NOT_ANY_MORE}that part.{trap}"
    holds = [] if not lines or was_wrong else [(x, _tighter(excerpt(x, old), old)["text"]) for x in (still if lost else ())][:2]
    rules = [] if not lines or was_wrong or len(holds) > 1 else [(x, x["text"]) for x in about if _can_stand_alone(x["text"])][:1]

    def written(shown: list[tuple[dict, str]], said: list[str] = said) -> str:
        shown = _on_one_page(shown, pages)
        look = _look([line for line, _ in shown][::-1] or lines, pages)
        named, now = _named(shown) if look else [line | {"text": text} for line, text in shown], []
        for what, some in ((STILL_SAY, named[: len(named) - len(rules)]), (SAY_ABOUT_IT, named[len(named) - len(rules) :])):
            now += [f"{what}:", quoted(some)] if some else []
        return _signed([*said, *now, *look, SENT, *ask(pages, instead=True)], pages)

    every = [*holds, *rules]
    return _short_enough((written(every), written(every[-1:]), *(written([(line, _only_what_decides(text, old)) for line, text in some], shorter or said) for some in (every, every[-1:]))))


def by_script(letter: str) -> str:
    """The same letter if the script of a recorded run approved it: no person did."""
    return letter.replace("and a person approved this message.", "and this recording's script approved it.").replace(SENT, SCRIPTED)


def answer_in(body: str) -> str:
    """The answer inside a stored message, without the lines and the frame around it. Of an answer taken back it is the old one, which is all the person has."""
    parts = re.split(r"\n\nThe page, as (?:it stood|published) on ", body)[0].split("\n\n")
    parts = parts[: next((i for i, p in enumerate(parts) if i and p.startswith(OURS)), len(parts))]  # a letter that quotes no page ends in them as well
    if len(parts) > 1 and len(parts[0].split()) < 10 and BEGINS.match(parts[1]):
        parts = parts[1:]  # the greeting of the service
    if begins := TOLD.match(parts[0]):
        return begins[1] if NOT_ANY_MORE in parts[0] else "\n\n".join(p for p in parts[1:] if not p.startswith(NOTES))
    if parts[0].startswith("On ") and NOT_ANY_MORE in parts[0]:
        return ""  # taken back, and the old answer held nothing that we may repeat
    if re.fullmatch(r"On \d{1,2} \w+ \d{4} I gave you an answer that needs correcting\.", parts[0]):  # a person wrote the rest, see by_person.py
        return "\n\n".join(parts[1:])
    # Older letters. They are in the ledgers people have
    if re.match(r"On .*:$", parts[0]) and NOT_ANY_MORE in body and len(parts) > 1:  # taken back, with the old answer as a quote
        return "\n".join(line.removeprefix(">").strip() for line in parts[1].split("\n"))
    if parts[0].startswith("On ") and parts[0].endswith(("is out of date.", "is no longer borne out by the page.", "was wrong.", "does not match the page.", "was not good enough.", "about that now.", "now says more about it.", "I am sorry.", "The pages give one now.", NOT_MEANT)):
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
