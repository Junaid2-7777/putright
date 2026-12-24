"""One program at a time on one ledger. Two would test and repair the same answers twice, and each would take the other's work for unfinished."""
from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path
from typing import IO


def _take(file: IO) -> None:
    """The system lets go of it when the program ends, also after a crash, so a file that was left behind stops nobody."""
    if os.name == "nt":
        import msvcrt

        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextlib.contextmanager
def alone(ledger: Path) -> Iterator[None]:
    """Hold the ledger, or say that somebody else has it."""
    if not ledger.resolve().parent.is_dir():
        raise SystemExit(f"There is no folder {ledger.parent} for the ledger.")
    with ledger.with_name(f"{ledger.name}.lock").open("a+") as file:
        try:
            _take(file)
        except OSError:
            raise SystemExit(f"Another Putright is working with the ledger {ledger.name}. Stop that one first, or give this one a ledger of its own with --db.") from None
        yield
