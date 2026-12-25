"""Rules of docs/gate.md that no example on the page can show, because they depend on what the lab saw, or on what stands beside an answer. Each test fails if its rule is taken out."""
import re

import pytest
from test_gate_page import NAMES, TODAY, Small, page_of
from test_rules import FakeLab

from putright import facts, wording
from putright.lab import LabError
from putright.proof import Rejected, prove

CODE = "from lib.core import A\na = A(1, 2)\nb = a.run()"


class Saw(FakeLab):
    """A lab that reports something it saw while the code ran."""

    def __init__(self, **saw):
        super().__init__(range(1, 9))
        self.saw = saw

    def run(self, *given, **more):
        return super().run(*given, **more) | self.saw


@pytest.mark.parametrize(("saw", "code", "reason"), [
    ({"raised": [("code", 3, "AttributeError", "no run")]}, CODE, "a task hid this error"),
    ({"idle": {"b": "None"}}, CODE, "The main step has to finish and give something back"),
    ({"ignored": ["A(3)"]}, CODE, "the library ignores this without a word: A(3)"),
    ({"sides_not_taken": [(3, 16, 3, 23)]}, "from lib.core import A\na = A(1, 2)\nb = 1 if a else a.run()", "the other side of its `if ... else` was taken"),
    ({"absent": [("b", "sources", ["answer"])]}, CODE, "but b has no 'sources'. It has: answer"),
    ({"hollow": True}, CODE, "check uses all(...) over nothing"),
    ({"entered": []}, "from lib.core import A\na = A(1, 2)\nb = lambda: a.run()", "the lambda on line 3 was never called"),
])  # fmt: skip
def test_what_the_lab_saw_is_held_against_the_code(saw, code, reason):
    with pytest.raises(Rejected, match=re.escape(reason)):
        prove(code, "", "assert b == 1", Saw(**saw), [])
    assert prove(code, "", "assert b == 1", Saw(**{"entered": [("<lambda>", 3)]} if "entered" in saw else {}), []).kind == "ran"


@pytest.mark.parametrize("after", [0, 1])
def test_code_that_the_lab_could_not_try_is_not_proven(after):
    """The first run, and the one that has to fail. A lab that is down says nothing for the code, and nothing against it."""

    class Down(FakeLab):
        runs = 0

        def run(self, *given, **more):
            self.runs += 1
            if self.runs > after:
                raise LabError("Docker is not running")
            return super().run(*given, **more)

    with pytest.raises(Rejected, match="the lab could not check this") as found:
        prove(CODE, "", "assert b == 1", Down(range(1, 9)), [])
    assert found.value.unchecked


@pytest.mark.parametrize(("code", "check", "reason"), [
    ("from lib.chat import Model, trim\nclass OldAgent:\n    def run(self, text):\n        return text\nkept = trim([OldAgent().run('refunds'), Model])", "assert len(kept) == 2", "OldAgent is a class of your own that stands in for what the release removed"),
    ("from lib.chat import Embeddings\nclass Mine(Embeddings):\n    pass\nfound = Mine(['refunds'])", "assert found.texts == ['refunds']", "Mine, embeddings made up by hand"),
])  # fmt: skip
def test_a_part_that_plays_the_old_one_is_refused(code, check, reason):
    with pytest.raises(Rejected, match=re.escape(reason)):
        prove(code, "", check, Small(), [("lib.chat", "OldAgent")], old="Use lib.chat for this.")


def test_what_stands_beside_an_answer_is_checked_too():
    old, now, line = "Pro allows 100 pulls per day.", "Pro allows 200 pulls per day.", "Pro: 200 pulls per day."

    def against(answer=now, still_true=False, changed="It was 100 pulls per day.", was_wrong=False, old=old, line=line, was="Pro: 100 pulls per day."):
        case = facts.Asked("How many pulls?", page_of([line]), None, old, [{"page": "", "under": "", "text": was}], None, was_wrong)
        case.pages.names, case.pages.day = NAMES, TODAY
        return " | ".join(sum(facts.objections(case, facts.Stated(answer=answer, because=[0], still_true=still_true, changed=changed)), []))

    assert "the old answer was wrong, so still_true cannot be true" in against(old, still_true=True, was_wrong=True)
    assert "repeat it word for word or set still_true to false" in against(now, still_true=True)
    assert "`changed` is empty" in against(old="Pro has a fair use policy.", changed=" ", was="Pro: Subject to fair use.")
    kept = "Pro: 100 pulls per day. Storage: 5 GB."
    assert "says itself that the amount is the same" in against("Pro allows 100 pulls per day, and it has 5 GB of storage.", changed="The 100 pulls per day of Pro are unchanged.", line=kept)


def test_what_the_person_brings_is_shown_in_code_that_runs(monkeypatch):
    class Here(Small):
        def installs(self, modules):
            return {}

    monkeypatch.setattr(wording, "names_in", lambda *_: None)  # nothing of that name was ever published
    code = "from lib.chat import Model\nreply = Model(llm).invoke('refunds')"
    ask = lambda how: " | ".join(wording.objections("Model replaces the class OldModel.", "", code, {"llm": how}, ["llm"], "from lib.chat import OldModel", Here(), Here(), "2025-01-01"))  # noqa: E731
    assert "mixes words and code" in ask("llm = Model() is what you have")
    assert "which is in no published package" in ask("from lib_nowhere import Thing\nllm = Thing()")
    assert ask("from lib.chat import Model\nllm = Model()") == ""
