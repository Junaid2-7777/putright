"""The loop: a release arrives, every stored answer is re-tested, broken ones are repaired, and each gets a decision."""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from .decide import decide
from .lab import Lab, LabDown, LabError
from .message import moved, rewritten
from .moves import Move, find_move
from .proof import Rejected, prove
from .repair import Case, Repaired, repair
from .rewrite import apply
from .snippets import code_blocks, imports
from .store import Store, now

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
        prove(check["code"], check["setup"], check["check"], lab, [])
        return FINE, {"gone": []}
    except LabError as error:
        return UNKNOWN, {"error": str(error)[-600:], "gone": []}
    except Rejected as why:
        pairs = imports(check["code"], lab.root.split(".")[0])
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
            store.write("update answers set status=? where id=? and status!='corrected'", verdict, answer["id"])
        counts[verdict] = counts.get(verdict, 0) + 1
        if watch:
            watch(answer, verdict)
    store.event("retested", f"Re-tested {len(answers)} answers on {release.after.version}: " + ", ".join(f"{n} {v}" for v, n in counts.items()))
    return counts


def look_up_moves(gone: list[tuple[str, str]], release: Release, known: dict | None = None) -> dict[tuple[str, str], Move | None]:
    known = known if known is not None else {}
    for pair in gone:
        if pair not in known:
            known[pair] = find_move(pair, release.before, release.after, release.published)
    return {p: known[p] for p in gone}


async def mend(store: Store, answer: dict, detail: dict, release: Release, known: dict | None = None, watch=None, use_agent: bool = True) -> dict:
    """Try the lookup first. Call the agent only if a name has no certain new home, or if moving it does not make the code run."""
    gone = [tuple(p) for p in detail["gone"]]
    check = json.loads(answer["check_data"])
    package, version, day = release.after.package, release.after.version, date.fromisoformat(answer["answered"][:10])
    on = f"{day.day} {day:%B %Y}"
    row = {"method": "lookup", "status": "needs a person", "code": "", "message": "", "reason": "", "proof": {}, "steps": []}

    moves = await asyncio.to_thread(look_up_moves, gone, release, known) if gone else {}
    if gone and all(moves.values()):
        found = [m for m in moves.values() if m]
        source = check["code"] if answer["check_kind"] == "proof" else "\n\n".join(b for b in code_blocks(answer["body"]) if _parses(b))
        code = apply(source, moves)
        proven = {"kind": "imports", "release": version, "moves": [m.dict() for m in found]}
        try:
            if answer["check_kind"] == "proof":
                proven = (await asyncio.to_thread(prove, code, check["setup"], check["check"], release.after, gone)).dict()
            row |= {"status": "repaired", "code": code, "proof": proven, "message": moved(package, version, found, code, on),
                    "steps": [{"step": "look up", "about": f"{m.old[0]}:{m.old[1]} is now {m.new[0]}, {m.found}{' ' + m.package + ' ' + (m.package_version or '') if m.package else ''}", "ok": True} for m in found]}  # fmt: skip
        except Rejected as why:
            row["steps"] = [{"step": "look up", "about": f"moving the imports was not enough: {str(why)[-250:]}", "ok": False}]

    if row["status"] != "repaired" and use_agent:
        case = Case(answer["question"], answer["body"], gone, release.before, release.after, watch=watch)
        if detail.get("error"):
            case.answer += f"\n\nWhat happens now on {version}:\n{detail['error']}"
        try:
            out = await repair(case)
        except LabDown as down:
            row["reason"] = f"The test lab was down, so nothing could be proven: {str(down)[:200]}"
        else:
            row |= {"method": "agent", "steps": [*row["steps"], *out.steps]}
            if isinstance(out.result, Repaired) and out.proof:
                row |= {"status": "repaired", "code": out.result.code, "message": rewritten(package, version, out.result.explanation, out.result.lost, out.result.code, on),
                        "proof": {**out.proof.dict(), "setup": out.result.setup, "check": out.result.check, "evidence": out.result.evidence, "seconds": out.seconds, "tokens": out.tokens}}  # fmt: skip
            else:
                row["reason"] = out.result.reason
    elif row["status"] != "repaired" and not row["reason"]:
        missing = [f"{m}:{n}" for (m, n), move in moves.items() if not move]
        row["reason"] = f"No certain new home was found for {', '.join(missing)}." if missing else "Moving the imports did not make the code run."

    told = store.one("select 1 from deliveries d join repairs r on r.id=d.repair where d.person=? and r.answer=? and r.after_release=?", answer["person"], answer["id"], version)
    choice = decide(status="broken", repaired=row["status"] == "repaired", answered=day, today=release.today, thread_open=bool(answer["thread_open"]), told_before=bool(told), stays_on_old=bool(answer["stays_on_old"]))
    row["id"] = store.write(
        "insert into repairs(answer,before_release,after_release,method,status,code,message,reason,proof,steps,action,action_reason,at) values(?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "on conflict(answer,after_release) do update set method=excluded.method,status=excluded.status,code=excluded.code,message=excluded.message,reason=excluded.reason,proof=excluded.proof,steps=excluded.steps,action=excluded.action,action_reason=excluded.action_reason,at=excluded.at where approval='waiting'",
        answer["id"], release.before.version, version, row["method"], row["status"], row["code"], row["message"], row["reason"], json.dumps(row["proof"]), json.dumps(row["steps"]), choice.action, choice.reason, now(),
    )  # fmt: skip
    store.event("repair", f"{row['status']} by {row['method']}; {choice.action}: {choice.reason}", answer["id"])
    return row | {"action": choice.action, "action_reason": choice.reason}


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
    by_url = {c["url"]: (t, c) for t in threads for c in t["comments"]["nodes"]}
    for row in rows:
        thread, comment = by_url[row["url"]]
        is_open = not row["closed"] or date.fromisoformat(row["closed"]) >= today
        store.add_answer(id=row["id"], source="history", person=row["person"], question=f"{thread['title']}\n\n{clean(thread['body'])}", body=clean(comment["body"]),
                         answered=row["date"], release=release, check_kind="imports", check={"imports": row["imports"]}, thread_open=is_open, url=row["url"])  # fmt: skip
    return len(rows)
