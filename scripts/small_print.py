"""Count again what the benchmarks say in small print: which cases were easy, not independent, or not settled. Only from the files in evidence/. No key, no network.

  uv run python scripts/small_print.py

Section numbers are those of docs/benchmarks.md. Nothing is written.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import median

EVIDENCE = Path(__file__).parents[1] / "evidence"
STUDY = (2026, 12)  # the month in which the 280 public answers were read
BLIND = ("real-answers-github-actions", "real-answers-gitlab", "real-answers-fly-io", "real-answers-supabase")
# The parts of langchain 0.3.27 whose __init__.py calls warn_deprecated(since="0.1", removal="1.0"), read in its source on 25 December 2026. langchain.schema and langchain.chains have no such call
WARNED = {"embeddings", "vectorstores", "document_loaders", "llms", "chat_models", "tools", "utilities"}


def load(name: str) -> dict:
    return json.loads((EVIDENCE / f"{name}.json").read_text(encoding="utf-8"))


def answers(name: str) -> list[dict]:
    """The public answers of one service, each with the verdict of the AI agent that looked it up and with Putright's."""
    return next(part["answers"] for part in load(name).values() if isinstance(part, dict) and "answers" in part)


def wrong_from_the_start() -> dict:
    """Section 3. Answers of the two blind runs that had been wrong on their own day, and what Putright said of them on the page of that day."""
    found = [x for name in BLIND for x in answers(name) if x["own_day_expected"] == "wrong"]
    said = Counter(x["own_day"] for x in found)
    return {"answers": len(found), "noticed": said["wrong"], "taken for right": said["stands"], "left open": said["not settled"], "borderline labels": sum(x["sure"] == "borderline" for x in found)}


def letters() -> dict:
    """Section 3. What a reader said of the 42 letters, and of the 25 among them that change or withdraw an answer."""
    every = load("real-answers-messages")["verdicts"]
    change = [x for x in every if x["putright"] in ("corrected", "taken back")]
    count = lambda rows: {"letters": len(rows), "untrue": sum(x["untrue"] == "yes" for x in rows), "misleading": sum(x["misleads"] == "yes" for x in rows), "fit unchanged": sum(x["send"] == "yes" for x in rows)}  # noqa: E731
    return {"all": count(every), "that change an answer": count(change), "wrong verdicts": sum(x["verdict_right"] == "no" for x in every)}


def two_outcomes() -> dict:
    """Section 4. Outcomes on Cloudflare's pages for which two results had been written down before the run."""
    outcomes = [then for question in load("pages-cloudflare-workers-first")["questions"].values() for then in question["then"]]
    two = [x for x in outcomes if len(x["wanted"]) > 1]
    return {"outcomes": len(outcomes), "right": sum(x["right"] for x in outcomes), "with two allowed": len(two), "right by the second one": sum(x["right"] and x["happened"] == x["wanted"][1] for x in two)}


def new_names() -> dict:
    """Section 5. Of the held-back answers, those whose removed names all occur in the part used for building as well, and how the lookup did on the others."""
    calls, total = load("lookup-held-to-calls"), Counter()
    for release, broken, lookup in (("llama-index 0.10.1", "replay-0.10.1", "lookup-locked"), ("langchain 1.0.0", "langchain-1.0.0", "langchain-lookup-locked")):
        broke, held = load(broken)["broke"], calls[release]["held_back"]
        names = lambda x: {":".join(name) for name in x["gone"]}  # noqa: E731
        seen = set().union(*(names(x) for x in broke if not x["locked"]))
        no_home, still_fails = set(load(lookup)["handed_to_agent_or_person"]), {*held["newly_broken_calls"], *held["calls_that_failed_before_too"]}
        for x in (x for x in broke if x["locked"]):
            kind = "only names seen before" if names(x) <= seen else "with a new name"
            total[kind] += 1
            total[f"{kind}, repaired"] += not names(x) & no_home and x["id"] not in still_fails
    return dict(sorted(total.items()))


def releases_that_did_more() -> dict:
    """Section 5. The releases that did more than move names: how many of the broken answers the lookup repaired there."""
    others = [x for release, x in load("repaired-by-lookup")["llama-index"].items() if release != "0.10.1"]
    ragas = load("repairs-ragas-0.2.0")["totals"]  # "import_only": a new import was all that the answer needed
    return {"releases": len(others) + 1, "broken": sum(x["broken"] for x in others) + ragas["answers"], "repaired": sum(len(x["repaired"]) for x in others) + ragas["import_only"]}


def not_independent() -> dict:
    """Section 7. Held-back answers about LlamaIndex 0.13.0 that share a thread with one used while building, or stand in a thread that was read then."""
    about = load("repairs-0.13.0-locked")
    read = {c["thread"] for c in about["cases"] if any(c["thread"] in note and "read while designing" in note for note in about["notes"])}
    shared = sum(c["thread_also_in_development_half"] for c in about["cases"])
    return {"answers": len(about["cases"]), "share a thread": shared, "in a thread that was read": sum(c["thread"] in read and not c["thread_also_in_development_half"] for c in about["cases"])}


def warned() -> dict:
    """Section 13. Answers broken by LangChain 1.0.0 that lose a name from a part that had printed a warning with the new import since version 0.1."""
    broke = load("langchain-1.0.0")["broke"]
    told = [[name.split(".")[1:2] and name.split(".")[1] in WARNED for name, _ in x["gone"]] for x in broke]
    return {"broken": len(broke), "lose such a name": sum(map(any, told)), "lose only such names": sum(map(all, told)), "given before 0.1 came out": sum(x["date"] < "2024-01-05" for x in broke)}


def ages() -> dict:
    """Section 13. How old the answers are that were right on their day and are contradicted by today's page."""
    rows = [x for name in ("real-answers", *BLIND) for x in answers(name)]
    months = lambda x: (STUDY[0] - int(x["date"][:4])) * 12 + STUDY[1] - int(x["date"][5:7])  # noqa: E731
    overtaken = [months(x) for x in rows if x["page_of_today"] == "contradicts" and x["own_day_expected"] == "stands"]
    return {"answers": len(rows), "overtaken": len(overtaken), "median age in months": int(median(overtaken)), "under a year old": sum(m < 12 for m in overtaken), "all answers under a year old": sum(months(x) < 12 for x in rows)}


def page_changes() -> dict:
    """Section 13. How often two companies changed a statement with an amount within two years."""
    return {x["name"]: x["changed_a_statement_with_an_amount"] for x in load("how-often")["services"]}


COUNTS = (wrong_from_the_start, letters, two_outcomes, new_names, releases_that_did_more, not_independent, warned, ages, page_changes)

if __name__ == "__main__":
    for count in COUNTS:
        print(f"{count.__doc__.splitlines()[0]}\n  {json.dumps(count(), ensure_ascii=False)}\n")
