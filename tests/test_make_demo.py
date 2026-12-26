"""scripts/make_demo.py, the way it is really started, with a stand-in for the models: see small_run.py."""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from small_run import made, script

from putright import cloud, evals, facts, pace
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
    ("update repairs set proof=json_set(proof, '$.why', 'unchecked') where id=2", "repair 2 ended only because nobody replied"),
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


def test_the_protocol_names_the_letters_that_are_too_long(demo, capsys):
    """A person looks at them before the recording is published. The old answer that a letter quotes is not counted, and neither is a text that nobody gets."""
    def said():
        demo.protocol()
        return re.search(r"Letters of more than 120 words, .*?: (.*?)\n\n", capsys.readouterr().out + "\n\n", re.S)[1]

    assert said() == "none"
    long, quoted = "word " * 121, f'On 10 February 2025 I told you: "{"word " * 121}" That is out of date, and I am sorry.\n\nIt is 200.'
    with sqlite3.connect(demo.LEDGER) as db:
        first, second, third = (row[0] for row in db.execute("select id from repairs where message!='' and method!='none' order by id limit 3"))
        db.execute("update repairs set message=?, proof=json_set(proof, '$.still_true', json('false')) where id in (?, ?)", (long, first, second))
        db.execute("update repairs set proof=json_set(proof, '$.still_true', json('true')) where id=?", (second,))
        db.execute("update repairs set message=? where id=?", (quoted, third))
    db.close()
    kept = json.loads(demo.PREPARED.read_text(encoding="utf-8"))
    kept["notes"][0]["changes"]["repairs"][-1] |= {"message": long, "proof": "{}"}
    demo.PREPARED.write_text(json.dumps(kept), encoding="utf-8")
    found = said()
    assert found.startswith(f"2\n  121 words, #{first}, ") and f"121 words, note \"{kept['notes'][0]['note']}\"" in found and f"#{third}," not in found


def test_without_a_key_nothing_is_started(monkeypatch):
    demo = script()
    monkeypatch.delenv("ADAPTION_API_KEY")
    monkeypatch.setattr(demo, "record", lambda *_: pytest.fail("it began"))
    monkeypatch.setattr("sys.argv", ["make_demo.py"])
    with pytest.raises(SystemExit, match="no model key"):
        demo.main()


def test_without_future_agi_nothing_is_started_unless_somebody_wants_that(monkeypatch, capsys):
    """Keys that it refuses would else show only after the last round, in a recording that a judge of Future AGI reads."""
    demo, began = script(), []
    monkeypatch.setattr(demo, "record", began.append)
    monkeypatch.setattr(demo.recorded, "not_committed", lambda *_: [])  # whoever runs the tests may be in the middle of a change
    monkeypatch.setattr("sys.argv", ["make_demo.py"])
    with pytest.raises(SystemExit, match="FI_API_KEY and FI_SECRET_KEY not set.*--without-future-agi"):
        demo.main()
    monkeypatch.setenv("FI_API_KEY", "a key")
    monkeypatch.setenv("FI_SECRET_KEY", "another")

    def refused(*_, **__):
        raise cloud.NotAsked("it refused the keys")

    monkeypatch.setattr(cloud, "ask", refused)
    with pytest.raises(SystemExit, match="it refused the keys"):
        demo.main()
    monkeypatch.setattr(cloud, "ask", lambda *_, **__: cloud.Verdict(1.0, "It is there."))
    monkeypatch.setenv("PUTRIGHT_CLOUD_CHECK", "off")
    with pytest.raises(SystemExit, match="switches it off"):
        demo.main()
    assert not began
    monkeypatch.setattr("sys.argv", ["make_demo.py", "--without-future-agi"])
    demo.main()
    monkeypatch.setenv("PUTRIGHT_CLOUD_CHECK", "")
    monkeypatch.setattr("sys.argv", ["make_demo.py"])
    demo.main()
    assert began == [demo.WORK] * 2


def test_code_that_is_in_no_commit_records_nothing(monkeypatch):
    demo = script()
    monkeypatch.setattr(demo, "record", lambda *_: pytest.fail("it began"))
    monkeypatch.setattr(demo.recorded, "not_committed", lambda *_: ["src/putright/facts.py"])
    monkeypatch.setattr("sys.argv", ["make_demo.py", "--without-future-agi"])
    with pytest.raises(SystemExit, match="these files are not in it: src/putright/facts.py. Commit them first"):
        demo.main()


def test_a_rehearsal_reaches_nobody_and_touches_no_data(monkeypatch, tmp_path):
    """The keys may stand in .env. A played run has no place in the dashboard that the judges open."""
    demo, began = script(), []
    for name in ("FI_API_KEY", "FI_SECRET_KEY", "ADAPTION_API_KEY"):
        monkeypatch.setenv(name, "a real one")
    for place, names in ((cloud, ("missing_keys", "ask", "resting")), (evals, ("missing_keys", "ask")), (pace, ("PacedClient",))):
        for name in names:
            monkeypatch.setattr(place, name, getattr(place, name))  # given back afterwards
    monkeypatch.setattr(demo, "WORK", tmp_path / "make-demo")
    monkeypatch.setattr(demo, "record", began.append)
    monkeypatch.setattr("sys.argv", ["make_demo.py", "--stand-in"])
    demo.main()
    assert began == [tmp_path / "make-demo-rehearsal"] == [demo.LEDGER.parent] == [demo.TRACES.parent] == [demo.PREPARED.parent]
    assert not os.getenv("FI_API_KEY") and not os.getenv("FI_SECRET_KEY") and os.environ["ADAPTION_API_KEY"] == "played"
    assert evals.ask is cloud.ask and evals.ask("groundedness", output="It is free.").why == "Played." and pace.PacedClient.__module__ == "stand_in"


# One program, and nothing of this computer

FAILED = {"name": "exception", "timestamp": "2026-12-25T10:00:00Z", "attributes": {"exception.type": "openai.APITimeoutError", "exception.message": "No reply. See C:\\Users\\jane\\log.txt",
          "exception.stacktrace": 'File "C:\\Users\\jane\\work\\pace.py", line 9', "exception.escaped": "False"}}  # fmt: skip
VERDICT = {"name": "gen_ai.evaluation.result", "timestamp": "2026-12-25T10:00:00Z", "attributes": {"gen_ai.evaluation.name": "facts_on_the_page", "gen_ai.evaluation.score.label": "pass", "gen_ai.evaluation.explanation": "The gate passed."}}


def step(name="ChatCompletion", ok=True, events=(), parent="0x1", **attributes):
    return {"name": name, "context": {"trace_id": "0xa", "span_id": "0x2", "trace_state": "[]"}, "parent_id": parent, "start_time": "2026-12-25T10:00:00Z", "end_time": "2026-12-25T10:00:01Z",
            "status": {"status_code": "OK" if ok else "ERROR"}, "attributes": attributes, "events": list(events)}  # fmt: skip


def test_a_failed_request_leaves_no_folder_of_this_computer(demo):
    """The tracer writes down every line of code that the failure went through."""
    kept = demo.slim(step(ok=False, events=[FAILED, VERDICT]) | {"status": {"status_code": "ERROR", "description": "it stands in C:\\Users\\jane\\log.txt"}})
    assert kept["events"][0]["attributes"] == {"exception.type": "openai.APITimeoutError", "exception.message": "No reply. See (a file on this computer)"}
    assert kept["events"][1] == VERDICT, "a verdict stays whole"
    assert "jane" not in json.dumps(kept) and "No reply" in json.dumps(kept)


def test_what_a_cached_request_cost_less_is_kept(demo):
    counts = {"gen_ai.usage.input_tokens": 900, "gen_ai.usage.input_tokens.cache_read": 700, "gen_ai.usage.output_tokens": 30}
    assert demo.slim(step(**counts, **{"gen_ai.usage.total_tokens": 930}))["attributes"] == counts


def spoil(demo, where, folder="C:\\Users\\jane\\work\\a.py"):
    if where == "ledger":
        with sqlite3.connect(demo.LEDGER) as db:
            db.execute("insert into events(at,kind,text) values('2025-04-02T10:00:00+00:00','error',?)", (f"It stopped in {folder}",))
        db.close()
    elif where == "steps":
        with demo.TRACES.open("a", encoding="utf-8") as file:
            file.write(json.dumps(step(events=[FAILED])) + "\n")
    else:
        found = demo.handed_out()
        found["notes"][0]["changes"]["repairs"][0]["reason"] = f"It stopped in {folder}"
        demo.PREPARED.write_text(json.dumps(found), encoding="utf-8")


@pytest.mark.parametrize("where, said", [("ledger", "events "), ("steps", 'The step "ChatCompletion"'), ("prepared", "prepared: ")])
def test_a_recording_that_names_a_folder_of_this_computer_is_refused(demo, where, said):
    spoil(demo, where)
    assert any(fault.startswith(said) and "names a folder of this computer: C:" in fault for fault in demo.faults()), demo.faults()


def test_runs_of_two_programs_are_refused(demo):
    lines = demo.TRACES.read_text(encoding="utf-8").splitlines()
    first = next(n for n, line in enumerate(lines) if not json.loads(line).get("parent_id"))
    lines[first] = re.sub(r'("putright.rules": ")\w+', r"\g<1>0123abcd", lines[first])
    demo.TRACES.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (fault,) = demo.faults()
    assert fault.startswith("More than one program made the runs: ") and "rules 0123abcd" in fault


def finished_by(demo, work, by):
    (work / "2025.1.21").mkdir(parents=True)
    if by is not None:
        (work / "2025.1.21" / "made-by.json").write_text(json.dumps(by), encoding="utf-8")


@pytest.mark.parametrize("other, said", [({"commit": "0123456789ab"}, "only the commit"), ({"rules": "01234567"}, "the gate"), ({"writer": "another-model"}, "the model that writes"), (None, "commit unknown")])
def test_a_round_that_another_program_finished_is_not_used(demo, tmp_path, monkeypatch, other, said):
    """After a last change of the engine, the same command would publish what the old one did."""
    finished_by(demo, tmp_path / "work", other if other is None else demo.this_program() | other)
    monkeypatch.setattr(demo, "running", lambda *_, **__: pytest.fail("it went on"))
    with pytest.raises(SystemExit, match="The finished round 2025.1.21 was made by another program") as stopped:
        demo.rounds(tmp_path / "work")
    assert said in str(stopped.value) and "--anew" in str(stopped.value)


def test_each_round_says_who_made_it_and_so_does_the_recording(ledger):
    known = json.loads(ledger.get("recording"))
    by = json.loads((made() / "work" / "2025.1.21" / "made-by.json").read_text(encoding="utf-8"))
    assert by == json.loads((made() / "work" / "2025.4.2" / "made-by.json").read_text(encoding="utf-8")) == known["made_by"] and by["program"] and by["rules"]
    marks = {(s["attributes"].get("putright.commit", ""), s["attributes"]["putright.rules"]) for s in steps() if not s["parent_id"]}
    assert marks == {(by["commit"], by["rules"])}


def test_to_begin_anew_keeps_the_whole_texts_of_a_finished_recording(demo, tmp_path, monkeypatch, capsys):
    """Future AGI deletes a trace after 14 days, and scripts/send_again.py needs these to send it once more."""
    work = tmp_path / "make-demo"
    monkeypatch.setattr(demo, "WORK", work)
    for version, _ in demo.ROUNDS[:-1]:
        (work / version).mkdir(parents=True)
    demo.begin_anew(work)
    assert list(tmp_path.glob("make-demo*")) == [], "an unfinished one is of no use"
    for version, _ in demo.ROUNDS:
        (work / version).mkdir(parents=True)
    demo.begin_anew(work)
    (aside,) = tmp_path.glob("make-demo*")
    assert aside.name.startswith("make-demo-until-") and (aside / "2025.4.2").is_dir() and aside.name in capsys.readouterr().out


def test_other_days_or_decisions_make_another_program(demo, monkeypatch):
    before = demo.this_program()["program"]
    monkeypatch.setattr(demo, "DECIDES", demo.DECIDES | {"2025.4.2": demo.EVERYTHING})
    assert demo.this_program()["program"] != before


def test_a_recording_that_is_refused_does_not_stay_among_the_data(demo, tmp_path, monkeypatch):
    """data/ is published with the next commit."""
    before, work = {file: file.read_bytes() for file in (demo.LEDGER, demo.TRACES)}, tmp_path / "work"
    demo.PREPARED.unlink()
    monkeypatch.setattr(demo.tracing, "start", lambda _: None)
    monkeypatch.setattr(demo, "rounds", lambda _: work)
    monkeypatch.setattr(demo, "prepared", lambda *_: ({}, []))

    def keep(*_):
        demo.PREPARED.write_text(json.dumps({"notes": []}), encoding="utf-8")
        spoil(demo, "ledger")

    monkeypatch.setattr(demo, "keep", keep)
    with pytest.raises(SystemExit, match="MUST NOT BE USED"):
        demo.record(work)
    assert {file: file.read_bytes() for file in before} == before and not demo.PREPARED.exists()
    assert sorted(file.name for file in work.iterdir()) == ["demo-prepared.json.refused", "demo-traces.jsonl.refused", "demo.db.refused"]


# A provider that breaks down in the middle


def reply(**row):
    return {"question": "Is it free?", "seconds": 2.0, "kind": "not on the page", "changes": {"questions": [{"id": "q", "state": "open", "why": "silent"} | row]}}


def test_a_question_that_nobody_answered_for_a_moment_is_asked_again():
    """The provider broke down while the first one was recorded. It would have been called a question that the pages leave open."""
    kept = {x["question"]: x for x in json.loads((made() / "demo-prepared.json").read_text(encoding="utf-8"))["questions"]}
    log = (made() / "log.txt").read_text(encoding="utf-8")
    assert kept["How many images can I pull without an account?"]["kind"] == "answered"
    assert log.count("How many images can I pull without an account?") == 2 and log.split("What a visitor can send")[1].count("Something could not be done") == 1  # once when it was asked and once in the protocol


@pytest.mark.parametrize("row, said", [({"state": "working"}, "while the agent still worked"), ({"why": "no model"}, "nobody replied"), ({"why": "unchecked"}, "nobody replied")])
def test_a_reply_that_is_none_is_refused(demo, row, said):
    demo.PREPARED.write_text(json.dumps({"questions": [reply()]}), encoding="utf-8")
    assert demo.faults() == []
    demo.PREPARED.write_text(json.dumps({"questions": [reply(**row)]}), encoding="utf-8")
    assert any(fault.startswith("prepared: Is it free?") and said in fault for fault in demo.faults()), demo.faults()


@pytest.mark.parametrize("proof, silent", [
    ({"why": "unchecked"}, True), ({"why": "no model"}, True), ({"why": "silent"}, False), ({"why": "disputed"}, False), ({}, False), ({"tried": {"reason": "The page says nothing about it."}}, False),
    ({"tried": {"reason": 'The second model gave no reply, twice, so nobody checked this answer and it was not sent: "It is free."'}}, True),
    ({"tried": {"reason": "A second model objected, and gave no opinion on the next try: the day is missing"}}, True),
])  # fmt: skip
def test_which_ends_only_mean_that_nobody_replied(demo, proof, silent):
    assert demo.nobody_replied({"proof": json.dumps(proof)}) == silent
    if silent and "tried" in proof:
        words = demo.SILENT.search(proof["tried"]["reason"])[0]
        assert words in Path(facts.__file__).read_text(encoding="utf-8"), "the program says it in other words by now"


def test_a_round_in_which_nobody_checked_an_answer_is_not_kept(demo, tmp_path, monkeypatch):
    """Carry on does not take these up, so the recording would show them as cases for a person."""
    ledger = Store(demo.LEDGER)
    ledger.write("update repairs set status='needs a person', proof=json_set(proof, '$.why', 'unchecked'), reason='The second model gave no reply.' where id=(select max(id) from repairs where approval='waiting')")

    @contextmanager
    def running(*_, **__):
        yield SimpleNamespace(store=ledger, post=lambda *_, **__: SimpleNamespace(raise_for_status=lambda: None))

    monkeypatch.setattr(demo, "running", running)
    monkeypatch.setattr(demo, "until_quiet", lambda _: {"cells": [], "repairs": [], "taken_up": 0})
    with pytest.raises(demo.Stopped, match="2025.1.21 is not kept, because 1 of its answers.*The second model gave no reply"):
        demo.rounds(tmp_path)
    assert demo.finished(tmp_path) == []
    ledger.db.close()


def test_a_question_at_work_counts_as_work(demo, monkeypatch):
    """The desk shows nothing of it, so after Carry on the script would have gone on at once."""
    states, asked = ["", "a question", "a question", ""], []
    quiet = {"work": {"running": "", "again": []}, "can_carry_on": True}
    seen = iter([quiet, quiet | {"can_carry_on": False}])
    monkeypatch.setattr(demo, "desk", lambda _: next(seen))
    monkeypatch.setattr(demo.time, "sleep", lambda _: None)
    client = SimpleNamespace(store=SimpleNamespace(one=lambda sql: states.pop(0) if "state='working'" in sql else None), post=asked.append)
    assert demo.until_quiet(client, tries=2)["taken_up"] == 1 and asked == ["/api/carry-on"] and not states


def test_a_reply_that_broke_off_is_made_anew_from_the_beginning(demo, tmp_path, monkeypatch):
    """So it holds no seconds of a wait and no steps of the first try."""
    traces, calls = tmp_path / "traces.jsonl", []
    traces.write_text("before\n", encoding="utf-8")

    def on_a_copy(*_):
        calls.append(1)
        with traces.open("a", encoding="utf-8", newline="\n") as file:
            file.write(f"try {len(calls)}\n")
        if len(calls) == 1:
            raise demo.Stopped("nobody replied")
        return {"seconds": 3.0}

    monkeypatch.setattr(demo, "on_a_copy", on_a_copy)
    monkeypatch.setattr(demo, "PAUSE", 0)
    assert demo.without_a_break(tmp_path, tmp_path, "questions", "Is it free?", "") == ({"seconds": 3.0}, b"try 2\n")
    monkeypatch.setattr(demo, "TRIES", 1)
    calls.clear()
    with pytest.raises(demo.Stopped):
        demo.without_a_break(tmp_path, tmp_path, "questions", "Is it free?", "")


def test_a_prepared_reply_belongs_to_its_words_and_its_ledger(demo, tmp_path, monkeypatch):
    """By its place alone, a note with new words got the reply to the old ones."""
    asked, last = [], tmp_path / "last"
    last.mkdir()
    (last / "ledger.db").write_bytes(b"one")
    monkeypatch.setattr(demo, "without_a_break", lambda _, __, what, question, given: asked.append(given) or ({"note": given}, f"steps of {given}".encode()))
    monkeypatch.setattr(demo, "WRONG", ())
    monkeypatch.setattr(demo, "QUESTIONS", ())
    monkeypatch.setattr(demo, "NOTES", (("How much?", "Shorter."), ("How many?", "Longer.")))
    assert [x["note"] for x in demo.prepared(tmp_path, last)[0]["notes"]] == ["Shorter.", "Longer."] and asked == ["Shorter.", "Longer."]
    monkeypatch.setattr(demo, "NOTES", (("How much?", "Much shorter."), ("How many?", "Longer.")))
    found, steps = demo.prepared(tmp_path, last)
    assert [x["note"] for x in found["notes"]] == ["Much shorter.", "Longer."] and asked[2:] == ["Much shorter."]
    assert [file.read_text(encoding="utf-8") for file in steps] == ["steps of Much shorter.", "steps of Longer."], "none of the reply that is not used any more"
    (last / "ledger.db").write_bytes(b"two")
    demo.prepared(tmp_path, last)
    assert asked[3:] == ["Much shorter.", "Longer."]


# What it says about the plan and about Future AGI


def steps():
    return [json.loads(line) for line in (made() / "demo-traces.jsonl").read_text(encoding="utf-8").splitlines()]


def test_the_plan_of_every_repair_and_its_steps_are_kept(ledger):
    by_agent = [json.loads(r["proof"]) for r in ledger.rows("select proof from repairs where method='agent'") if json.loads(r["proof"]).get("tokens")]
    assert len(by_agent) > 5 and all(proof["plan"]["points"] for proof in by_agent)
    with_plan = {s["context"]["trace_id"].removeprefix("0x") for s in steps() if s["name"] == "plan"}
    assert {proof["trace"] for proof in by_agent} <= with_plan


def test_a_draft_that_lacked_only_its_plan_can_be_told_from_one_with_a_wrong_fact(demo):
    lacks, wrong = step("fact gate", ok=False, events=[VERDICT]), step("fact gate", ok=False, events=[VERDICT | {"attributes": VERDICT["attributes"] | {"gen_ai.evaluation.score.label": "fail"}}])
    assert [demo.only_the_plan(demo.slim(s)) for s in (lacks, wrong, step("fact gate", events=[VERDICT]))] == [True, False, False]
    back = [s for s in steps() if s["name"] == "fact gate" and s["status"]["status_code"] == "ERROR"]
    assert back and all({"facts_on_the_page"} <= {e["attributes"]["gen_ai.evaluation.name"] for e in s["events"]} for s in back)
    assert {demo.only_the_plan(s) for s in back} == {s["attributes"]["output.value"].startswith("point ") for s in back}


def test_the_recording_says_what_future_agi_did(demo, ledger, monkeypatch):
    said = json.loads(ledger.get("recording"))["future_agi"]
    assert said["traces"] is False and said["drafts"] > 5 and said["objected"] == 2 and said["no_verdict"] == 0
    monkeypatch.setenv("FI_API_KEY", "a")
    monkeypatch.setenv("FI_SECRET_KEY", "b")
    monkeypatch.setattr(cloud, "missing_keys", lambda: pytest.fail("a rehearsal says that nothing is missing, and sends no run"))
    assert demo.future_agi([step("eval.groundedness", **{"output.value": "not asked: the limit of the plan is reached"})]) == {"traces": True, "drafts": 0, "objected": 0, "no_verdict": 1}


def test_the_protocol_says_what_somebody_should_look_at(demo, capsys):
    with demo.TRACES.open("a", encoding="utf-8") as file:
        file.write(json.dumps(demo.slim(step("eval.groundedness", **{"output.value": "not asked: the limit of the plan is reached"}))) + "\n" + json.dumps(demo.slim(step(events=[FAILED]))) + "\n")
    demo.protocol()
    said = capsys.readouterr().out
    assert re.search(r"Made by commit \w+, rules \w{8}\n", said) and re.search(r"Plain code read \d+ drafts and sent \d+ back, \d+ of them only over the plan", said)
    assert "The runs were NOT sent to its dashboard" in said and "1x not asked: the limit of the plan is reached" in said and "Requests to a model that failed: 1 openai.APITimeoutError" in said
    assert "plan: " in said and "From which day does it hold? open" in said
