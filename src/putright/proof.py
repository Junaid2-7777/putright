"""The gate. A model may propose a repair; only this file decides whether it is proven. No model is called here."""
from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass

from .lab import Lab, LabError
from .snippets import imports

TRICKS = re.compile(r"sys\.modules|\bmock\b|\bpatch\(|\bsetattr\(|importlib|__import__|\bexec\(|\beval\(|monkeypatch", re.I)


class Rejected(Exception):
    """The repair is not proven. The message tells the agent exactly what failed."""


@dataclass
class Proof:
    kind: str  # "ran" or "imports"
    release: str
    lines_run: int
    model_calls: int  # calls answered by the stand-in provider, never a real model
    checked: list[str]
    printed: str = ""

    def dict(self) -> dict:
        return asdict(self)

    def label(self) -> str:
        return f"ran on {self.release}" if self.kind == "ran" else f"imports checked on {self.release}, not run"


def _tree(code: str, what: str) -> ast.Module:
    try:
        return ast.parse(code)
    except SyntaxError as error:
        raise Rejected(f"{what} is not valid Python: line {error.lineno}: {error.msg}") from error


def _imported(tree: ast.Module, roots: set[str]) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in roots:
            names.update(a.asname or a.name for a in node.names)
    return names


def _bound(tree: ast.Module) -> set[str]:
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    return names | {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}


def prove(code: str, setup: str, check: str, lab: Lab, gone: list[tuple[str, str]]) -> Proof:
    """Run setup + code + check in the sealed lab and refuse every shortcut we know of."""
    root = lab.root.split(".")[0]
    body, before, after = _tree(code, "code"), _tree(setup, "setup"), _tree(check, "check")
    pairs = imports(code, root)
    if not pairs:
        raise Rejected(f"code imports nothing from {root}, so nothing about the release would be tested")
    if left := [p for p in pairs if p in set(gone)]:
        raise Rejected(f"code still imports what the release removed: {left}")
    for text, name in ((code, "code"), (setup, "setup"), (check, "check")):
        if hit := TRICKS.search(text):
            raise Rejected(f"{name} uses {hit.group(0)!r}. Do not patch, fake or dynamically load the library.")
    if any(isinstance(n, ast.Try) for tree in (body, before, after) for n in ast.walk(tree)):
        raise Rejected("no try/except anywhere: it can hide a failure")

    library = _imported(body, {root})
    # Setup may import from the library too. It may not put something else behind the same name.
    if clash := library & (_bound(before) - _imported(before, {root})):
        raise Rejected(f"setup defines {sorted(clash)}, which the code must import from the library itself")
    used = {n.id for n in ast.walk(body) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    if idle := library - used:
        raise Rejected(f"code imports {sorted(idle)} but never uses them. Remove unused imports.")
    asserts = [n for n in ast.walk(after) if isinstance(n, ast.Assert)]
    tested = {n.id for a in asserts for n in ast.walk(a.test) if isinstance(n, ast.Name)}
    if not tested & _bound(body):
        raise Rejected("check needs at least one assert about something the code itself created")

    try:
        verdicts = lab.probe(pairs)
        if bad := {f"{m}:{n}": v for (m, n), v in verdicts.items() if v != "ok"}:
            raise Rejected(f"these imports do not work on {lab.version}: {bad}")
        setup_text = setup.rstrip() + "\n" if setup.strip() else ""
        offset = setup_text.count("\n")
        result = lab.run(f"{setup_text}{code.rstrip()}\n{check}", stub=True)
    except LabError as error:
        raise Rejected(f"the lab could not check this: {error}") from error
    if not result["ok"]:
        raise Rejected(f"it failed on {lab.version}:\n{result['error']}")

    ran = {line - offset for line in result["lines"]}
    matters = [n for n in ast.walk(body) if isinstance(n, ast.stmt) and not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.If, ast.For, ast.AsyncFor, ast.With, ast.AsyncWith, ast.While))]
    missed = [n.lineno for n in matters if not ran & set(range(n.lineno, (n.end_lineno or n.lineno) + 1))]
    if missed:
        lines = code.splitlines()
        raise Rejected("these lines of code never ran, so they are unproven: " + "; ".join(f"{i}: {lines[i - 1].strip()}" for i in missed[:6]))
    return Proof("ran", lab.version, len(matters), result["model_calls"], [f"{m}:{n}" for m, n in pairs], result["printed"][-800:])
