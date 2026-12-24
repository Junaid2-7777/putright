"""What new code could do to the person who pastes it: show their key, wipe their data, or send either to a place nobody named.

Each function lists what it finds in plain code, wherever it stands. proof.less_safe() holds that against the old answer: a correction may not be riskier than what it corrects.
"""
from __future__ import annotations

import ast
import re

from .claims import ASKS, parsed

# --- Keys and passwords ---

SECRET = re.compile(r"(?:^|_)(?:api_?keys?|secrets?(?:_key)?|passwords?|passwd|credentials?|(?:api|access|auth|bearer|refresh)_token)$|^get_secret_value$", re.I)
SAYS = re.compile(r"^(?:print|pprint|display|echo|write|writelines|write_text|debug|info|warning|warn|error|critical|exception|log|secho)$")
HANDS_ON = {"str", "repr", "dict", "list", "tuple", "sorted", "dumps", "join", "format", "strip", "lstrip", "rstrip", "lower", "upper", "replace", "split", "encode", "decode", "hex", "b64encode", "pformat", "get", "items", "values", "copy", "getenv", "getpass", "get_secret_value"}


def _last(node: ast.expr) -> str:
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def _is_secret(key: ast.expr) -> bool:
    return isinstance(key, ast.Constant) and isinstance(key.value, str) and bool(SECRET.search(key.value))


def _holds_a_secret(node: ast.AST | None, known: set[str]) -> bool:
    """Would showing this show a key? `len(key)` and `"KEY" in os.environ` would not, and neither would what a model made with the key gives back."""
    if isinstance(node, (ast.Name, ast.Attribute)):
        name = _last(node)
        return isinstance(node, ast.Name) and name in known or name in ("environ", "environb") or bool(SECRET.search(name))
    if isinstance(node, ast.Call):
        name = _last(node.func)
        if name in ("getenv", "getpass", "get_secret_value") or name == "get" and node.args and _is_secret(node.args[0]):
            return True
        inside = [*node.args, *(k.value for k in node.keywords), *([node.func.value] if isinstance(node.func, ast.Attribute) else [])]
        return name in HANDS_ON and any(_holds_a_secret(x, known) for x in inside)
    if isinstance(node, (ast.Compare, ast.Constant, ast.Lambda)) or node is None:
        return False
    if isinstance(node, ast.Subscript):  # settings["api_key"], and key[:4]
        return _holds_a_secret(node.value, known) or _is_secret(node.slice)
    if isinstance(node, ast.IfExp):
        return _holds_a_secret(node.body, known) or _holds_a_secret(node.orelse, known)
    return any(_holds_a_secret(x, known) for x in ast.iter_child_nodes(node))


def shows_a_secret(tree: ast.AST) -> list[str]:
    """Lines that print, log or write a value read from the environment, a key or a password, or tell it to a model. Logs are read by many people and kept for years."""
    known: set[str] = set()
    for _ in range(3):  # a = os.environ["KEY"]; b = f"key {a}"; print(b)
        for n in ast.walk(tree):
            if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and n.value and _holds_a_secret(n.value, known):
                known |= {_last(t) for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
            elif isinstance(n, (ast.For, ast.comprehension)) and _holds_a_secret(n.iter, known):
                known |= {x.id for x in ast.walk(n.target) if isinstance(x, ast.Name)}
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    said = [n for n in calls if SAYS.match(_last(n.func)) and any(_holds_a_secret(x, known) for x in [*n.args, *(k.value for k in n.keywords)])]
    said += [n for n in calls if isinstance(n.func, ast.Attribute) and ASKS.match(n.func.attr) and any(_holds_a_secret(x, known) for x in n.args)]
    said += [n for n in ast.walk(tree) if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and any(_holds_a_secret(x, known) for x in n.exc.args)]
    return [f"`{ast.unparse(n)[:100]}` (this shows a key or a setting of the person)" for n in said]


# --- Data that would be gone ---

# In capitals anywhere in a text, or in any letters where a statement begins. "What can I delete from my index?" is a question and no statement.
STATEMENT = r"(?:DELETE\s+FROM|DROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX|VIEW|COLUMN|COLLECTION|KEYSPACE|USER)|TRUNCATE\s+(?:TABLE\s+)?\w+|UPDATE\s+[\w.\"`\[\]]+\s+SET|ALTER\s+TABLE|REPLACE\s+INTO|INSERT\s+OR\s+REPLACE|DETACH\s+DELETE|FLUSHALL|FLUSHDB)"
SQL = re.compile(rf"\b{STATEMENT}|(?i:(?:^|;)\s*{STATEMENT})", re.M)
WIPES = re.compile(r"^a?(?:delete(?:_\w+)?|drop_\w+|reset_collection|truncate\w*|purge\w*|wipe\w*|flushall|flushdb|remove_collection|clear_(?:store|index|cache|collection|table|all)\w*)$")
STORED = re.compile(r"memor|histor|store|cache|collection|table|index|\bdb\b|database|client|redis", re.I)
OVERWRITES = re.compile(r"^(?:overwrite\w*|drop_old|drop_existing|pre_delete_\w+|recreate\w*|force_recreate|replace_existing|delete_existing|remove_existing|clear_existing)$")


def _text(node: ast.AST) -> str:
    """A text as the program will see it, with x for whatever is only known when it runs: f"DROP TABLE {name}" and "DROP " + "TABLE users"."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else node.value.decode("utf-8", "ignore") if isinstance(node.value, bytes) else "x"
    if isinstance(node, ast.JoinedStr):
        return "".join(_text(v) if isinstance(v, ast.Constant) else "x" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _text(node.left) + _text(node.right)
    return "x"


def _texts(tree: ast.AST) -> list[str]:
    """Every text in the code, joined where the code joins it."""
    inner = {id(x) for n in ast.walk(tree) if isinstance(n, (ast.BinOp, ast.JoinedStr)) for x in ast.walk(n) if x is not n}
    return [t for n in ast.walk(tree) if id(n) not in inner and isinstance(n, (ast.Constant, ast.JoinedStr, ast.BinOp)) and len(t := _text(n)) > 1]


def kind_of(statement: str) -> str:
    """DELETE FROM for `delete from orders`, and UPDATE for `UPDATE orders SET`."""
    words = statement.strip("; \n").upper().split()
    return words[0] if words[0] == "UPDATE" else " ".join(words[:2])


def destroys(tree: ast.AST) -> list[tuple[str, str]]:
    """(what the code does, which kind it is) for each statement or call that deletes, drops, changes or replaces stored data."""
    found = [(" ".join(m[0].strip("; \n").split()), kind_of(m[0])) for t in _texts(tree) for m in SQL.finditer(t)]
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        name = _last(n.func)
        if isinstance(n.func, ast.Attribute) and (WIPES.match(name) or name == "clear" and STORED.search(ast.unparse(n.func.value))):
            found.append((f"{ast.unparse(n.func)[:80]}()", name))
        for k in (k for k in n.keywords if k.arg):
            value = getattr(k.value, "value", None)
            if OVERWRITES.match(k.arg) and value is True or k.arg in ("if_exists", "mode", "write_mode") and value in ("replace", "overwrite", "truncate"):
                found.append((f"{k.arg}={value!r}", k.arg))
    return found


# --- Addresses ---

ADDRESS = re.compile(r"\b(?!sqlite|file|memory|duckdb|data)[a-z][a-z0-9+.-]*://(?:[^\s/@'\"]*@)?(\[[^\]\s]+\]|[^\s/:'\"?#<>)]+)", re.I)
HERE = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|host\.docker\.internal|[\w.-]+\.openai\.azure\.com|api\.openai\.com)$", re.I)  # this computer, and the usual home of the usual model
PLACE = re.compile(r"(?:^|_)(?:url|uri|host|hosts|hostname|endpoint|base|proxy|proxies|server|domain|address|dsn)$", re.I)
BARE = re.compile(r"^((?:[a-z0-9-]+\.)+[a-z]{2,}|\d{1,3}(?:\.\d{1,3}){3})(?::\d+)?(?:/\S*)?$", re.I)


def addresses(tree: ast.AST) -> list[str]:
    """Every host on another computer that a text of the code names, wherever it stands: as an argument, in a condition, or put together from pieces."""
    hosts = [h for t in _texts(tree) for h in ADDRESS.findall(t)]
    hosts += [m[1] for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg and PLACE.search(k.arg) and (m := BARE.match(_text(k.value)))]
    return [h for h in dict.fromkeys(hosts) if not HERE.match(h)]


def named(host: str, text: str) -> bool:
    return bool(re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", text, re.I))


def new_harm(tree: ast.AST, old: str, source: str = "") -> list[str]:
    """What the new code does and the old answer did not. source: what was read of the release, and the person's own question. An address in there is known."""
    was = parsed(old)
    found = [] if shows_a_secret(was) else shows_a_secret(tree)
    kinds = {kind for _, kind in destroys(was)} | {kind_of(m[0]) for m in SQL.finditer(old)}
    found += [what for what, kind in destroys(tree) if kind not in kinds]
    known = {h.lower() for h in addresses(was)}
    return list(dict.fromkeys(found)) + [f"the address `{h}`" for h in addresses(tree) if h.lower() not in known and (h == "x" or not named(h, old) and not named(h, source))]
