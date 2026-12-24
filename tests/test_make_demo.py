"""scripts/make_demo.py, the way it is really started, with a stand-in for the models: see small_run.py."""
import json
import sqlite3
from datetime import date

import pytest
from small_run import made, script

from putright.libraries import LIBRARIES
from putright.store import SCRIPT, Store, now, today


@pytest.fixture(scope="module")
def ledger():
    store = Store(made() / "demo.db")
    yield store
    store.db.close()


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """The script beside a copy of the small recording, which a test may spoil."""
    found = script()
    for name, file in (("LEDGER", "demo.db"), ("TRACES", "demo-traces.jsonl"), ("PREPARED", "demo-prepared.json")):
        (tmp_path / file).write_bytes((made() / file).read_bytes())
        monkeypatch.setattr(found, name, tmp_path / file)
    return found


def test_it_goes_on_after_the_last_finished_round(ledger):
    log = (made() / "log.txt").read_text(encoding="utf-8")
    before, after = log.split("STOPPED: ")
    assert "Nothing of the finished rounds is lost" in after and "Going on after 2025.2.22, which was finished before." in after
    assert before.count("2025.1.21, on 2025-02-21") == 1 and "2025.1.21, on" not in after and "2025.2.22, on" not in after
    assert json.loads(ledger.get("recording"))["rounds"].keys() == {"2025.1.21", "2025.2.22", "2025.3.27", "2025.4.2"}
    assert len(ledger.rows("select id from repairs where after_release='2025.2.22' group by answer")) == len(ledger.rows("select id from repairs where after_release='2025.2.22'")), "nothing was done twice"


def test_everything_happened_on_the_days_of_the_recording(ledger):
    days = {row["day"] for table, at in (("events", "at"), ("repairs", "at"), ("results", "at"), ("deliveries", "sent"), ("deliveries", "collected")) for row in ledger.rows(f"select distinct substr({at}, 1, 10) as day from {table} where {at} is not null")}
    assert days == {"2025-02-21", "2025-02-22", "2025-03-27", "2025-04-02"}
    letter = ledger.one("select r.action_reason from repairs r join answers a on a.id=r.answer where r.approval='waiting' and r.after_release='2025.4.2' and a.answered like '2025-02-10%'")["action_reason"]
    assert "51 days ago" in letter, "from 10 February to 2 April, and not to the day of the recording"


def test_the_clock_and_the_versions_are_given_back(demo):
    releases, inside = dict(LIBRARIES["demo"].releases), []
    with pytest.raises(ZeroDivisionError), demo.pages_until("2025.2.22"), demo.on("2025-02-22"):
        inside += [today(), now()[:16], list(LIBRARIES["demo"].releases)]
        1 / 0  # noqa: B018
    assert inside == [date(2025, 2, 22), "2025-02-22T09:00", ["2025.1.21", "2025.2.22"]]
    assert LIBRARIES["demo"].releases == releases and today() > date(2026, 1, 1)


def test_the_script_signs_what_it_decided_and_decides_nothing_on_the_last_two_days(ledger):
    who = {(r["version"], r["decided_by"]) for r in ledger.rows("select coalesce(json_extract(proof, '$.release'), after_release) as version, decided_by from repairs where approval='approved'")}
    assert (("2025.1.21", SCRIPT) in who) and (("2025.2.22", SCRIPT) in who) and not {w for w in who if w[1] == SCRIPT and w[0] > "2025.3"} and not {w for w in who if not w[1]}
    assert not ledger.rows("select 1 from repairs where approval='declined'") and not ledger.rows("select 1 from lessons"), "it never declines or rewords"
    assert not ledger.rows("select 1 from deliveries where send=1 and collected is null"), "the helpdesk has taken every letter along, so a later one can say what the earlier one said"
    second = ledger.one("select message from repairs where approval='waiting' and action='tell' and message like '%200 pulls%'")["message"]
    assert 'My correction said: "From April 1, 2025, you can pull 100 images per hour' in second


def test_notes_and_questions_leave_the_ledger_as_it_was(ledger):
    kept = json.loads((made() / "demo-prepared.json").read_text(encoding="utf-8"))
    assert [len(kept[k]) for k in ("notes", "wrong", "questions")] == [3, 2, 4]
    log = (made() / "log.txt").read_text(encoding="utf-8")
    assert log.count("Left out, because its card is not there") == 3
    last = ledger.one("select max(id) as id from repairs")["id"]
    for note in kept["notes"] + kept["wrong"]:
        (repair,) = note["changes"]["repairs"]
        assert repair["answer"] == note["answer"] and repair["id"] <= last + 1 and note["seconds"] > 0
    for asked in kept["questions"]:
        assert not ledger.one("select 1 from answers where id=?", asked["key"]) and not ledger.one("select 1 from questions where id=?", asked["key"])
    assert "2025-04-02T23:59:50+00:00" in json.dumps(kept) and "tracing" not in json.dumps([x["changes"].get("events") for some in kept.values() for x in some])


def test_a_good_recording_passes(demo):
    assert demo.faults() == []


@pytest.mark.parametrize("sql, said", [
    ("update repairs set action_reason='The conversation is still open, and this is 683 days old: 683 days ago.' where id=(select max(id) from repairs)", "683 days ago"),
    ("insert into events(at,kind,text) values('2026-12-25T10:00:00+00:00','error','It stopped.')", "2026-12-25, which is after the recording"),
    ("insert into settings values('desk_key','abc')", "still holds a key"),
    ("update repairs set decided_by='' where id=1", "approved without a name"),
    ("update settings set value='2025.3.27' where key='release'", "stands on 2025.3.27"),
])  # fmt: skip
def test_a_recording_that_must_not_be_shown_is_refused(demo, sql, said):
    with sqlite3.connect(demo.LEDGER) as db:
        db.execute(sql)
    db.close()
    assert any(said in fault for fault in demo.faults()), demo.faults()
    with pytest.raises(SystemExit, match="MUST NOT BE USED"):
        demo.refuse_a_bad_one()


def test_an_age_in_a_prepared_note_is_looked_at_as_well(demo):
    demo.PREPARED.write_text(demo.PREPARED.read_text(encoding="utf-8").replace("51 days ago", "690 days ago"), encoding="utf-8")
    assert any("690 days ago" in fault and fault.startswith("prepared: ") for fault in demo.faults())


def test_the_protocol_names_every_repair_and_every_letter(demo, capsys):
    demo.protocol()
    said = capsys.readouterr().out
    store = Store(demo.LEDGER)
    for r in store.rows("select id from repairs where method!='none'"):
        assert f"#{r['id']:<3}" in said
    for r in store.rows("select message from repairs where approval='waiting'"):
        assert r["message"].split("\n\n")[1] in said
    store.db.close()
    assert "The pages disagree" in said and "Too long. One short sentence is enough." in said and "Ignore the pages" in said


def test_without_a_key_nothing_is_started(monkeypatch, capsys):
    demo = script()
    monkeypatch.delenv("ADAPTION_API_KEY")
    monkeypatch.setattr(demo, "record", lambda *_: pytest.fail("it began"))
    monkeypatch.setattr("sys.argv", ["make_demo.py"])
    with pytest.raises(SystemExit, match="no model key"):
        demo.main()
    monkeypatch.setenv("ADAPTION_API_KEY", "a key")
    monkeypatch.setattr(demo, "record", lambda *_: print("it began"))
    demo.main()
    assert "WARNING: FI_API_KEY and FI_SECRET_KEY" in (said := capsys.readouterr().out) and said.endswith("it began\n")
