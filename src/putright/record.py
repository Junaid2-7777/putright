"""What releases did to real bots' answers, read from the replay files in evidence/, and what was measured on answers from pages. Nothing here is computed by a model."""
from __future__ import annotations

from functools import cache

from .measured import evidence as _read
from .measured import from_pages, would_be_told
from .replay import load
from .settings import ROOT

RECORDS = {
    "pages": {"name": "Answers from pages"},
    "llama-index": {
        "name": "LlamaIndex", "answers": ["before-0.10", "year-2024", "answers"], "replays": "replay", "back": "went-back", "old_layout": "before-0.10", "calls": "llama-index 0.13.0",
        "releases": {"0.10.1": "2024-02-12", "0.11.0": "2024-08-22", "0.12.0": "2024-11-17", "0.12.52": "2025-07-22", "0.13.0": "2025-07-30", "0.14.26": "2026-11-13"},
    },
    "langchain": {
        "name": "LangChain", "answers": ["langchain"], "replays": "langchain", "back": "langchain-went-back", "old_layout": "", "calls": "langchain 1.0.0",
        "releases": {"0.2.0": "2024-05-17", "0.3.0": "2024-09-13", "1.0.0": "2025-10-17"},
    },
}  # fmt: skip


@cache
def record(library: str) -> dict:
    code = {k: v["name"] for k, v in RECORDS.items() if "releases" in v}
    if library == "pages":
        return from_pages({name: record(k)["steps"] for k, name in code.items()})
    about = RECORDS[library]
    rows = {name: load(ROOT / "data" / f"{name}.jsonl") for name in about["answers"]}
    answers = {a["id"]: {"id": a["id"], "date": a["date"], "url": a["url"], "states": []} for found in rows.values() for a in found}
    back = _read(about["back"])
    by_release = {r["release"]: r for r in back["releases"]}
    # A few answers still used the old layout after the release that replaced it. They failed on the day they were given.
    first = next(iter(about["releases"].values()))
    late = {a["id"] for a in rows.get(about["old_layout"], []) if a["date"] >= first}
    state, steps = dict.fromkeys(answers, "later"), []
    for version, day in about["releases"].items():
        replay = _read(f"{about['replays']}-{version}")
        broke, bad, unsure = ({a["id"] for a in replay[k]} for k in ("broke", "already_bad", "could_not_check"))
        for row in replay["broke"]:
            answers[row["id"]] |= {"gone": [":".join(p) for p in row["gone"]], "by": version}
        for key, row in answers.items():
            if row["date"] < day:
                state[key] = _next(state[key], key in broke, key in bad or key in late, key in unsure)
            row["states"].append(state[key])
        found = by_release.get(version, {})
        steps.append({"release": version, "day": day, "broke": len(broke), "people": found.get("people", 0), "threads": found.get("threads", 0),
                      "bot": found.get("bot_corrected", 0), "bot_again": found.get("bot_commented_later", 0), "person": found.get("person_corrected", 0), "last_answer": max(a["date"] for a in answers.values()), **would_be_told(replay["broke"], day)})  # fmt: skip
    threads = len({a["url"].split("#")[0] for a in answers.values() if a.get("by")})
    calls = _read("calls-history").get(about["calls"])  # what was held against the new signatures too, after all imports were found
    return {"library": library, "name": about["name"], "libraries": code, "steps": steps, "calls": calls and {"release": about["calls"].split()[-1], "answers": calls["fine_by_their_imports"], "broke": calls["verdicts"].get("broken", 0), "unchecked": sum(n for what, n in calls["verdicts"].items() if what.endswith("not checked")), "failed_before": calls["verdicts"].get("already broken", 0)}, "answers": sorted(answers.values(), key=lambda a: a["date"]),
            "total": back["total"] | {"threads": threads}}  # fmt: skip


def _next(was: str, broke: bool, bad: bool, unsure: bool) -> str:
    if broke:
        return "now"
    if was in ("now", "earlier"):
        return "earlier"
    if bad:
        return "before"
    if unsure:
        return "unsure"
    return was if was in ("before", "unsure") else "fine"
