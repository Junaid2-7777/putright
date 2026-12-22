"""Apply repaired imports to an answer's code. Only import lines change; the rest is left exactly as given."""
from __future__ import annotations

import ast

from .moves import Move


def apply(code: str, moves: dict[tuple[str, str], Move]) -> str:
    tree = ast.parse(code)
    lines = code.splitlines()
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
        pad = " " * node.col_offset
        edits.append((node.lineno, node.end_lineno, [f"{pad}from {m} import {', '.join(n)}" for m, n in groups.items()]))
    for start, end, new in sorted(edits, reverse=True):
        lines[start - 1 : end] = new
    return "\n".join(lines)
