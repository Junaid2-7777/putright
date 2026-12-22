"""After the release, did the thread ever mention the new import path? Counts only, no names or text."""
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
report, cache, release, needle = sys.argv[1:5]  # evidence/replay-0.10.1.json before-0.10 2024-02-12T18:34 "llama_index\.core"
broke = json.loads((root / report).read_text(encoding="utf-8"))["broke"]
threads = {t["url"]: t for t in json.loads((root / ".cache" / f"{cache}.json").read_text(encoding="utf-8"))}
urls = {a["url"].split("#")[0] for a in broke}
later = bot = person = fixed_bot = fixed_person = 0
for url in urls:
    after = [c for c in threads[url]["comments"]["nodes"] if c["createdAt"] > release]
    by_bot = [c for c in after if (c["author"] or {}).get("login") == "dosubot"]
    by_person = [c for c in after if (c["author"] or {}).get("login") != "dosubot"]
    later += bool(after)
    bot += bool(by_bot)
    person += bool(by_person)
    fixed_bot += any(re.search(needle, c["body"]) for c in by_bot)
    fixed_person += any(re.search(needle, c["body"]) for c in by_person)
print(f"{len(broke)} broken answers in {len(urls)} threads, {len({a['person'] for a in broke})} people")
print(f"any comment after the release: {later}; bot {bot}; person {person}")
print(f"new import path mentioned after the release: by the bot {fixed_bot}, by a person {fixed_person}")
