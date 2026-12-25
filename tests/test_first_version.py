"""CHANGELOG.md promises that a ledger made by version 0.1.0 opens in this one. The tables below are the ones that 0.1.0 made."""
import json
import sqlite3

from fastapi.testclient import TestClient

from putright import web
from putright.store import Store

TABLES = """
create table answers(id text primary key, source text not null, person text not null, question text not null, body text not null, answered text not null, release text not null, check_kind text not null,
  check_data text not null, thread_open integer not null, url text, stays_on_old integer not null default 0, status text not null default 'confirmed', original_body text, original_release text, closed text);
create table results(id integer primary key, answer text not null references answers(id), release text not null, verdict text not null, detail text not null, at text not null);
create table repairs(id integer primary key, answer text not null references answers(id), before_release text not null, after_release text not null, method text not null, status text not null,
  code text not null default '', message text not null default '', reason text not null default '', proof text not null default '{}', steps text not null default '[]', action text not null default '',
  action_reason text not null default '', approval text not null default 'waiting', at text not null, unique(answer, after_release));
create table deliveries(id integer primary key, repair integer not null unique references repairs(id), person text not null, message text not null, sent text not null, seen text, reply text, collected text);
create table events(id integer primary key, at text not null, kind text not null, answer text, text text not null);
create table settings(key text primary key, value text not null);
"""
WAS, NOW = ({"page": "Limits", "under": "Pulls", "text": f"The Free plan allows {n} pulls per hour."} for n in (40, 100))
SAID, NEW = WAS["text"], NOW["text"]


def test_a_ledger_of_the_first_version_opens_and_goes_on(tmp_path, monkeypatch):
    with sqlite3.connect(tmp_path / "old.db") as db:
        db.executescript(TABLES)
        db.executemany("insert into settings values(?,?)", [("library", "demo"), ("release", "2026.12.23"), ("release_before", "2025.1.21")])
        check = {"own_day": "fine", "lines": [WAS], "standing": "fine", "why": "", "before_the_pages": False, "unchecked": [], "parts": [], "rest": ""}
        proof = {"seconds": 0, "tokens": 0, "was": [WAS], "kind": "pages", "release": "2026.12.23", "lines": [NOW], "still_true": False, "changed": "", "unchecked": [], "evals": []}
        for n, approval in ((1, "approved"), (2, "waiting"), (3, "waiting")):
            db.execute("insert into answers values(?,'file',?,'How many pulls are free?',?,'2026-12-20','2025.1.21','pages',?,1,null,0,?,null,null,null)", (f"a{n}", f"visitor-{n}", SAID, json.dumps(check), "corrected" if n == 1 else "broken"))
            db.execute("insert into results(answer,release,verdict,detail,at) values(?,'2026.12.23','broken',?,'2026-12-23T23:02:04+00:00')", (f"a{n}", json.dumps({"gone": [], "lines": [WAS]})))
            db.execute("insert into repairs(answer,before_release,after_release,method,status,code,message,proof,action,approval,at) values(?,'2025.1.21','2026.12.23','agent','repaired',?,?,?,'tell',?,'2026-12-23T23:03:58+00:00')",
                       (f"a{n}", NEW, f"On 20 December 2026 I gave you an answer that is out of date.\n\n{NEW}", json.dumps(proof), approval))  # fmt: skip
        db.execute("insert into deliveries(repair,person,message,sent) values(1,'visitor-1','Not so.','2026-12-23T23:10:00+00:00')")
    db.close()
    app = web.create(tmp_path / "old.db", library="demo", history=False)
    columns = lambda store: {t: {c["name"] for c in store.rows(f"pragma table_info({t})")} for t in ("answers", "results", "repairs", "deliveries", "events", "settings")}  # noqa: E731
    assert columns(app.state.store) == columns(Store(":memory:"))
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    with TestClient(app, headers={"x-desk-key": app.state.desk_key, "x-bot-key": app.state.bot_key}) as client:
        for path in ("/", "/desk", "/record", "/api/desk", "/api/record", "/api/lessons", "/api/outbox.csv", "/api/objections", "/api/answer/a1", "/api/answer/a2", "/api/twins/2"):
            assert client.get(path).status_code == 200, path
        assert client.post("/api/approve/2", json={}).status_code == 200 and client.post("/api/decline/3", json={}).status_code == 200
        rows = app.state.store.rows("select approval from repairs order by id")
        assert [r["approval"] for r in rows][:2] == ["approved", "approved"] and rows[2]["approval"] != "waiting"
        assert {"visitor-1", "visitor-2"} <= {c["person"] for c in client.get("/api/corrections").json()}
