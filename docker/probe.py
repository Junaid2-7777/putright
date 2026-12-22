"""Runs inside the library's own environment. Gives one verdict per (module, name).

ok        the import works
missing   the library itself does not have it, or keeps the name only to raise an error when it is used
unknown   it failed for another reason, such as an optional dependency. Never counted as broken.
"""
import ast
import importlib
import inspect
import textwrap


def only_raises(function):
    """True if a function does nothing but raise. NotImplementedError is a normal way to mark an interface, so it is excluded."""
    try:
        body = ast.parse(textwrap.dedent(inspect.getsource(function))).body[0].body
    except Exception:
        return False
    steps = [s for s in body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    return bool(steps) and all(isinstance(s, ast.Raise) and "NotImplementedError" not in ast.dump(s) for s in steps)


def hollow(thing):
    """A class or function kept only as a signpost: importing it works, using it always fails."""
    if inspect.isclass(thing):
        return "__init__" in vars(thing) and only_raises(vars(thing)["__init__"])
    return inspect.isfunction(thing) and only_raises(thing)


def verdict(module, name, root):
    def gone(error, owner):
        missing = getattr(error, "name", "") or ""
        return "missing" if missing.split(".")[0] == root and (owner is None or missing.startswith(owner)) else "unknown"

    try:
        loaded = importlib.import_module(module)
    except ModuleNotFoundError as error:
        return gone(error, None)
    except BaseException:
        return "unknown"
    if name in ("", "*"):
        return "ok"
    try:
        return "missing" if hollow(getattr(loaded, name)) else "ok"
    except AttributeError:
        pass
    except ModuleNotFoundError as error:
        return gone(error, None)
    except BaseException:
        return "unknown"
    try:
        importlib.import_module(f"{module}.{name}")
        return "ok"
    except ModuleNotFoundError as error:
        return gone(error, module)
    except BaseException:
        return "unknown"
