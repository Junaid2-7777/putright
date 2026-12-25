"""Pull checkable facts out of an answer. Nothing here runs the answer's code."""
from __future__ import annotations

import ast
import re
import textwrap
from typing import NamedTuple

IMPORT_FAILED = {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}
FENCE = re.compile(r"```(?:python|py)[^\n]*\n(.*?)```", re.S | re.I)


def code_blocks(text: str) -> list[str]:
    return [textwrap.dedent(block.replace("\r", "")) for block in FENCE.findall(text)]


def imports(code: str, package: str | tuple[str, ...]) -> list[tuple[str, str]]:
    """Every (module, name) the code imports from `package`, or from any of several. Unparseable code gives an empty list."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    roots = (package,) if isinstance(package, str) else package
    ours = lambda module: any(module == r or module.startswith(r + ".") for r in roots)  # noqa: E731
    found: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if ours(node.module):
                found.update((node.module, alias.name) for alias in node.names)
        elif isinstance(node, ast.Import):
            found.update((a.name, "") for a in node.names if ours(a.name))
    return sorted(found)


class Way(NamedTuple):
    ours: set[tuple[str, str]]  # what it imports from the library
    others: bool  # it also imports from a package that is not the library, which nobody looks up


class Choice(NamedTuple):
    """`try: from a import X`, `except ImportError: from b import X`. One of the two is enough."""

    ways: list[Way]
    only_here: set[tuple[str, str]]  # what no other line of the code needs


def _catches_a_failed_import(handler: ast.ExceptHandler) -> bool:
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(kind is None or getattr(kind, "id", "") in IMPORT_FAILED for kind in kinds)


def _fallback(node: ast.AST) -> ast.ExceptHandler | None:
    return next((h for h in node.handlers if _catches_a_failed_import(h)), None) if isinstance(node, ast.Try) else None


def _ways(lines: list[ast.stmt]) -> list[list[ast.Import | ast.ImportFrom]]:
    """The imports of a few lines, once for each way through them. A fallback may have one of its own."""
    ways: list[list] = [[]]
    for line in lines:
        here = _ways([*line.body, *line.orelse]) + _ways(other.body) if (other := _fallback(line)) else [[n for n in ast.walk(line) if isinstance(n, (ast.Import, ast.ImportFrom))]]
        ways = [w + h for w in ways for h in here][:16]  # nobody writes that many, and each `try` doubles them
    return ways


def choices(codes: list[str], package: str | tuple[str, ...]) -> list[Choice]:
    """The places where the code tries one import and falls back on another. The other way has to import every name that the first one does: after `except ImportError: X = None` the person does not have what the answer promised."""
    found, needed = [], set()
    looked_up = lambda nodes: {pair for n in nodes for pair in imports(ast.unparse(n), package)}  # noqa: E731
    names = lambda nodes: {a.asname or (a.name if isinstance(n, ast.ImportFrom) else a.name.split(".")[0]) for n in nodes for a in n.names}  # noqa: E731
    for code in codes:
        try:
            left = [ast.parse(code)] if "except" in code else []
        except SyntaxError:
            continue
        if not left:
            needed |= set(imports(code, package))
        while left:
            node = left.pop()
            if _fallback(node):
                first, *others = _ways([node])
                ways = [first, *(way for way in others if names(first) <= names(way))]
                if len(ways) > 1 and any(looked_up(way) for way in ways):
                    found.append([Way(looked_up(way), any(not imports(ast.unparse(n), package) for n in way)) for way in ways])
                    left += node.finalbody
                    continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                needed |= looked_up([node])
            left += ast.iter_child_nodes(node)
    return [Choice(ways, set().union(*(way.ours for way in ways)) - needed) for ways in found]


def to_look_up(choices: list[Choice]) -> set[tuple[str, str]]:
    return {pair for choice in choices for way in choice.ways for pair in way.ours}


def one_is_enough(choices: list[Choice], found: dict[tuple[str, str], str]) -> dict[tuple[str, str], str]:
    """The verdicts of a release on some imports, "ok", "missing" or "unknown", with those that a fallback makes up for."""
    says: dict[tuple[str, str], set[str]] = {}
    for ways, only_here in choices:
        each = {"missing" if "missing" in (seen := {found.get(pair, "unknown") for pair in way.ours}) else "unknown" if way.others or "unknown" in seen else "ok" for way in ways}
        for pair in only_here:
            says.setdefault(pair, set()).add("ok" if "ok" in each else "unknown" if "unknown" in each else "missing")
    return found | {pair: "unknown" if "unknown" in all_say else "ok" for pair, all_say in says.items() if "missing" not in all_say}


def answer_imports(text: str, package: str | tuple[str, ...]) -> list[tuple[str, str]]:
    return sorted({pair for block in code_blocks(text) for pair in imports(block, package)})
