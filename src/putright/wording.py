"""The words around the code pass a gate as well: what they name must exist, and nothing the person had may vanish without being said."""
from __future__ import annotations

import ast
import re
from collections.abc import Callable

from .claims import NOT_A_SETTING
from .lab import Lab
from .moves import package_guesses
from .proof import MODEL_HOMES, TEST_WORDS
from .snippets import FENCE
from .wheels import names_in

EMPTY_TALK = re.compile(r"\bplaceholder\b|\blorem\b|\bTODO\b|\btbd\b", re.I)
# Settings that decide where the person's data goes, what it costs, or how hard their code works.
WATCHED = {"api_base", "base_url", "openai_api_base", "azure_endpoint", "azure_deployment", "deployment_name", "deployment_id", "api_version", "engine", "temperature", "max_tokens",
           "num_workers", "max_workers", "workers", "max_concurrency", "similarity_top_k", "top_k", "top_n", "k", "persist_dir", "persist_directory", "collection_name", "token_limit"}  # fmt: skip
RUNS_MODEL_CODE = re.compile(r"\b\w*(?:CodeInterpreter|PythonREPL|PythonAstREPL|CodeAct|PandasQueryEngine|PandasInstructionParser|create_pandas_dataframe_agent|CodeExecut)\w*")
SAFE_TALK = re.compile(r"\b(?:sandbox\w*|securely|safely|secure|safe|isolated)\b", re.I)
ANY_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def _trees(text: str) -> list[ast.Module]:
    found = []
    for block in ANY_FENCE.findall(text.replace("\r", "")):
        try:
            found.append(ast.parse(block))
        except SyntaxError:
            continue
    return found


def _still_there(k: ast.keyword, new: str, settings: dict[str, set[str]]) -> bool:
    """Is this argument in the new answer under another name? Then its texts and names are there, or a like-named setting has the same value: request_timeout=30 and timeout=30."""
    leaves = [n.id if isinstance(n, ast.Name) else n.value for n in ast.walk(k.value) if isinstance(n, ast.Name) or isinstance(n, ast.Constant) and isinstance(n.value, str)]
    if leaves:
        return all(" ".join(leaf.split()) in " ".join(new.split()) for leaf in leaves)
    return any(ast.unparse(k.value) in values and set(name.split("_")) & set(k.arg.split("_")) for name, values in settings.items())


def _root(at: ast.expr) -> str:
    while isinstance(at, (ast.Attribute, ast.Call, ast.Subscript, ast.Await)):
        at = at.func if isinstance(at, ast.Call) else at.value
    return at.id if isinstance(at, ast.Name) else ""


def _from_a_package(tree: ast.Module) -> set[str]:
    """Names that were imported, and names of what a call on one of those gave back."""
    known = {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for n in sorted((n for n in ast.walk(tree) if isinstance(n, ast.Assign)), key=lambda n: n.lineno):
        if _root(n.value) in known:
            known |= {t.id for t in n.targets if isinstance(t, ast.Name)}
    return known


def _settings_of(tree: ast.Module) -> list[tuple[ast.expr, ast.keyword]]:
    """Every setting with a name, and what it belongs to: Splitter(chunk_size=500), Splitter(**{"chunk_size": 500}), the same with a dict that has a name, and `Settings.chunk_size = 500` in a line of its own.
    A name, a sum or a negative number counts there too, as it does in a call, but not in "self.size = size": that is how a class of their own keeps what it was given."""
    dicts, found = {t.id: n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) for t in n.targets if isinstance(t, ast.Name)}, []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            for k in n.keywords:
                many = dicts.get(k.value.id) if isinstance(k.value, ast.Name) else k.value
                inside = zip(many.keys, many.values, strict=True) if not k.arg and isinstance(many, ast.Dict) else ()
                found += [(n.func, k)] if k.arg else [(n.func, ast.keyword(name.value, value)) for name, value in inside if isinstance(name, ast.Constant) and isinstance(name.value, str)]
        elif isinstance(n, ast.Assign):
            found += [(t, ast.keyword(t.attr, n.value)) for t in n.targets if isinstance(t, ast.Attribute) and (isinstance(n.value, ast.Constant) or isinstance(n.value, (ast.Name, ast.BinOp, ast.UnaryOp)) and _root(t) != "self")]
    return found


def _by_place(tree: ast.Module, packaged: set[str], has: Callable[[str], object]) -> list[str]:
    """Numbers that a class of a package got without a name, "Splitter(500, 50)", and that the new answer does not give. The call is named with them: nobody can tell what they set."""
    made = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _root(n.func) in packaged and (name := ast.unparse(n.func).split(".")[-1])[:1].isupper() and name.isidentifier()]
    out = []
    for n in made:
        gone = [ast.unparse(x) for x in n.args if isinstance(x, ast.Constant) and type(x.value) in (int, float) and not has(ast.unparse(x))]
        out += [f"{ast.unparse(n.func).split('.')[-1]}({', '.join(gone)})"] if gone else []
    return out


def gone_arguments(old: str, new: str) -> tuple[list[str], list[str]]:
    """Every argument and provider in the person's own code or the old answer that the new answer neither uses nor mentions, in two lists.

    First the settings: they decide where data goes, what it costs or how a package behaves, so the person hears of them. Then the rest, such as fields of their own data, for the operator."""
    has = lambda word: re.search(rf"(?<!\w){re.escape(word)}(?!\w)", new, re.I)  # noqa: E731
    first, then, rest, settings = {}, {}, {}, {}
    for m in re.finditer(r"\b(\w+)\s*=\s*(-?[\d.]+|True|False)\b", new):
        settings.setdefault(m[1], set()).add(m[2])
    for tree in _trees(old):
        homes = {a.asname or a.name: n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module for a in n.names if MODEL_HOMES.search(n.module) or "embedding" in n.module.lower()}
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        first |= dict.fromkeys(name for name in homes if name in called and not has(name))
        packaged = _from_a_package(tree)
        for owner, k in _settings_of(tree):
            value = getattr(k.value, "value", k.value)
            if k.arg in WATCHED and not has(k.arg):
                first[k.arg] = None
            elif k.arg in ("model", "model_name"):
                first |= {value: None} if isinstance(value, str) and not has(value) else {}
            elif k.arg not in NOT_A_SETTING and value is not None and not has(k.arg) and not _still_there(k, new, settings):
                (then if isinstance(value, (int, float, str)) and _root(owner) in packaged else rest)[k.arg] = None
        then |= dict.fromkeys(_by_place(tree, packaged, has))
    told = first | then
    return list(told), [name for name in rest if name not in told]


def left_out(old: str, new: str) -> list[str]:
    """The settings and providers among them."""
    return gone_arguments(old, new)[0]


def unknown_names(text: str, known: str, before: Lab, after: Lab) -> list[str]:
    """Paths of the library named in words or comments that exist in neither release."""
    tops = {r.split(".")[0] for r in after.roots}
    named = {w.rstrip("._") for w in re.findall(rf"(?<![\w./-])(?:{'|'.join(map(re.escape, tops))})(?:_\w+)?(?:\.\w+)+|(?<![\w./-])(?:{'|'.join(map(re.escape, tops))})_\w+", text)}
    wrong = []
    for path in sorted(named):
        if path in known:
            continue
        parts = path.split(".")
        tries = [(path, "")] + [(".".join(parts[:i]), parts[i]) for i in range(len(parts) - 1, 0, -1)]
        if not any(v == "ok" for lab in (after, before) for v in lab.probe(tries[:3]).values()):
            wrong.append(path)
    return wrong


def pinned(wanted: list[str], after: Lab) -> list[str]:
    """The same packages at the versions the lab tested, with the library itself. Newer ones often ask for a newer library, and then the tested code can fail."""
    if not wanted:
        return []
    here = after.versions([*wanted, after.package])
    return [f"{p}=={here[p]}" if p in here else p for p in dict.fromkeys([after.package, *wanted])]


def packages(code: str, before_text: str, after: Lab, released: str) -> tuple[list[str], list[str]]:
    """(packages to install first, imports that lead nowhere). A package the person's code already imported is not listed."""
    modules = sorted({n.module for n in ast.walk(ast.parse(code)) if isinstance(n, ast.ImportFrom) and n.module and not n.level} | {a.name for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Import) for a in n.names})
    found, nowhere = {}, []
    here = after.installs(modules)
    for module in modules:
        if re.search(rf"(?<!\w){re.escape(module)}(?!\w)", before_text):
            continue
        if here.get(module):
            found |= dict.fromkeys(here[module])
        elif any(module == r or module.startswith((r + ".", r + "_")) for r in {x.split(".")[0] for x in after.roots}) and after.probe([(module, "")])[(module, "")] != "ok":
            package = next((p for p, _ in [*package_guesses(module, []), (module.split(".")[0].replace("_", "-"), "")] if names_in(p, released)), None)
            found |= {package: None} if package else {}
            nowhere += [] if package else [module]
    return list(found), nowhere


def only_filled(code: str) -> list[str]:
    """Lists and dicts the code fills and never looks at. They were put there for the check, and the person has no use for them."""
    tree, filled, used = ast.parse(code), set(), set()
    kept = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, (ast.List, ast.Dict)) and not (getattr(n.value, "elts", None) or getattr(n.value, "keys", None))
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}  # fmt: skip
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(f := n.value.func, ast.Attribute) and f.attr in ("append", "extend", "add", "update") and isinstance(f.value, ast.Name):
            filled.add(id(f.value))
        elif isinstance(n, ast.Assign):
            filled |= {id(t.value) for t in n.targets if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in filled:
            used.add(n.id)
    return sorted(kept - used)


def runs_model_code(code: str) -> str:
    """The part of this code that runs programs an AI model wrote. "" if there is none."""
    found = RUNS_MODEL_CODE.search(code)
    return found[0] if found else ""


def objections(explanation: str, lost: str, code: str, supply: dict[str, str], expects: list[str], known: str, before: Lab, after: Lab, released: str) -> list[str]:
    """What is wrong with the words, as notes to the agent."""
    out, words = [], f"{explanation}\n{lost}"
    if len(explanation.strip()) < 25 or EMPTY_TALK.search(words):
        out.append("`explanation` is what the person reads first. Say in one or two sentences what changed and what replaces it")
    if (test := TEST_WORDS.search(words + "\n" + "\n".join(supply.values()))) and test[0].lower() not in known.lower():
        out.append(f"the text says {test[0]!r}. The person knows nothing about our test, so leave it out")
    if re.search(r"https?://|www\.|\bpip3? install\b", words):
        out.append("the text holds a link or an install command. Leave both out: the message adds the packages to install by itself, from published data")
    comments = "\n".join(re.findall(r"#.*", code))
    if (part := runs_model_code(code)) and (claim := SAFE_TALK.search(f"{words}\n{comments}")):
        out.append(f"the text says {claim[0]!r}, but {part} runs code that a model wrote. Unless you have read in its source that it is kept apart from the person's machine, do not call it safe")
    if wrong := unknown_names(f"{words}\n{comments}", known, before, after):
        out.append(f"the text names {', '.join(wrong)}, which exists in neither release")
    if bare := [n for n in expects if len(supply.get(n, "").strip()) < 8]:
        out.append(f"`supply` must show in a line or two of code how the person creates {', '.join(bare)}, or which of their own things it is")
    for name, how in supply.items():
        if re.search(rf"^\s*(from|import)\s|\b{re.escape(name)}\s*=|\bimport \w+$", how, re.M):
            try:
                _, nowhere = packages(FENCE.sub(r"\1", how), known, after, released)
            except SyntaxError:
                out.append(f"`supply` for {name} mixes words and code. Write lines of Python that run, or only plain words")
                continue
            if nowhere:
                out.append(f"`supply` for {name} imports {', '.join(nowhere)}, which is in no published package")
    return out
