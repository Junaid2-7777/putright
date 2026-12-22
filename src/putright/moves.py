"""Work out where a broken import went. No model is used here: every answer is looked up, never guessed."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .lab import Lab
from .wheels import names_in

RELEASE = "in this release"
ADD_ON = "in an add-on package"


@dataclass(frozen=True)
class Move:
    """One repaired import, used for every answer that contained the broken one."""

    old: tuple[str, str]
    new: tuple[str, str]
    found: str  # RELEASE (imported in the lab) or ADD_ON (read inside the published package, not run)
    package: str | None = None
    package_version: str | None = None

    def dict(self) -> dict:
        return asdict(self)


def _homes(index: dict, name: str) -> dict[str, list[str]]:
    """{where it is defined: [paths it can be imported from]}"""
    homes: dict[str, list[str]] = {}
    for path, home in index.get(name, []):
        homes.setdefault(home, []).append(path)
    return homes


def _tail(module: str) -> str:
    """Drop the library's own root, so llama_index.schema and llama_index.core.schema compare equal."""
    parts = module.split(".")[1:]
    return ".".join(parts[1:] if parts[:1] == ["core"] else parts)


def best_path(home: str, paths: list[str], old_module: str) -> str:
    """The path most like the one the person already uses, then a parent of where it is defined, then the shortest."""
    was = _tail(old_module).split(".") if _tail(old_module) else []

    def rank(path: str) -> tuple:
        now = _tail(path).split(".") if _tail(path) else []
        shared = next((i for i, (x, y) in enumerate(zip(was, now, strict=False)) if x != y), min(len(was), len(now)))
        return (-shared if shared else 0, now != was, not (home == path or home.startswith(path + ".")), len(now), len(path))

    return min(paths, key=rank)


def package_guesses(old_module: str, homes: list[str]) -> list[tuple[str, str]]:
    """LlamaIndex-style add-ons: llama_index.vector_stores.faiss lives in llama-index-vector-stores-faiss."""
    guesses = []
    for module in [*homes, old_module]:
        parts = module.split(".")
        for size in range(len(parts), 2, -1):
            guess = (".".join(parts[:size]).replace(".", "-").replace("_", "-"), ".".join(parts[:size]))
            if guess not in guesses:
                guesses.append(guess)
    return guesses


def find_move(old: tuple[str, str], before: Lab, after: Lab, released: str) -> Move | None:
    """Same name, one clear new home. Anything less certain returns None and goes to the agent."""
    module, name = old
    homes, was = _homes(after.index(), name), _homes(before.index(), name)
    origin = next((home for home, paths in was.items() if module in paths), None)
    same_place = [h for h in homes if origin and _tail(h) == _tail(origin)]
    # Two different things can share a name. Accept a new home only if it sits in the same place as the old one,
    # or if the name was unique before and is unique now.
    home = same_place[0] if len(same_place) == 1 else next(iter(homes)) if len(homes) == 1 and len(was) <= 1 else None
    if home:
        new = (best_path(home, homes[home], module), name)
        if after.probe([new])[new] == "ok":
            return Move(old, new, RELEASE)
    for package, module_path in package_guesses(module, [origin] if origin else list(was)):
        inside = names_in(package, released)
        if inside:
            version, modules = inside
            for path in sorted((m for m, names in modules.items() if name in names), key=lambda m: (m != module_path, m.count("."), len(m))):
                return Move(old, (path, name), ADD_ON, package, version)
    return None
