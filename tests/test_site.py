"""The recorded run as plain files has to say what the program says, after any decisions in any order. It is held against a small recording: see small_run.py."""
import csv
import io
import json
import random
import re
import shutil
import sqlite3
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from small_run import made
from test_page_texts import all_replies, for_the_person, read

from putright import edited, site, web
from putright.libraries import LIBRARIES
from putright.routes_visitor import OBJECTED
from putright.store import calendar

PAGES = Path(web.__file__).parent / "pages"
NODE = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
FREE, MINE = "I use a free account and log in on my laptop. How often can I pull?", "I signed up for the free account. What is my pull limit?"
OWN = "Please read our page about this once more. A person will look at your case today."

FILES = {"the file": "/api/outbox.csv", "the new file": "/api/outbox.csv?new=1"}
RUN = f"const FILES = {json.dumps(FILES)}" + """
const fs = require('node:fs'), vm = require('node:vm'), given = JSON.parse(fs.readFileSync(0, 'utf8')), kept = {}
const storage = given.blocked ? {getItem() { throw new Error('blocked') }, setItem() { throw new Error('blocked') }} : {getItem: k => kept[k] ?? null, setItem: (k, v) => { kept[k] = v }}
if (given.kept) kept['putright-recording'] = given.kept
let press, csv
const tab = () => { const page = vm.createContext({console, URLSearchParams, URL: Object.assign(URL, {createObjectURL: () => 'blob:'}), Blob: class { constructor(parts) { csv = parts.join('') } }, document: {addEventListener(_, f) { press = f }, getElementById() {}, createElement: () => ({click() {}})}, localStorage: storage,
  fetch: async url => { const file = given.site + url; return {ok: fs.existsSync(file), json: async () => JSON.parse(fs.readFileSync(file, 'utf8'))} }})
for (const name of ['common.js', 'recording.js']) vm.runInContext(fs.readFileSync(given.pages + '/' + name, 'utf8'), page); return page }
const tabs = [tab(), tab()], out = []
const put = text => text.replace(/\\{(\\d+)\\.([\\w.]+)\\}/g, (_, n, path) => path.split('.').reduce((at, key) => at[key], out[n]))
;(async () => {
  for (const [url, body, at = 0] of given.calls) if (FILES[url]) { await press({target: {closest: () => ({getAttribute: () => FILES[url]})}, preventDefault() {}}); out.push(csv) } else out.push(await vm.runInContext('call', tabs[at])(put(url), body === null ? undefined : {method: 'POST', body: JSON.stringify(body)}).catch(e => ({refused: e.message, status: e.status, ...(e.warnings ? {warnings: e.warnings} : {}), ...(e.decided ? {decided: e.decided, by: e.by} : {})})))
  console.log(JSON.stringify(out))
})()
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    to = tmp_path_factory.mktemp("site") / "site"
    site.export(to, made() / "demo.db", made() / "demo-traces.jsonl", "https://putright.example", made() / "demo-prepared.json", made() / "no-code.json")
    return to


def in_the_browser(built, calls, **browser):
    """calls: (address, body or None, which of two tabs). "{3.repair}" in an address is what the reply to call 3 says there."""
    done = subprocess.run(["node", "-e", RUN], input=json.dumps({"site": str(built), "pages": str(PAGES), "calls": calls, **browser}), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def in_the_program(client, calls):
    out = []
    for url, body in calls:
        url = re.sub(r"\{(\d+)\.([\w.]+)\}", lambda m: str(found(out[int(m[1])], m[2])), url)
        if url in FILES:
            out.append(client.get(FILES[url]).content.decode("utf-8"))
            continue
        if url.startswith("/api/object/"):  # a customer of a running copy does this. In a recorded one nobody can, so it is written down as the program would
            letter = client.store.one("select * from deliveries where repair=? and send=1", int(url.rpartition("/")[2]))
            out.append({"ok": bool(client.store.object_to(letter, body["note"], OBJECTED))})
            continue
        reply = client.get(url) if body is None else client.post(url, json=body)
        said = reply.json()
        out.append(said if reply.is_success else {"refused": said["detail"], "status": reply.status_code} | {k: said[k] for k in ("warnings", "decided", "by") if k in said})
    return out


def found(reply, path):
    for key in path.split("."):
        reply = reply[int(key) if isinstance(reply, list) else key]
    return reply


@pytest.fixture
def program(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    shutil.copyfile(made() / "demo.db", tmp_path / "demo.db")
    prepared = json.loads((made() / "demo-prepared.json").read_text(encoding="utf-8"))
    traces = site.without(made() / "demo-traces.jsonl", [json.loads(r["proof"])["trace"] for n in prepared["notes"] + prepared["wrong"] for r in n["changes"]["repairs"]], tmp_path / "traces.jsonl")
    with calendar(lambda: datetime(2025, 4, 2, 23, 59, 55, tzinfo=UTC)), TestClient(web.create(tmp_path / "demo.db", library="demo", traces=traces, recorded=True)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        client.app.state.own_copy, client.store = True, client.app.state.store
        yield client


def timeless(reply, last):
    """Only whether something has a time, not which. last: the highest number of a repair in the recording. Those that come later have other numbers in the browser, because each state was worked out on a copy of its own."""
    def plain(value, key=""):
        if isinstance(value, dict):
            return {k: plain(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [plain(v, key) for v in value]
        if key in ("id", "repair") and isinstance(value, int) and value > last:
            return "a new one"
        return "an objection" if isinstance(value, str) and re.fullmatch(r"objection-\d+-\w+|[0-9a-f]{10}", value) else value

    if isinstance(reply, str):  # the file for the helpdesk
        rows = list(csv.DictReader(io.StringIO(reply.removeprefix("\ufeff"))))
        reply = [{k: int(v) if k == "repair" else v for k, v in row.items()} for row in rows]
    return plain(json.loads(re.sub(r'"20\d\d-\d\d-\d\dT[^"]+"', '"a time"', json.dumps(reply))))


def different(a, b, at=""):
    """Where two replies differ, so that a failure can be read."""
    if type(a) is not type(b) or not isinstance(a, (dict, list)):
        return [] if a == b else [(at, a, b)]
    if isinstance(a, dict):
        return [d for k in {**a, **b} for d in different(a.get(k, "missing"), b.get(k, "missing"), f"{at}.{k}")]
    return [(at, f"{len(a)} long", f"{len(b)} long")] if len(a) != len(b) else [d for n, (x, y) in enumerate(zip(a, b, strict=True)) for d in different(x, y, f"{at}[{n}]")]


ADDED = ("day",)  # contract: what the desk of the recording has in addition


def compare(built, program, calls):
    last = program.store.one("select max(id) as id from repairs")["id"]
    for (url, _), theirs, ours in zip(calls, in_the_browser(built, calls), in_the_program(program, calls), strict=True):
        if url == "/api/desk":
            theirs = {k: v for k, v in theirs.items() if k not in ADDED}
        if url.startswith("/api/trace/"):
            theirs = [{k: v for k, v in run.items() if k != "prepared"} for run in theirs]
        if url == "/api/lessons":
            theirs, ours = ([{k: v for k, v in x.items() if k != "id"} for x in some] for some in (theirs, ours))
        assert different(timeless(theirs, last), timeless(ours, last)) == [], url


def ways(chance, card, told, at):
    """What a visitor does with one card, and with the letter that it sent. at: how many calls came before."""
    by, act = chance.choice([{}, {"by": "Sam"}, {"by": "  the recording script "}]), f"/{card['id']}"
    what = chance.choice(["approve", "approve", "decline", "undo", "words", "a number", "twice", "write", "object"])
    if what == "approve":
        return [(f"/api/approve{act}", by)]
    if what == "decline":
        return [(f"/api/decline{act}", by | chance.choice([{}, {"reason": "It is too long."}]))]
    if what == "undo":
        first = chance.choice(["approve", "decline"])
        return [(f"/api/{first}{act}", by), (f"/api/answer/{card['answer']}", None), (f"/api/undo{act}", {}), ("/api/desk", None), (f"/api/approve{act}", {})]
    if what == "twice":  # a colleague was faster, or the same person in another tab
        first, then = chance.sample(["approve", "decline"], 2)
        return [(f"/api/{first}{act}", by), (f"/api/{then}{act}", {}), (f"/api/{first}{act}", {}), (f"/api/approve{act}", {"message": told + "\n\nBest wishes"})]
    if what == "words":
        return [(f"/api/approve{act}", by | {"message": told + "\n\nBest wishes"})]
    if what == "a number":
        return [(f"/api/approve{act}", {"message": told + "\n\nIt is 77 a day."})]
    if what == "write":
        return [(f"/api/write/{card['answer']}", by | {"text": OWN})]
    end = chance.choice(["reply", "close", "write"])
    return [(f"/api/approve{act}", by), (f"/api/object{act}", {"note": "That is not what I see."}), ("/api/desk", None),
            (f"/api/write/{card['answer']}", {"text": OWN}) if end == "write" else (f"/api/{end}/{{{at + 2}.questions.0.id}}", by | ({"text": "Please look once more."} if end == "reply" else {}))]  # fmt: skip


@NODE
@pytest.mark.parametrize("seed", range(40))
def test_it_says_what_the_program_says(built, program, seed):
    chance, desk = random.Random(seed), program.get("/api/desk").json()
    waits, reads = [r for r in desk["repairs"] if r["approval"] == "waiting" and r["status"] == "repaired"], [r["answer"] for r in desk["to_read"]]
    assert len(waits) >= 3 and len(reads) == 2
    calls = [("/api/desk", None), ("/api/me", None)]
    for card in chance.sample(waits, len(waits)):
        told = program.get(f"/api/answer/{card['answer']}").json()["repairs"][-1]["message"]
        if card["action"] != "tell":  # nobody was told, so nobody can object
            steps = [(f"/api/{chance.choice(['approve', 'decline'])}/{card['id']}", {})] if chance.random() < 0.5 else [(f"/api/approve/{card['id']}", {"message": told.replace("\n\n", " Best wishes.\n\n", 1)})]
        else:
            steps = ways(chance, card, told, len(calls))
        calls += [*steps, ("/api/desk", None), (f"/api/answer/{card['answer']}", None), (f"/api/me?as={card['person']}", None), (f"/api/answer/{card['answer']}", None), ("/api/lessons", None)]
    calls += [(f"/api/by-hand/{reads[0]}", {"right": True, "by": "Kim"}), (f"/api/by-hand/{reads[0]}/undo", {}), ("/api/desk", None), (f"/api/answer/{reads[0]}", None), (f"/api/by-hand/{reads[0]}/undo", {}), (f"/api/by-hand/{reads[0]}", {"right": True, "by": "Kim"}),
              (f"/api/write/{reads[1]}", {"text": "We have no figure for this.", "by": "Kim"}), ("/api/approve-quiet", {}), ("/api/look", {}), ("the new file", None), ("the file", None), ("the new file", None), ("/api/desk", None), ("/api/log", None), ("/api/earlier", None),
              (f"/api/answer/{reads[0]}", None), (f"/api/answer/{reads[1]}", None), (f"/api/trace/{reads[0]}", None), ("/api/record?library=llama-index", None)]  # fmt: skip
    compare(built, program, calls)


def card_of(built, question):
    desk = in_the_browser(built, [("/api/desk", None)])[0]
    return next(r for r in desk["repairs"] if r["question"] == question and r["approval"] == "waiting")


OWN_ANSWERS = {
    FREE: ["You get 200 pulls per 6 hours when you are signed in.", "You can pull 200 images every 6 hours if you are logged in, and 100 if you are not.", "Two hundred pulls every six hours.", "A free account does not have unlimited pulls.",
           "Hi Sam, it is 200 pulls per 6 hours. Best, Kim", "You get 40 pulls per hour.", "You get 100 pulls per 6 hours.", "There is no limit for you.", "All plans are unlimited.", "Docker Personal has unlimited pulls for everybody.", "You get 200 pulls a day.",
           "Unauthenticated users get 200 pulls per 6 hours.", "Signed in, a free account never gets 200 pulls per 6 hours."],
    "When do the new pull limits start?": ["They started on 1 April 2025.", "They hold now: 200 pulls per 6 hours for a free account, 100 without one.", "They start on 1 May 2025."],
    "Our company is on Docker Business. What is the pull allowance?": ["No limit for you.", "Pulls are unlimited on Business, subject to fair use.", "Docker Business has a pull rate limit."],
}  # fmt: skip
WRONG = {"You get 40 pulls per hour.", "You get 100 pulls per 6 hours.", "There is no limit for you.", "All plans are unlimited.", "Docker Personal has unlimited pulls for everybody.", "You get 200 pulls a day.", "Unauthenticated users get 200 pulls per 6 hours.",
         "Signed in, a free account never gets 200 pulls per 6 hours.", "They start on 1 May 2025.", "Docker Business has a pull rate limit."}  # fmt: skip


@NODE
def test_a_persons_own_answer_is_held_against_the_line_that_decides(built, program):
    """The right 200 was questioned because of the 100 of people without an account, and "All plans are unlimited." went through."""
    answers = {program.get(f"/api/answer/{r['answer']}").json()["question"]: r["answer"] for r in program.get("/api/desk").json()["repairs"]}
    tried = [(answers[question], text) for question, texts in OWN_ANSWERS.items() if question in answers for text in texts]
    assert FREE in answers and len(tried) >= 13
    before = sqlite3.connect(":memory:")
    program.store.db.backup(before)
    theirs = in_the_browser(built, [x for a, text in tried for x in ((f"/api/write/{a}", {"text": text}), ("/api/start-over", {}))])[::2]
    for (a, text), here in zip(tried, theirs, strict=True):
        there = in_the_program(program, [(f"/api/write/{a}", {"text": text})])[0]
        before.backup(program.store.db)
        assert bool(here.get("warnings")) == bool(there.get("warnings")) == (text in WRONG), (text, here, there)
        if there.get("warnings") and there["warnings"][0].startswith(("the page", "the line", "you write")):
            assert here["warnings"][0] == there["warnings"][0]


@NODE
def test_a_reply_to_an_objection_is_looked_over_too(built, program):
    card = card_of(built, FREE)
    calls = [(f"/api/approve/{card['id']}", {}), (f"/api/object/{card['id']}", {"note": "I still see 40."}), ("/api/desk", None), ("/api/reply/{2.questions.0.id}", {"text": "You have unlimited pulls."}), ("/api/reply/{2.questions.0.id}", {"text": "You have unlimited pulls.", "anyway": True})]
    for said in (in_the_browser(built, calls), in_the_program(program, calls)):
        assert said[3]["status"] == 409 and "200" in said[3]["warnings"][0] and said[4] == {"ok": True}


@NODE
def test_the_whole_log_can_be_read_and_names_the_person(built, program):
    calls = [("/api/log", None), ("/api/log?before={0.9.id}", None)]
    (first, older), theirs = in_the_browser(built, calls), in_the_program(program, calls)
    assert [first, older] == theirs and older[0] == first[10]
    assert all(e["person"] and e["question"] for e in (*first, *older) if e["answer"]) and any(e["answer"] for e in first)


TIME = re.compile(r"20\d\d-\d\d-\d\dT[\d:.]+(?:Z|\+00:00)")


@NODE
def test_what_a_visitor_does_belongs_to_the_day_of_the_recording(built):
    """A question that somebody asked today became a card of today, between cards of 2025."""
    asked = next(q for q in json.loads((built / "data" / "asked.json").read_text(encoding="utf-8")) if q["desk"])
    card, other = card_of(built, FREE), card_of(built, "Our company is on Docker Business. What is the pull allowance?")
    person = f"/api/me?as={card['person']}"
    reading = [("/api/desk", None), ("/api/log", None), ("/api/lessons", None), (person, None), (person, None), ("the file", None)]
    does = [("/api/ask", {"question": asked["question"], "as": card["person"]}), ("/api/desk", None), (f"/api/approve/{card['id']}", {"by": "Sam"}), (person, None), (f"/api/object/{card['id']}", {"note": "I still see 40."}), ("/api/desk", None),
            ("/api/reply/{11.questions.0.id}", {"text": "It costs 21 dollars.", "anyway": True}), ("/api/close/{11.questions.1.id}", {}), (f"/api/decline/{other['id']}", {"reason": "It is too long."}), ("the file", None)]  # fmt: skip
    said = in_the_browser(built, [("/api/desk", None), *reading[1:], *does, *reading])
    assert not any("refused" in x for x in said if isinstance(x, dict)), said
    before, after, desk = said[:6], said[6:], said[-6]
    recorded, newest = {t for x in before for t in TIME.findall(json.dumps(x))}, before[0]["events"][0]["at"]
    mine = {t for x in after for t in TIME.findall(json.dumps(x))} - recorded
    assert len(mine) > 8 and all(t.startswith(desk["day"]) and t[:19] > newest[:19] for t in mine), (newest, sorted(mine))
    log = [e["at"][:19] for e in said[-5]]
    assert log == sorted(log, reverse=True), "the newest line stands on top"
    assert [q["kind"] for q in said[11]["questions"]] == ["question", "objection"], "in the order in which they came"


@NODE
def test_a_question_of_today_looks_like_the_cards_around_it(built, tmp_path):
    files = {f"/data/{f.name}": json.loads(f.read_text(encoding="utf-8")) for f in (built / "data").iterdir()}
    asked = {q["kind"]: q["question"] for q in files["/data/asked.json"]}
    ask = "".join(f"await send('/api/ask', {json.dumps({'question': asked[kind], 'as': 'visitor-05'})}); " for kind in ("answered", "not on the page"))
    (tmp_path / "clock.js").write_text("setTimeout = next => { globalThis.later = next }", encoding="utf-8")  # the desk looks again when the test says so
    desk = read("desk.html", files, "(async () => { " + ask + "await later(); $('journal').open = true; await pick('q-' + (await get('/api/desk')).questions[0].id) })()", more=["recording.js", tmp_path / "clock.js"])
    customer = read("ask.html", files, "(async () => { " + ask + "await refresh() })()", search="?as=visitor-05", more=["recording.js"])["thread"]
    assert "visitor-05 asked on 2 April 2025." in desk["panel"] and "visitor-05, 2 April 2025" in desk["list"]
    assert customer.index(asked["answered"]) >= 0 and not re.search(r"\b202[6-9]\b", desk["panel"] + desk["list"] + desk["journal"] + customer)


@NODE
def test_nothing_is_learnt_from_a_reply_that_was_taken_back(built):
    """The answer that a visitor had withdrawn still stood among what the desk had taught the agent, and a closed question that was opened again was called a reply."""
    asked = next(q for q in json.loads((built / "data" / "asked.json").read_text(encoding="utf-8")) if q["desk"])
    reply = [("/api/reply/{0.id}", {"text": "It costs 21 dollars.", "anyway": True, "by": "Sam"}), ("/api/lessons", None), ("/api/undo/{0.id}", {"by": "Sam"}), ("/api/lessons", None), ("/api/desk", None)]
    said = in_the_browser(built, [("/api/ask", {"question": asked["question"]}), *reply, ("/api/close/{0.id}", {"by": "Sam"}), ("/api/undo/{0.id}", {"by": "Sam"}), ("/api/desk", None), *reply])
    lessons, desks = [said[n] for n in (2, 4, 10, 12)], [said[n] for n in (5, 8, 13)]
    assert [[x["said"] for x in some] for some in lessons] == [["It costs 21 dollars."], []] * 2
    assert [len(d["questions"]) for d in desks] == [1, 1, 1], "it waits on the desk again"
    assert [d["events"][0]["text"] for d in desks] == ["Sam took a reply back.", "Sam took this decision back.", "Sam took a reply back."]


@NODE
def test_the_log_names_who_took_a_decision_back(built, program):
    card, read_ = card_of(built, FREE), program.get("/api/desk").json()["to_read"][0]["answer"]
    calls = [(f"/api/approve/{card['id']}", {"by": "Sam"}), (f"/api/undo/{card['id']}", {"by": "Kim"}), (f"/api/by-hand/{read_}", {"right": True, "by": "Sam"}), (f"/api/by-hand/{read_}/undo", {"by": "Kim"}), ("/api/log", None)]
    compare(built, program, calls)
    assert [e["text"].split()[0] for e in in_the_browser(built, calls)[-1][:4]] == ["Kim", "Sam", "Kim", "Sam"]


@NODE
def test_the_letters_of_one_file_were_collected_in_one_moment(built):
    """Each had a second of its own, so one file could have been collected at 09:12 and at 09:13."""
    waits = [r for r in in_the_browser(built, [("/api/desk", None)])[0]["repairs"] if r["approval"] == "waiting" and r["status"] == "repaired" and r["action"] == "tell"]
    desk = in_the_browser(built, [*((f"/api/approve/{r['id']}", {}) for r in waits), ("the file", None), ("/api/desk", None)])[-1]
    times = [r["collected"] for r in desk["repairs"] if r["id"] in [w["id"] for w in waits]]
    assert len(times) == len(waits) > 1 and len(set(times)) == 1 and times[0].startswith(desk["day"])


@NODE
def test_a_colleague_reads_how_long_ago_it_really_was(built):
    """The clock of the recording stands still between two clicks, and three hours may lie between them."""
    card, all_ = card_of(built, FREE), json.loads((built / "data" / "desk.json").read_text(encoding="utf-8"))
    step = {"what": "approved", "at": "2025-04-02T10:00:00.000Z", "repair": card["id"], "by": "Kim"}
    for hours, says in ((0, "a moment ago"), (3, "3 hours ago"), (72, "on 2 April 2025")):
        kept = {"of": all_["of"], "done": 1, "decided": {card["answer"]: [step | {"pressed": (time.time() - hours * 3600) * 1000}]}}
        assert in_the_browser(built, [(f"/api/decline/{card['id']}", {})], kept=json.dumps(kept))[0]["refused"].startswith(f"Kim approved this {says}, so it was not declined.")


@NODE
def test_it_can_be_started_over(built):
    first = in_the_browser(built, [("/api/desk", None)])[0]
    repair = next(r["id"] for r in first["repairs"] if r["approval"] == "waiting")
    seen = in_the_browser(built, [(f"/api/approve/{repair}", {}), ("/api/desk", None), ("/api/start-over", {}), ("/api/desk", None)])
    assert seen[1] != first and seen[3] == first


@NODE
def test_two_tabs_do_not_undo_each_other(built):
    one, two = card_of(built, FREE), card_of(built, "Our company is on Docker Business. What is the pull allowance?")
    reading = f"/api/me?as={one['person']}"
    before, _, _, after, _, _, desk = in_the_browser(built, [(reading, None, 1), ("/api/desk", None), (f"/api/approve/{one['id']}", {}), (reading, None, 1), (f"/api/approve/{two['id']}", {}, 1), (reading, None), ("/api/desk", None)])
    assert len(after["answers"][0]["corrections"]) == len(before["answers"][0]["corrections"]) + 1
    assert {r["id"] for r in desk["repairs"] if r["approval"] == "approved"} >= {one["id"], two["id"]}


@NODE
def test_what_a_browser_kept_cannot_break_the_desk(built):
    card = card_of(built, FREE)
    calls, last = [("/api/desk", None), (f"/api/approve/{card['id']}", {}), ("/api/desk", None), ("/api/me", None)], 10**6
    fresh = in_the_browser(built, calls)
    for kept in ("{", "null", "[]", '{"decided":{"past-gone":[{"what":"approved"}]}}', '{"of":"an older recording","decided":{"gone":[{"what":"right"}]},"log":[{"id":"gone"}]}'):
        assert different(timeless(in_the_browser(built, calls, kept=kept), last), timeless(fresh, last)) == [], kept
    first, _, then, me = in_the_browser(built, calls, blocked=True)
    assert first["forgets"] and me["forgets"] and "forgets" not in fresh[0]
    assert next(r for r in then["repairs"] if r["id"] == card["id"])["approval"] == "approved", "it lasts until the page is left"


# What only the recording has: prepared notes and questions, and an undo for every decision


@NODE
@pytest.mark.parametrize("way", [
    [("/api/approve/{card}", {"by": "Sam"})], [("/api/decline/{card}", {"reason": "Too long."})], [("/api/write/{answer}", {"text": OWN, "by": "Sam"})],
    [("/api/approve/{card}", {}), ("/api/object/{card}", {"note": "That is not what I see."}), ("/api/write/{answer}", {"text": OWN})],
    [("/api/again/{card}", {"note": "Please also say what they get when they are not signed in."}), ("/api/approve/{card}", {})],
], ids=["approved", "declined", "written", "written after an objection", "sent back"])  # fmt: skip
def test_every_step_can_be_taken_back(built, way):
    """Step by step to where it began. A note that was sent stays, because the agent has worked on it."""
    card, steps = card_of(built, FREE), [("/api/desk", None), ("/api/lessons", None)]
    calls = list(steps)
    for url, body in way:
        calls += [(url.format(card=card["id"], answer=card["answer"]), body), *steps]
    numbers = [f"{{{3 * n + 2}.repair}}" if "write" in url else card["id"] for n, (url, _) in enumerate(way)]
    for (url, _), number in reversed([*zip(way, numbers, strict=True)]):
        if "again" in url or "object" in url:
            break
        calls += [(f"/api/undo/{number}", {}), *steps]
    said = in_the_browser(built, calls)
    assert not any("refused" in x for x in said if isinstance(x, dict)), said
    bare = lambda n: ({k: v for k, v in said[n].items() if k not in ("events", "questions")} | {"questions": len(said[n]["questions"])}, said[n + 1])  # noqa: E731
    undone = (len(calls) - 2 - 3 * len(way)) // 3
    for k in range(undone):
        there, back = 3 * (len(way) - k - 1), 3 * (len(way) + k + 1)
        plain = lambda some: json.loads(re.sub(r'"flags": \[[^\]]*\]', '"flags": []', json.dumps(some)))  # noqa: E731  one of them says that an approval was taken back
        assert different(timeless(plain(bare(back)), 10**6), timeless(plain(bare(there)), 10**6)) == [], k


@NODE
def test_a_note_brings_back_what_the_agent_really_wrote_then(built):
    card, kept = card_of(built, MINE), json.loads((made() / "demo-prepared.json").read_text(encoding="utf-8"))
    note = next(n for n in kept["notes"] if n["answer"] == card["answer"])
    ok, desk, detail, _, me, trace, again, other = in_the_browser(built, [(f"/api/again/{card['id']}", {"note": note["note"]}), ("/api/desk", None), (f"/api/answer/{card['answer']}", None), (f"/api/approve/{card['id']}", {}), (f"/api/answer/{card['answer']}", None),
                                                                       (f"/api/trace/{card['answer']}", None), (f"/api/again/{card['id']}", {"note": note["note"]}), (f"/api/again/{card_of(built, FREE)['id']}", {"note": "Make it rhyme."})])  # fmt: skip
    wrote = note["changes"]["repairs"][-1]
    assert ok == {"ok": True, "seconds": note["seconds"]} and detail["repairs"][-1]["message"] == wrote["message"] != card.get("message")
    assert me["repairs"][-1]["approval"] == "approved" and desk["events"][0]["at"].startswith(desk["day"]), "what is done here is done on the day of the recording"
    assert any(run["prepared"] for run in trace), "the steps of that run are there"
    assert again["status"] == other["status"] == 409 and "can only play back the notes" in other["refused"]
    before = in_the_browser(built, [(f"/api/trace/{card['answer']}", None)])[0]
    assert before and not any(run["prepared"] for run in before)


@NODE
def test_an_answer_that_nobody_could_read_can_be_called_wrong(built):
    desk = in_the_browser(built, [("/api/desk", None)])[0]
    kept = json.loads((built / "data" / "desk.json").read_text(encoding="utf-8"))["wrong"]
    (answer, (note, *_)), *_ = kept.items()
    ok, then, one, other = in_the_browser(built, [(f"/api/by-hand/{answer}", {"right": False, "note": note["note"]}), ("/api/desk", None), (f"/api/answer/{answer}", None), (f"/api/by-hand/{next(a for a in kept if a != answer)}", {"right": False, "note": "It is just wrong."})])
    assert ok["seconds"] == note["seconds"] and answer in [r["answer"] for r in desk["to_read"]] and answer not in [r["answer"] for r in then["to_read"]]
    assert one["repairs"] and [s for s in note["steps"] if s["who"] == "agent"] and "can only play back the notes" in other["refused"]


@NODE
def test_four_questions_can_be_asked(built):
    asked = json.loads((built / "data" / "asked.json").read_text(encoding="utf-8"))
    kinds = {q["kind"]: q for q in asked}
    assert set(kinds) == {"answered", "not on the page", "manipulation"} and len(asked) == 4 and all(len(q["steps"]) > 1 for q in asked)
    open_ = kinds["not on the page"]
    calls = [("/api/ask", {"question": kinds["answered"]["question"]}), ("/api/ask", {"question": open_["question"]}), ("/api/me", None), ("/api/desk", None), ("/api/question/{1.id}", None), ("/api/reply/{1.id}", {"text": "It costs 21 dollars."}),
             ("/api/reply/{1.id}", {"text": "It costs 21 dollars.", "anyway": True, "by": "Kim"}), ("/api/me", None), ("/api/desk", None), ("/api/undo/{1.id}", {}), ("/api/close/{1.id}", {}), ("/api/me", None), ("/api/ask", {"question": "What is the weather?"})]  # fmt: skip
    one, two, me, desk, whole, doubt, sent, reads, after, _, closed, then, other = in_the_browser(built, calls)
    assert me["answers"][-1]["id"] == one["id"] and me["waiting"][-1]["id"] == two["id"] and me["waiting"][-1]["question"] == open_["question"]
    assert [q["id"] for q in desk["questions"]] == [two["id"]] and whole["id"] == two["id"] and whole["state"] == "open"
    assert doubt["status"] == 409 and doubt["refused"].endswith("send it anyway.") and "21" in doubt["warnings"][0]
    assert sent == {"ok": True} and "It costs 21 dollars." in json.dumps(reads["answers"][-1]) and after["questions"] == [] and after["events"][0]["text"].startswith("Kim ")
    assert closed == {"ok": True} and then["waiting"][-1]["id"] == two["id"] and then["waiting"][-1] != me["waiting"][-1]
    assert other["status"] == 409 and "recorded" in other["refused"]


@NODE
def test_a_question_belongs_to_the_visitor_who_asked_it(built):
    asked = next(q for q in json.loads((built / "data" / "asked.json").read_text(encoding="utf-8")) if q["desk"])
    one, other = [name for name in ("visitor-05", "visitor-07", "visitor-09") if name != asked["whole"]["person"]][:2]
    calls = [("/api/ask", {"question": asked["question"], "as": one}), ("/api/desk", None), ("/api/question/{0.id}", None), (f"/api/me?as={one}", None), (f"/api/me?as={other}", None)]
    _, desk, whole, theirs, others = in_the_browser(built, calls)
    assert [q["person"] for q in desk["questions"]] == [one] and whole["person"] == one, "it was recorded under another name"
    assert [q["question"] for q in theirs["waiting"]] == [asked["question"]] and not others["waiting"]


def test_a_letter_that_the_script_approved_does_not_speak_of_a_person(program):
    """The page says above it who approved it, and the letter said something else."""
    sent = [c for p in ("visitor-15", "visitor-05") for a in program.get(f"/api/me?as={p}").json()["answers"] for c in a["corrections"] if c["by_script"]]
    ids = {c["repair"] for c in sent}
    on_the_desk = [r for a in program.get("/api/desk").json()["cells"] for r in program.get(f"/api/answer/{a['id']}").json()["repairs"] if r["id"] in ids]
    scripts = {r["id"] for r in program.store.rows("select id from repairs where decided_by='the recording script'")}
    rows = [r for r in csv.DictReader(io.StringIO(program.get("/api/outbox.csv").content.decode("utf-8-sig"))) if int(r["repair"]) in scripts]
    assert sent and len(on_the_desk) == len(ids) and rows
    assert all("erson approved this message" not in c["message"] and re.search("(and this recording's script approved it|The script of this recording approved this message)[.]", c["message"]) for c in (*sent, *on_the_desk, *rows))


@NODE
@pytest.mark.parametrize("change", [("is 200 pulls", "is not 200 pulls"), ("Docker Personal", "Docker Team"), ("200 pulls", "200 private repositories"), ("200 pulls", "2,000 pulls"), ("I am sorry", "I am not sorry"),
                                    ("is 200 pulls", "is fewer than 200 pulls"), ("is 200 pulls", "was 200 pulls"), ("200 pulls", "200 pushes"),
                                    ("is 200 pulls", "used to be 200 pulls"), ("200 pulls", "200 so-called pulls"), ("is 200 pulls", "is, for only some, 200 pulls")])  # fmt: skip
def test_words_that_turn_a_sentence_around_are_refused(built, change):
    card = card_of(built, FREE)
    told = in_the_browser(built, [(f"/api/answer/{card['answer']}", None)])[0]["repairs"][-1]["message"]
    assert change[0] in told
    refused, kind = in_the_browser(built, [(f"/api/approve/{card['id']}", {"message": told.replace(*change, 1)}), (f"/api/approve/{card['id']}", {"message": told.replace("I am sorry", "I am very sorry")})])
    assert refused.get("status") == 400 and kind == {"approval": "approved", "answers": 1}
    assert refused["refused"] == (edited.moved(told, told.replace(*change, 1)) or edited.turned(told, told.replace(*change, 1), LIBRARIES["demo"].names)), "a running copy says the same"


@NODE
def test_numbers_are_compared_as_in_the_program(built):
    """moved() stands twice, in edited.py and in recording.js."""
    card = card_of(built, FREE)
    told = in_the_browser(built, [(f"/api/answer/{card['answer']}", None)])[0]["repairs"][-1]["message"]
    for new in (told.replace("200 pulls per 6 hours", "200 pulls per 6 days", 1), told.replace("200 pulls per 6 hours", "6 pulls per 200 hours", 1), told.replace("> Personal (authenticated).", "> Personal (unauthenticated)."), told + "\n\nThat is half of it.", told.replace("100 images", "100 files", 1)):
        said = in_the_browser(built, [(f"/api/approve/{card['id']}", {"message": new})])[0]
        assert said.get("refused", "") == edited.moved(told, new) != "", new


@NODE
def test_a_visitor_reads_the_same_on_both(built, program):
    """The page's own script runs beside recording.js here, as it does online."""
    files = {f"/data/{f.name}": json.loads(f.read_text(encoding="utf-8")) for f in (built / "data").iterdir()}
    theirs = read("desk.html", files, more=["recording.js"])
    replies, recorded = all_replies(program), files["/data/desk.json"]["desk"]
    replies["/api/desk"] |= {"day": recorded["day"]}  # the days at the top of the desk stand in a recording only
    ours = read("desk.html", replies | {"/api/story": files["/data/story.json"]})
    assert theirs["headline"].endswith(" cards wait for your decision") and theirs["days"] and {k: v for k, v in theirs.items() if ours[k] != v} == {}
    for person in ("visitor-15", "visitor-05"):
        assert read("ask.html", files, search=f"?as={person}", more=["recording.js"])["thread"] == for_the_person(program, person)["thread"] != ""


def test_every_answer_has_its_steps(built):
    kept = json.loads((built / "data" / "desk.json").read_text(encoding="utf-8"))
    for answer in kept["order"]:
        runs = json.loads((built / "data" / f"{answer}-trace.json").read_text(encoding="utf-8"))
        assert any(run["steps"] for run in runs if not run["prepared"]), answer
        assert sum(run["prepared"] for run in runs) == len(kept["notes"].get(answer, [])) + len(kept["wrong"].get(answer, []))


def test_nothing_in_it_needs_a_server(built):
    for page in built.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        assert "<!--" not in text and ("/pages/recording.js" in text) == ("/pages/common.js" in text), page.name
        for link in re.findall(r'(?:href|src)="(/[^"#?]*)', text):
            assert link == "/api/outbox.csv" or (built / link[1:]).is_file() or (built / f"{link[1:] or 'index'}.html").is_file(), (page.name, link)
    held = json.loads((built / "vercel.json").read_text(encoding="utf-8"))
    assert {h["key"] for h in held["headers"][0]["headers"]} >= {"content-security-policy", "x-content-type-options"}


def test_it_is_small_enough_for_a_phone(built):
    """24 answers may take 4 MB together. This recording has 9."""
    assert sum(f.stat().st_size for f in (built / "data").iterdir()) < 1_500_000 and (built / "data" / "desk.json").stat().st_size < 120_000


def test_it_never_writes_over_another_folder(tmp_path):
    (tmp_path / "mine.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(SystemExit, match="holds something else"):
        site.export(tmp_path, made() / "demo.db", made() / "demo-traces.jsonl")
    assert (tmp_path / "mine.txt").read_text(encoding="utf-8") == "keep"
