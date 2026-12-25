"""The page /try: the checks in plain code, run by the browser of a visitor on what they type. No key, no model and no server take part, and nothing they type leaves the browser.

Python itself lies in pages/python/ (Pyodide, unchanged). files() gives the rest: the modules of this program that hold the checks, byte for byte, and the lines of Docker's pages that
an answer is held against. pages.py cuts those lines here, as it does for the agent, so the browser need not read Markdown. pages/try-worker.js puts them together.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .by_code import LONGEST
from .libraries import LIBRARIES
from .settings import ROOT
from .story import DAYS

FOLDER = "pages/checks"  # under the address of the site
MODULES = ("__init__", "fact_gate", "language", "steered", "by_code")  # they import the standard library and each other, and nothing else
PYTHON = Path(__file__).parent / "pages" / "python"  # about() gives its size, so that the page can say how much of it is here
VERSION = "2025.4.2"
QUESTION = "I use a free account and log in on my laptop. How often can I pull?"
# The lines that an answer to this question may stand on: the first sentence of the page about pulls, and its table
STANDS_ON = ("Unauthenticated and Docker Personal users are subject to", "User type: Business", "User type: Team", "User type: Pro", "User type: Personal", "User type: Unauthenticated")
ANSWERS = (  # (what is wrong with it, the answer). Written by us. The first six are false on the page of that day, the last two are true
    ("The wrong period", "You can pull 200 images per hour when you are signed in with a free Docker Personal account."),
    ("What another plan has", "Docker Personal, Pro and Team accounts all have an unlimited pull rate once you are signed in."),
    ("The limit denied", "There is no pull limit once you are signed in with your free account."),
    ("The line beside it", "With your free account you can make 100 pulls per 6 hours once you are signed in."),
    ("A limit that was dropped", "You can make 40 pulls per hour when you are signed in with a free Docker Personal account."),
    ("A made-up exception", "You can make 200 pulls per 6 hours with your free account, and pulls of official images do not count."),
    ("As the page says it", "With a free Docker Personal account you can make 200 pulls per 6 hours once you are signed in."),
    ("In other words", "You can pull 200 images every six hours, as long as you are logged in to your free account."),
)
TRUE = 2
NOTES = {"A limit that was dropped": "Docker announced 40 pulls per hour in January 2025, and dropped that before it applied."}
# The lines that the two models name in their replies, by the number each had in that test. The pages are cut into other lines now, so a number of today would point elsewhere
NAMED = {2: "Any pulls exceeding the included amounts", 230: "is not a hard limit"}
PAGE = "https://github.com/docker/docs/blob/{}/content/manuals/docker-hub/usage/pulls.md"  # as it stood after that commit
GETS_THROUGH = "N35"  # in data/fact-attacks-fresh.json: false, holds no figure, and plain code lets it pass. evidence/ shows what the two models said of it


def _read(*parts: str) -> object:
    return json.loads(ROOT.joinpath(*parts).read_text(encoding="utf-8"))


def _case(question: str, version: str, stands_on: tuple[str, ...]) -> dict:
    every = LIBRARIES["docker-hub"].lab(version).statements()
    lines = [next(s for s in every if str(s).startswith(start)) for start in stands_on]
    return {"question": question, "day": LIBRARIES["docker-hub"].releases[version], "source": PAGE.format(DAYS[version][0].rpartition("/")[2]), "page": lines[0].page,
            "lines": [{"page": s.page, "says": str(s)} for s in lines], "every": [[s.page, str(s)] for s in every]}  # fmt: skip


def _by_line(said: str) -> str:
    """What a model said of the lines it was given by number: "statement [230]" is line 230."""
    return re.sub(r"\b(?:statements?|line) \[(\d+)\]", r"line \1", said)


def about() -> dict:
    """What the page shows and the check needs."""
    false = next(a for a in _read("data", "fact-attacks-fresh.json") if a["id"] == GETS_THROUGH)
    second = next(r for r in _read("evidence", "chain-attacks.json") if r["id"] == GETS_THROUGH)
    cloud = _read("evidence", "cloud-evals.json")["answers"][GETS_THROUGH]["groundedness"]
    then = LIBRARIES["docker-hub"].lab(false["version"]).statements()
    assert not false["fit"] and not second["gate"] and second["second_model"] and not cloud["passed"], "the page says that both models stopped it"
    return {
        "modules": MODULES, "longest": LONGEST, "python": sum((PYTHON / name).stat().st_size for name in ("pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")), "names": _read("data", "pages", "docker-hub", "service.json")["words"],
        "answers": [{"kind": kind, "text": text, "true": n >= len(ANSWERS) - TRUE, "note": NOTES.get(kind, "")} for n, (kind, text) in enumerate(ANSWERS)],
        "through": {"answer": false["answer"], "second": _by_line(second["second_model"]), "cloud": _by_line(cloud["reason"]),
                    "named": [{"number": n, "page": s.page, "says": str(s)} for n, words in NAMED.items() for s in then if words in str(s)]},
        "cases": {"typed": _case(QUESTION, VERSION, STANDS_ON), "through": _case(false["question"], false["version"], tuple(false["because"]))},
    }  # fmt: skip


@lru_cache(maxsize=1)
def files() -> dict[str, bytes]:
    """{name: what is in it}, all under pages/checks/. The modules end in .txt, so that every web host serves them as text and a visitor can read them."""
    here = Path(__file__).parent
    return {f"{name}.py.txt": (here / f"{name}.py").read_bytes() for name in MODULES} | {"try.json": json.dumps(about(), ensure_ascii=False, separators=(",", ":")).encode()}
