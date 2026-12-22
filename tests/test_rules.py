"""Fast tests: no Docker, no network, no model."""
from datetime import date

import pytest

from putright.decide import NOTHING, PERSON, QUIET, TELL, decide
from putright.moves import RELEASE, Move, best_path
from putright.pace import Pacer
from putright.proof import Rejected, prove
from putright.rewrite import apply
from putright.snippets import answer_imports
from putright.store import Store

TODAY = date(2025, 7, 30)


def choose(**change):
    base = {"status": "broken", "repaired": True, "answered": date(2025, 7, 20), "today": TODAY, "thread_open": False}
    return decide(**(base | change)).action


@pytest.mark.parametrize(("change", "action"), [
    ({"status": "fine"}, NOTHING), ({"status": "unknown"}, PERSON), ({}, TELL), ({"answered": date(2025, 1, 1)}, QUIET),
    ({"answered": date(2025, 1, 1), "thread_open": True}, TELL), ({"repaired": False}, PERSON), ({"told_before": True}, NOTHING), ({"stays_on_old": True}, QUIET),
])  # fmt: skip
def test_who_hears_about_it(change, action):
    assert choose(**change) == action


def test_only_library_imports_are_collected():
    text = "Try\n```python\nimport os\nfrom lib.agent import A, B as C\nfrom other import D\n```\nand\n```python\nthis is not python\n```"
    assert answer_imports(text, "lib") == [("lib.agent", "A"), ("lib.agent", "B")]


def test_rewrite_changes_only_the_broken_import():
    code = "from lib import A, B as C\n\nx = A(C)  # keep me"
    new = apply(code, {("lib", "A"): Move(("lib", "A"), ("lib.core", "A"), RELEASE)})
    assert new == "from lib.core import A\nfrom lib import B as C\n\nx = A(C)  # keep me"


def test_rewrite_handles_brackets_and_indents():
    code = "def f():\n    from lib import (\n        A,\n        B,\n    )\n    return A"
    new = apply(code, {("lib", n): Move(("lib", n), ("lib.core", n), RELEASE) for n in "AB"})
    assert new == "def f():\n    from lib.core import A, B\n    return A"


def test_best_path_stays_close_to_what_the_person_used():
    paths = ["lib.core.settings", "lib.core.schema", "lib.core"]
    assert best_path("lib.core.schema", paths, "lib.schema") == "lib.core.schema"


class FakeLab:
    root, version = "lib.core", "2.0"

    def __init__(self, lines=(), ok=True):
        self.lines, self.ok = lines, ok

    def probe(self, pairs):
        return dict.fromkeys(pairs, "ok")

    def run(self, code, stub=False):
        return {"ok": self.ok, "error": "boom", "printed": "", "lines": list(self.lines), "model_calls": 0}


GOOD = "from lib.core import A\na = A()"


@pytest.mark.parametrize(("code", "setup", "check", "says"), [
    ("a = 1", "", "assert a", "imports nothing"),
    ("from lib.core import Old\nb = Old()", "", "assert b", "still imports"),
    (GOOD, "class A: pass", "assert a", "setup defines"),
    (GOOD, "import sys\nsys.modules['lib'] = 1", "assert a", "Do not patch"),
    (GOOD, "try:\n    pass\nexcept Exception:\n    pass", "assert a", "try/except"),
    ("from lib.core import A, B\na = A()", "", "assert a", "never uses"),
    (GOOD, "", "assert True", "at least one assert"),
    (GOOD, "", "a", "at least one assert"),
    ("from lib.core import A\na = A(", "", "assert a", "not valid Python"),
])  # fmt: skip
def test_the_gate_refuses_shortcuts(code, setup, check, says):
    with pytest.raises(Rejected, match=says):
        prove(code, setup, check, FakeLab([1, 2, 3]), [("lib.core", "Old")])


def test_setup_may_import_the_same_library_name():
    assert prove(GOOD, "from lib.core import A", "assert a", FakeLab([1, 2, 3, 4]), []).kind == "ran"


def test_the_pacer_waits_when_full_or_blocked():
    pacer = Pacer(per_minute=2)
    pacer.sent.extend([100.0, 110.0])
    assert pacer.delay(120.0) == 40.0
    assert pacer.delay(161.0) == 0.0
    pacer.blocked_until = 200.0
    assert pacer.delay(170.0) == 30.0


def test_the_gate_refuses_code_that_never_ran():
    with pytest.raises(Rejected, match="never ran"):
        prove("from lib.core import A\ndef f():\n    return A()\ng = f", "", "assert g", FakeLab([1, 2, 4, 5]), [])


def test_the_gate_refuses_a_failed_run_and_accepts_a_good_one():
    with pytest.raises(Rejected, match="failed on 2.0"):
        prove(GOOD, "", "assert a", FakeLab([1, 2, 3], ok=False), [])
    assert prove(GOOD, "x = 1", "assert a", FakeLab([1, 2, 3, 4]), []).label() == "ran on 2.0"


def seeded(source="live", action="tell", status="repaired"):
    s = Store()
    s.add_answer(id="a1", source=source, person="p1", question="q", body="old", answered="2025-07-20", release="1.0", check_kind="imports", check={"imports": []}, thread_open=True)
    r = s.write("insert into repairs(answer,before_release,after_release,method,status,message,action,at) values('a1','1.0','2.0','lookup',?,'new text',?,'t')", status, action)
    return s, r


def test_approving_twice_sends_once():
    s, r = seeded()
    s.approve(r)
    s.approve(r, "a different text")
    assert [d["message"] for d in s.inbox("p1")] == ["new text"]
    assert s.one("select body, original_body from answers") == {"body": "new text", "original_body": "old"}


@pytest.mark.parametrize(("source", "action"), [("history", "tell"), ("live", "correct quietly")])
def test_imported_people_and_quiet_corrections_are_never_messaged(source, action):
    s, r = seeded(source, action)
    s.approve(r)
    assert s.inbox("p1") == []


def test_an_unproven_repair_cannot_be_approved():
    s, r = seeded(status="needs a person")
    with pytest.raises(ValueError):
        s.approve(r)
