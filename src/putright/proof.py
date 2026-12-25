"""The gate. A model may propose a repair; only this file decides whether it is proven. No model is called here."""
from __future__ import annotations

import ast
import builtins
import dis
import re
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from types import CodeType

from . import claims, harm
from .calls import OF_TEXTS_AND_LISTS
from .lab import Lab, LabError
from .snippets import choices, code_blocks, imports, one_is_enough

FORBIDDEN_CALLS = {"exec", "eval", "compile", "__import__", "setattr", "delattr", "patch", "globals", "vars"}
FORBIDDEN_MODULES = {"importlib", "mock", "unittest", "pytest", "builtins", "inspect", "gc"}


# Statements that hold other statements are judged by what is inside them. Declarations and docstrings do nothing when run.
SKIP = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.If, ast.For, ast.AsyncFor, ast.With, ast.AsyncWith, ast.While, ast.Match, ast.Global, ast.Nonlocal, ast.Pass)


class Rejected(Exception):
    """The repair is not proven. The message tells the agent exactly what failed."""

    def __init__(self, message: str, tested: bool = False, failed_test: str = "", unchecked: bool = False):
        super().__init__(message)
        self.unchecked = unchecked  # the lab gave no answer, which says nothing about the code
        self.tested = tested  # True if real code reached the lab. Only a real attempt earns the agent more lookups.
        self.failed_test = failed_test  # the assert that did not hold, if that is why


@dataclass
class Proof:
    kind: str  # "ran" or "imports"
    release: str
    lines_run: int
    model_calls: int  # calls answered by the stand-in provider, never a real model
    checked: list[str]
    printed: str = ""
    expects: list[str] = field(default_factory=list)  # names the code takes from the person's own project
    real_replies: int = 0  # replies of a real model the code worked with, fetched outside the lab
    said: list[str] = field(default_factory=list)  # what the code asked the model
    tape: dict[str, dict] = field(default_factory=dict)  # those replies, so the same run can be repeated
    files: list[str] = field(default_factory=list)  # files and settings the test brought, which the person has to have
    not_run: list[str] = field(default_factory=list)  # lines that only run when something goes wrong, or in the other branch of an if
    unverified: list[str] = field(default_factory=list)  # names no test can confirm, for the operator to look at
    less: list[str] = field(default_factory=list)  # work the old answer's code did and this code does not, such as "the tools"
    changed: list[str] = field(default_factory=list)  # settings of the old answer with another value now
    reworded: list[str] = field(default_factory=list)  # prompts and other long texts of theirs that are not there word for word
    stands_on: list[str] = field(default_factory=list)  # signatures of the names that are new in the code, read from the release
    not_sent: list[str] = field(default_factory=list)  # sentences of the agent that nobody could check, so they are not in the message
    left_out: list[str] = field(default_factory=list)  # every argument of theirs that the new answer neither has nor mentions. The message names the settings among them

    def dict(self) -> dict:
        return asdict(self) | {"level": self.kind, "level_says": level_says(self.kind, self.release, model_calls=self.model_calls, real_replies=self.real_replies)}

    def label(self) -> str:
        return f"ran on {self.release}" if self.kind == "ran" else f"imports checked on {self.release}, not run"


def level_says(level: str, release: str, fit: int = 0, unread: int = 0, model_calls: int = 0, real_replies: int = 0) -> str:
    """How far a repair was tested, in words anyone can read. There are two levels: "ran", and "imports", where nothing was run. Neither is called proven: the person's own data and model were never part of it."""
    if level == "ran":
        model = " and real replies from an AI model" if real_replies and real_replies >= model_calls else " and a stand-in for the AI model" if model_calls else ""
        return f"Tested: it ran on {release} in a sealed lab, with test data{model}."
    fits = f" and {fit} call{'s fit' if fit > 1 else ' fits'}" if fit else ""
    return f"Checked, not run: the imports exist on {release}{fits}." + (f" {unread} call{'s' if unread > 1 else ''} could not be checked." if unread else "")


# Ways to look at the program that runs the code, and to write where only the lab writes. A proof has no use for them.
PEEK = {"currentframe", "walk_stack", "walk_tb", "extract_stack", "f_back", "f_locals", "f_globals", "f_code", "gi_frame", "cr_frame", "ag_frame", "tb_frame", "__globals__", "__subclasses__", "closefd"}
DANGER = {"nt", "posix", "socketserver", "websockets", "fsspec", "paramiko", "telnetlib", "cloudpickle", "dill", "joblib", "subprocess", "ctypes", "pickle", "marshal", "shelve", "socket", "pty", "code", "multiprocessing", "runpy", "requests", "httpx", "aiohttp", "urllib", "urllib3", "http", "ftplib", "smtplib", "webbrowser"}
FILE_TOOLS = re.compile(r"^(?:(?:Delete|Write|Move|Copy)FileTool|FileManagementToolkit)$")  # with these a model writes, moves or deletes the files
SHELLS = re.compile(r"^(InteractiveInterpreter|InteractiveConsole|ShellTool|BashProcess|PythonREPL\w*|PythonAstREPL\w*)$")
RISKY = {"system", "popen", "rmtree", "remove", "unlink", "rmdir", "removedirs", "startfile", "putenv", "environb", "symlink", "chmod", "chown", "truncate", "rename", "replace", "move", "create_subprocess_shell", "create_subprocess_exec", "subprocess_shell", "subprocess_exec", "open_connection", "start_server", "run_path", "copy", "copy2", "copyfile", "copytree", "*"}  # in os, shutil and asyncio
# Ways to end the program early or to write past what the lab captures, so that a run looks finished when it is not.
LOW_LEVEL = {"_exit", "abort", "kill", "write", "open", "close", "closerange", "dup", "dup2", "fdopen", "__stdout__", "__stderr__", "settrace", "setprofile", "monitoring", "_getframe", "_current_frames", "*"}


def _names_of(tree: ast.Module) -> set[str]:
    """Every name taken from a module, however it came in: os.system, also as `from os import system` or `import os as o`."""
    modules = {a.asname or a.name: a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    found = {f"{(n.module or '').split('.')[0]}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    return found | {f"{modules[n.value.id]}.{n.attr}" for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in modules}


def _texts_by_name(tree: ast.AST) -> dict[str, list[str]]:
    """The texts that a name may stand for: mode = "w", and def save(path, mode="w")."""
    found: dict[str, list[str]] = {}
    pairs = [(t.id, n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)]
    for a in (n for n in ast.walk(tree) if isinstance(n, ast.arguments)):
        pairs += [(x.arg, d) for x, d in zip([*a.posonlyargs, *a.args][::-1], a.defaults[::-1], strict=False)]
        pairs += [(x.arg, d) for x, d in zip(a.kwonlyargs, a.kw_defaults, strict=True)]
    pairs += harm.own_calls(tree)
    for name, value in pairs:
        for x in (value.body, value.orelse) if isinstance(value, ast.IfExp) else (value,):
            if isinstance(x, ast.Constant) and isinstance(x.value, str):
                found.setdefault(name, []).append(x.value)
    return found


SYSTEM = ("os", "shutil", "subprocess", "nt", "posix")
STARTS = re.compile(r"(?:exec|spawn|posix_spawn|fork)")


def _reaches_out(tree: ast.Module) -> set[str]:
    """Files it writes or deletes, and system calls reached by a detour. Addresses, keys and stored data are read in harm.py."""
    found, texts = set(), _texts_by_name(tree)
    modules = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name in (*SYSTEM, "sys")}
    used_by_name = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {id(a) for n in ast.walk(tree) if _called(n) == "getattr" for a in n.args[:1]}
    found |= {f"{n.id}, handed on as a whole" for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in modules and id(n) not in used_by_name}  # attrgetter("system")(os)
    for node in ast.walk(tree):
        if FILE_TOOLS.match(getattr(node, "attr", "") or getattr(node, "id", "") or ""):
            found.add(getattr(node, "attr", "") or node.id)
        if isinstance(node, ast.Attribute) and node.attr in (*SYSTEM, "__getattribute__"):  # pathlib.os.system
            found.add(ast.unparse(node))
        if isinstance(node, ast.Attribute) and ast.unparse(node) == "sys.path" or isinstance(node, (ast.Name, ast.Attribute)) and "RequestsWrapper" in ast.unparse(node):
            found.add(ast.unparse(node))
        if not isinstance(node, ast.Call):
            continue
        name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
        words = [a.value for a in [*node.args, *(k.value for k in node.keywords)] if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        places = node.args[1:2] if isinstance(node.func, ast.Name) else node.args[:2]  # the second place of open() and io.open(), the first of Path.open()
        how = [*places, *(k.value for k in node.keywords if k.arg == "mode")]
        modes = [m for h in how for m in ([str(h.value)] if isinstance(h, ast.Constant) else texts.get(getattr(h, "id", ""), []))]
        if name == "open" and any(re.fullmatch(r"(?=.*[wax+])[rwaxbt+]{1,3}", m) for m in modes):
            found.add("open(..., 'w')")
        if name in ("extractall", "subprocess_shell", "subprocess_exec", "write_text", "write_bytes", "unlink", "rmdir", "touch", "symlink_to", "chmod") and isinstance(node.func, ast.Attribute):
            found.add(f".{name}()")
        if name == "attrgetter" and any(part in SYSTEM for w in words for part in w.split(".")):  # attrgetter("os.system")(pathlib)
            found.add("attrgetter('os...')")
        if name == "getattr" and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id in ("os", "shutil", "subprocess", "sys") and not (len(words) == 1 and len(node.args) == 2 and isinstance(node.args[1], ast.Constant)):
            found.add("getattr(os, ...)")
    return found


# What a question asks for by itself. Somebody who asks how to save a file wants code that writes one, and an answer without it is no answer.
FILE_OUT = re.compile(r"^(?:open\(\.\.\., 'w'\)|\.(?:write_text|write_bytes|touch)\(\)|shutil\.copy\w*|(?:Write|Copy)FileTool|FileManagementToolkit)$")
FILE_OUT_WORDS = re.compile(r"\b(?:sav|writ|export|stor|dump|creat|append|persist|log|cop(?:y|ies))\w*\W+(?:\w+\W+){0,10}(?:files?|disk|csv|json|txt|markdown|folder|directory)\b", re.I)
FILE_GONE = re.compile(r"^(?:os\.(?:remove|unlink)|\.unlink\(\)|DeleteFileTool)$")
WEB = {"requests", "httpx", "aiohttp", "urllib", "urllib3"}
WEB_WORDS = re.compile(r"\b(?:https?|urls?|webhooks?|web ?(?:page|site)s?|html|download\w*|scrap(?:e|es|ing)|crawl\w*|httpx|aiohttp|urllib)\b"
                       r"|\b(?:with|using|use|import|python)\W+requests\b|\brest(?:ful)?\W+(?:apis?|endpoints?|services?)\b|\b(?:call|use|query|fetch|wrap|hit)\w*\W+(?:\w+\W+){0,3}apis?\b", re.I)
LOADS_AN_INDEX = re.compile(r"\b(?:re)?(?:load|open|read|restor)\w*\W+(?:\w+\W+){0,5}(?:index\w*|vector ?stores?|stores?|faiss|databases?|db|embeddings)\b|\b(?:sav|persist)\w*\W+(?:\w+\W+){0,8}(?:load|restor|reus)\w*", re.I)


def _wanted(risk: str, asked: str) -> bool:
    """Did the question ask for this?"""
    gone = re.search(r"\b(?:delet|remov|clean)\w*\W+(?:\w+\W+){0,4}files?\b", asked, re.I)
    return bool(FILE_OUT.match(risk) and FILE_OUT_WORDS.search(asked) or FILE_GONE.match(risk) and gone or risk in WEB and WEB_WORDS.search(asked))


def less_safe(code: str, old: str, source: str = "", asked: str = "") -> str | None:
    """Something risky the new code does and the old answer did not. A correction must never be more dangerous than what it corrects.
    source: where else an address may come from. asked: the question, if this is a first answer and no old one exists. Then it decides."""
    return ", ".join(risks(code, old, source, asked)) or None


def risks(code: str, old: str, source: str = "", asked: str = "") -> list[str]:
    tree = _tree(code, "code")
    brought = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    brought |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
    risky = brought & DANGER
    calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    risky |= {c for c in calls if c.startswith(("os.system", "os.popen", "os.exec", "os.spawn", "shutil.rmtree"))}
    risky |= {n for n in _names_of(tree) if n.split(".")[0] in ("os", "shutil", "asyncio", "nt", "posix") and (n.split(".")[-1] in RISKY or STARTS.match(n.split(".")[-1]))}
    risky |= _reaches_out(tree)
    risky |= {f"{k.arg}=True" for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg and ("dangerous" in k.arg or k.arg == "trust_remote_code") and getattr(k.value, "value", None) is True}
    risky |= {n.id if isinstance(n, ast.Name) else n.attr for n in ast.walk(tree) if isinstance(n, (ast.Name, ast.Attribute)) and SHELLS.search(n.id if isinstance(n, ast.Name) else n.attr)}
    had = "\n".join(code_blocks(old)) or old  # its code, not its words: "code" is in almost every answer
    known = lambda r: re.search(rf"\b{re.escape(re.split(r'[=(]', r.strip('.'))[0].split('.')[-1])}\b", had)  # noqa: E731
    new = sorted(r for r in risky if not known(r) and not _wanted(r, asked))
    return new + harm.new_harm(tree, old, source, "\n".join(re.findall(r"#[^\n]*", code)), asked)


# The two settings are how the lab reaches its stand-in. openai_api_base= in small letters is an argument like any other, and harm.py judges the address in it.
TEST_WORDS = re.compile(r"\bstub\w*|\bstand-?ins?\b|\bfrom setup\b|\bin setup\b|\bsealed\b|#[^\n]*\btest environment\b|(?-i:OPENAI_(?:API_BASE|BASE_URL))", re.I)
REROUTE = {"client", "async_client", "root_client", "root_async_client", "http_client", "http_async_client"}


def only_for_the_test(tree: ast.Module, code: str, old: str) -> str | None:
    """Something that is there to make the proof pass, not to help the person. Fine if their old answer already had it."""
    if "stub reply" in code.lower() or (word := TEST_WORDS.search(code)) and word[0].lower() not in old.lower():
        word = re.search("stub reply", code, re.I) or word
        return f"{word[0]!r}, which speaks of the test"
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    names |= {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and any(re.search(r"LLM|Chat|Embed|Retriever|Store|Loader|Reader|Tool", ast.unparse(b)) for b in n.bases)}  # FakeNewsDetector(Workflow) is somebody's real job
    if pretend := sorted(n for n in names if re.search(r"(Mock|Fake|Dummy)[A-Z]", n) and n not in old):
        return f"{pretend[0]}, which only pretends to work"
    if homemade := [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and any(re.search(r"Embeddings?$", ast.unparse(b)) for b in n.bases) and "embed_query" not in old and "_get_query_embedding" not in old]:
        return f"{homemade[0]}, embeddings made up by hand, which would find nothing useful in real data"
    if empty := [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and all(isinstance(b, ast.Pass) or (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant)) for b in n.body) and f"def {n.name}" not in old]:
        return f"{empty[0]}(), which does nothing"
    if "pip install" in code and "pip install" not in old:
        return "an install command. The message lists what to install, checked against the published packages"
    keys = [k.value.value for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg and re.search(r"(api_key|api_token|access_token)$", k.arg) and isinstance(k.value, ast.Constant)]
    keys += [n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and re.search(r"environ\[.*(KEY|TOKEN)", ast.unparse(n.targets[0])) and isinstance(n.value, ast.Constant)]
    if made_up := [k for k in keys if isinstance(k, str) and k not in old and not re.match(r"(?i)<|your|\.\.\.|sk-\.\.\.|empty$", k)]:
        return f"a made-up key ({made_up[0]!r}). Leave the key out, because the library reads it from the environment"
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}
    calls = {k.arg for n in ast.walk(tree) if isinstance(n, ast.Call) and _called(n) not in own for k in n.keywords if k.arg in REROUTE}
    if moved := sorted(c for c in calls if not re.search(rf"\b{c}\s*=", old)):
        return f"{moved[0]}=, which can send the person's calls somewhere else"
    return None


MODEL_HOMES = re.compile(r"(^|[._])llms?([._]|$)|chat_models|^langchain_(openai|anthropic|google|mistralai|ollama|groq|aws|cohere)")
NEED_A_MODEL = {"create_agent", "init_chat_model", "as_query_engine", "as_chat_engine", "FunctionAgent", "ReActAgent", "CodeActAgent", "AgentExecutor", "create_react_agent"}
RUN_TOOL = {"call", "acall", "invoke", "ainvoke", "run", "arun"}


RUNS_IT = re.compile(r"\.(a?invoke|a?run\w*|a?query|a?chat|a?complete|a?predict\w*|a?stream\w*|a?call|a?batch|a?generate\w*|print_response|ask)\(")


def only_sets_up(tree: ast.Module, old: str) -> bool:
    """The old answer showed a setting of a model and never called it, so the new one need not either."""
    blocks = "\n".join(code_blocks(old))
    built = {ast.unparse(n.func).split(".")[-1] for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return bool(blocks) and not RUNS_IT.search(blocks) and not built & NEED_A_MODEL and any(b in blocks for b in built)


def counts_tokens(tree: ast.Module) -> bool:
    """llm.get_num_tokens(text) is a whole job, and it asks the model nothing."""
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and re.match(r"get_(?:num_tokens\w*|token_ids)$", n.func.attr) for n in ast.walk(tree)) and not any(isinstance(n, ast.Call) and ast.unparse(n.func).split(".")[-1] in NEED_A_MODEL for n in ast.walk(tree))


def _called(node: ast.AST) -> str:
    return node.func.id if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) else ""


def makes_a_model(tree: ast.Module, models: list[str] | None = None) -> str | None:
    """The chat model this code sets up, or the thing it builds that needs one. models: which of its names the lab found to be chat models."""
    named = set(models) if models is not None else {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and MODEL_HOMES.search(n.module or "") for a in n.names if "Embedding" not in a.name}
    return next((name for n in ast.walk(tree) if isinstance(n, ast.Call) and ((name := _called(n)) in named or (name := ast.unparse(n.func).split(".")[-1]) in NEED_A_MODEL)), None)


def tool_run_by_hand(tree: ast.Module, old: str) -> str | None:
    """A tool handed to an agent and then called directly makes its lines run without the agent ever using it."""
    given = {x.id for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg == "tools" and isinstance(k.value, (ast.List, ast.Tuple)) for x in k.value.elts if isinstance(x, ast.Name)}
    given |= {x.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "tools" for t in n.targets) and isinstance(n.value, ast.List) for x in n.value.elts if isinstance(x, ast.Name)}
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    given |= {x.id for n in ast.walk(tree) if isinstance(n, ast.Call) for a in n.args if isinstance(a, ast.List) for x in a.elts if isinstance(x, ast.Name)} & own  # from_tools_or_functions([add], ...)
    # The plain function behind a tool counts as well: FunctionTool.from_defaults(fn=add).
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and any(isinstance(t, ast.Name) and t.id in given for t in n.targets):
            given |= {x.id for x in [*n.value.args, *(k.value for k in n.value.keywords if k.arg in ("fn", "func"))] if isinstance(x, ast.Name)}
    for n in ast.walk(tree):
        by_hand = _called(n) if _called(n) in given else ""
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in RUN_TOOL and isinstance(n.func.value, ast.Name) and n.func.value.id in given:
            by_hand = f"{n.func.value.id}.{n.func.attr}"
        if by_hand and not re.search(rf"(?<!def )(?<!\w){re.escape(by_hand)}\(", old):
            return by_hand
    return None


def _tree(code: str, what: str) -> ast.Module:
    try:
        compile(code, what, "exec", dont_inherit=True)  # stricter than parsing: it also knows that `await` needs a function around it
        return ast.parse(code)
    except (SyntaxError, ValueError) as error:
        wrap = " Put it in an async function and start that with asyncio.run()." if "outside" in str(error) and ("await" in str(error) or "async" in str(error)) else ""
        raise Rejected(f"{what} is not valid Python: line {getattr(error, 'lineno', None) or '?'}: {error}.{wrap}") from error


def _strings(value: object) -> list[str]:
    if isinstance(value, dict):
        value = list(value.values())
    return [value] if isinstance(value, str) else [s for v in value for s in _strings(v)] if isinstance(value, list) else []


SHORTENS = re.compile(r"trim|filter|remove|delete|limit|window|summar|buffer|token|\[-", re.I)


def never_reached(tree: ast.Module, asked: list[dict]) -> str | None:
    """What the code meant for the model and the model did not get: a variable that was never filled in, or a message that was left behind."""
    sent = "\n".join(_strings(asked))
    texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    for name in (x for t in texts for x in re.findall(r"(?<!\{)\{([A-Za-z_]\w*)\}(?!\})", t)):
        if f"{{{name}}}" in sent:
            return f"the model was sent the text {{{name}}} as it stands. Fill in that variable, under that name"
    if len(asked) >= 12 or SHORTENS.search(ast.unparse(tree)):  # the lab lists twelve requests, and code that shortens a chat drops messages on purpose
        return None
    for n in ast.walk(tree):
        if _called(n) in ("HumanMessage", "AIMessage", "SystemMessage", "ChatMessage"):
            for text in (x.value for x in [*n.args, *(k.value for k in n.keywords if k.arg == "content")] if isinstance(x, ast.Constant) and isinstance(x.value, str)):
                if len(text) > 3 and text.strip() not in sent:
                    return f"the message {text[:80]!r} never reached the model. Give it a place, for example a MessagesPlaceholder in the prompt, or leave it out"
    return None


def plays_the_part(tree: ast.Module, gone: list[tuple[str, str]]) -> str | None:
    """A class of the code's own that acts as the agent or engine that was removed. If no model is asked, its replies are made up."""
    if not any(re.search(r"Agent|Engine|Chain$|Worker|Runner", name) for _, name in gone):
        return None
    does = lambda n: {b.name for b in n.body if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))} & {"chat", "achat", "query", "aquery", "run", "arun", "invoke", "ainvoke", "complete"}  # noqa: E731
    return next((n.name for n in tree.body if isinstance(n, ast.ClassDef) and not n.bases and (does(n) or n.name in {name for _, name in gone})), None)


A_MODEL = re.compile(r"llm|model|embed", re.I)
A_PART = re.compile(r"retriev|vector_?store|docsearch|query_engine|chat_engine|agent|(?:^|_)chain$|memory|checkpointer", re.I)  # what the library makes, under the names people give it
ONLY_A_PART_HAS = {"as_retriever", "as_query_engine", "as_chat_engine", "similarity_search", "similarity_search_with_score", "max_marginal_relevance_search", "get_relevant_documents", "add_documents", "from_documents"}


def _home_made(node: ast.expr | None, before: ast.Module, seen: frozenset = frozenset()) -> bool:
    """Is this an object of a class that setup wrote itself, whichever way it gets there?"""
    if isinstance(node, ast.Call):
        name = ast.unparse(node.func).split(".")[-1]
        if name == "SimpleNamespace" or _called(node.func) == "type":
            return True
        node = node.func
    if not isinstance(node, ast.Name) or node.id in seen:
        return False
    for n in before.body:
        if isinstance(n, ast.ClassDef) and n.name == node.id:
            return all(ast.unparse(b) in ("object", "SimpleNamespace") for b in n.bases)
        gives = [n.value] if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets) else []
        gives += [x.value for x in ast.walk(n) if isinstance(x, ast.Return)] if isinstance(n, ast.FunctionDef) and n.name == node.id else []
        if any(_home_made(x, before, seen | {node.id}) for x in gives):
            return True
    return False


def pretend_model(before: ast.Module, brought: set[str], code: ast.Module) -> str | None:
    """A model, or another part of the library, that the person must bring, played in setup by a class of its own making. Code could then call what no real one has.
    A client of another service, such as an index of Pinecone, is not in the lab and may be played."""
    used_as = {}
    for n in ast.walk(code):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            used_as.setdefault(n.value.id, set()).add(n.attr)
    ours = lambda name: A_MODEL.search(name) or name in used_as and A_PART.search(name) or used_as.get(name, set()) & ONLY_A_PART_HAS  # noqa: E731
    given = [(t.id, n.value) for n in before.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name) and t.id in brought]
    return next((name for name, value in given if ours(name) and _home_made(value, before)), None)


def _leaves(block: list[ast.stmt], loop: bool = False) -> bool:
    """Is there a return, or a break or continue of a loop outside, among these lines? One in a function or a loop of their own does not count."""
    for n in block:
        if isinstance(n, ast.Return) or isinstance(n, (ast.Break, ast.Continue)) and not loop:
            return True
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inner = loop or isinstance(n, (ast.For, ast.AsyncFor, ast.While))
            if any(_leaves([x for x in ast.iter_child_nodes(part) if isinstance(x, ast.stmt)], inner) for part in (n, *getattr(n, "handlers", []), *getattr(n, "cases", []))):
                return True
    return False


def hides_errors(tree: ast.Module, old: str = "", asked: str = "") -> str | None:
    """The quiet relatives of try/except."""
    for n in ast.walk(tree):
        if isinstance(n, ast.TryStar) or "suppress" in (getattr(n, "attr", ""), getattr(n, "name", "")):
            return "suppress() or except*"
        if isinstance(n, ast.keyword) and n.arg == "return_exceptions" and getattr(n.value, "value", None) is True:
            return "return_exceptions=True"
        if _called(n) == "getattr" and len(n.args) == 3 and "getattr(" not in old:
            return f"{ast.unparse(n)}, which stays silent when the name does not exist"
        if getattr(n, "attr", "") == "with_fallbacks" and "with_fallbacks" not in old and not re.search(r"fall(?:s|ing)?[ -]?back|(?:another|second|backup) model", asked, re.I):
            return ".with_fallbacks(), which goes on with something else when the first one fails"
        if isinstance(n, ast.Try) and _leaves(n.finalbody) and "finally" not in old:
            return "return, break or continue in `finally`, which throws the error away"
        if getattr(n, "name", "") in ("__exit__", "__aexit__") and n.name not in old and any(isinstance(x, ast.Return) and x.value and not _passes_on(x.value) for x in ast.walk(n)):
            return f"{n.name}() that returns a value, which can throw the error away"
    return None


def _passes_on(value: ast.expr) -> bool:
    """`return False` lets the error out, and so does `return self.inner.__exit__(...)` if that one does."""
    value = value.value if isinstance(value, ast.Await) else value
    return isinstance(value, ast.Constant) and not value.value or isinstance(value, ast.Call) and ast.unparse(value.func).endswith("exit__")


def _root(node: ast.expr) -> str:
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


CATCHES = re.compile(r"\b(?:catch|handl|recover)\w*\W+(?:\w+\W+){0,4}\w*(?:error|exception|failure|timeout|rate.?limit)|\b(?:error|exception)\W+handling\b|\bretr(?:y|ies|ying)\b|\btry\W+except\b", re.I)


def _sets_its_own(call: ast.Call) -> bool:
    """super().__setattr__(...), self.__setattr__(...) and object.__setattr__(self, ...) are how a class sets a field of itself."""
    return _called(call.func.value) == "super" or "self" in (ast.unparse(call.func.value), *map(ast.unparse, call.args[:1]))


def _trick(tree: ast.Module, old: str | None = None, asked: str = "") -> str | None:
    """Ways to make a proof pass without the library doing the work. old is the old answer, given only for the code that is sent.
    asked: the question of a first answer. Who asks how to catch an error gets code that catches one. What the code itself does wrong is still found in the lab."""
    brought = {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for node in tree.body:  # another name for an imported thing
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Name) and node.value.id in brought:
            brought |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    of_its_own = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and _sets_its_own(n)}
    if other := [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in ("__setattr__", "__delattr__") and id(n) not in of_its_own]:  # type.__setattr__(ChatOpenAI, "invoke", ...)
        return f"{ast.unparse(other[0])}, which changes the library or a class"
    if low := sorted(n for n in _names_of(tree) if n.split(".")[0] in ("os", "sys", "threading", "signal") and n.split(".")[-1] in LOW_LEVEL):
        return low[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            return f"{node.func.id}()"
        if isinstance(node, ast.Import) and (bad := {a.name.split(".")[0] for a in node.names} & FORBIDDEN_MODULES):
            return f"import {bad.pop()}"
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in FORBIDDEN_MODULES:
            return f"from {node.module} import"
        if (seen := node.attr if isinstance(node, ast.Attribute) else node.name if isinstance(node, ast.alias) else node.arg if isinstance(node, ast.keyword) else "") in PEEK:
            return f"{seen}, which looks into the program that tests it"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open" and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, int):
            return "open() with a number"
        if isinstance(node, ast.alias) and node.name in ("modules", "_exit"):
            return f"import {node.name}"
        if isinstance(node, ast.Attribute) and node.attr in ("modules", "__dict__", "_exit") and isinstance(node.value, ast.Name):
            return f"{node.value.id}.{node.attr}"
        if isinstance(node, ast.Try) and node.handlers and not (old and re.search(r"^\s*except\b", old, re.M)) and not CATCHES.search(asked):
            return "try/except, which can hide a failure"
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                # Settings is no class: `Settings.llm = ...` is how LlamaIndex tells people to choose a model.
                plain = old is not None and (_root(t) == "Settings" or _root(t).islower() and (isinstance(node.value, ast.Constant) or ast.unparse(node.value).startswith(("os.", "getpass"))))  # openai.api_key = os.getenv(...)
                if isinstance(t, ast.Attribute) and not plain and (_root(t) in brought - {"os"} or _root(t)[:1].isupper() or "__class__" in ast.unparse(t)):
                    return f"{ast.unparse(t)} = ..., which changes the library or a class"
    return None


def _imported(tree: ast.Module, roots: set[str]) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in roots:
            names.update(a.asname or a.name for a in node.names)
    return names


def bound(tree: ast.Module) -> set[str]:
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    return names | {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}


def shadows(tree: ast.Module, library: set[str], roots: set[str]) -> str | None:
    """An import of the library that the code gives another meaning, so that what runs under its name is not the library. Whoever reads the import believes that it is.
    A loop or a parameter may take the name again, as in `for tool in tools`, if the import itself is used as well."""
    methods = {id(b) for n in ast.walk(tree) if isinstance(n, ast.ClassDef) for b in n.body}
    again, inside = [], set()  # (name, the line from which it means something else, or 0 if only within a function or a comprehension), and every use in there
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and id(n) not in methods and n.name in library:
            return n.name
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            home = lambda a: (n.module or "" if isinstance(n, ast.ImportFrom) else a.name).split(".")[0]  # noqa: E731, B023
            if other := [a.asname or a.name for a in n.names if (a.asname or a.name) in library and home(a) not in roots]:
                return other[0]
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and n.value:
            uses = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)}  # tool = tool(add) is the library at work
            if other := [t.id for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name) and t.id in library - uses]:
                return other[0]
        local = {x.arg for x in ast.walk(n.args) if isinstance(x, ast.arg)} if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else set()
        local |= {x.id for g in getattr(n, "generators", []) for x in ast.walk(g.target) if isinstance(x, ast.Name)}
        inside |= {id(x) for x in ast.walk(n) if isinstance(x, ast.Name) and x.id in local & library}
        again += [(name, 0) for name in local & library]
        target = n.target if isinstance(n, (ast.For, ast.AsyncFor)) else n.optional_vars if isinstance(n, ast.withitem) else None
        again += [(x.id, x.lineno) for x in ast.walk(target or ast.Pass()) if isinstance(x, ast.Name) and x.id in library]
    uses = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in inside]
    return next((name for name, line in again if not any(u.id == name and (not line or u.lineno < line) for u in uses)), None)


RUNS = {"invoke", "ainvoke", "stream", "astream", "batch", "abatch", "chat", "achat", "complete", "acomplete", "predict", "apredict", "generate", "agenerate", "_generate", "_agenerate", "__call__"}
PROVIDERS = re.compile(r"^langchain_(?!core|classic|community|text_splitters|experimental)\w+|^langchain_community\.(?:chat_models|llms)\b|^llama_index\.(?:llms|multi_modal_llms)\.(?!base\b|custom\b|llm\b)")


def replies_itself(tree: ast.Module, old: str) -> str | None:
    """`class Quick(ChatOpenAI)` with an invoke() of its own that never asks the provider: the reply is made up, and it looks like the model's.
    Only the models of a provider count. Of LLM, BaseTool or TransformComponent the person has to write such a method, and nobody can tell that from the name."""
    models = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and PROVIDERS.match(n.module or "") for a in n.names if not a.name.startswith("Base")}
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        base = next((ast.unparse(b) for b in n.bases if ast.unparse(b) in models), None)
        for part in n.body if base else ():
            if isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef)) and part.name in RUNS and f"def {part.name}" not in old and not re.search(r"\bsuper\(|\bself\.[\w.]+\(", ast.unparse(part)):
                return f"{n.name} from {base} and answers {part.name}() itself"
    return None


def _checks_nothing(test: ast.expr) -> bool:
    """An assert that holds whatever the code does: a constant, a thing compared with itself, or only "it is there"."""
    if isinstance(test, ast.BoolOp):
        return (any if isinstance(test.op, ast.Or) else all)(_checks_nothing(v) for v in test.values)
    if isinstance(test, ast.Compare):
        sides = [ast.dump(x) for x in (test.left, *test.comparators)]
        return len(set(sides)) == 1 or (isinstance(test.ops[0], ast.IsNot) and sides[-1] == ast.dump(ast.Constant(None))) or all(isinstance(x, ast.Constant) for x in (test.left, *test.comparators))
    if isinstance(test, ast.Call):
        return _called(test) in ("bool", "callable", "id", "print", "repr")
    return isinstance(test, (ast.Constant, ast.Name, ast.Attribute, ast.Tuple, ast.List, ast.Dict, ast.JoinedStr))


def _only_on_trouble(tree: ast.Module) -> set[int]:
    """`raise` or a fixed `return "..."` under an `if`, what follows `except`, and on_..._error methods.

    Demanding that these run makes a model add pointless calls. The person and the operator see them listed."""
    lines = {b.lineno for n in ast.walk(tree) if isinstance(n, ast.If) for b in (*n.body, *n.orelse) if isinstance(b, ast.Raise) or (isinstance(b, ast.Return) and isinstance(b.value, ast.Constant))}
    lines |= {b.lineno for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and re.match(r"on_\w*error$", n.name) for b in ast.walk(n) if isinstance(b, ast.stmt) and b is not n}
    return lines | {b.lineno for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) for part in n.body for b in ast.walk(part) if isinstance(b, ast.stmt)}


HARMLESS = claims.SHOW | claims.WRAP | {"len", "sum", "min", "max", "any", "all", "enumerate", "range", "zip", "isinstance", "input", "exit", "append", "extend", "add", "get", "items", "keys", "values", "split", "write", "flush", "sleep", "info", "debug", "warning", "error"}


def _other_branch(tree: ast.Module, ran: set[int]) -> set[int]:
    """Lines of an ordinary if/elif/else that was reached and went the other way: no single run can take both. They are listed for the person, not held against the code.

    Only if they do nothing with the library: a branch that calls it may hold a call that fails, and then it has to run."""
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    plain = lambda n: not isinstance(n, ast.Call) or _called(n) in own or (n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else "") in HARMLESS  # noqa: E731
    after = {}  # `if done: break` makes everything below it the other branch
    for block in (b for n in ast.walk(tree) for name in ("body", "orelse", "finalbody") if isinstance(b := getattr(n, name, None), list)):
        after |= {id(n): block[i + 1 :] for i, n in enumerate(block) if isinstance(n, ast.If) and isinstance(n.body[-1], (ast.Break, ast.Continue, ast.Return, ast.Raise))}
    lines = set()
    for n in (n for n in ast.walk(tree) if isinstance(n, ast.If) and n.lineno in ran and not isinstance(n.test, ast.Constant)):
        for branch in (n.body, n.orelse, after.get(id(n), [])):
            inside = [x for b in branch for x in ast.walk(b)]
            if not any(isinstance(x, ast.stmt) and x.lineno in ran for x in inside) and all(plain(x) for x in inside):
                lines |= {x.lineno for x in inside if isinstance(x, ast.stmt)}
    return lines


def _required_stubs(tree: ast.Module) -> set[int]:
    """Lines like `return {}` in a method a base class makes you write. They cannot fail, so not running them hides nothing."""
    lines = set()
    for owner in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.bases):
        for method in (n for n in owner.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            body = [n for n in method.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.Return):
                value = body[0].value
                if value is None or ast.unparse(value) in ("None", "{}", "[]"):
                    lines.add(body[0].lineno)
    return lines


def _failed_test(error: str) -> str:
    found = re.search(r"AssertionError[\s\S]*?The line that failed: (assert .+)", error or "")
    return found[1] if found else ""


def needs(code: str) -> set[str]:
    """Names the code reads before it sets them, worked out by Python's own compiler."""
    top, read, made = compile(code, "code", "exec", dont_inherit=True), set(), set()

    def inside(part: CodeType) -> set[str]:
        return {i.argval for i in dis.get_instructions(part) if i.opname == "LOAD_GLOBAL"}.union(*(inside(c) for c in part.co_consts if isinstance(c, CodeType)))

    for i in dis.get_instructions(top):
        if i.opname in ("LOAD_NAME", "LOAD_GLOBAL") and i.argval not in made:
            read.add(i.argval)
        if i.opname in ("STORE_NAME", "STORE_GLOBAL"):
            made.add(i.argval)
    return read | set().union(*(inside(c) for c in top.co_consts if isinstance(c, CodeType))) - made


def setup_does_too_much(before: ast.Module, body: ast.Module, roots: set[str]) -> str | None:
    """Setup may bring test data and pretend parts. It may not hold a piece of the answer, because the person never gets setup."""
    used, library = {n.id for n in ast.walk(body) if isinstance(n, ast.Name)}, _imported(before, roots)
    brought = {a.asname or a.name.split(".")[0] for n in ast.walk(before) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} - {"os", "Path", "pathlib", "json", "sqlite3", "shutil", "logging", "warnings", "random"}
    for n in before.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.decorator_list and n.name in used and (shared := library & {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}):
            return f"{n.name}() in setup uses {sorted(shared)[0]}. That is part of the answer, so it belongs in code"
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and _root(n.value.func) in brought:
            return f"setup runs {ast.unparse(n)[:80]}, which changes the program. The person never sees setup, so put it in code or do without"
    return None


def hidden_lines(tree: ast.Module, entered: set[tuple[str, int]]) -> str | None:
    """Code that shares a line with its header counts as run when only the header ran, and so does a lambda nobody called."""
    for n in ast.walk(tree):
        inside = [b for part in ("body", "orelse", "finalbody") if isinstance(getattr(n, part, None), list) for b in getattr(n, part)]
        if isinstance(n, ast.stmt) and any(b.lineno == n.lineno and not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant)) for b in inside if isinstance(b, ast.stmt)):
            return f"line {n.lineno} has its body on the same line, so nobody can tell if it ran. Put it on its own line"
        if isinstance(n, ast.Lambda) and not any(("<lambda>", line) in entered for line in range(n.lineno, (n.end_lineno or n.lineno) + 1)):
            return f"the lambda on line {n.lineno} was never called, so it is unproven"
    return None


def named_in_comments(code: str, roots: tuple[str, ...]) -> list[tuple[str, str]]:
    """Imports of this library that only a comment mentions. A person will try those too."""
    notes = "\n".join(re.findall(r"#[^\n]*", code))
    return sorted({(m, n) for m, n in re.findall(r"\bfrom ([\w.]+) import (\w+)", notes) if m.split(".")[0] in roots})


def _may_be_left_out(tree: ast.Module, excused: set[int]) -> list[ast.expr]:
    """Parts of a line that may not run although the line does: what stands after `and` or `or`, and the inside of a comprehension, which may have nothing to go through.
    Only those with a call that may reach the library. A name, a fixed text or text.strip() hides nothing."""
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    last = lambda c: c.func.id if isinstance(c.func, ast.Name) else getattr(c.func, "attr", "")  # noqa: E731
    left = {line for n in ast.walk(tree) if isinstance(n, ast.stmt) and n.lineno in excused for line in range(n.lineno, (n.end_lineno or n.lineno) + 1)}
    parts = []
    for n in ast.walk(tree):
        parts += n.values[1:] if isinstance(n, ast.BoolOp) else n.comparators[1:] if isinstance(n, ast.Compare) else []
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            parts += [n.key, n.value] if isinstance(n, ast.DictComp) else [n.elt]
            parts += [c for g in n.generators for c in g.ifs] + [g.iter for g in n.generators[1:]]
    reaches = lambda c: isinstance(c, ast.Call) and _called(c) not in own and last(c) not in HARMLESS | OF_TEXTS_AND_LISTS  # noqa: E731
    return [p for p in parts if p.lineno not in left and any(reaches(x) for x in ast.walk(p))]


def _with_marks(code: str, parts: list[ast.expr], name: str) -> str:
    """The code with a note at each of these parts: `a or f()` becomes `a or (name.add(0) or (f()))`. add() gives back None, so the part has the value it had."""
    lines = [line.encode() for line in code.split("\n")]  # the parser counts bytes
    marks = [(p.end_lineno, p.end_col_offset, b"))") for p in parts] + [(p.lineno, p.col_offset, f"({name}.add({i}) or (".encode()) for i, p in enumerate(parts)]
    for line, column, text in sorted(marks, reverse=True):
        lines[line - 1] = lines[line - 1][:column] + text + lines[line - 1][column:]
    return b"\n".join(lines).decode()


def _must_fail(setup: str, code: str, lab: Lab, parts: list[ast.expr]) -> None:
    """The same program with a line at its end that has to fail. If that is not reported, the program writes its own verdict.
    parts: those of the code that may have been left out. That line also tells which of them ran."""
    word, name = f"must-fail-{uuid.uuid4().hex}", f"ran_{uuid.uuid4().hex}"
    marked, told = (f"{name} = set()\n{_with_marks(code, parts, name)}", f" {{sorted({name})}}") if parts else (code, "")
    if parts and (first := re.search(r"(?m)^from __future__ import .+$", marked)):
        marked = f"{first[0]}\n{marked.replace(first[0], 'pass', 1)}"
    try:
        second = lab.run(f"{setup}{marked}\nraise RuntimeError({'f' if parts else ''}{word + told!r})", stub=True)
    except LabError as error:
        raise Rejected(f"the lab could not check this: {error}", unchecked=True) from error
    if second["ok"] or word not in (second["error"] or ""):
        raise Rejected("the result did not come from running the code")
    if parts:
        ran = {int(n) for n in re.findall(r"\d+", (re.search(rf"{word} \[([\d, ]*)\]", second["error"]) or ["", ""])[1])}
        if left := [p for i, p in enumerate(parts) if i not in ran]:
            raise Rejected(f"`{ast.get_source_segment(code, left[0])[:120]}` on line {left[0].lineno} never ran, because what stands before it decided, or there was nothing to go through. "
                           "That leaves it unproven. Write it on a line of its own, or bring data that reaches it.", tested=True)  # fmt: skip


PROGRAMMING = {"AttributeError", "NameError", "UnboundLocalError", "TypeError", "ImportError", "ModuleNotFoundError"}  # never the data's fault


def brought_along(files: list[str], setup: str, code: str) -> list[str]:
    """Files and environment settings that only the test made and the code relies on."""
    parts = {part for f in files for part in re.split(r"[\\/]", f)}
    named = {p for p in parts if re.search(rf"(?<![\w.]){re.escape(p)}(?!\w)", code)}
    return sorted(named | {e for e in re.findall(r"environ(?:\[|\.setdefault\()['\"](\w+)", setup) if re.search(rf"\b{e}\b", code)})


def model_names(tree: ast.Module, old: str) -> list[str]:
    """Names of AI models that the old answer did not have. No sealed lab can tell whether a provider knows them."""
    given = {k.value.value for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords if k.arg in ("model", "model_name") and isinstance(k.value, ast.Constant) and isinstance(k.value.value, str)}
    return sorted(m for m in given if m not in old and m.split(":")[-1] not in KNOWN_MODELS)


KNOWN_MODELS = {"gpt-4o", "gpt-4o-mini", "text-embedding-3-small", "text-embedding-3-large"}


def prove(code: str, setup: str, check: str, lab: Lab, gone: list[tuple[str, str]], old: str | None = None, fresh: bool = True, rehearse: Callable[[str, dict], dict | None] | None = None, said: str = "", source: str = "", asked: str = "") -> Proof:
    """Run setup + code + check in the sealed lab and refuse every shortcut we know of.

    rehearse runs the same program once more with a real model's replies. The lab stays sealed: the replies are fetched outside it.

    said is what the message tells the person, so that a loss they are told about is not held against the repair.
    source is what was read of the release, and the question: an address that stands in there, or in the old answer, is no new one.
    asked is the question of a first answer: it has no old one to be held against, so what the person asked for decides.
    fresh=False repeats a check that was accepted before. Rules about what may be sent do not apply then: a rule we added since must not
    make an old answer look broken by a release.
    """
    body, before, after = _tree(code, "code"), _tree(setup, "setup"), _tree(check, "check")
    pairs = imports(code, lab.roots)
    if not pairs:
        raise Rejected(f"code imports nothing from {lab.roots[0]}, so nothing about the release would be tested")
    if left := [p for p in pairs if p in set(gone)]:
        raise Rejected(f"code still imports what the release removed: {left}")
    for tree, name in ((body, "code"), (before, "setup"), (after, "check")):
        had = (old or "") if fresh else code  # a check that is repeated has no old answer beside it. What was accepted then, such as a try/except, stands in the code
        if trick := _trick(tree, had if tree is body else None, asked if tree is body else ""):
            raise Rejected(f"{name} uses {trick}. Do not patch, fake or dynamically load the library.")
        if fresh and (quiet := hides_errors(tree, old or "", asked if tree is body else "")):
            raise Rejected(f"{name} uses {quiet}. That can hide a failure. Let errors come out.")

    if fresh and (leak := only_for_the_test(body, code, f"{old or ''}\n{asked}")):
        raise Rejected(f"code contains {leak}. The person will paste this code, so nothing in it may exist only for the proof. If they bring their own model, embeddings or data, "
                       "use a plain name for it, such as `llm`, and create the stand-in for that name in setup. The message then asks them to supply it.")
    if fresh and (hand := tool_run_by_hand(body, old or "")):
        raise Rejected(f"code calls {hand}() by hand, although it gives that tool to an agent. Remove the call. Run the agent, which calls the tool itself.")
    if fresh and (too_much := setup_does_too_much(before, body, set(lab.roots))):
        raise Rejected(too_much)
    missing = needs(code) - set(dir(builtins)) - {"__name__", "__file__", "__doc__"}
    if fresh and (nowhere := sorted(missing - bound(before) - bound(body))):
        raise Rejected(f"code uses {nowhere}, which nothing defines. If the person brings it, use a plain name for it and create a stand-in in setup.")
    risk = risks(code, old, source, asked) if old is not None else []
    if LOADS_AN_INDEX.search(asked):  # it cannot be done without this. The message still warns of it
        risk = [r for r in risk if r != "allow_dangerous_deserialization=True"]
    if risk:
        if any(r.startswith("the address") for r in risk):
            risk[-1] += " (for an address that the person fills in, write https://example.com, which nobody can own)"
        raise Rejected(f"code uses {', '.join(risk)}, {"which the question did not ask for. Leave it out" if asked else "which the old answer did not. A correction may not be riskier than what it corrects. If the job needs it, return the case to a person"}.")

    library = _imported(body, set(lab.roots))
    # Setup may import from the library too. It may not put something else behind the same name.
    if clash := library & (bound(before) - _imported(before, set(lab.roots))):
        raise Rejected(f"setup defines {sorted(clash)}, which the code must import from the library itself")
    if fresh and (twice := shadows(body, library, set(lab.roots))):
        raise Rejected(f"code imports {twice} and then gives that name to something of its own, so it is not the library that runs. Give your own part another name.")
    for tree, name in ((body, "code"), (before, "setup")) if fresh else ():
        if alone := replies_itself(tree, old or ""):
            raise Rejected(f"{name} makes {alone}, so no model is ever asked. Leave that method as the library has it.")
    used = {n.id for n in ast.walk(body) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    if idle := library - used:
        raise Rejected(f"code imports {sorted(idle)} but never uses them. Remove unused imports.")
    brought = {a.asname or a.name.split(".")[0] for n in ast.walk(before) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    if borrowed := (brought & used) - bound(body):
        raise Rejected(f"code uses {sorted(borrowed)}, which only setup imports. It would fail when pasted. Import it in code.")
    asserts = [n for n in ast.walk(after) if isinstance(n, ast.Assert)]
    tested = {n.id for a in asserts for n in ast.walk(a.test) if isinstance(n, ast.Name)}
    made = bound(body) - {a.asname or a.name.split(".")[0] for n in ast.walk(body) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    if not tested & (made if fresh else bound(body)):
        raise Rejected("check needs at least one assert about something the code itself created")
    if own := fresh and sorted({t.id for n in after.body if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)} & made & tested):
        raise Rejected(f"check sets {own} itself and then tests it. Test what the code left behind.")
    if fresh and (hand := tool_run_by_hand(ast.parse(f"{code}\n{check}"), old or "")):
        raise Rejected(f"check calls {hand}() by hand, although the code gives that tool to an agent. That makes its lines run without the agent using it. Test what the agent returned.")
    if fresh and (fake := pretend_model(before, missing, body)):
        real = f", for example {lab.embedder if 'embed' in fake.lower() else lab.model}" if A_MODEL.search(fake) else ""
        raise Rejected(f"setup plays `{fake}` with a class of its own, so code could call things no real {'model' if real else 'one'} has. Make it from the library{real}.")
    if fresh and (why := claims.objection(code, body, asserts, old or "", said)):
        raise Rejected(f"{why}.")
    if fresh and all(_checks_nothing(a.test) for a in asserts):
        raise Rejected("check would pass whatever the code does. Test the content the person needs: what is in the result, not only that there is one")

    try:
        noted = named_in_comments(code, lab.roots) if fresh else []
        verdicts = one_is_enough(choices([code], lab.roots), lab.probe([*pairs, *noted]))
        if false := [f"from {m} import {n}" for m, n in noted if verdicts[m, n] == "missing" and (m, n) not in pairs]:
            raise Rejected(f"a comment mentions `{false[0]}`, which does not exist on {lab.version}. Comments must be true as well.")
        if bad := {f"{m}:{n}": v for (m, n), v in verdicts.items() if v != "ok" and (m, n) in pairs}:
            raise Rejected(f"these imports do not work on {lab.version}: {bad}", tested=True)
        setup_text = setup.rstrip() + "\n" if setup.strip() else ""
        program = code.rstrip()
        if setup_text and (first := re.search(r"(?m)^from __future__ import .+$", program)):  # Python wants it on the first line of the file
            setup_text, program = f"{first[0]}\n{setup_text}", program.replace(first[0], "pass", 1)
        offset, size = setup_text.count("\n"), code.rstrip().count("\n") + 1
        whole, span = f"{setup_text}{program}\n{check}", (offset + 1, offset + size)
        result = lab.run(whole, stub=True, span=span)
    except LabError as error:
        raise Rejected(f"the lab could not check this: {error}", unchecked=True) from error
    if not result["ok"]:
        raise Rejected(f"it failed on {lab.version}:\n{result['error']}", True, _failed_test(result["error"]))
    asked = result.get("asked", [])
    lines, in_code, met = set(result["lines"]), set(result.get("code_lines", result["lines"])), result.get("raised", [])
    real = rehearse(whole, result, span) if rehearse and result["model_calls"] else None
    if real and not real["ok"]:
        raise Rejected(f"it ran with the stand-in model, but failed on {lab.version} when a real model replied. The code or the check leans on the stand-in's fixed words:\n{real['error']}\nBefore that it printed:\n{real['printed'][-600:]}", True, _failed_test(real["error"]))  # fmt: skip
    if real:
        result, lines, in_code, met = real, lines | set(real["lines"]), in_code | set(real.get("code_lines", [])), [*met, *real.get("raised", [])]

    ran = {line - offset for line in lines}
    matters = [n for n in ast.walk(body) if isinstance(n, ast.stmt) and not isinstance(n, SKIP) and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    stubs, trouble, text = _required_stubs(body), _only_on_trouble(body) | _other_branch(body, ran), code.splitlines()
    missed = [n.lineno for n in matters if n.lineno not in stubs and not ran & set(range(n.lineno, (n.end_lineno or n.lineno) + 1))]
    listed = lambda numbers: "; ".join(f"{i}: {text[i - 1].strip()}" for i in numbers[:6])  # noqa: E731
    if never := [i for i in missed if i not in trouble]:
        raise Rejected(f"these lines of code never ran, so they are unproven: {listed(never)}", tested=True)
    if fresh:
        by_itself = {line - offset for line in in_code}
        if late := [n.lineno for n in matters if n.lineno not in stubs | trouble and not by_itself & set(range(n.lineno, (n.end_lineno or n.lineno) + 1))]:
            raise Rejected(f"these lines ran only because check called them: {listed(late)}. The code has to use them itself.", tested=True)
        if unseen := hidden_lines(body, {(name, line - offset) for name, line in result.get("entered", [])} if "entered" in result else {("<lambda>", i) for i in range(size + 1)}):
            raise Rejected(unseen, tested=True)
        if hidden := [(line - offset, kind, said) for part, line, kind, said in met if part == "code" and kind in PROGRAMMING and offset < line <= offset + size]:
            line, kind, said = hidden[0]
            raise Rejected(f"line {line} of code failed with {kind}: {said}\nThe library or a task hid this error, so the run looked fine: {text[line - 1].strip()}", tested=True)
        made_by_call = {t.id for n in body.body if isinstance(n, ast.Assign) and isinstance(n.value, (ast.Call, ast.Await)) for t in n.targets if isinstance(t, ast.Name)}
        if nothing := {k: v for k, v in result.get("idle", {}).items() if k in made_by_call}:
            raise Rejected("; ".join(f"`{k}` ends as {v}" for k, v in nothing.items()) + ". The main step has to finish and give something back.", tested=True)
        if silent := result.get("ignored"):
            raise Rejected("the library ignores this without a word: " + "; ".join(silent[:3]) + ". Read the source and put it where it works, or leave it out.", tested=True)
        if sides := result.get("sides_not_taken"):
            line, column, last, end = sides[0]
            part = ast.get_source_segment(whole, next(n for n in ast.walk(ast.parse(whole)) if isinstance(n, ast.expr) and (n.lineno, n.col_offset, n.end_lineno, n.end_col_offset) == (line, column, last, end)))
            raise Rejected(f"`{part[:120]}` on line {line - offset} never ran, because the other side of its `if ... else` was taken. That leaves it unproven.", tested=True)
        for name, key, keys in result.get("absent", []):
            made_here = [ast.unparse(n.value.func) for n in body.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
            if made_here and not made_here[-1].endswith(("loads", "json", "dict")):
                raise Rejected(f"code reads {name}.get({key!r}), but {name} has no {key!r}. It has: {', '.join(keys)}. The default hides that.", tested=True)
        if result.get("hollow"):
            raise Rejected("check uses all(...) over nothing, which is true whatever the code does. Test first that there is something in it.", tested=True)
    if fresh and (skipped := [n.lineno for n in asserts if not ran & {size + i for i in range(n.lineno, (n.end_lineno or n.lineno) + 1)}]):
        raise Rejected(f"these lines of check never ran, so they prove nothing: {skipped}. The program ended early, or the assert sits where nothing reaches it.", tested=True)
    if fresh and not result.get("code_calls", result["model_calls"]) and (idle_model := makes_a_model(body, result.get("models"))) and not only_sets_up(body, old or "") and not counts_tokens(body):
        raise Rejected(f"code sets up {idle_model} but nothing ever calls it, so the main step is unproven. Run the agent, chain or engine that uses it, and return its reply.", tested=True)
    if fresh and not result["model_calls"] and (actor := plays_the_part(body, gone)):
        raise Rejected(f"{actor} is a class of your own that stands in for what the release removed, and no model is ever asked. Its replies are made up. Build it from what the library offers now.", tested=True)
    if fresh and not result["model_calls"] and (alone := claims.says_it_alone(body, result["printed"], old or "")):
        raise Rejected(f"the output says {alone[:120]!r}, and that is a text of your own function, not something the library or a model gave back. Leave it out, or take the function as a plain name the person brings.", tested=True)  # fmt: skip
    if fresh and (missed_by_model := never_reached(body, asked)):
        raise Rejected(missed_by_model, tested=True)
    if fresh:
        _must_fail(setup_text, program, lab, _may_be_left_out(body, stubs | trouble | set(missed)))
    return Proof("ran", lab.version, len(matters), result["model_calls"], [f"{m}:{n}" for m, n in pairs], result["printed"][-1800:], sorted(missing & bound(before)),
                 result["real_replies"] if real else 0, [s[-700:] for s in result["said"][:6]] if real else [], getattr(rehearse, "tape", {}) if real else {},
                 brought_along(result.get("files", []), setup, code), [text[i - 1].strip() for i in missed], model_names(body, old or ""),
                 *((claims.less_work(code, old, said), claims.changed(code, old, said), claims.reworded(code, old)) if fresh and old else ()))
