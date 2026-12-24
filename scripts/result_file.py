"""Where a measuring script writes its result: a new file each time, so that no run wipes out an older one."""
import sys
import time
from pathlib import Path


def new_file(name: str, folder: Path = Path("evidence"), chosen: str = "") -> Path:
    """What stands behind --out, or evidence/name-2026-12-24.json, or name-2026-12-24-2.json if that one exists. chosen: the file behind --out, if the caller has read it."""
    if "--out" in sys.argv or chosen:
        path = Path(chosen or (sys.argv[sys.argv.index("--out") + 1 :][:1] or sys.exit("--out needs the name of a file."))[0])
        return path if not path.exists() else sys.exit(f"{path} exists already, and an old result is never overwritten. Choose another name.")
    path, again = folder / f"{name}-{time.strftime('%Y-%m-%d')}.json", 1
    while path.exists():
        again += 1
        path = folder / f"{name}-{time.strftime('%Y-%m-%d')}-{again}.json"
    return path


def words() -> list[str]:
    """The words of the command line without --out and its file."""
    given = sys.argv[1:]
    if "--out" in given:
        del given[given.index("--out") : given.index("--out") + 2]
    return given
