"""A question of a visitor: answered with lines of the published page or with code that ran, or kept for a person at the desk."""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable
from datetime import date

import httpx
from pydantic_ai.exceptions import ModelAPIError, ModelConnectionError

from .engine import FROM_PAGES, TooLong, in_time, in_words, remembered, remembered_lines, silent
from .evals import material
from .facts import CannotSay, cut_short, state, told
from .jumps import unsure
from .lab import LabDown
from .lessons import closest, for_the_agent
from .message import around, careful
from .pace import URGENT
from .repair import STOPPED, Answered, CannotAnswer, answer
from .settings import NoKey
from .shared import Shared
from .store import how_many, now
from .tracing import span

UNREACHABLE = (ModelAPIError, NoKey, httpx.HTTPError, OSError)  # the provider failed, which says nothing about the question
WITH_CODE = 1800.0  # the most seconds for an answer with code. Somebody is waiting, so it is less than a repair may take. FROM_PAGES is the same for both
START_HERE = "A person approved a corrected answer to a question like this one. It stands on {}. Read there first, and use it only if it settles this question too."
WITH_A_PERSON = "Your question is now with a person at the desk. If they answer it, you will read that on this page."
CLOSED = "A person at the desk has read your question and left it without an answer."
STAYS_AS_IT_IS = "A person at the desk has read your note, and the correction stays as it is."
REPLACED = "A person at the desk has read your note. The correction it was about has been replaced since then."
NOT_ALL_OF_IT = "The code ran in a test. A second AI model read this answer and thinks that something is still missing, so check that it does what you need before you rely on it."
INSTEAD = {  # what the visitor reads when there is no answer. Every sentence is fixed: what the model says about its own failure is for the operator
    "silent": "{pages} leave this open, so I am not giving you an answer.",
    "disputed": "What {pages} say about this can be read in more than one way, so I am not giving you an answer.",
    "unchecked": "I have a possible answer, but it could not be checked, so I am not giving it to you.",
    "jumped": "A figure on {pages} changed by a lot, and that may be a mistake, so I am not giving you an answer from it yet.",
    "no model": "I could not reach the AI model that answers here. That says nothing about your question.",
    "language": "I can only read questions in English. If you can, please ask again in English.",
    "lab": "The test lab is down, so I cannot check an answer. I would rather not guess.",
    "error": "Something went wrong on our side. Your question was not answered.",
    "": "I found no answer that passes my checks, so I am not giving you one.",  # it stopped before it was done
}


def instead(here: Shared, why: str, version: str) -> str:
    """Why there is no answer, as the visitor reads it, and what happens now. A question about something else goes to nobody."""
    if why == "off topic":
        return f"I only answer questions about {'' if here.about.pages else 'using '}{here.about.name}."
    if here.about.pages:
        said = INSTEAD.get(why, INSTEAD[""]).format(pages=f"the pages of {in_words(date.fromisoformat(here.releases[version]))}")
    else:
        said = f"I found no code that passes a test on {version}, so I am not giving you an answer." if why in ("silent", "stopped", "disputed", "") else INSTEAD[why]
    return " ".join(filter(None, [said[0].upper() + said[1:], WITH_A_PERSON, here.about.contact]))


def start_question(here: Shared, key: str, person: str, question: str) -> None:
    here.jobs[key] = {"id": key, "person": person, "question": question, "began": time.time(), "steps": []}
    here.background(run_question(here, here.jobs[key]))


def left_open(here: Shared, job: dict, why: str, reason: str, version: str, jump: dict | None = None) -> None:
    """The question is kept with what was found, and it goes to the desk. jump: the figure that a person has to look at first."""
    here.store.write("update questions set state=?, why=?, reason=?, said=?, steps=?, version=?, jump=? where id=?", "closed" if why == "off topic" else "open", why, cut_short(reason, 1000), instead(here, why, version), json.dumps(job["steps"]), version, json.dumps(jump) if jump else "", job["id"])
    here.store.event("declined", "A question was about something else." if why == "off topic" else f"A question is left for a person. {cut_short(reason, 300)}", job["id"])
    here.jobs.pop(job["id"], None)


def answered(here: Shared, job: dict) -> None:
    """It stands among the answers now."""
    here.store.write("delete from questions where id=?", job["id"])
    here.jobs.pop(job["id"], None)


async def before_long(work: Awaitable, seconds: float):
    """What the work gives. If the models do not come to an end in time, the question goes to a person, and the next visitor gets this place."""
    if (found := await in_time(work, seconds)) is None:
        raise TooLong(silent(seconds)["reason"])
    return found


def broke_down(error: Exception) -> tuple[str, str]:
    """Why, and what the operator reads about it."""
    if isinstance(error, TooLong):
        return "no model", str(error)
    if isinstance(error, UNREACHABLE):  # its own text is left out, because a provider may repeat a part of the key
        code = getattr(error, "status_code", None)
        return "no model", f"The AI model could not be reached: {type(error).__name__}{f', status {code}' if code else ''}"
    return "lab" if isinstance(error, LabDown) else "error", f"{type(error).__name__}: {str(error)[:200]}"


async def run_question(here: Shared, job: dict) -> None:
    if here.about.pages:
        return await run_page_question(here, job)
    store, lab, version = here.store, here.lab, here.arriving()
    URGENT.set(True)
    async with here.visiting:
        try:
            known = remembered(store, job["question"], version)
            with span("answer one question", "AGENT", job["question"], session=job["id"]) as s:
                out = await before_long(answer(job["question"], await asyncio.to_thread(lab(version).ready), watch=job["steps"].append, known=known, released=here.releases[version]), WITH_CODE)
                s.output("proven" if out.proof else out.result.reason)
        except Exception as error:
            why, reason = broke_down(error)
            store.event("error", reason)
            return left_open(here, job, why, reason, version)
    if here.arriving() != version:  # a release was loaded meanwhile and its re-test did not see this answer
        return await run_question(here, job)
    if not isinstance(out.result, Answered) or out.proof is None:
        off_topic, reason = isinstance(out.result, CannotAnswer) and out.result.off_topic, out.result.reason
        why = "off topic" if off_topic else "unchecked" if out.unchecked else "no model" if reason == STOPPED[ModelConnectionError] else "stopped" if reason in STOPPED.values() else "silent"
        return left_open(here, job, why, reason, version)
    r, doubted = out.result, bool(out.opinion) and out.opinion.does_the_job != "yes"
    store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body="\n".join([r.explanation, "", "```python", r.code, "```", *around(out), *careful(r.code, job["question"]), *(["", NOT_ALL_OF_IT] if doubted else [])]), answered=now()[:10], release=version,
                     check_kind="proof", check={"code": r.code, "setup": r.setup, "check": r.check, "evidence": r.evidence, "added": out.added, "seconds": out.seconds, "real_replies": out.proof.real_replies,
                                                 "need": out.need and out.need.model_dump(), "review": out.opinion and out.opinion.dict(), "started_from": [k["id"] for k in known], "trace": s.trace}, thread_open=True)  # fmt: skip
    store.event("answered", f"Answered a live question; the code ran on {version}." + (f" It started from {how_many(len(known), 'earlier answer')} that still work{'s' if len(known) == 1 else ''}." if known else "") + (" The second model thinks that something is still missing, and the answer says so." if doubted else ""), job["id"])
    answered(here, job)


async def run_page_question(here: Shared, job: dict) -> None:
    """The same promise for an answer without code: it stands on lines of the published page, or it is not given."""
    store, lab, version = here.store, here.lab, here.arriving()
    published = in_words(date.fromisoformat(here.releases[version]))
    URGENT.set(True)
    async with here.visiting:
        try:
            pages = lab(version).ready()
            known, given = remembered_lines(store, job["question"], pages), closest(store, job["question"])
            with span("answer one question", "AGENT", job["question"], session=job["id"]) as s:
                said = await before_long(state(job["question"], pages, job["steps"].append, lessons=(*for_the_agent(given), *(START_HERE.format(" and ".join(f"[{i}]" for i in k["because"])) for k in known))), FROM_PAGES)
                s.output(said.result.model_dump())
                if not isinstance(said.result, CannotSay):
                    s.fields(question=job["question"], answer=said.result.answer, proof="\n".join(line["text"] for line in said.lines),
                             context=material(job["question"], said.result.answer, said.result.because, pages), proven_by="the page")  # fmt: skip
        except Exception as error:
            why, reason = broke_down(error)
            store.event("error", reason)
            return left_open(here, job, why, reason, version)
    if here.arriving() != version:
        return await run_page_question(here, job)
    if isinstance(said.result, CannotSay):
        job["steps"] = said.steps or job["steps"]  # the plan stands first in these
        return left_open(here, job, said.why or ("off topic" if said.result.off_topic else "silent" if said.settled else "stopped"), said.result.reason, version)
    if leap := await asyncio.to_thread(unsure, store, said.result.answer, said.lines, lab, here.since_we_began(version)):
        job["steps"].append({"step": "by rule", "about": f"a figure on the page went from {leap['from']} to {leap['to']}, so a person looks at the page first", "ok": False, "at": said.seconds})
        return left_open(here, job, "jumped", f'A figure on the page changed by a lot: {leap["from"]} to {leap["to"]}. Nobody has said yet that the page is right, so this answer was not sent: "{said.result.answer.strip()}"', version, leap)
    store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body=told(said.result.answer.strip(), said.lines, published, pages=pages, question=job["question"], left=said.left), answered=now()[:10], release=version,
                     check_kind="pages", check={"lines": said.lines, "marks": said.marks and said.marks.model_dump(), "seconds": said.seconds, "started_from": [k["id"] for k in known], "trace": s.trace} | ({"lessons": given} if given else {}) | ({"plan": said.plan} if said.plan else {}), thread_open=True)  # fmt: skip
    store.event("answered", f"Answered a live question from {how_many(len(said.lines), 'line')} of the pages." + (f" The agent was shown where {how_many(len(known), 'corrected answer')} to similar questions stand{'s' if len(known) == 1 else ''}." if known else ""), job["id"])
    answered(here, job)
