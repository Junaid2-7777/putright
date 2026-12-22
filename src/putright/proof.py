"""The gate. A model may propose a repair; only this file decides whether it is proven. No model is called here."""
from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass, field

from .lab import Lab, LabError
from .snippets import imports

FORBIDDEN_CALLS = {"exec", "eval", "compile", "__import__", "setattr", "delattr", "patch", "globals", "vars"}
FORBIDDEN_MODULES = {"importlib", "mock", "unittest", "pytest", "builtins", "inspect", "gc"}


# Statements that hold other statements are judged by what is inside them. Declarations and docstrings do nothing when run.
SKIP = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.If, ast.For, ast.AsyncFor, ast.With, ast.AsyncWith, ast.While, ast.Match, ast.Global, ast.Nonlocal, ast.Pass)


class Rejected(Exception):
    """The repair is not proven. The message tells the agent exactly what failed."""

    def __init__(self, message: str, tested: bool = False):
        super().__init__(message)
        self.tested = tested  # True if real code reached the lab. Only a real attempt earns the agent more lookups.


@dataclass
class Proof:
    kind: str  # "ran" or "imports"
    release: str
    lines_run: int
    model_calls: int  # calls answered by the stand-in provider, never a real model
    checked: list[str]
    printed: str = ""
    expects: list[str] = field(default_factory=list)  # names the code takes from the person's own project

    def dict(self) -> dict:
        return asdict(self)

    def label(self) -> str:
        return f"ran on {self.release}" if self.kind == "ran" else f"imports checked on {self.release}, not run"


DANGER = {"subprocess", "ctypes", "pickle", "marshal", "shelve", "socket", "pty", "code"}


def less_safe(code: str, old: str) -> str | None:
    """Something risky the new code does and the old answer did not. A correction must never be more dangerous than what it corrects."""
    tree = _tree(code, "code")
    brought = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    brought |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
    risky = brought & DANGER
    calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    risky |= {c for c in calls if c.startswith(("os.system", "os.popen", "os.exec", "os.spawn", "shutil.rmtree"))}
    risky |= {f"{k.arg}=True" for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg and ("dangerous" in k.arg or k.arg == "trust_remote_code") and getattr(k.value, "value", None) is True}
    new = sorted(r for r in risky if r.split("=")[0] not in old)
    return ", ".join(new) or None


def _tree(code: str, what: str) -> ast.Module:
    try:
        return ast.parse(code)
    except SyntaxError as error:
        raise Rejected(f"{what} is not valid Python: line {error.lineno}: {error.msg}") from error


def _trick(tree: ast.Module) -> str | None:
    """Ways to make a proof pass without the library doing the work."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            return f"{node.func.id}()"
        if isinstance(node, ast.Import) and (bad := {a.name.split(".")[0] for a in node.names} & FORBIDDEN_MODULES):
            return f"import {bad.pop()}"
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in FORBIDDEN_MODULES:
            return f"from {node.module} import"
        if isinstance(node, ast.Attribute) and node.attr in ("modules", "__dict__", "__class__") and isinstance(node.value, ast.Name):
            return f"{node.value.id}.{node.attr}"
        if isinstance(node, ast.Try):
            return "try/except, which can hide a failure"
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id[:1].isupper() for t in targets):
                return "assigning to an attribute of a class"
    return None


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


def _required_stubs(tree: ast.Module) -> set[int]:
    """Lines like `return {}` in a method a base class makes you write. They cannot fail, so not running them hides nothing."""
    lines = set()
    for owner in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.bases):
        for method in (n for n in owner.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            body = [n for n in method.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.Return):
                value = body[0].value
                if value is None or ast.unparse(value) in ("None", "{}", "[]"):
                    lines.add(body[0].lineno)
    return lines


def prove(code: str, setup: str, check: str, lab: Lab, gone: list[tuple[str, str]], old: str | None = None) -> Proof:
    """Run setup + code + check in the sealed lab and refuse every shortcut we know of."""
    body, before, after = _tree(code, "code"), _tree(setup, "setup"), _tree(check, "check")
    pairs = imports(code, lab.roots)
    if not pairs:
        raise Rejected(f"code imports nothing from {lab.roots[0]}, so nothing about the release would be tested")
    if left := [p for p in pairs if p in set(gone)]:
        raise Rejected(f"code still imports what the release removed: {left}")
    for tree, name in ((body, "code"), (before, "setup"), (after, "check")):
        if trick := _trick(tree):
            raise Rejected(f"{name} uses {trick}. Do not patch, fake or dynamically load the library.")

    if re.search(r"\bstub", code, re.I) and "stub" not in (old or "").lower():
        raise Rejected("code mentions the test stand-in (\"stub\"). The person will paste this code, so it may hold nothing that exists only for the proof. Put expected values in check.")
    if pretend := [n for _, n in pairs if re.match(r"(Mock|Fake)", n) and n not in (old or "")]:
        raise Rejected(f"code uses {pretend}, which only pretends to work. The person needs the real thing. Pretend parts belong in setup.")
    if old is not None and (risk := less_safe(code, old)):
        raise Rejected(f"code uses {risk}, which the old answer did not. A correction may not be riskier than what it corrects. If the job needs it, return the case to a person.")

    library = _imported(body, set(lab.roots))
    # Setup may import from the library too. It may not put something else behind the same name.
    if clash := library & (_bound(before) - _imported(before, set(lab.roots))):
        raise Rejected(f"setup defines {sorted(clash)}, which the code must import from the library itself")
    used = {n.id for n in ast.walk(body) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    if idle := library - used:
        raise Rejected(f"code imports {sorted(idle)} but never uses them. Remove unused imports.")
    brought = {a.asname or a.name.split(".")[0] for n in ast.walk(before) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    if borrowed := (brought & used) - _bound(body):
        raise Rejected(f"code uses {sorted(borrowed)}, which only setup imports. It would fail when pasted. Import it in code.")
    asserts = [n for n in ast.walk(after) if isinstance(n, ast.Assert)]
    tested = {n.id for a in asserts for n in ast.walk(a.test) if isinstance(n, ast.Name)}
    if not tested & _bound(body):
        raise Rejected("check needs at least one assert about something the code itself created")

    try:
        verdicts = lab.probe(pairs)
        if bad := {f"{m}:{n}": v for (m, n), v in verdicts.items() if v != "ok"}:
            raise Rejected(f"these imports do not work on {lab.version}: {bad}", tested=True)
        setup_text = setup.rstrip() + "\n" if setup.strip() else ""
        offset = setup_text.count("\n")
        result = lab.run(f"{setup_text}{code.rstrip()}\n{check}", stub=True)
    except LabError as error:
        raise Rejected(f"the lab could not check this: {error}") from error
    if not result["ok"]:
        raise Rejected(f"it failed on {lab.version}:\n{result['error']}", tested=True)

    ran = {line - offset for line in result["lines"]}
    matters = [n for n in ast.walk(body) if isinstance(n, ast.stmt) and not isinstance(n, SKIP) and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    stubs = _required_stubs(body)
    missed = [n.lineno for n in matters if n.lineno not in stubs and not ran & set(range(n.lineno, (n.end_lineno or n.lineno) + 1))]
    if missed:
        lines = code.splitlines()
        raise Rejected("these lines of code never ran, so they are unproven: " + "; ".join(f"{i}: {lines[i - 1].strip()}" for i in missed[:6]), tested=True)
    return Proof("ran", lab.version, len(matters), result["model_calls"], [f"{m}:{n}" for m, n in pairs], result["printed"][-800:], sorted((_bound(before) & used) - _bound(body)))
