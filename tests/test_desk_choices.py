"""What a person can decide on the desk beside yes and no: who hears about it, who is still owed an answer, whether the page is right, and that the letters of a file are sent. Pressed on the page itself, and what it sends goes to the program. No model and no network."""
import json
import shutil

import pytest
from test_desk_page import do, key, line, send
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
from test_page_texts import all_replies, on_the_desk, read
from test_what_goes_out import real, report  # noqa: F401
from test_who_hears import OLD, choose, shown, undo

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def pressed(before, after, script, replies=None):
    """The desk shows `before`, and once something was sent it shows `after`: what the program really says then."""
    then = f"const later = {json.dumps(after)}, real = fetch; let sent = false; fetch = async (url, options) => {{ const got = await real(url, options); sent ||= !!options; return sent && !options && url in later ? {{ok: true, json: async () => JSON.parse(JSON.stringify(later[url]))}} : got }}; {script}"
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
        assert "Nothing is sent yet. 1 person will get the letter once you approve." in line(seen["said"]) and "Approve and tell 1 person" in card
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
        assert json.loads(seen["value"]) == {f"{key(client)} answer": "Five a day, Ann."} and "Store my answer" in seen["panel"], "and its box is open again"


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
        assert "By the rule 1 of 2 people gets a letter. Tell them anywayCorrect it without a letter" in line(on_the_desk(client, key(client, other))["panel"])
        reply = choose(client, False, repair).json()
        assert shown(client)["person"] == first
        script = f"globalThis.sessionStorage = {{kept: '', getItem() {{ return this.kept }}, setItem(k, v) {{ this.kept = v }}}}; await pick('{key(client, other)}'); await press('Answer it myself'); type('Five a day.'); await press('Correct it without a letter'); return sessionStorage.kept"
        seen = pressed(before, all_replies(client), script, {f"/api/who/{repair}": reply})
        assert f"{first} asked" in seen["panel"] and "Approve quietly" in seen["panel"] and "A person chose to send no letter." in seen["panel"]
        assert json.loads(seen["value"]) == {f"{key(client, first)} answer": "Five a day."}, "what was typed goes along"
