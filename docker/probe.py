"""Runs inside the library's own environment. Reads [[module, name], ...], prints one verdict per pair.

ok        the import works
missing   the library itself does not have it
unknown   it failed for another reason, such as an optional dependency. Never counted as broken.
"""
import contextlib
import importlib
import io
import json
import sys
import warnings

warnings.filterwarnings("ignore")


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
        getattr(loaded, name)
        return "ok"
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


if __name__ == "__main__":
    pairs = json.load(sys.stdin)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        out = [verdict(m, n, m.split(".")[0]) for m, n in pairs]
    print(json.dumps(out))
