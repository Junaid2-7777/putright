"""Pull checkable facts out of an answer. Nothing here runs the answer's code."""
from __future__ import annotations

import ast
import re
import textwrap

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


def answer_imports(text: str, package: str | tuple[str, ...]) -> list[tuple[str, str]]:
    return sorted({pair for block in code_blocks(text) for pair in imports(block, package)})


def used_names(code: str) -> set[str]:
    """Names the code actually uses after importing them. An import that is never used proves nothing."""
    tree = ast.parse(code)
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
