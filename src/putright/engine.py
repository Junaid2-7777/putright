"""The loop: a release arrives, every stored answer is re-tested, broken ones are repaired, and each gets a decision."""
from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import date

from pydantic_ai.exceptions import ModelConnectionError

from . import by_person, evals, levels, twins, who
from .by_person import plain
from .calls import Compared, calls, compare, verdicts
from .decide import NOTHING, QUIET, TELL, USUAL, Days, Decision, decide, turned
from .fact_gate import too_early
from .facts import correct, failure, in_words
from .forget import was_forgotten
from .lab import Lab, LabDown, LabError
from .lessons import alike_questions, closest, for_the_agent
from .message import around, moved, rewritten, withdrawn
from .moves import Move, find_move, look_ahead
from .outbox import now_says, without_salutation
from .owed import DONE, is_owed, part_of, still_owed, taken_back
from .pages import Pages
from .proof import Rejected, level_says, prove
from .repair import STOPPED, Case, Outcome, Repaired, fresh_start, repair, worded
from .review import review, set_exam
from .rewrite import apply
from .runs import before_the_repair
from .settings import NoKey
from .snippets import answer_imports, blocks_to_use, choices, imports, one_is_enough, to_look_up
from .store import DOWN, HELD_UP, PROGRAM, Store, how_many, now
from .tie import FINE as STANDS
from .tie import WRONG, NoReply, reading
from .tie import around as lines_near
from .tracing import current, span

BROKEN, FINE, UNKNOWN = "broken", "fine", "unknown"
ALREADY = "already broken"
CALLED_WRONG = "You said that this answer is wrong."  # on the card of an answer that no line settles, once a person has read it. The desk goes by these words
# What a "fine" rests on, for an answer that was not run.
CALLS_FIT, SOME_READ, NOT_READ = "imports exist and calls fit", "imports exist, some calls not checked", "imports exist, calls not checked"
READY = ("repaired", "taken back")  # these wait for a person's decision. Taken back: it broke, no repair passed the test, and the message says just that
STILL = "still broken"  # an earlier release broke it, and it has no repair yet
BEGINS: ContextVar[Callable[[], None]] = ContextVar("begins", default=lambda: None)  # called just before the agent is asked for a repair, so never for one by lookup. If it raises an error, nothing is asked or written down


# The longest that the models may take to read or to repair one answer, in seconds, with the waits for the provider's limit. From pages either takes about a minute.
# Code is written, run and examined several times over, and once that took an hour. A provider that takes a request and then says nothing would hold the desk for hours
FROM_PAGES, WITH_CODE = 600.0, 5400.0


class TooLong(NoReply):
    """The model did not come to an end in time, so there is no use in asking it about the next answer now."""


class HeldUp(Exception):
    """The model or the lab was down, so there is nothing new to write. What was known before stays as it was."""


async def in_time(work: Awaitable, seconds: float):
    """What the work gives, or None if the models did not get it done in this time."""
    try:
        async with asyncio.timeout(seconds) as clock:
            return await work
    except TimeoutError:
        if not clock.expired():
            raise
        return None


def silent(seconds: float) -> dict:
    """What a repair says of itself if its time was over. Like any other that the model was down for, it waits for Carry on."""
    return {"reason": f"The AI model could not be reached: one answer took longer than {seconds / 60:.0f} minutes.", "proof": {"why": DOWN[0], "too_long": True}}


@dataclass
class Release:
    before: Lab | Pages
    after: Lab | Pages
    published: str  # the day the new release came out
    today: date  # "today" for the contact rules; a replay uses the release date


def check_answer(answer: dict, lab: Lab | Pages, known: dict | None = None) -> tuple[str, dict]:
    """Repeat the answer's own check on a release. known holds import verdicts already looked up in one batch."""
    check = json.loads(answer["check_data"])
    if answer["check_kind"] == "pages":
        if check.get("standing", STANDS) != STANDS:  # it never stood on the page, so a new version of the page did not break it
            return check["standing"], {"gone": [], "lines": check["lines"], "error": check["why"]}
        gone = lab.missing(check["lines"])
        return (BROKEN if gone else FINE), {"gone": [], "lines": gone}
    if answer["check_kind"] == "imports":
        pairs, either = [tuple(p) for p in check["imports"]], choices(blocks_to_use(answer["body"]), lab.roots)
        found = one_is_enough(either, known if known is not None else lab.probe(sorted({*pairs, *to_look_up(either)})))
        gone = [p for p in pairs if found[p] == "missing"]
        if gone:
            return BROKEN, {"gone": gone}
        if any(found[p] == "unknown" for p in pairs):
            return UNKNOWN, {"gone": []}
        verdict, detail = with_calls({"gone": []}, answer, hold_calls([answer], lab, lab)[answer["id"]], lab.version)
        return (BROKEN if verdict == ALREADY else verdict), detail  # one release alone cannot say since when
    try:
        prove(check["code"], check["setup"], check["check"], lab.plus(*check["added"]) if check.get("added") else lab, [], fresh=False)
        return FINE, {"gone": [], "level": "ran"}
    except LabError as error:  # a package it was proven with does not go with this release, which says nothing about the code
        return UNKNOWN, {"error": str(error)[-600:], "gone": []}
    except Rejected as why:
        if why.unchecked:
            return UNKNOWN, {"error": str(why)[-600:], "gone": []}
        pairs = imports(check["code"], lab.roots)
        gone = [p for p, v in one_is_enough(choices([check["code"]], lab.roots), lab.probe(pairs)).items() if v == "missing"]
        return BROKEN, {"gone": gone, "error": str(why)[-900:]}


def _compared(pairs: list[tuple[str, str]], old: dict, new: dict) -> tuple[str, dict]:
    """A release is blamed only for a name that worked before it and is missing now. Anything that could not be tried before stays unknown."""
    detail = {"gone": [p for p in pairs if new[p] == "missing"]}
    if any(old[p] == "missing" for p in pairs):
        return (ALREADY if detail["gone"] else FINE), detail
    if any(old[p] == "ok" and new[p] == "missing" for p in pairs):
        return BROKEN, detail
    return (UNKNOWN if any(v == "unknown" for p in pairs for v in (old[p], new[p])) else FINE), detail


def _compare_imports(answers: list[dict], before: Lab, after: Lab) -> dict[str, tuple[str, dict]]:
    """What the imports of many answers say about two releases, looked up in one container for each. An import with a fallback that works is not missed."""
    pairs = {a["id"]: [tuple(p) for p in json.loads(a["check_data"])["imports"]] for a in answers}
    either = {a["id"]: choices(blocks_to_use(a["body"]), after.roots) for a in answers}
    every = sorted({p for mine in pairs.values() for p in mine} | {p for mine in either.values() for p in to_look_up(mine)})
    old = before.probe(every)
    new = old if before.version == after.version else after.probe(every)  # on one and the same release, a name that is missing was missing before
    return {i: _compared(mine, one_is_enough(either[i], old), one_is_enough(either[i], new)) for i, mine in pairs.items()}


def hold_calls(answers: list[dict], before: Lab, after: Lab) -> dict[str, Compared]:
    """Hold the calls of many answers against the new release, in a few containers for all of them. The release before is asked only about answers with a call the new one refuses."""
    if not answers:  # so it is with a desk about pages, which has no calls to read
        return {}
    code = {a["id"]: _whole_code(a, json.loads(a["check_data"]))[0] for a in answers}
    now = {i: calls(c, after.roots) for i, c in code.items()}
    said = iter(verdicts([c for found in now.values() for c in found], after))
    refused = [i for i, found in now.items() if any([next(said) for _ in found])]
    verdicts([c for i in refused for c in calls(code[i], before.roots)], before)  # asked together here and kept, so that compare() below starts no container
    return {i: compare(c, c, before, after) for i, c in code.items()}


def with_calls(detail: dict, answer: dict, compared: Compared, version: str) -> tuple[str, dict]:
    """The verdict on an answer whose imports all stand: its calls decide. What could not be read is said, and never counted as checked."""
    if compared.fails:
        return (BROKEN if compared.broke else ALREADY), detail | {"calls": compared.fails, "about": list(compared.about), "error": f"The imports still work. {version} refuses: {'; '.join(compared.fails)}"}
    broken_off = _whole_code(answer, json.loads(answer["check_data"]))[1]
    read_all = not compared.unread and not broken_off
    checked = CALLS_FIT if compared.fit and read_all else SOME_READ if compared.fit else NOT_READ
    return FINE, detail | {"level": "imports", "checked": checked, "calls_fit": compared.fit, "calls_not_checked": list(compared.unread)[:12]}


def in_force(releases: dict[str, str], day: str) -> str:
    """The version people used on that day. An answer from before the first one we know is held against the first, and one from the very day of a change
    against the version before it: nobody knows the hour, and "it changed" is said more easily than "it was wrong"."""
    return next((v for v, since in reversed(releases.items()) if since < day), next(iter(releases)))


def reached(releases: dict[str, str], current: str) -> set[str]:
    return set(list(releases)[: list(releases).index(current) + 1])


def unread(store: Store, releases: dict[str, str], current: str) -> list[dict]:
    """Past answers nobody has tested yet. One given after the version on this desk waits until the desk gets there."""
    return [a for a in store.rows("select * from answers where status='unchecked' order by answered desc") if a["release"] in reached(releases, current)]


def something_new(answer: dict, release: Release) -> bool:
    """Do the new pages have a line close to this answer that the old ones did not have? Then what was open may be settled now, by either side."""
    old, every = {s.text for s in release.before.statements()}, release.after.statements()
    return any(s.text not in old for s in every) and any(every[i].text not in old for i in lines_near(answer["question"], answer["body"], release.after))


def _untouched(repair: dict, release: Release) -> bool:
    """Does a repair from pages hold on this version just as it is? Its lines are still there, whatever was gone is still gone, and nothing new stands near the question."""
    proof, stood, before, after = json.loads(repair["proof"]), json.loads(repair["check_data"])["lines"], release.before, release.after
    return not after.missing([*proof.get("lines", []), *proof.get("watched", [])]) and after.missing(stood) == before.missing(stood) and not something_new(repair, release)


ABOUT = "select r.id, r.answer, r.proof, a.question, a.body, a.check_data from repairs r join answers a on a.id=r.answer where a.check_kind='pages' and"
LAST_WORD = "r.approval='declined' and r.id=(select max(id) from repairs last where last.answer=r.answer)"  # a person turned it down, and nothing has happened to the answer since


def undecided(store: Store, release: Release) -> dict[int, str]:
    """Corrections that wait for a decision and that this version does not touch. They wait on, now for this version, and one that was declined can still be undone there.
    Any other one is overtaken. Returns the number of the repair, and its answer."""
    rows = store.rows(f"{ABOUT} (r.approval='waiting' and r.status in ('repaired', 'taken back') or {LAST_WORD} and r.method!='none') and r.after_release=?", release.before.version)
    return {r["id"]: r["answer"] for r in rows if _untouched(r, release)}


def _declined(store: Store) -> set[str]:
    """Answers whose last repair a person turned down. They are not repaired again by themselves."""
    return {r["answer"] for r in store.rows("select answer, approval, max(id) from repairs group by answer") if r["approval"] == "declined"}


def _open_again(store: Store, release: Release) -> set[str]:
    """Broken answers whose repair was declined, and about which the pages say something new now. The person decided about other words than these, so the answer gets a new repair and a new decision."""
    return {r["answer"] for r in store.rows(f"{ABOUT} a.status in ('{BROKEN}', '{ALREADY}') and {LAST_WORD}") if not _untouched(r, release)}


def _record(store: Store, answer: dict, version: str, verdict: str, detail: dict) -> None:
    store.write("insert into results(answer,release,verdict,detail,at) values(?,?,?,?,?)", answer["id"], version, verdict, json.dumps(detail), now())


def retest(store: Store, release: Release, watch: Callable[[dict, str], None] | None = None) -> dict[str, int]:
    """Run every stored check on the new release. Answers this release broke are kept apart from ones that were wrong before it.
    One that broke earlier and never got a repair stays in line for one: a new release is a new chance."""
    answers = store.rows("select * from answers where status!='unchecked' order by answered, id")  # the others are read after this
    again, settled = _open_again(store, release), set(undecided(store, release).values())
    declined = _declined(store) - again
    by_imports = _compare_imports([a for a in answers if a["check_kind"] == "imports"], release.before, release.after)
    held = hold_calls([a for a in answers if a["id"] in by_imports and by_imports[a["id"]][0] == FINE], release.before, release.after)
    owed = {r["answer"] for same in still_owed(store) for r in same if r["last"]} - settled  # also if a person turned an earlier proposal down: only new lines near the question make the agent look
    counts, not_read = {}, 0  # not_read: fine by their imports, with calls that nobody could compare
    for answer in answers:
        waits = answer["status"] == BROKEN and answer["id"] not in declined or answer["id"] in again
        check = json.loads(answer["check_data"])
        if waits and check.get("standing") == WRONG and answer["id"] not in settled:  # the new page may agree with it, so it is read again there, and its lines are then from a later page than the answer
            store.write("update answers set status='unchecked', release=?, check_data=? where id=?", release.after.version, json.dumps(check | {"before_the_pages": True}), answer["id"])
            continue
        if answer["check_kind"] == "pages" and (answer["status"] in (UNKNOWN, FINE) or answer["status"] != BROKEN and check.get("by_person")) and (check.get("standing") == UNKNOWN or check.get("unchecked") or check.get("by_hand")) and not release.after.missing(check["lines"]) and something_new(answer, release):
            check |= {"before_the_pages": True}  # its own page did not settle it, so nobody can say that it was wrong then
            check.pop("by_hand", None)
            store.write("update answers set status='unchecked', release=?, check_data=? where id=?", release.after.version, json.dumps(check), answer["id"])
            continue
        if answer["check_kind"] == "imports":
            verdict, detail = by_imports[answer["id"]]
            if answer["id"] in held:
                verdict, detail = with_calls(detail, answer, held[answer["id"]], release.after.version)
        else:
            try:
                verdict, detail = check_answer(answer, release.after)
                if verdict == BROKEN and check_answer(answer, release.before)[0] == BROKEN:
                    verdict = ALREADY
            except LabDown:
                raise
            except Exception as error:  # one answer nobody can test must not keep a release from everybody
                verdict, detail = UNKNOWN, {"error": f"It could not be tested: {type(error).__name__}: {str(error)[:300]}", "gone": []}
                store.event("error", f"One answer could not be tested on {release.after.version}: {type(error).__name__}", answer["id"])
        if verdict == ALREADY and (waits or answer["id"] in settled) or verdict in (UNKNOWN, FINE) and check.get("doubted") and answer["id"] not in declined:  # a person said that it is wrong, and the pages do not say otherwise
            verdict = STILL
        if verdict == FINE and answer["id"] in owed and answer["check_kind"] == "pages" and something_new(answer, release):  # we had no better answer for them, and the new pages may hold one
            verdict, detail = STILL, detail | {"owed": True}
        _record(store, answer, release.after.version, verdict, detail)
        if verdict != FINE or answer["status"] in (BROKEN, ALREADY, UNKNOWN):
            store.write("update answers set status=? where id=?", BROKEN if verdict == STILL else verdict, answer["id"])
        counts[verdict] = counts.get(verdict, 0) + 1
        not_read += verdict == FINE and detail.get("checked") in (SOME_READ, NOT_READ)
        if watch:
            watch(answer, verdict)
    store.event("retested", f"Re-tested {how_many(sum(counts.values()), 'answer')} on {release.after.version}: " + ", ".join(f"{n} {v}" for v, n in counts.items()) + _not_all_read(not_read))
    return counts


NO_BETTER = "The new pages hold no better answer either."  # for people who are owed one, see owed.py. Nothing is written down for this reason, and no card says so


def found_none(row: dict | None) -> bool:
    return bool(row) and row["action_reason"] == NO_BETTER


def still_taken_back(store: Store, answer: str, version: str) -> None:
    """The agent had looked for a better answer for somebody who is owed one, and nothing came of it. So the answer is as it was before: taken back, and the letter that says so still holds."""
    if store.one("select 1 from results where answer=? and release=? and json_extract(detail, '$.owed')", answer, version):
        store.write("update answers set status='corrected' where id=? and status=?", answer, BROKEN)
        store.write("update results set verdict=? where answer=? and release=? and verdict=?", FINE, answer, version, STILL)


def still_no_answer(store: Store, same: list[dict], version: str) -> None:
    """The agent found no better answer on the new pages. It stays open on the desk as it was. A proposal that a person had sent back is closed: they said that it is wrong, and nothing took its place."""
    closed = 0
    for answer in same:
        still_taken_back(store, answer["id"], version)
        store.write(f"delete from repairs as r where r.answer=? and r.after_release=? and {HELD_UP}", answer["id"], version)  # it said that the model could not be reached, and that is over
        with store.lock, store.db as db:
            closed += db.execute("update repairs set approval='declined', decided_by=? where answer=? and after_release=? and approval='waiting' and status='repaired'", (PROGRAM, answer["id"], version)).rowcount
    found = f"The agent looked on the pages of {version} for a better answer than the one that was taken back, and found none."
    store.event("owed", found + (" The proposal that you sent back is closed." if closed else ""), same[0]["id"])


def _not_all_read(unread: int) -> str:
    return f". Of the fine ones, {unread} {'has' if unread == 1 else 'have'} calls that could not be checked, so {'its' if unread == 1 else 'their'} imports speak for them" if unread else ""


def first_check(store: Store, lab: Callable[[str], Lab], releases: dict[str, str], current: str) -> dict[str, int]:
    """Test past answers with code: on the release in use when they were given, and on the one in use now."""
    answers = [a for a in unread(store, releases, current) if a["check_kind"] == "imports"]
    counts, not_read = {}, 0
    for version in {a["release"] for a in answers}:
        mine = [a for a in answers if a["release"] == version]
        found = _compare_imports(mine, lab(version).ready(), lab(current).ready())
        held = hold_calls([a for a in mine if found[a["id"]][0] == FINE], lab(version), lab(current))
        for answer in mine:
            verdict, detail = found[answer["id"]]
            if answer["id"] in held:
                verdict, detail = with_calls(detail, answer, held[answer["id"]], current)
            not_read += verdict == FINE and detail.get("checked") in (SOME_READ, NOT_READ)
            _record(store, answer, current, verdict, detail)
            store.write("update answers set status=? where id=?", verdict, answer["id"])
            counts[verdict] = counts.get(verdict, 0) + 1
    if answers:
        store.event("checked", f"First check on {current}: " + ", ".join(f"{n} {v}" for v, n in counts.items()) + _not_all_read(not_read))
    return counts


def hand_over(store: Store, rows: list[dict], releases: dict[str, str], roots: tuple[str, ...] = (), changed: Callable[[str], None] = lambda answer: None, reopens: bool = True) -> dict[str, int]:
    """Take past answers from a file, or from a bot that reports each answer it gives. The same answer sent twice is kept once, but a conversation may have been closed or opened again since.
    roots are the import paths of a library. Without them the answers are about pages. changed: called with an answer whose conversation did that, once it is written down.
    reopens=False: the rows are older news than what the ledger holds, so a conversation that is closed stays closed.
    ticket, if a row has one, is the number of the conversation where the answer stands. It comes back with the letter."""
    counts, oldest = {"taken": 0, "known": 0, "without_code": 0, "updated": 0}, next(iter(releases.values()))
    if (salt := store.get("salt", None)) is None:  # without it, anyone who may look at the desk could try names until the number of an answer comes out. An older ledger keeps the numbers it has
        store.put("salt", salt := "" if store.one("select 1 from answers where source='file'") else secrets.token_hex(16))
    for row in rows:
        if was_forgotten(store, row["person"], row["date"]):
            counts["forgotten"] = counts.get("forgotten", 0) + 1
            continue
        key = "past-" + hashlib.sha256("\0".join([*(row[k] for k in ("person", "date", "question", "answer")), *([salt] if salt else [])]).encode()).hexdigest()[:12]
        found = answer_imports(row["answer"], roots) if roots else []
        if kept := store.one("select thread_open, open_known, ticket from answers where id=?", key):
            counts["known"] += 1
            if row.get("ticket") and not kept["ticket"]:  # a ledger from before this was kept, or a bot that did not say it
                store.write("update answers set ticket=? where id=?", row["ticket"], key)
            closed = kept["open_known"] and not kept["thread_open"]
            if row.get("open") is not None and (int(row["open"]), 1) != (kept["thread_open"], kept["open_known"]) and not (closed and not reopens):  # who says nothing about it now takes nothing back
                store.write("update answers set thread_open=?, open_known=1 where id=?", int(row["open"]), key)
                counts["updated"] += 1
                changed(key)
        elif roots and not found:
            counts["without_code"] += 1  # nothing in it that a release could break
        else:
            check = {"imports": found} if roots else {"lines": [], "standing": "unchecked", "why": "", "before_the_pages": row["date"] < oldest}
            store.add_answer(id=key, source="file", person=row["person"], question=row["question"], body=row["answer"], answered=row["date"], release=in_force(releases, row["date"]),
                             thread_open=row.get("open"), status="unchecked", check_kind="imports" if roots else "pages", check=check, ticket=row.get("ticket") or "")  # fmt: skip
            counts["taken"] += 1
    return counts


async def first_reading(store: Store, lab: Callable[[str], Pages], releases: dict[str, str], current: str, watch: Callable[[dict, str], None] | None = None) -> tuple[dict[str, int], dict[str, bool]]:
    """Find the lines each past answer stands on, in the pages of the day it was given, and see whether today's pages still hold them. The same answer to many people is read once.
    An answer that contradicted its own page counts as wrong only if today's page contradicts it too, and one that its own page did not settle is held against today's.
    Returns what it found, and the answers it could not read: True if the model gave no reply, False if something else went wrong."""
    counts: dict[str, int] = {}
    turns, declined, gone_silent = asyncio.Semaphore(8), _declined(store), []

    async def one(same: list[dict]) -> None:
        async with turns:
            if gone_silent:
                raise TooLong
            then, now_there = lab(same[0]["release"]), lab(current)
            by_day = await asyncio.to_thread(twins.grouped, same, lambda a: _too_soon(a, then)) if len({a["answered"][:10] for a in same}) > 1 else [same]
            for some in by_day:
                try:
                    found, own_day, read_with = await _read_once(store, some[0], then, now_there)
                except TooLong:
                    gone_silent.append(some[0]["id"])
                    raise
                for answer in some:
                    settle(answer, dict(found), own_day, {"read_with": read_with} if read_with != answer["id"] else {})

    def settle(answer: dict, found: dict, own_day: str, more: dict) -> None:
        verdict, lines, why = found["standing"], found["lines"], found["why"]
        check = {"own_day": own_day} | json.loads(answer["check_data"]) | {"unchecked": []} | found | more  # read again on a later page, it keeps what the page of its own day said of it
        detail = {"gone": [], "lines": lines if verdict == WRONG else [], "error": why}
        if verdict == STANDS and own_day == STANDS and answer["release"] != current:
            _record(store, answer, answer["release"], verdict, detail)
            verdict, detail = check_answer(answer | {"check_data": json.dumps(check)}, lab(current))
        if check.get("doubted") and (verdict == UNKNOWN or check["unchecked"]) and answer["id"] not in declined:
            verdict = STILL  # the operator said that it is wrong, and this page does not say otherwise
        _record(store, answer, current, verdict, detail)  # before the status, so a crash in between only means reading it once more
        store.write("update answers set status=?, check_data=? where id=?", BROKEN if verdict in (WRONG, STILL) else verdict, json.dumps(check), answer["id"])
        counts[verdict] = counts.get(verdict, 0) + 1
        if watch:
            watch(answer, verdict)

    groups = twins.grouped([a for a in unread(store, releases, current) if a["check_kind"] == "pages"], lambda a: (*twins.said(a), a["release"]))
    ended = await asyncio.gather(*(one(same) for same in groups), return_exceptions=True)
    if counts:
        store.event("checked", f"Read {how_many(sum(counts.values()), 'past answer')} against the pages: " + ", ".join(f"{n} {v}" for v, n in counts.items()))
    for problem in {f"{type(e).__name__}: {str(e)[:200]}" for e in ended if isinstance(e, Exception) and not isinstance(e, NoReply)}:
        store.event("error", f"A past answer could not be read. {problem}")
    left = {a["id"] for a in store.rows("select id from answers where status='unchecked'")}
    return counts, {a["id"]: isinstance(e, NoReply) for same, e in zip(groups, ended, strict=True) if e is not None for a in same if a["id"] in left}


def _too_soon(answer: dict, pages: Pages) -> str:
    """What the page of that day says about a later day. It is the only thing in a reading that the day of the answer changes."""
    day = max(date.fromisoformat(answer["answered"][:10]), pages.day)
    return "; ".join(too_early(plain(answer["body"]), list(pages.statements()), day, answer["question"], pages.names))


async def _read(*asked) -> dict:
    if (found := await in_time(reading(*asked), FROM_PAGES)) is None:
        raise TooLong
    return found


async def _read_once(store: Store, answer: dict, then: Pages, now_there: Pages) -> tuple[dict, str, str]:
    """What the pages say of an answer, how it stood on its own day, and which answer was read for it. Kept, because a bot goes on giving the same answer, and because a restart must not ask twice."""
    key = await asyncio.to_thread(lambda: twins.reading(answer, then, now_there, _too_soon(answer, then)))
    if kept := store.one("select answer, found from readings where key=?", key):
        found = json.loads(kept["found"])
        return found["found"], found["own_day"], kept["answer"]
    with span("read a past answer", "AGENT", {"question": answer["question"], "answer": answer["body"], "pages": then.version}, session=answer["id"]) as s:
        body = plain(answer["body"])  # what a person wrote, without the sentence that says so
        found = await _read(answer["question"], body, then, date.fromisoformat(answer["answered"][:10]))
        own_day = found["standing"]
        if own_day != STANDS and then.version != now_there.version:  # today's page may bear it out, contradict it, or say something where the page of that day said nothing
            today = await _read(answer["question"], body, now_there)
            if own_day == WRONG or today["standing"] != UNKNOWN:
                found = today
            if own_day == UNKNOWN and today["standing"] == WRONG:
                found["before_the_pages"] = True  # nobody can say that it was wrong on that day
        s.output(found)
    store.write("insert or replace into readings values(?,?,?)", key, answer["id"], json.dumps({"found": found, "own_day": own_day}))
    return found, own_day, answer["id"]


def look_up_moves(gone: list[tuple[str, str]], release: Release, known: dict | None = None) -> dict[tuple[str, str], Move | None]:
    known = known if known is not None else {}
    if len(new := [p for p in gone if p not in known]) > 1:
        look_ahead(new, release.before, release.after)
    for pair in gone:
        if pair not in known:
            known[pair] = find_move(pair, release.before, release.after, release.published)
    return {p: known[p] for p in gone}


def _whole_code(answer: dict, check: dict) -> tuple[str, int]:
    """(the code of an answer that is complete Python, how many pieces are not)"""
    blocks = [check["code"]] if answer["check_kind"] == "proof" else blocks_to_use(answer["body"])
    return "\n\n".join(b for b in blocks if _parses(b)), sum(not _parses(b) for b in blocks)


def _still_missing(code: str, after: Lab, moves: list[Move], worked: set[tuple[str, str]]) -> list[tuple[str, str]]:
    """The imports of rewritten code that the release does not have. Each new home was tried when it was found, and worked holds what was looked up for this answer, so mostly nothing is left to ask."""
    every = imports(code, after.family or after.root)  # what the letter says exists
    left = [p for p in every if p not in worked | {m.new for m in moves}]
    found = dict.fromkeys(every, "ok") | (after.probe(left) if left else {})
    return [p for p, verdict in one_is_enough(choices([code], after.roots), found).items() if verdict == "missing"]


def compare_ahead(answers: list[dict], gone: dict[str, list], known: dict, release: Release) -> None:
    """Hold the calls of many answers against the new release in a few containers, in place of one for each answer."""
    found = []
    for answer in answers:
        moves = {tuple(p): known.get(tuple(p)) for p in gone[answer["id"]]}
        if answer["check_kind"] == "imports" and moves and all(moves.values()):
            found += calls(apply(_whole_code(answer, {})[0], moves), release.after.roots)
    verdicts(found, release.after)


async def mend(store: Store, answer: dict, detail: dict, release: Release, known: dict | None = None, watch=None, use_agent: bool = True, note: str = "") -> dict:
    """note is what a person at the desk said about the last repair. It goes to the agent, and the result passes the same gate."""
    given = {"question": answer["question"], "old_answer": answer["body"], "gone": detail["gone"] or [line["text"] for line in detail.get("lines") or []], "release": release.after.version}
    with span("put right one answer", "AGENT", given, session=answer["id"]) as s:
        row = await _mend(store, answer, detail, release, known, watch, use_agent, note)
        s.output({k: row[k] for k in ("status", "message", "method", "action", "action_reason", "reason")})
        s.score("repair_proof", row["status"] == "repaired", row["reason"] or "The proof gate passed.")
        return row


async def _mend(store: Store, answer: dict, detail: dict, release: Release, known: dict | None, watch, use_agent: bool, note: str) -> dict:
    key = alike(store, answer, detail, release, note)
    if answer["check_kind"] == "pages":
        on, published, check = in_words(date.fromisoformat(answer["answered"][:10])), in_words(date.fromisoformat(release.published)), json.loads(answer["check_data"])
        last = store.one("select proof from repairs where answer=? and after_release=? order by id desc", answer["id"], release.after.version) if note else None
        check["plan"] = json.loads(last["proof"]).get("plan") if last else None  # a person sent it back, so the agent goes on with the plan it had. What it had planned for a visitor's first answer is another task
        check |= {"owed": True, "owed_part": part_of(store, answer["id"])} if detail.get("owed") else {}
        check["taken_back"] = taken_back(store, answer["id"])
        lines = detail.get("lines") or []
        detail = detail | {"lines": lines if check.get("standing") == WRONG else release.after.missing(lines)}  # an answer that no line settles comes with all of its lines, and most may still be there
        given = closest(store, answer["question"], answer["id"], note)
        BEGINS.get()()
        work = correct(answer | {"body": plain(answer["body"])}, check, detail["lines"], release.after, on, published, watch, note, _last_told(store, answer, release), release.before, **({"lessons": for_the_agent(given)} if given else {}))
        row = await in_time(work, FROM_PAGES) or {"method": "agent", "status": "needs a person", "code": "", "message": "", "steps": []} | silent(FROM_PAGES)
        if given and row["proof"].get("tokens") != 0:  # else no agent wrote it, because the page only says the same in other words
            row["proof"]["lessons"] = given
    else:
        row = await _mend_code(store, answer, detail, release, known, watch, use_agent, note)
    if row["proof"].get("why") in DOWN and store.one(f"select 1 from repairs r where answer=? and after_release=? and not {HELD_UP}", answer["id"], release.after.version):
        raise HeldUp(row["reason"])
    if detail.get("owed") and row["status"] != "repaired" and row["proof"].get("why") not in DOWN:
        return row | {"action": NOTHING, "action_reason": NO_BETTER}  # see still_no_answer()
    if scores := await asyncio.to_thread(evals.score, answer, row, release.after if answer["check_kind"] == "pages" else None):
        row["proof"]["evals"] = scores
    if note:
        row["proof"]["note"] = note  # if a newer version comes before a decision, the next repair is made with these words as well
    if run := current().trace:  # the same id as in the dashboard
        row["proof"]["trace"] = run
    return _keep(store, answer, release, row, bool(detail.get("lines")), alike=key)


def alike(store: Store, answer: dict, detail: dict, release: Release, note: str = "") -> str:
    """Two broken answers with the same one get the same repair, so it is made once."""
    return twins.to_repair(answer, detail, release.before.version, release.after.version, note, _last_told(store, answer, release))


def repaired_before(store: Store, answer: dict, detail: dict, release: Release, note: str = "") -> dict | None:
    """The repair of the same answer to somebody else, if there is one that nobody turned down. A bot may go on giving an old answer for weeks after it was repaired."""
    return store.one("select * from repairs where alike=? and answer!=? and status in ('repaired', 'taken back') and approval in ('waiting', 'approved') order by approval='approved', id", alike(store, answer, detail, release, note), answer["id"])


def pass_on(store: Store, made: dict, same: list[dict], release: Release) -> None:
    """The others who got the same answer get the same repair, each with the day of their own answer. The contact rules are asked for each of them. made: the repair."""
    theirs = store.one("select answered from answers where id=?", made["answer"])["answered"]
    # What a person has decided already takes nobody else along: whoever is new gets a decision of their own
    first = made["same_as"] or made["id"] if made["approval"] == "waiting" or made["decided_by"] == PROGRAM else None
    proof = {k: v for k, v in json.loads(made["proof"]).items() if k not in ("lines_gone", "edited", DONE)}
    written = made["message"]
    if made["approval"] == "approved" and (kept := store.one("select kept from before_approval where repair=?", made["id"])):
        written = json.loads(kept["kept"])["repair"]["message"]  # as the program wrote it, without what a person changed for the others
    if not first:
        proof, written = who.without(proof, written)  # nor does what they chose about who hears
    for_them = lambda text, answer: twins.for_day(text, text, theirs, answer["answered"])  # noqa: E731
    for answer in same:
        row = {k: made[k] for k in ("method", "status", "code", "reason")} | {"message": for_them(written, answer), "proof": proof | ({"letter": for_them(proof["letter"], answer)} if proof.get("letter") else {}), "steps": json.loads(made["steps"])}
        kept_as = _keep(store, answer, release, row, bool(json.loads(made["proof"]).get("lines_gone")), alike=made["alike"], same_as=first)
        first = first or kept_as["id"]


def _last_letter(store: Store, answer: dict, version: str) -> dict | None:
    """The last correction of this answer that went out to the person, for another release. An approved one need not have: they may have asked to be left alone,
    neither the bot nor the helpdesk has collected it, or it was collected and not sent. version: the one that a repair is for."""
    return store.one("select r.id, d.message from deliveries d join repairs r on r.id=d.repair join answers a on a.id=r.answer where r.answer=? and r.after_release<>? and d.send=1 and (a.source!='file' or d.collected>'') and not d.unsent order by r.id desc", answer["id"], version)


def _last_told(store: Store, answer: dict, release: Release) -> str:
    return row["message"] if (row := _last_letter(store, answer, release.after.version)) else ""


async def _mend_code(store: Store, answer: dict, detail: dict, release: Release, known: dict | None, watch, use_agent: bool, note: str) -> dict:
    """Try the lookup first. Call the agent only if a name has no certain new home, if moving it is not enough, or if a person sent the last repair back.
    If no name is gone and the release only refuses a call, there is nothing to look up, and the agent is called at once."""
    gone = [tuple(p) for p in detail["gone"]]
    check = json.loads(answer["check_data"])
    package, version = release.after.package, release.after.version
    on, again = in_words(date.fromisoformat(answer["answered"][:10])), bool(_last_told(store, answer, release))
    try:
        after = release.after.plus(*check["added"]) if check.get("added") else release.after  # the same extra packages as when it was proven
    except LabError:
        after = release.after  # one of them does not go with this release. The agent will find that out
    fails, about = list(detail.get("calls") or []), [tuple(p) for p in detail.get("about") or []]  # what the release refuses although the import works
    row = {"method": "lookup", "status": "needs a person", "code": "", "message": "", "reason": "", "proof": {}, "steps": []}

    moves: dict[tuple[str, str], Move | None] = {}
    if gone:
        with span("look up where imports went", "TOOL", gone) as s:
            moves = await asyncio.to_thread(look_up_moves, gone, release, known)
            s.output({f"{m}:{n}": move and f"{move.new[0]}:{move.new[1]}" for (m, n), move in moves.items()})
    if gone and all(moves.values()) and not note:
        found = [m for m in moves.values() if m]
        source, left_out = _whole_code(answer, check)
        code = apply(source, moves)
        proven = {"kind": "imports", "release": version, "moves": [m.dict() for m in found], "imports": imports(code, release.after.family or release.after.root)}
        try:
            compared = None
            if answer["check_kind"] != "proof":
                if missing := await asyncio.to_thread(_still_missing, code, after, found, {tuple(p) for p in check["imports"]} - set(gone)):
                    names = ", ".join(f"{name} in {module}" if name else module for module, name in missing[:3])
                    detail = detail | {"error": f"With the other imports moved, {version} still has no {names}"}
                    raise Rejected(f"{version} has no {names}")
                compared = await asyncio.to_thread(compare, source, code, release.before, after)
                proven |= {"calls": compared.fit, "calls_not_checked": list(compared.unread)[:12]}
                if compared.fails:  # also a call that the release before refused: nobody is sent code that is known to fail
                    fails, about = compared.fails, list(compared.about)
                    detail = detail | {"error": f"With the imports moved, {version} still refuses: {'; '.join(fails)}"}  # the agent starts from here
                    raise Rejected(f"on {version}, {'; '.join(fails[:2])}")
                proven |= {"level": "imports", "level_says": level_says("imports", version, compared.fit, len(compared.unread))}
            else:
                proven = (await asyncio.to_thread(prove, code, check["setup"], check["check"], after, gone)).dict() | {"setup": check["setup"], "check": check["check"], "added": check.get("added") or []}
            row |= {"status": "repaired", "code": code, "proof": proven, "message": moved(package, version, found, code, on, answer["check_kind"] == "proof", proven.get("expects"), proven.get("model_calls", 0), left_out, again, compared, answer["question"], after),
                    "steps": [{"step": "look up", "about": f"{m.old[0]}:{m.old[1]} is now {m.new[0]}, {m.found}{' (' + ' '.join(x for x in (m.package, m.package_version) if x) + ')' if m.package else ''}", "ok": True} for m in found]}  # fmt: skip
            if compared and compared.fit:
                row["steps"].append({"step": "calls", "about": f"{compared.fit} call{'s' if compared.fit > 1 else ''} to the library with what {version} accepts", "ok": True})
        except (Rejected, LabDown) as why:
            row["steps"] = [{"step": "look up", "about": f"moving the imports was not enough: {str(why)[-250:]}", "ok": False}]

    if row["status"] != "repaired" and use_agent:
        BEGINS.get()()
        case = Case(answer["question"], answer["body"], gone, release.before, after, watch=watch, released=release.published, fails=fails, about=about, proven_before=proven_repairs(store, version, gone, answer["id"]))
        if note:
            last = store.one("select code from repairs where answer=? and after_release=?", answer["id"], version)
            case.objection, case.objector = note, "the person who runs this support desk"
            if last and last["code"]:
                case.sent_back, case.branch = last["code"], await asyncio.to_thread(before_the_repair, answer["id"], version)
                case.lookups_left = 8 if case.branch else case.lookups_left
            case.proven_before = [{"removed": "the same names, but it was sent back", "code": last["code"]}, *case.proven_before] if last and last["code"] else case.proven_before
        if detail.get("error"):
            case.answer += f"\n\nWhat happens now on {version}:\n{detail['error']}"
        try:
            out = await in_time(_repair_and_review(case, answer), WITH_CODE)
        except LabDown as down:
            row |= {"reason": f"The test lab was down, so nothing could be tested: {str(down).strip()[:200].rstrip('.')}.", "proof": {"why": "lab"}}
        except NoKey as missing:
            row |= {"reason": f"The AI model could not be reached: {failure(missing)}.", "proof": {"why": "no model"}}
        else:
            if out is None:
                return row | {"method": "agent"} | silent(WITH_CODE)
            row |= {"method": "agent", "steps": [*row["steps"], *out.steps]}
            if isinstance(out.result, Repaired) and out.proof:
                row |= {"status": "repaired", "code": out.result.code, "message": rewritten(package, version, out.result.explanation, out.result.lost, out.result.code, on, around(out), out.proof.real_replies, out.proof.model_calls, again, answer["question"], after),
                        "proof": {**out.proof.dict(), "removed": gone, "setup": out.result.setup, "check": out.result.check, "evidence": out.result.evidence, "seconds": out.seconds, "tokens": out.tokens,
                                  "dropped": out.dropped, "added": out.added, "need": out.need and out.need.model_dump(), "review": out.opinion and out.opinion.dict()}}  # fmt: skip
                if out.opinion and out.opinion.does_the_job == "no":
                    row |= {"status": "needs a person", "reason": f"A repair ran, but a second model says it does not help this person: {' '.join(out.opinion.problems)}"}
            else:
                row["proof"] = {"need": out.need and out.need.model_dump(), "seconds": out.seconds, "tokens": out.tokens}
                row["reason"] = out.result.reason + (f" {version} refuses: {'; '.join(fails[:2])}." if fails else "") + (f" What to tell them instead: {out.result.instead}" if getattr(out.result, "instead", "") else "")
                if out.result.reason == STOPPED[ModelConnectionError]:
                    row["proof"]["why"], row["reason"] = "no model", "The model provider kept dropping the connection."
                if out.result.reason not in STOPPED.values():  # it looked and found no way. One that merely stopped waits for another try
                    row |= {"status": "taken back", "message": withdrawn(package, version, gone, on, again, fails, answer["question"], after)}
                    row["proof"] |= {"kind": "imports", "release": version, "imports": [], "taken_back": True}
    elif row["status"] != "repaired" and not row["reason"]:
        missing = [f"{m}:{n}" for (m, n), move in moves.items() if not move]
        row["reason"] = f"No certain new home was found for {', '.join(missing)}." if missing else f"{'Moving the imports is not enough' if gone else 'The imports still work, and the code does not'}. {version} refuses: {'; '.join(fails)}." if fails else "Moving the imports did not make the code run."
    return row


def who_hears(store: Store, answer: dict, row: dict, version: str, published: str, today: date, lines_gone: bool, round: int = 1, days: Days = USUAL) -> Decision:
    """The contact rules, asked about one finished repair. round: more than 1 if there was a decision about this answer and this version before, and a person writes again.
    days: how long the service tells people. What a person at the desk chose for this repair comes before the rules, see who.py."""
    broke, chosen = {}, row["proof"].get("chosen") or {}
    if row["method"] == "person":
        broke = {"broke": "a person at this desk says that the answer from {ago} is wrong"}
    elif answer["check_kind"] == "pages":  # a page that falls silent does not say that the answer was wrong
        broke = {"broke": "the answer from {ago} does not match the page" if json.loads(answer["check_data"]).get("standing") == WRONG else f"a line under the answer from {{ago}} is not on the pages of {in_words(date.fromisoformat(published))}" if lines_gone else "a person at this desk says that the answer from {ago} is wrong"}
    day, now_known = date.fromisoformat(answer["answered"][:10]), store.one("select thread_open, open_known from answers where id=?", answer["id"])  # it may have changed while the agent worked
    open_now = _still_open(answer.get("closed"), today) if answer["source"] == "history" else bool(now_known["thread_open"]) if now_known["open_known"] else None
    told = store.one("select 1 from deliveries d join repairs r on r.id=d.repair where d.send=1 and d.person=? and r.answer=? and r.after_release=?", answer["person"], answer["id"], version)
    facts = {"repaired": row["status"] == "repaired", "answered": str(day), "today": str(today), "thread_open": open_now, "taken_back": row["status"] == "taken back"}
    with span("decide who to tell", "CHAIN", facts) as s:
        choice = decide(status="broken", repaired=row["status"] == "repaired", answered=day, today=today, thread_open=open_now, told_before=bool(told) and round == 1, stays_on_old=bool(answer["stays_on_old"]), still_true=bool(row["proof"].get("still_true")), same_for_them=row["proof"].get("same_for_them") or chosen.get("same_for_them", ""), taken_back=row["status"] == "taken back", only_a_past_day=bool(row["proof"].get("only_a_past_day")), days=days, weighs=row["proof"].get("weighs", ""), owed=is_owed(store, answer["id"], row["proof"]), **broke)
        if choice.action == TELL and answer["source"] == "history" and _later_in_thread(store, answer):
            choice = Decision(QUIET, "This person got a later answer in the same conversation that broke as well. They get one message, about that one.", final=True)
        if chosen and not choice.final and choice.action in (TELL, QUIET) and choice.action != chosen["action"]:
            choice = turned(choice, chosen["action"])
        s.output({"action": choice.action, "reason": choice.reason})
    return choice


def decide_again(store: Store, answer: str, releases: dict[str, str], day: Callable[[str], date], days: Days = USUAL) -> None:
    """The conversation was closed or opened again. The card that waits says who will hear about it, so the rules are asked once more. day: the one they go by, for a version.
    The letter about another time this person asked the same may depend on it, so those are asked about too."""
    person, versions = store.one("select person from answers where id=?", answer)["person"], set()
    for r in store.rows("select r.* from repairs r where r.answer in (select id from answers where person=?) and (r.answer=? or r.action_reason=?) and r.approval='waiting' and r.status in ('repaired', 'taken back')", person, answer, ONE_LETTER):
        if (version := r["after_release"]) in releases:
            proof = json.loads(r["proof"])
            choice = who_hears(store, store.one("select * from answers where id=?", r["answer"]), r | {"proof": proof}, version, releases[version], day(version), bool(proof.get("lines_gone")), r["round"], days)
            if (choice.action, choice.reason) != (r["action"], r["action_reason"]):
                store.write("update repairs set action=?, action_reason=? where id=? and approval='waiting'", choice.action, choice.reason, r["id"])
            versions.add(version)
    for version in versions:
        one_letter(store, person, version)


ONE_LETTER = "This person asked the same more than once, and the same correction holds for each answer. They get one letter."


def one_letter(store: Store, person: str, version: str) -> None:
    """Whoever asked the same thing five times, and got the same answer five times, hears of it once, about the last time. So does whoever got it in other words each time, if the correction is the same.
    Whoever got it once more after the letter had gone out hears of it again. A visitor of our own page reads each correction under its answer, so there every one is shown."""
    told, asked = [], store.rows("""select r.id, r.answer, r.approval, r.status, r.message, r.code, r.proof, a.question, coalesce(a.original_body, a.body) as body, a.answered, a.check_kind, case when d.unsent then null when d.collected='' then d.sent else d.collected end as gone
      from repairs r join answers a on a.id=r.answer left join deliveries d on d.repair=r.id where a.person=? and a.source='file' and r.after_release=? and r.action=? and r.status in ('repaired', 'taken back') and r.approval in ('waiting', 'approved')
      order by r.approval, a.answered desc, a.rowid desc""", person, version, TELL)  # fmt: skip
    for r in asked:  # what is approved comes first. told: up to which day the letter about each answer covers what they were told. One that nobody has collected yet goes out later than all of them
        (question, answer), corrected, covers = twins.said(r), twins.words(now_says(r, r["answered"])), (r["gone"] or "9999")[:10] if r["approval"] == "approved" else "9999"
        same = [until for other, q, a, c, until in told if other != r["answer"] and q == question and (a == answer or c == corrected != "")]  # a second letter about the same answer brings something new, or nobody would have written it
        if r["approval"] == "waiting" and r["answered"][:10] <= max(same, default=""):
            store.write("update repairs set action=?, action_reason=? where id=? and approval='waiting'", QUIET, ONE_LETTER, r["id"])
        told.append((r["answer"], question, answer, corrected, covers))


def _keep(store: Store, answer: dict, release: Release, row: dict, lines_gone: bool, round: int = 1, alike: str = "", same_as: int | None = None) -> dict:
    """Write the result down for the operator, with who will hear about it. alike and same_as: see store.py."""
    version = release.after.version
    before = store.one("select proof from repairs where answer=? and after_release=? and round=? and approval='waiting'", answer["id"], version, round)
    if before and (chosen := json.loads(before["proof"]).get("chosen")) and "chosen" not in row["proof"]:
        if row["status"] in ("repaired", "taken back"):
            row["proof"], row["message"] = who.with_choice(row["proof"], row["message"], chosen["action"], answer["answered"])  # the agent wrote it anew, and who hears of it was decided
        elif row["proof"].get("why") in DOWN:
            row["proof"]["chosen"] = chosen  # it is written after the outage, and the choice has to be there then
    choice = who_hears(store, answer, row, version, release.published, release.today, lines_gone, round, release.after.days)
    if lines_gone:
        row["proof"]["lines_gone"] = True  # the rules may be asked again, and they name what happened
    row["proof"]["after_letter"] = letter["id"] if (letter := _last_letter(store, answer, version)) else 0  # the one that this repair takes as read
    store.write(
        "insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at,round,alike,same_as) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "on conflict(answer,after_release,round) do update set method=excluded.method,status=excluded.status,code=excluded.code,message=excluded.message,reason=excluded.reason,proof=excluded.proof,steps=excluded.steps,action=excluded.action,action_reason=excluded.action_reason,at=excluded.at,alike=excluded.alike,same_as=excluded.same_as where approval='waiting'",
        answer["id"], release.before.version, version, row["method"], row["status"], row["code"], row["message"], row["reason"], json.dumps(row["proof"]), json.dumps(row["steps"]), choice.action, choice.reason, now(), round, alike, same_as,
    )  # fmt: skip
    kept = store.one("select id, approval from repairs where answer=? and after_release=? and round=?", answer["id"], version, round)
    if kept["approval"] == "waiting":  # else a person decided meanwhile, and nothing was written
        if not same_as and row["proof"].get("why") not in DOWN:  # those are named once, all together
            found = "still true" if row["proof"].get("still_true") else row["status"]  # else the log would tell of a corrected answer that nobody wrote
            store.event("repair", f"{found} by {row['method']}; {choice.action}: {choice.reason}", answer["id"])
        if choice.action == TELL and answer["source"] == "file":
            one_letter(store, answer["person"], version)
        if row["proof"].get("still_true") and levels.level(row["status"], choice.action, True, bool(levels.flags_of(store, kept["id"])[kept["id"]])) == levels.BY_ITSELF:
            _confirm(store, kept["id"], answer["id"], told=not same_as)
    return row | {"id": kept["id"], "action": choice.action, "action_reason": choice.reason}


def _confirm(store: Store, repair: int, answer: str, told: bool) -> None:
    """Nothing about this answer changes, so no person has to say so. It is undone like any other approval, and then it waits for one. told: the log names it once for all twins."""
    try:
        store.approve_all([(repair, None)], by=PROGRAM, told=told)
    except ValueError as why:  # a newer version was approved meanwhile
        store.event("repair", f"This confirmation waits for a person. {why}", answer)


def read_by_hand(store: Store, same: list[dict], version: str, by: str = "") -> None:
    """A person read an answer that no line settles, and says it is right. It is read again as soon as the pages say something new about it. same: it, and the same answer to others."""
    for answer in same:
        check = json.loads(answer["check_data"])
        check.pop("doubted", None)
        check |= {"by_hand": version} | ({} if check["standing"] == STANDS else {"standing": STANDS, "lines": [], "why": ""})
        _record(store, answer, version, FINE, {"gone": [], "lines": []})
        store.write("update answers set status=?, check_data=? where id=?", FINE, json.dumps(check), answer["id"])
    store.event("read", "The operator read an answer that the pages do not settle, and says it is right.", same[0]["id"], by)


def doubted_by_hand(store: Store, same: list[dict], version: str, note: str, by: str = "") -> int:
    """The person says it is wrong. The agent gets the note, and what it writes passes the same gate and waits for approval like every other correction. Returns the repair that the agent works on."""
    first = None
    for answer in same:
        store.write("insert into repairs(answer,before_release,after_release,method,status,reason,action,action_reason,at,same_as) values(?,?,?,'none','needs a person',?,'needs a person',?,?,?) "
                    "on conflict(answer,after_release,round) do update set reason=excluded.reason, approval='waiting', at=excluded.at, same_as=excluded.same_as where approval='declined'", answer["id"], answer["release"], version, f"You wrote: {note}", CALLED_WRONG, now(), first)  # fmt: skip
        store.write("update answers set check_data=json_set(check_data, '$.doubted', ?) where id=?", note, answer["id"])
        first = first or store.one("select id from repairs where answer=? and after_release=?", answer["id"], version)["id"]
    store.event("read", f"The operator says an answer is wrong: {note}", same[0]["id"], by)
    return first


def written_by_hand(store: Store, answer: dict, text: str, release: Release, roots: tuple[str, ...], doubts: list[str], same_as: int | None = None) -> int:
    """A person at the desk gives the answer themselves. The contact rules decide who gets it as a letter. What the agent had proposed is kept beside it. Returns the number of the repair, which still has to be approved."""
    version, text = release.after.version, without_salutation(text)  # the letter has an opening of its own, and the same words go to others and into the bot
    last = store.one("select round, approval, method, status, message, reason, proof from repairs where answer=? and after_release=? order by round desc", answer["id"], version)
    kind, check = by_person.check(text, version, roots)
    proof = check | {"kind": kind, "release": version, "text": text.strip(), "doubts": doubts}
    if last and last["approval"] == "waiting":
        proof["instead_of"] = {k: last[k] for k in ("method", "status", "message", "reason")}
    proof["weighs"] = json.loads(last["proof"]).get("weighs", "") if last else ""  # the page changed in the same way, whoever writes about it
    row = {"method": "person", "status": "repaired", "code": "", "message": by_person.letter(text, in_words(date.fromisoformat(answer["answered"][:10]))), "reason": "", "proof": proof, "steps": []}
    round = 1 if not last else last["round"] if last["approval"] == "waiting" else last["round"] + 1
    _keep(store, answer, release, row, False, round, same_as=same_as)
    return store.one("select id from repairs where answer=? and after_release=? and round=?", answer["id"], version, round)["id"]


async def reported(store: Store, answer: dict, note: str, release: Release, watch=None) -> str:
    """A person says an answer did not work. Repeat its check on the release they use, and repair the answer if it fails there.
    If it passes, or cannot be repeated, neither the check nor the claim is believed: a person at the desk decides."""
    with span("a person reported a problem", "CHAIN", {"answer": answer["id"], "note": note, "release": release.after.version}, session=answer["id"]) as s:
        verdict, detail = await asyncio.to_thread(check_answer, answer, release.after)
        s.output({"verdict": verdict, **detail})
    version = release.after.version
    store.write("insert into results(answer,release,verdict,detail,at) values(?,?,?,?,?)", answer["id"], version, verdict, json.dumps(detail), now())
    if verdict == BROKEN:
        store.event("reported", f"A person said an answer failed on {version}, and the re-test agrees.", answer["id"])
        store.write("update answers set status='broken' where id=?", answer["id"])
        await mend(store, answer, detail, release, watch=watch)
        return BROKEN
    why = f"The person says this did not work on {version}, but its check still passes there. They wrote: {note}" if verdict == FINE else f"The person says this did not work on {version}, and it could not be re-tested. They wrote: {note}"
    store.write("insert into repairs(answer,before_release,after_release,method,status,reason,action,action_reason,at) values(?,?,?,'none','needs a person',?,'needs a person','The check and the person disagree, so a person decides.',?) "
                "on conflict(answer,after_release,round) do update set reason=excluded.reason, action_reason=excluded.action_reason where approval='waiting' and status not in ('repaired','taken back')", answer["id"], answer["release"], version, why, now())  # fmt: skip
    store.event("reported", f"A person said an answer failed on {version}, " + ("but its check passes" if verdict == FINE else "and it could not be re-tested") + ". Sent to the operator.", answer["id"])
    return verdict


def proven_repairs(store: Store, version: str, gone: list[tuple[str, str]], but_not: str = "", most: int = 2) -> list[dict]:
    """What already worked on this release for the same removed names: repairs a person approved, or repairs of public history with which the
    examiner found nothing wrong. A visitor's or a helpdesk's own case reaches nobody else before approval, and comments never travel, so text one person
    planted cannot speak to the agent that works for the next."""
    names, found = {n for _, n in gone}, []
    for row in store.rows("select r.code, r.proof, r.approval, a.source from repairs r join answers a on a.id=r.answer where r.after_release=? and r.status='repaired' and r.method='agent' and r.answer!=? and r.approval!='declined'", version, but_not):
        proof = json.loads(row["proof"])
        if row["approval"] != "approved" and (row["source"] != "history" or (proof.get("review") or {}).get("does_the_job") != "yes"):
            continue
        removed = {n for _, n in proof.get("removed", [])}
        if shared := len(names & removed):
            found.append((shared, len(removed), {"removed": ", ".join(sorted(removed)), "code": bare(row["code"])}))
    return [f[2] for f in sorted(found, key=lambda f: (-f[0], f[1]))[:most]]


RANK = {"yes": 3, "": 2, "partly": 1, "no": 0}  # no opinion is better than an objection and worse than a clean pass


async def _repair_and_review(case: Case, answer: dict) -> Outcome:
    """The exam is set before the repair starts and marked after it is proven. Open points go back to the agent, twice at most, through the same gate."""
    need = case.need = await set_exam(answer["question"], answer["body"])
    names, kept, began, tokens = [f"{m}:{n}" for m, n in case.gone], None, case.began, 0
    says = lambda out: RANK[out.opinion.does_the_job if out.opinion else ""]  # noqa: E731
    for left in (2, 1, 0):
        out = await repair(case)
        tokens += out.tokens
        if not (isinstance(out.result, Repaired) and out.proof):
            break
        # No reply from the examiner is not a yes: an earlier objection stands until it is withdrawn.
        out.opinion = await review(answer["question"], answer["body"], worded(out), need, names) or (kept.opinion if kept else None)
        kept = out if kept is None or says(out) > says(kept) else kept
        if not left or not out.opinion or not out.opinion.problems:
            break
        case = replace(fresh_start(case), lookups_left=8, objection="\n".join(out.opinion.problems), objector="a reviewer", proven_before=[{"removed": "the same names, but the reviewer objected", "code": out.result.code}])
    kept = kept or out
    kept.need, kept.tokens, kept.seconds = need, tokens, round(time.time() - began, 1)
    return kept


def _still_open(closed: str | None, today: date) -> bool:
    return not closed or date.fromisoformat(closed) >= today


def _later_in_thread(store: Store, answer: dict) -> bool:
    thread = (answer["url"] or "").split("#")[0]
    return bool(thread and store.one("select 1 from answers where person=? and url like ? || '#%' and (answered > ? or (answered = ? and rowid > (select rowid from answers where id=?))) and status in ('broken','corrected')",
                                     answer["person"], thread, answer["answered"], answer["answered"], answer["id"]))  # fmt: skip


def remembered(store: Store, question: str, version: str, most: int = 2) -> list[dict]:
    """Stored answers about the same thing that work on this release today. This is how a correction that messaged nobody still helps the next person.
    What visitors asked stays out: only public history and corrections a person approved are used, without comments."""
    rows = store.rows("select id,source,question,body,check_kind,check_data,status,release from answers where status in ('fine','corrected') and (source='history' or status='corrected')")
    found = []
    for score, row in alike_questions(question, rows):
        ran = row["check_kind"] == "proof"
        if code := json.loads(row["check_data"])["code"] if ran else "\n\n".join(blocks_to_use(row["body"])):  # one that ran counts for more than one whose imports were checked
            found.append((score * (1.5 if ran else 1), row["id"], f"{'Asked before' if row['source'] == 'history' else 'A corrected answer'} ({'this ran' if ran else 'its imports were checked, it was not run'})", bare(code)))
    once: dict[str, dict] = {}
    for _, i, about, code in sorted(found, reverse=True):  # the same answer to somebody else teaches nothing more
        once.setdefault(code, {"id": i, "removed": about, "code": code})
    return list(once.values())[:most]


def remembered_lines(store: Store, question: str, pages: Pages, most: int = 2) -> list[dict]:
    """The same for answers from pages: where the corrected answers to questions like this one stand, as the numbers of statements on the pages of today. The agent is told that a person approved them, so one that closed itself is no such answer.
    One whose lines are no longer all there is left out. Neither the question nor the words of the other person are passed on."""
    rows, number = store.rows("select id, question, check_data from answers a where status='corrected' and check_kind='pages' and exists (select 1 from repairs r where r.answer=a.id and r.approval='approved' and r.decided_by!=?)", PROGRAM), {}
    for i, s in enumerate(pages.statements()):
        number.setdefault((s.under, s.text), i)
    found = []
    for score, row in alike_questions(question, rows):
        lines = [(x["under"], x["text"]) for x in json.loads(row["check_data"])["lines"]]
        if lines and all(x in number for x in lines):
            found.append((score, row["id"], list(dict.fromkeys(number[x] for x in lines))))
    once: dict[tuple, dict] = {}
    for _, i, because in sorted(found, reverse=True):
        once.setdefault(tuple(because), {"id": i, "because": because})
    return list(once.values())[:most]


def bare(code: str) -> str:
    """The code without its comments and docstrings."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return re.sub(r"(?m)^\s*#.*\n?|\s{2,}#.*$", "", code)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def _parses(code: str) -> bool:
    try:
        compile(code, "answer", "exec", flags=0x400)  # parse only, never run
        return True
    except SyntaxError:
        return False


def clean(text: str) -> str:
    """Drop a GitHub bot's footer, badges and hidden comments from an imported answer."""
    text = re.sub(r"(?s)<!--.*?-->|<details>.*?</details>|<sup>.*?</sup>", "", text or "")
    return re.split(r"\n\*To (?:continue|reply)", text)[0].strip().removesuffix("---").strip()


def asked(thread: dict, comment: dict) -> str:
    """What the person had said by the time the bot gave this answer. Many answers reply to a later comment and not to the opening post."""
    who = (thread.get("author") or {}).get("login")
    before = [c for c in thread["comments"]["nodes"] if c["createdAt"] < comment["createdAt"]]
    later = [clean(c["body"]) for c in before if (c.get("author") or {}).get("login") == who and who]
    opening = f"{thread['title']}\n\n{clean(thread['body'])}"
    return opening if not later else f"{opening[:2600]}\n\nLater the person wrote:\n" + "\n\n".join(t[:1200] for t in later[-2:])


def import_threads(store: Store, rows: list[dict], threads: list[dict], release: str, today: date) -> int:
    """Load a bot's past public answers. People stay as person-001 and so on; nothing is ever sent to them from here."""
    store.event("importing", "Reading the bot's public history.")
    by_url = {c["url"]: (t, c) for t in threads for c in t["comments"]["nodes"]}
    for row in rows:
        thread, comment = by_url[row["url"]]
        is_open = not row["closed"] or date.fromisoformat(row["closed"]) >= today
        store.add_answer(id=row["id"], source="history", person=row["person"], question=asked(thread, comment), body=clean(comment["body"]),
                         answered=row["date"], release=release, check_kind="imports", check={"imports": row["imports"]}, thread_open=is_open, url=row["url"], status="unchecked", closed=row["closed"])  # fmt: skip
    return len(rows)
