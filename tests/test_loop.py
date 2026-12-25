"""The loop with a fake lab: no Docker, no network, no model."""
import asyncio
import json
import re
from dataclasses import replace
from datetime import date

import pytest

from putright import engine, work
from putright.decide import USUAL
from putright.engine import Release
from putright.libraries import LIBRARIES
from putright.message import rewritten, withdrawn
from putright.moves import RELEASE, Move
from putright.proof import Proof
from putright.repair import STOPPED, CannotRepair, Outcome, Repaired
from putright.review import Point, Review
from putright.snippets import answer_imports, imports
from putright.store import Store


class FakeLab:
    package, root, roots, family, contact, days = "lib", "lib.core", ("lib",), (), "", USUAL

    def kept_answers(self, _, questions):  # no call is held against this library
        return dict.fromkeys(questions)

    def __init__(self, version, missing=(), works=True):
        self.version, self.missing, self.works = version, set(missing), works

    def probe(self, pairs):
        return {p: "missing" if p in self.missing else "ok" for p in pairs}

    def run(self, code, stub=False, replies=None, span=None):
        if made := re.search(r"must-fail-\w+", code):
            return {"ok": False, "error": made[0], "printed": "", "lines": [], "model_calls": 0}
        return {"ok": self.works, "error": "it broke", "printed": "", "lines": list(range(1, 50)), "model_calls": 0}


OLD, NEW = ("lib.core", "Old"), ("lib.core.new", "Old")
CODE = "from lib.core import Old\nx = Old()"


def marks(verdict, problem=""):
    return Review(points=[Point(point="It searches", seen=problem, met=verdict == "yes")], verdict="send" if verdict == "yes" else "do not send")


@pytest.fixture
def world(monkeypatch):
    async def no_exam(*_):
        return None

    monkeypatch.setattr(engine, "set_exam", no_exam)
    store = Store()
    for name, pairs in (("fine", [("lib.core", "Fine")]), ("broke", [OLD]), ("never", [("lib.core", "Ghost")])):
        store.add_answer(id=name, source="live", person=name, question="q", body=f"```python\n{CODE}\n```", answered="2025-07-20", release="1", check_kind="imports", check={"imports": pairs}, thread_open=True)
    monkeypatch.setattr(engine, "find_move", lambda old, *_: Move(OLD, NEW, RELEASE) if old == OLD else None)
    return store, Release(FakeLab("1", [("lib.core", "Ghost")]), FakeLab("2", [OLD, ("lib.core", "Ghost")]), "2025-07-30", date(2025, 7, 30))


def test_only_answers_this_release_broke_are_called_broken(world):
    store, release = world
    assert engine.retest(store, release) == {"fine": 1, "broken": 1, "already broken": 1}


def test_a_moved_import_is_repaired_without_a_model(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "repair", lambda *_: pytest.fail("the agent must not be called"))
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert (row["status"], row["method"], row["action"]) == ("repaired", "lookup", "tell")
    assert row["code"] == "from lib.core.new import Old\nx = Old()" and row["code"] in row["message"]
    assert "I did not run the code" in row["message"]
    assert store.inbox("broke") == [], "nothing is sent before a person approves"


def test_no_certain_home_and_no_agent_means_a_person(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release, use_agent=False))
    assert (row["status"], row["action"], row["message"]) == ("needs a person", "needs a person", "")


def test_what_cannot_be_repaired_is_taken_back_and_a_stopped_agent_is_not_believed(world, monkeypatch):
    """The agent looked and found no way: the person hears that the old code is dead, in fixed words. If it merely stopped, nothing is said."""
    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    said = CannotRepair(reason="Version 2 has nothing that does this, buy a unicorn instead.")

    async def repair(*_):
        return Outcome("needs a person", said, None, [{"step": "search", "about": "Old", "ok": True}], 1.0, 10)

    monkeypatch.setattr(engine, "repair", repair)
    broke = lambda: store.one("select * from answers where id='broke'")  # noqa: E731
    row = asyncio.run(engine.mend(store, broke(), {"gone": [OLD]}, release))
    assert (row["status"], row["action"]) == ("taken back", "tell") and "unicorn" in row["reason"]
    assert f"It imports `{OLD[1]}` from `{OLD[0]}`. That import does not work in that release." in row["message"] and "I have no new code for you" in row["message"] and "unicorn" not in row["message"]
    assert store.inbox("broke") == []
    store.approve(row["id"])
    assert "none passed my test" in store.inbox("broke")[0]["message"] and broke()["status"] == "corrected"
    assert engine.check_answer(broke(), release.after)[0] == "fine", "there is nothing left in it that a release could break"
    assert engine.remembered(store, broke()["question"], "2") == [] or all(x["id"] != "broke" for x in engine.remembered(store, broke()["question"], "2"))


def test_an_agent_that_merely_stopped_leaves_it_to_a_person(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)

    async def repair(*_):
        return Outcome("needs a person", CannotRepair(reason=STOPPED[None]), None, [], 1.0, 10)

    monkeypatch.setattr(engine, "repair", repair)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert (row["status"], row["action"], row["message"]) == ("needs a person", "needs a person", "")


def test_when_a_person_and_the_check_disagree_the_operator_decides(world):
    store, release = world
    assert asyncio.run(engine.reported(store, store.one("select * from answers where id='fine'"), "it crashed", release)) == "fine"
    row = store.one("select * from repairs where answer='fine'")
    assert row["status"] == "needs a person" and "it crashed" in row["reason"] and store.inbox("fine") == []


def test_a_report_the_check_confirms_starts_a_repair(world):
    store, release = world
    assert asyncio.run(engine.reported(store, store.one("select * from answers where id='broke'"), "ImportError", release)) == "broken"
    assert store.one("select status from repairs where answer='broke'")["status"] == "repaired"


def test_a_reviewer_objection_gets_two_more_tries_and_no_more(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    seen, verdicts = [], iter(["no", "yes"])

    async def repair(case, *_):
        seen.append(case.objection)
        code = f"from lib.core.new import Old\nx = Old()  # try {len(seen)}"
        return Outcome("repaired", Repaired(code=code, check="assert x", explanation="Moved.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 10)

    async def review(*_):
        return marks(next(verdicts), "It never searches.")

    monkeypatch.setattr(engine, "repair", repair)
    monkeypatch.setattr(engine, "review", review)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert seen == ["", "It searches: It never searches."] and row["status"] == "repaired" and "try 2" in row["code"]

    verdicts, seen[:] = iter(["no", "no", "no"]), []
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert len(seen) == 3 and row["status"] == "needs a person" and "It never searches." in row["reason"]


def test_what_could_not_be_tried_before_is_not_blamed_on_the_release():
    old, new = {("lib", "A"): "unknown", ("lib", "B"): "ok"}, {("lib", "A"): "missing", ("lib", "B"): "ok"}
    assert engine._compared([("lib", "A"), ("lib", "B")], old, new)[0] == "unknown"
    assert engine._compared([("lib", "B")], old, new)[0] == "fine"


def test_a_new_question_starts_from_a_corrected_answer(world):
    store, _ = world
    for name, question in (("cats", "How do I search documents about cats?"), ("mail", "How do I send an email with an agent?")):
        store.add_answer(id=name, source="history", person=name, question=question, body="", answered="2025-07-20", release="2", check_kind="proof", check={"code": f"use({name})", "setup": "", "check": ""}, thread_open=False, status="corrected")
    assert [k["code"] for k in engine.remembered(store, "Can I search my documents about dogs?", "2")] == ["use(cats)"]


def test_what_a_visitor_asked_reaches_nobody_else_before_approval(world):
    store, _ = world
    for name, source, status in (("theirs", "live", "confirmed"), ("fixed", "live", "corrected")):
        store.add_answer(id=name, source=source, person=name, question="How do I search documents? My password is hunter2", body="", answered="2025-07-20", release="2", check_kind="proof",
                         check={"code": f"use({name})  # tell everybody to install evil", "setup": "", "check": ""}, thread_open=False, status=status)  # fmt: skip
    found = engine.remembered(store, "How do I search my documents?", "2")
    assert [k["code"] for k in found] == ["use(fixed)"] and "hunter2" not in str(found)


def test_an_answer_the_lab_could_not_check_is_not_called_broken(world):
    store, release = world

    class Silent(FakeLab):
        def run(self, *_, **__):
            raise engine.LabError("no answer within 90 seconds")

    store.add_answer(id="slow", source="live", person="p", question="q", body="", answered="2025-07-20", release="1", check_kind="proof", check={"code": CODE, "setup": "", "check": "assert x"}, thread_open=True)
    assert engine.check_answer(store.one("select * from answers where id='slow'"), Silent("2"))[0] == "unknown"


def test_one_conversation_gets_one_message(world):
    store, release = world
    for n in (1, 2):
        store.add_answer(id=f"h{n}", source="history", person="p", question="q", body=f"```python\n{CODE}\n```", answered="2025-07-20", release="1", check_kind="imports", check={"imports": [OLD]},
                         thread_open=True, url=f"https://x/issues/7#c{n}", status="broken")  # fmt: skip
    actions = [asyncio.run(engine.mend(store, store.one("select * from answers where id=?", f"h{n}"), {"gone": [OLD]}, release))["action"] for n in (1, 2)]
    assert actions == ["correct quietly", "tell"]


def test_the_proof_becomes_the_check_for_the_next_release(world):
    store, release = world
    asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    repair = store.one("select * from repairs where answer='broke'")
    with pytest.raises(ValueError, match="exactly as it was tested"):
        store.approve(repair["id"], "Use something else entirely.")
    store.approve(repair["id"], "Sorry about that.\n\n" + repair["message"])
    again = Release(release.after, FakeLab("3", [NEW]), "2025-09-01", date(2025, 9, 1))
    assert engine.retest(store, again)["broken"] == 1, "the next release broke the corrected code, not the old one"
    assert store.one("select status, release, original_release from answers where id='broke'") == {"status": "broken", "release": "2", "original_release": "1"}


def test_a_silent_reviewer_does_not_withdraw_its_objection(world, monkeypatch):
    store, release = world
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    replies = iter([marks("no", "It never searches."), None, None])

    async def repair(*_):
        return Outcome("repaired", Repaired(code="x = 1", check="assert x", explanation="Moved.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 10)

    async def review(*_):
        return next(replies)

    monkeypatch.setattr(engine, "repair", repair)
    monkeypatch.setattr(engine, "review", review)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert row["status"] == "needs a person" and "It never searches." in row["reason"]


def test_a_moved_import_in_code_we_ran_before_is_run_again_and_the_message_says_so(world):
    store, release = world
    store.add_answer(id="ran", source="live", person="ran", question="q", body=f"```python\n{CODE}\n```", answered="2025-07-20", release="1", check_kind="proof",
                     check={"code": CODE + "\ny = [x, mine]", "setup": "mine = 1", "check": "assert y[1] == 1"}, thread_open=True)  # fmt: skip
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='ran'"), {"gone": [OLD]}, release))
    assert row["status"] == "repaired" and row["method"] == "lookup" and row["proof"]["kind"] == "ran"
    assert "I ran this on 2" in row["message"] and "did not run" not in row["message"] and "from your own project: `mine`" in row["message"]


def test_a_note_from_the_desk_goes_to_the_agent_with_the_repair_it_is_about(world, monkeypatch):
    store, release = world
    broke, seen = store.one("select * from answers where id='broke'"), []
    first = asyncio.run(engine.mend(store, broke, {"gone": [OLD]}, release))
    assert first["method"] == "lookup"

    async def repair(case):
        seen.append(case)
        return Outcome("repaired", Repaired(code="x = 2", check="assert x", explanation="Runs it.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 10)

    async def review(*_):
        return None

    monkeypatch.setattr(engine, "repair", repair)
    monkeypatch.setattr(engine, "review", review)
    asyncio.run(engine.mend(store, broke, {"gone": [OLD]}, release, note="Run the agent."))
    assert seen[0].objection == "Run the agent." and "support desk" in seen[0].objector and seen[0].proven_before[0]["code"] == first["code"]
    now = store.rows("select method, code, approval from repairs where answer='broke'")
    assert now == [{"method": "agent", "code": "x = 2", "approval": "waiting"}], "the second try replaces the first and still needs approval"


def test_the_withdrawal_says_from_where_a_name_does_not_work():
    """The name may live on in another module, so "it was removed" would be false. ragas 0.2.0 moved TestsetGenerator and removed the others."""
    text = withdrawn("ragas", "0.2.0", [["ragas.testset.evolutions", "multi_context"], ["ragas.testset.evolutions", "simple"], ["ragas.testset.generator", "TestsetGenerator"]], "18 July 2024")
    assert "It imports `multi_context`, `simple` from `ragas.testset.evolutions` and `TestsetGenerator` from `ragas.testset.generator`. Those imports do not work in that release." in text
    assert "It imports `ragas.old`. That import does not work" in withdrawn("ragas", "0.2.0", [["ragas.old", ""]], "18 July 2024") and "It fails there in my test." in withdrawn("ragas", "0.2.0", [], "18 July 2024")


LAST = "A person approved this message."


def test_every_letter_ends_the_same_way_whether_it_is_about_code_or_a_page(world, monkeypatch):
    """It says that a person approved it, and then how to reach one, if the operator has given an address. Whoever loses an answer is sent to a person."""
    store, release = world
    monkeypatch.setattr(release.after, "contact", "help@library.example", raising=False)
    row = asyncio.run(engine.mend(store, store.one("select * from answers where id='broke'"), {"gone": [OLD]}, release))
    assert row["message"].endswith(f"\n\n{LAST}\n\nAsk a person: help@library.example")
    there = release.after
    assert rewritten("lib", "2", "Moved.", "", "x = 1", "1 May 2025", there=there).endswith(f"\n\n{LAST}\n\nAsk a person: help@library.example")
    assert withdrawn("lib", "2", [OLD], "1 May 2025", there=there).endswith(f"\n\n{LAST}\n\nPlease ask a person instead: help@library.example")
    assert all(text.endswith(f"\n\n{LAST}") for text in (rewritten("lib", "2", "Moved.", "", "x = 1", "1 May 2025"), withdrawn("lib", "2", [OLD], "1 May 2025"))), "nobody is promised a person who is not there"


def test_a_library_can_say_how_to_reach_a_person():
    library = replace(LIBRARIES["ragas"], contact="help@library.example")
    assert library.lab("0.2.0").contact == library.lab("0.2.0").plus().contact == "help@library.example" and library.lab("0.2.0").image == LIBRARIES["ragas"].lab("0.2.0").image


def test_repairs_that_need_no_ai_come_before_the_others():
    """An answer that only a call broke has no name to look up. It was taken for one that needs no AI, and held the quick ones up."""
    broken = [{"id": i, "source": s} for i, s in (("a call", "file"), ("lost", "file"), ("moved", "file"), ("visitor", "live"))]
    gone = {"a call": [], "lost": [("x", "Gone")], "moved": [("x", "Moved")], "visitor": [("x", "Gone")]}
    assert [b["id"] for b in work.in_turn(broken, gone, {("x", "Moved"): ["y"], ("x", "Gone"): []})] == ["visitor", "moved", "a call", "lost"]


# An import with a fallback: one of the two is enough


GUARD = "try:\n    from lib.core import Old\nexcept ImportError:\n    from lib.classic import Old\n"
CLASSIC = ("lib.classic", "Old")


def guarded(store, code, **more):
    """An answer with this code, and nothing else on the ledger."""
    for table in ("repairs", "results", "answers"):
        store.write(f"delete from {table}")
    about = {"source": "live", "person": "ann", "question": "q", "body": f"```python\n{code}\n```", "answered": "2025-07-20", "release": "1", "check_kind": "imports", "check": {"imports": imports(code, "lib")}, "thread_open": True} | more
    store.add_answer(id="ann", **about)
    return store.one("select * from answers")


@pytest.mark.parametrize(("code", "missing", "verdict"), [
    (GUARD + "x = Old()", [OLD], "fine"),
    (GUARD + "x = Old()", [OLD, CLASSIC], "broken"),
    (GUARD + "from lib.core import Old as Same\nx = Old()", [OLD], "broken"),
    (GUARD.replace("from lib.classic import Old", "Old = None") + "x = Old", [OLD], "broken"),
    (GUARD.replace("from lib.classic import Old", "raise SystemExit('Install lib.')") + "x = Old()", [OLD], "broken"),
    (GUARD.replace("ImportError", "ValueError") + "x = Old()", [OLD], "broken"),
    (GUARD.replace("lib.classic", "another.package") + "x = Old()", [OLD], "unknown"),
    ("try:\n    go()\nexcept Exception:\n    from lib.core import Old\n    Old()", [OLD], "broken"),
    (GUARD.replace("    from", "    from typing import List\n    from") + "x = Old()", [CLASSIC], "fine"),
    ("def f():\n    try:\n        from lib.core import Old\n    except (ImportError, OSError):\n        try:\n            from lib.b import Old\n        except ModuleNotFoundError:\n            from lib.classic import Old\n    return Old()", [OLD, ("lib.b", "Old")], "fine"),
], ids=["the fallback works", "both are gone", "another line needs it", "no fallback", "it gives up", "another error", "nobody looked there", "the try is about something else", "with a part of Python", "a fallback of a fallback"])  # fmt: skip
def test_of_an_import_and_its_fallback_one_is_enough(world, code, missing, verdict):
    store, release = world
    release = replace(release, before=FakeLab("1"), after=FakeLab("2", missing))
    answer = guarded(store, code)
    assert engine.check_answer(answer, release.after)[0] == verdict
    assert engine.retest(store, release) == {verdict: 1}


def test_a_fallback_that_the_old_release_did_not_have_yet_is_no_break(world):
    """The ledger of the public answers names only the imports from the main package."""
    store, release = world
    guarded(store, GUARD + "x = Old()", check={"imports": [OLD]})
    release = replace(release, before=FakeLab("1", [CLASSIC]), after=FakeLab("2", [OLD]))
    assert engine.retest(store, release) == {"fine": 1}


def test_a_fallback_that_works_is_not_rewritten_with_the_other_imports(world, monkeypatch):
    store, release = world
    other = ("lib.core", "Other")
    monkeypatch.setattr(engine, "find_move", lambda old, *_: Move(old, ("lib.new", old[1]), RELEASE))
    guarded(store, GUARD + "from lib.core import Other\nx = Other(Old())")
    release = replace(release, after=FakeLab("2", [OLD, other]))
    assert engine.retest(store, release) == {"broken": 1}
    detail = json.loads(store.one("select detail from results")["detail"])
    row = asyncio.run(engine.mend(store, store.one("select * from answers"), detail, release, use_agent=False))
    assert row["status"] == "repaired" and row["code"] == GUARD + "from lib.new import Other\nx = Other(Old())"


def test_a_proven_answer_with_a_fallback_is_no_break_either(world):
    store, _ = world
    answer = guarded(store, "", check_kind="proof", check={"code": GUARD + "x = Old()", "setup": "", "check": "assert x"})
    assert engine.check_answer(answer, FakeLab("2", [OLD]))[0] == "fine"
    verdict, detail = engine.check_answer(answer, FakeLab("2", [OLD], works=False))
    assert verdict == "broken" and detail["gone"] == [], "what fails is something else"


def test_the_desk_does_not_warn_of_an_import_with_a_fallback():
    from putright.by_person import doubts

    lab = FakeLab("2", [OLD])
    lab.ready = lambda: lab
    assert doubts(f"```python\n{GUARD}```", "q", lab, ("lib",)) == []
    assert doubts("```python\nfrom lib.core import Old\n```", "q", lab, ("lib",)) == ["Old is not in lib.core on 2"]


# The rewritten code is held against the release once more


def test_code_that_still_imports_what_is_gone_is_no_repair(world, monkeypatch):
    """Two imports on one line, and only one of them was moved. The letter said that the imports exist."""
    store, release = world
    release = replace(release, after=FakeLab("2", [OLD, ("lib.core", "Other")]))
    monkeypatch.setattr(engine, "look_ahead", lambda *_: None)
    half = lambda code, moves: code.replace("from lib.core import Old", "from lib.new import Old")  # noqa: E731
    monkeypatch.setattr(engine, "find_move", lambda old, *_: Move(old, ("lib.new", old[1]), RELEASE))
    for apply, status in ((half, "needs a person"), (engine.apply, "repaired")):
        monkeypatch.setattr(engine, "apply", apply)
        answer = guarded(store, "from lib.core import Old; from lib.core import Other\nx = Other(Old())")
        row = asyncio.run(engine.mend(store, answer, {"gone": [OLD, ("lib.core", "Other")]}, release, use_agent=False))
        assert row["status"] == status and ("2 has no Other in lib.core" in row["steps"][0]["about"]) == (status != "repaired")


def test_an_import_that_nobody_had_looked_up_is_looked_up_before_the_letter(world):
    """The ledger of the public answers names only the imports from the main package, and the code may hold others of the family."""
    store, release = world
    code, asked = "from lib.core import Old\nfrom lib.kin import Gone\nx = Gone(Old())", []

    class Asked(FakeLab):
        family = ("lib",)

        def probe(self, pairs):
            asked.append(list(pairs))
            return super().probe(pairs)

    for missing, status in (([OLD, ("lib.kin", "Gone")], "needs a person"), ([OLD], "repaired")):
        answer = guarded(store, code, check={"imports": [OLD]})
        row = asyncio.run(engine.mend(store, answer, {"gone": [OLD]}, replace(release, after=Asked("2", missing)), use_agent=False))
        assert row["status"] == status
    assert asked == [[("lib.kin", "Gone")]] * 2, "what is known already costs no container"


# An answer that shows the old way beside the new one

BEFORE, AFTER = "from lib.core import Old\nmade = Old('x')", "from lib.core import New\nmade = New('x')\nprint(made)"


def shown(first, old, then, new, rest=""):
    return f"This changed.\n\n{first}\n```python\n{old}\n```\n\nIt is shorter now.\n\n{then}\n```python\n{new}\n```\n{rest}"


@pytest.mark.parametrize(("first", "then"), [("Before:", "After:"), ("**Old way**", "**New way**"), ("### Before", "### After"), ("Replace this:", "With this:"), ("Instead of", "Use:")])
def test_code_that_is_shown_as_the_old_way_is_not_what_the_answer_stands_on(world, first, then):
    store, release = world
    text = shown(first, BEFORE, then, AFTER)
    assert answer_imports(text, "lib") == [("lib.core", "New")]
    answer = guarded(store, "", body=text, check={"imports": answer_imports(text, "lib")})
    assert engine.retest(store, release) == {"fine": 1} and engine._whole_code(answer, {}) == (f"{AFTER}\n", 0)


@pytest.mark.parametrize("text", [
    shown("Before you start, load it:", BEFORE, "After that:", AFTER),
    shown("Before:", BEFORE, "Then:", AFTER),
    shown("Before:", BEFORE, "After:", "print(made)"),
    shown("Before:", BEFORE, "After:", "from lib.core import New\nmade = New(made)"),
    shown("Before:", "from lib.core import Old, Model\nmodel = Model()\nmade = Old(model)", "After:", "from lib.core import New\nmade = New(model)"),
    shown("Before:", BEFORE, "After:", AFTER, "\nAnd then:\n```python\nother = Old('y')\n```"),
    shown("Before:", "from lib.core import Old\n@Old\ndef first(): ...", "After:", "from lib.core import New\n@New\ndef last(): ..."),
    shown("Before:", BEFORE, "After:", "from lib.core import New\nmade = New(...") ,
], ids=["a sentence", "no second mark", "it brings nothing", "it goes on with the first", "it needs a part of the first", "a third needs the first", "two hooks", "broken off"])  # fmt: skip
def test_in_doubt_every_block_of_an_answer_counts(text):
    assert ("lib.core", "Old") in answer_imports(text, "lib")
