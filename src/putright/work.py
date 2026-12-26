"""What runs in the background: reading past answers, a re-test and the repairs after it, a person's report, a repair that was sent back, and the look at the live pages."""
from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import limits, watch
from .engine import (
    BEGINS,
    READY,
    HeldUp,
    Release,
    alike,
    compare_ahead,
    first_check,
    first_reading,
    found_none,
    look_up_moves,
    mend,
    pass_on,
    repaired_before,
    reported,
    retest,
    still_no_answer,
    undecided,
    unread,
)
from .jumps import between, is_right
from .lab import LabDown, LabError
from .pace import URGENT
from .pages import service
from .questions import start_question
from .releases import NoIndex, keep, newer
from .review import why_no_reply
from .shared import Shared, Text
from .store import DOWN, HELD_UP, Store, how_many, now, today
from .twins import grouped
from .watch import NoPage, look


class Report(BaseModel):
    note: Text = Field(min_length=3, max_length=1000)
    version: str = ""  # of a library. Pages are the same for everybody, so there it is always the version in use


def new_ones(here: Shared) -> list[dict]:
    return [a for a in unread(here.store, here.releases, here.store.get("release")) if a["id"] not in here.unreadable]


def next_job(here: Shared, by_itself: bool = False) -> None:
    """One job at a time. Each ends with this, so what came in meanwhile is not forgotten, and the desk never looks idle in between. by_itself: see run_first_check()."""
    if new_ones(here):
        here.work["running"] = f"Testing past answers on {here.store.get('release')}"
        here.background(run_first_check(here, by_itself))
    else:
        here.work["running"] = ""


def read_new_ones(here: Shared, by_itself: bool = False) -> None:
    if not here.work["running"]:
        next_job(here, by_itself)


async def run_first_check(here: Shared, by_itself: bool = False) -> None:
    """Test past answers nobody has tested yet, then repair those that were wrong or broke since. by_itself: the program goes on after an outage, so what else stands still is left to a person."""
    store, lab, version = here.store, here.lab, here.store.get("release")
    mine = {a["id"] for a in unread(store, here.releases, version)}
    here.unreadable -= mine  # those that were left over are read again as well
    here.down -= mine
    try:
        if here.about.pages:
            _, left = await first_reading(store, lambda v: lab(v).ready(), here.releases, version, lambda a, v: here.work["checked"].__setitem__(a["id"], v))
            here.down |= {i for i, no_reply in left.items() if no_reply}
            here.unreadable.update(left)
            if left:
                here.why_unread = why_no_reply() if os.getenv("ADAPTION_API_KEY") else "no model key is set"
                store.event("error", f"{how_many(len(left), 'past answer')} could not be read, because {here.why_unread}.")
        else:
            await asyncio.to_thread(first_check, store, lab, here.releases, version)
    except Exception as error:
        if isinstance(error, LabDown):
            here.down |= {a["id"] for a in new_ones(here)}
        here.unreadable.update(a["id"] for a in new_ones(here))
        here.why_unread = "the check stopped early. The log says why"
        store.event("error", f"The first check stopped: {type(error).__name__}: {str(error)[:200]}")
    only = mine if by_itself or limits.reached(store, version) else None  # what waits for a person goes on waiting. One that was just read may need no agent
    if any(b["tested_on"] == version and not b["held_up"] and (only is None or b["id"] in only) for b in here.unfinished()):
        return await run_release(here, here.before_this(version), version, retested=True, stopped=False, only=only)
    next_job(here)


def new_release(here: Shared, version: str) -> None:
    """Begin the re-test on a newer version, or say why it cannot begin now. What waits for a decision does not hold it up."""
    work, current = here.work, here.store.get("release")
    if work["running"]:
        raise HTTPException(409, "A re-test is already running.")
    if work["looking"]:
        raise HTTPException(409, "The live pages are being read. This takes a few seconds.")
    if version not in here.releases or list(here.releases).index(version) <= list(here.releases).index(current):
        raise HTTPException(400, "Choose a later release.")
    here.next_try, here.tries_are_over = None, False  # the tries are counted for each version
    work.update(running=f"Re-testing on {version}", checked={}, steps={})
    here.background(run_release(here, current, version))


async def run_release(here: Shared, old: str, new: str, retested: bool = False, stopped: bool = True, only: set[str] | None = None) -> None:
    """stopped: also take up repairs that stood still because the model or the lab was down. A new answer is no reason to ask for all of those again. only: work on none but these answers."""
    store, lab, work = here.store, here.lab, here.work
    try:
        if not retested:
            here.down.discard("retesting")  # only here: repairs on the version in use do not begin a re-test that the lab stopped
            store.put("retesting", new)  # first of all, so a restart goes on with it
            if new != list(here.releases)[-1]:
                store.put("replayed", new)  # see Shared.calendar()
            while work["again"] or here.reporting:  # what a person asked for on the old version is finished first. Nothing new of that kind begins meanwhile
                await asyncio.sleep(0.1)
        before, after = lab(old), lab(new)
        await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
        release = Release(before, after, here.releases[new], date.fromisoformat(here.releases[new]))
        if not retested:
            store.event("release", f"Release {new} arrived.")
            for leap in await asyncio.to_thread(between, before, after, [lab(v) for v in here.since_we_began(new)[:-2]]) if here.about.pages else []:
                store.event("jumped", f"On the new pages a figure changed by a lot: {leap['from']} to {leap['to']}, under {leap['line']['under'] or leap['line']['page']}. Check that the page is right. Until somebody says so, a new question about it goes to a person.")
            await asyncio.to_thread(retest, store, release, lambda a, v: work["checked"].__setitem__(a["id"], v))
            later = list(here.releases)[list(here.releases).index(new) + 1 :]
            if gone := store.next_version(old, new, later, list(undecided(store, release))):
                store.event("overtaken", f"{gone} {'repair' if gone == 1 else 'repairs'} still waited for a decision when {new} came. {'Its answer was' if gone == 1 else 'Their answers were'} tested again.")
            take_up(here)
        broken = [b for b in here.unfinished() if b["tested_on"] == new and (stopped or not b["held_up"]) and (only is None or b["id"] in only)]
        here.down -= {b["id"] for b in broken}
        known: dict = {}
        details = {b["id"]: here.last_detail(b["id"]) for b in broken}
        if names := sorted({tuple(p) for d in details.values() for p in d["gone"]}):
            work["running"] = f"Looking up where {len(names)} names went"
            await asyncio.to_thread(look_up_moves, names, release, known)
            await asyncio.to_thread(compare_ahead, broken, {i: d["gone"] for i, d in details.items()}, known, release)
            broken = in_turn(broken, {i: d["gone"] for i, d in details.items()}, known)
        work["running"] = f"Repairing {len(broken)} answers"

        def when(row: dict) -> Release:
            """What it broke against is the last release it was fine on, which may be older than the one before this."""
            fine = store.one("select release from results where answer=? and verdict='fine' order by id desc", row["id"])
            return Release(lab(fine["release"] if fine and fine["release"] in here.releases else old), after, release.published, here.calendar(row["source"], new, arriving=not retested))

        too_long: list[str] = []  # answers for which the models did not come to an end in time
        with_agent: set[str] = set()  # the agent works on these now
        not_begun: list[str] = []  # for these it has not begun, because it may not go on without a yes: see limits.py
        settled = lambda answer: store.one(f"select 1 from repairs r where answer=? and after_release=? and not {HELD_UP}", answer, new)  # noqa: E731

        def begins(answer: str) -> None:
            limits.begins(store, new)
            with_agent.add(answer)

        async def by_lookup_or_agent(row: dict, gone: list, *given, **more) -> dict | None:
            """Repair one answer, if the agent is not needed or may begin with one more. What came to nothing in an outage or needed no model leaves its place free."""
            BEGINS.set(lambda: begins(row["id"]))
            while not too_long:
                free = False
                try:
                    if limits.reached(store, new) and not found_by_lookup(gone, known):
                        raise limits.Enough
                    made = await mend(store, row, *given, **more)
                    free = bool(made) and (made["proof"].get("why") in DOWN or without_the_agent(made["proof"]))
                    return made
                except limits.Enough:
                    while with_agent and limits.reached(store, new):
                        await asyncio.sleep(0.1)  # one of those that are worked on now may leave its place free
                    if limits.reached(store, new):
                        raise
                except (HeldUp, LabDown):
                    free = True
                    raise
                except asyncio.CancelledError:
                    free = not settled(row["id"])
                    raise
                finally:
                    if row["id"] in with_agent:
                        with_agent.discard(row["id"])
                        if free:
                            limits.came_to_nothing(store, new)
            raise limits.Enough

        async def one(same: list[dict]) -> None:
            """An answer that broke, and the others like it. If the provider has gone silent, the rest is not begun: each would only wait as long, and the desk with it."""
            async with here.repairing:
                if too_long:
                    here.down.update(r["id"] for r in same)
                    return
                same = [r for r in same if not settled(r["id"])]  # a person may have written the answer themselves while this one waited its turn
                if not same:
                    return
                row, notes = same[0], [here.note_left(r["id"]) for r in same]
                URGENT.set(row["source"] == "live")
                steps = work["steps"].setdefault(row["id"], [])
                try:
                    release, detail, note = when(row), details[row["id"]], notes[0][1]
                    await asyncio.to_thread(release.before.ready)
                    made, others = repaired_before(store, row, detail, release, note), same
                    if not made:
                        tried = await by_lookup_or_agent(row, detail["gone"], detail, release, known, watch=steps.append, note=note)
                        if found_none(tried):
                            still_no_answer(store, same, new)
                        made, others = store.one("select * from repairs where answer=? and after_release=? order by round desc", row["id"], new), same[1:]
                        if made and json.loads(made["proof"]).get("too_long"):
                            too_long.append(row["id"])
                    if made and others:
                        await asyncio.to_thread(pass_on, store, made, others, release)
                    for r, (last, _) in zip(same, notes, strict=True):
                        here.mind_who_stays(r["id"])
                        if last:
                            here.note_went_along(r["id"], last)
                except limits.Enough:
                    not_begun.extend(r["id"] for r in same)
                finally:
                    work["steps"].pop(row["id"], None)  # what is listed here is being worked on now

        groups = await asyncio.to_thread(grouped, broken, lambda row: alike(store, row, details[row["id"]], when(row), here.note_left(row["id"])[1]))
        for same, result in zip(groups, await asyncio.gather(*(one(same) for same in groups), return_exceptions=True), strict=True):
            if isinstance(result, LabDown):
                here.down.update(r["id"] for r in same)
            if isinstance(result, BaseException) and not isinstance(result, HeldUp):
                store.event("error", f"{type(result).__name__}: {str(result)[:200]}")
        if not_begun and limits.reached(store, new):
            ask_for_more(here, new)
        else:
            here.down.update(not_begun)  # the provider went silent while they waited for a place
            say_what_was_down(here, new, bool(too_long or not_begun))
    except Exception as error:
        if isinstance(error, LabDown):
            here.down |= {"retesting"} if store.get("retesting") == new else {b["id"] for b in here.unfinished() if b["tested_on"] == new and (only is None or b["id"] in only)}
        store.event("error", f"The re-test stopped: {type(error).__name__}: {str(error)[:200]}")
    finally:
        next_job(here, only is not None)


def say_what_was_down(here: Shared, version: str, not_begun: bool = False) -> None:
    """One sentence for all answers that got no repair because the model or the lab could not be reached. not_begun: also count those that nobody has tried since."""
    held = here.store.rows(f"select r.answer, r.reason from repairs r join answers a on a.id=r.answer where a.status='broken' and r.after_release=? and {HELD_UP}", version)
    if held:
        named = {b["id"] for b in here.unfinished() if b["tested_on"] == version} if not_begun else {r["answer"] for r in held}
        one, why = len(named) == 1, " ".join(sorted({r["reason"] for r in held}))
        by_itself = tries_left(here) and named <= held_up(here)  # else one of them waits for a person, and nobody would know
        here.store.event("error", f"{len(named)} {'answer has' if one else 'answers have'} no repair yet. {why}" + ("" if by_itself else f" Press Carry on to take {'it' if one else 'them'} up again."))


def ask_for_more(here: Shared, version: str) -> None:
    """The agent has worked on as many answers as it may. Said once for each time that it stops."""
    if limits.first_time(here.store, version):
        done, left = limits.repairs(here.store, version), left_to_repair(here, version)
        here.store.event("asks", f"The agent has worked on {how_many(done, 'different answer')} for {version}, and {left} more {'waits' if left == 1 else 'wait'}. That is as many as it may without asking. Press Carry on to let it go on.")


def left_to_repair(here: Shared, version: str) -> int:
    """How many different answers have no repair on this version yet."""
    return sum(same[0]["tested_on"] == version for same in here.broken_together())


def asks_first(here: Shared) -> dict[str, int] | None:
    """What the desk asks a person if the agent has worked on as many answers as it may: how many are done, how many are left, and how many a yes begins."""
    version = here.store.get("release")
    if at_work(here) or here.store.get("retesting") or not limits.reached(here.store, version) or not (left := left_to_repair(here, version)):
        return None
    return {"done": limits.repairs(here.store, version), "left": left, "next": min(limits.most(), left)}


def found_by_lookup(names: list, known: dict) -> bool:
    """Is every name that went away known under a new one? Then no agent is needed, unless the code still fails with the new names."""
    return bool(names) and all(known.get(tuple(p)) for p in names)


def without_the_agent(proof: dict) -> bool:
    """Was this over before the agent was asked, because the page says the same in other words, or because the answer is not in English?
    An agent that stopped halfway names no tokens either, and nor does a provider that does not count them. Both took their time and cost money."""
    return proof.get("tokens") == 0 and not proof.get("seconds") and proof.get("why") != "stopped"


def in_turn(broken: list[dict], gone: dict[str, list], known: dict) -> list[dict]:
    """Visitors who are here now come first, then repairs that need no AI, which take a moment each. An answer that only a call broke has no name to look up, so it needs the agent."""
    return sorted(broken, key=lambda b: (b["source"] != "live", not found_by_lookup(gone[b["id"]], known)))


def carry_on(here: Shared, held: set[str] | None = None) -> None:
    """Pick up what was cut short: a re-test, the repairs after it, or a person's report. held: only this, see held_up()."""
    store, work = here.store, here.work
    version, left = store.get("release"), [b for b in here.unfinished() if held is None or b["id"] in held]
    if (cut := store.get("retesting")) == version:  # stopped between the last two writes of a re-test
        store.put("retesting", cut := "")
    if cut:
        if held is not None and "retesting" not in held:
            return  # a fault of ours stopped it, and nothing else can begin before it is done
        work["running"] = f"Re-testing on {cut}"
        here.background(run_release(here, version, cut))
    elif any(b["tested_on"] == version for b in left):
        if not limits.reached(store, version):  # else only what needs no agent is done, and that may be nothing
            store.event("resumed", f"Some repairs for {version} were not finished. Carrying on.")
        work["running"] = "Carrying on with the repairs"
        here.background(run_release(here, store.get("release_before") or here.before_this(version), version, retested=True, only=held))
    if not cut:
        take_up(here, held)


# After an outage


def go_on(here: Shared, held: set[str] | None = None, more: bool = False) -> bool:
    """Take up what stopped. The button on the desk does that, and so does the program by itself after an outage. held: only this, see held_up(). more: a person says that the agent may work on more answers than it may alone.
    Returns whether anything has begun."""
    asked, left = ask_again(here, held is not None), something_is_left(here)
    if left and more and asks_first(here):
        limits.allow_more(here.store, here.store.get("release"))
    if not (left := left and not only_a_yes_is_missing(here)) and not asked:
        return False  # nothing begins, so nothing ends that would plan another try. The one that is planned stands
    here.next_try = None
    if held is None:
        here.tries_are_over = False  # if it fails once more, the log says again who has to press
    if not left:
        return True
    here.unreadable -= here.unreadable.copy() if held is None else held
    here.down -= here.down.copy() if held is None else held
    carry_on(here, held)
    read_new_ones(here, held is not None)
    return True


def only_a_yes_is_missing(here: Shared) -> bool:
    """Is nothing left but answers that the agent may not begin with before a person has said yes?"""
    version = here.store.get("release")
    return limits.reached(here.store, version) and not (here.unreadable or here.store.get("retesting") or notes_left(here)) and all(b["tested_on"] == version for b in here.unfinished())


def held_up(here: Shared) -> set[str]:
    """What stands still only because the model or the lab could not be reached. Never what waits for a person: a refusal, a card without a correction, a declined one, answers over the limit, or what a fault of ours stopped."""
    unread, notes = here.unreadable & here.down, {f"again {found['id']}" for found, _ in notes_left(here)} & here.down
    if here.store.get("retesting"):  # nothing else can begin before that is done
        return {"retesting"} & here.down
    version = here.store.get("release")
    over = limits.reached(here.store, version)
    return unread | notes | {b["id"] for b in here.unfinished() if (b["held_up"] or b["id"] in here.down) and not (over and b["tested_on"] == version)}


def at_work(here: Shared) -> bool:
    return bool(here.work["running"] or here.work["again"] or here.reporting)


def tries_left(here: Shared) -> bool:
    """May the program try again by itself on this version?"""
    return not here.recorded and bool(os.getenv("ADAPTION_API_KEY")) and limits.tries(here.store, here.arriving()) < len(limits.WAITS)


def plan_a_try(here: Shared) -> None:
    """Called whenever a piece of work has ended. If an outage stopped something, the next try is set."""
    if here.next_try or at_work(here) or here.recorded or not os.getenv("ADAPTION_API_KEY") or not (held_up(here) or to_ask_again(here, by_itself=True)):
        return
    what = "The AI model" if here.about.pages else "The AI model or the test lab"
    if not tries_left(here):
        if not here.tries_are_over:
            here.tries_are_over = True
            here.store.event("tries", f"{what} could not be reached. The program has tried again by itself {len(limits.WAITS)} times on this version, so it waits for you now. Press Carry on.")
        return
    wait = limits.WAITS[limits.tries(here.store, here.arriving())]
    at = datetime.fromisoformat(now()) + timedelta(seconds=wait)
    here.next_try = {"at": at.isoformat(timespec="seconds")}
    here.store.event("tries", f"{what} could not be reached. Trying again by itself at {at:%H:%M} UTC.")
    here.background(try_again(here, here.next_try, wait))


async def try_again(here: Shared, planned: dict[str, str], wait: float) -> None:
    """The one try that was set. It begins no second round beside another one, and waits for a look at the pages too, which may bring a new version."""
    await asyncio.sleep(wait)
    while here.next_try is planned and (at_work(here) or here.work["looking"] or here.loading):
        await asyncio.sleep(0.2)
    if here.next_try is not planned:  # somebody has pressed Carry on, or a newer version came
        return
    here.next_try, held = None, held_up(here)
    if held or to_ask_again(here, by_itself=True):  # else somebody has settled it meanwhile
        limits.tried(here.store, here.arriving())  # before anything begins, so a crash in the middle counts too
        go_on(here, held)


NO_KEY = "No model key is set. No question can be answered, no past answer read and nothing repaired by the agent until ADAPTION_API_KEY is in .env."
OUTAGE = ("no model", "unchecked", "lab")  # why a question is open: one of the models or the lab gave no reply
TRY_AGAIN = (*OUTAGE, "error")  # questions that are open only because something of ours was down


def to_ask_again(here: Shared, by_itself: bool = False) -> list[dict]:
    """Questions that a restart cut short, and those that were left open because something of ours was down. by_itself: only those that an outage left open."""
    why = OUTAGE if by_itself else TRY_AGAIN
    left = here.store.rows(f"select * from questions where kind='question' and (state='working' and ? or state='open' and why in ({', '.join('?' * len(why))}))", not by_itself, *why)
    return [q for q in (*left, *(() if by_itself else looked_at_since(here))) if q["id"] not in here.jobs]


def looked_at_since(here: Shared) -> list[dict]:
    """Questions that waited because a figure on the page had jumped, once a person has said that the page is right, or once the pages in use say something else there."""
    if not (held := here.store.rows("select * from questions where kind='question' and state='open' and why='jumped'")):
        return []
    now_there = here.lab(here.store.get("release"))
    return [q for q in held if is_right(here.store, line := json.loads(q["jump"])["line"]) or now_there.missing([line])]


def ask_again(here: Shared, by_itself: bool = False) -> int:
    begun = 0
    for q in to_ask_again(here, by_itself):
        with here.store.lock, here.store.db as db:
            free = db.execute("update questions set state='working' where id=? and state in ('working', 'open')", (q["id"],)).rowcount  # a person may have answered it just now, and their answer has the same number
        if free:
            start_question(here, q["id"], q["person"], q["question"])
            begun += 1
    return begun


def take_up(here: Shared, held: set[str] | None = None) -> None:
    """What people had asked for when the program was stopped: repairs that were sent back, and reports. held: only this, see held_up()."""
    store, version, left = here.store, here.store.get("release"), [b for b in here.unfinished() if held is None or b["id"] in held]
    for found, note in notes_left(here):
        if held is None or f"again {found['id']}" in held:
            start_again(here, found, note)
    in_use = {"version": version} if here.about.pages else {}
    reports = {note["key"].split(" ", 1)[1]: Report(**json.loads(note["value"]) | in_use) for note in store.rows("select key, value from settings where key like 'report %' and value!=''")}
    for b in left:
        if b["source"] == "live" and b["tested_on"] != version:
            start_report(here, b, reports.get(b["id"]) or Report(**{"note": "(sent before a restart)", "version": b["tested_on"]} | in_use))
    for key, body in reports.items() if held is None else ():
        if key in {b["id"] for b in left} or body.version not in here.releases or store.one("select 1 from repairs where answer=? and after_release=?", key, body.version):
            store.put(f"report {key}", "")  # its test was over, and what came of it is on the desk
        elif row := store.one("select * from answers where id=?", key):
            start_report(here, row, body)


def something_is_left(here: Shared) -> bool:
    """Is there a repair, a note or an unread answer that Carry on would take up? Not while something is worked on, because that may be the very same."""
    busy = here.work["running"] or here.work["again"] or here.reporting
    return not busy and bool(here.unfinished() or here.unreadable or here.store.get("retesting") or notes_left(here))


def notes_left(here: Shared) -> list[tuple[dict, str]]:
    """Repairs that a person sent back and the agent has not finished, each with what they wrote."""
    left = here.store.rows("select key, value from settings where key like 'again %' and value!=''")
    return [(found, note["value"]) for note in left if (found := here.waiting_repair(int(note["key"].split()[1])))]


def start_report(here: Shared, row: dict, body: Report) -> None:
    here.reporting.add(row["id"])
    here.work["steps"][row["id"]] = []
    here.background(run_report(here, row, body))


async def run_report(here: Shared, row: dict, body: Report) -> None:
    URGENT.set(True)
    try:
        async with here.visiting:
            before, after = here.lab(row["release"]), here.lab(body.version)
            await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
            await reported(here.store, row, body.note, Release(before, after, here.releases[body.version], today()), here.work["steps"].setdefault(row["id"], []).append)
            here.mind_who_stays(row["id"])
        say_what_was_down(here, body.version)
    except HeldUp as why:
        here.store.event("error", f"A report could not be looked into. {why}", row["id"])
    except LabDown:  # the report stays, see take_up()
        here.store.event("error", "A report could not be looked into, because the test lab could not be reached. It is taken up at the next start, or when a newer version comes.", row["id"])
        return
    except Exception as error:
        here.store.event("error", f"A report could not be handled: {type(error).__name__}: {str(error)[:200]}", row["id"])
    finally:
        here.work["steps"].pop(row["id"], None)
        here.reporting.discard(row["id"])
    here.store.put(f"report {row['id']}", "")  # not reached if the program is being stopped, or the lab was down. The next start then takes the report up again


def start_again(here: Shared, found: dict, note: str) -> None:
    """The agent works once more on a repair that a person sent back."""
    here.work["again"].append(found["answer"])
    here.work["steps"][found["answer"]] = []
    here.background(run_again(here, found, note))


async def run_again(here: Shared, found: dict, note: str) -> None:
    URGENT.set(True)
    try:
        async with here.visiting:
            row = here.store.one("select * from answers where id=?", found["answer"])
            detail = here.last_detail(found["answer"], found["after_release"])
            before, after = here.lab(found["before_release"]), here.lab(found["after_release"])
            await asyncio.gather(asyncio.to_thread(before.ready), asyncio.to_thread(after.ready))
            when = Release(before, after, here.releases[found["after_release"]], here.calendar(found["source"], found["after_release"], arriving=False))
            others = [r["answer"] for r in here.store.twins(found["id"]) if r["id"] != found["id"]]
            tried = await mend(here.store, row, detail, when, watch=here.work["steps"][found["answer"]].append, note=note)
            if found_none(tried):
                still_no_answer(here.store, [row, *({"id": i} for i in others)], found["after_release"])
            made = here.one_repair(found["id"])
            if nothing_better(found, made):
                first_again(here.store, found, made)
            elif others and made["approval"] == "waiting":  # they got the same answer, so they get the new repair as well
                await asyncio.to_thread(pass_on, here.store, made, [here.store.one("select * from answers where id=?", i) for i in others], when)
            here.mind_who_stays(found["answer"])
            here.store.put(f"again {found['id']}", "")
    except HeldUp as why:  # the note stays as well, so nobody has to write it again
        here.down.add(f"again {found['id']}")
        here.store.event("error", f"The second try has to wait. {why} " + ("Your note is kept for it." if tries_left(here) else "Press Carry on to try again with your note."), found["answer"])
    except Exception as error:
        if isinstance(error, LabDown):
            here.down.add(f"again {found['id']}")
        here.store.event("error", f"The second try stopped: {type(error).__name__}: {str(error)[:200]}", found["answer"])
    finally:
        here.work["steps"].pop(found["answer"], None)  # before the next line, because whoever sees that the work is over may write their own answer at once
        here.work["again"].remove(found["answer"])


def nothing_better(first: dict, tried: dict) -> bool:
    """A note asks for another wording. If the second try ends without one, the first, which had passed every check, is still good."""
    return first["status"] in READY and tried["status"] not in READY and tried["approval"] == "waiting"


def first_again(store: Store, first: dict, tried: dict) -> None:
    """The first correction as it was. What was tried after it stays with it, so the desk can show that."""
    kept = first | {"proof": json.dumps(json.loads(first["proof"]) | {"tried": {"reason": tried["reason"], "steps": json.loads(tried["steps"]), "trace": json.loads(tried["proof"]).get("trace", "")}})}
    names = ("method", "status", "code", "message", "reason", "proof", "steps", "action", "action_reason", "at", "alike")
    store.write(f"update repairs set {', '.join(f'{name}=?' for name in names)} where id=? and approval='waiting'", *(kept[name] for name in names), first["id"])
    store.event("kept", "The new try found nothing that passed the checks, so the first correction stands again.", first["answer"])


async def look_now(here: Shared, accept: tuple[str, ...] = ()) -> dict:
    """Read the live pages. If they say something else now, that is a new version, and it is not loaded yet."""
    store, work, releases, folder = here.store, here.work, here.releases, here.about.pages
    if work["looking"]:
        raise NoPage("The pages are being read already.")
    if work["running"]:
        raise NoPage("Answers are being tested or repaired. Look again when that is done.")
    work["looking"] = True
    try:
        unused = list(releases)[-1] not in (store.get("release"), store.get("retesting"))
        seen = await asyncio.to_thread(look, folder, today(), again=unused, accept=accept)
        here.unreadable_pages = len(seen.failed)
    except NoPage:
        here.unreadable_pages = max(1, here.unreadable_pages)  # none could be read, or the ones that could make no new version
        raise
    finally:
        work["looking"] = False
    now_there = service(folder)["releases"]
    releases.clear()  # in the order of their days. A version made anew today may be gone again
    releases.update(now_there)
    gone_versions(here)
    here.said_again.cache_clear()  # a version that nobody uses yet may have been made anew under its old name
    here.where_to_read.cache_clear()
    if seen.version:
        store.put("found", seen.version)  # from now on no correction goes out that these pages contradict
    for note in seen.notes:
        store.event("looked", note)
    for problem in seen.problems:
        store.event("error", problem)
    return vars(seen)


def gone_versions(here: Shared) -> None:
    """A version made today can be made anew, or turn out to be no change. Answers that were given on it belong to the newest one there is."""
    for row in here.store.rows("select distinct release from answers"):
        if row["release"] not in here.releases:
            here.store.write("update answers set release=? where release=?", list(here.releases)[-1], row["release"])


def name_a_missing_key(here: Shared) -> None:
    """Said at every start, because the desk looks healthy otherwise and nothing is ever repaired."""
    if not here.recorded and not os.getenv("ADAPTION_API_KEY"):
        here.store.event("error", NO_KEY)


async def look_for_a_release(here: Shared) -> None:
    """Ask the package index whether the library has a newer release. It counts only once the lab holds it, because a release that cannot be installed would hold up every correction."""
    try:
        if not (found := await asyncio.to_thread(newer, here.about.package, here.releases)):
            here.store.event("looked", f"The package index holds no newer release of {here.about.name}.")
            return
        version, day = found
        await asyncio.to_thread(here.lab(version).ready)
    except NoIndex as why:
        here.store.event("looked", str(why))
    except (LabError, LabDown, OSError) as why:  # OSError: the connection broke while the lab was built
        here.store.event("error", f"{here.about.name} {version} is out, and the lab cannot run it yet: {str(why)[:200]}")
    else:
        keep(here.store, version, day)
        here.releases[version] = day
        here.store.event("looked", f"The package index holds a new release: {here.about.name} {version}.")


async def look_and_load(here: Shared) -> None:
    """On its own: look, and if something changed, re-test and repair. Approving stays with a person."""
    here.loading = True
    try:
        await (look_now if here.about.pages else look_for_a_release)(here)
    except NoPage as why:  # a version that had to wait the last time can still be loaded
        here.store.event("looked", f"The live pages were not read. {why}")
    finally:
        here.loading = False
    if here.store.get("release") != (newest := list(here.releases)[-1]):
        try:
            new_release(here, newest)
        except HTTPException as why:
            here.store.event("looked", f"The re-test on {here.in_name(newest)} has to wait. {why.detail}")


async def keep_looking(here: Shared, every_hours: float) -> None:
    """A look in the middle of the work would have to be put off until the next one, so it waits until the work in hand is done."""
    busy = lambda: bool(here.work["running"] or here.work["again"] or here.reporting or here.work["looking"])  # noqa: E731
    await watch.keep_looking(lambda: look_and_load(here), busy, here.store.event, every_hours)
