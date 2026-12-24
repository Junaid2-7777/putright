"""The recorded run as plain files has to say what the program says, after any decisions in any order."""
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_page_texts import for_the_person, on_the_desk, read

from putright import site, web

ROOT = Path(web.__file__).parents[2]
PAGES = Path(web.__file__).parent / "pages"
LEDGER, TRACES = ROOT / "data" / "demo.db", ROOT / "data" / "demo-traces.jsonl"

RUN = """
const fs = require('node:fs'), vm = require('node:vm'), given = JSON.parse(fs.readFileSync(0, 'utf8')), kept = {}
const storage = given.blocked ? {getItem() { throw new Error('blocked') }, setItem() { throw new Error('blocked') }} : {getItem: k => kept[k] ?? null, setItem: (k, v) => { kept[k] = v }}
if (given.kept) kept['putright-recording'] = given.kept
const tab = () => { const page = vm.createContext({console, URLSearchParams, URL, Blob, document: {addEventListener() {}, getElementById() {}, createElement() {}}, localStorage: storage,
  fetch: async url => { const file = given.site + url; return {ok: fs.existsSync(file), json: async () => JSON.parse(fs.readFileSync(file, 'utf8'))} }})
for (const name of ['common.js', 'recording.js']) vm.runInContext(fs.readFileSync(given.pages + '/' + name, 'utf8'), page); return page }
const tabs = [tab(), tab()]
;(async () => {
  const out = []
  for (const [url, body, at = 0] of given.calls) out.push(await vm.runInContext('call', tabs[at])(url, body === null ? undefined : {method: 'POST', body: JSON.stringify(body)}).catch(e => ({refused: e.message})))
  console.log(JSON.stringify(out))
})()
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    to = tmp_path_factory.mktemp("site") / "site"
    site.export(to, LEDGER, TRACES, "https://putright.example")
    return to


def in_the_browser(built, calls, **browser):
    done = subprocess.run(["node", "-e", RUN], input=json.dumps({"site": str(built), "pages": str(PAGES), "calls": calls, **browser}), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def timeless(reply):
    """Only whether something has a time, not which."""
    return json.loads(re.sub(r'"20\d\d-\d\d-\d\dT[^"]+"', '"a time"', json.dumps(reply)))


def different(a, b, at=""):
    """Where two replies differ, so that a failure can be read."""
    if type(a) is not type(b) or not isinstance(a, (dict, list)):
        return [] if a == b else [(at, a, b)]
    if isinstance(a, dict):
        return [d for k in {**a, **b} for d in different(a.get(k, "missing"), b.get(k, "missing"), f"{at}.{k}")]
    return [(at, f"{len(a)} long", f"{len(b)} long")] if len(a) != len(b) else [d for n, (x, y) in enumerate(zip(a, b, strict=True)) for d in different(x, y, f"{at}[{n}]")]


@pytest.fixture
def program(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    shutil.copyfile(LEDGER, tmp_path / "demo.db")
    with TestClient(web.create(tmp_path / "demo.db", library="demo", traces=TRACES, recorded=True)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        client.app.state.own_copy = True
        yield client


def ask(client, url, body):
    reply = client.get(url) if body is None else client.post(url, json=body)
    return reply.json() if reply.is_success else {"refused": reply.json()["detail"]}


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("seed", range(6))
def test_it_says_what_the_program_says(built, program, seed):
    chance, desk = random.Random(seed), program.get("/api/desk").json()
    waits, read, people = [r for r in desk["repairs"] if r["approval"] == "waiting"], [r["answer"] for r in desk["to_read"]], [p["person"] for p in program.get("/api/me").json()["people"]]
    calls = [("/api/desk", None), ("/api/me", None)]
    for r in chance.sample(waits, 12):
        what = chance.choice(["approve", "approve", "decline", "decline and undo", "approve and undo", "other words", "another number", "another figure"])
        words = program.get(f"/api/answer/{r['answer']}").json()["repairs"][-1]["message"]
        if what in ("approve", "decline"):
            calls.append((f"/api/{what}/{r['id']}", {}))
        elif what.endswith("and undo"):
            calls += [(f"/api/{what.split()[0]}/{r['id']}", {}), (f"/api/answer/{r['answer']}", None), (f"/api/me?as={r['person']}", None), (f"/api/undo/{r['id']}", {})]
        elif what == "another figure":
            calls.append((f"/api/approve/{r['id']}", {"message": words.replace("\n\n", "\n\nIt is unlimited.\n\n", 1).replace(" per 6 hours", " per hour", 1)}))
        else:
            calls.append((f"/api/approve/{r['id']}", {"message": words + ("\n\nBest wishes" if what == "other words" else "\n\nIt is 77 a day.")}))
        calls += [("/api/desk", None), (f"/api/answer/{r['answer']}", None), (f"/api/me?as={r['person']}", None), (f"/api/answer/{r['answer']}", None)]
        if chance.random() < 0.3:
            calls.append((f"/api/me?as={chance.choice(people)}", None))
    calls += [(f"/api/by-hand/{read[0]}", {"right": True}), (f"/api/by-hand/{read[1]}", {"right": False, "note": "It is wrong."}), ("/api/approve-quiet", {}), ("/api/look", {}), ("/api/desk", None), (f"/api/answer/{read[0]}", None), (f"/api/trace/{read[0]}", None), ("/api/record?library=llama-index", None)]
    for (url, body), theirs in zip(calls, in_the_browser(built, calls), strict=True):
        ours = ask(program, url, body)
        assert different(timeless(theirs), timeless(ours)) == [], url


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_it_can_be_started_over(built):
    first = in_the_browser(built, [("/api/desk", None)])[0]
    repair = next(r["id"] for r in first["repairs"] if r["approval"] == "waiting")
    seen = in_the_browser(built, [(f"/api/approve/{repair}", {}), ("/api/desk", None), ("/api/start-over", {}), ("/api/desk", None)])
    assert seen[1] != first and seen[3] == first


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_two_tabs_do_not_undo_each_other(built):
    first = in_the_browser(built, [("/api/desk", None)])[0]
    one, two = [r for r in first["repairs"] if r["approval"] == "waiting" and r["status"] == "repaired" and r["action"] == "tell"][:2]
    reading = f"/api/me?as={one['person']}"
    before, _, _, after, _, _, desk = in_the_browser(built, [(reading, None, 1), ("/api/desk", None), (f"/api/approve/{one['id']}", {}), (reading, None, 1), (f"/api/approve/{two['id']}", {}, 1), (reading, None), ("/api/desk", None)])
    assert [len(x["answers"][0]["corrections"]) for x in (before, after)] == [0, 1]
    assert {r["id"] for r in desk["repairs"] if r["approval"] == "approved"} >= {one["id"], two["id"]}


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_what_a_browser_kept_cannot_break_the_desk(built):
    calls = [("/api/desk", None), ("/api/approve/12", {}), ("/api/desk", None), ("/api/me", None)]
    fresh = in_the_browser(built, calls)
    for kept in ("{", "null", '{"decided":{"past-2add2755af7e":{"what":"approved"}}}', '{"of":"an older recording","decided":{"gone":{"what":"right"}},"past":[{"id":"gone","what":"right"}]}'):
        assert different(timeless(in_the_browser(built, calls, kept=kept)), timeless(fresh)) == [], kept
    first, _, then, me = in_the_browser(built, calls, blocked=True)
    assert first["forgets"] and me["forgets"] and "forgets" not in fresh[0]
    assert next(r for r in then["repairs"] if r["id"] == 12)["approval"] == "approved", "it lasts until the page is left"
    seen = read("desk.html", {f"/data/{f.name}": json.loads(f.read_text(encoding="utf-8")) for f in (built / "data").iterdir()}, more=["recording.js"])
    assert "keeps no data" not in seen["recorded"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_a_visitor_reads_the_same_on_both(built, program):
    """The page's own script runs beside recording.js here, as it does online."""
    files = {f"/data/{f.name}": json.loads(f.read_text(encoding="utf-8")) for f in (built / "data").iterdir()}
    theirs = read("desk.html", files, more=["recording.js"])
    program.post("/api/start-over")
    ours = on_the_desk(program)
    assert theirs["headline"].endswith(" cards wait for your decision") and {k: v for k, v in theirs.items() if ours[k] != v} == {}
    for person in ("visitor-15", "visitor-01"):
        assert read("ask.html", files, search=f"?as={person}", more=["recording.js"])["thread"] == for_the_person(program, person)["thread"] != ""


def test_nothing_in_it_needs_a_server(built):
    for page in built.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "<!--" not in text and ("/pages/recording.js" in text) == ("/pages/common.js" in text), page.name
        for link in re.findall(r'(?:href|src)="(/[^"#?]*)', text):
            assert link == "/api/outbox.csv" or (built / link[1:]).is_file() or (built / f"{link[1:] or 'index'}.html").is_file(), (page.name, link)
    held = json.loads((built / "vercel.json").read_text(encoding="utf-8"))
    assert {h["key"] for h in held["headers"][0]["headers"]} >= {"content-security-policy", "x-content-type-options"}


def test_it_never_writes_over_another_folder(tmp_path):
    (tmp_path / "mine.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(SystemExit, match="holds something else"):
        site.export(tmp_path, LEDGER, TRACES)
    assert (tmp_path / "mine.txt").read_text(encoding="utf-8") == "keep"
