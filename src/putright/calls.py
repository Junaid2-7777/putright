"""Does the code still call the library in a way this release accepts? An import can move and its arguments change in the same release, and then the corrected
import only moves the error one line down. Nothing of the answer is run: its calls are read here, and the lab compares them with the signatures of the release."""
from __future__ import annotations

import ast
import base64
import builtins
import hashlib
import json
import re
import sys
import zlib
from dataclasses import dataclass

from .lab import Lab, LabError

# Runs inside the lab. For each call: "" if the release takes it, the reason if not, and None for whatever it is not sure of: a function that takes anything, a name made on the fly, a class that fills in its own fields.
# It walks from the imported name, over what each step hands back, to the call: a removed method such as llm.predict() is found in the release itself and stands on no list of ours.
# A reason that begins with "?" is not certain by itself, so such a call counts only if the old release took it. Either it stands on an annotation, and the object may be of a
# subclass that has more, or on a keyword that the class swallows and nothing in it names.
LOOK = '''
import ast, base64, contextlib, importlib, inspect, io, json, re, textwrap, types, typing, zlib

PLAIN = ("pydantic", "pydantic_core", "typing", "typing_extensions", "builtins", "abc", "enum")  # their classes find a missing attribute no better than Python does

class Unsure(Exception):
    pass

def home(thing):
    return thing.__module__.split(".")[0]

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

def fields_of(thing):
    """{field of a pydantic class: every name it is taken under}"""
    found = {}
    for name, field in (getattr(thing, "model_fields", None) or getattr(thing, "__fields__", {})).items():
        other = getattr(field, "validation_alias", None)
        found[name] = {name, *(str(x) for x in (getattr(field, "alias", None), other, *(getattr(other, "choices", None) or [])) if x)}
    return found

def extra_of(thing):
    """What a pydantic class does with a keyword it does not know: "forbid", "allow", or it ignores it."""
    settings = getattr(thing, "model_config", None)
    extra = settings.get("extra") if isinstance(settings, dict) else getattr(getattr(thing, "__config__", None), "extra", None)
    return str(getattr(extra, "value", extra))

def quoted(functions):
    """The names these functions look up by hand in what they are given, such as an old name that is still taken."""
    return set(re.findall(r"""["'](\\w+)["']""", "".join(inspect.getsource(inspect.unwrap(getattr(f, "__func__", f))) for f in functions)))

def swallowed(thing, keys, known):
    """Such a class takes a keyword it knows nothing of without a word. Then the setting has no effect, or it goes on to a provider that refuses it."""
    if not (odd := [k for k in keys if k not in known]):
        return ""
    if extra_of(thing) == "allow":
        raise Unsure
    return f"?got an unexpected keyword argument '{odd[0]}'"

def named_by_init(thing):
    """Every keyword that the __init__ methods of this class name. Unsure if one of them keeps the others, or hands them to anything but the next __init__."""
    known = {x for names in fields_of(thing).values() for x in names}
    for first in (b.__dict__["__init__"] for b in thing.__mro__ if "__init__" in b.__dict__ and home(b) not in PLAIN):
        parts = list(ast.walk(ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(first)))).body[0]))
        rest = next((x.kwarg.arg for x in parts if isinstance(x, ast.arguments) and x.kwarg), None)
        inits = [x for x in parts if isinstance(x, ast.Call) and ast.unparse(x.func).endswith("__init__")]
        fine = [x.value for x in parts if isinstance(x, (ast.Attribute, ast.Subscript))] + [y for x in parts if isinstance(x, ast.Compare) for y in x.comparators]  # kwargs.pop("a"), "a" in kwargs
        fine = {id(x) for x in [*fine, *(k.value for c in inits for k in c.keywords)]}
        kept = any(isinstance(x, ast.Name) and x.id == rest and id(x) not in fine for x in parts)
        if kept or any(k.arg is None for x in parts if isinstance(x, ast.Call) and x not in inits for k in x.keywords):
            raise Unsure
        known |= {*inspect.signature(first).parameters} | quoted([first])
    return known

def model(thing, n, keys, open_):
    """A pydantic class without an __init__ of its own."""
    if n:
        return "takes no arguments by position"
    names, needed = fields_of(thing), []
    for name, field in (getattr(thing, "model_fields", None) or getattr(thing, "__fields__", {})).items():
        must = field.is_required() if callable(getattr(field, "is_required", None)) else getattr(field, "required", False)
        needed += [name] if must and not names[name] & set(keys) else []
    known = {x for each in names.values() for x in each}
    if extra_of(thing) == "forbid" and (odd := [k for k in keys if k not in known]):
        return f"got an unexpected keyword argument '{odd[0]}'"
    marks = getattr(thing, "__pydantic_decorators__", None)
    fills = any(getattr(v.info, "mode", "") in ("before", "wrap") for v in marks.model_validators.values()) or marks.root_validators if marks else getattr(thing, "__pre_root_validators__", None)
    if needed and not open_ and not fills:
        return f"missing a required argument: '{needed[0]}'"
    looks = [v.func for v in (*marks.model_validators.values(), *marks.root_validators.values())] if marks else getattr(thing, "__pre_root_validators__", None) or []
    return swallowed(thing, keys, known | quoted(looks))

def lacks(thing, part, made, sure):
    """This class, or an object of it, has no such attribute. Nothing is said if the attribute could be made on the fly."""
    if not inspect.isclass(thing):
        raise Unsure
    where = thing.__mro__ if made else (*thing.__mro__, *type(thing).__mro__)
    settings = getattr(thing, "model_config", None)
    if any("__getattr__" in b.__dict__ and home(b) not in PLAIN for b in where) or made and isinstance(settings, dict) and str(settings.get("extra")) == "allow":
        raise Unsure
    known = thing.model_fields if hasattr(thing, "model_fields") else getattr(thing, "__fields__", {})
    fields = {**known, **{k: 1 for b in thing.__mro__ for k in b.__dict__.get("__annotations__", {})}}
    told = "".join(inspect.getsource(b) for b in thing.__mro__ if home(b) not in PLAIN and "[" not in b.__name__)  # pydantic makes Runnable[str, str] on the fly, and Runnable itself comes after it
    if part in fields or re.search(rf"\\bself\\.{part}\\b|setattr\\(\\s*(?:self|cls)\\b", told):
        raise Unsure
    return ("" if sure else "?") + f"'{thing.__name__}' has no '{part}'"

def gives(maker, owner):
    """(the class of what a function hands back, True if it is surely that very class). Only its annotation is read."""
    plain = inspect.unwrap(getattr(maker, "__func__", maker))
    if inspect.iscoroutinefunction(plain) or inspect.isgeneratorfunction(plain) or inspect.isasyncgenfunction(plain):
        raise Unsure
    known, hint = inspect.signature(plain), inspect.signature(plain).return_annotation
    if isinstance(hint, str):
        if inspect.isclass(owner) and hint.strip("'\\"").split("[")[0] in ("Self", owner.__name__):
            return owner, True
        hint = eval(hint, dict(plain.__globals__))
    first = next(iter(known.parameters.values()), None)
    if inspect.isclass(owner) and (hint is owner or getattr(hint, "__name__", getattr(hint, "_name", "")) == "Self" or isinstance(hint, typing.TypeVar) and first is not None and hint.__name__ in str(first.annotation)):
        return owner, True
    hint = typing.get_origin(hint) or hint
    if not inspect.isclass(hint) or hint in (typing.Any, object, inspect.Signature.empty) or isinstance(hint, typing.TypeVar):
        raise Unsure
    return hint, False

def refusal(call):
    """Walk from the imported name to the call that is asked about. made: thing is a class, and what the code holds is an object of it."""
    thing = importlib.import_module(call["module"])
    thing, owner, made, sure, me = getattr(thing, call["name"]) if call["name"] else thing, None, False, True, 0
    *way, (n, keys, open_) = call["steps"]
    for i, step in enumerate(way):
        if isinstance(step, str):
            raw = inspect.getattr_static(thing, step, None)
            if raw is None and (made or not hasattr(thing, step)):
                if any(isinstance(later, list) for later in way[i:]):
                    raise Unsure  # an earlier call in this chain fails, and it is asked about by itself
                return lacks(thing, step, made, sure)
            if isinstance(raw, property):
                if not made:
                    raise Unsure
                (thing, _), sure = gives(raw.fget, thing), False
                continue
            bound = isinstance(raw, (types.FunctionType, types.MethodDescriptorType, types.WrapperDescriptorType))  # the last two are methods of dict, list and str
            if made and not bound and not isinstance(raw, (staticmethod, classmethod, types.ClassMethodDescriptorType)):
                raise Unsure
            thing, owner, made, me = getattr(thing, step), thing, False, int(made and bound)
        elif made or not inspect.isclass(thing):
            thing, exact = gives(next(b.__dict__["__call__"] for b in thing.__mro__ if "__call__" in b.__dict__) if made else thing, thing if made else owner)
            made, sure, me = True, sure and exact, 0
        else:
            made, sure = True, sure and not any("__new__" in b.__dict__ and home(b) not in PLAIN for b in thing.__mro__)
    if made:
        maker = next((b.__dict__["__call__"] for b in thing.__mro__ if "__call__" in b.__dict__), None)
        if maker is None:
            return ("" if sure else "?") + f"'{thing.__name__}' objects cannot be called"
        no = bind(inspect.signature(maker), n + 1, keys, open_)
    elif inspect.isclass(thing) and (first := own_init(thing)) is not None:
        no = bind(inspect.signature(first), n + 1, keys, open_)
        if no == "" and set(keys) - set(inspect.signature(first).parameters):  # only its **kwargs took that one
            no = swallowed(thing, keys, named_by_init(thing))
    elif inspect.isclass(thing) and (hasattr(thing, "model_fields") or hasattr(thing, "__fields__")):
        no = model(thing, n, keys, open_)
    elif callable(thing):
        no = bind(inspect.signature(thing), n + me, keys, open_)
    else:
        raise Unsure
    return no if sure or not no else "?" + no.lstrip("?")

out = []
for call in CALLS:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            out.append(refusal(call))
        except Exception:
            out.append(None)
print(base64.b64encode(zlib.compress(json.dumps([o and o[:110] for o in out]).encode())).decode())
'''
AT_ONCE = 250  # one container for so many. The lab keeps the last 6,000 characters of what was printed, so the reply is packed
KIND = f"signature-{hashlib.sha256(LOOK.encode()).hexdigest()[:8]}"  # a verdict of an older version of this check is not used again


class Read:
    """What each name in a piece of code stands for, as far as reading can tell: the library, something else that is surely not the library's, or nobody knows."""

    def __init__(self, code: str, roots: tuple[str, ...]):
        self.tree, self.tops = ast.parse(code), {r.split(".")[0] for r in roots}
        walk = list(ast.walk(self.tree))
        self.defined = {n.name for n in walk if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        self.in_functions = {id(x) for n in walk if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) for x in ast.walk(n)}
        self.names, self.foreign = {}, set()  # imported from the library, with every line that does so, and from somewhere else
        for node in sorted((n for n in walk if isinstance(n, (ast.Import, ast.ImportFrom))), key=lambda n: n.lineno):
            new = {}
            if isinstance(node, ast.ImportFrom) and node.module and not node.level and self._ours(node.module):
                new = {a.asname or a.name: (node.module, a.name, []) for a in node.names if a.name != "*"}
            elif isinstance(node, ast.Import):
                new = {a.asname: (a.name, "", []) for a in node.names if a.asname and self._ours(a.name)}
            for name, of in new.items():
                self.names.setdefault(name, []).append((node.lineno, of, node in self.tree.body))
            self.foreign |= {a.asname or a.name.split(".")[0] for a in node.names if isinstance(node, ast.ImportFrom) and (node.level or not self._ours(node.module or "")) or isinstance(node, ast.Import) and not self._ours(a.name)}
        # A name that the code itself defines, or gives a second meaning, is not surely the library's.
        self.stored = [n.id for n in walk if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
        self.other = self.defined | self.foreign | {n.name for n in walk if isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name} | {a.arg for a in walk if isinstance(a, ast.arg)}
        self.names = {k: v for k, v in self.names.items() if k not in self.other | set(self.stored)}
        self.set_at: dict[str, list[tuple[int, tuple | None]]] = {}  # `llm = ...` in one block of an answer and again in the next: each holds from its line on
        self._follow([n for n in walk if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value])

    def _ours(self, module: str) -> bool:
        return module.split(".")[0] in self.tops

    def _follow(self, sets: list[ast.stmt]) -> None:
        single = [(n, t.id) for n in sets if len(targets := n.targets if isinstance(n, ast.Assign) else [n.target]) == 1 and isinstance(t := targets[0], ast.Name)]
        top = [name for n, name in single if n in self.tree.body]
        self.plain = set()
        for n, name in sorted(single, key=lambda pair: pair[0].lineno):
            if name in self.other or self.stored.count(name) not in (1, top.count(name)):  # set in a loop, or in one of two branches
                continue
            base, steps = _way(n.value)
            of = self.meaning(base, n) if isinstance(n.value, (ast.Call, ast.Attribute)) else None
            self.set_at.setdefault(name, []).append((n.end_lineno, (*of[:2], [*of[2], *steps]) if of else None))
            if not of and self.no_library(n.value):
                self.plain.add(name)
            elif not of:
                self.plain.discard(name)

    def meaning(self, name: str, at: ast.AST) -> tuple | None:
        """(module, imported name, steps so far) of a name where it is used. Inside a function nobody knows when that runs, so there it must always mean the same."""
        if places := self.names.get(name):  # one answer may show the old class and the new one, both under the same name
            if all(of == places[0][1] for _, of, _ in places):
                return places[0][1]
            if id(at) in self.in_functions or not all(top for _, _, top in places):  # imported in one of two branches
                return None
            return next((of for line, of, _ in reversed(places) if line <= at.lineno), places[0][1])
        found = self.set_at.get(name, [])
        always = found[0][1] if found and all(f[1] == found[0][1] for f in found) else None
        if id(at) in self.in_functions:
            return always
        return next((of for line, of in reversed(found) if line < at.lineno), always)  # an answer may show the call first and how to make the object below it

    def no_library(self, node: ast.expr | None) -> bool:
        """Surely nothing of the library: a text, a list, or what a function of Python or of another package gave back."""
        if isinstance(node, (ast.Constant, ast.JoinedStr, ast.List, ast.Dict, ast.Set, ast.Tuple, ast.ListComp, ast.DictComp, ast.SetComp, ast.Compare)):
            return True
        while isinstance(node, (ast.Attribute, ast.Call, ast.Subscript, ast.Await)):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in self.plain:
                return False  # models["a"], and the list may hold anything
            node = node.func if isinstance(node, ast.Call) else node.value
        return isinstance(node, ast.Name) and (node.id in self.foreign or node.id in self.plain or node.id in PYTHON and node.id not in self.other) or isinstance(node, (ast.Constant, ast.JoinedStr))


PYTHON = set(dir(builtins)) - {"super"} | sys.stdlib_module_names  # an answer often leaves out `import json`
OF_TEXTS_AND_LISTS = {n for kind in (str, bytes, list, dict, set) for n in dir(kind)}  # strip(), append() and items() are what they are in every release


def _asks_first(read: Read) -> set[int]:
    """Calls under a question whether they work: hasattr, a look at the version, or a `try` that goes on in another way."""
    asks = lambda n: {x.id for x in ast.walk(n) if isinstance(x, ast.Name)} & {"hasattr", "TypeError", "AttributeError"}  # noqa: E731
    version = lambda n: any("version" in (getattr(x, "attr", "") or getattr(x, "id", "")).lower() for x in ast.walk(n))  # noqa: E731
    another_way = lambda h: any(isinstance(x, ast.Call) and read.meaning(_way(x)[0], x) for b in h.body for x in ast.walk(b))  # noqa: E731
    guarded = [n for n in ast.walk(read.tree) if (isinstance(n, (ast.If, ast.IfExp)) and (asks(n.test) or version(n.test))) or (isinstance(n, ast.Try) and any(h.type and asks(h.type) or another_way(h) for h in n.handlers))]
    return {id(x) for n in guarded for x in ast.walk(n)}


def _look(code: str, roots: tuple[str, ...]) -> tuple[list[dict], list[str]]:
    """(calls the lab can be asked about, calls that may be the library's and that reading cannot follow)"""
    read = Read(code, roots)
    put = {n.attr for n in ast.walk(read.tree) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    careful, found, unseen = _asks_first(read), [], []
    for node in sorted((n for n in ast.walk(read.tree) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset, n.end_lineno, n.end_col_offset)):
        base, steps = _way(node)
        of = read.meaning(base, node)
        if id(node) in careful:  # the code asks first whether this works, so it is no fault. Nobody compared it either
            unseen += [_short(node.func)] if of else []
            continue
        left_open = any(isinstance(x, ast.Constant) and x.value is Ellipsis for x in (*node.args, *(k.value for k in node.keywords)))  # "OpenAI(...)" leaves the arguments to the reader
        if not of or left_open or put & {s for s in steps if isinstance(s, str)}:  # or the code put the attribute there itself
            last = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if of or not (last in OF_TEXTS_AND_LISTS or last in read.defined or not last and base in read.defined or read.no_library(node)):
                unseen.append(_short(node.func))
            continue
        module, name, before = of
        said = base + "".join(f".{s}" if isinstance(s, str) else "()" for s in steps[:-1])
        found.append({"module": module, "name": name, "steps": [*before, *steps], "said": said, "line": node.end_lineno if "()" in said else node.lineno})
    return found, list(dict.fromkeys(unseen))


def calls(code: str, roots: tuple[str, ...]) -> list[dict]:
    """Every call that surely reaches the library: on a name imported from it, or on what such a call handed back, over any number of steps.
    steps leads from the imported name to the call: "attribute", or [positional arguments, keywords, more are added at run time]. The last one is the call itself."""
    return _look(code, roots)[0]


def unseen(code: str, roots: tuple[str, ...]) -> list[str]:
    """Calls that may well reach the library and that nobody can follow by reading: `llm.predict()` where llm is a parameter, `chain.run()` where chain = prompt | llm.
    Whoever says that the calls of an answer fit has to say that these were not looked at."""
    return _look(code, roots)[1]


def _short(at: ast.expr) -> str:
    """models[0].predict for models[0].predict(...), with nothing of what stands in the brackets."""
    if isinstance(at, ast.Attribute):
        return f"{_short(at.value)}.{at.attr}"
    return at.id if isinstance(at, ast.Name) else f"{_short(at.func)}()" if isinstance(at, ast.Call) else f"{_short(at.value)}[...]" if isinstance(at, ast.Subscript) else "(...)"


def _way(at: ast.expr) -> tuple[str, list]:
    """store.as_retriever(k=2).invoke is ("store", ["as_retriever", [0, ["k"], False], "invoke"]). The name is "" if it starts from something else."""
    steps: list = []
    while isinstance(at, (ast.Attribute, ast.Call)):
        if isinstance(at, ast.Attribute):
            steps.insert(0, at.attr)
            at = at.value
        else:
            steps.insert(0, [sum(not isinstance(a, ast.Starred) for a in at.args), sorted({k.arg for k in at.keywords if k.arg}), any(isinstance(a, ast.Starred) for a in at.args) or any(not k.arg for k in at.keywords)])
            at = at.func
    return (at.id if isinstance(at, ast.Name) else ""), steps


def verdicts(found: list[dict], lab: Lab) -> list[str | None]:
    """What the release says to each call: "" where it takes it, a reason where it does not, None where it cannot be asked. Each kind of call is looked up once and kept."""
    keys = [json.dumps({k: c[k] for k in ("module", "name", "steps")}, sort_keys=True) for c in found]
    said = lab.kept_answers(KIND, keys)
    left = [k for k in dict.fromkeys(keys) if k not in said]
    parts = [left[i : i + AT_ONCE] for i in range(0, len(left), AT_ONCE)]
    while parts:
        part = parts.pop()
        try:
            out = lab.run(f"CALLS = {[json.loads(k) for k in part]!r}\n{LOOK}")
            answers = json.loads(zlib.decompress(base64.b64decode(out["printed"].strip().splitlines()[-1])))
        except (LabError, ValueError, IndexError, zlib.error):  # too much at once, or one of them stopped the lab
            if len(part) > 20:
                parts += [part[: len(part) // 2], part[len(part) // 2 :]]
            else:  # not kept: the next one may be luckier
                said |= dict.fromkeys(part)
            continue
        lab.keep_answers(KIND, new := dict(zip(part, answers, strict=True)))
        said |= new
    return [said[k] for k in keys]


@dataclass(frozen=True)
class Compared:
    fit: int  # calls the new release takes
    broke: list[str]  # calls that the old release took and the new one refuses. Moving an import does not mend these
    never: list[str]  # calls that both refuse. The answer was wrong there before this release
    unread: tuple[str, ...] = ()  # calls nobody could compare: their type is only known when the code runs, or reading cannot follow where the name comes from
    about: tuple[tuple[str, str], ...] = ()  # the imported names (module, name) that the refused calls start from

    @property
    def fails(self) -> list[str]:
        return [*self.broke, *self.never]


def compare(old: str, new: str, before: Lab, after: Lab) -> Compared:
    """old is the answer's code, new is the same code with its imports moved."""
    was, (now, unread) = calls(old, before.roots), _look(new, after.roots)
    against = verdicts(now, after)
    fit, unread = against.count(""), [*(c["said"] for c, no in zip(now, against, strict=True) if no is None), *unread]
    if not any(against):
        return Compared(fit, [], [], tuple(dict.fromkeys(unread)))
    # Only imports differ, so the same call stands at the same place in both. If it does not, the old release is not asked and nothing is said of it.
    same = [c["said"] for c in was] == [c["said"] for c in now]
    already = verdicts(was, before) if same else [None] * len(now)
    broke, never, about = [], [], []
    for c, no, then in zip(now, against, already, strict=True):
        if no and (then == "" or not no.startswith("?")):
            (never if then else broke).append(worded(c, no))
            about.append((c["module"], c["name"]))
        elif no:
            unread.append(c["said"])
    return Compared(fit, broke, never, tuple(dict.fromkeys(unread)), tuple(dict.fromkeys(about)))


def worded(call: dict, why: str) -> str:
    why = why.removeprefix("?")
    at, name = f"`{call['said']}()` on line {call['line']}", re.search(r"'([^']*)'[^']*$", why)
    if lacks := re.fullmatch(r"'(.+)' has no '(.+)'", why):
        return f"{at}: `{lacks[1]}` has no `{lacks[2]}`"
    if "cannot be called" in why:
        return f"{at}: a `{name[1]}` object cannot be called"
    if why.startswith("missing") and name and name[1] == "self":
        return f"{at} is called on the class, and it needs an object"
    if why.startswith("missing") and name:
        return f"{at} also needs `{name[1]}`"
    if "unexpected keyword" in why and name:
        return f"{at} does not take `{name[1]}`"
    return f"{at} takes its arguments only by name" if "by position" in why else f"{at} gets more arguments than it takes" if "too many" in why else f"{at}: {why}"
