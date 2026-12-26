"""Everything about one person is deleted from a ledger, because they asked for it. What cannot be reached from here is named.
What stays is the day, and a mark made of their name, so that the same file does not bring them back: see _mark()."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from pathlib import Path

from .store import Store, today
from .tracing import WRITING, rotated

NOBODYS = "nobody knows whose"
ELSEWHERE = """Not deleted, because it is not on this ledger:
  the file you loaded with --answers, and what your bot or your helpdesk keeps
  what your model provider, Future AGI's dashboard and TrajectDB hold of earlier runs. E-mail addresses, phone numbers and order numbers were hidden there, and the other words of a question were not"""


def _mark(store: Store, person: str) -> str:
    """Kept in place of the name, so that the same file does not bring this person back. Nobody can read the name out of it without this ledger."""
    if (salt := store.get("forget_salt", None)) is None:  # who was forgotten before there was one has a mark without it, and stays forgotten
        store.put("forget_salt", salt := "" if store.one("select 1 from settings where key like 'forgotten %'") else secrets.token_hex(16))
    return f"forgotten {hashlib.sha256(f'{salt} {person}'.encode()).hexdigest()}"


def was_forgotten(store: Store, person: str, day: str) -> bool:
    """Was this answer given before the person asked to be forgotten? What they ask later is new."""
    return bool(store.one("select 1 from settings where key like 'forgotten %'")) and day <= (store.get(_mark(store, person)) or "")


def answers_of(store: Store, person: str) -> list[str]:
    return [r["id"] for r in store.rows("select id from answers where person=? union select id from questions where person=?", person, person)]


def _out_of_others(db: sqlite3.Connection) -> None:
    """What the desk decided about this person's answers was given to the agent for the answers of others, and a copy stands beside those."""
    learned = {r["id"] for r in db.execute("select id from lessons where answer in (select id from leaving)")}

    def without(text: str) -> str:
        found = json.loads(text)
        if isinstance(found.get("answer"), dict) and isinstance(found.get("repair"), dict):  # how both stood before an approval
            found["answer"]["check_data"], found["repair"]["proof"] = without(found["answer"]["check_data"]), without(found["repair"]["proof"])
        elif found.get("lessons"):
            found["lessons"] = [x for x in found["lessons"] if x["id"] not in learned]
        return json.dumps(found)

    for table, key, column in (("answers", "id", "check_data"), ("repairs", "id", "proof"), ("before_approval", "repair", "kept")) if learned else ():
        for row in db.execute(f"select {key} as id, {column} as text from {table} where instr({column}, 'lessons')").fetchall():
            db.execute(f"update {table} set {column}=? where {key}=?", (without(row["text"]), row["id"]))


def forget(store: Store, person: str) -> dict[str, int]:
    """How many rows went from each table. All of it happens, or nothing."""
    theirs, mark, gone = answers_of(store, person), _mark(store, person), {}
    if not theirs:
        return {}
    with store.lock, store.db as db:
        db.execute("create temp table if not exists leaving(id text primary key)")
        db.execute("delete from leaving")
        db.executemany("insert into leaving values(?)", [(i,) for i in theirs])
        repairs = [r["id"] for r in db.execute("select id from repairs where answer in (select id from leaving)")]
        for repair in repairs:  # others who got the same answer keep their repair, and the first of them speaks for the rest now
            if left := db.execute("select min(id) as id from repairs where same_as=? and answer not in (select id from leaving)", (repair,)).fetchone()["id"]:
                db.execute("update repairs set same_as=? where same_as=?", (left, repair))
                db.execute("update repairs set same_as=null where id=?", (left,))
            for table in ("before_approval", "deliveries", "files"):
                gone[table] = gone.get(table, 0) + db.execute(f"delete from {table} where repair=?", (repair,)).rowcount
        db.executemany("delete from settings where key=?", [(f"again {r}",) for r in repairs] + [(f"report {i}",) for i in theirs])
        _out_of_others(db)
        db.execute("update answers set check_data=json_remove(check_data, '$.read_with') where json_extract(check_data, '$.read_with') in (select id from leaving)")
        db.execute("""update before_approval set kept=json_set(kept, '$.answer.check_data', json_remove(json_extract(kept, '$.answer.check_data'), '$.read_with'))
          where json_extract(json_extract(kept, '$.answer.check_data'), '$.read_with') in (select id from leaving)""")
        gone["questions"] = db.execute("delete from questions where id in (select id from leaving) or answer in (select id from leaving)").rowcount
        for table in ("repairs", "results", "lessons", "readings", "events"):
            gone[table] = db.execute(f"delete from {table} where answer in (select id from leaving)").rowcount
        gone["answers"] = db.execute("delete from answers where id in (select id from leaving)").rowcount
        db.execute("insert into settings values(?,?) on conflict(key) do update set value=excluded.value", (mark, today().isoformat()))
    store.db.execute("vacuum")  # else the words stay readable in the empty parts of the file
    return {table: count for table, count in gone.items() if count}


def _step(line: str) -> tuple[str, str]:
    """The run that a line of a trace file belongs to, and the answer it was about. A line may be half written, because the power went. What it says of itself is read all the same."""
    try:
        step = json.loads(line)
        return step["context"]["trace_id"], step.get("attributes", {}).get("session.id", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        said = [re.search(rf'"{name}": "([^"]*)"', line) for name in ("trace_id", "session.id")]
        return said[0][1] if said[0] else NOBODYS, said[1][1] if said[1] else ""


def forget_runs(traces: Path, answers: list[str]) -> int:
    """The agent runs about these answers, in the trace files on this computer, also in the older ones. A run may begin in one file and end in the next. Returns how many steps went.
    If nobody can tell whose half a line is, it goes as well: it is of no use, and it may hold their words."""
    with WRITING:  # an agent may be at work for somebody else, and its steps go into the same file
        return _forget_runs(traces, answers)


def _forget_runs(traces: Path, answers: list[str]) -> int:
    files, theirs, gone = [f for f in (*rotated(traces), traces) if f.exists()], set(answers), 0
    steps = lambda file: (line for line in file if line.strip())  # noqa: E731
    if not theirs:
        return 0
    runs = {NOBODYS}
    for path in files:
        with path.open(encoding="utf-8", errors="replace", newline="\n") as file:
            runs |= {run for run, answer in map(_step, steps(file)) if answer in theirs}
    for path in files:
        with path.open(encoding="utf-8", errors="replace", newline="\n") as file:
            sorted_out = [(line, _step(line)[0] in runs) for line in steps(file)]
        if went := sum(theirs_too for _, theirs_too in sorted_out):
            path.write_text("".join(line for line, theirs_too in sorted_out if not theirs_too), encoding="utf-8", newline="\n")
            gone += went
    return gone
