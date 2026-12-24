"""What a connected bot gets: every approved change of an answer it gave, and not only the letters. No model and no network."""
import csv
import io
import json
from types import SimpleNamespace

import pytest
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, rows, stands_on  # noqa: F401

from putright import engine, facts, outbox, questions
from putright.message import around, rewritten
from putright.proof import Proof
from putright.store import Store


def approve_all(client):
    for r in client.store.rows("select id from repairs where approval='waiting' and status in ('repaired', 'taken back') order by id"):
        client.post(f"/api/approve/{r['id']}", json={}).raise_for_status()


@pytest.fixture
def two(desk):  # noqa: F811
    """Ann's conversation is open and Bob's is closed. Both read 10 exports, and the page now says 5. They asked in different words, so each has a card."""
    with desk(on="2026.6.1") as client:
        client.post("/api/answers", json=[given(10, "ann", open=True), given(10, "bob", open=False, question="How many exports a day?")]).raise_for_status()
        quiet(client)
        yield client


def test_a_quiet_correction_reaches_the_bot_without_a_letter(two):
    assert rows(two) == [], "nothing leaves before a person approves"
    approve_all(two)
    found = {r["person"]: r for r in rows(two)}
    assert {who: r["send"] for who, r in found.items()} == {"ann": True, "bob": False}
    assert "5 exports" in found["ann"]["message"] and found["bob"]["message"] == ""
    for r in found.values():
        assert r["old_answer"] == "The Free plan allows 10 exports per day." and r["new_answer"] == "The Free plan allows 5 exports per day."
        assert (r["kind"], r["page"], r["release"], r["part"]) == ("corrected", "2026-06-01", "", "") and r["lines"] == ["The Free plan allows 5 exports per day."]


def test_paging_goes_through_letters_and_quiet_ones_alike(two):
    approve_all(two)
    every = rows(two)
    assert [r["number"] for r in every] == sorted(r["number"] for r in every)
    assert [r["person"] for r in rows(two, every[0]["number"])] == [every[1]["person"]] and rows(two, every[1]["number"]) == []


def test_the_desk_does_not_count_a_quiet_one_as_told(two):
    approve_all(two)
    rows(two)
    shown = {r["person"]: r for r in two.get("/api/desk").json()["repairs"]}
    assert shown["ann"]["sent"] and shown["bob"]["sent"] is None and shown["bob"]["collected"]
    detail = two.get(f"/api/answer/{shown['bob']['answer']}").json()["repairs"][0]
    assert detail["sent"] is None and two.store.inbox("bob") == []


def test_a_quiet_one_can_be_undone_until_the_bot_has_it(two):
    bob = two.store.one("select r.id from repairs r join answers a on a.id=r.answer where a.person='bob'")["id"]
    two.post(f"/api/approve/{bob}", json={}).raise_for_status()
    two.post(f"/api/undo/{bob}").raise_for_status()
    assert rows(two) == []
    two.post(f"/api/approve/{bob}", json={}).raise_for_status()
    assert len(rows(two)) == 1 and two.post(f"/api/undo/{bob}").status_code == 409


def test_the_file_says_the_same_as_the_list(two):
    approve_all(two)
    found = list(csv.DictReader(io.StringIO(two.get("/api/outbox.csv").text.lstrip("\ufeff"))))
    listed = rows(two)
    assert tuple(found[0]) == outbox.COLUMNS and [r["send"] for r in found] == ["yes" if r["send"] else "no" for r in listed]
    assert [(r["person"], r["message"].replace("\r\n", "\n"), r["new_answer"]) for r in found] == [(r["person"], r["message"], r["new_answer"]) for r in listed]


def test_the_second_correction_replaces_what_the_bot_has_by_then(two, folder):  # noqa: F811
    """The bot collected 5 for Ann and not for Bob."""
    ann = two.store.one("select r.id from repairs r join answers a on a.id=r.answer where a.person='ann'")["id"]
    two.post(f"/api/approve/{ann}", json={}).raise_for_status()
    rows(two)
    approve_all(two)
    more_versions(folder, ("2026-09-01", page(4)))
    from putright.libraries import LIBRARIES, from_pages

    LIBRARIES["exporter"].releases.update(from_pages(folder).releases)
    load(two, "2026.9.1")
    approve_all(two)
    found = {r["person"]: (r["old_answer"], r["new_answer"]) for r in rows(two)}
    assert found == {"ann": ("The Free plan allows 5 exports per day.", "The Free plan allows 4 exports per day."), "bob": ("The Free plan allows 10 exports per day.", "The Free plan allows 4 exports per day.")}


def test_a_confirmed_answer_is_listed_only_if_asked_for(two):
    two.store.write("update repairs set proof=json_set(proof, '$.still_true', json('true'))")
    approve_all(two)
    assert [r["send"] for r in rows(two)] == [] and two.get("/api/desk").json()["file"] == 0
    found = two.get("/api/corrections", params={"confirmed": True}).json()
    assert {r["kind"] for r in found} == {"confirmed"} and len(found) == 2


def test_changed_words_of_a_letter_reach_the_bot_without_the_greeting(two):
    ann = two.store.one("select r.id, r.message from repairs r join answers a on a.id=r.answer where a.person='ann'")
    words = "Hello Ann,\n\n" + ann["message"].replace("The Free plan allows 5 exports per day.", "The Free plan now allows 5 exports per day.", 1)
    two.post(f"/api/approve/{ann['id']}", json={"message": words}).raise_for_status()
    (found,) = rows(two)
    assert found["message"].startswith("Hello Ann,") and found["new_answer"] == "The Free plan now allows 5 exports per day."


def test_code_without_the_letter():
    letter = "On 1 May 2025 I gave you code that does not work on x 2.\n\nInstall them first: `pip install a==1`\n\nCorrected code:\n\n```python\nfrom a import b\n\nb()\n```\n\nThis is about x 2."
    assert outbox.clean(letter, "from a import b\n\nb()", on_pages=False) == "Install them first: `pip install a==1`\n\n```python\nfrom a import b\n\nb()\n```"


def test_a_ledger_from_before_hands_over_its_quiet_corrections(tmp_path):
    old = Store(tmp_path / "old.db")
    for n, action in enumerate(("tell", "correct quietly"), 1):
        old.add_answer(id=f"a{n}", source="file", person=f"p{n}", question="How?", body="So.", answered="2026-01-06", release="1", check_kind="pages", check={}, thread_open=True, status="corrected")
        old.write("insert into repairs(answer,before_release,after_release,method,status,approval,action,message,proof,at) values(?,'1','2026.1.5','agent','repaired','approved',?,'Not so.','{\"lines\": []}','2026')", f"a{n}", action)
    old.write("insert into deliveries(repair,person,message,sent) values(1,'p1','Not so.','2026')")
    with old.lock, old.db:
        old.db.execute("alter table deliveries drop column send")
    old.db.close()
    again = Store(tmp_path / "old.db")
    assert [(r["person"], r["send"]) for r in again.hand_out()] == [("p1", True), ("p2", False)]


def test_a_question_that_was_corrected_before_starts_from_the_corrected_lines(two, monkeypatch):
    """The lines are looked up on the pages of today, and neither the question nor the words of the other person are passed on."""
    approve_all(two)
    given_to = []

    async def state(question, pages, watch=None, lessons=(), **_):
        given_to.append(lessons)
        every = pages.statements()
        (number,) = [i for i, s in enumerate(every) if "exports" in s.text]
        assert all(f"[{number}]" in x for x in lessons)
        return facts.Said(facts.Stated(answer=every[number].text, because=[number]), stands_on(pages.version), None, [], 1, 1)

    monkeypatch.setattr(questions, "state", state)
    two.get("/api/me")
    for question in ("How many exports are there on the Free plan?", "Is there a discount for schools?"):
        two.post("/api/ask", json={"question": question}).raise_for_status()
    for _ in range(300):
        if len(two.get("/api/me").json()["answers"]) == 2:
            break
    assert sorted(len(x) for x in given_to) == [0, 1] and "ann" not in str(given_to), "both corrections stand on the same line, so it is named once"
    kept = [json.loads(r["check_data"])["started_from"] for r in two.store.rows("select check_data from answers where source='live' order by question")]
    assert sorted(len(k) for k in kept) == [0, 1]


def test_a_corrected_answer_whose_line_is_gone_is_no_start(two):
    approve_all(two)
    from putright.libraries import LIBRARIES

    asked_again = "How many exports are there?"
    assert engine.remembered_lines(two.store, asked_again, LIBRARIES["exporter"].lab("2026.6.1"))
    assert engine.remembered_lines(two.store, asked_again, LIBRARIES["exporter"].lab("2026.1.5")) == []


def test_the_recorded_site_writes_the_same_columns():
    from pathlib import Path

    text = (Path(outbox.__file__).parent / "pages" / "recording.js").read_text(encoding="utf-8")
    assert "heads = [" + ", ".join(f"'{c}'" for c in outbox.COLUMNS) + "]" in text


def test_the_bot_gets_the_install_line_without_the_remarks_beside_it():
    """A letter about code lists what the customer has to know. What was not carried over is about their old code, and nobody else has that."""
    proof = Proof("ran", "2", 9, 2, [], changed=["`k` was 5 and is now 2"])
    out = SimpleNamespace(proof=proof, result=SimpleNamespace(supply=[], code="x = 1"), install=["lib-extra==1.0"], left_out=[])
    letter = rewritten("lib", "2", "Moved.", "", "x = 1", "1 May 2025", around(out))
    assert "- Install first: `pip install lib-extra==1.0`\n- Changed: " in letter
    assert outbox.clean(letter, "x = 1", False) == "Install first: `pip install lib-extra==1.0`\n\n```python\nx = 1\n```"
