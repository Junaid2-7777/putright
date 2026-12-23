"""The only program that runs in a sealed container: no network, no keys, read-only disk, one JSON job on stdin."""
import ast
import contextlib
import importlib
import inspect
import io
import itertools
import json
import pathlib
import re
import sys
import traceback
import warnings

sys.path.insert(0, "/lab")
warnings.filterwarnings("ignore")
LIMIT = 9000


def quiet():
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
    return stack


def probe(job):
    from probe import verdict

    with quiet():
        return [verdict(m, n, m.split(".")[0]) for m, n in job["pairs"]]


def modules(package):
    """Every module under a package, including folders that have no __init__.py."""
    root = importlib.import_module(package)
    yield root
    names = set()
    for base in map(pathlib.Path, root.__path__):
        for file in base.rglob("*.py"):
            parts = file.relative_to(base).with_suffix("").parts
            parts = parts[:-1] if parts[-1] == "__init__" else parts
            if parts and all(p.isidentifier() and not p.startswith("_") for p in parts):
                names.add(".".join((package, *parts)))
    for name in sorted(names):
        try:
            yield importlib.import_module(name)
        except BaseException:
            continue


def index(job):
    """Every public name in the release and where it can be imported from, shortest path first."""
    where = {}
    with quiet():
        for module in modules(job["package"]):
            if "._" in module.__name__ or module.__name__.startswith(job.get("skip", "\0")):
                continue
            for name in dir(module):
                if name.startswith("_"):
                    continue
                thing = getattr(module, name, None)
                if inspect.isclass(thing) or inspect.isfunction(thing) or name.isupper():
                    home = getattr(thing, "__module__", "") or ""
                    if home.startswith(job["package"]) or name.isupper():
                        where.setdefault(name, []).append([module.__name__, home])
    return {n: sorted(v, key=lambda p: (p[0].count("."), len(p[0])))[:40] for n, v in where.items()}


def origins(job):
    """Where each imported thing is really defined, and the shortest public path that gives the very same object."""
    out = []
    with quiet():
        for module, name in job["pairs"]:
            found = None
            with contextlib.suppress(BaseException):
                thing = getattr(importlib.import_module(module), name)
                home = getattr(thing, "__module__", None) if inspect.isclass(thing) or inspect.isfunction(thing) else None
                if home:
                    path, parts = home, home.split(".")
                    for size in range(1, len(parts)):
                        shorter = ".".join(parts[:size])
                        with contextlib.suppress(BaseException):
                            if getattr(importlib.import_module(shorter), name, None) is thing:
                                path = shorter
                                break
                    found = [home, path]
            out.append(found)
    return out


def outline(job):
    """What a module offers: each public name with its signature and the first line of its description."""
    with quiet():
        module = importlib.import_module(job["module"])
        names = getattr(module, "__all__", None) or [n for n in dir(module) if not n.startswith("_")]
        out = {}
        for name in sorted(names)[:120]:
            thing = getattr(module, name, None)
            if not (inspect.isclass(thing) or inspect.isfunction(thing)):
                continue
            text = ""
            with contextlib.suppress(Exception):
                text = str(inspect.signature(thing))
            about = next((x.strip() for x in (thing.__doc__ or "").splitlines() if x.strip()), "")
            out[name] = f"{text[:260]}  # {about[:140]}"
    return out


def read(job):
    """Signature, public methods and source of one object, so the agent quotes the release and not its memory."""
    with quiet():
        module = importlib.import_module(job["module"])
        thing = module
        for part in filter(None, job["name"].split(".")):  # a dotted name reads one method, as in Agent.run
            thing = getattr(thing, part)
        out = {"object": f"{job['module']}:{job['name']}"}
        with contextlib.suppress(Exception):
            out["signature"] = str(inspect.signature(thing))[:1500]
        if inspect.isclass(thing):
            out["methods"] = [m for m in dir(thing) if not m.startswith("_")][:80]
        try:
            source = inspect.getsource(thing)
        except Exception as error:
            source = f"(no source: {error})"
        out["source"] = source[: job.get("limit", LIMIT)]
        out["truncated"] = len(source) > job.get("limit", LIMIT)
    return out


def where(problem, code):
    """The failing line of the proof and what its names held, so the next attempt does not have to guess."""
    here, trail = None, problem.__traceback__
    while trail:
        here = trail if trail.tb_frame.f_code.co_filename == "proof.py" else here
        trail = trail.tb_next
    if here is None:
        return ""
    text, known, held = code.splitlines()[here.tb_lineno - 1].strip(), {**here.tb_frame.f_globals, **here.tb_frame.f_locals}, []
    for name in sorted(set(re.findall(r"[A-Za-z_]\w*", text)) & set(known)):
        if not callable(known[name]) and not inspect.ismodule(known[name]):
            with contextlib.suppress(Exception):
                held.append(f"{name} = {known[name]!r}"[:240])
    return f"\nThe line that failed: {text}\n" + "\n".join(held[:6])


def installs(job):
    """Which packages bring the given modules, and which of them the library does not install by itself."""
    from importlib import metadata

    def plain(name):
        return re.sub(r"[-_.]+", "-", name).lower()

    brought, left = set(), [job["package"]]
    while left:
        name = plain(left.pop())
        if name in brought:
            continue
        brought.add(name)
        with contextlib.suppress(metadata.PackageNotFoundError):
            left += [re.match(r"[\w.-]+", need)[0] for need in metadata.requires(name) or [] if "extra ==" not in need]
    owners = metadata.packages_distributions()
    out = {}
    for module in job["modules"]:
        names = {plain(n) for n in owners.get(module.split(".")[0], [])}
        if len(names) > 1:  # several packages share one top folder, as in llama_index
            path = module.replace(".", "/")
            names = {n for n in names if any(str(f).replace("\\", "/").startswith((path + "/", path + ".py")) for f in metadata.files(n) or [])} or names
        out[module] = [] if names & brought else sorted(names)[:1]
    return out


PARTS = ("setup", "code", "check")
NORMAL = (StopIteration, StopAsyncIteration, GeneratorExit, SystemExit, KeyboardInterrupt)


class Watch:
    """What the proof really did: which lines ran, in which part of it, and which errors its own lines met, also those something hid.

    Only the proof is watched. Watching the whole library makes it many times slower."""

    def __init__(self, code, span, on_change, choices=()):
        self.code, (self.first, self.last), self.on_change, self.choices = code, span, on_change, choices
        self.part, self.lines, self.entered, self.raised = 0, {name: set() for name in PARTS}, set(), []
        self.taken = set()  # which sides of `a() if x else b()` ran. A line number cannot tell

    def step(self, code, offset):
        line, last, column, end = next(itertools.islice(code.co_positions(), offset // 2, None))
        if line is not None and column is not None:
            self.taken |= {c for c in self.choices if c[:2] <= (line, column) and (last, end) <= c[2:]}
        return sys.monitoring.DISABLE

    def line(self, code, number):
        if code is self.code:
            due = 0 if number < self.first else 1 if number <= self.last else 2
            while self.part < due:
                self.part += 1
                self.on_change(PARTS[self.part])
        self.lines[PARTS[self.part]].add(number)
        self.entered.add((code.co_name, code.co_firstlineno))

    def error(self, code, problem):
        if code.co_filename != "proof.py" or isinstance(problem, NORMAL) or type(problem).__name__ == "CancelledError":
            return
        trail = problem.__traceback__
        while trail and trail.tb_frame.f_code is not code:
            trail = trail.tb_next
        if trail:
            self.raised.append([PARTS[self.part], trail.tb_lineno, type(problem).__name__, str(problem)[:200]])

    def start(self):
        if not hasattr(sys, "monitoring"):  # before Python 3.12
            import threading

            def trace(frame, event, arg):
                if frame.f_code.co_filename != "proof.py":
                    return None
                if event == "line":
                    self.line(frame.f_code, frame.f_lineno)
                if event == "exception" and isinstance(arg[1], BaseException):
                    self.error(frame.f_code, arg[1])
                return trace

            sys.settrace(trace)
            threading.settrace(trace)
            return lambda: sys.settrace(None)
        spy, todo = sys.monitoring, [self.code]
        spy.use_tool_id(spy.COVERAGE_ID, "putright")
        spy.register_callback(spy.COVERAGE_ID, spy.events.LINE, self.line)
        spy.register_callback(spy.COVERAGE_ID, spy.events.RAISE, lambda code, _, problem: self.error(code, problem))
        spy.register_callback(spy.COVERAGE_ID, spy.events.INSTRUCTION, self.step)
        spy.set_events(spy.COVERAGE_ID, spy.events.RAISE)
        while todo:
            part = todo.pop()
            lines = [p[0] for p in part.co_positions() if p[0]]
            fine = any(min(lines, default=0) <= c[0] <= max(lines, default=-1) for c in self.choices)
            spy.set_local_events(spy.COVERAGE_ID, part, spy.events.LINE | (spy.events.INSTRUCTION if fine else 0))
            todo += [c for c in part.co_consts if hasattr(c, "co_code")]
        return lambda: spy.free_tool_id(spy.COVERAGE_ID)


def settings_of(thing):
    """Every keyword a class can take: the parameters of each __init__ it inherits, its declared fields and their other names."""
    known = set()
    for base in thing.__mro__:
        if "__init__" in base.__dict__:
            with contextlib.suppress(Exception):
                known |= set(inspect.signature(base.__dict__["__init__"]).parameters)
            with contextlib.suppress(Exception):  # some read their own keywords by name: Document(text=...)
                known |= set(re.findall(r"""["'](\w+)["']""", inspect.getsource(base.__dict__["__init__"])))
    for name, field in (getattr(thing, "model_fields", None) or {}).items():
        other = getattr(field, "validation_alias", None)
        known |= {name, *(str(x) for x in (getattr(field, "alias", None), other, *(getattr(other, "choices", None) or [])) if x)}
    return known


def ignored(text, space, roots):
    """Settings the code gives to the library that nothing in the library takes. Many classes drop those without a word."""
    out, slots = [], set(re.findall(r"\{(\w+)\}", text))  # the person's own template variables are free to choose
    for call in ast.walk(ast.parse(text)):
        keys = [k.arg for k in call.keywords if k.arg] if isinstance(call, ast.Call) else []
        path, at = [], getattr(call, "func", None)
        while isinstance(at, ast.Attribute):
            path.insert(0, at.attr)
            at = at.value
        if not keys or not isinstance(at, ast.Name):
            continue
        thing = space.get(at.id)
        for part in path:
            thing = inspect.getattr_static(thing, part, None) if inspect.isclass(thing) else getattr(thing, part, None)
        thing = getattr(thing, "__func__", thing)
        if thing is None or (getattr(thing, "__module__", "") or "").split(".")[0] not in roots:
            continue
        name = ".".join((at.id, *path))
        if inspect.isclass(thing):
            known = settings_of(thing)
            out += [f"line {call.lineno}: {name}({k}=...), which is not a setting of {thing.__name__}" for k in keys if k not in known]
            continue
        with contextlib.suppress(ValueError, TypeError):
            named = inspect.signature(thing).parameters
            for k in keys:
                if k not in named and k not in slots and not any(re.search(rf"\b{re.escape(k)}\b", f.read_text("utf-8", "replace")) for r in roots if r in sys.modules for b in sys.modules[r].__path__ for f in pathlib.Path(b).rglob("*.py")):
                    out.append(f"line {call.lineno}: {name}({k}=...), a word that appears nowhere in the library")
    return out


def choices(text, first, last):
    """Both sides of every `a() if x else b()` in the code that call something, as (line, column, last line, last column)."""
    sides = [side for n in ast.walk(ast.parse(text)) if isinstance(n, ast.IfExp) and first <= n.lineno <= last for side in (n.body, n.orelse)]
    return {(s.lineno, s.col_offset, s.end_lineno, s.end_col_offset) for s in sides if any(isinstance(x, ast.Call) for x in ast.walk(s))}


def absent(text, space):
    """result.get("output") on a result that has no "output": a quiet way to print nothing."""
    out = []
    for n in ast.walk(ast.parse(text)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and isinstance(n.func.value, ast.Name) and n.args and isinstance(n.args[0], ast.Constant):
            held = space.get(n.func.value.id)
            if isinstance(held, dict) and n.args[0].value not in held:
                out.append([n.func.value.id, n.args[0].value, sorted(map(str, held))[:12]])
    return out


def idle(value):
    """Work that was prepared and never started, or a result that is not there."""
    if value is None:
        return "None"
    if inspect.iscoroutine(value) and inspect.getcoroutinestate(value) == inspect.CORO_CREATED:
        return "a coroutine nobody awaited"
    if inspect.isgenerator(value) and inspect.getgeneratorstate(value) == inspect.GEN_CREATED:
        return "a stream nobody read"
    if inspect.isasyncgen(value) and hasattr(inspect, "getasyncgenstate") and inspect.getasyncgenstate(value) == inspect.AGEN_CREATED:
        return "a stream nobody read"
    return None


def chat_model(thing):
    return inspect.isclass(thing) and any(b.__name__ in ("BaseLLM", "BaseChatModel", "BaseLanguageModel") for b in thing.__mro__)


def run(job):
    """Run a proof and report which of its lines really executed, what it printed and what it asked the model."""
    printed, text, at = io.StringIO(), job["code"], {}
    first, last = job.get("span") or [1, text.count("\n") + 1]
    if job.get("stub"):
        import stub

        stub.start(job.get("replies"))
    chats = lambda: [c for c in stub.CALLS if c["key"]] if job.get("stub") else []  # noqa: E731
    files = lambda: {str(f) for f in pathlib.Path().rglob("*")}  # noqa: E731
    space, there, error, hollow = {"__name__": "__main__"}, files(), None, []

    def every(items):
        """all() for the check, which notices when there was nothing to look at."""
        count = 0
        for count, item in enumerate(items, 1):  # noqa: B007
            if not item:
                return False
        if not count:
            hollow.append(sys._getframe(1).f_lineno)
        return True

    def on_change(part):
        if part == "code":
            at.update(files=sorted(files() - there), before=len(chats()))
        else:  # the code is done and the check has not begun
            part_text = "\n".join(text.splitlines()[first - 1 : last])
            at.update(chats=len(chats()) - at.get("before", 0), idle={k: found for k, v in space.items() if not k.startswith("__") and (found := idle(v))}, models=sorted(k for k, v in space.items() if chat_model(v)))
            with contextlib.suppress(Exception):
                at["ignored"] = ignored(part_text, space, job.get("roots") or [])
            with contextlib.suppress(Exception):
                at["absent"] = absent(part_text, space)
            space.setdefault("all", every)

    with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
        code = compile(text, "proof.py", "exec")
        sides = choices(text, first, last)
        seen = Watch(code, (first, last), on_change, sides)
        stop = seen.start()
        try:
            exec(code, space)
        except SystemExit as left:
            error = None if left.code in (None, 0) else f"SystemExit: {left.code}"
        except BaseException as problem:
            error = traceback.format_exc()[-2500:] + where(problem, text)
        finally:
            stop()
    calls, asked = chats(), list(stub.ASKED.items()) if job.get("stub") else []
    return {"ok": error is None, "error": error, "printed": printed.getvalue()[-6000:], "lines": sorted(set().union(*seen.lines.values())), "model_calls": len(calls),
            "code_lines": sorted(seen.lines["code"]), "entered": sorted(seen.entered), "raised": seen.raised[:40], "code_calls": at.get("chats", len(calls) - at.get("before", 0)),
            "files": at.get("files", [])[:40], "idle": at.get("idle", {}), "ignored": at.get("ignored", [])[:5], "absent": at.get("absent", [])[:5], "hollow": hollow[:5],
            "sides_not_taken": sorted(sides - seen.taken) if hasattr(sys, "monitoring") else [], "models": at.get("models", []),
            "real_replies": sum(c["recorded"] for c in calls), "stand_in_replies": sum(not c["recorded"] for c in calls),
            "said": [c["said"] for c in calls[:12]], "asked": [{"key": k, **body} for k, body in asked[:12]]}  # fmt: skip


if __name__ == "__main__":
    job = json.load(sys.stdin)
    try:
        result = {"result": {"probe": probe, "installs": installs, "index": index, "origins": origins, "outline": outline, "read": read, "run": run}[job["do"]](job)}
    except BaseException as error:
        result = {"failed": f"{type(error).__name__}: {error}"[:1500]}
    sys.__stdout__.write("\n@@" + json.dumps(result))
    sys.__stdout__.flush()
    import os

    os._exit(0)
