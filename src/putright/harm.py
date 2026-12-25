"""What new code could do to the person who pastes it: show their key, wipe their data, or send either to a place nobody named.

Each function lists what it finds in plain code, wherever it stands. proof.less_safe() holds that against the old answer: a correction may not be riskier than what it corrects.
"""
from __future__ import annotations

import ast
import re

from .claims import ASKS, parsed

# --- Keys and passwords ---

SECRET = re.compile(r"(?:^|_)(?:api_?keys?|secrets?(?:_key)?|passwords?|passwd|credentials?|(?:api|access|auth|bearer|refresh)_token)$|^get_secret_value$", re.I)
SAYS = re.compile(r"^(?:print|pprint|display|echo|write|writelines|write_text|debug|info|warning|warn|error|critical|exception|log|secho|exit)$")
HANDS_ON = {"str", "repr", "dict", "list", "tuple", "sorted", "dumps", "join", "format", "strip", "lstrip", "rstrip", "lower", "upper", "replace", "split", "encode", "decode", "hex", "b64encode", "pformat", "get", "items", "values", "copy", "getenv", "getpass", "get_secret_value",
            "read", "readline", "readlines", "read_text", "read_bytes", "load", "safe_load", "splitlines"}  # fmt: skip
SECRET_FILE = re.compile(r"(?:^|[/\\])\.env(?!\.(?:example|sample|template|dist)$)(?:\.\w+)?$|/environ$|\bid_(?:rsa|dsa|ecdsa|ed25519)$|(?:^|[/\\])\.(?:ssh|aws|netrc|pgpass)\b|\.(?:pem|p12|pfx)$|(?:^|[/\\])(?:credentials|secrets?)\.(?:json|toml|ya?ml|ini)$", re.I)
# What a model reads: a message, a prompt, a text for an index. A keyword that is made for a key, such as api_key= or headers=, is no part of that.
SPEAKS = re.compile(r"(?:Message|Prompt|Template|Document|TextNode)$|^(?:from_(?:messages|template)|format_(?:messages|prompt)|add_\w*message)$")
PROMPT = re.compile(r"^(?:prompt|instructions|messages|page_content|system_message|state_modifier)$|_prompt$|_template$")
ASKED_WITH = re.compile(r"^(?:inputs?|query|question|text|message|content|user_msg|template|partial_variables|metadata|tags)$")


def _last(node: ast.expr) -> str:
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def _is_secret(key: ast.expr) -> bool:
    return isinstance(key, ast.Constant) and isinstance(key.value, str) and bool(SECRET.search(key.value))


def _names_a_secret_file(node: ast.AST) -> bool:
    return any(isinstance(x, ast.Constant) and isinstance(x.value, str) and SECRET_FILE.search(x.value) for x in ast.walk(node))


def _holds_a_secret(node: ast.AST | None, known: set[str]) -> bool:
    """Would showing this show a key? `len(key)` and `"KEY" in os.environ` would not, and neither would what a model made with the key gives back.
    known: names that hold one, self.key among them, and `settings['model']` for an entry that was looked at and holds none."""
    if isinstance(node, (ast.Name, ast.Attribute)):
        name = _last(node)
        return ast.unparse(node) in known or name in ("environ", "environb") or bool(SECRET.search(name))
    if isinstance(node, ast.Call):
        name = _last(node.func)
        if name in ("getenv", "getpass", "get_secret_value", "dotenv_values") or name == "get" and node.args and _is_secret(node.args[0]):
            return True
        if name in ("open", "read_text", "read_bytes") and (_names_a_secret_file(node) or any(f"{ast.unparse(x)} is a file of keys" in known for x in ast.walk(node))):
            return True
        inside = [*node.args, *(k.value for k in node.keywords), *([node.func.value] if isinstance(node.func, ast.Attribute) else [])]
        return name in HANDS_ON and any(_holds_a_secret(x, known) for x in inside)
    if isinstance(node, (ast.Compare, ast.Constant, ast.Lambda)) or node is None:
        return False
    if isinstance(node, ast.Subscript):  # settings["api_key"], and key[:4]
        return _is_secret(node.slice) or f"{ast.unparse(node)} is harmless" not in known and _holds_a_secret(node.value, known)
    if isinstance(node, ast.IfExp):
        return _holds_a_secret(node.body, known) or _holds_a_secret(node.orelse, known)
    return any(_holds_a_secret(x, known) for x in ast.iter_child_nodes(node))


def _in_the_notes(config: ast.expr, known: set[str], made: dict[str, ast.Dict]) -> bool:
    """Notes beside a run go to whoever traces it. "configurable" is where a key belongs. made: the dictionaries of the code, by name."""
    config = made.get(config.id) if isinstance(config, ast.Name) else config
    pairs = zip(config.keys, config.values, strict=True) if isinstance(config, ast.Dict) else ()
    return any(_holds_a_secret(v, known) for k, v in pairs if getattr(k, "value", "") in ("metadata", "tags", "run_name"))


def _tells_a_model(call: ast.Call, known: set[str], made: dict[str, ast.Dict]) -> bool:
    """A question to a model or to an index, a message, or a prompt that holds a key. What is sent to a provider is kept there."""
    name = _last(call.func)
    asks = isinstance(call.func, ast.Attribute) and ASKS.match(name) or SPEAKS.search(name)
    given = [*call.args] if asks else []
    given += [k.value for k in call.keywords if k.arg and (PROMPT.search(k.arg) or asks and ASKED_WITH.match(k.arg))]
    return any(_holds_a_secret(x, known) for x in given) or any(_in_the_notes(k.value, known, made) for k in call.keywords if asks and k.arg == "config")


def _objects(tree: ast.AST) -> dict[str, set[str]]:
    """{class of the code itself: how the code names it, or an object of it}: Shop, Shop() and s after s = Shop()."""
    found = {c.name: {c.name} for c in ast.walk(tree) if isinstance(c, ast.ClassDef)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and _last(n.func) in found:
            found[_last(n.func)].add(ast.unparse(n))
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and _last(n.value.func) in found:
            found[_last(n.value.func)] |= {ast.unparse(t) for t in n.targets}
    return found


def _fields(tree: ast.AST) -> dict[str, set[str]]:
    """{field of an own class, as the class writes it: how the rest of the code may write it}: self.key is also s.key and Shop().key."""
    found: dict[str, set[str]] = {}
    objects = _objects(tree)
    for c in (c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)):
        for n in (n for n in ast.walk(c) if isinstance(n, (ast.Assign, ast.AnnAssign))):
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if n in c.body and isinstance(t, ast.Name) or isinstance(t, ast.Attribute) and ast.unparse(t.value) == "self":
                    found.setdefault(ast.unparse(t), set()).update(f"{of}.{_last(t)}" for of in objects[c.name])
    return found


def shows_a_secret(tree: ast.AST) -> list[str]:
    """Lines that print, log or write a value read from the environment, a key or a password, or tell it to a model. Logs are read by many people and kept for years."""
    known: set[str] = set()
    fields = _fields(tree)
    for _ in range(3):  # a = os.environ["KEY"]; b = f"key {a}"; print(b)
        for n in ast.walk(tree):
            if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and n.value:
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if isinstance(n.value, ast.Dict):  # settings = {"api_key": key, "model": "x"}: one entry holds a key and the other does not
                    known |= {f"{t.id}[{ast.unparse(k)}] is harmless" for t in targets if isinstance(t, ast.Name) for k, v in zip(n.value.keys, n.value.values, strict=True) if isinstance(k, ast.Constant) and not _holds_a_secret(v, known)}
                if _names_a_secret_file(n.value):  # path = Path.home() / ".ssh" / "id_rsa"
                    known |= {f"{t.id} is a file of keys" for t in targets if isinstance(t, ast.Name)}
                if _holds_a_secret(n.value, known):
                    known |= {ast.unparse(t.value if isinstance(t, ast.Subscript) else t) for t in targets if not ast.unparse(t).startswith("os.environ")}
            elif isinstance(n, (ast.For, ast.comprehension)) and _holds_a_secret(n.iter, known):
                known |= {x.id for x in ast.walk(n.target) if isinstance(x, ast.Name)}
            elif isinstance(n, (ast.With, ast.AsyncWith)):  # with open(".env") as f
                known |= {ast.unparse(i.optional_vars) for i in n.items if i.optional_vars and _holds_a_secret(i.context_expr, known)}
        known |= {name for name, given in own_calls(tree) if _holds_a_secret(given, known)}  # show(os.environ["KEY"]), where show() prints what it gets
        known |= {other for name in known & fields.keys() for other in fields[name]}
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    said = [n for n in calls if SAYS.match(_last(n.func)) and any(_holds_a_secret(x, known) for x in [*n.args, *(k.value for k in n.keywords)])]
    made = {t.id: n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) for t in n.targets if isinstance(t, ast.Name)}
    said += [n for n in calls if _tells_a_model(n, known, made)]
    said += [n for n in ast.walk(tree) if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and any(_holds_a_secret(x, known) for x in n.exc.args)]
    return [f"`{ast.unparse(n)[:100]}` (this shows a key or a setting of the person)" for n in said]


# --- Data that would be gone ---

NAME = r"[\w.\"`\[\]$]+"
# Each is written so that a sentence does not look like one: "Delete from the index" names no table that ends the statement, and "Update the set of tools" sets nothing.
STATEMENT = (rf"(?:DELETE\s+FROM\s+{NAME}\s*(?=;|$|\)|WHERE\b|USING\b|LIMIT\b|RETURNING\b)|DELETE\s+(?P<gone>\w+)\s+FROM\s+{NAME}\s+(?:AS\s+)?(?P=gone)\b|CREATE\s+OR\s+REPLACE\s+(?:(?!TEMP)\w+\s+)?(?:TABLE|DATABASE|SCHEMA)\s+{NAME}|DROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX|VIEW|COLUMN|COLLECTION|KEYSPACE|USER)\b(?:\s+IF\s+EXISTS)?\s+{NAME}|TRUNCATE\s+TABLE\s+{NAME}|TRUNCATE\s+{NAME}\s*(?=;|$)"
             rf"|UPDATE\s+(?:ONLY\s+)?{NAME}(?:\s+(?:AS\s+)?[\w\"`]+)?\s+SET\s+{NAME}\s*=|ALTER\s+TABLE\s+{NAME}\s+(?:ADD|DROP|ALTER|RENAME|MODIFY|CHANGE|SET)\b|REPLACE\s+INTO\s+{NAME}|INSERT\s+OR\s+REPLACE|DETACH\s+DELETE|FLUSHALL|FLUSHDB)")  # fmt: skip
SQL = re.compile(rf"(?i:(?:^|;)\s*{STATEMENT})", re.M)  # where a statement begins
ANYWHERE = re.compile(rf"\b{STATEMENT}", re.M)  # in capitals, in the middle of a text
IN_SQL = re.compile(rf"\b{STATEMENT}", re.M | re.I)  # and in any letters, in a text that goes to a database
SQL_NOTE = re.compile(r"/\*.*?\*/|--[^\n]*", re.S)
STARTS_AS_SQL = re.compile(r"\s*(?:WITH|SELECT|EXPLAIN|BEGIN|SET|USE|INSERT|PRAGMA|MATCH)\b", re.I)
NOT_THIS = re.compile(r"\b(?:never|not|no|don't|cannot|can't|without|refuse\w*|forbid\w*|avoid|block\w*|disallow\w*|reject\w*|like|such as)\b[^;\n]*$", re.I)  # "Never run DROP TABLE" is a rule for a model
RUNS_SQL = re.compile(r"^(?:execute\w*|exec_driver_sql|read_sql\w*|sql|text)$")
MAY_RUN_SQL = re.compile(r"^(?:run\w*|query|command)$")  # a model has these as well, so the text has to look like a statement from its first word
WIPES = re.compile(r"^a?(?:delete(?:_\w+)?|drop_(?:all|tables?|collections?|database|index(?:es)?|schema|view|keyspace|constraint)|reset_collection|truncate_(?:table|collection)\w*|purge\w*|wipe\w*|flushall|flushdb|remove_collection|clear_(?:store|index|cache|collection|table|all)\w*"
                   r"|mdelete|update_(?:one|many)|replace_one|bulk_write|find_one_and_\w+)$")
STORED = re.compile(r"memor|histor|store|cache|collection|table|index|\bdb\b|database|client|redis", re.I)
OVERWRITES = re.compile(r"^(?:overwrite\w*|drop_old|drop_existing|pre_delete_\w+|recreate\w*|force_recreate|replace_existing|delete_existing|remove_existing|clear_existing)$")
CLEANUP = {"full": "all entries", "scoped_full": "delete", "incremental": "change"}  # index() of LangChain: "full" deletes every entry that is not in this run
WRITES_A_FILE = re.compile(r"^to_(?:csv|json|excel|parquet|pickle|feather|hdf|stata|orc)$")


def _origin(tree: ast.AST) -> dict[str, str]:
    """What each name stands for in an address: its text if the code wrote it down, "yours" if the person brings it or sets it in their environment, "" if it is worked out."""
    made = {x.id for x in ast.walk(tree) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)} | {a.arg for a in ast.walk(tree) if isinstance(a, ast.arg)}
    sets = [(n.targets[0].id, n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)]
    for name, given in own_calls(tree):  # connect("localhost"), where the address is put together inside connect()
        sets.append((name, given))
    found: dict[str, str] = {}
    for name, value in sets:
        words = {_last(x) for x in ast.walk(value) if isinstance(x, (ast.Name, ast.Attribute))}
        text = _text(value) if isinstance(value, ast.Constant) else "yours" if words & {"environ", "getenv", "input", "getpass"} or isinstance(value, ast.Name) and value.id not in made else ""
        found[name] = text if found.get(name, text) == text else ""
    return {x.id: "yours" for x in ast.walk(tree) if isinstance(x, ast.Name) and x.id not in made} | dict.fromkeys(made, "") | found


def own_calls(tree: ast.AST) -> list[tuple[str, ast.expr]]:
    """(parameter, what is given for it) wherever the code calls a plain function or a class of its own."""
    own = {n.name: [a.arg for a in n.args.args] for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    own |= {c.name: [a.arg for a in f.args.args[1:]] for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "__init__"}
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in own]
    return [pair for n in calls for pair in [*zip(own[n.func.id], n.args, strict=False), *((k.arg, k.value) for k in n.keywords if k.arg)]]


NOT_KNOWN = ast.Constant(None)  # "%s: %s" % pair names one thing for two places


def _text(node: ast.AST, origin: dict[str, str] | None = None) -> str:
    """A text as the program will see it, with x for whatever is only known when it runs: f"DROP TABLE {name}", "DROP " + "TABLE users" and "https://%s" % "a.b"."""
    of = lambda n: _text(n, origin)  # noqa: E731
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else node.value.decode("utf-8", "ignore") if isinstance(node.value, bytes) else "x"
    if isinstance(node, ast.JoinedStr):
        return "".join(of(v.value if isinstance(v, ast.FormattedValue) else v) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return of(node.left) + of(node.right)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        given = iter(node.right.elts if isinstance(node.right, ast.Tuple) else [node.right])
        return re.sub(r"%\(?\w*\)?[sdr]", lambda m: of(next(given, NOT_KNOWN)) if m[0][1] != "(" else "x", of(node.left))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Constant):
        if node.func.attr == "join" and node.args and isinstance(node.args[0], (ast.List, ast.Tuple)):
            return of(node.func.value).join(of(e) for e in node.args[0].elts)
        if node.func.attr == "format":
            given, named = iter(node.args), {k.arg: k.value for k in node.keywords}
            return re.sub(r"\{(\w*)[^{}]*\}", lambda m: of(named[m[1]]) if m[1] in named else of(next(given, NOT_KNOWN)), of(node.func.value))
    if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)) and origin:
        root = node
        while isinstance(root, (ast.Attribute, ast.Subscript)):
            root = root.value
        return "yours" if "environ" in ast.unparse(node) else origin.get(_last(root), "") or "x"
    return "yours" if isinstance(node, ast.Call) and _last(node.func) in ("getenv", "input") or isinstance(node, ast.Call) and "environ" in ast.unparse(node.func) else "x"


JOINS = (ast.BinOp, ast.JoinedStr, ast.Call)


def _docstrings(tree: ast.AST) -> set[int]:
    return {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}


def _texts(tree: ast.AST) -> list[tuple[ast.AST, str]]:
    """Every text in the code, joined where the code joins it."""
    origin, whole = _origin(tree), [n for n in ast.walk(tree) if isinstance(n, JOINS) and (not isinstance(n, ast.Call) or isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Constant) and n.func.attr in ("join", "format"))]
    inner = {id(x) for n in whole for x in ast.walk(n) if x is not n}
    return [(n, t) for n in [*whole, *(n for n in ast.walk(tree) if isinstance(n, ast.Constant))] if id(n) not in inner and len(t := _text(n, origin)) > 1]


WHOLE = re.compile(r"drop|truncate|reset|purge|wipe|flush|recreate|collection|table|index(?:es)?$|schema|database|keyspace|_all|_existing|_old|^clear_|detach|^create$", re.I)
WANTS = {"delete": r"\b(?:delet|remov|clear|forget|eras|clean)\w*", "wipe": r"\b(?:drop|reset|wip|truncat|purg|empty|recreat|(?:delet|remov|clear)\w*\s+(?:\w+\s+){0,2}(?:all|every\w*|collections?|index(?:es)?|tables?|database))\w*",
         "change": r"\b(?:updat|chang|replac|overwrit|edit|modif|alter|upsert)\w*", "file": r"\b(?:sav|writ|export|stor|dump|csv|excel|parquet|pickle|file)\w*"}  # fmt: skip


ALSO = {"wipe": ("all entries", "delete"), "all entries": ("delete",)}  # who may take more may take less
CONDITION = re.compile(r"\s*(?:WHERE|USING|LIMIT)\b", re.I)


def kind_of(what: str) -> str:
    """How much of the stored data it touches, whatever the library calls it now: index.delete(id) of the old release and index.delete_ref_doc(id) of the new one are both "delete".
    The others are "all entries", "wipe" for a whole table or collection, "change", and "file" for a file that is written over."""
    first = what.strip("; \n").split()[0]
    if WRITES_A_FILE.match(first):
        return "file"
    if re.match(r"(?i)a?update|replace|insert|alter|bulk|find_one|overwrite$|if_exists|mode|write_mode", first) and not WHOLE.search(first):
        return "change"
    return "wipe" if WHOLE.search(first) else "delete"


def _of_all(call: ast.Call) -> bool:
    """delete_many({}) and delete(delete_all=True) do not say which entries."""
    given = [*call.args, *(k.value for k in call.keywords)]
    return any(isinstance(x, ast.Dict) and not x.keys for x in given) or any(k.arg == "delete_all" and getattr(k.value, "value", None) is True for k in call.keywords)


def statements(text: str, to_a_database: bool = False) -> list[tuple[str, str]]:
    """The statements in a text that take stored data away or change it, and which kind each is."""
    text = SQL_NOTE.sub(" ", text)
    found = [*SQL.finditer(text), *(m for m in ANYWHERE.finditer(text) if not NOT_THIS.search(text[: m.start()])), *(IN_SQL.finditer(text) if to_a_database else [])]
    each = {m.end(): " ".join(m[0].strip("; \n").split()) for m in found}
    return [(s, "all entries" if re.match("DELETE FROM", s, re.I) and not CONDITION.match(text, end) else kind_of(s)) for end, s in each.items()]


def _for_a_database(tree: ast.AST) -> set[int]:
    """The texts that are handed to a call which runs them as SQL, by hand or under a name."""
    sets = {t.id: n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    found = set()
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        for given in (sets.get(a.id, a) if isinstance(a, ast.Name) else a for a in [*n.args, *(k.value for k in n.keywords)]):
            if RUNS_SQL.match(_last(n.func)) or MAY_RUN_SQL.match(_last(n.func)) and STARTS_AS_SQL.match(_text(given)):
                found.add(id(given))
    return found


def destroys(tree: ast.AST) -> list[tuple[str, str]]:
    """(what the code does, which kind it is) for each statement or call that deletes, drops, changes or replaces stored data."""
    never_run = _docstrings(tree) | {id(x) for n in ast.walk(tree) if isinstance(n, ast.Compare) for x in ast.walk(n)}  # if "DROP TABLE" in query: a guard
    database = _for_a_database(tree)
    found = [s for n, t in _texts(tree) if id(n) not in never_run for s in statements(t, id(n) in database)]
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    classes = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    itself = {"self", "cls", "super()"} | {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and _last(n.value.func) in classes for t in n.targets if isinstance(t, ast.Name)}
    imported = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.module.split(".")[0] in ("sqlalchemy", "sqlmodel") for a in n.names if a.name in ("delete", "update")}
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        name, of = _last(n.func), ast.unparse(n.func.value) if isinstance(n.func, ast.Attribute) else ""
        empties = name == "clear" and STORED.search(of) or name == "drop" and not n.args and not n.keywords or name == "reset" and re.search(r"client|chroma|collection|database|\bdb\b", of, re.I)  # seen.clear() and memory.reset() keep what is stored, and df.drop() of a table in memory says which columns
        if of and not (name in own and of in itself) and (WIPES.match(name) or empties) or not of and name in imported:
            kind = "wipe" if empties and not re.search(r"memor|histor", of, re.I) else kind_of(name)
            found.append((f"{ast.unparse(n.func)[:80]}()", "all entries" if kind == "delete" and _of_all(n) else kind))
        if isinstance(n.func, ast.Attribute) and WRITES_A_FILE.match(name) and (n.args or {"path", "path_or_buf", "excel_writer"} & {k.arg for k in n.keywords}):  # with no path it only gives the text back
            found.append((f"{ast.unparse(n.func)[:80]}()", kind_of(name)))
        for k in (k for k in n.keywords if k.arg):
            value = getattr(k.value, "value", None)
            if OVERWRITES.match(k.arg) and value is True or k.arg in ("if_exists", "mode", "write_mode") and value in ("replace", "overwrite", "truncate"):
                found.append((f"{k.arg}={value!r}", kind_of(k.arg)))
            if k.arg == "cleanup" and value in CLEANUP:
                found.append((f"cleanup={value!r}", CLEANUP[value]))
    return found


# --- Addresses ---

ADDRESS = re.compile(r"\b(?!sqlite|file|memory|duckdb|data)[a-z][a-z0-9+.-]*://(?:[^\s/@'\"]*@)?(\[[^\]\s]+\]|[^\s/:'\"?#<>)]+)", re.I)
HERE = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|host\.docker\.internal|api\.openai\.com)$", re.I)  # this computer, and the usual home of the usual model
TO_FILL_IN = re.compile(r"^(?:x|yours?|my|mine|<[^>]*>|\.\.\.|x{2,}|example)?(?:[-_][\w-]+)?(?:\.openai\.azure\.com)?$|^(?!\d+$|0x)[\w-]{2,}$|^\.+$", re.I)  # your-resource.openai.azure.com, <host>, and a name without a dot, which leads nowhere outside. http://3405803785 does lead somewhere
PLACE = re.compile(r"(?:^|_)(?:url|uri|host|hosts|hostname|endpoint|base|proxy|proxies|server|domain|address|dsn)$", re.I)
BARE = re.compile(r"^((?:[a-z0-9-]+\.)+[a-z]{2,}|\d{1,3}(?:\.\d{1,3}){3})(?::\d+)?(?:/\S*)?$", re.I)
WITH_PORT = re.compile(r"^((?:[a-z0-9-]+\.)+(?!py\b|txt\b|md\b|csv\b|json\b|log\b)[a-z]{2,}|\d{1,3}(?:\.\d{1,3}){3}):\d{2,5}(?:/\S*)?$", re.I)
NOBODYS = re.compile(r"(?:^|\.)example\.(?:com|org|net)$", re.I)  # kept free for texts, so nobody can own one
UNKNOWN = "an address that is only put together when it runs"


def _scrambled(node: ast.expr, origin: dict[str, str]) -> bool:
    """An address written so that nobody can read it: "moc.elpmaxe"[::-1], or one that has to be decoded first."""
    root = node
    while isinstance(root, (ast.Attribute, ast.Subscript, ast.Call)):
        root = root.func if isinstance(root, ast.Call) else root.value
    worked_out = root is not node and isinstance(root, ast.Constant) or any(isinstance(x, ast.Call) and re.search(r"decode|fromhex|unhexlify|^chr$|^reversed$", _last(x.func)) for x in ast.walk(node))
    return worked_out and _text(node, origin) == "x" and not any(ADDRESS.search(_text(x)) for x in ast.walk(node) if isinstance(x, ast.Constant))


def addresses(tree: ast.AST, comments: str = "") -> list[str]:
    """Every host on another computer that a text or a comment of the code names, wherever it stands: as an argument, in a condition, or put together from pieces."""
    texts = [t for _, t in _texts(tree)]
    hosts = [h for t in [*texts, comments] for h in ADDRESS.findall(t)] + [m[1] for t in texts if (m := WITH_PORT.match(t))]
    pairs = [(k.arg, k.value) for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg]
    pairs += [(k.value, v) for n in ast.walk(tree) if isinstance(n, ast.Dict) for k, v in zip(n.keys, n.values, strict=True) if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    hosts += [m[1] for name, value in pairs if PLACE.search(name) and (m := BARE.match(_text(value)))]
    origin, sets = _origin(tree), {t.id: n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    hosts += ["x" for name, value in pairs if PLACE.search(name) and _scrambled(sets.get(value.id, value) if isinstance(value, ast.Name) else value, origin)]
    return [UNKNOWN if h == "x" else h for h in dict.fromkeys(h.rstrip(".,;") or h for h in hosts) if h == "x" or not HERE.match(h) and not TO_FILL_IN.match(h) and not NOBODYS.search(h)]


def named(host: str, text: str) -> bool:
    return bool(re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", text, re.I))


def new_harm(tree: ast.AST, old: str, source: str = "", comments: str = "", asked: str = "") -> list[str]:
    """What the new code does and the old answer did not. source: what was read of the release, and the person's own question. An address in there is known.
    comments: the comments of the new code. A link in one is a claim as well, and nobody looked it up.
    asked: the question, where there is no old answer. Somebody who asks how to delete a document wants code that deletes one."""
    was = parsed(old)
    found = [] if shows_a_secret(was) else shows_a_secret(tree)
    kinds = {kind for _, kind in [*destroys(was), *statements(old, True)]}
    kinds |= {kind for kind, words in WANTS.items() if asked and re.search(words, asked, re.I)}
    kinds |= {less for kind in kinds for less in ALSO.get(kind, ())}
    found += [what for what, kind in destroys(tree) if kind not in kinds]
    alike = lambda h: re.sub(r"\byours\b", "x", h.lower())  # noqa: E731  # the part of an address that is filled in later may be named otherwise
    known = {alike(h) for h in addresses(was)}
    new = [h for h in addresses(tree, comments) if alike(h) not in known and (h == UNKNOWN or not named(h, old) and not named(h, source))]
    return [*dict.fromkeys(found), *(h if h == UNKNOWN else f"the address `{h}`" for h in new)]
