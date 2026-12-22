"""The correction a person receives. Filled in from checked facts only; no model writes it."""
from __future__ import annotations

from .moves import ADD_ON, Move


def moved(package: str, version: str, moves: list[Move], code: str, on: str, ran: bool = False, expects: list[str] | None = None) -> str:
    lines = [f"On {on} I gave you code that no longer works on {package} {version}.", "", "These imports moved:"]
    lines += [f"- `{m.old[1]}`: from `{m.old[0]}` to `{m.new[0]}`" for m in moves]
    only_read = any(m.found == ADD_ON for m in moves)
    if packages := sorted({f"{m.package}" for m in moves if m.package}):
        lines += ["", f"Some now live in separate packages. Install them first: `pip install {' '.join(packages)}`"]
    checked = "I checked that the new imports exist" + (" (the ones in separate packages by reading the published package)" if only_read else "") + ". I did not run the rest of your code."
    if ran:
        checked = f"I ran this on {version} with test data and a stand-in for the AI model. It has not been run with your data or a real model."
    return "\n".join([*lines, "", "Corrected code:", "", "```python", code, "```", *supplied(expects or []), "", checked, "", f"This break comes with {version}. If you stay on your current version, you do not need to change anything for it."])


def supplied(names: list[str]) -> list[str]:
    """Say which names in the code the person must bring themselves."""
    if not names:
        return []
    return ["", f"The code expects {'these' if len(names) > 1 else 'this'} from your own project: {', '.join(f'`{n}`' for n in names)}."]


def rewritten(package: str, version: str, explanation: str, lost: str, code: str, on: str, expects: list[str] | None = None) -> str:
    lines = [f"On {on} I gave you code that no longer works on {package} {version}.", "", explanation.strip()]
    if lost.strip():
        lines += ["", f"What you lose: {lost.strip()}"]
    checked = f"I ran this on {version} with test data and a stand-in for the AI model. It has not been run with your data or a real model."
    return "\n".join([*lines, "", "Corrected code:", "", "```python", code, "```", *supplied(expects or []), "", checked, "", f"This break comes with {version}. If you stay on your current version, you do not need to change anything for it."])
