"""What changed, in words the program can vouch for. The names, the releases and the signatures come from the lab. The agent may add one sentence,
and only if every name in it stands in the source that was read and it claims nothing that reading cannot show."""
from __future__ import annotations

import re
from collections.abc import Iterable

from .lab import Lab, LabError
from .snippets import answer_imports, imports

Pairs = list[tuple[str, str]]

# Nothing we read shows any of this. Such a sentence is a guess, however likely it sounds.
GUESS = re.compile(r"""\b(?:fast\w*|slow\w*|speed\w*|perform\w*|efficien\w*|latenc\w*|(?:less|more|lower|higher)\s(?:\w+\s)?memory|memory\s(?:use|usage|leaks?)|better|best|improv\w*|reliab\w*|robust\w*|stable|stabil\w*
    |accura\w*|quality|safe\w*|secur\w*|cheap\w*|costs?|modern|powerful|easier|simpler|cleaner|recommend\w*|because|caus(?:e|es|ed|ing)|reasons?|due\sto|why|root|bugs?|issues?|problems?|errors?|\w+Error|mismatch\w*|fail\w*|what\skeeps|(?:did|could|can)\snot\sfind|fix\w*|solv\w*
    |prevent\w*|avoid\w*|guarantee\w*|always|never|fully|exactly|equivalent|identical|drop-in|same\s(?:as|behaviou?r|results?|way)
    |remember\w*|restarts?|automatic\w*|by\s(?:it|them)sel(?:f|ves)|on\s(?:its|their)\sown|for\syou|by\sdefault|every\w*|all|any\w*|nothing|free|private\w*|leaves?|stays?|works?\s(?:with|across)|supports?|validates?|retr(?:y|ies)|needs\sno)\b""", re.I | re.X)  # fmt: skip
# The one sentence beside a repair says what to do. What the library then does with it is a claim, and nobody tested that.
DO = r"(?:pass|give|call|use|set|create|make|build|import|await|run|put|add|wrap|replace|read|get|take|move|keep|write|define|choose|supply|provide|start|hand|name|load|convert|turn|change|remove|bind|invoke|attach|configure|print|save|switch|access|loop)"
TELLS_THEM = re.compile(rf"(?:(?:To|For|With|In|After|Before|When|If)\b[^,]*,\s*|(?:Now|Then|Instead),?\s+)?(?:you\s+(?:now\s+|then\s+|also\s+)*(?:(?:must|have\sto|need\sto|can|should)\s+(?:now\s+)?)?)?{DO}\b", re.I)
AND_IT = re.compile(r"\b(?:which|so\s(?:that|it|the|you)|and\sit|it\s(?:will|now|then|also)|this\s\w+s)\b", re.I)
GONE = re.compile(r"\b(?:no longer|not (?:there|available|exported|importable) any ?more|gone|removed|dropped|deprecated|do(?:es)? not exist|replaced|renamed|moved|has no|have no|there is no|without a replacement|discontinued)\b", re.I)
NAME = re.compile(r"[A-Za-z_]\w*(?:\.\w+)*")
NUMBER = re.compile(r"(?<![\w.])\d[\d.,]*\b")


def sentences(text: str) -> list[str]:
    """Split where a sentence ends, and not inside `langchain.agents`."""
    parts, kept = re.split(r"(?<=[.!?])\s+(?=[A-Z`])", " ".join(text.split())), []
    for part in parts:
        if kept and kept[-1].count("`") % 2:
            kept[-1] += " " + part
        elif part:
            kept.append(part)
    return kept


def names_in_words(sentence: str) -> list[str]:
    """What it names from code: anything in backticks, dotted paths, CamelCase, snake_case, and a word with () or = after it."""
    marked = [n for part in re.findall(r"`([^`]+)`", sentence) for n in NAME.findall(re.sub(r"'[^']*'|\"[^\"]*\"", " ", part))]
    plain = re.sub(r"`[^`]*`", " ", sentence)
    marked += re.findall(r"\b(?:[A-Za-z_]\w*\.)+[A-Za-z_]\w*|\b[a-z]\w*_\w+|\b[A-Z][a-z0-9]+[A-Z]\w*|\b[A-Z]{2,}[a-z]\w*|\b[A-Za-z_]\w+(?=\(|=)", plain)
    return [n for n in dict.fromkeys(marked) if n not in ("None", "True", "False", "e.g", "i.e")]


def cannot_say(sentence: str, read: str, gone: Pairs, code: str = "") -> str:
    """Why this sentence of the agent's is not sent, for the desk. "" if every part of it can be checked. read is all source that was read, and the code that ran.
    code is given for the sentence beside a repair: that one has to say what to do, with names from the very code that ran."""
    names, words = names_in_words(sentence), re.sub(r"`[^`]*`", " ", sentence)
    removed = {n for _, n in gone} | {m for m, _ in gone}
    has = lambda name: name in removed or all(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", read) for p in name.split("."))  # noqa: E731
    if guess := GUESS.search(words):
        return f"it says {guess[0]!r}, which reading the source cannot show"
    if not names:
        return "it names nothing from the code, so nothing in it could be checked"
    if missing := [n for n in names if not has(n)]:
        return f"it names {', '.join(missing[:3])}, which stands in nothing that was read"
    if made_up := [k for k in re.findall(r"\b([A-Za-z_]\w*)=(?!=)", sentence) if not re.search(rf"(?<!\w){re.escape(k)}\s*[:=]", read)]:
        return f"it sets {made_up[0]}, and nothing that was read takes an argument of that name"
    if GONE.search(words) and (there := [n for n in names if n not in removed]):
        return f"it says that something is gone or replaced, and nobody checked that for {', '.join(there[:3])}"
    if loose := [n for n in NUMBER.findall(sentence) if not re.search(rf"(?<![\w.]){re.escape(n.strip('.,'))}(?![\w]|\.\d)", read)]:
        return f"it gives the number {loose[0]}, which stands in nothing that was read"
    if code and (not TELLS_THEM.match(sentence) or AND_IT.search(words)):
        return "it says more than what to do, and nobody tested that"
    if code and (unused := [n for n in names if n not in removed and not all(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", code) for p in n.split("."))]):
        return f"it names {', '.join(unused[:3])}, which the code does not use"
    return "it is longer than one short sentence" if len(sentence.split()) > 35 else ""


def sift(text: str, read: str, gone: Pairs, most: int = 1, code: str = "") -> tuple[str, list[str]]:
    """(what may be sent, what was left out and why). code: see cannot_say()"""
    kept, out = [], []
    for sentence in sentences(text):
        why = cannot_say(sentence, read, gone, code) or ("" if len(kept) < most else "one sentence of the agent is the most")
        if why:
            out.append(f'"{sentence[:240]}" Left out: {why}.')
        else:
            kept.append(sentence)
    return " ".join(kept), out


def listed(names: Iterable[str]) -> str:
    quoted = [f"`{n}`" for n in dict.fromkeys(names)]
    if len(quoted) > 4:
        quoted = [*quoted[:3], f"{len(quoted) - 3} more"]
    return " and ".join([", ".join(quoted[:-1]), quoted[-1]]) if len(quoted) > 1 else "".join(quoted)


def _by_module(pairs: Pairs) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for module, name in pairs:
        found.setdefault(module, []).append(name)
    return found


def refusals(fails: list[str], version: str, most: int = 2) -> list[str]:
    """What the release refuses in the old code, as sentences: "On 1.0.0, `llm.predict()` fails: `ChatOpenAI` has no `predict`." The line is left out: an answer may hold several pieces of code."""
    plain = list(dict.fromkeys(re.sub(r" on line \d+(:?)", lambda m: " fails:" if m[1] else "", f, count=1) for f in fails))
    return [f"On {version}, {f}." for f in plain[:most]]


def what_changed(gone: Pairs, code: str, old: str, before: Lab, after: Lab, fails: list[str] = ()) -> str:
    """A few short sentences: which name is gone since which release, which call fails, and what the code uses now. All of it was tried in the lab."""
    try:
        worked = {p for p, v in before.probe(gone).items() if v == "ok"} if gone else set()
    except LabError:
        worked = set()
    said = []
    if had := [p for p in gone if p in worked]:
        said.append(f"{_places(had)} worked on {before.version} and no longer {'do' if len(had) > 1 else 'does'}.")
    if never := [p for p in gone if p not in worked]:
        said.append(f"{_places(never)} {'do' if len(never) > 1 else 'does'} not work on {after.version}.")
    said += refusals(list(fails), after.version)
    new = [name for module, name in imports(code, after.roots) if name and (module, name) not in set(answer_imports(old, after.roots))]
    if new:  # from where is in the code, a few lines below
        said.append(f"{'The new' if gone or fails else 'This'} code uses {listed(new)}.")
    return " ".join(said)


def _places(pairs: Pairs, most: int = 2) -> str:
    """`A` and `B` from `lib.agents`, `C` from `lib.chains` and 3 more."""
    groups = list(_by_module(pairs).items())
    parts = [f"{listed(n for n in names if n)} from `{module}`" if any(names) else f"`{module}`" for module, names in groups[:most]]
    if more := sum(len(names) for _, names in groups[most:]):
        parts.append(f"{more} more")
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else parts[0]


def stands_on(code: str, old: str, after: Lab, most: int = 4) -> list[str]:
    """The signatures the new names have in this release, for the desk: this is what the repair rests on."""
    found = []
    for module, name in [p for p in imports(code, after.roots) if p[1] and p not in set(answer_imports(old, after.roots))][:most]:
        try:
            about = after.read(module, name, 700)
        except LabError:
            continue
        found.append(f"{module}:{name}{' '.join(str(about.get('signature', '')).split())[:400]}")
    return found
