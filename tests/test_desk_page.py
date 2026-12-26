"""The desk, read and pressed as an operator does it: its own scripts run in Node.js over what the program answers, and what it sends is sent to the program. No model and no network."""
import json
import re
import shutil

import pytest
from test_handover import asked, desk, folder, given, load, quiet, stands_on  # noqa: F401
from test_levels import MARKS, confirming  # noqa: F401
from test_objections import letters, told  # noqa: F401
from test_page_texts import PAGES, all_replies, demo, for_the_person, on_the_desk, read  # noqa: F401
from test_questions import ask, nobody_knows  # noqa: F401
from test_races import Ready, a_repair, broken_on, client, stored

from putright import engine, tie, web
from putright.libraries import Library

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
PRESS = """const every = what => ['panel', 'bulk', 'said', 'notices', 'piles', 'days', 'day', 'lessons'].flatMap(id => [...$(id).querySelectorAll(what)])
const press = async text => { const b = every('button').find(b => b.textContent.startsWith(text)); if (!b) throw new Error('no button ' + text); await b.onclick({target: b, preventDefault() {}}) }
const type = text => { const t = every('textarea')[0] || every('input')[0]; t.value = text; t.oninput?.() }
const submit = async () => every('form')[0].onsubmit({preventDefault() {}})
const rest = async () => { for (let i = 0; i < 40; i++) await null }
const refuse = (status, reply) => { const real = fetch; fetch = async (url, options) => { const got = await real(url, options); return options && !JSON.parse(options.body || '{}').anyway ? {ok: false, status, json: async () => reply} : got } }
"""


def do(script):
    """What an operator does on the page, one step after the other."""
    return f"(async () => {{ {PRESS} {script} }})()"


def line(text):
    return re.sub(r"\s+", " ", text)


def send(client, seen):
    """The program gets exactly what the page sent."""
    return [client.post(url, json=body) for url, body in seen["sent"]]


@pytest.fixture
def card(desk):  # noqa: F811
    """The page went from 10 to 5, and the agent's correction waits."""
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(c)
        yield c


def key(client, person="ann"):
    return client.store.one("select id from answers where person=?", person)["id"]


def proof(client, **more):
    for name, value in more.items():
        client.store.write(f"update repairs set proof=json_set(proof, '$.{name}', json(?))", json.dumps(value))


# ---- The piles


def unsettled(monkeypatch, **found):
    async def reading(*_):
        return {"standing": tie.UNSURE, "lines": [], "why": "No line settles it.", "parts": [], "rest": "", **found}

    monkeypatch.setattr(engine, "reading", reading)


def test_the_list_tells_which_open_answer_does_harm(desk, monkeypatch):  # noqa: F811
    """The page could only say it after every single answer had been fetched."""
    unsettled(monkeypatch)
    with desk() as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?") for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(c)
        lines = [{"page": "prices.md", "under": "", "text": "The Free plan allows 10 exports per day."}]
        c.store.write("update answers set check_data=json_set(check_data, '$.against', json(?)) where person in ('bob','cy')", json.dumps(lines))
        c.store.write("update answers set check_data=json_set(check_data, '$.harm', json('true')) where person='cy'")
        rows = {r["person"]: (r["against"], r["harm"]) for r in c.get("/api/desk").json()["to_read"]}
        assert rows == {"ann": (False, False), "bob": (True, False), "cy": (True, True)}
        seen = on_the_desk(c)
        assert [seen["list"].index(f"asks {name}") for name in ("cy", "bob", "ann")] == sorted(seen["list"].index(f"asks {name}") for name in ("ann", "bob", "cy")), "what does harm comes first"
        said = line(on_the_desk(c, key(c, "cy"))["panel"])
        assert "The page seems to say something else: The Free plan allows 10 exports per day." in said and said.count("allows 10 exports per day") == 2, "the answer and the line, each of them once"
        assert said.index("It is wrong") < said.index("It is right"), "the likely one stands first"


def test_an_empty_pile_says_why_it_is_empty(card):
    says = lambda pile, **changed: line(on_the_desk(card, then=do(f"await press('{pile}')"), **changed)["list"])  # noqa: E731
    assert says("To read") == "Nothing is left for you to read."
    assert says("Questions").startswith("No question is open.") and says("Quiet") == "No stored answer waits for a correction that nobody is told about."
    assert says("Done") == "You have not decided anything on this version yet.", "decisions on an older one are not in this pile, so it must not say that there were none"
    card.post("/api/approve/1", json={}).raise_for_status()
    assert says("To send") == "Every letter is decided."
    working = card.get("/api/desk").json()["work"] | {"running": "Repairing 1 answer"}
    assert says("To send", work=working) == "Nothing is ready yet. The agent is still at work."


def test_a_desk_without_answers_says_so(desk):  # noqa: F811
    with desk() as c:
        seen = on_the_desk(c)
        assert seen["headline"] == "No answer is on record yet" and "split" in seen and seen["split"] == ""


def test_quiet_ones_are_approved_together_and_the_others_are_named(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?", open=False) for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(c)
        c.store.write("update repairs set proof=json_set(proof, '$.jump', json('{\"from\": \"10 exports\", \"to\": \"5 exports\"}')) where answer=?", key(c, "cy"))
        seen = read("desk.html", all_replies(c) | {"/api/approve-quiet": {"approved": 2}}, do("await press('Quiet'); await press('Approve these 2 together')"))
        assert "1 has to be decided alone" in line(seen["bulk"]) and "2 answers approved together. Nobody was messaged. You can undo each one under Done." in line(seen["said"])
        (url, body), = seen["sent"]  # fmt: skip
        assert url == "/api/approve-quiet" and len(body["repairs"]) == 2
        assert send(c, seen)[0].json() == {"approved": 2}


def test_a_list_of_ten_thousand_shows_the_first_two_hundred(card):
    row = {"partly": False, "against": False, "harm": False, "person": "ann", "source": "file", "answered": "2026-01-06", "answers": 1, "people": 1, "question": "How many exports?"}
    seen = on_the_desk(card, then=do("await press('To read')"), to_read=[row | {"answer": f"past-{i}"} for i in range(10_000)])
    assert seen["list"].count("How many exports?") == 200 and "These are the first 200. 9,800 more come up as you decide." in seen["list"]


# ---- One card


def test_a_card_has_its_parts_in_the_order_of_deciding(card):
    said = line(on_the_desk(card, key(card))["panel"])
    parts = ["How many exports?", "ann asked, and was answered on 6 January 2026", "What the bot said on 6 January 2026", "The Free plan allows 10 exports per day.", "The letter to ann", "The Free plan allows 5 exports per day.", "Our code compared", "The line that decides it: The Free plan allows 5 exports per day.", "Open the page", "Approve this letter to 1 person", "Decline"]
    at = [said.find(p) for p in parts]
    assert -1 not in at and at == sorted(at), dict(zip(parts, at, strict=True))


def test_what_stands_out_is_said_before_the_answer(card):
    proof(card, jump={"from": "10 exports per day", "to": "5 exports per day"})
    said = line(on_the_desk(card, key(card))["panel"])
    assert said.index("Look at this first") < said.index("What the bot said") and "10 exports per day to 5 exports per day" in said.split("A figure that jumped")[1]


def test_a_refusal_is_in_sight_and_the_other_steps_are_one_click_away(card):
    steps = [{"step": "search", "about": "exports", "ok": True, "at": 0.4}, {"step": "proof", "about": 'refused: the number 7 is in none of the statements; "per week" is on no line', "ok": False, "at": 2.0}, {"step": "proof", "about": "every number, unit and name was compared", "ok": True, "at": 4.0}]
    card.store.write("update repairs set steps=?", json.dumps(steps))
    said = line(on_the_desk(card, key(card))["panel"])
    assert "How the agent got there: refused once, then it passed" in said and "Plain code says no The number 7 is in none of the lines. And 1 more reason." in said
    assert "Everything it did: 3 steps" in said and "searched for" not in said
    card.store.write("update repairs set steps='[]'")
    said = line(on_the_desk(card, key(card))["panel"])
    assert "nothing was refused" in said and "Plain code says no" not in said


def test_starting_over_is_not_a_refusal_and_the_name_of_an_error_stays_in_the_log(card):
    steps = [{"step": "again", "about": "The model's reply could not be used (OutputRetriesExceeded). It tries once more.", "ok": False, "at": 1.0}, {"step": "proof", "about": "every number, unit and name was compared with the page", "ok": True, "at": 3.0}]
    card.store.write("update repairs set steps=?", json.dumps(steps))
    said = line(on_the_desk(card, key(card))["panel"])
    assert "refused" not in said.replace("nothing was refused", "") and "Plain code says no" not in said and "Everything it did: 2 steps" in said
    said = line(on_the_desk(card, then=do(f"await pick('{key(card)}'); for (const d of every('details')) {{ d.open = true; await d.ontoggle?.() }}"))["panel"])
    assert "started over. The model's reply could not be used. It tries once more." in said and "OutputRetriesExceeded" not in said


def test_everybody_with_the_same_answer_is_listed_on_a_click(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name) for name in ("ann", "bob", "cy", "dan")]).raise_for_status()
        quiet(c)
        card = c.get("/api/desk").json()["repairs"][0]["answer"]
        shut, opened = (line(on_the_desk(c, then=do(f"await pick('{card}'); {more}"))["panel"]) for more in ("", "const box = every('details').find(d => d.className === 'twins'); box.open = true; await box.ontoggle()"))
        assert "The letter goes to 4 people" in shut and "bob, 6 January 2026" not in shut and "Approve this letter to 4 people" in shut
        assert all(f"{name}, 6 January 2026" in opened for name in ("ann", "bob", "cy", "dan"))


def test_an_answer_that_needs_a_person_can_be_written_or_left(card):
    card.store.write("update repairs set status='needs a person', code='', message='', action='needs a person', reason='Two lines do not agree.'")
    proof(card, why="disputed")
    step = {"step": "by rule", "about": 'the page "Prices" says "It is 5." and the page "Plans" says "It is 6."', "ok": False}
    card.store.write("update repairs set steps=?", json.dumps([step]))
    seen = on_the_desk(card, key(card))
    said = line(seen["panel"])
    assert "The pages disagree, so the agent did not choose" in said and "Two lines do not agree." in said and "“It is 5.”" in said and "“It is 6.”" in said
    assert "Answer it myself" in said and "Leave it without a correction" in said and "Approve" not in said and "No repair could be proven" not in said
    assert seen["under"] == "1 needs a person." and "Needs a person" in seen["queue"]


def test_a_dispute_shows_the_figure_that_the_pages_disagree_about(card):
    """In the recording the first line only said that the limit counts by six hours, and the 200 stood in none of the two."""
    card.store.write("update repairs set status='needs a person', code='', message='', action='needs a person', reason='Two lines do not agree.'")
    proof(card, why="disputed")
    first, second = "The limit is calculated on a 6-hour basis.", "100 pulls per 6 hours for authenticated users"
    pair, sent_back = f'the page "Pulls" says "{{}}", and the page "Plans" says "{second}"', "the page gives another figure for the same thing, so the agent has to look again: "
    for line_one, looked, shown in ((first, "Personal. Per 6 hours: 200.", True), (first, "Personal. Per 6 hours: 100.", False), ("200 pulls per 6 hours", "Personal. Per 6 hours: 300.", False)):
        steps = [{"step": "by rule", "about": about, "ok": False} for about in (pair.format(line_one), f'{sent_back}"{looked}"')]
        card.store.write("update repairs set steps=?", json.dumps(steps))
        quotes = on_the_desk(card, then=do(f"await pick('{key(card)}'); return every('blockquote').filter(q => q.parentNode.className === 'pair').map(q => q.querySelector('p').textContent)"))["value"]
        assert quotes == [f"“{x}”" for x in ((line_one, looked, second) if shown else (line_one, second))]


def test_an_answer_that_is_taken_back_is_struck_as_a_whole(card):
    text = "On 6 January 2026 I told you something. I can no longer stand behind that, and I am sorry. Please do not rely on it."
    card.store.write("update repairs set status='taken back', code='', message=?, reason='No page says it.'", text)
    struck = do(f"await pick('{key(card)}'); return every('del').map(d => d.textContent)")
    seen = on_the_desk(card, then=struck)
    said = line(seen["panel"])
    assert "The Free plan allows 10 exports per day." in seen["value"] and "Struck out as a whole" in said and "No AI wrote this letter." in said
    assert "This line is gone: The Free plan allows 10 exports per day." in said and "A second model" not in said


def test_a_live_card_without_scores_and_an_old_ledger_without_names(card):
    """Every check that was not made is left out. Nobody is named who is not on record."""
    said = line(on_the_desk(card, key(card))["panel"])
    assert "Future AGI gave no verdict." in said and "All scores" not in said and "undefined" not in said and "null" not in said
    assert "A second model gave no reply, so read this one closely." in said
    card.post("/api/approve/1", json={}).raise_for_status()
    card.store.write("update repairs set decided_by=''")
    said = line(on_the_desk(card, key(card))["panel"])
    assert "Approved for sending." in said or "Approved. " in said
    assert " by ." not in said and "undefined" not in said


def test_a_code_repair_claims_what_the_program_claims(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        a_repair(store, "mine")
        says = "The imports exist in 0.13.0. The code was not run, and 1 call was not compared."
        store.write("update repairs set proof=?", json.dumps({"kind": "imports", "level": "imports", "level_says": says, "release": "0.13.0"}))
        said = line(on_the_desk(c, "mine")["panel"])
        assert f"Our code. {says}" in said and "Tested on" not in said


def test_a_dropped_setting_that_the_letter_does_not_name_stands_on_the_card(monkeypatch, tmp_path):
    """max_iterations=LIMIT: the program sees that it is gone, but not what it was worth, so only the stored proof has it."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(Library, "lab", lambda self, version: Ready(version))
    with client(tmp_path / "x.db") as c:
        store = c.app.state.store
        stored(store, status="broken")
        store.put("release", "0.13.0")
        broken_on(store, "mine", "0.13.0")
        a_repair(store, "mine")

        def shown(*dropped, letter=""):
            store.write("update repairs set message=message || ?, proof=?", letter, json.dumps({"kind": "ran", "level_says": "It ran.", "release": "0.13.0", "left_out": dropped}))
            return line(on_the_desk(c, "mine")["panel"])

        assert "ot carried over" not in shown()
        assert "Not carried over The old answer or the person’s own code had this, and the new code does not. The letter does not name it: max_iterations" in shown("max_iterations")
        assert "Also not carried over The old answer or the person’s own code had these, and the new code does not. The letter does not name them: max_iterationsprompt" in shown("timeout", "max_iterations", "prompt", letter="\n\nNot carried over: `timeout`.").replace("max_iterations prompt", "max_iterationsprompt")


def test_earlier_decisions_that_the_agent_was_given_stand_on_the_card(card):
    proof(card, lessons=[{"id": 1, "kind": "declined", "said": "Name the plan.", "by": "Kim", "at": "2026-06-02T08:00:00+00:00"}])
    said = line(on_the_desk(card, key(card))["panel"])
    assert "The agent was given 1 earlier decision of this desk" in said and "Kim declined an answer on 2 June 2026: “Name the plan.”" in said


def test_a_line_that_still_stands_is_not_listed_as_gone(card):
    """A line counts as another one if its heading changed. The card may not say of one sentence that the page dropped it and that it says it now."""
    same, other = "The Free plan allows 10 exports per day.", "Exports are counted per workspace."
    proof(card, still_true=True, lines=[{"page": "Prices", "under": "Free", "text": same}])
    card.store.write("update repairs set action='correct quietly'")

    def shown(*gone):
        card.store.write("update results set detail=? where verdict='broken'", json.dumps({"gone": [], "lines": [{"page": "Prices", "under": "Plans", "text": text} for text in gone]}))
        return line(on_the_desk(card, key(card))["panel"])

    both, moved = shown(same, other), shown(same)
    gone = re.search(r"What the page no longer says (.*?) What the page says now", both)[1]
    assert gone.startswith(f"Plans: {other}") and same not in gone and both.count("in other lines") == 2 and "on new lines" in both
    assert "What the page no longer says" not in moved and "The lines themselves are the same." in moved
    assert moved.count("under another heading") == 3 and "in other lines" not in moved and "on new lines" not in moved


def test_an_answer_still_right_says_what_was_checked(card):
    card.store.write("delete from repairs")
    card.store.write("update answers set status='fine'")
    card.store.write("update results set verdict='fine', detail=json_object('checked', 'The line under it stands word for word.')")
    assert "The line under it stands word for word." in on_the_desk(card, key(card))["panel"]


def test_an_answer_whose_work_stopped_says_why_and_can_be_carried_on(card):
    card.store.write("update repairs set approval='overtaken', reason='The model gave no reply.', status='needs a person'")
    pending = [{"id": key(card), "person": "ann", "source": "file", "answered": "2026-01-06", "verdict": "broken", "tested_on": "2026.6.1", "answers": 1, "people": 1, "question": "How many exports?"}]
    seen = on_the_desk(card, key(card), pending=pending, can_carry_on=True)
    assert "1 answer has no correction yet, because the work stopped. Carry on" in line(seen["notices"])
    assert "The work on this answer stopped The model gave no reply." in line(seen["panel"]) and "Carry on" in seen["panel"]
    seen = on_the_desk(card, key(card), pending=pending, can_carry_on=False)
    assert "Carry on" not in seen["notices"] + seen["panel"]


# ---- Deciding


def test_a_decision_carries_the_name_and_the_reason(card):
    seen = on_the_desk(card, then=do(f"$('by').value = ' Kim '; await pick('{key(card)}'); await press('Decline'); type('Name the plan.'); await submit()"))
    assert seen["sent"] == [["/api/decline/1", {"reason": "Name the plan.", "by": "Kim"}]]
    assert "Declined. ann keeps the old answer. The agent is given your reason next time." in line(seen["said"]) and "Undo" in seen["said"]
    send(card, seen)[0].raise_for_status()
    said = line(on_the_desk(card, key(card))["panel"])
    assert "Declined by Kim. Nothing was sent or changed." in said and "The reason that was given: “Name the plan.”" in said


def test_after_a_decision_the_next_card_opens_and_undo_is_at_hand(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?") for name in ("ann", "bob")]).raise_for_status()
        quiet(c)
        before = all_replies(c)
        mine = next(r for r in before["/api/desk"]["repairs"] if r["person"] == "ann")
        c.post(f"/api/approve/{mine['id']}", json={}).raise_for_status()
        after = all_replies(c)
        script = f"await pick('{mine['answer']}'); const real = fetch, after = {json.dumps(after)}; fetch = async (url, o) => {{ if (o) {{ await real(url, o); fetch = async url => ({{ok: true, json: async () => after[url]}}); return {{ok: true, json: async () => ({{}})}} }} return real(url) }}; await press('Approve this letter')"
        seen = read("desk.html", before, do(script))
        assert seen["sent"] == [[f"/api/approve/{mine['id']}", {"message": None, "letters": 1, "by": ""}]]
        assert "Approved. ann gets this letter as soon as your helpdesk or your bot sends it." in line(seen["said"]) and "Undo" in seen["said"]
        assert "bob asked" in seen["panel"] and "ann asked" not in seen["panel"]
        seen = read("desk.html", before, do(script + "; $('list').querySelectorAll('.item')[0].onclick(); await rest()"))
        assert "bob asked" in seen["panel"] and seen["said"] == "", "the line about the last decision is gone when another card is opened"


def test_the_words_can_be_changed_and_the_page_says_what_may_not(card):
    text = card.store.one("select message from repairs")["message"].replace("I am sorry", "we are very sorry")
    seen = on_the_desk(card, then=do(f"await pick('{key(card)}'); await press('Change the words'); await press('Change the words')"))
    assert "The numbers and the quoted lines" not in seen["panel"], "the same button closes it"
    write = f"await pick('{key(card)}'); await press('Change the words'); $('message').value = {json.dumps(text)}; "
    seen = on_the_desk(card, then=do(write))
    assert "The numbers and the quoted lines have to stay as they are." in seen["panel"] and "Approve my letter to 1 person" in seen["panel"]
    seen = on_the_desk(card, then=do(write + "await press('Approve my letter')"))
    send(card, seen)[0].raise_for_status()
    assert "we are very sorry" in card.store.one("select message from repairs where approval='approved'")["message"]


def test_my_own_answer_is_sent_after_a_warning(card):
    """The program compares it with the pages. Whoever knows better may still send it."""
    text = "The Free plan allows 9,999 exports per day."
    warned = card.post(f"/api/write/{key(card)}", json={"text": text})
    assert warned.status_code == 409
    write = f"await pick('{key(card)}'); await press('Answer it myself'); type('{text}'); refuse(409, {json.dumps(warned.json())}); await submit(); "
    seen = on_the_desk(card, then=do(write))
    assert "Look at this once more" in seen["panel"] and "9999" in seen["panel"].replace(",", "") and "Send it anyway" in seen["panel"] and "Your answer is approved." not in seen["said"]
    seen = on_the_desk(card, then=do(write + "await press('Send it anyway')"))
    assert [body["anyway"] for _, body in seen["sent"]] == [False, True] and "Your answer is approved." in seen["said"]
    assert [r.status_code for r in send(card, seen)] == [409, 200]


def test_a_note_goes_back_to_the_agent(card):
    seen = on_the_desk(card, then=do(f"await pick('{key(card)}'); await press('Send back'); type('Say it is per account.'); await submit()"))
    assert seen["sent"] == [["/api/again/1", {"note": "Say it is per account.", "by": ""}]] and "The agent" in seen["said"]
    send(card, seen)[0].raise_for_status()


def test_a_guest_can_read_every_card_and_decide_nothing(desk):  # noqa: F811
    with desk(on="2026.6.1", open_desk=True) as c:
        c.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(c)
        del c.headers["x-desk-key"]
        seen = on_the_desk(c, key(c))
        assert "need the key of the operator" in seen["notices"] and "The line that decides it" in seen["panel"]
        assert not any(word in seen["panel"] for word in ("Approve this letter", "Decline", "Change the words", "Send back", "Answer it myself"))


def test_the_key_and_the_name_are_explained_honestly():
    page = line((PAGES / "desk.html").read_text(encoding="utf-8"))
    assert "Everybody opens this desk with the same key. So a name is a note, and no proof." in page


# ---- Questions and lessons


def test_a_question_that_no_page_answers_can_be_answered_or_closed(desk, nobody_knows):  # noqa: F811
    with desk(on="2026.6.1") as c:
        ask(c)
        (q,) = c.get("/api/desk").json()["questions"]
        seen = on_the_desk(c)
        assert seen["headline"] == "1 card waits for your decision" and "No line speaks of it" in seen["queue"]
        assert "No line speaks of stickers." in seen["panel"] and "What the agent read: 1 step" in seen["panel"] and "Close it without an answer" in seen["panel"]
        seen = on_the_desk(c, then=do(f"await pick('q-{q['id']}'); type('Two of them.'); await submit()"))
        assert seen["sent"][0][0] == f"/api/reply/{q['id']}" and seen["sent"][0][1]["text"] == "Two of them."


def test_an_objection_shows_the_words_of_the_customer_beside_the_correction(told):  # noqa: F811
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "I still get 10."}).raise_for_status()
    seen = on_the_desk(told)
    said = line(seen["panel"])
    assert "These customers say that a correction is not right." in seen["queue"] and "What the customer wrote I still get 10." in said
    assert "The correction it is about The Free plan allows 5 exports per day." in said and "The correction stays, close it" in said and "Write a new answer" in said


def test_a_lesson_can_be_forgotten(card):
    card.post("/api/decline/1", json={"reason": "Name the plan.", "by": "Kim"}).raise_for_status()
    (lesson,) = card.get("/api/lessons").json()
    look = "$('lessons').open = true; $('lessons').ontoggle(); await rest(); "
    seen = on_the_desk(card, then=do(look))
    assert "Kim declined an answer" in seen["lessons"] and "“Name the plan.”" in seen["lessons"]
    seen = on_the_desk(card, then=do(look + "await press('Forget it')"))
    send(card, seen)[0].raise_for_status()
    assert seen["sent"][0][0] == f"/api/lessons/{lesson['id']}/forget" and card.get("/api/lessons").json() == []


def test_what_is_held_back_is_said_beside_the_download(card):
    card.post("/api/approve/1", json={}).raise_for_status()
    done = do("await press('Done')")
    assert "Download the approved correction" in on_the_desk(card, then=done)["bulk"] and "held back" not in on_the_desk(card, then=done)["bulk"]
    assert "2 approved corrections are held back, because the newest pages say something else." in on_the_desk(card, then=done, held_back=2)["bulk"]
    some = line(on_the_desk(card, then=done, file=4, file_new=1)["bulk"])
    assert "Download 1 new correction, or all 4. The others were collected before." in some
    assert "correction. It was collected before." in line(on_the_desk(card, then=done, file=1, file_new=0)["bulk"])


# ---- What somebody has typed, and two people at one desk


def test_what_was_typed_outlives_another_card_and_a_closed_box(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?") for name in ("ann", "bob")]).raise_for_status()
        quiet(c)
        text = "$('panel').querySelectorAll('textarea').map(t => t.value)"
        begun = f"await pick('{key(c, 'ann')}'); await press('Answer it myself'); type('It is 5 a day now.'); "
        there = lambda then: on_the_desk(c, then=do(begun + then + f"return [{text}, $('list').textContent]"))["value"]  # noqa: E731
        assert there(f"await pick('{key(c, 'bob')}'); ")[0] == [], "the other card has no box open"
        assert "You have a draft here" in there(f"await pick('{key(c, 'bob')}'); ")[1]
        assert there(f"await pick('{key(c, 'bob')}'); await pick('{key(c, 'ann')}'); ")[0] == ["It is 5 a day now."], "it is open again, with the text in it"
        assert there("await press('Answer it myself'); await press('Answer it myself'); ")[0] == ["It is 5 a day now."], "Escape closes the box in the same way"
        assert there("await submit(); ")[0] == [] and "draft" not in there("await submit(); ")[1], "once it is sent, no draft is left"


def test_a_colleague_who_was_faster_costs_nobody_their_words(card):
    """The program refuses, the card says what was decided, and the typed answer is still there."""
    before = all_replies(card)
    card.post("/api/decline/1", json={"reason": "", "by": "Kim"}).raise_for_status()
    refused = card.post("/api/approve/1", json={"message": "x"})
    assert refused.status_code == 409 and refused.json()["decided"] == "declined"
    later = f"const now = {json.dumps(all_replies(card))}, was = fetch; fetch = async (url, options) => options ? {{ok: false, status: 409, json: async () => ({json.dumps(refused.json())})}} : {{ok: url in now, json: async () => now[url]}}; "
    seen = read("desk.html", before, do(f"await pick('{key(card)}'); await press('Change the words'); type('Our own words.'); {later} await press('Approve my letter')"))
    assert "Kim declined this a moment ago, so nothing goes out. If that was a mistake, undo it first." in seen["said"]
    said = line(seen["panel"])
    assert "Declined by Kim." in said and "Your words, which were not used" in said and "Our own words." in said


def test_two_customers_in_one_card_are_two_in_the_sentence_after_it(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name) for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(c)
        assert "and 2 more keep the old answer." in on_the_desk(c, then=do("await press('Decline'); await submit()"))["said"]


# ---- What the desk says about itself


def test_an_answer_that_nobody_could_test_is_not_called_tested(card):
    card.store.write("delete from repairs")
    card.store.write("update answers set status='unchecked', check_data='{}'")
    seen = on_the_desk(card, then=do("await press('To read')"))
    assert seen["headline"] == "1 answer is not tested yet" and "were tested" not in seen["under"]
    assert seen["list"] == "1 answer was not tested yet, so nobody knows whether you have to read it."


def test_a_version_without_a_test_is_called_skipped(card):
    folder_ = card.get("/api/desk").json()
    versions = ["2026.1.5", "2026.3.1", "2026.6.1"]
    seen = on_the_desk(card, then="openDay('2026.3.1')", releases=versions, tested=["2026.1.5", "2026.6.1"])
    assert folder_["tested"] and "Skipped" in seen["days"] and "This version was skipped. No answer was tested on it." in line(seen["day"])
    assert "tested on this version before" in line(on_the_desk(card, then="openDay('2026.1.5')", releases=versions, tested=["2026.1.5", "2026.6.1"])["day"])


def test_an_empty_pile_shows_no_card_of_another(card):
    seen = on_the_desk(card, then=do("await press('Questions')"))
    assert seen["panel"] == "" and "No question is open." in seen["list"]
    assert "Approve this letter to 1 person" in on_the_desk(card, then=do("await press('Questions'); await press('To send')"))["panel"]


def test_a_quiet_desk_shows_what_it_watches(desk):  # noqa: F811
    """Whoever starts it for the first time has nothing to decide, and still has to see what there is and what to press."""
    with desk() as c:
        c.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(c)
        seen = line(on_the_desk(c)["panel"])
        assert "1 answer is watched here" in seen and "Press “1 June” above and load it, to see what the next change does to it." in seen
        assert "How many exports" in seen and "ann. Stands on the page" in seen


def test_the_customer_on_the_phone_is_found_in_every_pile(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?") for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(c)
        c.post("/api/decline/1", json={}).raise_for_status()
        person = c.store.one("select person from answers a join repairs r on r.answer=a.id where r.id=1")["person"]
        find = lambda words: line(on_the_desk(c, then=do(f"$('find').value = '{words}'; $('find').oninput()"))["list"])  # noqa: E731
        assert find(person).startswith(f"How many, asks {person}?") and "Done. Declined" in find(person) and find(person).count("asks") == 1
        assert find("nobody").startswith("No card fits.")


def test_the_log_tells_whole_sentences_with_the_person_and_the_question(card):
    said = line(on_the_desk(card, then="$('journal').open = true")["journal"])
    assert "The agent wrote a corrected answer and a letter. The conversation is still open" in said and "ann: “How many exports" in said
    assert "Read 1 past answer against the pages: " not in said and "1 was wrong from the start." in said or "1 does not hold any more." in said
    assert not re.search(r"repaired by|; tell|Traces go to nowhere", said) and "Download the whole log" in said


def test_the_log_claims_no_new_answer_where_the_old_one_still_holds(desk, confirming):  # noqa: F811
    confirming["marks"] = MARKS | {"problem": "The start date is missing."}  # so it waits for a person, and no second line says that it stays
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        (waits,), (event,) = client.store.rows("select id, approval from repairs"), client.store.rows("select id, text from events where kind='repair'")
        assert waits["approval"] == "waiting" and event["text"].startswith("still true by agent; correct quietly: ")
        log = lambda: line(on_the_desk(client, then="$('journal').open = true")["journal"])  # noqa: E731
        says = "Putright found that the old answer still holds. The pages still say what was checked in the answer on record, so nobody is messaged."
        assert log().count(says) == 1 and "wrote a corrected answer" not in log()
        client.store.write("update events set text=replace(text, 'still true by', 'repaired by') where id=?", event["id"])  # as an older ledger has it
        assert log().count(says) == 1 and "wrote a corrected answer" not in log()
        client.store.event("confirmed", "Putright confirmed an answer by itself.", key(client))
        assert says not in log(), "the line about letting it stand says it already"


def test_what_was_decided_on_an_older_version_is_still_found(card):
    row = {"id": 90, "answer": key(card), "status": "repaired", "method": "agent", "approval": "approved", "action": "tell", "decided_by": "Kim", "after_release": "2026.3.1", "still_true": None, "person": "ann", "source": "file", "answered": "2026-01-06", "question": "How many exports?", "seen": None, "sent": None, "collected": None}
    replies = all_replies(card) | {"/api/earlier": [row]}
    seen = read("desk.html", replies, do("await press('Done'); await rest(); $('list').querySelector('details').open = true"))["list"]
    assert "Decided on earlier versions: 1" in seen and "The pages of 1 March 2026. Corrected by Kim." in seen


def test_a_letter_that_stands_again_shows_what_was_tried(card):
    proof(card, tried={"reason": "Nothing shorter passed.", "steps": [{"step": "draft", "about": "5.", "ok": False}], "trace": "t2"})
    said = line(on_the_desk(card, then=do(f"await pick('{key(card)}'); for (const d of $('panel').querySelectorAll('details')) d.open = true"))["panel"])
    assert "A second try with your note found nothing that passed, so this one stands again Nothing shorter passed." in said and "Approve this letter to 1 person" in said


# ---- Right, wrong, and back again


def test_it_is_right_can_be_undone_until_the_next_version(desk, monkeypatch):  # noqa: F811
    unsettled(monkeypatch)
    with desk() as c:
        c.post("/api/answers", json=[given(10)]).raise_for_status()
        quiet(c)
        seen = on_the_desk(c, then=do("await press('It is right')"))
        assert "Undo" in seen["said"] and "You can undo that until the next version is loaded." in line(on_the_desk(c)["panel"])
        send(c, seen)[0].raise_for_status()
        empty = line(on_the_desk(c, then=do("await press('To read')"))["list"])
        assert empty == "Nothing is left for you to read. No page settles 1 of the answers. You said it is right."
        back = on_the_desk(c, key(c), then=do(f"await pick('{key(c)}'); await press('Undo')"))
        assert back["sent"][0][0] == f"/api/by-hand/{key(c)}/undo"
        assert send(c, back)[0].is_success and c.get("/api/desk").json()["to_read"][0]["answer"] == key(c)


def test_an_objection_leads_to_a_box_with_the_cursor_in_it(told):  # noqa: F811
    told.post(f"/api/object/{letters(told)[0]['repair']}", json={"note": "I still get 10."}).raise_for_status()
    then = do(f"await pick('q-{told.get('/api/desk').json()['questions'][0]['id']}'); await press('Write a new answer'); type('It is 5 a day, and 10 with the old app.'); await submit()")
    seen = on_the_desk(told, then=then)
    assert [url for url, _ in seen["sent"]] == ["/api/write/mine"] and seen["sent"][0][1]["text"].startswith("It is 5 a day")
    said = line(on_the_desk(told, then=do("await pick('mine'); await press('Answer it myself')"))["panel"])
    assert "Only the visitor gets it." in said and "It goes out as you write it." in said


def test_an_own_answer_says_first_whether_anybody_hears_it(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, "ann"), given(10, "bob", question="How many may I make?", open=False)]).raise_for_status()
        quiet(c)
        box = lambda who: line(on_the_desk(c, then=do(f"await pick('{key(c, who)}'); await press('Answer it myself')"))["panel"])  # noqa: E731
        assert "Send my answer to ann" in box("ann") and "Nobody is messaged." in box("bob") and "Store my answer" in box("bob")


# ---- The recording, with its days


def recorded(c, **more):
    """The same ledger as a recording: three days, two lines that disagree, and a look at the live pages."""
    replies, one = all_replies(c), key(c)
    repair = replies["/api/desk"]["repairs"][0]["id"]
    replies["/api/desk"] |= {"recorded": True, "live": False, "day": "2026-06-01", "still": {one: True}}
    base = {"note": "The page changed.", "source": "https://example.com/change", "lines": {"gone": 3, "new": 4}, "seconds": 130.0, "disputed": [], "ends": {}}
    replies["/api/story"] = {
        "show": "", "prepared": {"notes": {}, "wrong": {}}, "runs": [{"answer": one, "repair": repair, "day": "2026-06-01", "question": "How many exports?", "refused": 0, "steps": [], "seconds": 3.0, "status": "repaired"}],
        "days": [
            base | {"day": "2026-01-05", "answers": {"stood": 7, "broke": 2, "open": 1}},
            base | {"day": "2026-03-01", "answers": {"stood": 3, "broke": 6, "open": 1}, "ends": {"corrected": 5, "left to a person": 1}, "disputed": [{"question": "How many exports?", "lines": [{"page": "Prices", "text": "It is 5."}, {"page": "Plans", "text": "It is 6."}]}]},
            base | {"day": "2026-06-01", "answers": {"stood": 9, "broke": 1, "open": 0}, "ends": {"corrected": 1}},
            {"day": "2026-12-23", "check": True, "still": 8, "of": 9, "answers": {one: {"holds": False, "back": False, "says": "", "repair": repair}}, "note": "Read again.", "source": "https://example.com/live"},
        ],
    } | more  # fmt: skip
    return replies


def test_the_days_of_the_recording_stand_on_top(card):
    replies = recorded(card)
    seen = line(read("desk.html", replies)["days"])
    assert seen == "5 January 2026 10 answers checked, 2 did not hold 1 March Two pages disagree: 1 left to a person 1 June 1 card waits for you 23 December 8 of 9 answers still stand"
    past = line(read("desk.html", replies, "openDay('2026-03-01')")["day"])
    assert "These two lines disagree, so the agent did not choose “It is 5.” Prices “It is 6.” Plans" in past and "3 answers stood 6 did not hold 1 stays open" in past and "What the agent proposed for the 6: 5 to correct 1 to leave to a person" in past and "The work took 2 minutes." in past
    last = line(read("desk.html", replies, "openDay('2026-12-23')")["day"])
    assert "8 answers still stand, in the same words or in new ones 1 has no line there any more" in last and "The 1 answer without a line" in last


def test_the_numbers_of_a_day_add_up(card):
    """Eight that did not hold are three new ones and five from before. Answers that were taken back are counted apart."""
    replies = recorded(card)
    day, check = replies["/api/story"]["days"][1:4:2]
    day |= {"answers": {"stood": 12, "broke": 8, "open": 4}, "carried": 5, "ends": {"corrected": 2, "confirmed": 1}, "decided": {"by_script": 0, "waiting": 8, "tested_again": 3}}
    check |= {"still": 13, "of": 18, "back": {"still": 2, "of": 2}, "answers": {}}
    said = line(read("desk.html", replies, "openDay('2026-03-01')")["day"])
    assert "Of the 8 that did not hold, 3 are new. The other 5 have a correction from an earlier day that still holds, and it still waited for you." in said and "What the agent proposed for the 3: 2 to correct 1 still true, on other lines" in said
    assert "8 cards still waited for a decision when the pages changed again. 5 still held. The other 3 were tested once more." in said
    said = line(read("desk.html", replies, "openDay('2026-12-23')")["day"])
    assert "13 answers still stand, in the same words or in new ones 5 have no line there any more 2 were taken back, and are still not on the page" in said


@pytest.mark.parametrize("found, says", [
    ({"holds": True, "back": False, "says": "5 exports per day"}, "On 23 December 2026 the live page still said 5 exports per day."),
    ({"holds": True, "back": False, "says": ""}, "On 23 December 2026 the live page still said the same."),
    ({"holds": False, "back": False, "says": ""}, "On 23 December 2026 Putright found no line for it on the live pages."),
    ({"holds": True, "back": True, "says": ""}, "On 23 December 2026 the live pages still did not say it."),
])  # fmt: skip
def test_the_card_tells_what_became_of_its_text_later(card, found, says):
    """Only of the text that this card wrote. The word is what the live page gave that day, never that it is still so."""
    replies, one = recorded(card), key(card)
    said = lambda repair: line(read("desk.html", replies | {"/api/story": replies["/api/story"] | {"days": [*replies["/api/story"]["days"][:3], {"day": "2026-12-23", "check": True, "still": 8, "of": 9, "answers": {one: found | {"repair": repair}}}]}}, f"pick('{one}')")["panel"])  # noqa: E731
    assert says in said(1) and "23 December" not in said(2), "a later text of the same answer is another one"


def test_a_recording_without_a_story_still_opens(demo):  # noqa: F811
    seen = on_the_desk(demo)
    assert "This is a recording" in seen["recorded"] and "cards wait for you" in seen["days"] and "Approve" in seen["panel"]


def test_the_desk_opens_on_the_card_that_shows_most(desk):  # noqa: F811
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?") for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(c)
        repairs = {r["person"]: r for r in c.get("/api/desk").json()["repairs"]}
        run = lambda name, refused: {"answer": repairs[name]["answer"], "repair": repairs[name]["id"], "day": "2026-06-01", "question": "", "refused": refused, "steps": [], "seconds": 1.0, "status": "repaired"}  # noqa: E731
        opens = lambda **more: re.search(r"(\w+) asked, and", read("desk.html", recorded(c, **more))["panel"])[1]  # noqa: E731
        first = opens()
        other = next(name for name in repairs if name != first)
        assert opens(runs=[run(first, 0), run(other, 2)], show=repairs[other]["id"]) == other, "the run that the home page shows"
        assert opens(runs=[run(first, 2)], show=repairs[first]["id"], question={"answer": repairs[other]["answer"]}) == other, "before that, the customer whom the home page follows"


def test_the_customer_of_the_start_page_does_not_go_before_the_urgent_ones(desk):  # noqa: F811
    """The recorded desk opens on that customer. The order of its list is the one that every desk has, or the recording would show an order that the program does not make."""
    with desk(on="2026.6.1") as c:
        c.post("/api/answers", json=[given(10, name, question=f"How many, asks {name}?") for name in ("ann", "bob", "cy")]).raise_for_status()
        quiet(c)
        last = c.get("/api/desk").json()["repairs"][-1]
        c.app.state.store.write("update repairs set proof=json_set(proof, '$.changed', 'The words around it are others.') where id=?", last["id"])  # no figure changed, so it is the least urgent
        rows = lambda seen: re.findall(r"How many, asks (\w+)\?", seen["list"])  # noqa: E731
        plain, followed = read("desk.html", recorded(c)), read("desk.html", recorded(c, question={"answer": last["answer"]}))
        assert rows(plain) == rows(followed) and len(rows(plain)) == 3 and rows(plain)[-1] == last["person"]
        assert f"{last['person']} asked, and" in followed["panel"], "it still opens there"


def test_a_refusal_stands_below_the_draft_it_belongs_to(card):
    """A check and the next draft may follow each other closely. Only a draft of the same moment was written before the check above it."""
    said = lambda at, who, what, text="": {"at": at, "who": who, "what": what, "text": text, "ok": what != "refused"}  # noqa: E731
    steps = [said(1.0, "agent", "draft", "First text."), said(2.2, "code", "refused", "no line says so"), said(2.9, "agent", "draft", "Second text."), said(2.9, "code", "passed")]
    replies = recorded(card, runs=[{"answer": key(card), "repair": 1, "day": "2026-06-01", "question": "", "refused": 1, "steps": steps, "seconds": 3.0, "status": "repaired"}])
    walk = line(read("desk.html", replies, do(f"await pick('{key(card)}'); for (const d of $('panel').querySelectorAll('details')) d.open = true"))["panel"]).split("Everything it did")[1]
    at = [walk.find(x) for x in ("First text.", "No line says so", "Second text.", "compared")]
    assert -1 not in at and sorted(at) == at, walk


def test_a_prepared_note_is_played_back_with_its_real_time(card):
    note = {"note": "Say it is per account.", "seconds": 21.4, "steps": [{"at": 1.0, "who": "agent", "what": "search", "text": "account", "ok": True}, {"at": 20.0, "who": "code", "what": "refused", "text": "refused: the number 7 is in none of the statements", "ok": False}]}
    replies = recorded(card, prepared={"notes": {key(card): [note]}, "wrong": {}})
    open_box = f"matchMedia = () => ({{matches: true}}); await pick('{key(card)}'); await press('Send back'); "
    assert "“Say it is per account.”" in read("desk.html", replies, do(open_box))["panel"]
    seen = read("desk.html", replies, do(open_box + "await press('“Say it')"))
    assert seen["sent"] == [["/api/again/1", {"note": "Say it is per account.", "by": ""}]] and "took 21.4 seconds" in seen["said"]
    without = read("desk.html", recorded(card), do(open_box))["panel"]
    assert "No second try was recorded for this card." in without and "textarea" not in without


# ---- When something is slow, broken or empty


@pytest.fixture
def clock(tmp_path):
    """The page looks again by itself after a while. Here a test says when: later() is the next look."""
    (tmp_path / "clock.js").write_text("setTimeout = next => { globalThis.later = next }", encoding="utf-8")
    return lambda client, script: read("desk.html", client if isinstance(client, dict) else all_replies(client), do(script), more=[tmp_path / "clock.js"])


def test_a_card_that_could_not_be_read_comes_back_with_the_connection(card, clock):
    """It stayed an error for ever, because the page took it for drawn."""
    seen = clock(card, f"const real = fetch; fetch = async url => {{ if (url.startsWith('/api/answer/')) throw new TypeError('gone'); return real(url) }}; await pick('{key(card)}'); const then = $('panel').textContent; fetch = real; await later(); return then")
    assert "This card could not be opened." in seen["value"] and "what you typed" not in seen["value"] and "Approve this letter to 1 person" in seen["panel"]


def test_the_line_about_a_second_try_does_not_outlive_it(card, clock):
    """It went on saying that the agent works on it now, long after the new answer had come."""
    back = f"await pick('{key(card)}'); await press('Send back'); type('Shorter.'); await submit(); const then = $('said').textContent; "
    busy = f"const real = fetch; let still = true; fetch = async (url, o) => {{ const r = await real(url, o); if (url !== '/api/desk') return r; const d = await r.json(); if (still) d.work.again = ['{key(card)}']; return {{ok: true, json: async () => d}} }}; "
    seen = clock(card, busy + back + "await later(); const during = $('said').textContent; still = false; await later(); return [then, during]")
    assert all("The agent works on it now" in said for said in seen["value"]) and seen["said"].startswith("The agent is done with your note.")


# ---- Days and hours


FAR = pytest.mark.parametrize(("place", "hour"), [("Asia/Kolkata", "22:15"), ("America/Los_Angeles", "02:15"), ("Pacific/Kiritimati", "10:01"), ("Pacific/Honolulu", "00:02")])  # at this hour of world time it is another day there


def in_two_places(monkeypatch, place, reads):
    """What the same page says to a reader in London in winter, and to one in this place."""
    found = []
    for zone in ("UTC", place):
        monkeypatch.setenv("TZ", zone)
        found.append(reads())
    return found


@FAR
def test_a_card_names_one_day_and_the_hour_of_that_day_wherever_it_is_read(card, monkeypatch, place, hour):
    """The letter says "On 6 January 2026", the card above it said the 7th in India, and "collected on 2 June at 03:45" was on the third."""
    card.post("/api/approve/1", json={}).raise_for_status()
    at, answer = f"2026-06-02T{hour}:00+00:00", key(card)
    card.store.write("update answers set answered=?", f"2026-01-06T{hour}:00+00:00")
    card.store.write("update deliveries set sent=?, collected=?", at, at)
    card.store.write("update events set at=?", at)
    card.store.write("insert into questions(id,person,question,asked,version,state) values('late','bob','Are there stickers?',?,'2026.6.1','open')", at)
    run = {"id": "t1", "began": at.replace("+00:00", ".029036Z"), "seconds": 3, "model_calls": 1, "tokens": 9, "steps": [{"name": "page agent", "kind": "AGENT", "depth": 0, "ok": True, "at": 0, "seconds": 3, "model": "", "tokens": 9, "about": "", "scores": []}]}
    replies = all_replies(card) | {f"/api/trace/{answer}": [run]}
    script = do(f"await pick('{answer}'); $('journal').open = true; for (const d of $('panel').querySelectorAll('details')) d.open = true; await $('panel').querySelector('.trace').ontoggle(); const then = $('panel').seen(); await pick('q-late'); return then")
    here, there = in_two_places(monkeypatch, place, lambda: read("desk.html", replies, script))
    assert here == there
    assert "ann asked, and was answered on 6 January 2026." in here["value"] and "On 6 January 2026 " in line(here["value"])
    assert f"was collected on 2 June 2026 at {hour} UTC" in here["value"] and f"2 Jun 2026, {hour} UTC. 3 s" in here["value"] and "bob asked on 2 June 2026." in here["panel"] and f"2 Jun 2026, {hour} UTC" in here["journal"]


@FAR
def test_a_customer_reads_the_day_that_the_letter_names(told, monkeypatch, place, hour):  # noqa: F811
    told.store.write("update answers set answered=?", f"2026-01-06T{hour}:00+00:00")
    told.store.write("update deliveries set sent=?", f"2026-06-02T{hour}:00+00:00")
    here, there = in_two_places(monkeypatch, place, lambda: for_the_person(told)["thread"])
    assert here == there and "What I told you on 6 January 2026" in here and "Approved by a person, 2 June 2026" in here


def test_a_recording_says_when_its_steps_were_really_recorded(card):
    """The days of a recording are made up, and those of its traces are not."""
    run = {"id": "t1", "began": "2026-12-23T22:59:47.029036Z", "seconds": 3, "model_calls": 1, "tokens": 9, "steps": []}
    run["steps"] = [{"name": "page agent", "kind": "AGENT", "depth": 0, "ok": True, "at": 0, "seconds": 3, "model": "", "tokens": 9, "about": "", "scores": []}]
    replies = recorded(card) | {f"/api/trace/{key(card)}": [run]}
    seen = read("desk.html", replies, do(f"await pick('{key(card)}'); const box = $('panel').querySelector('.trace'); box.open = true; await box.ontoggle()"))
    assert "Recorded on 23 Dec 2026, 22:59 UTC. 3 s" in seen["panel"]


def test_no_page_shows_the_hour_of_the_computer_that_the_program_runs_on(card):
    """After a limit nothing is sent to Future AGI before 19:36, and that was read beside a log with 14:05 UTC."""
    until = "nothing is sent before 19:36, because the limit of the plan is reached"
    card.store.write("update repairs set steps=?", json.dumps([{"step": "proof", "about": "", "ok": True, "at": 1}, {"step": "cloud check", "about": f"Future AGI has no part in this answer: {until}", "ok": True, "at": 2}]))
    step = {"name": "eval.groundedness", "kind": "GUARDRAIL", "depth": 0, "ok": True, "at": 0, "seconds": 0, "model": "", "tokens": 0, "about": f"not asked: {until}", "scores": []}
    run = {"id": "t1", "began": "2026-06-02T14:05:00.029036Z", "seconds": 3, "model_calls": 0, "tokens": 0, "steps": [step]}
    seen = read("desk.html", all_replies(card) | {f"/api/trace/{key(card)}": [run]}, do(f"await pick('{key(card)}'); for (const d of $('panel').querySelectorAll('details')) d.open = true; await $('panel').querySelector('.trace').ontoggle(); for (const d of $('panel').querySelectorAll('details')) d.open = true"))
    assert "was not asked, because the limit of the plan is reached." in line(seen["panel"]) and "not asked: the limit of the plan is reached" in seen["panel"] and "19:36" not in seen["panel"]


def test_a_guest_reads_why_a_card_is_open_and_is_not_asked_for_a_name():
    """The shared style hides .can from a guest, and the reason stood in such a box."""
    css, script = (PAGES / "desk.css").read_text(encoding="utf-8"), (PAGES / "desk.js").read_text(encoding="utf-8")
    assert re.search(r"\.guest :is\([^)]*\.hints[^)]*\)\{display:none\}", css) and "'can'" not in script and "el('section', 'why')" in script


def test_an_empty_desk_says_where_answers_come_from(desk):  # noqa: F811
    with desk() as c:
        assert "Past answers come from your bot, from a file, or from visitors who ask on this site. How to give them to Putright" in line(on_the_desk(c)["notices"])


def test_big_numbers_are_easy_to_read(card):
    row = {"person": "ann", "source": "file", "answered": "2026-01-06", "verdict": "broken", "tested_on": "2026.6.1", "answers": 1, "people": 1, "question": "How many exports?"}
    seen = on_the_desk(card, pending=[row | {"id": f"past-{i}"} for i in range(10_000)])
    assert "10,000 have no correction yet." in seen["under"] and seen["headline"] == "10,001 cards wait for your decision"
    assert "The work on these stopped before a correction was done." in on_the_desk(card, then=do("await press('To read')"), pending=[row | {"id": "past-1"}])["list"]
