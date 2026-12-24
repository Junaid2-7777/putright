"""How much attention each repair needs: a confirmation closes itself, quiet ones without a flag can be approved together, and the rest is decided one at a time."""
import json

import pytest
from test_handover import asked, desk, folder, given, load, page, quiet, rows  # noqa: F401
from test_twins import written  # noqa: F401

from putright import engine, facts, levels
from putright.decide import QUIET, TELL
from putright.store import PROGRAM

MARKS = {"supported": True, "answers_it": True, "problem": ""}


def kept(client, sql="select * from repairs order by id"):
    return client.store.rows(sql)


@pytest.fixture
def confirming(folder, monkeypatch):  # noqa: F811
    """The page was only reworded, so the agent finds that the old answer still holds. extra: what else it writes down."""
    extra = {}
    (folder / "2026-06-01" / "prices.md").write_text(page(10).replace("The Free plan allows 10 exports", "On the Free plan you get 10 exports"), encoding="utf-8")

    async def correct(answer, check, gone, after, on, published, *_, **__):
        lines = [{"page": s.page, "under": s.under, "text": s.text} for s in after.statements() if "exports" in s.text]
        return {"method": "agent", "status": "repaired", "code": lines[0]["text"], "message": facts.told(answer["body"], lines, published), "reason": "", "steps": [],
                "proof": {"lines": lines, "still_true": True, "marks": MARKS} | extra}  # fmt: skip

    monkeypatch.setattr(engine, "correct", correct)
    return extra


@pytest.mark.parametrize(("proof", "check", "word"), [
    ({"jump": {"was": "10", "now": "1000"}}, {}, "10 to 1000"), ({}, {"harm": True}, "do harm"), ({"fails": ["load(x) refuses y"]}, {}, "refuses y"), ({"marks": MARKS | {"problem": "The start date is missing."}}, {}, "start date"),
    ({"marks": MARKS | {"contradiction": "Two lines disagree."}}, {}, "Two lines"), ({"marks": MARKS | {"answers_it": False}}, {}, "fully agree"), ({"review": {"does_the_job": "partly", "missing": "It drops the memory."}}, {}, "drops the memory"),
    ({"evals": [{"name": "groundedness", "score": 0.0, "why": ""}]}, {}, "groundedness"), ({"unchecked": ["99 euros"]}, {}, "99 euros"), ({}, {"doubted": "It is per week."}, "You had said"), ({"undone": True}, {}, "took an approval"),
    ({"kind": "ran", "review": None}, {}, "gave no reply about this code"),
])  # fmt: skip
def test_each_warning_is_a_flag(proof, check, word):
    (flag,) = levels.flags(proof, check)
    assert word in flag and flag.endswith(".") and "—" not in flag
    assert levels.level("repaired", QUIET, False, True) == levels.level("repaired", QUIET, True, True) == levels.ALONE


@pytest.mark.parametrize("proof", [{}, {"marks": MARKS}, {"marks": MARKS | {"problem": "None."}}, {"marks": None, "review": None}, {"review": {"does_the_job": "yes", "missing": ""}}, {"evals": [{"name": "faithfulness", "score": 0.0, "why": "It compares words."}]}, {"jump": None, "harm": False}])
def test_nothing_to_look_at_is_no_flag(proof):
    assert levels.flags(proof, {}) == []


def test_what_a_customer_reads_is_never_approved_with_others():
    assert levels.level("repaired", TELL, True, False) == levels.level("repaired", TELL, False, False) == levels.level("taken back", QUIET, False, False) == levels.ALONE
    assert (levels.level("repaired", QUIET, False, False), levels.level("repaired", QUIET, True, False)) == (levels.TOGETHER, levels.BY_ITSELF)


def test_a_confirmation_closes_itself_and_can_be_undone(desk, confirming):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann"), given(10, "bob", "2026-02-17"), given(10, "cat", question="How many a day?")]).raise_for_status()
        quiet(client)
        seen = load(client, "2026.6.1")
        assert {(r["approval"], r["decided_by"]) for r in kept(client)} == {("approved", PROGRAM)} and sorted(r["people"] for r in seen["repairs"]) == [1, 2]
        told = [e["text"] for e in client.store.rows("select text from events where kind='confirmed' order by id")]
        assert len(told) == 2 and all("Putright confirmed an answer by itself" in t for t in told) and not client.store.rows("select 1 from events where text like '%person approved%' or text like '%person confirmed%'")
        assert [(r["send"], r["kind"]) for r in client.store.outbox(confirmed=True)] == [(False, "confirmed")] * 3 and client.store.outbox() == []
        twins = next(r for r in seen["repairs"] if r["people"] == 2)
        assert client.get(f"/api/answer/{twins['answer']}").json()["repairs"][0]["undo"]
        assert client.post(f"/api/undo/{twins['id']}").json() == {"approval": "waiting", "answers": 2}
        after = {r["id"]: r for r in client.get("/api/desk").json()["repairs"]}[twins["id"]]
        assert after["approval"] == "waiting" and after["flags"] == ["You took an approval of this back."] and not after["together"] and after["decided_by"] == ""
        assert client.post("/api/approve-quiet").json() == {"approved": 0}
        client.post(f"/api/approve/{twins['id']}", json={}).raise_for_status()
        assert sorted(r["decided_by"] for r in kept(client)) == ["", "", PROGRAM]


def test_an_undone_confirmation_stays_open_after_a_restart(desk, confirming):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann")]).raise_for_status()
        quiet(client)
        load(client, "2026.6.1")
        client.post("/api/undo/1").raise_for_status()
    with desk() as client:
        quiet(client)
        assert [r["approval"] for r in kept(client)] == ["waiting"]


def test_a_confirmation_that_a_customer_disputes_waits_for_a_person(desk, confirming):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann")]).raise_for_status()
        quiet(client)
        answer = client.store.one("select id from answers")["id"]
        client.store.write("insert into questions(id,kind,person,question,asked,version,state,answer) values('q','objection','ann','?','2026-01-07','2026.1.5','open',?)", answer)
        (card,) = load(client, "2026.6.1")["repairs"]
        assert card["approval"] == "waiting" and card["flags"] == ["The person who got this answer said that something is wrong with it."]


def test_a_confirmation_with_a_remark_waits_for_a_person(desk, confirming):  # noqa: F811
    confirming["marks"] = MARKS | {"problem": "The start date is missing."}
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann")]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        assert (card["approval"], card["together"], card["flags"]) == ("waiting", False, ["The second model remarked: The start date is missing."])


def test_quiet_corrections_of_pages_are_approved_together_and_letters_are_not(desk, written):  # noqa: F811
    with desk() as client:
        closed = [given(10, f"p{n}", question=f"How many exports for team {n}?", open=False) for n in range(3)]
        client.post("/api/answers", json=[*closed, given(10, "ann", question="How many?")]).raise_for_status()
        quiet(client)
        seen = load(client, "2026.6.1")
        assert {r["person"]: r["together"] for r in seen["repairs"]} == {"p0": True, "p1": True, "p2": True, "ann": False}
        ids = {r["person"]: r["id"] for r in seen["repairs"]}
        client.store.write("update repairs set proof=json_set(proof, '$.jump', json('[10, 5000]')) where id=?", ids["p2"])
        assert client.post("/api/approve-quiet", json={"repairs": [ids["p0"], ids["p2"], ids["ann"]]}).json() == {"approved": 1}, "one the person has not seen waits, and so does one with a flag"
        assert client.post("/api/approve-quiet").json() == {"approved": 1}
        assert {r["approval"] for r in kept(client) if r["id"] in (ids["p2"], ids["ann"])} == {"waiting"}
        assert not any(r["send"] for r in rows(client))


def test_a_group_is_quiet_only_if_nobody_in_it_gets_a_letter(desk, written):  # noqa: F811
    with desk() as client:
        client.post("/api/answers", json=[given(10, "ann", open=False), given(10, "bob", open=True)]).raise_for_status()
        quiet(client)
        (card,) = load(client, "2026.6.1")["repairs"]
        assert not card["together"] and card["letters"] == 1 and client.post("/api/approve-quiet").json() == {"approved": 0}


def test_a_new_twin_joins_a_confirmation_that_closed_itself(desk, confirming):  # noqa: F811
    with desk(on="2026.6.1") as client:
        for who in ("ann", "bob"):
            client.post("/api/answers", json=[given(10, who)]).raise_for_status()
            quiet(client)
        (card,) = client.get("/api/desk").json()["repairs"]
        assert card["people"] == 2 and json.loads(kept(client)[1]["proof"])["still_true"] and len(client.store.rows("select 1 from events where kind='confirmed'")) == 1
