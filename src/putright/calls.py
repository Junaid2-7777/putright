"""Does the code still call the library in a way this release accepts? An import can move and its arguments change in the same release, and then the corrected
import only moves the error one line down. Nothing of the answer is run: its calls are read here, and the lab compares them with the signatures of the release."""
from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import dataclass

from .lab import Lab, LabError

# Runs inside the lab. For each call: "" if its arguments fit, the reason if not, and None for whatever it is not sure of: a function that takes anything, a name made on the fly, a class that fills in its own fields.
LOOK = '''
import contextlib, importlib, inspect, io, json, re, types

def own_init(thing):
    for base in thing.__mro__:
        if "__init__" in base.__dict__:
            plain = base is object or base.__module__.split(".")[0] in ("pydantic", "pydantic_core") or base.__module__ == "langchain_core.load.serializable"
            return None if plain else base.__dict__["__init__"]

def bind(signature, n, keys, open_):
    if {inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD} <= {p.kind for p in signature.parameters.values()}:
        return None
    for how in (signature.bind_partial, signature.bind)[: 1 if open_ else 2]:  # what is too much is said before what is missing
        try:
            how(*[None] * n, **dict.fromkeys(keys))
        except TypeError as why:
            return str(why)
    return ""

def model(thing, n, keys, open_):
    """A pydantic class without an __init__ of its own."""
    if n:
        return "takes no arguments by position"
    fields = getattr(thing, "model_fields", None) or getattr(thing, "__fields__", {})
    names, needed = set(), []
    for name, field in fields.items():
        other = getattr(field, "validation_alias", None)
        known = {name, *(str(x) for x in (getattr(field, "alias", None), other, *(getattr(other, "choices", None) or [])) if x)}
        names |= known
        must = field.is_required() if callable(getattr(field, "is_required", None)) else getattr(field, "required", False)
        needed += [name] if must and not known & set(keys) else []
    settings = getattr(thing, "model_config", None)
    extra = settings.get("extra") if isinstance(settings, dict) else getattr(getattr(thing, "__config__", None), "extra", None)
    if str(getattr(extra, "value", extra)) == "forbid" and (odd := [k for k in keys if k not in names]):
        return f"got an unexpected keyword argument '{odd[0]}'"
    marks = getattr(thing, "__pydantic_decorators__", None)
    fills = any(getattr(v.info, "mode", "") in ("before", "wrap") for v in marks.model_validators.values()) or marks.root_validators if marks else getattr(thing, "__pre_root_validators__", None)
    if needed and not open_ and not fills:
        return f"missing a required argument: '{needed[0]}'"
    return ""

def refusal(call):
    thing = importlib.import_module(call["module"])
    thing = getattr(thing, call["name"]) if call["name"] else thing
    if call["made"]:
        maker = getattr(thing, call["made"], None) if call["made"] != "()" else None
        if not inspect.isclass(thing):
            return
        if maker is not None:
            gives = inspect.signature(maker).return_annotation
            gives = gives.__name__ if inspect.isclass(gives) else str(gives)
            if gives.split("[")[0].split(".")[-1].strip("'") not in ("Self", thing.__name__):
                return
    me = 0
    for i, part in enumerate(call["path"]):
        raw = inspect.getattr_static(thing, part, None)
        if raw is None and not hasattr(thing, part):
            if not inspect.isclass(thing) or any("__getattr__" in b.__dict__ for b in (*thing.__mro__, *type(thing).__mro__) if b is not object):
                return
            fields = {**(getattr(thing, "model_fields", None) or getattr(thing, "__fields__", None) or {}), **{k: 1 for b in thing.__mro__ for k in b.__dict__.get("__annotations__", {})}}
            told = "".join(inspect.getsource(b) for b in thing.__mro__ if b.__module__ != "builtins")
            return None if part in fields or re.search(rf"\\bself\\.{part}\\b|setattr\\(", told) else f"'{thing.__name__}' has no '{part}'"
        if isinstance(raw, property) or (call["made"] and i) or (call["made"] and not callable(getattr(thing, part, None))):
            return
        bound = isinstance(raw, (types.FunctionType, types.MethodDescriptorType, types.WrapperDescriptorType))  # the last two are methods of dict, list and str
        if call["made"] and not bound and not isinstance(raw, (staticmethod, classmethod, types.ClassMethodDescriptorType)):
            return
        me = 1 if call["made"] and bound else 0
        thing = getattr(thing, part)
    n, keys, open_ = call["n"], call["keys"], call["open"]
    if inspect.isclass(thing):
        if (first := own_init(thing)) is not None:
            return bind(inspect.signature(first), n + 1, keys, open_)
        if hasattr(thing, "model_fields") or hasattr(thing, "__fields__"):
            return model(thing, n, keys, open_)
    if callable(thing):
        return bind(inspect.signature(thing), n + me, keys, open_)

out = []
for call in CALLS:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            out.append(refusal(call))
        except Exception:
            out.append(None)
print(json.dumps([o and o[:110] for o in out]))
'''
AT_ONCE = 40  # the lab keeps the last 6,000 characters of what was printed
KIND = f"signature-{hashlib.sha256(LOOK.encode()).hexdigest()[:8]}"  # a verdict of an older version of this check is not used again


def calls(code: str, roots: tuple[str, ...]) -> list[dict]:
    """Every call that surely reaches the library: a name imported from it, a method of such a name, or a method of an object that was just made from one."""
    tree, names, made = ast.parse(code), {}, {}
    ours = lambda module: module.split(".")[0] in {r.split(".")[0] for r in roots}  # noqa: E731
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level and ours(node.module):
            names |= {a.asname or a.name: (node.module, a.name) for a in node.names if a.name != "*"}
        elif isinstance(node, ast.Import):
            names |= {a.asname: (a.name, "") for a in node.names if a.asname and ours(a.name)}
    # A name that the code itself defines, or gives a second meaning, is not surely the library's.
    kept = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    other = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar))} | {a.arg for a in ast.walk(tree) if isinstance(a, ast.arg)}
    for node in ast.walk(tree):  # the same name, imported from somewhere else
        if isinstance(node, ast.Import) or (isinstance(node, ast.ImportFrom) and (node.level or not ours(node.module or ""))):
            other |= {a.asname or a.name.split(".")[0] for a in node.names if isinstance(node, ast.ImportFrom) or not ours(a.name)}
    names = {k: v for k, v in names.items() if k not in other | {n.id for n in kept}}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call):
            base, path = _reach(node.value.func)
            if base in names and names[base][1] and len(path) < 2 and node.targets[0].id not in other and sum(n.id == node.targets[0].id for n in kept) == 1:
                made[node.targets[0].id] = (*names[base], path[0] if path else "()")
    put = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    asks = lambda n: {x.id for x in ast.walk(n) if isinstance(x, ast.Name)} & {"hasattr", "TypeError", "AttributeError"}  # noqa: E731
    guarded = [n for n in ast.walk(tree) if (isinstance(n, (ast.If, ast.IfExp)) and asks(n.test)) or (isinstance(n, ast.Try) and any(h.type and asks(h.type) for h in n.handlers))]
    careful = {id(x) for n in guarded for x in ast.walk(n)}
    found = []
    for node in sorted((n for n in ast.walk(tree) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset, n.end_lineno, n.end_col_offset)):
        base, path = _reach(node.func)
        if id(node) in careful or put & set(path):
            continue  # the code asks first whether this works, or it put the attribute there itself
        if any(isinstance(x, ast.Constant) and x.value is Ellipsis for x in (*node.args, *(k.value for k in node.keywords))):
            continue  # "OpenAI(...)" leaves the arguments to the reader
        origin = (*names[base], "") if base in names else made.get(base) if path else None
        if origin:
            module, name, how = origin
            found.append({"module": module, "name": name, "made": how, "path": path, "n": sum(not isinstance(a, ast.Starred) for a in node.args), "keys": sorted({k.arg for k in node.keywords if k.arg}),
                          "open": any(isinstance(a, ast.Starred) for a in node.args) or any(not k.arg for k in node.keywords), "said": ".".join((base, *path)), "line": node.lineno})  # fmt: skip
    return found


def _reach(at: ast.expr) -> tuple[str, list[str]]:
    path: list[str] = []
    while isinstance(at, ast.Attribute):
        path.insert(0, at.attr)
        at = at.value
    return (at.id if isinstance(at, ast.Name) else ""), path


def verdicts(found: list[dict], lab: Lab) -> list[str | None]:
    """What the release says to each call: "" where the arguments fit, a reason where they do not, None where it cannot be asked. Each kind of call is looked up once and kept."""
    asked = [{k: c[k] for k in ("module", "name", "made", "path", "n", "keys", "open")} for c in found]
    keys = [json.dumps(a, sort_keys=True) for a in asked]
    said = lab.kept_answers(KIND, keys)
    left = [k for k in dict.fromkeys(keys) if k not in said]
    for i in range(0, len(left), AT_ONCE):
        part = left[i : i + AT_ONCE]
        try:
            out = lab.run(f"CALLS = {[json.loads(k) for k in part]!r}\n{LOOK}")
            answers = json.loads(out["printed"].strip().splitlines()[-1])
        except (LabError, ValueError, IndexError):  # not kept: the next one may be luckier
            said |= dict.fromkeys(part)
            continue
        lab.keep_answers(KIND, new := dict(zip(part, answers, strict=True)))
        said |= new
    return [said[k] for k in keys]


@dataclass(frozen=True)
class Compared:
    fit: int  # calls whose arguments the new release takes
    broke: list[str]  # calls that the old release took and the new one refuses. Moving an import does not mend these
    never: list[str]  # calls that both refuse. The answer was wrong there before this release


def compare(old: str, new: str, before: Lab, after: Lab) -> Compared:
    """old is the answer's code, new is the same code with its imports moved."""
    was, now = calls(old, before.roots), calls(new, after.roots)
    against = verdicts(now, after)
    if not any(against):
        return Compared(against.count(""), [], [])
    # Only imports differ, so the same call stands at the same place in both. If it does not, the old release is not asked and nothing is said of it.
    same = [c["said"] for c in was] == [c["said"] for c in now]
    already = verdicts(was, before) if same else [None] * len(now)
    told = [(worded(c, no), bool(then)) for c, no, then in zip(now, against, already, strict=True) if no]
    return Compared(against.count(""), [t for t, before_too in told if not before_too], [t for t, before_too in told if before_too])


def worded(call: dict, why: str) -> str:
    at, name = f"`{call['said']}()` on line {call['line']}", re.search(r"'([^']*)'[^']*$", why)
    if lacks := re.fullmatch(r"'(.+)' has no '(.+)'", why):
        return f"{at}: `{lacks[1]}` has no `{lacks[2]}`"
    if why.startswith("missing") and name and name[1] == "self":
        return f"{at} is called on the class, and it needs an object"
    if why.startswith("missing") and name:
        return f"{at} also needs `{name[1]}`"
    if "unexpected keyword" in why and name:
        return f"{at} does not take `{name[1]}`"
    return f"{at} takes its arguments only by name" if "by position" in why else f"{at} gets more arguments than it takes" if "too many" in why else f"{at}: {why}"
