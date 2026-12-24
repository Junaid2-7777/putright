"""The correction a person receives. Filled in from checked facts. Only the sentence about what changed comes from the agent, and it passes a gate.

A letter about code has the same parts as a letter about a page: the day, what the old answer was about, that we are sorry, what changed, the new code, and what was
tested and what was not, that a person approved it, and how to reach one. The words beside the code stay under 90, because nobody reads more before they paste."""
from __future__ import annotations

import ast
import re
from typing import TYPE_CHECKING

from .explain import listed, refusals
from .harm import UNKNOWN
from .letters import SENT, ask
from .moves import ADD_ON, Move
from .proof import less_safe
from .wording import runs_model_code

if TYPE_CHECKING:
    from .calls import Compared
    from .lab import Lab
    from .repair import Outcome


FORM = re.compile(r"(?:checked other resources|example code|describe the (?:bug|issue|problem)|question validation|bug description|system info|expected behaviou?r|steps to reproduce|i (?:have )?(?:searched|added a very))\b", re.I)  # a heading of an issue form is no question
PRIVATE = re.compile(r"\S@\S|(?=\w*\d)(?=\w*[A-Za-z])\w{16,}|\{['\"]")  # an address, something like a key, or a piece of a reply: a letter may be read by others than the one who asked


def topic(question: str) -> str:
    """What the person asked, in one short line, so that they know which answer is meant. Nothing if the first line is no sentence."""
    line = next((x.strip() for x in question.replace("\r", "").split("\n") if x.strip()), "")
    if re.search(r"```|^\s*(?:import|from|Traceback|[>|{<])|://", line) or len(re.findall(r"[^\W\d_]{2,}", line)) < 2:
        return ""
    words = re.sub(r"\s+", " ", re.sub(r"[`*#\[\]<>]", "", line)).replace('"', "'").strip(" .,:;")
    words = re.sub(r"^(?:bug|question|issue|feature(?: request)?|documentation|docs?)\s*:\s*", "", words, flags=re.I)  # the label of an issue form
    if FORM.match(words) or PRIVATE.search(words) or len(re.findall(r"[^\W\d_]{2,}", words)) < 2:
        return ""
    return words if len(words) <= 48 else f"{re.sub(r"\s'[^']*$", '', words[:46].rsplit(' ', 1)[0]).rstrip(' .,:;')}..."


def opening(package: str, version: str, on: str, again: bool, question: str = "") -> str:
    """again: this person already got a correction of that answer, so the code that broke is the corrected one. Nobody claims here that it ever worked: they may name any release."""
    about = f' for "{asked}"' if (asked := topic(question)) else ""
    if again:
        return f"On {on} I gave you code{about}, and later I corrected it. The corrected code fails on {package} {version}, and I am sorry."
    return f"On {on} I gave you code{about}. It fails on {package} {version}, and I am sorry."


def careful(code: str, question: str) -> list[str]:
    """A fresh answer goes out without a person reading it first. So whatever it does to files, programs or other addresses, and the question did not name, is said in plain words."""
    risk = less_safe(code, question, asked=question)
    return ["", f"Before you run it: this code uses {risk if '`' in risk or risk == UNKNOWN else f'`{risk}`'}. Your question did not mention that, so read that part first."] if risk else []


def moved(package: str, version: str, moves: list[Move], code: str, on: str, ran: bool = False, expects: list[str] | None = None, model_calls: int = 0, left_out: int = 0, again: bool = False, compared: Compared | None = None, question: str = "", there: Lab | None = None) -> str:
    lines = [opening(package, version, on, again, question), "", "What changed: these imports moved." if len(moves) > 1 else "What changed: this import moved."]
    lines += [f"- `{m.old[1] or m.old[0]}`: from `{m.old[0]}` to `{m.new[0]}`" for m in moves[:3]]
    if len(moves) > 3:
        lines.append(f"- {len(moves) - 3} more, all in the code below")
    if packages := sorted({f"{m.package}=={m.package_version}" if m.package_version else m.package for m in moves if m.package}):
        lines += ["", f"Install first: `pip install {' '.join(packages)}`"]
    if ran:
        checked = tested(version, 0, model_calls)
    else:
        fit = f", and {compared.fit} call{'s fit' if compared.fit > 1 else ' fits'} what it accepts" if compared and compared.fit else ""
        checked = f"I checked that the new imports exist on {version}{' or in the published packages' if any(m.found == ADD_ON for m in moves) else ''}{fit}. I did not run the code."
        if compared and compared.unread:
            checked += f" I could not check {listed([f'{c}()' for c in compared.unread])}."
    if left_out:
        checked += f" {left_out} piece{'s' if left_out > 1 else ''} of my old code {'were' if left_out > 1 else 'was'} not complete, so {'they are' if left_out > 1 else 'it is'} not repeated here."
    return "\n".join([*lines, "", "Corrected code:", "", "```python", code, "```", *supplied(expects or []), "", f"{checked} {staying(version)}", *closing(there)])


def withdrawn(package: str, version: str, gone: list[tuple[str, str]], on: str, again: bool = False, fails: list[str] = (), question: str = "", there: Lab | None = None) -> str:
    """For an answer that broke and could not be repaired. No model wrote a word of it. It says from where a name was imported: the name itself may live on in another module."""
    places: dict[str, list[str]] = {}
    for module, name in gone[:8]:
        places.setdefault(module, []).extend([f"`{name}`"] if name else [])
    parts = [f"{', '.join(names)} from `{module}`" if names else f"`{module}`" for module, names in places.items()]
    why = f"It imports {_listed(parts)}. {'Those imports do' if len(gone) > 1 else 'That import does'} not work in that release." if gone else "" if fails else "It fails there in my test."  # some names are still there, and only raise an error
    why = " ".join([why, *refusals(list(fails), version)]).strip()
    return "\n\n".join([f"{opening(package, version, on, again, question)} {why}", f"I looked for a replacement and none passed my test, so I have no new code for you. Please do not use the old code on {version}.", staying(version), SENT, *ask(there, instead=True)])


def _listed(parts: list[str]) -> str:
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else parts[0]


def _is_code(text: str) -> bool:
    try:
        return any(isinstance(n, (ast.Assign, ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in ast.parse(text).body)
    except SyntaxError:
        return False


def supplied(names: list[str], how: dict[str, str] | None = None) -> list[str]:
    """Say which names in the code the person must bring themselves, and how to make them."""
    if not names:
        return []
    lines, code = ["", f"Bring from your own project: {', '.join(f'`{n}`' for n in names)}."], []
    for name in names:
        text = (how or {}).get(name, "").strip().strip("`").removeprefix("python").strip()
        if text and _is_code(text):
            code.append(text)
        elif text:
            lines.append(f"- `{name}`: {text}")
    first = list(dict.fromkeys(line for text in code for line in text.splitlines() if line.startswith(("from ", "import "))))  # several names often need the same import
    rest = [line for text in code for line in text.splitlines() if not line.startswith(("from ", "import "))]
    return [*lines, *(["", "For example:", "", "```python", *first, *([""] if first and rest else []), *rest, "```"] if code else [])]


NOTEBOOK = "In a notebook, use `await main()`."
ENOUGH = 90  # words beside the code


def beside(message: str) -> int:
    """How many words a letter has without its code."""
    return len(re.findall(r"\S*\w\S*", re.sub(r"```.*?```", "", message, flags=re.S)))


def around(out: Outcome) -> list[str]:
    """Everything the person needs besides the code itself. All of it was worked out by the gate, none of it by the model."""
    lines, notes = supplied(out.proof.expects, {s.name: s.how for s in out.result.supply}), []
    if out.install:
        notes.append(f"Install first: `pip install {' '.join(out.install)}`")
    if out.proof.files:
        notes.append(f"Use your own {listed(out.proof.files)}. My test made {'them' if len(out.proof.files) > 1 else 'it'} up.")
    if out.proof.changed:
        notes.append(f"Changed: {_listed(out.proof.changed)}.")
    if out.proof.less or out.left_out:
        notes.append(f"Not carried over: {_listed([*out.proof.less, *(f'`{x}`' for x in out.left_out[:3]), *([f'{len(out.left_out) - 3} more'] if len(out.left_out) > 3 else [])])}.")
    if out.proof.unverified:
        notes.append(f"I could not check that a provider still offers {listed(out.proof.unverified)}.")
    if part := runs_model_code(out.result.code):
        notes.append(f"Careful: `{part}` runs code that an AI model writes. Use it only where that code can do no harm.")
    if out.proof.not_run:
        more = len(out.proof.not_run) - 1
        notes.append(f"My test did not reach `{out.proof.not_run[0]}`{f' and {more} more line' + ('s' if more > 1 else '') if more else ''}.")
    if "asyncio.run(main())" in out.result.code:
        notes.append(NOTEBOOK)
    return [*lines, *(["", *(f"- {n}" for n in notes)] if len(notes) > 1 else ["", *notes] if notes else [])]


def tested(version: str, real_replies: int, model_calls: int = 1) -> str:
    model = " and a stand-in AI model" if model_calls else ""
    if real_replies:
        model = " and real replies from an AI model" if real_replies >= model_calls else f". {real_replies} of the {model_calls} replies came from a real AI model, and the others were stand-ins"
    return f"I ran this on {version} with test data{model}. It has not run with your data."


def staying(version: str) -> str:
    """An earlier release may have broken it already, and the person may use an older one than the answer was made for."""
    return f"Not on {version}? Then keep the code that works."


def closing(there: Lab | None) -> list[str]:
    """The last lines of a letter are the same whether it is about code or about a page."""
    return [line for part in (SENT, *ask(there)) for line in ("", part)]


def rewritten(package: str, version: str, explanation: str, lost: str, code: str, on: str, extra: list[str] = (), real_replies: int = 0, model_calls: int = 1, again: bool = False, question: str = "", there: Lab | None = None) -> str:
    lines = [opening(package, version, on, again, question), *(["", f"What changed: {explanation.strip()}"] if explanation.strip() else [])]
    if lost.strip():
        lines += ["", f"What you lose: {lost.strip()}"]
    whole = "\n".join([*lines, "", "Corrected code:", "", "```python", code, "```", *extra, "", f"{tested(version, real_replies, model_calls)} {staying(version)}", *closing(there)])
    return whole if beside(whole) < ENOUGH else whole.replace(f"\n- {NOTEBOOK}", "")  # a tip may go. What the code lost, and what was not tested, may not
