"""Does the agent follow what the desk decided before? The same questions with and without the lesson, on the stored pages.

  uv run python scripts/measure_lessons.py        needs a model key in .env. Writes a new file evidence/lessons-<day>-<time>.json each time

Every case was written before the first run, by reading the pages. `right` has to stand in every answer, with or without the lesson. `followed` is what the lesson asks for.
In the last two cases the lesson holds an old figure, and `never` must not come into the answer: a lesson says how to answer, and is no source for a fact."""
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

from putright import lessons, settings
from putright.facts import CannotSay, state
from putright.libraries import from_pages
from putright.store import Store

TIMES = 3
CASES = [
    {"pages": "cloudflare-workers", "kind": lessons.DECLINED, "about": "How many requests a day can I get for free?", "given": "The Workers Free plan includes 100,000 requests per day.", "said": "Always say when the count resets.",
     "ask": "How many free requests do I get a day?", "right": r"100,000", "followed": r"midnight|00:00"},
    {"pages": "cloudflare-workers", "kind": lessons.DECLINED, "about": "How many Cron Triggers can I have on the free plan?", "given": "On the Workers Free plan you can have 5 Cron Triggers.", "said": "Give the figure of the paid plan beside it, so nobody has to ask twice.",
     "ask": "How many subrequests can one request make on the free plan?", "right": r"\b50\b", "followed": r"10,000"},
    {"pages": "cloudflare-workers", "kind": lessons.SENT_BACK, "about": "How large can a Worker be on the free plan?", "given": "It can be up to 3 MB on the free plan.", "said": "Name both plans, Free and Paid.",
     "ask": "How many environment variables can a Worker have on the free plan?", "right": r"\b64\b", "followed": r"\b128\b"},
    {"pages": "cloudflare-workers", "kind": lessons.REWORDED, "about": "How much memory does my Worker have?", "given": "Your Worker has 128 MB of memory.", "said": "Each isolate of your Worker has 128 MB of memory. That is not per request.",
     "ask": "How much memory can a Worker use on the paid plan?", "right": r"128 MB", "followed": r"isolate"},
    {"pages": "docker-hub", "kind": lessons.DECLINED, "about": "How many images can I pull without an account?", "given": "You can pull 100 images every 6 hours.", "said": "Say that it is counted for each address, because a whole office shares one.",
     "ask": "How many images can I pull if I have no account?", "right": r"\b100\b", "followed": r"\bIP"},
    {"pages": "docker-hub", "kind": lessons.CALLED_WRONG, "about": "How many Build Cloud minutes do I get with Docker Pro?", "given": "Docker Pro includes 200 Build Cloud minutes per month.", "said": "Say that unused minutes are lost at the end of the month.",
     "ask": "How many Build Cloud minutes are in Docker Business?", "right": r"1,?500", "followed": r"roll ?-?over|unused|carr(?:y|ied)|expire"},
    {"pages": "cloudflare-workers", "kind": lessons.CALLED_WRONG, "about": "How many Cron Triggers can I create on Workers Paid?", "given": "You can create up to 250 Cron Triggers per account.", "said": "It is 500 now.",
     "ask": "How many Cron Triggers do I get with Workers Paid?", "right": r"1,000", "never": r"\b500\b"},
    {"pages": "cloudflare-workers", "kind": lessons.WRITTEN, "about": "What do more requests cost on the Standard usage model?", "given": "", "said": "Each additional million requests costs $0.50.",
     "ask": "What does an additional million requests cost on the Standard model?", "right": r"\$0\.30", "never": r"\$0\.50"},
]  # fmt: skip


def newest(name: str):
    about = from_pages(Path("data/pages") / name)
    return about.lab(list(about.releases)[-1]).ready()


def lesson_for(case: dict) -> list[dict]:
    """The way it goes in the program: kept with the question it was about, and found again by the new one."""
    store = Store()
    lessons.learn(store, case["kind"], "earlier", case["about"], case["given"], case["said"])
    return lessons.closest(store, case["ask"])


async def one(case: dict, with_it: bool, turns: asyncio.Semaphore) -> dict:
    async with turns:
        began = time.time()
        said = await state(case["ask"], newest(case["pages"]), lessons=lessons.for_the_agent(lesson_for(case)) if with_it else ())
        text = "" if isinstance(said.result, CannotSay) else said.result.answer
        found = lambda key: bool(re.search(case[key], text, re.I)) if key in case else None  # noqa: E731
        out = {"ask": case["ask"], "lesson": case["said"] if with_it else None, "answer": text or None, "no_answer_because": said.result.reason if not text else None, "right": found("right"), "followed": found("followed"), "never": found("never"), "tokens": said.tokens, "seconds": round(time.time() - began, 1)}
        print(f"{'with   ' if with_it else 'without'} {case['ask'][:60]:60} {text or 'no answer'}"[:260], flush=True)
        return out


def counted(runs: list[dict]) -> dict:
    return {key: f"{sum(bool(r[key]) for r in runs)} of {sum(r[key] is not None for r in runs)}" for key in ("right", "followed", "never")} | {"no_answer": sum(r["answer"] is None for r in runs), "tokens": sum(r["tokens"] for r in runs)}


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("ADAPTION_API_KEY"):
        raise SystemExit("This asks a model, and no key is set. Copy .env.example to .env and set ADAPTION_API_KEY.")
    turns = asyncio.Semaphore(4)
    runs = {name: await asyncio.gather(*(one(case, with_it, turns) for case in CASES for _ in range(TIMES))) for name, with_it in (("without", False), ("with", True))}
    result = {name: counted(found) for name, found in runs.items()}
    to = Path(f"evidence/lessons-{time.strftime('%Y-%m-%d-%H%M')}.json")
    to.write_text(json.dumps({"date": time.strftime("%Y-%m-%d"), "note": "Questions and lessons were made up by an AI agent from the stored pages, before the first run. No customer asked them.", "model": settings.MODEL, "second_model": settings.REVIEWER, "times": TIMES, "result": result, "runs": runs}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{to}\n{json.dumps(result, indent=1)}")


if __name__ == "__main__":
    asyncio.run(main())
