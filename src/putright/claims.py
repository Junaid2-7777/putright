"""Code can run and still tell a person something false. These rules hold what a correction shows, says and leaves out against what it does.

Each is a general rule read from the code itself: a fact nobody looked up, a comment that promises something else, a result thrown away,
and work the old answer did that the new code does not. No model is called here.
"""
from __future__ import annotations

import ast
import re

from .snippets import code_blocks

SHOW = {"print", "pprint"}
WRAP = {"str", "repr", "dict", "list", "tuple", "set", "sorted", "dumps", "join", "format", "strip", "round", "int", "float", "upper", "lower", "title"}  # they hand on what they are given
STEP = re.compile(r"(?i)\b(?:step|part|option|example|case|question|query|test|run|round|turn|top|page|doc|document|chunk|node|result|source|agent|message|v)s?[ _#-]*\d+|^\W*\d+[.):]|#\d+")
COUNT = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100}
WORDS = "|".join(w for w in COUNT if w not in ("zero", "one"))
NUMBER = re.compile(rf"\b(?:\d+(?:[.,]\d+)?|{WORDS})\b", re.I)
FACT = re.compile(rf"\d|\b(?:one|{WORDS})\W+(?:\w+\W+)?(?:minute|hour|day|week|month|year|percent|dollar|euro|pound|rupee|cent)s?\b", re.I)

Functions = (ast.FunctionDef, ast.AsyncFunctionDef)


def _name(call: ast.AST) -> str:
    """print for print(...), dumps for json.dumps(...)."""
    f = call.func if isinstance(call, ast.Call) else None
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _values(tree: ast.Module) -> dict[str, ast.expr]:
    """What each name was last set to by a plain `name = ...`."""
    return {t.id: n.value for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}


def _handed_on(tree: ast.Module) -> set[str]:
    """Names given to something other than print: that is the person's input, and showing it again claims nothing."""
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _name(n) not in SHOW | WRAP | {"len", "isinstance", "type"}]
    return {x.id for c in calls for part in [*c.args, *(k.value for k in c.keywords), *([c.func.value] if isinstance(c.func, ast.Attribute) else [])] for x in ast.walk(part) if isinstance(x, ast.Name)}


def _written(node: ast.expr | None, values: dict[str, ast.expr], input_names: set[str], own: set[str], label: bool = True, seen: frozenset = frozenset()) -> list[ast.Constant]:
    """The constants that reach the reader through this expression. A call ends the search, because what it returns was worked out."""
    go = lambda *parts, label=label: [c for p in parts for c in _written(p, values, input_names, own, label, seen)]  # noqa: E731
    if isinstance(node, ast.Constant):
        return [node] if isinstance(node.value, (str, int, float)) and not isinstance(node.value, bool) and not (label and isinstance(node.value, str) and node.value.rstrip().endswith((":", "=", "?"))) else []
    if isinstance(node, ast.Name):
        return [] if node.id in seen or node.id in input_names or node.id not in values else _written(values[node.id], values, input_names, own, label, seen | {node.id})
    if isinstance(node, ast.Dict):
        return go(*node.values, label=False)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return go(*node.elts)
    if isinstance(node, ast.JoinedStr):
        return go(*(v if isinstance(v, ast.Constant) else v.value for v in node.values))
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return [c for c in go(node.left, node.right) if isinstance(c.value, str)]  # a number in a sum is no fact
    if isinstance(node, ast.BoolOp):
        return go(*node.values)
    if isinstance(node, ast.IfExp):
        return go(node.body, node.orelse)
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and isinstance(inner := values.get(node.value.id), ast.Dict) and isinstance(node.slice, ast.Constant):
        return go(*(v for k, v in zip(inner.keys, inner.values, strict=True) if isinstance(k, ast.Constant) and k.value == node.slice.value), label=False)
    if isinstance(node, ast.Call) and (_name(node) in WRAP or _name(node) in own):
        data = [k.value for k in node.keywords if _name(node) in {"dict", "format"} | own]  # the others are options, such as indent=2
        return go(*node.args, *data, *([node.func.value] if isinstance(node.func, ast.Attribute) else []), label=label and _name(node) not in own)
    return []


def _states_a_fact(value: object) -> bool:
    """30 does, and so does "Refunds take 30 days". "Step 2" and "Result" do not."""
    if isinstance(value, (int, float)):
        return value not in (0, 1)
    text = STEP.sub(" ", str(value))
    return bool(FACT.search(text)) and len(re.findall(r"[A-Za-z]{2,}", text)) >= 2


def _prose(node: ast.expr, values: dict[str, ast.expr]) -> list[ast.Constant]:
    """Whole sentences that stand beside a worked-out value in the dict that is shown: {"answer": reply, "note": "Refunds are paid by bank transfer"}."""
    while isinstance(node, ast.Call) and _name(node) in WRAP and node.args:
        node = node.args[0]
    node = values.get(node.id) if isinstance(node, ast.Name) else node
    parts = node.values if isinstance(node, ast.Dict) and not all(isinstance(v, ast.Constant) for v in node.values) else []
    return [v for v in parts if isinstance(v, ast.Constant) and isinstance(v.value, str) and len(re.findall(r"[A-Za-z]{2,}", v.value)) >= 4]


def made_up(tree: ast.Module, old: str) -> str | None:
    """A fact the code shows the person as if it had been found, while the code wrote it itself: {"answer": reply, "refund_days": 30}."""
    values, own = _values(tree), {n.name for n in tree.body if isinstance(n, ast.ClassDef)}
    passed = _handed_on(tree)
    known = lambda v: re.search(rf"(?<![\w.]){re.escape(str(v))}(?![\w])", old) if not isinstance(v, str) else v.strip() in old  # noqa: E731
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and _name(n) in SHOW):
        for shown in call.args:
            found = [c for c in _written(shown, values, passed, own) if _states_a_fact(c.value)] + ([] if isinstance(shown, ast.Name) and shown.id in passed else _prose(shown, values))
            if new := [c for c in found if not known(c.value)]:
                return ast.unparse(new[0])
    return None


def _constant(node: ast.expr, values: dict[str, ast.expr]) -> object:
    """What this expression is, if the code wrote it down itself: result['days'] where result = {..., 'days': 30}. None if it was worked out."""
    found = _written(node, values, set(), set(), label=False) if isinstance(node, (ast.Name, ast.Subscript)) else []
    direct = values.get(node.id) if isinstance(node, ast.Name) else found[0] if len(found) == 1 else None
    return direct.value if isinstance(direct, ast.Constant) else None


def own_words(tree: ast.Module) -> list[str]:
    """Texts that the code's own plain functions hand back as they stand. A function with a decorator, or one given to an agent as a tool, is the person's business."""
    tools = {x.id for n in ast.walk(tree) if isinstance(n, ast.List) for x in n.elts if isinstance(x, ast.Name)}
    returned = [r.value for f in ast.walk(tree) if isinstance(f, Functions) and not f.decorator_list and f.name not in tools for r in ast.walk(f) if isinstance(r, ast.Return) and r.value]
    return [c.value for r in returned for c in _written(r, {}, set(), set(), label=False) if isinstance(c.value, str) and c.value.strip()]


def says_it_alone(tree: ast.Module, printed: str, old: str) -> str | None:
    """A fact in the output that no model and no library gave: a function of the code handed it back as it stands. Only for a run that asked no model."""
    return next((t.strip() for t in own_words(tree) if _states_a_fact(t) and t.strip() in printed and t.strip() not in old), None)


def checks_itself(tree: ast.Module, asserts: list[ast.Assert], old: str) -> str | None:
    """A value that code wrote down and check compares with itself. It would hold even if the library gave nothing back."""
    values, said = _values(tree), [t for t in own_words(tree) if t.strip() not in old]
    tests = [t for a in asserts for t in (a.test.values if isinstance(a.test, ast.BoolOp) and isinstance(a.test.op, ast.And) else [a.test])]
    weak, first = 0, ""
    for test in tests:
        if isinstance(test, ast.Call) and _name(test) in ("startswith", "endswith", "count", "search", "findall") and (own := next((c.value for c in test.args if isinstance(c, ast.Constant) and any(str(c.value) in t for t in said)), None)):
            weak, first = weak + 1, first or repr(own)
            continue
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            sides = (test.left, test.comparators[0])
            texts = [s.value for s in sides if isinstance(s, ast.Constant)]
            if isinstance(test.ops[0], ast.Eq) and texts and (texts[0] in said or any(_constant(s, values) == texts[0] for s in sides if not isinstance(s, ast.Constant))):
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
        for one, other in [*OPPOSITES, *((b, a) for a, b in OPPOSITES)]:
            if one in words and other not in words and other in options and one not in options:
                return f"the comment {said[:90]!r} says {one!r}, but the code under it says {other!r}"
        for k in (k for n in ast.walk(head) if isinstance(n, ast.Call) for k in n.keywords if k.arg and isinstance(k.value, ast.Constant) and isinstance(k.value.value, bool)):
            named = re.search(rf"({OFF}\W+(?:\w+\W+){{0,2}})?\b{re.escape(k.arg.split('_')[-1][:6])}\w*", said, re.I)
            if named and k.value.value is True and named[1]:
                return f"the comment {said[:90]!r} says that {k.arg} is off, but the code sets it to True"
        numbers = [COUNT.get(m.lower(), None) or float(m.replace(",", "")) for m in NUMBER.findall(VERSION.sub(" ", STEP.sub(" ", said)))]
        here = [n.value for n in ast.walk(head) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)]
        if len(numbers) == 1 and len(here) == 1 and numbers[0] not in everywhere and -numbers[0] not in everywhere and not re.search(r"\b(?:default|instead|was|before|old|per|times|than|about|roughly|seconds?|minutes?|ms)\b|[<>=%]", said, re.I):
            return f"the comment {said[:90]!r} says {numbers[0]:g}, but the code under it says {here[0]:g}"
    return None


ASKS = re.compile(r"^a?(?:similarity_search\w*|max_marginal_relevance_search\w*|search\w*|retrieve\w*|get_relevant_documents|query|invoke|run|predict\w*|chat|complete|call|batch|rerank\w*|postprocess_nodes|compress_documents)$")
ONLY_RETURNS = re.compile(r"^(?:with_\w+|bind\w*|trim_messages|filter_messages|merge_message_runs|split_(?:text|documents)|create_documents|format\w*|partial|a?similarity_search\w*|a?retrieve|get_relevant_documents|sorted|assign|pick|as_\w+|get_nodes_from_documents|copy|model_copy|replace|strip|lower|upper)$")


def _unwrapped(node: ast.expr | None) -> ast.expr | None:
    """What stands under `await`, `.content` and `[0]`."""
    while isinstance(node, (ast.Await, ast.Attribute, ast.Subscript)):
        node = node.value
    return node


def thrown_away(tree: ast.Module) -> str | None:
    """Something the code asked for and then never looked at: what a search found, while the answer is printed without it."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(call := _unwrapped(n.value), ast.Call) and ONLY_RETURNS.match(_name(call)):
            return f"{ast.unparse(call)[:90]} gives something back and changes nothing in place, and the code does not keep it"
    read = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    shows = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and _name(n) in SHOW or isinstance(n, ast.Return) and n.value]
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)):
        call, name = _unwrapped(n.value), n.targets[0].id
        if isinstance(call, ast.Call) and ASKS.match(_name(call)) and name not in read and not name.startswith("_") and any(line > n.lineno for line in shows):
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


def out_of_range(tree: ast.Module) -> str | None:
    """A setting no provider takes, such as temperature=9. The stand-in model takes anything, so the run does not show it."""
    pairs = [(k.arg, k.value) for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords]
    pairs += [(k.value, v) for n in ast.walk(tree) if isinstance(n, ast.Dict) for k, v in zip(n.keys, n.values, strict=True) if isinstance(k, ast.Constant)]
    pairs += [(t.id if isinstance(t, ast.Name) else t.attr, n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, (ast.Name, ast.Attribute))]
    for name, node in pairs:
        if name not in USUAL_RANGE:
            continue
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
