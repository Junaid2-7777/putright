"""200 pulls, and now 20: a correction showed that to a person, and a new question got the 20 at once. No model and no network."""
import json

import pytest
from test_handover import asked, desk, folder, given, load, more_versions, page, quiet, stands_on  # noqa: F401
from test_questions import ask, settled

from putright import facts, questions
from putright.fact_gate import Names
from putright.jumps import between, leap
from putright.pages import Pages, Statement

N = Names(plans=("Free", "Pro"), paid=("Pro",), free="Free", counted=(("pull", "pulls?"),))
HOW = "How many exports do I get?"


@pytest.fixture
def reads_the_page(monkeypatch):
    """The agent repeats the line of the pages that are in use, or the price if somebody asks for that."""

    async def state(question, pages, watch=None, lessons=(), **_):
        about = "costs" if "cost" in question else "exports"
        line = next(s for s in pages.statements() if about in s.text)
        return facts.Said(facts.Stated(answer=line.text, because=[1]), [{"page": line.page, "under": line.under, "text": line.text}], None, [], 1, 1)

    monkeypatch.setattr(questions, "state", state)


def two(tmp_path, before, after):
    for day, text in (("2026-01-05", before), ("2026-06-01", after)):
        (tmp_path / day).mkdir()
        (tmp_path / day / "limits.md").write_text(f"# Limits\n\n{text}\n", encoding="utf-8")
    return Pages("x", tmp_path, "2026.1.5", N), Pages("x", tmp_path, "2026.6.1", N)


@pytest.mark.parametrize(("before", "after", "said"), [
    ("The Free plan allows 200 pulls per hour.", "The Free plan allows 20 pulls per hour.", ("200 pulls per hour", "20 pulls per hour")),
    ("The Free plan allows 200 pulls per hour.", "The Free plan allows 100 pulls per hour.", None),
    ("The Pro plan costs $12 per month.", "The Pro plan costs $120 per month.", ("$12 per month", "$120 per month")),
    ("The Free plan allows 200 pulls per hour.\n\nThe Pro plan allows 2000 pulls per hour.", "The Free plan allows 200 pulls per hour.\n\nThe Pro plan allows 2500 pulls per hour.", None),
    ("The Free plan allows 200 pulls per hour.", "The Free plan allows 200 pulls per hour.\n\nA build may start 5 pulls per hour.", None),  # a new line, and nothing took its place
    ("| Plan | Seats |\n| --- | --- |\n| Pro | 5 |", "| Plan | Seats |\n| --- | --- |\n| Pro | 50 |", ("Seats: 5", "Seats: 50")),
    ("You can pin up to 5 labels.", "You can pin up to 50 labels.", ("5 labels", "50 labels")),
    ("The old limits end on 2 March 2026.", "The old limits end on 20 March 2026.", None),
])  # fmt: skip
def test_a_figure_that_jumps_between_two_versions_is_found(tmp_path, before, after, said):
    old, new = two(tmp_path, before, after)
    assert [(x["from"], x["to"]) for x in between(old, new)] == ([said] if said else [])


PER_HOUR = "| Plan | Pulls per hour |\n| --- | --- |\n| Pro | {} |"


@pytest.mark.parametrize(("before", "after", "noticed"), [
    ("The Pro plan allows 100 pulls per hour.", "The Pro plan allows 100 pulls per day.", True),
    ("Pro costs $12 per month.", "Pro costs $12 per year.", True),
    ("The Pro plan allows 100 pulls per hour.", "Pro users can make 1000 pulls per hour.", False),
    (PER_HOUR.format(200), PER_HOUR.format(200).replace("hour", "day"), False),
    (PER_HOUR.format(200), PER_HOUR.format(2000).replace("Pulls per hour", "Hourly pulls"), False),
])  # fmt: skip
def test_the_details_say_when_a_jump_gets_through(tmp_path, before, after, noticed):
    """Weak point 5 in docs/details.md. Whoever makes the check see more has to change the text as well."""
    assert bool(between(*two(tmp_path, before, after))) is noticed


def test_only_the_figure_that_the_answer_gives_counts(tmp_path):
    """One line of a table holds many figures."""
    row = "| Plan | Pulls per hour | Price per month |\n| --- | --- | --- |\n| Pro | {} | {} |"
    old, new = two(tmp_path, row.format(200, "$10"), row.format(20, "$11"))
    line = next(s for s in new.statements() if "20" in s.text)
    lines = [{"page": line.page, "under": line.under, "text": line.text}]
    assert leap("Pro allows 20 pulls per hour.", lines, old, new)["to"] == "Pulls per hour: 20" and leap("Pro costs $11 per month.", lines, old, new) == {}
    assert Statement(**lines[0]).text == line.text


@pytest.mark.parametrize(("first", "found"), [("The Free plan allows 180 pulls per hour.", False), ("The Free plan allows 9 pulls per hour.", True), ("The Pro plan is for teams of 20.", True)])
def test_a_slip_that_is_over_holds_nobody_up(tmp_path, first, found):
    """180, then 18 by mistake, then 200. The last step is a jump as well, and there is nothing to look at any more."""
    (tmp_path / "2025-12-01").mkdir()
    (tmp_path / "2025-12-01" / "limits.md").write_text(f"# Limits\n\n{first}\n", encoding="utf-8")
    old, new = two(tmp_path, "The Free plan allows 18 pulls per hour.", "The Free plan allows 200 pulls per hour.")
    assert bool(between(old, new, [Pages("x", tmp_path, "2025.12.1", N)])) is found and between(old, new)


def test_a_first_answer_on_such_a_figure_waits_for_a_person(desk, folder, reads_the_page):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(50)))
    with desk() as client:
        load(client, "2026.6.1")
        assert "5 exports" in ask(client, HOW)["answers"][0]["body"], "10 to 5 is no jump"
        load(client, "2026.9.1")
        assert "a figure changed by a lot: 5 exports per day to 50 exports per day, under Prices" in " ".join(e["text"] for e in client.get("/api/desk").json()["events"] if e["kind"] == "jumped")
        client.cookies.clear()
        (left,) = ask(client, HOW)["waiting"]
        assert left["reason"].startswith("A figure on the pages of 1 September 2026 changed by a lot") and left["with_a_person"] and "50" not in left["reason"]
        assert "a person checks" not in left["reason"] and "not giving you an answer from it yet" in left["reason"], "nobody is promised what a person may never do"
        (q,) = client.get("/api/desk").json()["questions"]
        assert (q["why"], q["jump"]["from"], q["jump"]["to"]) == ("jumped", "5 exports per day", "50 exports per day") and 'not sent: "The Free plan allows 50 exports per day."' in q["reason"]
        assert client.get(f"/api/question/{q['id']}").json()["jump"] == q["jump"] and not client.get("/api/desk").json()["can_carry_on"]
        client.cookies.clear()
        assert "$12" in ask(client, "What does Pro cost?")["answers"][0]["body"], "the rest of the page is answered as before"


def test_the_page_is_right(desk, folder, reads_the_page):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(50)))
    with desk() as client:
        for version in ("2026.6.1", "2026.9.1"):
            load(client, version)
        ask(client, HOW)
        (q,) = client.get("/api/desk").json()["questions"]
        assert client.post(f"/api/page-right/{q['id']}", json={"by": "Kim"}).raise_for_status().json() == {"ok": True, "asked": 1}
        for _ in range(100):
            if (me := settled(client))["answers"]:
                break
        assert "50 exports" in me["answers"][0]["body"] and client.get("/api/desk").json()["questions"] == []
        assert "Kim looked at the page and says that it is right: it was 5 exports per day, and it is 50 exports per day now." in [e["text"] for e in client.get("/api/desk").json()["events"]]
        client.cookies.clear()
        assert ask(client, HOW)["answers"], "nobody has to look twice"
        assert client.post(f"/api/page-right/{q['id']}", json={}).status_code == 409


def test_an_approved_correction_with_the_same_line_says_so_too(desk, folder, reads_the_page):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(50)))
    with desk() as client:
        client.post("/api/answers", json=[given(5, "ann", "2026-07-01")]).raise_for_status()
        quiet(client)
        for version in ("2026.6.1", "2026.9.1"):
            load(client, version)
        client.store.write("update repairs set proof=json_set(proof, '$.jump', json(?)) where approval='waiting'", json.dumps({"from": "5 exports per day", "to": "50 exports per day"}))  # what facts.correct writes
        ask(client, HOW)
        assert len(client.get("/api/desk").json()["questions"]) == 1 and not client.get("/api/desk").json()["can_carry_on"]
        repair = client.store.one("select id from repairs where approval='waiting'")["id"]
        client.post(f"/api/approve/{repair}", json={}).raise_for_status()
        assert client.get("/api/desk").json()["can_carry_on"], "it can be asked again now"
        client.post(f"/api/undo/{repair}", json={}).raise_for_status()
        assert not client.get("/api/desk").json()["can_carry_on"]
        client.post(f"/api/approve/{repair}", json={}).raise_for_status()
        client.post("/api/carry-on").raise_for_status()
        for _ in range(100):
            if (me := settled(client))["answers"]:
                break
        assert "50 exports" in me["answers"][0]["body"]


def test_a_page_that_was_put_right_is_asked_again(desk, folder, reads_the_page):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(50)), ("2026-09-02", page(6)))
    with desk() as client:
        for version in ("2026.6.1", "2026.9.1"):
            load(client, version)
        ask(client, HOW)
        load(client, "2026.9.2")
        client.post("/api/carry-on").raise_for_status()
        for _ in range(100):
            if (me := settled(client))["answers"]:
                break
        assert "6 exports" in me["answers"][0]["body"]


def test_what_the_pages_did_before_we_came_holds_nobody_up(desk, folder, reads_the_page):  # noqa: F811
    more_versions(folder, ("2026-09-01", page(50)))
    with desk(begin="2026.9.1") as client:
        assert "50 exports" in ask(client, HOW)["answers"][0]["body"]
