"""The recorded run as plain files, for any web host: the same pages, and the decisions stay in the visitor's browser.

What the program would answer after each possible decision is worked out here, by the program itself. pages/recording.js only picks the right one.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

from .libraries import LIBRARIES
from .record import RECORDS
from .store import Store, told
from .story import still_there, tell
from .web import HEADERS, PAGES, create

NAMES = {"/": "index", "/desk": "desk", "/record": "record", "/connect": "connect", "/read": "read", "/watch": "watch"}
LATER = "2026.12.23"  # the live pages as they were read again after the recording
NOW = "@now"  # stands where the program would write the time of the click


def _after(what: str, folder: Path, ledger: Path, traces: Path, decide) -> dict[str, dict]:
    """{answer: what the program says about it} once `decide` has been done to every answer that allows it."""
    from fastapi.testclient import TestClient

    shutil.copyfile(ledger, folder / f"{what}.db")
    app = create(folder / f"{what}.db", library="demo", traces=traces, recorded=True)
    app.state.own_copy = True
    store = app.state.store
    with TestClient(app) as client:
        client.headers["x-desk-key"] = app.state.desk_key
        ask = lambda path: client.get(path).raise_for_status().json()  # noqa: E731
        first, decided = ask("/api/desk"), {}
        old, last = {row["sent"] for row in store.rows("select sent from deliveries")}, store.one("select max(id) as id from events")["id"]
        sent = store.one("select coalesce(max(id),0) as id from deliveries")["id"]
        for cell in first["cells"]:
            decided[cell["id"]] = decide(client, cell["id"], first) if decide else True
        desk, out = ask("/api/desk"), {}
        rows = store.outbox()
        for cell in desk["cells"]:
            if not decided[cell["id"]]:
                continue
            detail = ask(f"/api/answer/{cell['id']}")
            out[cell["id"]] = {"cell": cell, "rows": [{k: v for k, v in r.items() if k != "who"} for r in desk["repairs"] if r["answer"] == cell["id"]], "read": [r for r in desk["to_read"] if r["answer"] == cell["id"]],
                               "file": [{k: v for k, v in r.items() if k != "proof"} for r in rows if r["answer"] == cell["id"]], "detail": detail, "mine": ask(f"/api/me?as={detail['person']}")["answers"],
                               "log": [told(e) for e in store.rows("select * from events where answer=? and id>?", cell["id"], last)],
                               "sent": bool(store.one("select 1 from deliveries d join repairs r on r.id=d.repair where r.answer=? and d.id>?", cell["id"], sent))}  # fmt: skip
        fresh = {row["sent"] for row in store.rows("select sent from deliveries")} - old | {row["at"] for row in store.rows("select at from events where id>?", last)}
        base = {"desk": {k: v for k, v in desk.items() if k not in ("cells", "repairs", "to_read")}, "me": {k: v for k, v in ask("/api/me").items() if k not in ("answers", "who")}, "first": ask("/api/me")["who"], "reading": [r["answer"] for r in desk["to_read"]], "number": sent,
                "records": {name: ask(f"/api/record?library={name}") for name in RECORDS}, "traces": {a: ask(f"/api/trace/{a}") for a in out}} if not decide else {}  # fmt: skip
        pages = {name: found.text for path, name in NAMES.items() if (found := client.get(path)).is_success} if not decide else {}
    store.db.close()
    text = json.dumps(out, ensure_ascii=False)
    for moment in fresh:
        text = text.replace(json.dumps(moment), json.dumps(NOW))
    return {"answers": json.loads(text), **base, "pages": pages}


def _waiting(first: dict, answer: str) -> dict | None:
    return next((r for r in first["repairs"] if r["answer"] == answer and r["approval"] == "waiting"), None)


def _decision(name: str):
    def decide(client, answer: str, first: dict) -> bool:
        repair = _waiting(first, answer)
        return bool(repair) and client.post(f"/api/{name}/{repair['id']}", json={}).raise_for_status().is_success

    return decide


def _right(client, answer: str, first: dict) -> bool:
    return any(r["answer"] == answer for r in first["to_read"]) and client.post(f"/api/by-hand/{answer}", json={"right": True}).raise_for_status().is_success


def export(to: Path, ledger: Path, traces: Path, address: str = "") -> int:
    """Write the site into an empty or an older folder of this kind. Gives the number of files."""
    if to.exists() and any(to.iterdir()) and not (to / "data" / "desk.json").is_file():
        raise SystemExit(f"{to} holds something else. Name a new folder.")
    with tempfile.TemporaryDirectory(prefix="putright-site-", ignore_cleanup_errors=True) as work:
        states = {what: _after(what, Path(work), ledger, traces, decide) for what, decide in (("waiting", None), ("approved", _decision("approve")), ("declined", _decision("decline")), ("right", _right))}
    base, store = states["waiting"], Store(ledger)
    recording = json.loads(store.get("recording") or "{}")
    base["desk"] |= {"day": LIBRARIES["demo"].releases[store.get("release")], "still": recording.get("later", {}).get("holds", {})}
    story = tell(store, traces, LIBRARIES["demo"])
    store.db.close()
    shutil.rmtree(to, ignore_errors=True)
    shutil.copytree(PAGES, to / "pages", ignore=shutil.ignore_patterns("*.html", "llms.txt"))
    shutil.copyfile(PAGES / "llms.txt", to / "llms.txt")
    data = to / "data"
    data.mkdir()

    def put(name: str, value: object) -> None:
        (data / name).write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")

    small = {answer: {what: {k: v for k, v in s["answers"][answer].items() if k not in ("detail", "mine")} for what, s in states.items() if answer in s["answers"]} for answer in base["answers"]}
    of = hashlib.sha256(json.dumps(states["waiting"]["answers"], sort_keys=True).encode()).hexdigest()[:12]  # decisions belong to one recording
    put("desk.json", {"of": of, "desk": base["desk"], "me": base["me"], "order": list(base["answers"]), "states": small, "people": {a["detail"]["person"]: answer for answer, a in base["answers"].items()}, "first": base["first"], "reading": base["reading"], "number": base["number"]})
    for answer in base["answers"]:
        put(f"{answer}.json", {what: {k: s["answers"][answer][k] for k in ("detail", "mine")} for what, s in states.items() if answer in s["answers"]})
        put(f"{answer}-trace.json", base["traces"][answer])
    put("story.json", story)
    for name, found in base["records"].items():
        put(f"record-{name}.json", found)
    for name, text in base["pages"].items():
        text = text.replace('<script src="/pages/common.js"></script>', '<script src="/pages/common.js"></script>\n<script src="/pages/recording.js"></script>')
        if address:
            text = re.sub(r'(<meta property="og:image" content=")', rf"\g<1>{address.rstrip('/')}", text)
        (to / f"{name}.html").write_text(text, encoding="utf-8", newline="\n")
    headers = [{"key": k, "value": v} for k, v in HEADERS.items() if k != "cache-control"]
    (to / "vercel.json").write_text(json.dumps({"cleanUrls": True, "trailingSlash": False, "headers": [{"source": "/(.*)", "headers": headers}]}, indent=1), encoding="utf-8", newline="\n")
    return sum(f.is_file() for f in to.rglob("*"))
