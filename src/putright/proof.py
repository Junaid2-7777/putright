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


TEST_WORDS = re.compile(r"\bstub\w*|\bstand-?in\w*|\bfrom setup\b|\bin setup\b|\bsealed\b|\btest environment\b", re.I)
REROUTE = {"client", "async_client", "root_client", "root_async_client", "http_client", "http_async_client"}


def only_for_the_test(tree: ast.Module, code: str, old: str) -> str | None:
    """Something that is there to make the proof pass, not to help the person. Fine if their old answer already had it."""
    if (word := TEST_WORDS.search(code)) and word[0].lower() not in old.lower():
        return f"{word[0]!r}, which speaks of the test"
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names} | {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    if pretend := sorted(n for n in names if re.match(r"_?(Mock|Fake|Dummy)[A-Z]", n) and n not in old):
        return f"{pretend[0]}, which only pretends to work"
    keys = [k.value.value for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg and re.search(r"(api_key|api_token|access_token)$", k.arg) and isinstance(k.value, ast.Constant)]
    keys += [n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and re.search(r"environ\[.*(KEY|TOKEN)", ast.unparse(n.targets[0])) and isinstance(n.value, ast.Constant)]
    if made_up := [k for k in keys if isinstance(k, str) and k not in old and not re.match(r"(?i)<|your|\.\.\.|sk-\.\.\.", k)]:
        return f"a made-up key ({made_up[0]!r}). Leave the key out, because the library reads it from the environment"
    calls = {k.arg for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg in REROUTE}
    if moved := sorted(c for c in calls if not re.search(rf"\b{c}\s*=", old)):
        return f"{moved[0]}=, which can send the person's calls somewhere else"
    return None


MODEL_HOMES = re.compile(r"(^|[._])llms?([._]|$)|chat_models|^langchain_(openai|anthropic|google|mistralai|ollama|groq|aws|cohere)")
RUN_TOOL = {"call", "acall", "invoke", "ainvoke", "run", "arun"}


def _called(node: ast.AST) -> str:
    return node.func.id if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) else ""


def makes_a_model(tree: ast.Module) -> str | None:
    """The chat model this code sets up, if any. Embedding classes do not count."""
    named = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and MODEL_HOMES.search(n.module or "") for a in n.names if "Embedding" not in a.name}
    return next((_called(n) for n in ast.walk(tree) if _called(n) in named), None)


def tool_run_by_hand(tree: ast.Module, old: str) -> str | None:
    """A tool handed to an agent and then called directly makes its lines run without the agent ever using it."""
    given = {x.id for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg == "tools" and isinstance(k.value, (ast.List, ast.Tuple)) for x in k.value.elts if isinstance(x, ast.Name)}
    given |= {x.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "tools" for t in n.targets) and isinstance(n.value, ast.List) for x in n.value.elts if isinstance(x, ast.Name)}
    # The plain function behind a tool counts as well: FunctionTool.from_defaults(fn=add).
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and any(isinstance(t, ast.Name) and t.id in given for t in n.targets):
            given |= {x.id for x in [*n.value.args, *(k.value for k in n.value.keywords if k.arg in ("fn", "func"))] if isinstance(x, ast.Name)}
    for n in ast.walk(tree):
        by_hand = _called(n) if _called(n) in given else ""
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in RUN_TOOL and isinstance(n.func.value, ast.Name) and n.func.value.id in given:
            by_hand = f"{n.func.value.id}.{n.func.attr}"
        if by_hand and f"{by_hand}(" not in old:
            return by_hand
    return None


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


def prove(code: str, setup: str, check: str, lab: Lab, gone: list[tuple[str, str]], old: str | None = None, fresh: bool = True) -> Proof:
    """Run setup + code + check in the sealed lab and refuse every shortcut we know of.

    fresh=False repeats a check that was accepted before. Rules about what may be sent do not apply then: a rule we added since must not
    make an old answer look broken by a release.
    """
    body, before, after = _tree(code, "code"), _tree(setup, "setup"), _tree(check, "check")
    pairs = imports(code, lab.roots)
    if not pairs:
        raise Rejected(f"code imports nothing from {lab.roots[0]}, so nothing about the release would be tested")
    if left := [p for p in pairs if p in set(gone)]:
        raise Rejected(f"code still imports what the release removed: {left}")
    for tree, name in ((body, "code"), (before, "setup"), (after, "check")):
        if trick := _trick(tree):
            raise Rejected(f"{name} uses {trick}. Do not patch, fake or dynamically load the library.")

    if fresh and (leak := only_for_the_test(body, code, old or "")):
        raise Rejected(f"code contains {leak}. The person will paste this code, so nothing in it may exist only for the proof. If they bring their own model, embeddings or data, "
                       "use a plain name for it, such as `llm`, and create the stand-in for that name in setup. The message then asks them to supply it.")
    if fresh and (hand := tool_run_by_hand(body, old or "")):
        raise Rejected(f"code calls {hand}() by hand, although it gives that tool to an agent. Remove the call. Run the agent, which calls the tool itself.")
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
    if fresh and not result["model_calls"] and (idle_model := makes_a_model(body)):
        raise Rejected(f"code sets up {idle_model} but nothing ever calls it, so the main step is unproven. Run the agent, chain or engine that uses it, and return its reply.", tested=True)
    return Proof("ran", lab.version, len(matters), result["model_calls"], [f"{m}:{n}" for m, n in pairs], result["printed"][-800:], sorted((_bound(before) & used) - _bound(body)))
