"""Score repaired imports against the library's own migration table. The table is only ever read here, never by the repair code.

  python scripts/score_moves.py .cache/dev_moves.json
"""
import collections
import json
import sys
from pathlib import Path

from putright.lab import Lab

lab = Lab("llama-index", "llama_index", "0.10.1").ready()
kept = Path(".cache/official-mappings.json")
if not kept.exists():
    code = "import pathlib,sys,llama_index.core as c\nt=(pathlib.Path(c.__path__[0])/'command_line'/'mappings.json').read_text()\nprint(t[{a}:{b}],end='')"
    text, at = "", 0
    while True:
        part = lab.run(code.format(a=at, b=at + 1400))["printed"]
        text, at = text + part, at + 1400
        if len(part) < 1400:
            break
    kept.write_text(text, encoding="utf-8")
key = json.loads(kept.read_text(encoding="utf-8"))

tally, wrong = collections.Counter(), []
for old, move in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")):
    official = key.get(old[1])
    if not move:
        tally["not repaired"] += 1
    elif official is None:
        tally["repaired, no official entry"] += 1
    elif move["new"][0] == official:
        tally["same path as official"] += 1
    else:
        same = "?"
        if move["found"] == "in this release" and official.startswith("llama_index.core"):
            check = lab.run(f"from {official} import {old[1]} as a\nfrom {move['new'][0]} import {move['new'][1]} as b\nprint(a is b)")
            same = check["printed"].strip() if check["ok"] else "official path fails"
        tally[f"different path, same object: {same}"] += 1
        wrong.append((old, move["new"][0], move["package"], "official:", official, same))
for name, count in tally.most_common():
    print(f"{count:4} {name}")
for row in wrong:
    print("  ", *row)
