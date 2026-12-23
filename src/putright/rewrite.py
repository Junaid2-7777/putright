"""Apply repaired imports to an answer's code. Only import lines change; the rest is left exactly as given."""
from __future__ import annotations

import ast

from .moves import Move


def apply(code: str, moves: dict[tuple[str, str], Move]) -> str:
    tree = ast.parse(code)
    lines = code.removesuffix("\n").split("\n")  # as Python counts lines: splitlines() also cuts at page breaks
    edits = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ImportFrom) and node.module and node.level == 0):
            continue
        if not any((node.module, a.name) in moves for a in node.names):
            continue
        groups: dict[str, list[str]] = {}
        for alias in node.names:
            move = moves.get((node.module, alias.name))
            module, name = move.new if move else (node.module, alias.name)
            keep = alias.asname or (alias.name if name != alias.name else None)
            groups.setdefault(module, []).append(f"{name} as {keep}" if keep and keep != name else name)
        head, tail = lines[node.lineno - 1][: node.col_offset], lines[node.end_lineno - 1][node.end_col_offset :]
        between = "; " if head.strip() or tail.strip().startswith(";") else f"\n{head}"  # something else shares the line
        edits.append((node.lineno, node.end_lineno, head + between.join(f"from {m} import {', '.join(n)}" for m, n in groups.items()) + tail))
    for start, end, new in sorted(edits, reverse=True):
        lines[start - 1 : end] = [new]
    return "\n".join(lines)


def tidy(code: str, check: str = "") -> str:
    """Drop imported names that nothing uses. Only import lines change. What comes out is what gets tested and sent."""
    try:
        tree, later = ast.parse(code), ast.parse(check)
    except SyntaxError:
        return code  # the gate reports it
    used = {n.id for t in (tree, later) for n in ast.walk(t) if isinstance(n, ast.Name)}
    lines, edits = code.splitlines(), []
    for node in tree.body:
        if not isinstance(node, (ast.Import, ast.ImportFrom)) or getattr(node, "module", "") == "__future__":
            continue
        keep = [a for a in node.names if a.name == "*" or (a.asname or a.name.split(".")[0]) in used]
        if len(keep) == len(node.names):
            continue
        names = ", ".join(f"{a.name} as {a.asname}" if a.asname else a.name for a in keep)
        start = f"from {'.' * node.level}{node.module or ''} import " if isinstance(node, ast.ImportFrom) else "import "
        edits.append((node.lineno, node.end_lineno, [start + names] if keep else []))
    for start, end, new in sorted(edits, reverse=True):
        if ";" not in lines[start - 1]:
            lines[start - 1 : end] = new
    return "\n".join(lines).strip("\n")
