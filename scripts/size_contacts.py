"""If a release landed today, who would be told? Applies the contact rules to a replay file. Sends nothing.

  uv run python scripts/size_contacts.py evidence/replay-0.10.1.json 2024-02-12
"""
import collections
import json
import sys
from datetime import date
from pathlib import Path

from putright.decide import decide

broke = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["broke"]
today = date.fromisoformat(sys.argv[2])
actions, people = collections.Counter(), collections.defaultdict(set)
for a in broke:
    is_open = not a["closed"] or date.fromisoformat(a["closed"]) >= today
    d = decide(status="broken", repaired=True, answered=date.fromisoformat(a["date"]), today=today, thread_open=is_open)
    actions[d.action] += 1
    people[d.action].add(a["person"])
print(f"{len(broke)} broken answers, assuming every repair is proven")
for action, count in actions.most_common():
    print(f"  {action}: {count} answers, {len(people[action])} people")
