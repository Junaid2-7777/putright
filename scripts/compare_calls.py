"""After an import was moved, does the release still accept the calls below it? Nothing of an answer is run and no model is asked.

  python scripts/compare_calls.py

Takes every broken public answer that the lookup repairs and holds each call to the library against the signatures of the new release and of the one before.
Every refusal is then made for real in the sealed lab, with stand-in values, to see that it raises an error. Needs Docker and the threads in .cache (not part of this repository).
"""
import json
import warnings
from collections import Counter
from pathlib import Path

from putright.calls import calls, compare, verdicts
from putright.engine import Release, _parses, clean, look_up_moves
from putright.libraries import LIBRARIES
from putright.rewrite import apply
from putright.snippets import code_blocks

STEPS = [("llama-index-2024", "0.10.1", "replay-0.10.1"), ("llama-index", "0.13.0", "replay-0.13.0"), ("llama-index", "0.14.26", "replay-0.14.26"), ("langchain", "1.0.0", "langchain-1.0.0"), ("ragas", "0.2.0", "ragas-0.2.0")]
TRY = '''
import contextlib, importlib, io, json
from unittest.mock import MagicMock
out = []
for c in CALLS:
    thing = importlib.import_module(c["module"])
    thing = getattr(thing, c["name"]) if c["name"] else thing
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            thing = object.__new__(thing) if c["made"] else thing
            for part in c["path"]:
                thing = getattr(thing, part)
            thing(*[MagicMock() for _ in range(c["n"])], **{k: MagicMock() for k in c["keys"]})
        out.append("")
    except Exception as error:
        out.append(type(error).__name__)
print(json.dumps(out))
'''
warnings.simplefilter("ignore", SyntaxWarning)  # an answer may hold odd escapes
out = {}
for name, version, replay in STEPS:
    about, versions = LIBRARIES[name], list(LIBRARIES[name].releases)
    before, after = about.lab(versions[versions.index(version) - 1]).ready(), about.lab(version).ready()
    release = Release(before, after, about.releases[version], None)
    threads = [t for file in about.history for t in json.loads(Path(f".cache/{file}.json").read_text(encoding="utf-8"))]
    texts = {c["url"]: clean(c["body"]) for t in threads for c in t["comments"]["nodes"]}
    broke, known = json.loads(Path(f"evidence/{replay}.json").read_text(encoding="utf-8"))["broke"], {}
    look_up_moves(sorted({tuple(p) for a in broke for p in a["gone"]}), release, known)
    pairs = {}
    for a in broke:
        moves = {tuple(p): known[tuple(p)] for p in a["gone"]}
        if all(moves.values()):
            code = "\n\n".join(b for b in code_blocks(texts[a["url"]]) if _parses(b))
            pairs[a["id"]] = code, apply(code, moves)
    every = [c for _, new in pairs.values() for c in calls(new, after.roots)]
    said = verdicts(every, after)
    refused = [c for c, v in zip(every, said, strict=True) if v]
    raised = [r for i in range(0, len(refused), 20) for r in json.loads(after.run(f"CALLS = {refused[i : i + 20]!r}\n{TRY}")["printed"].strip().splitlines()[-1])]
    found = {i: compare(old, new, before, after) for i, (old, new) in pairs.items()}
    out[f"{name} {version}"] = {
        "broken": len(broke), "import_only_repairs": len(pairs), "calls_to_the_library": len(every), "calls_that_fit": said.count(""), "calls_that_could_not_be_asked": said.count(None),
        "calls_refused": len(refused), "of_those_raise_an_error_when_made": sum(map(bool, raised)), "errors": dict(Counter(raised)),
        "answers_the_release_broke_beyond_the_import": {i: c.broke for i, c in found.items() if c.broke}, "answers_already_wrong_before": {i: c.never for i, c in found.items() if c.never},
    }  # fmt: skip
    print(f"{name} {version}: {json.dumps({k: v if isinstance(v, int) or k == "errors" else len(v) for k, v in out[f'{name} {version}'].items()})}", flush=True)
Path("evidence/calls-compared.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
