"""A question of a visitor: answered with lines of the published page or with code that ran, or not at all."""
from __future__ import annotations

import asyncio
from datetime import date

from .engine import in_words, remembered, remembered_lines
from .evals import material
from .facts import CannotSay, state, told
from .lab import LabDown
from .message import around, careful
from .pace import URGENT
from .repair import Answered, CannotAnswer, answer
from .shared import Shared
from .store import now
from .tracing import span

START_HERE = "A person approved a corrected answer to a question like this one. It stands on {}. Read there first, and use it only if it settles this question too."


async def run_question(here: Shared, job: dict) -> None:
    if here.about.pages:
        return await run_page_question(here, job)
    store, lab, version = here.store, here.lab, here.arriving()
    URGENT.set(True)
    async with here.visiting:
        try:
            known = remembered(store, job["question"], version)
            with span("answer one question", "AGENT", job["question"], session=job["id"]) as s:
                out = await answer(job["question"], await asyncio.to_thread(lab(version).ready), watch=job["steps"].append, known=known, released=here.releases[version])
                s.output("proven" if out.proof else out.result.reason)
        except LabDown:
            job.update(state="failed", reason="The test lab is down, so I cannot check an answer. I would rather not guess.")
            return
        except Exception as error:
            store.event("error", f"{type(error).__name__}: {str(error)[:200]}")
            job.update(state="failed", reason="Something went wrong on our side. Your question was not answered.")
            return
    if here.arriving() != version:  # a release was loaded meanwhile and its re-test did not see this answer
        return await run_question(here, job)
    if not isinstance(out.result, Answered) or out.proof is None:
        off_topic = isinstance(out.result, CannotAnswer) and out.result.off_topic
        # Fixed words only. What the model says about its own failure is for the operator, not for the person.
        job.update(state="failed", reason=f"I only answer questions about using {here.about.name}." if off_topic else f"I could not prove an answer on {version}, so I am not giving you one.")
        store.event("declined", "A question was not about this library." if off_topic else f"No answer could be proven for a question. The agent said: {out.result.reason[:200]}")
        return
    r = out.result
    store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body="\n".join([r.explanation, "", "```python", r.code, "```", *around(out), *careful(r.code, job["question"])]), answered=now()[:10], release=version,
                     check_kind="proof", check={"code": r.code, "setup": r.setup, "check": r.check, "evidence": r.evidence, "added": out.added, "seconds": out.seconds, "real_replies": out.proof.real_replies,
                                                 "need": out.need and out.need.model_dump(), "review": out.opinion and out.opinion.dict(), "started_from": [k["id"] for k in known]}, thread_open=True)  # fmt: skip
    store.event("answered", f"Answered a live question; the code ran on {version}." + (f" It started from {len(known)} earlier answers that still work." if known else ""), job["id"])
    job["state"] = "answered"


async def run_page_question(here: Shared, job: dict) -> None:
    """The same promise for an answer without code: it stands on lines of the published page, or it is not given."""
    store, lab, version = here.store, here.lab, here.arriving()
    published = in_words(date.fromisoformat(here.releases[version]))
    URGENT.set(True)
    async with here.visiting:
        try:
            pages = lab(version).ready()
            known = remembered_lines(store, job["question"], pages)
            with span("answer one question", "AGENT", job["question"], session=job["id"]) as s:
                said = await state(job["question"], pages, job["steps"].append, lessons=tuple(START_HERE.format(" and ".join(f"[{i}]" for i in k["because"])) for k in known))
                s.output(said.result.model_dump())
                if not isinstance(said.result, CannotSay):
                    s.fields(question=job["question"], answer=said.result.answer, proof="\n".join(line["text"] for line in said.lines),
                             context=material(job["question"], said.result.answer, said.result.because, pages), proven_by="the page")  # fmt: skip
        except Exception as error:
            store.event("error", f"{type(error).__name__}: {str(error)[:200]}")
            job.update(state="failed", reason="Something went wrong on our side. Your question was not answered.")
            return
    if here.arriving() != version:
        return await run_page_question(here, job)
    if isinstance(said.result, CannotSay):
        job.update(state="failed", reason=f"I only answer questions about {here.about.name}." if said.result.off_topic else f"The pages of {published} do not settle this, so I am not giving you an answer. The operator can see why.")
        store.event("declined", "A question was about something else." if said.result.off_topic else f"The pages do not settle a question. The agent said: {said.result.reason[:300]}")
        return
    store.add_answer(id=job["id"], source="live", person=job["person"], question=job["question"], body=told(said.result.answer.strip(), said.lines, published), answered=now()[:10], release=version,
                     check_kind="pages", check={"lines": said.lines, "marks": said.marks and said.marks.model_dump(), "seconds": said.seconds, "started_from": [k["id"] for k in known]}, thread_open=True)  # fmt: skip
    store.event("answered", f"Answered a live question from {len(said.lines)} lines of the pages." + (f" The agent was shown where {len(known)} corrected answers to similar questions stand." if known else ""), job["id"])
    job["state"] = "answered"
