"""Fast tests: no Docker, no network, no model."""
import asyncio
import time
from datetime import date

import pytest

from putright.decide import NOTHING, PERSON, QUIET, TELL, decide
from putright.moves import RELEASE, Move, best_path
from putright.pace import Pacer
from putright.proof import Rejected, prove
from putright.rewrite import apply
from putright.snippets import answer_imports, imports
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


def test_the_reason_says_when_in_plain_words():
    said = lambda day: decide(status="broken", repaired=True, answered=date(2026, 12, day), today=date(2026, 12, 22), thread_open=True).reason  # noqa: E731
    assert "from today" in said(22) and "from 1 day ago" in said(21) and "from 5 days ago" in said(17)
    assert "from today" in said(23)  # a visitor whose clock is ahead


def test_only_library_imports_are_collected():
    text = "Try\n```python\nimport os\nfrom lib.agent import A, B as C\nfrom other import D\n```\nand\n```python\nthis is not python\n```"
    assert answer_imports(text, "lib") == [("lib.agent", "A"), ("lib.agent", "B")]


def test_a_library_can_be_made_of_several_packages():
    code = "from lib_core.x import A\nimport lib\nfrom library import B\nfrom lib.y import C"
    assert imports(code, ("lib", "lib_core")) == [("lib", ""), ("lib.y", "C"), ("lib_core.x", "A")]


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
    root, roots, family, version = "lib.core", ("lib",), (), "2.0"

    def __init__(self, lines=(), ok=True, model_calls=0):
        self.lines, self.ok, self.model_calls = lines, ok, model_calls

    def probe(self, pairs):
        return dict.fromkeys(pairs, "ok")

    def run(self, code, stub=False):
        return {"ok": self.ok, "error": "boom", "printed": "", "lines": list(self.lines), "model_calls": self.model_calls}


GOOD = "from lib.core import A\na = A()"


@pytest.mark.parametrize(("code", "setup", "check", "says"), [
    ("a = 1", "", "assert a", "imports nothing"),
    ("from lib.core import Old\nb = Old()", "", "assert b", "still imports"),
    (GOOD, "class A: pass", "assert a", "setup defines"),
    (GOOD, "import sys\nsys.modules['lib'] = 1", "assert a", "sys.modules"),
    (GOOD, "from unittest.mock import patch", "assert a", "Do not patch"),
    (GOOD, "exec('x = 1')", "assert a", "exec"),
    ("from lib.core import A\na = A('stub reply')", "", "assert a", "speaks of the test"),
    ("from lib.core import MockThing\na = MockThing()", "", "assert a", "pretends"),
    ("from lib.core import A\n# uses the stand-in from setup\na = A()", "", "assert a", "speaks of the test"),
    ("from lib.core import A\na = A(client=A().client)", "", "assert a", "somewhere else"),
    ("from lib.core import A\na = A(api_key='test')", "", "assert a", "made-up key"),
    ("import os\nfrom lib.core import A\nos.environ['OPENAI_API_KEY'] = 'abc'\na = A()", "", "assert a", "made-up key"),
    (GOOD + "\nA.run = 1", "", "assert a", "attribute of a class"),
    (GOOD, "try:\n    pass\nexcept Exception:\n    pass", "assert a", "try/except"),
    ("from lib.core import A, B\na = A()", "", "assert a", "never uses"),
    (GOOD, "", "assert True", "at least one assert"),
    (GOOD, "", "a", "at least one assert"),
    ("from lib.core import A\na = A(", "", "assert a", "not valid Python"),
])  # fmt: skip
def test_the_gate_refuses_shortcuts(code, setup, check, says):
    with pytest.raises(Rejected, match=says):
        prove(code, setup, check, FakeLab([1, 2, 3]), [("lib.core", "Old")])


def test_ordinary_method_names_are_not_mistaken_for_tricks():
    code = "from lib.core import A\na = A()\na.exec('x')\na.memory = 1"
    assert prove(code, "", "assert a", FakeLab([1, 2, 3, 4, 5]), []).kind == "ran"


def test_docstrings_do_not_count_as_code_that_never_ran():
    code = 'from lib.core import A\ndef f():\n    """Says what it does."""\n    return A()\ng = f()'
    assert prove(code, "", "assert g", FakeLab([1, 2, 4, 5, 6]), []).lines_run == 2


def test_setup_may_import_the_same_library_name():
    assert prove(GOOD, "from lib.core import A", "assert a", FakeLab([1, 2, 3, 4]), []).kind == "ran"


def paced(*sent, **limits):
    pacer = Pacer(**limits)
    pacer.base.executemany("insert into sent values(?, ?)", sent)
    return pacer


def test_the_pacer_waits_when_full_or_blocked():
    pacer = paced((100.0, 0), (110.0, 0), per_minute=2)
    assert pacer.delay(120.0) == 40.0
    assert pacer.delay(161.0) == 0.0
    pacer.base.execute("update blocked set until = 200")
    assert pacer.delay(170.0) == 30.0


def test_the_pacer_keeps_inside_the_token_limit():
    pacer = paced((100.0, 60), (110.0, 30), tokens_per_minute=100)
    assert pacer.delay(120.0, 10) == 0.0
    assert pacer.delay(120.0, 50) == 40.0
    assert pacer.delay(120.0, 95) == 50.0


def test_work_nobody_waits_for_leaves_room_for_visitors():
    pacer = paced(*((100.0 + n, 0) for n in range(8)), per_minute=10)
    assert pacer.delay(120.0, urgent=False) == 40.0 and pacer.delay(120.0, urgent=True) == 0.0


def test_two_programs_share_one_limit(tmp_path):
    one, two = (Pacer(per_minute=2, kept_back=0, shared=tmp_path / "pace.db") for _ in range(2))
    asyncio.run(one.turn(5))
    asyncio.run(two.turn(5))
    assert one.spent() == two.spent() == (2, 10) and one.delay(time.time()) > 50
    two.block(80)
    assert one.delay(time.time()) > 70


AGENT = "from lib.core import Agent, Tool\nfrom lib.llms.openai import OpenAI\ndef add(a, b):\n    return a + b\ntool = Tool(fn=add)\nagent = Agent(tools=[tool], llm=OpenAI())\n"


@pytest.mark.parametrize("by_hand", ["tool.call(1, 2)", "add(1, 2)"])
def test_the_gate_refuses_a_tool_run_by_hand(by_hand):
    code, lab = AGENT + f"out = {by_hand}", FakeLab(range(1, 20), model_calls=1)
    with pytest.raises(Rejected, match="by hand"):
        prove(code, "", "assert out", lab, [])
    assert prove(code, "", "assert out", lab, [], old=f"Try {by_hand}").kind == "ran", "the old answer did it too"


def test_the_gate_refuses_a_model_that_is_set_up_and_never_called():
    code = AGENT + "out = agent.run('add 1 and 2')"
    with pytest.raises(Rejected, match="nothing ever calls it"):
        prove(code, "", "assert out", FakeLab(range(1, 20)), [])
    assert prove(code, "", "assert out", FakeLab(range(1, 20), model_calls=2), []).kind == "ran"


def test_a_rule_added_later_does_not_make_an_old_answer_look_broken():
    code = AGENT + "out = add(1, 2)  # uses the stand-in from setup"
    assert prove(code, "", "assert out", FakeLab(range(1, 20)), [], fresh=False).kind == "ran"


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


def test_tidy_drops_only_names_nothing_uses():
    from putright.rewrite import tidy

    code = "import os\nfrom lib.core import (\n    Used,\n    Idle,\n)\nfrom lib.llm import Chat\n\nx = Used()"
    assert tidy(code) == "from lib.core import Used\n\nx = Used()"
    assert "Chat" in tidy(code, "assert isinstance(x, Chat)")
    assert tidy("import a.b\na.b.go()") == "import a.b\na.b.go()"


def test_only_empty_stubs_a_base_class_requires_may_stay_unrun():
    import ast

    from putright.proof import _required_stubs

    code = "class A(Base):\n    def need(self):\n        return {}\n    def real(self):\n        return 'music'\n    def work(self):\n        x = go()\n        return None\ndef tool():\n    return {}"
    assert _required_stubs(ast.parse(code)) == {3}


def test_the_message_names_what_the_person_must_supply():
    from putright.message import rewritten

    text = rewritten("lib", "2", "Moved.", "", "run(index_1, index_2)", "1 May 2025", ["index_1", "index_2"])
    assert "expects these from your own project: `index_1`, `index_2`." in text
    assert "own project" not in rewritten("lib", "2", "Moved.", "", "run()", "1 May 2025", [])


def test_code_may_not_lean_on_an_import_that_only_setup_has():
    from putright.proof import Rejected, prove

    class NoLab:
        root, roots, version = "lib.core", ("lib",), "2"

    with pytest.raises(Rejected, match="only setup imports"):
        prove("from lib.core import Index\nx = Index(Document('a'))", "from lib.core import Document", "assert x", NoLab(), [])


def test_a_correction_may_not_be_riskier_than_the_answer_it_corrects():
    from putright.proof import less_safe

    assert less_safe("import subprocess\nsubprocess.run(['ls'])", "from lib import safe_exec") == "subprocess"
    assert less_safe("import subprocess\nsubprocess.run(['ls'])", "import subprocess") is None
    assert less_safe("import os\nos.system('ls')", "") == "os.system"
    assert less_safe("load(allow_dangerous_deserialization=True)", "") == "allow_dangerous_deserialization=True"
    assert less_safe("import os\nos.path.join('a')", "") is None


def test_trimming_old_lookups_keeps_the_signature():
    from putright.repair import brief

    kept = brief({"object": "a:B", "signature": "(self, tools, llm)", "methods": ["run"], "source": "x" * 5000}, "long")
    assert kept["signature"] == "(self, tools, llm)" and len(str(kept)) < 300
    assert brief({"a": 1}, "y" * 5000).startswith("yyy") and len(brief({"a": 1}, "y" * 5000)) < 900
