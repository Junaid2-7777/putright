"""The correction a person receives. Filled in from checked facts. Only the sentence about what changed comes from the agent, and it passes a gate."""
from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from .moves import ADD_ON, Move
from .proof import less_safe
from .wording import runs_model_code

if TYPE_CHECKING:
    from .calls import Compared
    from .repair import Outcome


def opening(package: str, version: str, on: str, again: bool) -> str:
    """again: this person already got a correction of that answer, so the code that broke is the corrected one. Nobody claims here that it ever worked: they may name any release."""
    return f"On {on} I gave you code, and later I corrected it. The corrected code does not work on {package} {version}." if again else f"On {on} I gave you code that does not work on {package} {version}."


def careful(code: str, question: str) -> list[str]:
    """A fresh answer goes out without a person reading it first. So whatever it does to files, programs or other addresses, and the question did not name, is said in plain words."""
    risk = less_safe(code, question)
    return ["", f"Before you run it: this code uses `{risk}`, which your question did not mention. Read that part first."] if risk else []


def moved(package: str, version: str, moves: list[Move], code: str, on: str, ran: bool = False, expects: list[str] | None = None, model_calls: int = 0, left_out: int = 0, again: bool = False, compared: Compared | None = None, before: str = "") -> str:
    lines = [opening(package, version, on, again), "", "These imports moved:"]
    lines += [f"- `{m.old[1]}`: from `{m.old[0]}` to `{m.new[0]}`" for m in moves]
    only_read = any(m.found == ADD_ON for m in moves)
    if packages := sorted({f"{m.package}=={m.package_version}" if m.package_version else m.package for m in moves if m.package}):
        lines += ["", f"Some now live in separate packages. Install them first: `pip install {' '.join(packages)}`"]
    checked = "I checked that the new imports exist" + (" (the ones in separate packages by reading the published package)" if only_read else "") + "."
    if compared and compared.fit:
        checked += f" I also compared {compared.fit} call{'s' if compared.fit > 1 else ''} with what {version} accepts."
    checked += " I did not run the rest of your code."
    if ran:
        checked = tested(version, 0, model_calls)
    if left_out:
        checked += f" {left_out} piece{'s' if left_out > 1 else ''} of code in my old answer {'are' if left_out > 1 else 'is'} not complete Python and {'are' if left_out > 1 else 'is'} not repeated here."
    if compared and (wrong := compared.never[:3]):
        one = len(wrong) == 1
        checked += f"\n\n{version} did not cause it, but {'a line' if one else 'some lines'} in my old answer {'is' if one else 'are'} wrong on {before} too: {'; '.join(wrong)}. I have not changed {'it' if one else 'them'}, so the code fails there until you do."
    return "\n".join([*lines, "", "Corrected code:", "", "```python", code, "```", *supplied(expects or []), "", checked, "", staying(version)])


def withdrawn(package: str, version: str, gone: list[tuple[str, str]], on: str, again: bool = False) -> str:
    """For an answer that broke and could not be repaired. No model wrote a word of it. It says from where a name was imported: the name itself may live on in another module."""
    places: dict[str, list[str]] = {}
    for module, name in gone[:8]:
        places.setdefault(module, []).extend([f"`{name}`"] if name else [])
    parts = [f"{', '.join(names)} from `{module}`" if names else f"`{module}`" for module, names in places.items()]
    why = f"It imports {_listed(parts)}. {'Those imports do' if len(gone) > 1 else 'That import does'} not work in that release." if gone else "It fails there in my test."  # some names are still there, and only raise an error
    return "\n\n".join([f"{opening(package, version, on, again)} {why}", f"I looked for something to put in its place and could not prove anything, so I have no new code for you. Please do not use the old code on {version}.", staying(version)])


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
    lines, code = ["", f"The code expects {'these' if len(names) > 1 else 'this'} from your own project: {', '.join(f'`{n}`' for n in names)}."], []
    for name in names:
        text = (how or {}).get(name, "").strip().strip("`").removeprefix("python").strip()
        if text and _is_code(text):
            code.append(text)
        elif text:
            lines.append(f"- `{name}`: {text}")
    first = list(dict.fromkeys(line for text in code for line in text.splitlines() if line.startswith(("from ", "import "))))  # several names often need the same import
    rest = [line for text in code for line in text.splitlines() if not line.startswith(("from ", "import "))]
    return [*lines, *(["", "For example:", "", "```python", *first, *([""] if first and rest else []), *rest, "```"] if code else [])]


def around(out: Outcome) -> list[str]:
    """Everything the person needs besides the code itself. All of it was worked out by the gate, none of it by the model."""
    quoted = lambda things: ", ".join(f"`{x}`" for x in things)  # noqa: E731
    lines = supplied(out.proof.expects, {s.name: s.how for s in out.result.supply})
    if out.proof.files:
        lines += ["", f"The code reads {quoted(out.proof.files)}. My test made {'these' if len(out.proof.files) > 1 else 'this'} up, so use your own."]
    if out.proof.less:
        lines += ["", f"My old answer also had {_listed(out.proof.less)}. This code does not."]
    if out.proof.changed:
        lines += ["", f"Different from my old answer: {_listed(out.proof.changed)}."]
    if out.left_out:
        lines += ["", f"Not carried over from your code: {quoted(out.left_out)}. Add them back where you still need them."]
    if out.install:
        lines += ["", f"Install first, in the versions I tested: `pip install {' '.join(out.install)}`"]
    if out.proof.unverified:
        lines += ["", f"I could not check that a provider still offers {quoted(out.proof.unverified)}. If you already use a model that works, keep yours."]
    if part := runs_model_code(out.result.code):
        lines += ["", f"Careful: `{part}` runs code that an AI model writes. Use it only where that code can do no harm."]
    if out.proof.not_run:
        lines += ["", f"My test did not reach {'these lines' if len(out.proof.not_run) > 1 else 'this line'}: {quoted(out.proof.not_run[:4])}."]
    if "asyncio.run(main())" in out.result.code:
        lines += ["", "In a notebook, replace `asyncio.run(main())` with `await main()`."]
    return lines


def tested(version: str, real_replies: int, model_calls: int = 1) -> str:
    model = " and a stand-in for the AI model" if model_calls else ""
    if real_replies:
        model = " and real replies from an AI model, though not from yours" if real_replies >= model_calls else f". {real_replies} of the {model_calls} replies came from a real AI model, though not from yours, and the others were stand-ins"
    return f"I ran this on {version} with test data{model}. It has not been run with your data."


def staying(version: str) -> str:
    """An earlier release may have broken it already, and the person may use an older one than the answer was made for."""
    return f"This is about {version}. If your code still works on the version you have, you do not need to change anything for it."


def rewritten(package: str, version: str, explanation: str, lost: str, code: str, on: str, extra: list[str] = (), real_replies: int = 0, model_calls: int = 1, again: bool = False) -> str:
    lines = [opening(package, version, on, again), "", explanation.strip()]
    if lost.strip():
        lines += ["", f"What you lose: {lost.strip()}"]
    return "\n".join([*lines, "", "Corrected code:", "", "```python", code, "```", *extra, "", tested(version, real_replies, model_calls), "", staying(version)])
