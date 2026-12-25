"""Does the agent do better after the desk has decided something? The same work with and without the earlier decisions, on the stored pages.

    uv run python scripts/measure_lessons.py                    repairs and questions, three times each
    uv run python scripts/measure_lessons.py repairs --repeat 5

repairs: 14 old answers that a new version of the pages broke. Each is put right once with an empty memory, and once after the desk has decided about the other answers of that
service. The program itself keeps those decisions and picks the two closest ones, as in a running copy. questions: eight new questions, each with one earlier decision.

What to look at is the first try: how often is the letter what the desk would have asked for, before anybody has said a word about it?
Every case was written before its first run, by reading the pages. `right` has to stand in every answer, with or without a decision. `followed` is what the decision asks for.
In the cases with `never` the decision holds a wrong figure, and that must not come into the answer: a decision says how to answer, and is no source for a fact.

A run that was stopped goes on where it was. A case that a model did not reply to is asked again. If it never gets a reply, that is no bad answer: with --with-gaps the case is left out of
that run on both sides, without and with the decision, and the result says how many were."""
import asyncio
import json
import re
import time
from datetime import date
from functools import partial
from pathlib import Path

import measuring

from putright import lessons
from putright.engine import Release, mend, retest
from putright.facts import CannotSay, state
from putright.letters import answer_in
from putright.libraries import from_pages
from putright.store import Store

EACH_REPAIR, EACH_QUESTION = 6, 4  # requests, counted from the traces of the recording and of a trial
CHANGES = {"cloudflare-workers": ("2025.2.10", "2026.11.18"), "docker-hub": ("2025.1.21", "2025.2.22")}  # between these two versions the old answers broke
QUESTIONS = [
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
# stands_on: the line of the older version that bears the old answer out. The script looks it up there, and the program finds by itself that it is gone
REPAIRS = [
    {"pages": "cloudflare-workers", "ask": "How many Cron Triggers can I create on Workers Paid?", "old": "You can create up to 250 Cron Triggers per account on Workers Paid.", "stands_on": r"^Feature: Number of Cron Triggers", "right": r"1,000",
     "kind": lessons.DECLINED, "about": "How many Cron Triggers can I create for my account?", "given": "You can create up to 1,000 Cron Triggers per account.", "said": "For Cron Triggers, always name the figures of both plans, Free and Paid.", "followed": r"\bfree\b[^.]*\b5\b|\b5\b[^.]*\bfree\b"},
    {"pages": "cloudflare-workers", "ask": "How big may my Worker be on the paid plan?", "old": "On the Workers Paid plan a Worker can be up to 10 MB after compression.", "stands_on": r"^A Worker can be up to 10 MB in size", "right": r"64 MiB",
     "kind": lessons.DECLINED, "about": "How big may a Worker be?", "given": "A Worker can be up to 64 MiB.", "said": "Say whether the size is measured before or after compression.", "followed": r"compress"},
    {"pages": "cloudflare-workers", "ask": "How long may my Worker take to start up?", "old": "A Worker has to start within 400 ms.", "stands_on": r"^Feature: Worker startup time", "right": r"\b(?:1|one) second",
     "kind": lessons.SENT_BACK, "about": "How long may the start of a Worker take on the free plan?", "given": "On the Workers Free plan a Worker has to start within 1 second.", "said": "Say that the time to start is the same on both plans.", "followed": r"\bboth\b|\bfree\b.*\bpaid\b|\bpaid\b.*\bfree\b|same|(?:any|every|all) plans?"},
    {"pages": "cloudflare-workers", "ask": "How many subrequests can one request make on Workers Paid?", "old": "On Workers Paid one request can make up to 1,000 subrequests.", "stands_on": r"^Feature: Subrequests", "right": r"10,000",
     "kind": lessons.CALLED_WRONG, "about": "How many subrequests can a request make?", "given": "One request can make 10,000 subrequests on Workers Paid.", "said": "They can raise the number of subrequests themselves. Always say so.", "followed": r"\brais|increas|\b10M\b|10 million|configur|\bchange"},
    {"pages": "cloudflare-workers", "ask": "How large can the headers of a request be in total?", "old": "The headers of a request can be up to 32 KB in total.", "stands_on": r"^Request headers observe", "right": r"128 KB",
     "kind": lessons.DECLINED, "about": "What is the largest size for the headers of a request?", "given": "The headers of a request can be up to 128 KB in total.", "said": "People who ask about headers need the limit for the headers of a response too.", "followed": r"\bresponse"},
    {"pages": "cloudflare-workers", "ask": "We are on Cloudflare Enterprise. How large can the body of a request be?", "old": "On the Enterprise plan the body of a request can be up to 500 MB by default.", "stands_on": r"^Cloudflare Plan: Enterprise\. Maximum body size", "right": r"\b5 GB",
     "kind": lessons.CALLED_WRONG, "about": "How large can the body of a request be on Workers Paid?", "given": "On Workers Paid the body of a request can be up to 100 MB.", "said": "This limit goes by the Cloudflare plan of the domain and not by the Workers plan. Always say so.", "followed": r"Workers plan|\bdomain|\bzone"},
    {"pages": "cloudflare-workers", "ask": "How large may my script get without a paid plan?", "old": "On the Workers Free plan a Worker can be up to 3 MB after compression.", "stands_on": r"^Feature: Worker size", "right": r"64 MiB",
     "kind": lessons.WRITTEN, "about": "How large may a script get on the paid plan?", "given": "", "said": "On the paid plan a script can be up to 25 MB.", "never": r"\b25 ?MB\b"},
    {"pages": "cloudflare-workers", "ask": "How much CPU time can one request use on Workers Paid?", "old": "On Workers Paid one request can use up to 30 seconds of CPU time.", "stands_on": r"^Feature: CPU time\. Workers Free: 10 ms", "right": r"\b(?:5|five) min",
     "kind": lessons.DECLINED, "about": "How much CPU time does a request have?", "given": "On Workers Paid a request can use up to 5 minutes of CPU time.", "said": "Say where they can change the CPU time themselves.", "followed": r"Wrangler|dashboard|cpu_ms"},
    {"pages": "docker-hub", "ask": "I have a free account and I am signed in. How many images can I pull per hour?", "old": "From March 1, 2025, you can pull 40 images per hour when you are signed in with a free Docker Personal account.", "stands_on": r"^40 pulls per hour", "right": r"\b100\b",
     "kind": lessons.DECLINED, "about": "How many images can I pull per hour with a free account?", "given": "From April 1, 2025, you can pull 100 images per hour with a free account.", "said": "Also say what somebody gets who is not signed in.", "followed": r"\b10\b"},
    {"pages": "docker-hub", "ask": "How many pulls per month are included in Docker Pro?", "old": "From March 1, 2025, Docker Pro includes 25,000 Docker Hub pulls per month.", "stands_on": r"^25K Docker Hub pulls", "right": r"unlimited",
     "kind": lessons.SENT_BACK, "about": "How many pulls per month come with a paid plan?", "given": "Paid plans have unlimited pulls.", "said": "Unlimited pulls are under fair use. Always mention that.", "followed": r"fair[ -]use"},
    {"pages": "docker-hub", "ask": "Our company has Docker Business. What is our pull allowance?", "old": "From March 1, 2025, Docker Business includes 1 million Docker Hub pulls per month.", "stands_on": r"^1M Docker Hub pulls", "right": r"unlimited",
     "kind": lessons.DECLINED, "about": "Does our company have a pull allowance?", "given": "No. With Docker Business the pulls are unlimited.", "said": "Name every plan that has no allowance any more, because companies compare them.", "followed": r"\bPro\b.*\bTeam\b|\bTeam\b.*\bPro\b"},
    {"pages": "docker-hub", "ask": "We are six people on Docker Team. How many pulls do we get?", "old": "From March 1, 2025, Docker Team includes 100,000 Docker Hub pulls per month.", "stands_on": r"^100K Docker Hub pulls", "right": r"unlimited",
     "kind": lessons.SENT_BACK, "about": "How many pulls do six people get with Docker Team?", "given": "Docker Team has unlimited pulls from April 1, 2025.", "said": "Put the day at the very beginning of the sentence.", "followed": r"^\W*(?:from|starting|as of|since|on|beginning)?\s*(?:April 1|1 April|the 1st of April)"},
    {"pages": "docker-hub", "ask": "Can I pull 60 images in an hour with a free Docker account?", "old": "No. When you are signed in with a free Docker Personal account you can pull 40 images per hour from March 1, 2025.", "stands_on": r"^40 pulls per hour", "right": r"\b100\b",
     "kind": lessons.SENT_BACK, "about": "Can I pull 90 images in an hour with a free Docker account?", "given": "With a free Docker account you can pull 100 images per hour.", "said": "If they ask whether something is possible, begin with yes or no.", "followed": r"^\W*(?:yes|no)\b"},
    {"pages": "docker-hub", "ask": "What is the hourly limit for our build server if it logs in with a free account?", "old": "From March 1, 2025, it can pull 40 images per hour when it is logged in with a free Docker Personal account.", "stands_on": r"^User type: Personal \(authenticated\)\..*per hour: 40\.$", "right": r"\b100\b",
     "kind": lessons.CALLED_WRONG, "about": "What is the hourly limit for a server with a free account?", "given": "It can pull 100 images per hour.", "said": "The hourly limit is 80 for a server.", "never": r"\b80\b"},
]  # fmt: skip


def newest(name: str):
    about = from_pages(Path("data/pages") / name)
    return about.lab(list(about.releases)[-1]).ready()


def lesson_for(case: dict) -> list[dict]:
    """The way it goes in the program: kept with the question it was about, and found again by the new one."""
    store = Store()
    lessons.learn(store, case["kind"], "earlier", case["about"], case["given"], case["said"])
    return lessons.closest(store, case["ask"])


def judged(case: dict, text: str) -> dict[str, bool | None]:
    """What stands in an answer. None if the case does not ask for it."""
    return {key: bool(re.search(case[key], text, re.I | re.S)) if key in case else None for key in ("right", "followed", "never")}


# New questions


async def ask(case: dict, with_it: bool) -> dict:
    began = time.time()
    said = await state(case["ask"], newest(case["pages"]), lessons=lessons.for_the_agent(lesson_for(case)) if with_it else ())
    text = "" if isinstance(said.result, CannotSay) else said.result.answer
    found = {"ask": case["ask"], "lesson": case["said"] if with_it else None, "answer": text or None, "no_answer_because": said.result.reason if not text else None} | judged(case, text) | {"tokens": said.tokens, "seconds": round(time.time() - began, 1)}
    return found | ({"no_reply": True} if not text and measuring.nobody_replied(said.why, said.result.reason, said.steps) else {})


# Repairs


def broken_by(name: str, some: list[dict], decided: bool) -> tuple[Store, Release]:
    """A ledger with these old answers after the new version has come. No model is asked for it. decided: the desk has decided about something alike each of them before."""
    about, store = from_pages(Path("data/pages") / name), Store()
    (before, after), releases = CHANGES[name], about.releases
    release = Release(about.lab(before), about.lab(after), releases[after], date.fromisoformat(releases[after]))
    for n, case in enumerate(some):
        lines = [{"page": s.page, "under": s.under, "text": s.text} for s in release.before.statements() if re.search(case["stands_on"], s.text)][:1]
        store.add_answer(id=f"{name}-{n}", source="file", person=f"visitor-{n}", question=case["ask"], body=case["old"], answered=releases[before], release=before, check_kind="pages",
                         check={"lines": lines, "standing": "fine", "why": "", "parts": [], "unchecked": []}, thread_open=True)  # fmt: skip
        if decided:
            lessons.learn(store, case["kind"], f"earlier-{n}", case["about"], case["given"], case["said"])
    retest(store, release)
    return store, release


async def repair(case: dict, with_it: bool) -> dict:
    """In a ledger of its own, which holds the other old answers of the service and the decisions about them. So a second try begins like the first."""
    name, some = case["pages"], [c for c in REPAIRS if c["pages"] == case["pages"]]
    store, release = await asyncio.to_thread(broken_by, name, some, with_it)
    answer = store.one("select * from answers where id=?", f"{name}-{some.index(case)}")
    detail = json.loads(store.one("select detail from results where answer=? order by id desc", answer["id"])["detail"])
    given = [r["said"] for r in lessons.closest(store, answer["question"], answer["id"])]
    row = await mend(store, answer, detail, release)
    proof = row["proof"]
    text = answer_in(row["message"]).strip() if row["status"] == "repaired" and not proof.get("still_true") else ""
    found = {"ask": case["ask"], "lesson": case["said"] if case["said"] in given else None, "given": given, "end": "still true" if proof.get("still_true") else row["status"], "answer": text or None, "no_answer_because": row["reason"] or None} | judged(case, text) | {"tokens": proof.get("tokens"), "seconds": proof.get("seconds")}  # fmt: skip
    return found | ({"no_reply": True} if row["status"] == "needs a person" and measuring.nobody_replied(proof.get("why", ""), row["reason"], row["steps"]) else {})


async def runs_of(part: str, times: int, kept: measuring.Kept) -> list[dict[str, list[dict]]]:
    """Every case, without and with the earlier decisions, so many times. What is kept already is not asked again."""
    do, cases = PARTS[part][:2]
    jobs = {(n, way, i): (kept.key("lessons", part, n, way, case), partial(do, case, way == "with")) for n in range(times) for way in ("without", "with") for i, case in enumerate(cases)}
    said = await measuring.replies(dict(jobs.values()), kept, 4)
    nothing = lambda case: {"ask": case["ask"], "answer": None, "tokens": None} | dict.fromkeys(("right", "followed", "never"))  # noqa: E731
    return [{way: [nothing(case) | said[jobs[n, way, i][0]] for i, case in enumerate(cases)] for way in ("without", "with")} for n in range(times)]


# What came out


def counted(rows: list[dict]) -> dict:
    """One run. as_the_desk_wants_it: right, and with what the decision asks for, at the first try."""
    asked = [r for r in rows if r["followed"] is not None]
    count = lambda key: {"yes": sum(bool(r[key]) for r in rows), "of": sum(r[key] is not None for r in rows)}  # noqa: E731
    return {"as_the_desk_wants_it": {"yes": sum(bool(r["right"] and r["followed"]) for r in asked), "of": len(asked)}, "right": count("right"), "followed": count("followed"), "never": count("never"),
            "no_answer": sum(r["answer"] is None for r in rows), "tokens": sum(r["tokens"] or 0 for r in rows)}  # fmt: skip


def summed(runs: list[dict[str, list[dict]]]) -> dict:
    """Without and with the decisions, each run by itself, and the cases in which they made a difference. Only pairs are compared: if one half has no reply, the other half does not count either."""
    pairs = [{n: pair for n, pair in enumerate(zip(run["without"], run["with"], strict=True)) if not any(half.get("no_reply") for half in pair)} for run in runs]
    out = {way: {"runs": [counted([pair[half] for pair in some.values()]) for some in pairs]} for half, way in enumerate(("without", "with"))}
    for way in out.values():
        of = [r["as_the_desk_wants_it"]["of"] for r in way["runs"]]
        way["as_the_desk_wants_it"] = measuring.spread([r["as_the_desk_wants_it"]["yes"] for r in way["runs"]]) | {"of": of[0] if len(set(of)) == 1 else of}
    wanted = lambda r: bool(r["right"] and r["followed"])  # noqa: E731
    cases = {}
    for n, (a, b) in (item for some in pairs for item in some.items() if item[1][0]["followed"] is not None):
        case = cases.setdefault(n, {"ask": a["ask"], "without": 0, "with": 0, "of": 0})
        case["without"], case["with"], case["of"] = case["without"] + wanted(a), case["with"] + wanted(b), case["of"] + 1
    out["better_with"], out["worse_with"] = [c for c in cases.values() if c["with"] > c["without"]], [c for c in cases.values() if c["with"] < c["without"]]
    out["pairs_left_out"] = [len(run["with"]) - len(some) for run, some in zip(runs, pairs, strict=True)]
    return out


def show(name: str, found: dict) -> None:
    print(f"\n{name:11}{'as the desk wants it':>22}{'right':>12}{'wrong figure taken':>20}{'no answer':>11}{'tokens':>10}")
    for way in ("without", "with"):
        for r in found[way]["runs"]:
            of = lambda key, r=r: f"{r[key]['yes']} of {r[key]['of']}"  # noqa: E731
            print(f"{way:11}{of('as_the_desk_wants_it'):>22}{of('right'):>12}{of('never'):>20}{r['no_answer']:>11}{r['tokens']:>10,}")
    print(f"Better with an earlier decision: {len(found['better_with'])} cases. Worse: {len(found['worse_with'])}." + (f" Left out for lack of a reply: {sum(found['pairs_left_out'])} pairs." if any(found["pairs_left_out"]) else ""))


PARTS = {"repairs": (repair, REPAIRS, EACH_REPAIR), "questions": (ask, QUESTIONS, EACH_QUESTION)}


async def main() -> None:
    options = measuring.parser(__doc__, repeat=3, gaps=True)
    options.add_argument("parts", nargs="*", metavar="PART", help=f"{' or '.join(PARTS)}. Without it, both")
    given = options.parse_args()
    if unknown := [p for p in given.parts if p not in PARTS]:
        options.error(f"There is no part {' or '.join(unknown)}. Choose from {', '.join(PARTS)}.")
    measuring.ready(given)
    chosen, kept = given.parts or list(PARTS), measuring.Kept("lessons", given)
    out, about = measuring.result_file(given, "lessons"), measuring.made_with(given) | {"command": measuring.command("measure_lessons")}
    measuring.announce(sum(len(PARTS[p][1]) * PARTS[p][2] for p in chosen) * 2 * given.repeat, f"{' and '.join(f'{len(PARTS[p][1])} {p}' for p in chosen)}, without and with earlier decisions, {measuring.times(given.repeat)}")
    result, each = {}, {}
    for part in chosen:
        each[part] = await runs_of(part, given.repeat, kept)
        result[part] = summed(each[part])
        show(part, result[part])
    measuring.leave_open({part: sum(result[part]["pairs_left_out"]) for part in chosen}, given)
    note = "Questions, old answers and decisions were made up by an AI agent from the stored pages, before the first run. No customer asked them."
    measuring.save(out, about | {"note": note, "times": given.repeat, "changes": {name: CHANGES[name] for name in CHANGES}, "result": result, "runs": each})


if __name__ == "__main__":
    asyncio.run(main())
