"""What the pages say, read off the real pages: their own scripts run in Node.js over what the program answers. Every sentence has to be true in the state it stands in."""
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_handover import asked, desk, folder, given, load, mine, page, quiet, report, stands_on  # noqa: F401  (the service and its stand-ins)
from test_races import Ready, a_repair, broken_on, client, stored, visitor

from putright import engine, facts, routes_desk, tie, web
from putright.letters import SENT
from putright.libraries import Library

HERE, PAGES = Path(__file__).parent, Path(web.__file__).parent / "pages"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


NAV = "<nav>" + "".join(f'<a href="{to}"></a>' for to in ("/", "/watch", "/desk", "/try", "/record", "/connect")) + "</nav>"  # what web.py writes there


def read(name, replies, then="", search="", more=(), path="/", fails=False):
    """{id: what can be read there}, and what `then` gave. fails: the page may report an error to the console, because that is what is tested. The scripts run in the order of the page, and `more` stands behind common.js as in the recording."""
    html, scripts = (PAGES / name).read_text(encoding="utf-8").replace("<!--top-->", NAV), []
    for file, text in re.findall(r'(?s)<script(?: src="/pages/([\w.]+)")?>(.*?)</script>', html):
        scripts += [(PAGES / script).read_text(encoding="utf-8") for script in ((file, *more) if file == "common.js" else (file,))] if file else [text]
    found = subprocess.run(["node", str(HERE / "browser.js")], input=json.dumps({"html": html, "scripts": scripts, "replies": replies, "then": then, "search": search, "path": path}), capture_output=True, text=True, encoding="utf-8")
    assert found.returncode == 0 and (fails or not found.stderr), found.stderr[-1500:]
    out = json.loads(found.stdout)
    return out["text"] | {"value": out["value"], "sent": [[url, json.loads(body or "{}")] for url, body in out["sent"]]}


def all_replies(client):
    """Whatever the desk may ask for in the state it is in."""
    seen = client.get("/api/desk").json()
    asks = ["/api/lessons", *(f"/api/answer/{c['id']}" for c in seen["cells"]), *(f"/api/question/{q['id']}" for q in seen["questions"]), *(f"/api/twins/{r['id']}" for r in seen["repairs"] if r["answers"] > 1)]
    return {"/api/desk": seen} | {ask: found.json() for ask in asks if (found := client.get(ask)).status_code == 200}


def on_the_desk(client, open_answer="", then="", **changed):
    """The desk as it opens, or with this card open, or after `then` ran in it."""
    replies = all_replies(client)
    replies["/api/desk"] |= changed
    return read("desk.html", replies, then or (f"pick({json.dumps(open_answer)})" if open_answer else ""))


def states(client):
    """What became of every answer, on the day view of the version in use."""
    seen = on_the_desk(client, then=f"openDay({json.dumps(client.get('/api/desk').json()['release'])})")
    return re.sub(r"\s+", " ", seen["legend"])


def for_the_person(client, who=""):
    search = f"?as={who}" if who else ""
    me = client.get(f"/api/me{search}").json()
    return read("ask.html", {f"/api/me{search}": me} | ({"/api/desk": client.get("/api/desk").json()} if me["recorded"] else {}), search=search)


@pytest.fixture
def demo(monkeypatch, tmp_path):
    """The recorded run, as `putright demo` opens it."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    data = Path(web.__file__).parents[2] / "data"
    shutil.copyfile(data / "demo.db", tmp_path / "demo.db")
    with TestClient(web.create(tmp_path / "demo.db", library="demo", recorded=True)) as client:
        client.headers["x-desk-key"] = client.app.state.desk_key
        client.app.state.own_copy = True
        yield client


def every_word(client, answer):
    """The card with everything on it unfolded."""
    return re.sub(r"\s+", " ", on_the_desk(client, then=f"(async () => {{ await pick({json.dumps(answer)}); for (const d of $('panel').querySelectorAll('details')) d.open = true }})()")["panel"])


def waits(client, status="repaired", action="tell"):
    """A card of this kind that waits, whoever it is about: the run is recorded anew from time to time."""
    return next(r for r in client.get("/api/desk").json()["repairs"] if (r["approval"], r["status"], r["action"]) == ("waiting", status, action))


def takes_back(client):
    """A letter that takes an answer back and waits. If the recording has none that waits, one that does gets the text of one that was sent."""
    store, waiting = client.app.state.store, waits(client)
    sent = store.one("select message, action_reason, proof, steps from repairs where status='taken back' and action='tell'")
    store.write("update repairs set status='taken back', code='', message=?, action_reason=?, proof=?, steps=? where id=?", *(sent[k] for k in ("message", "action_reason", "proof", "steps")), waiting["id"])
    return waits(client, "taken back")


def test_a_letter_that_waits_says_who_sends_it(demo):
    """The button reads "Approve this letter to 1 person", and Putright itself writes to nobody."""
    r = waits(demo)
    assert "Who sends it. Your helpdesk or your bot" in on_the_desk(demo, r["answer"])["panel"]
    approve(demo, r)
    assert "Who sends it." not in on_the_desk(demo, r["answer"])["panel"]


def scored(client, repair, *scores):
    client.app.state.store.write("update repairs set proof=json_set(proof, '$.evals', json(?)) where id=?", json.dumps(scores), repair["id"])


def approve(client, *repairs):
    for r in repairs:
        client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()


def words(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


def test_a_card_shows_what_was_said_before_its_last_correction(demo):
    twice = demo.app.state.store.one("select w.answer from repairs w join repairs a on a.answer=w.answer where w.approval='waiting' and a.approval='approved' and not coalesce(json_extract(a.proof, '$.still_true'), 0)")
    said = on_the_desk(demo, twice["answer"])["panel"]
    assert "What is stored now, corrected with the pages of " in said and "First answered on " in said


def test_the_desk_counts_decisions_and_not_corrections(demo):
    now = demo.get("/api/desk").json()
    cards, read = [r for r in now["repairs"] if r["approval"] == "waiting"], len(now["to_read"])
    letters, stuck = sum(r["action"] == "tell" for r in cards), sum(r["status"] == "needs a person" for r in cards)
    seen, silent = on_the_desk(demo), len(cards) - letters - stuck
    assert seen["headline"] == f"{len(cards) + read} cards wait for your decision"
    assert seen["under"].startswith(f"{letters} people will get a message. {silent} more change") and seen["under"].endswith(f"{read} answers are for you to read.")
    assert re.sub(r"\s+", " ", seen["piles"]).startswith(f"To send {letters} To read {read + stuck} Questions 0 Quiet {silent} Done ")
    assert states(demo).startswith(f"{len(cards) - stuck} waiting for your decision") and f"{read} for you to read" in states(demo)
    unsettled = on_the_desk(demo, next(a for a in now["to_read"] if not a["against"])["answer"])["panel"]
    assert "Why it is open. " in unsettled and "[object" not in unsettled


def test_open_answers_are_in_the_queue(demo):
    approve(demo, *(r for r in demo.get("/api/desk").json()["repairs"] if r["approval"] == "waiting" and r["status"] != "needs a person"))
    for r in demo.get("/api/desk").json()["repairs"]:
        if r["approval"] == "waiting":
            demo.post(f"/api/decline/{r['id']}").raise_for_status()
    seen, left = on_the_desk(demo), len(demo.get("/api/desk").json()["to_read"])
    assert seen["headline"] == f"{left} cards wait for your decision" and seen["under"] == f"{left} answers are for you to read."
    assert left > 1 and all(a["person"] in seen["list"] for a in demo.get("/api/desk").json()["to_read"])
    assert "waiting for your decision" not in states(demo) and " corrected" in states(demo)
    for a in demo.get("/api/desk").json()["to_read"]:
        demo.post(f"/api/by-hand/{a['answer']}", json={"right": True}).raise_for_status()
    seen = on_the_desk(demo)
    assert seen["headline"] == "Nothing waits for you" and seen["under"] == "You have decided on every correction."


@pytest.mark.parametrize(("status", "same", "before", "after"), [
    ("taken back", False, "If you approve, the old answer is taken back, and the bot has none then.", "Taken back. Nobody was messaged."),
    ("repaired", True, "The page still says it, in other lines.", "Still true. Nobody was messaged."),
    ("repaired", False, "If you approve, the stored answer is corrected.", "Corrected. Nobody was messaged."),
])  # fmt: skip
def test_the_desk_says_what_really_happened(demo, status, same, before, after):
    r = waits(demo, action="correct quietly")
    demo.app.state.store.write("update repairs set status=?, proof=json_set(proof, '$.still_true', json(?)) where id=?", status, json.dumps(same), r["id"])
    assert before in on_the_desk(demo, r["answer"])["panel"]
    approve(demo, r)
    said = on_the_desk(demo, r["answer"])
    assert after in said["panel"]
    assert (f"The answer was {after.split('.')[0].lower()} later, and they got no message about it." if after.startswith(("Taken back", "Corrected")) else "Putright found that the page still says this, so there was nothing to tell.") in for_the_person(demo, r["person"])["thread"]


def test_a_low_score_gets_no_excuse(demo):
    r = waits(demo)
    scored(demo, r, {"name": "faithfulness", "by": "Future AGI kit", "score": 0.0, "why": "0/1 claims supported, by comparing words"})
    said = every_word(demo, r["answer"])
    assert "Future AGI's kit: 0 of 1 passed" in said and "Faithfulness 0.0." in said and "This score only compares words." in said


def test_scores_of_different_judges_are_never_added_up(demo):
    r = waits(demo)
    good = [{"name": name, "by": by, "score": 1, "why": "Fine."} for name, by in (("faithfulness", "Future AGI kit"), ("message_quotes_its_proof", "Putright"), ("message_names_its_limits", "Putright"), ("stands_on_the_page", "Putright"), ("second_opinion", "Putright"))]
    scored(demo, r, *good)
    said = every_word(demo, r["answer"])
    assert "Future AGI's kit: 1 of 1 passed" in said and "Putright's own checks: 2 of 2 passed" in said
    assert "of 5 passed" not in said and "Message quotes" not in said and "Future AGI evals" not in said
    scored(demo, r, {"name": "groundedness", "by": "Future AGI", "score": 0, "why": "The page says 200."}, {"name": "second_opinion", "by": "Putright", "score": 0.5, "why": "A condition is missing."})
    said = every_word(demo, r["answer"])
    assert "Future AGI: 0 of 1 passed Groundedness 0.0. The page says 200. Putright's own checks: 0 of 1 passed Second opinion 0.5. A condition is missing." in said
    assert "Future AGI did not find it grounded, 0.0. The page says 200." in re.sub(r"\s+", " ", on_the_desk(demo, r["answer"])["panel"]), "a low score of Future AGI is in sight without a click"


def test_a_doubt_about_taking_an_answer_back_is_shown_before_the_decision(demo):
    r = takes_back(demo)
    scored(demo, r)
    assert "Future AGI gave no verdict." in on_the_desk(demo, r["answer"])["panel"], "silence is no approval, so the desk says that there was none"
    scored(demo, r, {"name": "rightly_taken_back", "by": "Future AGI", "score": 0, "why": "Future AGI finds the old answer on the page of today, so look before you send this."})
    assert "Future AGI does not agree that it had to be taken back, 0.0. Future AGI finds the old answer on the page of today, so look before you send this." in on_the_desk(demo, r["answer"])["panel"]


def test_only_a_link_that_is_not_ours_gets_a_warning(demo):
    r = takes_back(demo)
    said = every_word(demo, r["answer"])
    assert "You can look for yourself: https://docs.docker.com" in said and "Check this link" not in said
    demo.app.state.store.write("update repairs set message=replace(message, 'Please do not', 'See https://evil.example. Please do not') where id=?", r["id"])
    assert "Open it before you approve: https://evil.example" in on_the_desk(demo, r["answer"])["panel"]


def test_the_letter_of_today_links_the_page_and_the_contact_and_nothing_else(demo):
    """Both stand in the last three sentences, which are the program's own. An address in the old answer or in the new one gets no link, and the desk warns about it."""
    r, me = waits(demo), demo.get("/api/me?as=visitor-17").json()
    head = 'On 10 February 2025 I told you: "Read www.evil.example." That is out of date, and I am sorry.'
    end = f"You can look for yourself: https://docs.docker.com/docker-hub/usage/pulls/\n\n{SENT}\n\nA person can help at https://www.docker.com/support/."
    letter = lambda answer: f"{head}\n\n{answer}\n\nThe page, as it stood on 23 December 2026, says:\n\n> Pull rate limit per 6 hours: 200.\n\n{end}"  # noqa: E731
    links = lambda text: read("ask.html", {"/api/me?as=visitor-17": me}, f"[...linked(prose({json.dumps(text)}, '', 'fresh')).querySelectorAll('a')].map(a => a.href)", "?as=visitor-17")["value"]  # noqa: E731
    for answer, warned in (("It is 200 pulls per 6 hours.", "www.evil.example"), ("You can look for yourself: https://evil.example/x", "www.evil.example")):
        demo.app.state.store.write("update repairs set message=? where id=?", letter(answer), r["id"])
        assert f"Open it before you approve: {warned}" in on_the_desk(demo, r["answer"])["panel"]
        assert links(letter(answer)) == ["https://docs.docker.com/docker-hub/usage/pulls/", "https://www.docker.com/support/"]
    demo.app.state.store.write("update repairs set message=? where id=?", letter("It is 200 pulls per 6 hours.").replace("Read www.evil.example.", "It is 40."), r["id"])
    assert "Open it before you approve" not in on_the_desk(demo, r["answer"])["panel"]


def test_the_desk_names_who_saw_that_nothing_matters_to_this_person(demo):
    """Plain code had compared the two answers, and the desk said that a second model did."""
    r, model, code = waits(demo), "says that the change does not matter to this person.", "saw that the pages still say what this person was told"
    for by, says, never in (("", model, code), ("code", code, model)):
        demo.app.state.store.write("update repairs set proof=json_set(proof, '$.same_for_them', 'It still holds.', '$.same_by', ?) where id=?", by, r["id"])
        card = every_word(demo, r["answer"])
        assert says in card and never not in card


def test_our_own_addresses_can_be_clicked_and_no_others(demo):
    r = takes_back(demo)
    approve(demo, r)
    me = demo.get(f"/api/me?as={r['person']}").json()
    me["answers"][0]["body"] += "\n\nYou can look for yourself: https://evil.example/old"
    links = "[...$('thread').querySelectorAll('a')].map(a => a.href)"
    found = read("ask.html", {f"/api/me?as={r['person']}": me}, links, f"?as={r['person']}")["value"]
    assert found and all(url.startswith(("https://docs.docker.com/", "https://www.docker.com/support/")) for url in found), found


def test_a_correction_that_was_taken_back_says_so_to_the_person(demo):
    """Somebody was told of a correction. Then the pages drop that line too, and it is withdrawn without a word to them."""
    store = demo.app.state.store
    like = store.one("select * from repairs where status='taken back' and action='tell'")
    twice = store.one("select w.id, person from repairs w join repairs a on a.answer=w.answer join answers on answers.id=w.answer where w.approval='waiting' and a.approval='approved' and not coalesce(json_extract(a.proof, '$.still_true'), 0)")
    store.write("update repairs set status='taken back', code='', message=?, action='correct quietly', action_reason=?, proof=? where id=?", *(like[k] for k in ("message", "action_reason", "proof")), twice["id"])
    assert "The answer was taken back later" not in for_the_person(demo, twice["person"])["thread"]
    approve(demo, twice)
    assert "The answer was taken back later, and they got no message about it." in for_the_person(demo, twice["person"])["thread"]


def test_a_doubt_on_the_first_version_does_not_blame_the_pages(desk, monkeypatch):  # noqa: F811
    async def reading(*_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": ""}

    monkeypatch.setattr(engine, "reading", reading)
    with desk() as client:
        client.post("/api/answers", json=[given(10, name, question=f"How many exports, asks {name}?") for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(client)
        key = client.store.one("select id from answers where person='ann'")["id"]
        client.post(f"/api/by-hand/{key}", json={"right": False, "note": "It is per week."}).raise_for_status()
        for _ in range(1500):  # a busy computer is slow
            if not client.get("/api/desk").json()["work"]["again"]:
                break
            time.sleep(0.02)
        seen = on_the_desk(client)
        assert seen["headline"] == "3 cards wait for your decision" and "gone from" not in on_the_desk(client, then="openDay('2026.1.5')")["day"] and seen["under"] == "1 person will get a message. 2 answers are for you to read."


def test_a_person_with_two_answers_is_one_person(desk):  # noqa: F811
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(77), given(78)]).raise_for_status()
        quiet(client)
        seen = on_the_desk(client)
        assert "1 person will get a message." in seen["under"]


def test_the_desk_counts_everybody_behind_one_card(desk):  # noqa: F811
    """Three people have the same answer, one of them twice. A fourth asked something else."""
    with desk(on="2026.6.1") as client:
        same = [given(77, "ann", "2026-01-06"), given(77, "ann", "2026-01-07"), given(77, "bob"), given(77, "cy")]
        client.post("/api/answers", json=[*same, given(77, "dan", question="How many a day?")]).raise_for_status()
        assert len(quiet(client)["repairs"]) == 2
        seen = on_the_desk(client)
        assert seen["headline"] == "2 cards wait for your decision" and seen["under"] == "4 people will get a message."
        assert "and 3 more with the same answer" in seen["queue"]
        assert "5 of 5 stored answers were wrong from the start." in on_the_desk(client, then="openDay('2026.6.1')")["day"]


def test_the_public_page_warns_before_a_report(desk):  # noqa: F811
    for public in (False, True):
        with desk(on="2026.6.1", open_desk=public) as client:
            client.get("/api/me")
            who = hashlib.sha256(client.cookies["putright"].encode()).hexdigest()[:24]
            client.store.add_answer(id="mine", source="live", person=f"visitor-{who}", question="How many?", body="Five.", answered="2026-07-01", release="2026.6.1", check_kind="pages", check={"lines": []}, thread_open=True)
            me = client.get("/api/me").json()
            forms = "[...$('thread').querySelectorAll('form')].map(f => f.textContent).join()"
            said = read("ask.html", {"/api/me": me}, forms)["value"]
            assert ("anyone can read what you write here" in said) == public and "5 January 2026" not in said, "only versions this answer can be tested on"


def test_a_stuck_ledger_can_be_freed_on_the_desk(desk):  # noqa: F811
    """Two decisions for one answer, from a ledger that an older version of this program wrote."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        key = client.store.one("select id from answers")["id"]
        client.store.write("insert into repairs(answer,before_release,after_release,method,status,reason,action,action_reason,at) values(?,'2026.1.5','2026.1.5','none','needs a person','They wrote: no.','needs a person','','2026')", key)
        seen = on_the_desk(client, key)
        assert "Approve this letter to 1 person" in seen["panel"] and "1 person will get a message." in seen["under"]
        first = client.store.one("select id from repairs where status='repaired'")["id"]
        client.post(f"/api/approve/{first}", json={}).raise_for_status()
        seen = on_the_desk(client, key)
        assert "Close it, nothing has to change" in seen["panel"] and "Send back" not in seen["panel"], "the agent has nothing to try again here"


@pytest.fixture
def reworded(folder, monkeypatch):  # noqa: F811
    """In June the page says the same in other words, so the answer is confirmed and nobody is messaged. In September the number changes."""
    (folder / "2026-06-01" / "prices.md").write_text(page(10).replace("allows 10 exports per day", "lets you make 10 exports per day"), encoding="utf-8")
    (folder / "2026-09-01").mkdir()
    (folder / "2026-09-01" / "prices.md").write_text(page(4), encoding="utf-8")
    write = engine.correct

    async def correct(answer, check, gone, after, on, published, *more):
        if after.version != "2026.6.1":
            return await write(answer, check, gone, after, on, published, *more)
        lines = stands_on("2026.6.1")
        return {"method": "agent", "status": "repaired", "code": facts.quoted(lines), "message": facts.told(answer["body"], lines, published), "reason": "", "steps": [], "proof": {"lines": lines, "still_true": True}}

    monkeypatch.setattr(engine, "correct", correct)


def test_a_report_comes_back_into_the_queue_after_a_later_decision(desk, reworded):  # noqa: F811
    with desk() as client:
        mine(client)
        report(client, "It stops after 3 on my account.")
        load(client, "2026.6.1")
        seen = on_the_desk(client, "mine")
        assert "It stops after 3" in seen["panel"].split("Also waiting")[1], "whoever decides has to see it"
        client.post("/api/approve/2", json={}).raise_for_status()
        seen = on_the_desk(client, "mine")
        assert seen["under"].endswith("1 needs a person.") and seen["headline"] == "1 card waits for your decision" and "It stops after 3" in seen["panel"] and "Close it" in seen["panel"]
        assert "Your report went to the operator." in for_the_person(client)["thread"]
        client.post("/api/decline/1").raise_for_status()
        assert on_the_desk(client)["under"] == "You have decided on every correction."


def test_a_confirmed_answer_offers_no_report_that_would_be_refused(desk, reworded):  # noqa: F811
    with desk() as client:
        mine(client)
        assert "This is not right" in for_the_person(client)["thread"]
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        said, told = for_the_person(client)["thread"], "We have already looked into this answer on the pages of 1 June 2026."
        assert told in said and "This is not right" not in said
        assert client.post("/api/failed/mine", json={"note": "Not right."}).json()["detail"] == told


def test_a_confirmed_answer_is_not_called_a_correction_later(desk, reworded):  # noqa: F811
    with desk() as client:
        mine(client)
        load(client, "2026.6.1")
        client.post("/api/approve/1", json={}).raise_for_status()
        load(client, "2026.9.1")
        said = on_the_desk(client, "mine")["panel"]
        assert "What the bot said on 6 January 2026" in said and "corrected on" not in said


def can_only_be_declined(c, answer, repair, why):
    seen = on_the_desk(c, answer)
    assert "will be told" not in seen["under"] + seen["queue"] + seen["panel"] and "Can only be declined" in seen["queue"]
    assert why in seen["panel"] and "This one can only be declined." in seen["panel"] and "What was proposed" in seen["panel"]
    assert not any(words in seen["panel"] for words in ("Approve", "Send back", "Change the wording", "if you approve", "Not approved yet"))
    assert c.post(f"/api/approve/{repair}", json={}).json()["detail"] == f"{why} So it can only be declined."
    assert c.post("/api/approve-quiet").json() == {"approved": 0} and c.post(f"/api/again/{repair}", json={"note": "Once more."}).status_code == 409
    c.post(f"/api/decline/{repair}").raise_for_status()


def test_a_repair_about_other_pages_offers_no_approval(desk):  # noqa: F811
    """A ledger of an older version of this program may hold one."""
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10)]).raise_for_status()
        key = quiet(c)["cells"][0]["id"]
        c.store.put("release", "2026.1.5")
        can_only_be_declined(c, key, 1, "This is about the pages of 1 June 2026, and the desk works with the pages of 5 January 2026.")
        seen = on_the_desk(c, key)
        assert "Declined. Nothing was sent or changed." in seen["panel"] and "still true, nothing changed" in states(c)


def test_a_repair_for_an_older_release_than_the_approved_one_offers_no_approval(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        c.post(f"/api/approve/{a_repair(store, 'mine')}", json={}).raise_for_status()
        broken_on(store, "mine", "0.12.52")
        r = a_repair(store, "mine", release="0.12.52", method="lookup", action="correct quietly")
        can_only_be_declined(c, "mine", r, "A person has already approved a repair of this answer for a later release, 0.13.0.")
        assert "Sent. The person has not opened the page yet." in on_the_desk(c, "mine")["panel"], "the approved one is shown again"


def test_what_was_read_by_hand_stays_read_until_the_pages_say_something_new(desk, folder, monkeypatch):  # noqa: F811
    """The panel promises that. September loses a line about something else, and December has a new one about exports."""
    for day, text in (("2026-09-01", page(5).replace("\n\nAsk us for a longer trial of any plan.\n", "\n")), ("2026-12-01", page(5) + "\nExports of 3 seats and more are free of charge.\n")):
        (folder / day).mkdir()
        (folder / day / "prices.md").write_text(text, encoding="utf-8")

    async def reading(question, answer, pages, *_):
        return {"standing": tie.FINE, "lines": stands_on(pages.version)[:1], "why": "", "parts": [], "rest": "", "unchecked": ["3 seats"]}

    monkeypatch.setattr(engine, "reading", reading)
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(5, day="2026-07-01")]).raise_for_status()
        key = quiet(client)["cells"][0]["id"]
        assert "until the pages say something new about it" in on_the_desk(client, key)["panel"]
        client.post(f"/api/by-hand/{key}", json={"right": True}).raise_for_status()
        load(client, "2026.9.1")
        seen = on_the_desk(client, key)
        assert seen["headline"] == "Nothing waits for you" and "read by you, and right" in states(client) and "It is wrong" not in seen["panel"]
        load(client, "2026.12.1")
        seen = on_the_desk(client, key)
        assert "1 answer is for you to read." in seen["under"] and "It is wrong" in seen["panel"] and "read by you" not in states(client)


def test_a_declined_answer_is_called_broken_and_nothing_else(desk, folder, monkeypatch):  # noqa: F811
    """Not "wrong from the start": one is older than the first page, and the other was right in January. And not "the page still says it"."""
    for day in ("2026-09-01", "2026-10-01"):
        (folder / day).mkdir()
        (folder / day / "prices.md").write_text(page(4), encoding="utf-8")

    with desk() as client:
        client.post("/api/answers", json=[given(77, day="2025-11-01"), given(10, "bob")]).raise_for_status()
        quiet(client)
        client.post("/api/decline/1").raise_for_status()
        assert states(client) == "1 still true, nothing changed 1 broken, not corrected"
        for version in ("2026.6.1", "2026.9.1"):  # each says something new, so each brings two new cards
            load(client, version)
            waiting = client.store.rows("select id from repairs where approval='waiting'")
            assert len(waiting) == 2
            for r in waiting:
                client.post(f"/api/decline/{r['id']}").raise_for_status()
            assert states(client) == "2 broken, not corrected"
        load(client, "2026.10.1")
        assert states(client) == "2 broken, not corrected"


def test_an_answer_that_is_still_broken_is_not_shown_as_passing(desk, folder, monkeypatch):  # noqa: F811
    """No repair in June, and the one in September is declined."""
    (folder / "2026-09-01").mkdir()
    (folder / "2026-09-01" / "prices.md").write_text(page(4), encoding="utf-8")
    write = engine.correct

    async def correct(answer, check, gone, after, *more):
        found = await write(answer, check, gone, after, *more)
        return found | {"status": "needs a person", "reason": "It ran out of tries."} if after.version == "2026.6.1" else found

    monkeypatch.setattr(engine, "correct", correct)
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        load(client, "2026.9.1")
        client.post("/api/decline/2").raise_for_status()
        assert "broken, not corrected" in states(client)


def test_the_release_in_use_is_not_blamed_for_a_break_on_another_one(monkeypatch, tmp_path):
    """A visitor on a later release reported it, and the agent is still at work."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, person=visitor(c), status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.14.26")
        seen = on_the_desk(c)
        assert "1 has no correction yet." in seen["under"] and "broke" not in on_the_desk(c, then="openDay('0.13.0')")["day"].split("broken, not corrected")[0]


def test_a_guest_reads_the_same_number_of_people(desk):  # noqa: F811
    with desk(on="2026.6.1", open_desk=True) as client:
        client.post("/api/answers", json=[given(77), given(78) | {"question": "How many exports in all?"}, given(79, "bob")]).raise_for_status()
        quiet(client)
        operator = on_the_desk(client)
        del client.headers["x-desk-key"]
        guest = on_the_desk(client)
        assert guest["under"] == operator["under"] == "2 people will get a message." and "Somebody" in guest["queue"] and "ann" not in guest["queue"]


def test_a_declined_proposal_is_not_called_stored_or_read(demo):
    for action, before in (("correct quietly", "What is stored if you approve"), ("tell", "The letter to ")):
        r = waits(demo, action=action)
        assert before in on_the_desk(demo, r["answer"])["panel"]
        demo.post(f"/api/decline/{r['id']}").raise_for_status()
        said = on_the_desk(demo, r["answer"])
        assert "What was proposed" in said["panel"] and "Declined. Nothing was sent or changed." in said["panel"] and before not in said["panel"]
        assert "broken, not corrected" in states(demo)


def test_every_decision_has_a_look_of_its_own():
    css, code = (PAGES / "style.css").read_text(encoding="utf-8"), Path(routes_desk.__file__).read_text(encoding="utf-8")
    for state in re.search(r"then '(\w+)' when json_extract\(r.proof,'\$.still_true'\) then '(\w+)' else '(\w+)'", code).groups():
        assert f".cell.{state}{{" in css and not re.search(rf"(?m)(^|[,}}])\.{state}\b", css), state
