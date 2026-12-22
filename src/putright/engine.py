"""The loop: a release arrives, every stored answer is re-tested, broken ones are repaired, and each gets a decision."""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date

from .decide import decide
from .lab import Lab, LabDown, LabError
from .message import moved, rewritten
from .moves import Move, find_move, look_ahead
from .proof import Rejected, prove
from .repair import Case, Repaired, fresh_start, repair
from .review import review
from .rewrite import apply
from .runs import before_the_repair
from .snippets import code_blocks, imports
from .store import Store, now
from .tracing import span

BROKEN, FINE, UNKNOWN = "broken", "fine", "unknown"


@dataclass
class Release:
    before: Lab
    after: Lab
    published: str  # the day the new release came out
    today: date  # "today" for the contact rules; a replay uses the release date


def check_answer(answer: dict, lab: Lab, known: dict | None = None) -> tuple[str, dict]:
    """Repeat the answer's own check on a release. known holds import verdicts already looked up in one batch."""
    check = json.loads(answer["check_data"])
    if answer["check_kind"] == "imports":
        pairs = [tuple(p) for p in check["imports"]]
        verdicts = known if known is not None else lab.probe(pairs)
        gone = [p for p in pairs if verdicts[p] == "missing"]
        if gone:
            return BROKEN, {"gone": gone}
        return (UNKNOWN if any(verdicts[p] == "unknown" for p in pairs) else FINE), {"gone": []}
    try:
        prove(check["code"], check["setup"], check["check"], lab, [], fresh=False)
        return FINE, {"gone": []}
    except LabError as error:
        return UNKNOWN, {"error": str(error)[-600:], "gone": []}
    except Rejected as why:
        pairs = imports(check["code"], lab.roots)
        gone = [p for p, v in lab.probe(pairs).items() if v == "missing"]
        return BROKEN, {"gone": gone, "error": str(why)[-900:]}


def retest(store: Store, release: Release, watch: Callable[[dict, str], None] | None = None) -> dict[str, int]:
    """Run every stored check on the new release. Answers that were already wrong are kept apart from ones this release broke."""
    answers = store.rows("select * from answers order by answered, id")
    pairs = sorted({tuple(p) for a in answers if a["check_kind"] == "imports" for p in json.loads(a["check_data"])["imports"]})
    old, new = release.before.probe(pairs), release.after.probe(pairs)
    counts: dict[str, int] = {}
    for answer in answers:
        if answer["check_kind"] == "imports":
            verdict, detail = check_answer(answer, release.after, new)
            if verdict == BROKEN and check_answer(answer, release.before, old)[0] == BROKEN:
                verdict = "already broken"
        else:
            verdict, detail = check_answer(answer, release.after)
        store.write("insert into results(answer,release,verdict,detail,at) values(?,?,?,?,?)", answer["id"], release.after.version, verdict, json.dumps(detail), now())
        if verdict != FINE:
            store.write("update answers set status=? where id=?", verdict, answer["id"])
        counts[verdict] = counts.get(verdict, 0) + 1
        if watch:
            watch(answer, verdict)
    store.event("retested", f"Re-tested {len(answers)} answers on {release.after.version}: " + ", ".join(f"{n} {v}" for v, n in counts.items()))
    return counts


def first_check(store: Store, lab: Lab) -> dict[str, int]:
    """Test imported answers on the release in use before saying anything about them."""
    answers = store.rows("select * from answers where status='unchecked'")
    verdicts = lab.probe(sorted({tuple(p) for a in answers for p in json.loads(a["check_data"])["imports"]}))
    counts: dict[str, int] = {}
    for answer in answers:
        verdict, detail = check_answer(answer, lab, verdicts)
        verdict = "already broken" if verdict == BROKEN else verdict
        store.write("insert into results(answer,release,verdict,detail,at) values(?,?,?,?,?)", answer["id"], lab.version, verdict, json.dumps(detail), now())
        store.write("update answers set status=? where id=?", verdict, answer["id"])
        counts[verdict] = counts.get(verdict, 0) + 1
    if answers:
        store.event("checked", f"First check on {lab.version}: " + ", ".join(f"{n} {v}" for v, n in counts.items()))
    return counts


def look_up_moves(gone: list[tuple[str, str]], release: Release, known: dict | None = None) -> dict[tuple[str, str], Move | None]:
    known = known if known is not None else {}
    if len(new := [p for p in gone if p not in known]) > 1:
        look_ahead(new, release.before, release.after)
    for pair in gone:
        if pair not in known:
            known[pair] = find_move(pair, release.before, release.after, release.published)
    return {p: known[p] for p in gone}


async def mend(store: Store, answer: dict, detail: dict, release: Release, known: dict | None = None, watch=None, use_agent: bool = True, note: str = "") -> dict:
    """note is what a person at the desk said about the last repair. It goes to the agent, and the result passes the same gate."""
    with span("put right one answer", "AGENT", {"answer": answer["id"], "removed": detail["gone"], "release": release.after.version}, session=answer["id"]) as s:
        row = await _mend(store, answer, detail, release, known, watch, use_agent, note)
        s.output({k: row[k] for k in ("status", "method", "action", "action_reason", "reason")})
        s.score("repair_proven", row["status"] == "repaired", row["reason"] or "The proof gate passed.")
        return row


async def _mend(store: Store, answer: dict, detail: dict, release: Release, known: dict | None, watch, use_agent: bool, note: str) -> dict:
    """Try the lookup first. Call the agent only if a name has no certain new home, or if moving it does not make the code run."""
    gone = [tuple(p) for p in detail["gone"]]
    check = json.loads(answer["check_data"])
    package, version, day = release.after.package, release.after.version, date.fromisoformat(answer["answered"][:10])
    on = f"{day.day} {day:%B %Y}"
    row = {"method": "lookup", "status": "needs a person", "code": "", "message": "", "reason": "", "proof": {}, "steps": []}

    moves: dict[tuple[str, str], Move | None] = {}
    if gone:
        with span("look up where imports went", "TOOL", gone) as s:
            moves = await asyncio.to_thread(look_up_moves, gone, release, known)
            s.output({f"{m}:{n}": move and f"{move.new[0]}:{move.new[1]}" for (m, n), move in moves.items()})
    if gone and all(moves.values()) and not note:
        found = [m for m in moves.values() if m]
        source = check["code"] if answer["check_kind"] == "proof" else "\n\n".join(b for b in code_blocks(answer["body"]) if _parses(b))
        code = apply(source, moves)
        proven = {"kind": "imports", "release": version, "moves": [m.dict() for m in found], "imports": imports(code, release.after.family or release.after.root)}
        try:
            if answer["check_kind"] == "proof":
                proven = (await asyncio.to_thread(prove, code, check["setup"], check["check"], release.after, gone)).dict() | {"setup": check["setup"], "check": check["check"]}
            row |= {"status": "repaired", "code": code, "proof": proven, "message": moved(package, version, found, code, on, answer["check_kind"] == "proof", proven.get("expects")),
                    "steps": [{"step": "look up", "about": f"{m.old[0]}:{m.old[1]} is now {m.new[0]}, {m.found}{' (' + ' '.join(x for x in (m.package, m.package_version) if x) + ')' if m.package else ''}", "ok": True} for m in found]}  # fmt: skip
        except Rejected as why:
            row["steps"] = [{"step": "look up", "about": f"moving the imports was not enough: {str(why)[-250:]}", "ok": False}]

    if row["status"] != "repaired" and use_agent:
        case = Case(answer["question"], answer["body"], gone, release.before, release.after, watch=watch, proven_before=proven_repairs(store, version, gone, answer["id"]))
        if note:
            last = store.one("select code from repairs where answer=? and after_release=?", answer["id"], version)
            case.objection, case.objector = note, "the person who runs this support desk"
            if last and last["code"]:
                case.sent_back, case.branch = last["code"], await asyncio.to_thread(before_the_repair, answer["id"])
                case.lookups_left = 8 if case.branch else case.lookups_left
            case.proven_before = [{"removed": "the same names, but it was sent back", "code": last["code"]}, *case.proven_before] if last and last["code"] else case.proven_before
        if detail.get("error"):
            case.answer += f"\n\nWhat happens now on {version}:\n{detail['error']}"
        try:
            out, opinion = await _repair_and_review(case, answer)
        except LabDown as down:
            row["reason"] = f"The test lab was down, so nothing could be proven: {str(down)[:200]}"
        else:
            row |= {"method": "agent", "steps": [*row["steps"], *out.steps]}
            if isinstance(out.result, Repaired) and out.proof:
                row |= {"status": "repaired", "code": out.result.code, "message": rewritten(package, version, out.result.explanation, out.result.lost, out.result.code, on, out.proof.expects),
                        "proof": {**out.proof.dict(), "removed": gone, "setup": out.result.setup, "check": out.result.check, "evidence": out.result.evidence, "seconds": out.seconds, "tokens": out.tokens}}  # fmt: skip
                row["proof"]["review"] = opinion.model_dump() if opinion else None
                if opinion and opinion.does_the_job == "no":
                    row |= {"status": "needs a person", "reason": f"A repair ran, but a second model says it no longer does the job: {opinion.missing}"}
            else:
                row["reason"] = out.result.reason
    elif row["status"] != "repaired" and not row["reason"]:
        missing = [f"{m}:{n}" for (m, n), move in moves.items() if not move]
        row["reason"] = f"No certain new home was found for {', '.join(missing)}." if missing else "Moving the imports did not make the code run."

    told = store.one("select 1 from deliveries d join repairs r on r.id=d.repair where d.person=? and r.answer=? and r.after_release=?", answer["person"], answer["id"], version)
    facts = {"repaired": row["status"] == "repaired", "answered": str(day), "today": str(release.today), "thread_open": bool(answer["thread_open"])}
    with span("decide who to tell", "CHAIN", facts) as s:
        choice = _choose(answer, row, day, release, told)
        s.output({"action": choice.action, "reason": choice.reason})
    row["id"] = store.write(
        "insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values(?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "on conflict(answer,after_release) do update set method=excluded.method,status=excluded.status,code=excluded.code,message=excluded.message,reason=excluded.reason,proof=excluded.proof,steps=excluded.steps,action=excluded.action,action_reason=excluded.action_reason,at=excluded.at where approval='waiting'",
        answer["id"], release.before.version, version, row["method"], row["status"], row["code"], row["message"], row["reason"], json.dumps(row["proof"]), json.dumps(row["steps"]), choice.action, choice.reason, now(),
    )  # fmt: skip
    store.event("repair", f"{row['status']} by {row['method']}; {choice.action}: {choice.reason}", answer["id"])
    return row | {"action": choice.action, "action_reason": choice.reason}


async def reported(store: Store, answer: dict, note: str, release: Release, watch=None) -> str:
    """A person says an answer did not work. Repeat its check on the release they use, and believe the check, not the claim or the bot."""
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
                "on conflict(answer,after_release) do update set reason=excluded.reason, action_reason=excluded.action_reason where approval='waiting' and status!='repaired'", answer["id"], answer["release"], version, why, now())  # fmt: skip
    store.event("reported", f"A person said an answer failed on {version}, but its check passes. Sent to the operator.", answer["id"])
    return verdict


def proven_repairs(store: Store, version: str, gone: list[tuple[str, str]], but_not: str = "", most: int = 2) -> list[dict]:
    """What already worked on this release for the same removed names. Only code that passed the gate is remembered."""
    names, found = {n for _, n in gone}, []
    for row in store.rows("select code, proof from repairs where after_release=? and status='repaired' and method='agent' and answer!=? and approval!='declined'", version, but_not):
        removed = {n for _, n in json.loads(row["proof"]).get("removed", [])}
        if shared := len(names & removed):
            found.append((shared, len(removed), {"removed": ", ".join(sorted(removed)), "code": row["code"]}))
    return [f[2] for f in sorted(found, key=lambda f: (-f[0], f[1]))[:most]]


async def _repair_and_review(case: Case, answer: dict):
    """A proven repair gets a second opinion. If that says "no", the agent hears why and gets one more try, through the same gate."""
    out = await repair(case)
    if not (isinstance(out.result, Repaired) and out.proof):
        return out, None
    names = [f"{m}:{n}" for m, n in case.gone]
    opinion = await review(answer["question"], answer["body"], out.result.code, names, out.proof.expects)
    if not opinion or opinion.does_the_job != "no":
        return out, opinion
    again = replace(fresh_start(case), lookups_left=8, objection=opinion.missing, proven_before=[{"removed": "the same names, but the reviewer objected", "code": out.result.code}])
    second = await repair(again)
    if isinstance(second.result, Repaired) and second.proof:
        second.seconds, second.tokens = round(out.seconds + second.seconds, 1), out.tokens + second.tokens
        # No answer from the reviewer is not a yes: the first objection stands until it is withdrawn.
        return second, await review(answer["question"], answer["body"], second.result.code, names, second.proof.expects) or opinion
    return out, opinion


def _choose(answer: dict, row: dict, day: date, release: Release, told: dict | None):
    return decide(status="broken", repaired=row["status"] == "repaired", answered=day, today=release.today, thread_open=bool(answer["thread_open"]), told_before=bool(told), stays_on_old=bool(answer["stays_on_old"]))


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


def import_threads(store: Store, rows: list[dict], threads: list[dict], release: str, today: date) -> int:
    """Load a bot's past public answers. People stay as person-001 and so on; nothing is ever sent to them from here."""
    store.event("importing", "Reading the bot's public history.")
    by_url = {c["url"]: (t, c) for t in threads for c in t["comments"]["nodes"]}
    for row in rows:
        thread, comment = by_url[row["url"]]
        is_open = not row["closed"] or date.fromisoformat(row["closed"]) >= today
        store.add_answer(id=row["id"], source="history", person=row["person"], question=f"{thread['title']}\n\n{clean(thread['body'])}", body=clean(comment["body"]),
                         answered=row["date"], release=release, check_kind="imports", check={"imports": row["imports"]}, thread_open=is_open, url=row["url"], status="unchecked")  # fmt: skip
    return len(rows)
