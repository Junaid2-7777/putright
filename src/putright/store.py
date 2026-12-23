"""The ledger: every answer, the check that proves it, and everything that happened to it afterwards."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, date, datetime
from pathlib import Path

from packaging.version import Version

from .fact_gate import numbers

SCHEMA = """
create table if not exists answers(
  id text primary key, source text not null, person text not null, question text not null, body text not null, answered text not null,
  release text not null, check_kind text not null, check_data text not null, thread_open integer not null, url text,
  stays_on_old integer not null default 0, status text not null default 'confirmed', original_body text, original_release text, closed text);
create table if not exists results(
  id integer primary key, answer text not null references answers(id), release text not null, verdict text not null, detail text not null, at text not null);
create table if not exists repairs(
  id integer primary key, answer text not null references answers(id), before_release text not null, after_release text not null,
  method text not null, status text not null, code text not null default '', message text not null default '', reason text not null default '',
  proof text not null default '{}', steps text not null default '[]', action text not null default '', action_reason text not null default '',
  approval text not null default 'waiting', at text not null, unique(answer, after_release));
create table if not exists deliveries(
  id integer primary key, repair integer not null unique references repairs(id), person text not null, message text not null, sent text not null, seen text, reply text);
create table if not exists events(id integer primary key, at text not null, kind text not null, answer text, text text not null);
create table if not exists settings(key text primary key, value text not null);
"""


def today() -> date:
    return datetime.now(UTC).date()


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma foreign_keys = on")
        self.db.executescript(SCHEMA)
        if "closed" not in {c["name"] for c in self.db.execute("pragma table_info(answers)")}:  # a ledger from before this was kept
            self.db.execute("alter table answers add column closed text")

    def write(self, sql: str, *args) -> int:
        with self.lock, self.db:
            return self.db.execute(sql, args).lastrowid or 0

    def rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        return next(iter(self.rows(sql, *args)), None)

    def event(self, kind: str, text: str, answer: str | None = None) -> None:
        self.write("insert into events(at,kind,answer,text) values(?,?,?,?)", now(), kind, answer, text)

    def get(self, key: str, default: str = "") -> str:
        row = self.one("select value from settings where key=?", key)
        return row["value"] if row else default

    def put(self, key: str, value: str) -> None:
        self.write("insert into settings values(?,?) on conflict(key) do update set value=excluded.value", key, value)

    def add_answer(self, *, id: str, source: str, person: str, question: str, body: str, answered: str, release: str, check_kind: str,
                   check: dict, thread_open: bool, url: str | None = None, status: str = "confirmed", closed: str | None = None) -> None:  # fmt: skip
        self.write("insert or replace into answers(id,source,person,question,body,answered,release,check_kind,check_data,thread_open,url,status,closed) values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   id, source, person, question, body, answered, release, check_kind, json.dumps(check), int(thread_open), url, status, closed)  # fmt: skip

    def approve(self, repair: int, message: str | None = None) -> dict:
        """The only way anything reaches a person. One delivery per repair, however often the button is pressed."""
        with self.lock, self.db:
            row = self.db.execute("select r.*, a.person, a.source, a.stays_on_old, a.release as now_on, a.original_body is not null as mended from repairs r join answers a on a.id=r.answer where r.id=?", (repair,)).fetchone()
            if row is None:
                raise KeyError(repair)
            if row["status"] not in ("repaired", "taken back"):
                raise ValueError("only a proven repair can be approved, or taking the answer back")
            if row["approval"] == "waiting" and row["mended"] and Version(row["after_release"]) < Version(row["now_on"]):
                raise ValueError(f"this answer was already corrected for a later release, {row['now_on']}")
            if row["approval"] != "waiting":
                return dict(row)
            text = message if message is not None else row["message"]
            if row["code"] not in text.replace("\r\n", "\n"):
                raise ValueError(f"The wording may be changed, but the {'lines from the page must stay exactly as they were published' if 'lines' in json.loads(row['proof']) else 'code must stay exactly as it was proven'}.")
            if message is not None and message.replace("\r\n", "\n") != row["message"] and (extra := numbers(message) - numbers(row["message"])) and "lines" in json.loads(row["proof"]):
                raise ValueError(f"{', '.join(sorted(extra))} stands neither in the checked answer nor in the lines from the page.")
            self.db.execute("update repairs set approval='approved', message=? where id=?", (text, repair))
            self.db.execute("update answers set status='corrected', original_body=coalesce(original_body, body), original_release=coalesce(original_release, release), body=?, release=? where id=?", (text, row["after_release"], row["answer"]))
            # The proof becomes the answer's new check, so the next release tests the correction and not the answer it replaced.
            proof = json.loads(row["proof"])
            if "check" in proof:
                self.db.execute("update answers set check_kind='proof', check_data=? where id=?", (json.dumps({"code": row["code"], "setup": proof["setup"], "check": proof["check"], "added": proof.get("added") or []}), row["answer"]))
            elif "lines" in proof:
                self.db.execute("update answers set check_kind='pages', check_data=? where id=?", (json.dumps({"lines": proof.get("watched", proof["lines"])} | {k: proof[k] for k in ("taken_back", "parts", "unchecked") if proof.get(k)}), row["answer"]))
            elif "imports" in proof:
                self.db.execute("update answers set check_kind='imports', check_data=? where id=?", (json.dumps({"imports": proof["imports"]}), row["answer"]))
            if row["action"] == "tell" and row["source"] != "history" and not row["stays_on_old"]:
                self.db.execute("insert or ignore into deliveries(repair,person,message,sent) values(?,?,?,?)", (repair, row["person"], text, now()))
            self.db.execute("insert into events(at,kind,answer,text) values(?,?,?,?)", (now(), "approved", row["answer"], "A person approved the correction."))
            return dict(self.db.execute("select * from repairs where id=?", (repair,)).fetchone())

    def decline(self, repair: int) -> None:
        self.write("update repairs set approval='declined' where id=? and approval='waiting'", repair)

    def outbox(self) -> list[dict]:
        """Approved corrections for people this program has no page for. The desk hands them over as a file."""
        return self.rows("select d.id as number, d.person, a.question, d.message, d.sent as approved, r.id as repair from deliveries d join repairs r on r.id=d.repair join answers a on a.id=r.answer where a.source='file' order by d.id")

    def inbox(self, person: str) -> list[dict]:
        return self.rows("select d.*, r.answer from deliveries d join repairs r on r.id=d.repair where d.person=? order by d.id", person)

    def seen(self, delivery: int, person: str) -> None:
        self.write("update deliveries set seen=? where id=? and person=? and seen is null", now(), delivery, person)
