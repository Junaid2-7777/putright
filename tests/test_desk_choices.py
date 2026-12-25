"""What a person can decide on the desk beside yes and no: who hears about it, who is still owed an answer, whether the page is right, and that the letters of a file are sent. Pressed on the page itself, and what it sends goes to the program. No model and no network."""
import json
import shutil
from datetime import date

import pytest
from test_desk_page import clock, do, key, line, send  # noqa: F401
from test_handover import (  # noqa: F401
    approved,
    as_file,
    asked,
    desk,
    folder,
    given,
    load,
    more_versions,
    page,
    quiet,
    rows,
)
from test_jumps import HOW, reads_the_page  # noqa: F401
from test_owed import taken  # noqa: F401
from test_page_texts import all_replies, on_the_desk, read
from test_questions import ask
from test_what_goes_out import real, report  # noqa: F401
from test_who_hears import OLD, choose, shown, undo

from putright import story
from putright.facts import in_words

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def pressed(before, after, script, replies=None):
    """The desk shows `before`, and once something was sent it shows `after`: what the program really says then."""
    then = f"const later = {json.dumps(after)}, real = fetch, late = []; let sent = false; fetch = async (url, options) => {{ const got = await real(url, options); sent ||= !!options; if (sent && !options) late.push(url); return sent && !options && url in later ? {{ok: true, json: async () => JSON.parse(JSON.stringify(later[url]))}} : got }}; {script}"
    return read("desk.html", before | (replies or {}), do(then))


# ---- Who hears about it


def test_a_person_can_tell_them_anyway_and_go_back(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        before, repair = all_replies(client), shown(client)["id"]
        card = line(on_the_desk(client, key(client))["panel"])
        assert "By the rule nobody is messaged. Tell them anyway" in card and "Correct it without a letter" not in card and "Go back to the rule" not in card
        assert card.index("Approve quietly") < card.index("Tell them anyway"), "the decision itself stands first"
        reply = choose(client, True).json()
        seen = pressed(before, after := all_replies(client), "$('by').value = 'Kim'; await press('Tell them anyway')", {f"/api/who/{repair}": reply})
        assert seen["sent"] == [[f"/api/who/{repair}", {"tell": True, "by": "Kim"}]] and [r.status_code for r in send(client, seen)] == [200]
        card = line(seen["panel"])
        assert "Nothing is sent yet. 1 person will get the letter once you approve." in line(seen["said"]) and "Approve this letter to 1 person" in card
        assert "A person chose to tell them. Go back to the rule" in card and "Correct it without a letter" not in card, "for one person that is the rule itself"
        assert "By the rules they would get no letter: Answered 400 days ago and closed." in card, "the reason stands on the card"
        undo(client, repair)
        seen = pressed(after, all_replies(client), "await press('Go back to the rule')", {f"/api/undo/{repair}": {"approval": "waiting", "answers": 1}})
        assert seen["sent"] == [[f"/api/undo/{repair}", {"by": ""}]] and "The rule says again who hears about it." in seen["said"]
        assert "Approve quietly" in seen["panel"] and "Tell them anyway" in seen["panel"]


def test_a_person_can_correct_it_without_a_letter(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        before, repair = all_replies(client), shown(client)["id"]
        assert "By the rule they get a letter. Correct it without a letter" in line(on_the_desk(client, key(client))["panel"])
        reply = choose(client, False).json()
        seen = pressed(before, all_replies(client), "await press('Correct it without a letter')", {f"/api/who/{repair}": reply})
        assert seen["sent"][0][1]["tell"] is False and "Nobody will be messaged once you approve." in seen["said"]
        assert "Approve quietly" in seen["panel"] and "A person chose to send no letter. Go back to the rule" in line(seen["panel"])


def test_nothing_is_offered_that_the_program_would_refuse(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10))
        waits = client.get("/api/desk").json()["repairs"]
        for changed in ({"repairs": [r | {"may": []} for r in waits]}, {"repairs": [{k: v for k, v in r.items() if k not in ("may", "chosen")} for r in waits]}, {"looking_only": True}):
            seen = on_the_desk(client, key(client), **changed)["panel"]
            assert "without a letter" not in seen and "By the rule" not in seen, "the recorded run, one of an older program, and a guest"
        client.post("/api/approve/1", json={}).raise_for_status()
        assert "By the rule" not in on_the_desk(client, key(client))["panel"], "it is decided"


def test_a_choice_keeps_what_was_typed_but_not_the_words_of_the_old_letter(desk, real):  # noqa: F811
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        before, repair = all_replies(client), shown(client)["id"]
        reply = choose(client, True).json()
        typed = "globalThis.sessionStorage = {kept: '', getItem() { return this.kept }, setItem(k, v) { this.kept = v }}; await press('Change the words'); type('Another letter.'); await press('Answer it myself'); type('Five a day, Ann.'); await press('Tell them anyway'); return sessionStorage.kept"
        seen = pressed(before, all_replies(client), typed, {f"/api/who/{repair}": reply})
        assert json.loads(seen["value"]) == {f"{key(client)} answer": "Five a day, Ann."} and "Send my answer to ann" in seen["panel"], "its box is open again, and the choice holds for this answer too"


def test_of_several_people_the_card_goes_to_one_who_gets_the_letter(desk, real):  # noqa: F811
    """One card stands for all of them, and it is that of somebody who hears about it."""
    with desk(on="2026.6.1") as client:
        days = {"ann": "2026-01-06", "bob": "2026-03-04"}
        report(client, *(given(10, *who) for who in days.items()))
        first = shown(client)["person"]
        other = next(iter(days.keys() - {first}))
        report(client, given(10, first, days[first], open=False))  # this conversation was closed since
        before, repair = all_replies(client), shown(client)["id"]
        assert shown(client)["person"] == other
        assert "By the rule 1 of 2 people gets a letter. Tell all 2 anywayCorrect it without a letter" in line(on_the_desk(client, key(client, other))["panel"])
        reply = choose(client, False, repair).json()
        assert shown(client)["person"] == first
        script = f"globalThis.sessionStorage = {{kept: '', getItem() {{ return this.kept }}, setItem(k, v) {{ this.kept = v }}}}; await pick('{key(client, other)}'); await press('Answer it myself'); type('Five a day.'); await press('Correct it without a letter'); return sessionStorage.kept"
        seen = pressed(before, all_replies(client), script, {f"/api/who/{repair}": reply})
        assert f"{first} asked" in seen["panel"] and "Approve quietly" in seen["panel"] and "A person chose to send no letter." in seen["panel"]
        assert json.loads(seen["value"]) == {f"{key(client, first)} answer": "Five a day."}, "what was typed goes along"


def test_an_approval_says_how_many_letters_stood_on_the_card(desk, real, clock):  # noqa: F811
    """In another window somebody chose "Tell them anyway". This one still showed no letter, and its approval sent one."""
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        before, repair = all_replies(client), shown(client)["id"]
        choose(client, True).raise_for_status()
        refused = client.post(f"/api/approve/{repair}", json={"letters": 0})
        after = json.dumps(all_replies(client))
        late = f"const now = {after}, was = fetch; fetch = async (url, o) => o ? (await was(url, o), {{ok: false, status: 409, json: async () => ({json.dumps(refused.json())})}}) : {{ok: url in now, json: async () => now[url]}}; "
        seen = read("desk.html", before, do(late + "await press('Approve quietly')"))
        assert seen["sent"] == [[f"/api/approve/{repair}", {"message": None, "letters": 0, "by": ""}]] and [r.status_code for r in send(client, seen)] == [409]
        assert line(seen["said"]).strip() == "Who hears of this has changed since you opened the card. 1 letter would go out now, so nothing was approved.", "and the card has been loaded again already"
        card = line(seen["panel"])
        assert "Approve this letter to 1 person" in card and "A person chose to tell them. Go back to the rule" in card
        typing = "await press('Answer it myself'); type('Five a day.'); "  # the card is not drawn again while somebody types, however often the desk is read
        seen = clock(before, typing + late + "await later(); await press('Approve quietly'); await press('Approve this letter')")
        assert [body["letters"] for _, body in seen["sent"]] == [0, 1], "the number on the card, and not the one the page has read since"


def test_one_press_takes_back_one_thing(desk, real, clock):  # noqa: F811
    """The same address takes back the approval first and the choice after it. Whoever pressed twice while the desk was read again lost both."""
    with desk(on="2026.6.1") as client:
        report(client, given(10, "ann", OLD, open=False))
        choose(client, True).raise_for_status()
        waiting, repair = all_replies(client), shown(client)["id"]
        client.post(f"/api/approve/{repair}", json={"letters": 1}).raise_for_status()
        url, back = f"/api/undo/{repair}", "Undone. The card waits for you again."
        begin = f"""const real = fetch, open = {json.dumps(waiting)}, closed = {json.dumps(all_replies(client))}; let now = open, reads = true, comes = true, answers = true, drawn = []
          fetch = async (url, o) => {{ if (o) {{ await real(url, o); if (comes) now = url === '{url}' ? open : closed; if (!answers) throw new Error('gone') }} else if (!reads) throw new Error('gone'); if (url.startsWith('/api/answer/')) drawn.push(...off()); return {{ok: true, json: async () => o ? {{}} : now[url]}} }}
          const push = b => b.onclick({{target: b, preventDefault() {{}}}}), off = () => every('.undo').map(b => b.disabled); await press('Approve this letter'); const [card, top] = every('.undo'), were = off(); """

        def seen(script):
            found = clock(waiting, begin + script)
            assert found["sent"][0][0] == f"/api/approve/{repair}" and found["value"][0] == [False, False], "one in the line about the decision, and one on the card"
            return found["value"][1:], [to for to, _ in found["sent"][1:]], found["said"].strip(), line(found["panel"])

        value, sent, said, panel = seen("drawn = []; const first = push(top), during = off(); await push(card); await first; return [were, during, off(), drawn.length > 0 && drawn.every(Boolean)]")
        assert (value, sent, said) == ([[True, True], [], True], [url], back) and "A person chose to tell them. Go back to the rule" in panel, "the choice still stands"
        value, sent, said, panel = seen("reads = false; await push(card); const then = card.disabled; await push(card); reads = true; await later(); return [were, then, off()]")
        assert (value, sent, said) == ([True, []], [url], back) and "A person chose to tell them." in panel, "undone, and the desk could not be read after it"
        value, sent, said, panel = seen("answers = false; await push(top); const then = off(); await push(top); await push(card); await later(); return [were, then, off()]")
        assert (value, sent, said) == ([[True, True], []], [url], back) and "A person chose to tell them." in panel, "undone, and only the reply was lost"
        value, sent, said, _ = seen("answers = comes = false; await push(top); const then = off(); await later(); return [were, then, off()]")
        assert (value, sent) == ([[True, True], [False, False]], [url]) and said.startswith("Approved."), "it never arrived, so it can be pressed once more"


# ---- Who is still owed an answer


def test_whoever_was_told_that_there_is_no_better_answer_stands_on_a_list(taken):  # noqa: F811
    client = taken()
    told = client.get("/api/desk").json()["owed"][0]["told"]
    seen = on_the_desk(client)
    assert "Still owed 1" in line(seen["piles"]) and seen["headline"] == "Nothing waits for you" and seen["under"] == "1 person is still owed an answer."
    assert "Still owed an answer. These people were told that we have no better one." in seen["list"] and f"Told on {in_words(date.fromisoformat(told))}" in seen["list"]
    card = line(seen["panel"])
    assert f"ann asked, and was answered on 6 January 2026. Sent. The person has not opened the page yet. Still owed an answer Told on {in_words(date.fromisoformat(told))} that we have no better answer. Closest on the pages: “Ask us how many exports your plan has.”" in card or "Still owed an answer Told on" in card
    assert "Closest on the pages: “Ask us how many exports your plan has.” Prices" in card and card.index("Write the answer") < card.index("Mark as done")
    assert "Still owed" not in on_the_desk(client, owed=[])["piles"] and "Still owed" not in on_the_desk(client, then="1", owed=None)["piles"], "an older program does not say"
    guest = on_the_desk(client, looking_only=True)["panel"]
    assert "Closest on the pages:" in guest and "Write the answer" not in guest and "Mark as done" not in guest


def test_nobody_is_called_told_before_the_letter_is_on_its_way(taken):  # noqa: F811
    """Approved, and no bot and no file has taken it along. The page said that they were told."""
    client = taken(collected=False)
    assert client.get("/api/desk").json()["owed"][0]["told"] == ""
    seen = on_the_desk(client)
    card, listed = line(seen["panel"]), seen["list"]
    assert "Still owed an answer The letter that says so has not been taken along yet. Closest on the pages:" in card and "Told" not in card
    assert "Still owed an answer. The letter that says so has not been taken along yet." in line(listed) and "Not told yet" in listed and "were told" not in listed


def test_the_answer_is_written_on_that_card(taken):  # noqa: F811
    client = taken(given(10), given(10, "bob"))
    before, one = all_replies(client), client.get("/api/desk").json()["owed"][0]
    assert one["people"] == 2 and "2 people wait for it." in on_the_desk(client)["panel"]
    client_after = before["/api/desk"] | {"owed": []}
    seen = pressed(before, {"/api/desk": client_after}, "await press('Write the answer'); type('The Free plan allows 7 exports per day.'); await submit()", {f"/api/write/{one['answer']}": {"ok": True, "repair": 9, "answers": 2, "action": "tell"}})
    assert seen["sent"] == [[f"/api/write/{one['answer']}", {"text": "The Free plan allows 7 exports per day.", "anyway": False, "by": ""}]]
    assert "Your answer is approved." in seen["said"] and "Undo" in seen["said"] and "Still owed" not in seen["piles"]
    assert "Send my answer to 2 people" in on_the_desk(client, then=do("await press('Write the answer')"))["panel"]
    (url, body), = seen["sent"]  # fmt: skip
    assert client.post(url, json=body | {"anyway": True}).status_code == 200 and client.get("/api/desk").json()["owed"] == []


def test_it_is_marked_as_done_and_there_is_a_way_back(taken):  # noqa: F811
    client = taken()
    before, one = all_replies(client), client.get("/api/desk").json()["owed"][0]
    url = f"/api/owed/{one['repair']}/done"
    client.post(url, json={"by": "Kim"}).raise_for_status()
    after = all_replies(client)
    seen = pressed(before, after, "$('by').value = 'Kim'; await press('Mark as done')", {url: {"ok": True, "done": True, "answers": 1}})
    assert seen["sent"] == [[url, {"by": "Kim"}]] and "Marked as done. It is off the list. Undo" in line(seen["said"]) and "Still owed" not in seen["piles"]
    assert "nobody waits for a better answer here." in seen["panel"], "the card says so for good"
    seen = pressed(after, before, "await press('Done'); await press('Put it back on the list')", {url: {"ok": True, "done": False, "answers": 1}})
    assert seen["sent"] == [[url, {"done": False, "by": ""}]] and "It is on the list again." in seen["said"] and "Mark as done" in seen["panel"]
    assert send(client, seen)[0].status_code == 200 and len(client.get("/api/desk").json()["owed"]) == 1


def test_one_owed_answer_after_the_other(taken):  # noqa: F811
    client = taken(given(10), given(10, "bob", question="Exports a day, please?"))
    client.post(f"/api/approve/{next(r['id'] for r in client.get('/api/desk').json()['repairs'] if r['approval'] == 'waiting')}", json={}).raise_for_status()
    rows(client)
    before = all_replies(client)
    first, second = before["/api/desk"]["owed"]
    client.post(f"/api/owed/{first['repair']}/done", json={}).raise_for_status()
    seen = pressed(before, all_replies(client), "await press('Mark as done')", {f"/api/owed/{first['repair']}/done": {"ok": True, "done": True, "answers": 1}})
    assert f"{second['person']} asked" in seen["panel"] and "Mark as done" in seen["panel"], "the next one opens"


# ---- A figure on the page that changed by a lot


@pytest.fixture
def jumped(desk, folder, reads_the_page):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(50)))
    with desk() as client:
        load(client, "2026.9.1")
        ask(client, HOW)
        assert client.get("/api/desk").json()["questions"][0]["why"] == "jumped"
        yield client


def test_a_figure_that_jumped_is_shown_with_its_line(jumped):
    seen, (q,) = on_the_desk(jumped), jumped.get("/api/desk").json()["questions"]
    card = line(seen["panel"])
    assert "A figure on the page changed by a lot" in line(seen["list"])
    assert f"A figure on the page changed by a lot It was {q['jump']['from']}, and it is {q['jump']['to']} now. Is the page right?" in card
    assert "The page says now: The Free plan allows 50 exports per day.Open the page" in card and "The answer that was held back The Free plan allows 50 exports per day." in card
    order = [card.index(x) for x in ("The page is right", "Close it without an answer", "Answer it myself")]
    assert order == sorted(order) and "Send my answer" not in card, "one press is the main one, and the box for an answer is shut"
    assert "The page is right" not in on_the_desk(jumped, looking_only=True)["panel"]


def test_a_person_says_that_the_page_is_right(jumped):
    before, (q,) = all_replies(jumped), jumped.get("/api/desk").json()["questions"]
    url = f"/api/page-right/{q['id']}"
    seen = pressed(before, {"/api/desk": before["/api/desk"] | {"questions": []}}, "$('by').value = 'Kim'; await press('The page is right'); return late", {url: {"ok": True, "asked": 1}})
    assert seen["sent"] == [[url, {"by": "Kim"}]] and "You said the page is right. The agent now answers the question." in seen["said"]
    assert f"/api/question/{q['id']}" not in seen["value"] and "/api/desk" in seen["value"], "the program knows no such question any more once it is answered"
    assert send(jumped, seen)[0].json() == {"ok": True, "asked": 1}


def test_a_question_about_a_jump_can_still_be_answered_or_closed(jumped):
    q = jumped.get("/api/desk").json()["questions"][0]["id"]
    seen = on_the_desk(jumped, then=do("await press('Answer it myself'); type('It is 5 a day. The page has a slip.'); await submit()"))
    assert seen["sent"] == [[f"/api/reply/{q}", {"text": "It is 5 a day. The page has a slip.", "anyway": False, "by": ""}]]
    assert on_the_desk(jumped, then=do("await press('Close it')"))["sent"] == [[f"/api/close/{q}", {"by": ""}]]


def test_the_steps_say_that_the_answer_was_held_back(jumped):
    """It had the name of two lines that disagree, and only one line is there."""
    q = jumped.get("/api/desk").json()["questions"][0]["id"]
    steps = jumped.get(f"/api/question/{q}").json()["steps"]
    last = story.of_the_agent(steps, 0.0)[-1]
    assert (last["who"], last["what"], last["ok"]) == ("code", "held back", False) and last["what"] in story.SENT_BACK
    seen = line(on_the_desk(jumped, then=do("for (const d of $('panel').querySelectorAll('details')) d.open = true"))["panel"])
    assert "Plain code says no" in seen and "held this answer back. A figure on the page went from" in seen and "disagree" not in seen
    said = line(read("watch.html", {"/api/story": {"runs": [], "days": []}}, f"walk({json.dumps([last])}).textContent", fails=True)["value"])
    assert "Plain code says noholds this answer back. A figure on the page went from" in said and "do not agree" not in said


# ---- The letters of a file


def test_a_person_says_that_the_letters_of_a_file_are_sent(approved):  # noqa: F811
    done = lambda **more: line(on_the_desk(approved, then=do("await press('Done')"), **more)["bulk"])  # noqa: E731
    assert "The file" not in done(), "nobody has downloaded it"
    as_file(approved)
    before = all_replies(approved)
    (file,) = before["/api/desk"]["files"]
    assert "holds 1 letter. Once you have sent it, say so here, or a bot may send it again. I have sent the letters in this file" in done()
    assert "The file" not in done(looking_only=True) and "The file" not in done(files=None)
    url = f"/api/file/{file['id']}/sent"
    reply = approved.post(url, json={}).json()
    after = all_replies(approved)
    seen = pressed(before, after, "$('by').value = 'Kim'; await press('Done'); await press('I have sent')", {url: reply})
    assert seen["sent"] == [[url, {"sent": True, "by": "Kim"}]] and "Marked as sent. No bot sends it again." in line(seen["bulk"]) and "twice" not in seen["bulk"]
    seen = pressed(after, before, "await press('Done'); await (every('button').find(b => b.dataset.id === 'file-1')).onclick()", {url: {"letters": 1, "others": []}})
    assert seen["sent"] == [[url, {"sent": False, "by": ""}]] and "I have sent the letters in this file" in seen["bulk"]
    assert send(approved, seen)[0].json() == {"letters": 1, "others": []} and approved.get("/api/desk").json()["files"][0]["letters"] == 1


def test_whoever_may_have_got_a_letter_twice_is_counted(approved):  # noqa: F811
    as_file(approved)
    before, (row,) = all_replies(approved), rows(approved)
    approved.post("/api/sent", json={"numbers": [row["number"]], "channel": "chat"}).raise_for_status()
    url = f"/api/file/{before['/api/desk']['files'][0]['id']}/sent"
    reply = approved.post(url, json={}).json()
    seen = pressed(before, all_replies(approved), "await press('Done'); await press('I have sent')", {url: reply})
    assert "1 person may have got the letter twice, because “chat” had sent it before." in line(seen["bulk"])
    assert "its letters have gone out another way already, so do not send them from the file." in line(on_the_desk(approved, then=do("await press('Done')"))["bulk"]), "and whoever looks before sending is told"


def test_older_files_are_folded_away(approved):  # noqa: F811
    as_file(approved), as_file(approved)
    seen = on_the_desk(approved, then=do("await press('Done')"))["bulk"]
    assert seen.count("The file downloaded") == 1 and "Earlier files: 1" in seen


def test_a_letter_that_was_not_sent_after_all_says_so_in_the_list_and_on_the_card(approved):  # noqa: F811
    """The list said that nobody had collected it, right under the file that holds it, and the card said that it may have been sent."""
    as_file(approved)
    url, last = f"/api/file/{approved.get('/api/desk').json()['files'][0]['id']}/sent", key(approved)
    both = lambda: (line((seen := on_the_desk(approved, last))["panel"]), line(seen["queue"]))  # noqa: E731
    approved.post(url, json={}).raise_for_status()
    card, queue = both()
    assert "so it may have been sent, and this can no longer be undone." in card and "and collected for sending" in queue
    approved.post(url, json={"sent": False}).raise_for_status()
    card, queue = both()
    assert "and not sent yet" in card and "and not sent yet" in queue and "Neither your bot" not in queue
    assert "The new answer was collected, so this can no longer be undone." in card and "may have been sent" not in card
