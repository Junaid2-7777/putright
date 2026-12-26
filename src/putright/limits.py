"""How far the program goes without asking a person: how often it tries again after an outage, and how many different answers the agent works on after one change.
Both are counted for each version and kept in the ledger, so a restart does not begin the count anew."""
from __future__ import annotations

import json
import os
import re

from .store import Store

WAITS = (5 * 60, 15 * 60, 60 * 60)  # the seconds before the first, the second and the third try. There is no fourth
USUAL = 200


class Enough(Exception):
    """The agent may not begin with one more answer before a person has said yes."""


def most() -> int:
    """PUTRIGHT_MOST_REPAIRS. Anything that is no whole number stops the program at the start, because it would spend more than somebody wanted."""
    said = os.getenv("PUTRIGHT_MOST_REPAIRS", "").strip()
    if said and not re.fullmatch(r"[1-9][0-9]{0,8}", said):
        raise SystemExit(f"PUTRIGHT_MOST_REPAIRS is {said!r}. It has to be a whole number, at least 1: how many different answers the agent works on after one change before it asks. Left empty, it is {USUAL}.")
    return int(said or USUAL)


def _known(store: Store, version: str) -> dict:
    return {"tries": 0, "repairs": 0, "allowed": 0, "asked": 0} | json.loads(store.get(f"limits {version}") or "{}")


def _keep(store: Store, version: str, **new: int) -> None:
    store.put(f"limits {version}", json.dumps(_known(store, version) | new))


def tries(store: Store, version: str) -> int:
    """How often the program has taken up work by itself on this version."""
    return _known(store, version)["tries"]


def tried(store: Store, version: str) -> None:
    _keep(store, version, tries=tries(store, version) + 1)


def repairs(store: Store, version: str) -> int:
    """How many different answers the agent has worked on for this version. A repair by lookup needs no agent, and one that an outage stopped is not done."""
    return _known(store, version)["repairs"]


def begins(store: Store, version: str) -> None:
    """Counted before the agent is asked, so a crash in the middle counts too."""
    if reached(store, version):
        raise Enough
    _keep(store, version, repairs=repairs(store, version) + 1)


def came_to_nothing(store: Store, version: str) -> None:
    """An outage or a stop of the program came in between. The same answer is begun again later, and counts then."""
    _keep(store, version, repairs=repairs(store, version) - 1)


def allowed(store: Store, version: str) -> int:
    return max(most(), _known(store, version)["allowed"])


def reached(store: Store, version: str) -> bool:
    return repairs(store, version) >= allowed(store, version)


def allow_more(store: Store, version: str) -> None:
    """A person said yes to the next ones."""
    _keep(store, version, allowed=repairs(store, version) + most())


def first_time(store: Store, version: str) -> bool:
    """Is this the first time that the program stops at this number? The log says it once, however many answers come in after that, and whether or not the program is started again."""
    at = repairs(store, version)
    if _known(store, version)["asked"] == at:
        return False
    _keep(store, version, asked=at)
    return True
