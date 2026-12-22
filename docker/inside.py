"""The only program that runs in a sealed container: no network, no keys, read-only disk, one JSON job on stdin."""
import contextlib
import importlib
import inspect
import io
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


def run(job):
    """Run a proof and report which of its lines really executed."""
    lines, printed, code = set(), io.StringIO(), job["code"]

    def trace(frame, event, _):
        if frame.f_code.co_filename != "proof.py":
            return None
        if event == "line":
            lines.add(frame.f_lineno)
        return trace

    if job.get("stub"):
        import stub

        stub.start()
    error = None
    with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
        sys.settrace(trace)
        import threading

        threading.settrace(trace)
        try:
            exec(compile(code, "proof.py", "exec"), {"__name__": "__main__"})
        except SystemExit as stop:
            error = None if stop.code in (None, 0) else f"SystemExit: {stop.code}"
        except BaseException as problem:
            sys.settrace(None)
            error = traceback.format_exc()[-2500:] + where(problem, code)
        finally:
            sys.settrace(None)
    return {"ok": error is None, "error": error, "printed": printed.getvalue()[-6000:], "lines": sorted(lines), "model_calls": len(sys.modules["stub"].CALLS) if job.get("stub") else 0}


if __name__ == "__main__":
    job = json.load(sys.stdin)
    try:
        result = {"result": {"probe": probe, "index": index, "origins": origins, "outline": outline, "read": read, "run": run}[job["do"]](job)}
    except BaseException as error:
        result = {"failed": f"{type(error).__name__}: {error}"[:1500]}
    sys.__stdout__.write("\n@@" + json.dumps(result))
    sys.__stdout__.flush()
    import os

    os._exit(0)
