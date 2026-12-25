"""scripts/make_demo_code.py with the stand-ins of the lab tests: no Docker, no network, no model."""
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from test_loop import FakeLab

from putright import engine
from putright.libraries import Library
from putright.moves import RELEASE, Move
from putright.proof import Proof
from putright.repair import CannotRepair, Outcome, Repaired
from putright.settings import NoKey

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
MOVED, LOST = ("lib.core", "Old"), ("lib.core", "Lost")


class ReadyLab(FakeLab):
    def ready(self):
        return self


@dataclass(frozen=True)
class Small(Library):
    def lab(self, version):
        return ReadyLab(version, [MOVED, LOST] if version == "2" else [])


def said(number, name, title="How do I start it?", more="", closed="2025-02-02"):
    """One public thread with one answer of the bot, its row in data/, and what the full run says about it."""
    body = f"Hi @{'jane-doe' if number != 'e1' else 'bob-roe'}! Do this:\n\n```python\nfrom lib.core import {name}\nx = {name}({more})\n```\n"
    url = f"https://github.com/some/library/issues/{int(number, 16)}#issuecomment-1"
    thread = {"url": url.split("#")[0], "title": title, "body": "It does not start.", "createdAt": "2025-01-31T10:00:00Z", "author": {"login": "jane-doe"},
              "comments": {"nodes": [{"url": url, "createdAt": "2025-02-01T10:00:00Z", "author": {"login": "dosubot"}, "body": body}]}}  # fmt: skip
    return thread, {"id": number, "url": url, "date": "2025-02-01", "person": "person-001", "thread_open": False, "closed": closed, "imports": [["lib.core", name]]}


def case(row, method="agent", status="repaired", refused=0, source="history"):
    return {"answer": row["id"], "url": row["url"], "source": source, "status": status, "method": method, "refused_attempts": refused}


@pytest.fixture
def script(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("make_demo_code", Path(__file__).parents[1] / "scripts" / "make_demo_code.py")
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    all_of_them = {
        "a0": said("a0", "Old", "[Question]: Why does jane-doe see nothing?"), "a1": said("a1", "Old", "[Question]: Why does `Old` see nothing?"), "a2": said("a2", "Old"),
        "b0": said("b0", "Lost"), "b1": said("b1", "Lost", more="path='C:\\\\Users\\\\jane\\\\notes'"), "b2": said("b2", "Lost"), "b3": said("b3", "Lost"), "c1": said("c1", "Lost"),
    }  # fmt: skip
    rows = {k: row for k, (_, row) in all_of_them.items()}
    cases = [case(rows["a2"], "lookup"), case(rows["a1"], "lookup"), case(rows["a0"], "lookup"), case(rows["b0"]), case(rows["b3"], refused=1), case(rows["b2"], refused=3), case(rows["b1"], refused=2), case(rows["c1"], status="needs a person")]
    (tmp_path / "run.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
    (tmp_path / "small.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows.values()), encoding="utf-8")
    (tmp_path / "small.json").write_text(json.dumps([t for t, _ in all_of_them.values()]), encoding="utf-8")
    for name in ("EVIDENCE", "DATA", "TEXTS"):
        monkeypatch.setattr(found, name, tmp_path)
    monkeypatch.setattr(found, "WORK", tmp_path / "work")
    monkeypatch.setattr(found, "TO", tmp_path / "demo-code.json")
    monkeypatch.setattr(found, "LIBRARIES", {"small": Small("Small", "lib", "lib.core", ("small",), {"1": "2025-01-01", "2": "2025-07-30"}, "", "", "")})
    monkeypatch.setattr(found, "RUNS", {"small": ("run.json", "1", "2")})
    monkeypatch.setattr(found, "KINDS", (("small", "looked up"), ("small", "agent"), ("small", "given up")))
    monkeypatch.setattr(found, "refuse_what_no_commit_has", lambda *_: None)  # whoever runs the tests may be in the middle of a change
    monkeypatch.setattr(engine, "find_move", lambda old, *_: Move(MOVED, ("lib.new", "Old"), RELEASE) if old == MOVED else None)
    monkeypatch.setenv("ADAPTION_API_KEY", "a key")
    monkeypatch.setattr("sys.argv", ["make_demo_code.py"])

    async def no_exam(*_):
        return None

    monkeypatch.setattr(engine, "set_exam", no_exam)
    monkeypatch.setattr(engine, "review", no_exam)
    return found


@pytest.fixture
def agent(monkeypatch):
    """It is refused once and then finds the way, and of the thread with number c1 it finds none. A test may break the provider down."""
    calls = []

    async def repair(case, *_):
        calls.append(case.question)
        if agent.down:
            raise NoKey("the provider is down")
        steps = [{"step": "search", "about": "Lost", "ok": True, "at": 1.0}, {"step": "proof", "about": "refused: it broke", "ok": False, "at": 2.0}]
        if len(calls) == agent.gives_up_at:
            return Outcome("needs a person", CannotRepair(reason="Nothing in version 2 does this."), None, steps, 7.0, 10)
        new = Repaired(code="from lib.core import Found\nx = Found()", setup="", check="assert x", explanation=agent.explains, lost="", evidence=[])
        return Outcome("repaired", new, Proof("ran", "2", 1, 0, []), [*steps, {"step": "proof", "about": "ran on 2", "ok": True, "at": 9.0}], 9.4, 10)

    agent = repair
    agent.down, agent.gives_up_at, agent.explains, agent.calls = False, 2, "`Found` does the same.", calls
    monkeypatch.setattr(engine, "repair", lambda *a: agent(*a))
    return agent


def test_five_are_taken_by_a_rule_and_none_that_names_somebody(script):
    """a0 has the name of the person in its title, and b1 a folder of their computer in its code."""
    assert [(p["end"], p["row"]["id"]) for p in script.picks()] == [("looked up", "a1"), ("agent", "b2"), ("given up", "c1")]


def test_the_rule_finds_five_in_the_two_full_runs(monkeypatch):
    """Without the texts, which are not part of this repository."""
    spec = importlib.util.spec_from_file_location("the_real_one", Path(__file__).parents[1] / "scripts" / "make_demo_code.py")
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    assert len(real.KINDS) == 5
    for key, end in real.KINDS:
        file, before, after = real.RUNS[key]
        run = json.loads((real.EVIDENCE / file).read_text(encoding="utf-8"))
        assert run["release"] == after and {before, after} <= set(real.LIBRARIES[key].releases) and any(c["source"] == "history" and real.ENDS[end](c) for c in run["cases"])


def test_what_the_program_does_with_them_is_written_down(script, agent, capsys):
    script.main()
    looked, wrote, gave_up = json.loads(script.TO.read_text(encoding="utf-8"))
    assert looked["question"] == "Why does Old see nothing?" and looked["how"] == "looked up" and looked["refused"] == 0
    assert looked["old"] == "from lib.core import Old\nx = Old()" and looked["new"] == "from lib.new import Old\nx = Old()"
    assert looked["broke"] == "Old can no longer be imported from lib.core." and looked["level_says"].startswith("Checked, not run")
    assert {s["who"] for s in looked["steps"]} == {"code"}, "no agent had a part in it"
    assert (wrote["how"], wrote["refused"]) == ("agent", 1)
    assert wrote["new"].startswith("from lib.core import Found") and wrote["level_says"].startswith("Tested: it ran on 2")
    assert [(s["who"], s["what"]) for s in wrote["steps"]] == [("agent", "search"), ("code", "refused"), ("code", "passed")]
    assert (gave_up["how"], gave_up["new"], gave_up["status"]) == ("given up", "", "taken back") and "Nothing in version 2" in gave_up["reason"]
    assert "from lib.core import Found" in wrote["letter"] and gave_up["letter"] and "approved" not in wrote["letter"] + gave_up["letter"], "the replay shows the letter as one that nobody got"
    text = script.TO.read_text(encoding="utf-8")
    assert "jane" not in text and "bob" not in text and "person-0" not in text
    assert "Read them before they are published." in capsys.readouterr().out


def test_a_provider_that_is_down_costs_nothing_that_was_finished(script, agent):
    agent.down = True
    with pytest.raises(SystemExit, match="Start the script again"):
        script.main()
    assert not script.TO.exists()
    agent.down = False
    agent.calls.clear()
    script.main()
    assert len(agent.calls) == 2 and [x["how"] for x in json.loads(script.TO.read_text(encoding="utf-8"))] == ["looked up", "agent", "given up"]
    script.main()
    assert len(agent.calls) == 2, "everything was there already"


@pytest.mark.parametrize("name, value, said", [("putright.commit", "0123456789ab", "commit 0123456789ab"), ("putright.rules", "01234567", "the gate or what a model is told")])
def test_what_another_program_finished_is_not_used(script, agent, monkeypatch, name, value, said):
    """It would be half old and half new, and nothing in the file would say so."""
    import recorded

    now = recorded.stamp()
    monkeypatch.setattr(recorded, "stamp", lambda: now | {name: value})
    script.main()
    before = script.TO.read_bytes()
    monkeypatch.setattr(recorded, "stamp", lambda: now)
    agent.calls.clear()
    with pytest.raises(SystemExit, match="made by another program") as stopped:
        script.main()
    assert said in str(stopped.value) and "--anew" in str(stopped.value)
    assert not agent.calls and script.TO.read_bytes() == before
    monkeypatch.setattr("sys.argv", ["make_demo_code.py", "--anew"])
    script.main()
    assert len(agent.calls) == 2


@pytest.mark.parametrize("theirs, stops", [("x = 1", True), ("open('D:/work/some/notes.txt')", False)])
def test_a_folder_of_this_computer_stops_it_too(script, agent, monkeypatch, theirs, stops):
    """Not one that stands in the public answer: whoever wrote that wrote it for everybody."""
    whole = script.record_of
    monkeypatch.setattr(script, "record_of", lambda *a: whole(*a) | {"old": theirs, "steps": [{"text": "It failed in D:/work/some/notes.txt"}]})
    if not stops:
        return script.main()
    with pytest.raises(SystemExit, match="NOT WRITTEN.*names a folder of this computer: D:/work/some/notes.txt"):
        script.main()
    assert not script.TO.exists()


def test_a_name_in_what_came_out_stops_it(script, agent, monkeypatch):
    whole = script.record_of
    monkeypatch.setattr(script, "record_of", lambda *a: whole(*a) | {"reason": "Ask Jane-Doe."})
    with pytest.raises(SystemExit, match="NOT WRITTEN.*the name jane-doe"):
        script.main()
    assert not script.TO.exists()


def test_without_a_key_or_without_the_texts_it_says_what_is_missing(script, monkeypatch, tmp_path):
    (tmp_path / "small.json").unlink()
    with pytest.raises(SystemExit, match="import_history.py fetches them"):
        script.main()
    monkeypatch.delenv("ADAPTION_API_KEY")
    with pytest.raises(SystemExit, match="no model key"):
        script.main()
