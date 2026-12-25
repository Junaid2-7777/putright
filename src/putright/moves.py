"""Work out where a broken import went. No model is used here: every answer is looked up, never guessed."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from http.client import HTTPException

from .lab import Lab
from .wheels import names_in

RELEASE = "in this release"
ADD_ON = "in an add-on package"
PASSED_ON = "in the package the old release was already taking it from"
SUCCESSOR = "in the package the library moved its old code to"
# Where a library keeps the code it retired. The new path must still be the same place inside that package, and must import.
SUCCESSORS = {"langchain": "langchain_classic"}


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


def _elsewhere(old: tuple[str, str], before: Lab) -> list[tuple[tuple[str, str], str, str]]:
    """The same thing in a different installed package: [(new import, module that must define it, how it was found)]"""
    root, found = before.root.split(".")[0], before.origins([old])[old]
    if not found:
        return []
    home, path = found
    options = [((path, old[1]), home, PASSED_ON)] if home.split(".")[0] != root else []
    if successor := SUCCESSORS.get(root):
        options += [((successor + m[len(root):], old[1]), successor + home[len(root):], SUCCESSOR) for m in (old[0], path) if home.startswith(root + ".")]
    return options


def offered(home: str, paths: list[str], index: dict) -> list[str]:
    """The paths that are meant for others: where the thing is defined, a package above that place, or a module that only passes names on.
    A module that defines things of its own and also holds this name needs it for itself, and any release may drop that import."""
    if home not in paths and home.split(".")[0] == paths[0].split(".")[0] and len(paths) < 40:  # the index lists no more than 40
        return paths  # it has another name where it is defined, so these modules gave it this one
    makers = {h for places in index.values() for _, h in places}
    return [p for p in paths if p == home or home.startswith(p + ".") or p not in makers]


def _here(old: tuple[str, str], before: Lab, after: Lab) -> tuple[str, str] | None:
    """The same name inside the new release, if it has one clear home and a path that is meant for others."""
    module, name = old
    index = after.index()
    homes, was = _homes(index, name), _homes(before.index(), name)
    origin = next((home for home, paths in was.items() if module in paths), None)
    same_place = [h for h in homes if origin and _tail(h) == _tail(origin)]
    # Two different things can share a name. Accept a new home only if it sits in the same place as the old one,
    # or if the name was unique before and is unique now.
    home = same_place[0] if len(same_place) == 1 else next(iter(homes)) if len(homes) == 1 and len(was) <= 1 else None
    paths = offered(home, homes[home], index) if home else []
    return (best_path(home, paths, module), name) if paths else None


def look_ahead(gone: list[tuple[str, str]], before: Lab, after: Lab) -> None:
    """Answer the questions find_move will ask about many names, using three containers instead of several per name."""
    before.origins_ahead(gone)
    inside = [new for old in gone if (new := _here(old, before, after))]
    outside = [new for old in gone for new, _, _ in _elsewhere(old, before)]
    after.probe_ahead(inside + outside)
    after.origins_ahead([new for new in outside if after.works(new)])


def find_move(old: tuple[str, str], before: Lab, after: Lab, released: str) -> Move | None:
    """Same name, one clear new home. Anything less certain returns None and goes to the agent."""
    if (new := _here(old, before, after)) and after.works(new):
        return Move(old, new, RELEASE)
    for new, expected, how in _elsewhere(old, before):
        # Accepted only if it really imports and is defined in the same module there.
        if after.works(new) and (after.origins([new])[new] or [None])[0] == expected:
            return Move(old, new, how, new[0].split(".")[0].replace("_", "-"))
    module, name = old
    if "." in before.root and module.startswith(before.root + ".") or module == before.root != module.split(".")[0]:
        return None  # llama_index.core belongs to one package, so no add-on can hold it. Do not ask PyPI about names anybody could register
    was = _homes(before.index(), name)
    origin = next((home for home, paths in was.items() if module in paths), None)
    for package, module_path in package_guesses(module, [origin] if origin else list(was)):
        try:
            inside = names_in(package, released)
        except (OSError, HTTPException):  # PyPI cannot be reached. This name is not certain; the others go on
            return None
        if inside:
            version, modules = inside
            for path in sorted((m for m, names in modules.items() if name in names), key=lambda m: (m != module_path, m.count("."), len(m))):
                return Move(old, (path, name), ADD_ON, package, version)
    return None
