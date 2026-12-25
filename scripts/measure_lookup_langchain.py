"""Score lookup repairs on a second library: LangChain 0.3.27 to 1.0.0, against LangChain's own migration tables.

  uv run python scripts/measure_lookup_langchain.py dev|locked

The tables come from the published langchain-cli package and are read here only. The repair code never sees them. No model is used.
"""
import collections
import concurrent.futures as cf
import io
import json
import re
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from putright.cli import lab
from putright.moves import find_move

split, began = sys.argv[1], time.time()


def official() -> dict[tuple[str, str], tuple[str, str]]:
    kept = Path(".cache/langchain-official.json")
    if not kept.exists():
        page = json.load(urllib.request.urlopen("https://pypi.org/pypi/langchain-cli/0.0.37/json"))
        url = next(f["url"] for f in page["urls"] if f["packagetype"] == "bdist_wheel")
        archive = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url).read()))
        rows = []
        for table in ("langchain_to_core", "langchain_to_langchain_community", "langchain_to_textsplitters"):
            text = archive.read(f"langchain_cli/namespaces/migrate/.grit/patterns/{table}.grit").decode()
            rows += re.findall(r"\[\s*`([\w.]+)`,\s*`(\w+)`,\s*`([\w.]+)`,\s*`(\w+)`\s*\]", text)
        kept.write_text(json.dumps(rows), encoding="utf-8")
    return {(a, b): (c, d) for a, b, c, d in json.loads(kept.read_text(encoding="utf-8"))}


before, after = lab("langchain", "0.3.27"), lab("langchain", "1.0.0")
before.index(), after.index()
broke = [a for a in json.loads(Path("evidence/langchain-1.0.0.json").read_text(encoding="utf-8"))["broke"] if a["locked"] == (split == "locked")]
gone = sorted({tuple(p) for a in broke for p in a["gone"]})
with cf.ThreadPoolExecutor(5) as pool:
    moves = dict(zip(gone, pool.map(lambda old: find_move(old, before, after, "2025-10-17"), gone), strict=True))

table = official()
listed = [(o, m) for o, m in moves.items() if m and o in table]
same = [o for o, m in listed if m.new == table[o]]
code = "import importlib, warnings\nwarnings.simplefilter('ignore')\nfor ours, theirs in PAIRS:\n    try:\n        a = getattr(importlib.import_module(ours[0]), ours[1])\n        b = getattr(importlib.import_module(theirs[0]), theirs[1])\n        print('same object' if a is b else 'DIFFERENT', ours, theirs)\n    except Exception as e:\n        print('official path fails', theirs)\n"
result = after.run(f"PAIRS = {[(m.new, table[o]) for o, m in listed if m.new != table[o]]!r}\n{code}")
others = collections.Counter(re.match(r"same object|DIFFERENT|official path fails", line).group() for line in result["printed"].splitlines())
report = {
    "library": "langchain 0.3.27 to 1.0.0", "split": split, "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
    "answers": len(broke), "people": len({a["person"] for a in broke}), "answers_fully_repaired": sum(all(moves[tuple(p)] for p in a["gone"]) for a in broke),
    "distinct_removed_names": len(gone), "repaired_names": sum(bool(m) for m in moves.values()), "how": dict(collections.Counter(m.found for m in moves.values() if m)),
    "handed_to_agent_or_person": [":".join(o) for o, m in moves.items() if not m],
    "in_official_tables": len(listed), "same_path": len(same), "other_path": dict(others), "wrong_against_table": others.get("DIFFERENT", 0),
    "not_in_tables_checked_by_import_only": sum(bool(m) for m in moves.values()) - len(listed), "seconds": round(time.time() - began),
}  # fmt: skip
Path(f"evidence/langchain-lookup-{split}.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(report, indent=1), "\n".join(line for line in result["printed"].splitlines() if "DIFFERENT" in line or "fails" in line), result["error"] or "")
