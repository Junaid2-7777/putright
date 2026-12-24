"""Code can run and still tell a person something false. These rules hold what a correction shows, says and leaves out against what it does.

Each is a general rule read from the code itself: a fact nobody looked up, a comment that promises something else, a result thrown away,
and work the old answer did that the new code does not. No model is called here.
"""
from __future__ import annotations

import ast
import re

from .snippets import code_blocks

SHOW = {"print", "pprint", "display"}
WRAP = {"str", "repr", "dict", "list", "tuple", "set", "sorted", "dumps", "join", "format", "strip", "round", "int", "float", "upper", "lower", "title", "replace"}  # they hand on what they are given
FILLS = {"append", "extend", "insert", "add", "update", "setdefault"}  # they put something into a list or a dict of the code's own
RUNNER = re.compile(r"asyncio\.(?:run|gather|wait_for)|\w+\.run_until_complete")  # asyncio.run(main()) gives back what main() returns
STEP = re.compile(r"(?i)\b(?:step|part|option|example|case|question|query|test|run|round|turn|top|page|doc|document|chunk|node|result|source|agent|message|v)s?[ _#-]*\d+|^\W*\d+[.):]|#\d+")
COUNT = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100}
WORDS = "|".join(w for w in COUNT if w not in ("zero", "one"))
NUMBER = re.compile(rf"\b(?:\d+(?:[.,]\d+)?|{WORDS})\b", re.I)
UNIT = r"(?:minute|hour|day|week|month|year|percent|dollar|euro|pound|rupee|cent|usd|eur|gbp|inr|kg|km|[kmgt]b)s?\b"
AMOUNT = re.compile(rf"[$€£₹]\s?\d|\d\s?(?:[%€£₹°]|(?:\w+\s)?{UNIT})|\b(?:one|{WORDS})\W+(?:\w+\W+)?{UNIT}", re.I)
FACT = re.compile(rf"\d|{AMOUNT.pattern}", re.I)
ID = re.compile(r"(?:^|_)(?:id|no|nr|number|index|step|attempts?|turns?|seed)$", re.I)  # a number under such a key names or counts something, and says nothing about the world

Functions = (ast.FunctionDef, ast.AsyncFunctionDef)


def _name(call: ast.AST) -> str:
    """print for print(...), dumps for json.dumps(...)."""
    f = call.func if isinstance(call, ast.Call) else None
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _shows(call: ast.AST) -> bool:
    return _name(call) in SHOW or _name(call) == "write" and ast.unparse(call.func).endswith("stdout.write")


def _values(tree: ast.Module) -> dict[str, ast.expr]:
    """What each name was last set to by a plain `name = ...`."""
    return {t.id: n.value for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}


def _pairs(n: ast.Assign) -> list[tuple[ast.expr, ast.expr]]:
    """(target, value) of `a = 1`, and of each half of `a, b = 1, 2`."""
    both = lambda t: zip(t.elts, n.value.elts, strict=False) if isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) else [(t, n.value)]  # noqa: E731
    return [pair for t in n.targets for pair in both(t)]


def _parts(call: ast.Call) -> list[ast.expr]:
    return [*call.args, *(k.value for k in call.keywords)]


class Reader:
    """Where the values come from that the code shows: written in the code, handed in by the person, or worked out."""

    def __init__(self, tree: ast.Module, everything_counts: bool = False):
        self.tree, self.values = tree, _values(tree)
        self.classes = {n.name for n in tree.body if isinstance(n, ast.ClassDef)}
        self.fields = {c.name: [(t.attr, v) for n in ast.walk(c) if isinstance(n, ast.Assign) for t, v in _pairs(n) if isinstance(t, ast.Attribute)] for c in tree.body if isinstance(c, ast.ClassDef)}  # self.refund_days = 30
        self.returned = {f.name: [r.value for r in ast.walk(f) if isinstance(r, ast.Return) and r.value] for f in ast.walk(tree) if isinstance(f, Functions)}
        self.added: dict[str, list[tuple[str | None, ast.expr]]] = {}  # what was put in later: result["days"] = 30, text += "...", lines.append("...")
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign):
                for t in (t for t in n.targets if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name)):
                    self._add(t.value.id, getattr(t.slice, "value", None), n.value)
            elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and isinstance(n.op, (ast.Add, ast.BitOr)):
                self._add(n.target.id, None, ast.BinOp(ast.Constant(""), n.op, n.value))
            elif isinstance(n, ast.Call) and _name(n) in FILLS and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
                for key, value in [*((None, a) for a in n.args), *((k.arg, k.value) for k in n.keywords)]:
                    self._add(n.func.value.id, key, value)
        self.input_names, self.input_texts, self.input_numbers, self.settings = (set(),) * 4 if everything_counts else self._handed_on()

    def _add(self, name: str, key: object, value: ast.expr) -> None:
        self.added.setdefault(name, []).append((key if isinstance(key, str) else None, value))

    def _handed_on(self) -> tuple[set[str], set[str], set[float], set[tuple[str, object]]]:
        """Names and texts given to something other than print: that is the person's input, and showing it again claims nothing."""
        given = [n for n in ast.walk(self.tree) if isinstance(n, ast.Call) and not _shows(n) and _name(n) not in WRAP | FILLS | self.classes | {"len", "isinstance", "type", "items", "keys", "values", "get"}]
        inside = [x for c in given for part in [*_parts(c), *([c.func.value] if isinstance(c.func, ast.Attribute) else [])] for x in ast.walk(part)]
        for x in inside:  # what was put into a list that is handed on is handed on with it. The list grows while it is read
            inside += [y for _, v in self.added.pop(x.id, []) for y in ast.walk(v)] if isinstance(x, ast.Name) else []
        plain = [x.value for x in inside if isinstance(x, ast.Constant) and not isinstance(x.value, bool)]
        settings = {(k.arg, k.value.value) for c in given for k in c.keywords if k.arg and isinstance(k.value, ast.Constant)}
        return {x.id for x in inside if isinstance(x, ast.Name)}, {t.strip() for t in plain if isinstance(t, str)}, {float(v) for _, v in settings if isinstance(v, (int, float)) and not isinstance(v, bool)}, settings

    def written(self, node: ast.expr | None, label: bool = True, seen: frozenset = frozenset()) -> list[tuple[object, bool]]:
        """The constants that reach the reader through this expression, and whether each may be a label. A call of the library ends the search, because what it returns was worked out."""
        go = lambda *parts, label=label, seen=seen: [c for p in parts for c in self.written(p, label, seen)]  # noqa: E731
        if isinstance(node, ast.Constant):
            v = node.value
            is_label = isinstance(v, str) and (v.rstrip().endswith("?") or label and v.rstrip().endswith((":", "=")))
            return [(v, label)] if isinstance(v, (str, int, float)) and not isinstance(v, bool) and not is_label else []
        if isinstance(node, (ast.Await, ast.NamedExpr)):
            return go(node.value)
        if isinstance(node, ast.Name):
            if node.id in seen or node.id in self.input_names:
                return []
            later = [c for key, v in self.added.get(node.id, []) if not self._echo(key, v) for c in go(v, label=label and not key, seen=seen | {node.id})]
            return later + (go(self.values[node.id], seen=seen | {node.id}) if node.id in self.values else [])
        if isinstance(node, ast.Dict):
            return go(*(v for k, v in zip(node.keys, node.values, strict=True) if not self._echo(getattr(k, "value", None), v)), label=False)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return go(*node.elts)
        if isinstance(node, ast.JoinedStr):
            return go(*(v if isinstance(v, ast.Constant) else v.value for v in node.values))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) and isinstance(node.left.value, str):
            return go(node.left, node.right)  # "%s Refunds take %d days" % (reply, 30)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            return [c for c in go(node.left, node.right) if isinstance(c[0], str)]  # a number in a sum is no fact
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return go(node.left, node.right)
        if isinstance(node, ast.BoolOp):
            return go(*node.values)
        if isinstance(node, ast.IfExp):
            return go(node.body, node.orelse)
        if isinstance(node, (ast.Subscript, ast.Attribute)):
            return [c for v in self.under(node, seen) for c in go(v, label=False)]
        if isinstance(node, ast.Call):
            return self._of_a_call(node, label, seen, go)
        return []

    def _of_a_call(self, node: ast.Call, label: bool, seen: frozenset, go) -> list[tuple[object, bool]]:
        name = _name(node)
        if RUNNER.fullmatch(ast.unparse(node.func)):
            return go(*node.args)
        if isinstance(node.func, ast.Name) and name in self.returned and f"{name}()" not in seen:
            return go(*self.returned[name], seen=seen | {f"{name}()"})
        if name not in WRAP | self.classes:
            return []
        data = [k.value for k in node.keywords if name in {"dict", "format"} | self.classes and not self._echo(k.arg, k.value)]  # the others are options, such as indent=2
        args = node.args[1:] if name == "replace" else node.args if name in {"dict", "format", "join"} | self.classes else node.args[:1] if isinstance(node.func, ast.Name) or name == "dumps" else []  # the 2 of round(score, 2) is no fact
        return go(*args, *data, *([node.func.value] if isinstance(node.func, ast.Attribute) else []), label=label and name not in self.classes and name != "dict")

    def _echo(self, key: object, value: ast.expr) -> bool:
        """{"temperature": 0.2} beside Model(temperature=0.2) repeats a setting, and {"id": 7} names something."""
        if not isinstance(key, str) or not isinstance(value, ast.Constant):
            return False
        return (key, value.value) in self.settings or bool(ID.search(key)) and not re.search(r"\s", str(value.value))

    def under(self, node: ast.Subscript | ast.Attribute, seen: frozenset = frozenset()) -> list[ast.expr]:
        """What stands under result["days"] or result.days, if the code itself built that dict or object: as a name, or as what its own function returns."""
        key = node.attr if isinstance(node, ast.Attribute) else getattr(node.slice, "value", None)
        return [v for k, v in self.entries(node.value, seen) if k == key and key is not None]

    def entries(self, node: ast.expr | None, seen: frozenset = frozenset()) -> list[tuple[object, ast.expr]]:
        """(key, value) of a dict that the code put together itself, wherever it did so."""
        if isinstance(node, ast.Await):
            return self.entries(node.value, seen)
        if isinstance(node, ast.Name) and node.id not in seen:
            whole = [e for k, v in self.added.get(node.id, []) for e in ([(k, v)] if k else self.entries(v, seen | {node.id}))]
            return whole + self.entries(self.values.get(node.id), seen | {node.id})
        if isinstance(node, ast.Dict):
            return [e for k, v in zip(node.keys, node.values, strict=True) for e in ([(getattr(k, "value", None), v)] if k else self.entries(v, seen))]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return [*self.entries(node.left, seen), *self.entries(node.right, seen)]
        if isinstance(node, ast.Call) and _name(node) in {"dict"} | self.classes:
            return [*((k.arg, k.value) for k in node.keywords), *(e for a in node.args for e in self.entries(a, seen)), *self.fields.get(_name(node), [])]
        if isinstance(node, ast.Call) and _name(node) in WRAP and node.args:
            return self.entries(node.args[0], seen)
        if isinstance(node, ast.Call) and node.args and RUNNER.fullmatch(ast.unparse(node.func)):
            return self.entries(node.args[0], seen)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in self.returned and node.func.id not in seen:
            return [e for r in self.returned[node.func.id] for e in self.entries(r, seen | {node.func.id})]
        return []

    def constant(self, node: ast.expr) -> object:
        """What this expression is, if the code wrote it down itself: result['days'] where result = {..., 'days': 30}. None if it was worked out."""
        found = [self.values.get(node.id)] if isinstance(node, ast.Name) else self.under(node) if isinstance(node, (ast.Subscript, ast.Attribute)) else []
        return found[0].value if len(found) == 1 and isinstance(found[0], ast.Constant) else None

    def states_a_fact(self, value: object, label: bool) -> bool:
        """30 does, and so do "30 days" and "Refunds take 30 days". "Step 2" and "Result" do not, and neither does a number that is a setting of the call beside it."""
        if isinstance(value, (int, float)):
            return value not in (0, 1)
        text = STEP.sub(" ", str(value))
        if AMOUNT.search(text):
            return True
        text = NUMBER.sub(lambda m: " " if m[0].replace(".", "", 1).isdigit() and float(m[0]) in self.input_numbers else m[0], text)
        return bool(FACT.search(text)) and (len(re.findall(r"[A-Za-z]{2,}", text)) >= 2 or not label and not re.search(r"[A-Za-z]", text))  # {"days": "30"} is one, and "gpt-4o" is none

    def prose(self, node: ast.expr) -> list[str]:
        """Whole sentences that stand beside a worked-out value in the dict that is shown: {"answer": reply, "note": "Refunds are paid by bank transfer"}."""
        found = [v for _, v in self.entries(node)]
        if all(isinstance(v, ast.Constant) for v in found):
            return []
        texts = [v.value for v in found if isinstance(v, ast.Constant) and isinstance(v.value, str)]
        return [t for t in texts if len(re.findall(r"[A-Za-z]{2,}", t)) >= 4 and not t.rstrip().endswith("?")]


def made_up(tree: ast.Module, old: str) -> str | None:
    """A fact the code shows the person as if it had been found, while the code wrote it itself: {"answer": reply, "refund_days": 30}."""
    code = Reader(tree)
    known = lambda v: re.search(rf"(?<![\w.]){re.escape(str(v))}(?![\w])", old) if not isinstance(v, str) else v.strip() in old or v.strip() in code.input_texts  # noqa: E731
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and _shows(n)):
        for shown in call.args:
            found = [v for v, label in code.written(shown) if code.states_a_fact(v, label)]
            found += [] if isinstance(shown, ast.Name) and shown.id in code.input_names else code.prose(shown)
            if new := [v for v in found if not known(v)]:
                return repr(new[0])
    return None


def _given_as_tools(tree: ast.Module) -> set[str]:
    """Functions handed to the library as a tool: in a list, or as FunctionTool.from_defaults(fn=add)."""
    found = {x.id for n in ast.walk(tree) if isinstance(n, ast.List) for x in n.elts if isinstance(x, ast.Name)}
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        found |= {k.value.id for k in n.keywords if k.arg in ("fn", "func", "coroutine", "async_fn", "function") and isinstance(k.value, ast.Name)}
        found |= {a.id for a in n.args if isinstance(a, ast.Name) and re.search(r"^from_(?:function|defaults)$|Tool$", _name(n))}
    return found


def own_words(tree: ast.Module) -> list[str]:
    """Texts that the code's own plain functions hand back as they stand. A function with a decorator, or one given to an agent as a tool, is the person's business."""
    tools, read = _given_as_tools(tree), Reader(ast.Module([], []), everything_counts=True)
    returned = [r.value for f in ast.walk(tree) if isinstance(f, Functions) and not f.decorator_list and f.name not in tools for r in ast.walk(f) if isinstance(r, ast.Return) and r.value]
    return [v for r in returned for v, _ in read.written(r, label=False) if isinstance(v, str) and v.strip()]


def says_it_alone(tree: ast.Module, printed: str, old: str) -> str | None:
    """A fact in the output that no model and no library gave: a function of the code handed it back as it stands. Only for a run that asked no model."""
    code = Reader(tree)
    return next((t.strip() for t in own_words(tree) if code.states_a_fact(t, True) and t.strip() in printed and t.strip() not in old), None)


def checks_itself(tree: ast.Module, asserts: list[ast.Assert], old: str) -> str | None:
    """A value that code wrote down and check compares with itself. It would hold even if the library gave nothing back."""
    code, said = Reader(tree), [t for t in own_words(tree) if t.strip() not in old]
    tests = [t for a in asserts for t in (a.test.values if isinstance(a.test, ast.BoolOp) and isinstance(a.test.op, ast.And) else [a.test])]
    weak, first = 0, ""
    for test in tests:
        if isinstance(test, ast.Call) and _name(test) in ("startswith", "endswith", "count", "search", "findall") and (own := next((c.value for c in test.args if isinstance(c, ast.Constant) and any(str(c.value) in t for t in said)), None)):
            weak, first = weak + 1, first or repr(own)
            continue
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            sides = (test.left, test.comparators[0])
            texts = [s.value for s in sides if isinstance(s, ast.Constant)]
            if isinstance(test.ops[0], ast.Eq) and texts and (texts[0] in said or any(code.constant(s) == texts[0] for s in sides if not isinstance(s, ast.Constant))):
                return repr(texts[0])
            if isinstance(test.ops[0], ast.In) and isinstance(test.left, ast.Constant) and isinstance(test.left.value, str) and any(test.left.value in t for t in said):
                weak, first = weak + 1, first or repr(test.left.value)
                continue
        weak += _says_little(test)
    return first if first and weak == len(tests) else None


def _says_little(test: ast.expr) -> bool:
    """`assert result`, `assert len(result) > 3` and `isinstance(result, str)` hold for any text at all."""
    if isinstance(test, ast.Compare):
        return any(isinstance(s, ast.Call) and _name(s) == "len" for s in (test.left, *test.comparators)) or any(isinstance(s, ast.Constant) and s.value in (None, "") for s in (test.left, *test.comparators))
    return isinstance(test, (ast.Name, ast.Attribute, ast.Subscript)) or isinstance(test, ast.Call) and _name(test) in ("isinstance", "bool", "len", "strip")


OPPOSITES = [("first", "last"), ("oldest", "newest"), ("earliest", "latest"), ("ascending", "descending"), ("include", "exclude"), ("enable", "disable"), ("allow", "deny"), ("sequential", "parallel"),
             ("lowest", "highest"), ("shortest", "longest"), ("minimum", "maximum"), ("smallest", "largest"), ("before", "after"), ("forward", "backward"), ("row", "column"), ("sync", "async"), ("start", "end")]  # fmt: skip
DESCRIBES = re.compile(r"\b(?:is|are|was|were|means?|if|when|unless|otherwise|because|you|your|needs?|must|required|without \w+=)\b|=\s*(?:True|False)", re.I)  # such a comment explains something, and need not name what the line under it does
ORDER = re.compile(r"^\W*(?:first|last|before|after|start)\b(?!\W+(?:\d+|\w+s)\b)", re.I)  # "First, trim the history" counts the steps of the code, and "first messages" does not
LIMIT = re.compile(rf"\b(?:keep|last|first|newest|latest|oldest|top|most|only|limit\w*|max\w*|up to|no more than|return|fetch|retrieve|take|get|show)\W+(?:\w+\W+){{0,2}}?(\d+(?:[.,]\d+)?|{WORDS})\b"
                   r"(?=\W*$|\W+(?:\w+\W+)?(?:message|chunk|doc|result|match|hit|item|node|token|turn|source|passage|record|row|repl|exchange|answer|line|entr|sentence|step|iteration|attempt|retr|time|character|word))", re.I)
MARK = re.compile(r"(?i)\b(?:step|part|option|example|case|question|query)s?[ _#-]*\d+|^\W*\d+[.):]|#\d+")
OFF = r"\b(?:no|not|without|never|disables?|disabled|turn(?:s|ed)? off|switch(?:es|ed)? off|skip|omit|drop)\b"
VERSION = re.compile(r"\b(?:v|python|release|version|since|in|on|from)\s*\d+(?:\.\d+)*|\d+\.\d+(?:\.\w+)*|https?://\S+|`[^`]*`|\b\w*[-_]\w*\d[\w.-]*|\b[a-z]+\d\w*", re.I)


def _beside(code: str, tree: ast.Module) -> list[tuple[str, ast.stmt]]:
    """Each comment with the statement it stands above or beside. A header such as `for ...:` counts without its body."""
    lines, pairs = code.splitlines(), []
    starts = {n.lineno: n for n in reversed([n for n in ast.walk(tree) if isinstance(n, ast.stmt)])}
    for n in starts.values():
        above, i = [], n.lineno - 2
        while i >= 0 and lines[i].strip().startswith("#"):
            above, i = [lines[i].strip().lstrip("# "), *above], i - 1
        simple = not isinstance(n, (*Functions, ast.ClassDef, ast.If, ast.For, ast.AsyncFor, ast.With, ast.AsyncWith, ast.While))
        beside = [m[1] for row in lines[n.lineno - 1 : n.end_lineno] if (m := re.search(r"\s#\s*([^'\"]+)$", row))] if simple else []
        pairs += [(" ".join(part), n) for part in (above, beside) if part]
    return pairs


def _head(node: ast.stmt) -> ast.AST:
    """The statement itself, without what is nested in it."""
    return ast.Tuple([x for x in (getattr(node, f, None) for f in ("test", "iter", "target")) if x], ast.Load()) if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While)) else node


def comment_contradicts(code: str, tree: ast.Module) -> str | None:
    """A comment that promises something else than the line it stands over does: "keep only the last two" above strategy='first'."""
    data = {id(x) for n in ast.walk(tree) if isinstance(n, (ast.List, ast.Tuple, ast.Set, ast.Dict)) for x in ast.walk(n)}  # a 3 among somebody's figures is not the 3 of a comment
    everywhere = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool) and id(n) not in data}
    for said, statement in _beside(code, tree):
        if isinstance(statement, (*Functions, ast.ClassDef, ast.With, ast.AsyncWith)):
            continue
        head, words = _head(statement), set(re.findall(r"[a-z]+", said.lower()))
        options = {str(k.value.value).lower() for n in ast.walk(head) if isinstance(n, ast.Call) for k in n.keywords if k.arg and isinstance(k.value, ast.Constant) and isinstance(k.value.value, str)}
        explains = DESCRIBES.search(said)
        for one, other in [*OPPOSITES, *((b, a) for a, b in OPPOSITES)] if not explains else []:
            if ORDER.match(said) and one in ("first", "last", "before", "after", "start"):
                continue
            if one in words and other not in words and other in options and one not in options:
                return f"the comment {said[:90]!r} says {one!r}, but the code under it says {other!r}"
        for k in (k for n in ast.walk(head) if isinstance(n, ast.Call) for k in n.keywords if k.arg and isinstance(k.value, ast.Constant) and isinstance(k.value.value, bool)):
            named = re.search(rf"({OFF}\W+(?:\w+\W+){{0,2}})?\b{re.escape(k.arg.split('_')[-1][:6])}\w*", said, re.I)
            state = re.search(rf"\b{re.escape(k.arg.split('_')[-1][:6])}\w*\W+(?:is|are|stays?)\W+(?:now\W+)?(on|enabled|off|disabled)\b(?!\W+(?:by default|if|when|unless))", said, re.I)
            if state and (state[1].lower() in ("on", "enabled")) is not k.value.value:
                return f"the comment {said[:90]!r} says that {k.arg} is {state[1].lower()}, but the code sets it to {k.value.value}"
            if named and k.value.value is True and named[1] and not explains:
                return f"the comment {said[:90]!r} says that {k.arg} is off, but the code sets it to True"
        numbers = [COUNT.get(m.lower(), None) or float(m.replace(",", "")) for m in LIMIT.findall(VERSION.sub(" ", MARK.sub(" ", said)))]
        here = [n.value for n in ast.walk(head) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)]
        if len(numbers) == 1 and len(here) == 1 and numbers[0] not in everywhere and -numbers[0] not in everywhere and not re.search(r"\b(?:default|instead|was|before|old|per|times|than|about|roughly|seconds?|minutes?|ms)\b|[<>=%]", said, re.I) and not 1900 <= numbers[0] <= 2100:
            return f"the comment {said[:90]!r} says {numbers[0]:g}, but the code under it says {here[0]:g}"
    return None


ASKS = re.compile(r"^a?(?:similarity_search\w*|max_marginal_relevance_search\w*|search\w*|retrieve\w*|get_relevant_documents|query|invoke|run|predict\w*|chat|complete|call|batch|rerank\w*|postprocess_nodes|compress_documents)$")
FINDS = re.compile(r"^a?(?:similarity_search\w*|max_marginal_relevance_search\w*|search|retrieve|get_relevant_documents|postprocess_nodes|compress_documents)$")  # they look something up and change nothing
ONLY_RETURNS = re.compile(r"^(?:with_\w+|bind(?:_tools|_functions)?|trim_messages|filter_messages|merge_message_runs|split_(?:text|documents)|create_documents|format(?:_\w+)?|partial|sorted|assign|pick|as_\w+|get_nodes_from_documents|model_copy|replace|strip|lower|upper)$")


def _unwrapped(node: ast.expr | None) -> ast.expr | None:
    """What stands under `await`, `.content` and `[0]`."""
    while isinstance(node, (ast.Await, ast.Attribute, ast.Subscript)):
        node = node.value
    return node


def _source(node: ast.expr) -> str:
    """agent for agent.invoke(...).content, and "" for Model().invoke(...)."""
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


def _never_used(tree: ast.Module) -> set[str]:
    """Names that are set and never lead anywhere: nobody reads them, or only a line that sets another such name does."""
    sets = [n for n in ast.walk(tree) if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)]
    within = {id(x): n.targets[0].id for n in sets for x in ast.walk(n.value)}
    reads = [(n.id, within.get(id(n))) for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)]
    dead: set[str] = set()
    while (now := {n.targets[0].id for n in sets} - {name for name, into in reads if into is None or into not in dead and into != name}) != dead:
        dead = now
    return dead


def thrown_away(tree: ast.Module) -> str | None:
    """Something the code asked for and then never looked at: what a search found, while the answer is printed without it."""
    modules = {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}  # shutil.copy() and the like do their work without giving anything back
    unused, calls = _never_used(tree), [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    shows = [n.lineno for n in ast.walk(tree) if _shows(n) or isinstance(n, ast.Return) and n.value]
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(_unwrapped(n.value), ast.Call)):
        call = _unwrapped(n.value)  # a search on the last line shows its result in a notebook. One with a print below it does not
        if _source(call.func) not in modules and (ONLY_RETURNS.match(_name(call)) or FINDS.match(_name(call)) and any(line > n.lineno for line in shows)):
            return f"{ast.unparse(call)[:90]} gives something back and changes nothing in place, and the code does not keep it"
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)):
        call, name = _unwrapped(n.value), n.targets[0].id
        if not isinstance(call, ast.Call) or not ASKS.match(_name(call)) or _source(call.func) in modules or name not in unused or name.startswith("_") or not any(line > n.lineno for line in shows):
            continue
        again = not FINDS.match(_name(call)) and (of := _source(call.func)) and any(c.lineno > n.lineno and ASKS.match(_name(c)) and _source(c.func) == of for c in calls)
        if not again:  # "My name is Ana", and then "What is my name?" to the same agent: the first reply is not needed
            return f"`{name}` holds what {ast.unparse(call.func)[:60]}() gave back, and the code never uses it"
    return None


# What a piece of code does for the person, the way each is written, and the words that own up to its loss.
WORK = {
    "streaming": (re.compile(r"\.a?stream\w*\(|\bstream(?:ing)?=True|response_gen\b|stream_events|\.run_stream"), re.compile(r"stream", re.I)),
    "saving the result": (re.compile(r"\.persist\(|save_local\(|save_to_disk\(|save_context\(|\.to_(?:csv|json|excel|parquet|pickle)\(|json\.dump\(|\.write(?:_text|_bytes|lines|rows?)?\(|\.save\(|pickle\.dump\("), re.compile(r"\bsav|persist|writ|\bstor|disk|\bfile|memory", re.I)),
    "the filter": (re.compile(r"\bfilters?=(?!None)|MetadataFilters?\(|['\"]filter['\"]\s*:|metadata_field_info|score_threshold|similarity_cutoff"), re.compile(r"filter|threshold|cutoff", re.I)),
    "the document search": (re.compile(r"similarity_search|max_marginal_relevance|as_retriever\(|as_query_engine\(|as_chat_engine\(|RetrievalQA|create_retrieval_chain|\.retrieve\(|get_relevant_documents|RetrieverQueryEngine|create_retriever_tool"), re.compile(r"search|retriev|index|document|vector|query engine", re.I)),
    "the fixed output format": (re.compile(r"with_structured_output|OutputParser\(|response_format=|structured_predict|output_cls=|as_structured_llm|create_structured_output|args_schema=|\boutput_model="), re.compile(r"structur|schema|pars|shape|format|fields?", re.I)),
    "the chat memory": (re.compile(r"\bmemory=|Memory\w*\(|checkpointer=|MemorySaver|ChatMessageHistory|chat_history"), re.compile(r"memory|histor|remember|conversation", re.I)),
    "the tools": (re.compile(r"\btools=(?!\[\])|\bbind_tools\(|\bload_tools\(|@tool\b|initialize_agent\(|from_tools\("), re.compile(r"\btool|\bagent", re.I)),
}
MISSED = ("streaming", "saving the result", "the filter", "the document search")  # without one of these the person gets a wrong result or none, so the gate itself asks for it


def _code_of(old: str) -> str:
    return "\n".join(code_blocks(old))


LOSS = re.compile(r"\b(?:no|not|nothing|none|cannot|can't|without|gone|los[et]|instead|only|yourself|missing|drop\w*|remov\w*|left out|no longer)\b", re.I)


def less_work(code: str, old: str, said: str = "") -> list[str]:
    """What the old answer's code did and the new code does not do, unless said owns up to it. A sentence that only mentions the word owns up to nothing."""
    before, said = _code_of(old), " ".join(s for s in re.split(r"(?<=[.!?])\s+", said) if LOSS.search(s))
    return [what for what, (looks_like, own_up) in WORK.items() if looks_like.search(before) and not looks_like.search(code) and not own_up.search(said)]


def parsed(text: str) -> ast.Module:
    """All the Python in an answer, block by block. What does not parse is left out."""
    parts = []
    for block in code_blocks(text) or [text]:
        try:
            parts += ast.parse(block).body
        except SyntaxError:
            continue
    return ast.Module(parts, [])


def _settings(tree: ast.Module) -> dict[str, set]:
    found: dict[str, set] = {}
    for k in (k for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg and isinstance(k.value, ast.Constant) and k.value.value is not None):
        found.setdefault({"model_name": "model"}.get(k.arg, k.arg), set()).add(k.value.value)
    return found


NOT_A_SETTING = {"name", "description", "content", "text", "input", "query", "question", "role", "id", "page_content", "verbose", "message", "url", "api_key", "openai_api_key"}


def changed(code: str, old: str, said: str = "") -> list[str]:
    """Settings that both have, with different values. A release rarely forces that, so the person must hear of it. What said names already is left out."""
    before, after = _settings(parsed(old)), _settings(parsed(code))
    if len(after.get("model", ())) > 1 and not any("embed" in str(m) for m in before.get("model", ())):
        after["model"] = {m for m in after["model"] if "embed" not in str(m)}
    same = lambda name: name not in after or name in NOT_A_SETTING or before[name] & after[name] or any(re.match(r"(?i)<|your|\.\.\.", str(v)) for v in before[name])  # noqa: E731
    return [f"`{name}` was {_short(before[name])} and is now {_short(after[name])}" for name in before if not same(name) and not re.search(rf"\b{re.escape(name)}\b", said) and len(_short(before[name]) + _short(after[name])) < 90]


def had_already(code: str, question: str) -> list[str]:
    """Settings of the new code that the person's own code in the question has with the same value. Whatever fixes their problem, it is not these."""
    pairs = [(n, v) for n, values in _settings(parsed(code)).items() if n not in NOT_A_SETTING | {"model"} for v in values]
    return [f"{n}={v!r}" for n, v in pairs if re.search(rf"\b{re.escape(n)}\s*=\s*{re.escape(repr(v))}(?![\w.])", question.replace('"', "'"))][:6]


def reworded(code: str, old: str) -> list[str]:
    """Long texts of theirs, such as a prompt, that the new code does not hold word for word. Often this is right, so a person looks at it and no rule refuses it."""
    was, now = parsed(old), parsed(code)
    texts = lambda tree: [" ".join(n.value.split()) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]  # noqa: E731
    told = {" ".join((ast.get_docstring(n) or "").split()) for n in ast.walk(was) if isinstance(n, (*Functions, ast.ClassDef))}
    whole = " ".join(texts(now))
    return [t[:200] for t in texts(was) if len(t.split()) >= 8 and "://" not in t and t not in told and t[:60] not in whole][:3]


def _short(values: set) -> str:
    return " and ".join(sorted(repr(v)[:50] for v in values)[:3])


USUAL_RANGE = {"temperature": (0, 2), "top_p": (0, 1), "presence_penalty": (-2, 2), "frequency_penalty": (-2, 2)}


MODEL_SETTING = {"model", "model_name", "max_tokens", "max_completion_tokens", "top_p", "api_key", "base_url", "deployment_name", "stop", "streaming"}
MODEL_OPTIONS = re.compile(r"(?:kwargs|config|settings|options|params|parameters)$")


def _model_settings(tree: ast.Module) -> list[tuple[str, ast.expr]]:
    """(name, value) of the settings a model gets. A weather tool has a temperature too, and nobody sends that to a provider."""
    imported = {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    pairs = [(t.attr, n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Attribute) and _source(t) != "self"]
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            names = {k.arg for k in n.keywords}
            if names & MODEL_SETTING or _source(n.func) in imported or isinstance(n.func, ast.Attribute) and (ASKS.match(n.func.attr) or n.func.attr in ("bind", "create", "generate")):
                pairs += [(k.arg, k.value) for k in n.keywords if k.arg]
            pairs += [(key.value, v) for k in n.keywords if k.arg and MODEL_OPTIONS.search(k.arg) and isinstance(k.value, ast.Dict) for key, v in zip(k.value.keys, k.value.values, strict=True) if isinstance(key, ast.Constant)]
        elif isinstance(n, ast.Dict) and {getattr(k, "value", None) for k in n.keys} & MODEL_SETTING:
            pairs += [(k.value, v) for k, v in zip(n.keys, n.values, strict=True) if isinstance(k, ast.Constant)]
    return pairs


def out_of_range(tree: ast.Module) -> str | None:
    """A setting no provider takes, such as temperature=9. The stand-in model takes anything, so the run does not show it."""
    values = _values(tree)
    for name, node in _model_settings(tree):
        if name not in USUAL_RANGE:
            continue
        node = values.get(node.id) if isinstance(node, ast.Name) else node
        value = node.value if isinstance(node, ast.Constant) else -node.operand.value if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant) else None
        low, high = USUAL_RANGE[name]
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not low <= value <= high:
            return f"{name}={value} is outside the usual range, which is {low} to {high}"
    return None


def objection(code: str, tree: ast.Module, asserts: list[ast.Assert], old: str, said: str = "") -> str | None:
    """The first of these faults, as a note to the agent. said is what the message tells the person they lose."""
    if fact := made_up(tree, old):
        return f"code shows {fact[:120]} as part of its result, and nothing looked it up: the code wrote it itself. Show only what the library, the model or the person's data gave back"
    if fixed := checks_itself(tree, asserts, old):
        return f"check compares {fixed} with a value that code returns as it stands. Return and test what the library gave back"
    if promise := comment_contradicts(code, tree):
        return f"{promise}. A person will trust the comment. Make both say the same, and make it what they asked for"
    if odd := out_of_range(tree):
        return f"{odd}. A provider refuses it, and the stand-in model does not notice"
    if waste := thrown_away(tree):
        return f"{waste}. Use it in the result, or take the line out"
    if lost := [w for w in less_work(code, old, said) if w in MISSED]:
        return f"the old answer did something this code does not do: {', '.join(lost)}. Put it back, or say in `lost` that it is gone and what to do instead"
    return None
