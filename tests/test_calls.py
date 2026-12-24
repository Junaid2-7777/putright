"""The check of calls runs in the lab. Here it runs against two small libraries made on the spot, so it needs no Docker."""
import asyncio
import contextlib
import importlib
import io
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from putright import engine, lab
from putright.calls import Compared, calls, compare
from putright.engine import Release
from putright.lab import LabError
from putright.message import moved
from putright.moves import RELEASE, Move
from putright.store import Store

OLD = """
class Maker:
    def __init__(self, llm, critic=None): self.llm = llm
    @classmethod
    def from_model(cls, generator_llm, critic_llm, embeddings): return cls(generator_llm)
    def make(self, documents, test_size=10, distributions=None): return []
    def gone(self): pass
class Loose:
    def __init__(self, **settings): pass
class Bent:
    def __getattr__(self, name): return print
def score(data, metrics): return {}
"""
NEW = """
class Maker:
    def __init__(self, llm, graph=None): self.llm, self.later = llm, print
    @classmethod
    def from_model(cls, llm, graph=None) -> "Maker": return cls(llm)
    def make(self, documents, size): return []
class Loose:
    def __init__(self, **settings): pass
class Bent:
    def __getattr__(self, name): return print
def score(data, metrics): return {}
"""


class Here:
    """A lab without a container. Every job sees its own release of the library."""

    roots, family, root, package = ("lib",), (), "lib", "lib"

    def __init__(self, version, source, name, folder):
        self.version, self.source, self.name, self.folder, self.kept, self.runs = version, source, name, folder, {}, 0

    def kept_answers(self, _, questions):
        return {q: self.kept[q] for q in questions if q in self.kept}

    def keep_answers(self, _, answers):
        self.kept |= answers

    def run(self, code):
        self.runs += 1
        (self.folder / f"{self.name}.py").write_text(f"from pydantic import BaseModel, Field\n{self.source}")  # a real file: the check reads the source of a class
        importlib.invalidate_caches()
        with contextlib.redirect_stdout(out := io.StringIO()):
            exec(code, {"__name__": "__main__"})
        return {"ok": True, "printed": out.getvalue()}


@pytest.fixture
def labs(tmp_path, monkeypatch):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(tmp_path)
    yield Here("1", OLD, "old", tmp_path / "lib"), Here("2", NEW, "new", tmp_path / "lib")
    for name in ("lib", "lib.old", "lib.new"):
        sys.modules.pop(name, None)


def held(labs, code, was="lib.old", now="lib.new", more=""):
    if more:
        labs[0].source, labs[1].source = OLD + more, NEW + more
    return compare(code, code.replace(was, now), *labs)


def test_a_moved_class_whose_arguments_changed_is_found(labs):
    """ragas 0.2.0: TestsetGenerator moved, and from_langchain takes one model in place of three things. The new import alone moves the error one line down."""
    found = held(labs, "from lib.old import Maker\nm = Maker.from_model(generator_llm=1, critic_llm=2, embeddings=3)\nm.make([], test_size=5)\nm.gone()\n")
    assert found.never == [] and found.fit == 0
    assert found.broke == ["`Maker.from_model()` on line 2 does not take `critic_llm`", "`m.make()` on line 3 does not take `test_size`", "`m.gone()` on line 4: `Maker` has no `gone`"]


def test_what_both_releases_refuse_was_wrong_before(labs):
    found = held(labs, "from lib.old import Maker, score\nMaker(1).split()\nm = Maker(1)\nm.split_document(2)\nscore([], [], 3)\nscore([])\nMaker.make()\n")
    assert found.broke == [] and found.never == ["`m.split_document()` on line 4: `Maker` has no `split_document`", "`score()` on line 5 gets more arguments than it takes",
                                                   "`score()` on line 6 also needs `metrics`", "`Maker.make()` on line 7 is called on the class, and it needs an object"]  # fmt: skip
    assert found.fit == 2, "Maker(1), twice"


@pytest.mark.parametrize("code", [
    "from lib.old import Loose\nLoose(anything=1)",
    "from lib.old import Bent\nb = Bent()\nb.whatever(1, 2)",  # names made on the fly
    "from lib.old import Maker\nm = Maker(1)\nm.later()",  # set in __init__
    "from lib.old import Maker\nMaker(...)\nMaker(*parts)\nMaker(**settings)",
    "from lib.old import Maker\nclass Maker:\n    pass\nMaker()",  # their own class
    "from lib.old import Maker\ndef f(Maker):\n    Maker()",
    "from lib.old import Maker\nm = Maker(1)\nm = other()\nm.gone()",  # no longer the same thing
    "from lib.old import Maker\nx = Maker(1).llm\nx.gone()",
    "from other import Maker\nMaker()",
    "from lib.old import Nothing\nNothing(1)",  # whether a name exists is asked elsewhere
    # The same name for something else: a parameter, an error, a class from another package.
    "from lib.old import Maker\ndef add(m):\n    m.commit()\nm = Maker(1)",
    "from lib.old import Maker\nf = lambda m: m.commit()\nm = Maker(1)",
    "from lib.old import Maker\nm = Maker(1)\ntry:\n    pass\nexcept Exception as m:\n    m.with_traceback()",
    "from lib.old import Maker\nfrom other import Maker\nMaker().ping()",
    # The code asks first, or put the attribute there itself.
    "from lib.old import Maker\nm = Maker(1)\nif hasattr(m, 'render'):\n    m.render()",
    "from lib.old import Maker\ntry:\n    m = Maker(1, critic=2)\nexcept TypeError:\n    m = Maker(1)",
    "from lib.old import Maker\nm = Maker(1)\nm.hook = print\nm.hook('x')",
    # Nobody says what these give back.
    "from lib.old import Kinds\nk = Kinds.load()\nk.items()\nn = Kinds.listed()\nn.append(1)\nt = Kinds.text()\nt.upper()",
    # Methods that come with dict and list, and one made by a tool of Python.
    "from lib.old import Config, Rows, Kinds\nc = Config(a=1)\nc.get('a')\nr = Rows()\nr.append(1)\nk = Kinds()\nk.short()",
])  # fmt: skip
def test_what_is_not_sure_is_not_held_against_the_code(labs, code):
    more = """
import functools
class Kinds:
    @classmethod
    def load(cls): return {}
    @classmethod
    def listed(cls) -> "list[Kinds]": return []
    @classmethod
    def text(cls) -> "KindsText": return ""
    def long(self, a): pass
    short = functools.partialmethod(long, 1)
class Config(dict): pass
class Rows(list): pass
"""
    labs[0].source, labs[1].source = OLD + more, NEW + more
    found = held(labs, code)
    assert (found.broke, found.never) == ([], [])


def test_a_wrong_call_stays_wrong_inside_a_plain_try(labs):
    found = held(labs, "from lib.old import Maker, Rows\ntry:\n    m = Maker(1)\n    m.split()\nexcept Exception:\n    pass\nr = Rows()\nr.append()", more="class Rows(list): pass")
    assert found.never == ["`m.split()` on line 4: `Maker` has no `split`", "`r.append()` on line 8 also needs `object`"]


def test_what_takes_anything_was_not_compared(labs):
    """Such a call cannot be refused, so counting it as one that fits would claim a check that nobody made."""
    found = held(labs, "from lib.old import Any\nAny(1, b=2)\nAny.make(3)", more="class Any:\n    def __init__(self, *args, **kwargs): pass\n    @staticmethod\n    def make(*args, **kwargs): pass")
    assert found == Compared(0, [], [])


def test_a_verdict_of_an_older_check_is_not_used_again(labs, monkeypatch):
    code, asked = "from lib.old import Maker\nMaker(1)", []
    monkeypatch.setattr(Here, "kept_answers", lambda self, about, questions: asked.append(about) or {})
    held(labs, code)
    monkeypatch.setattr("putright.calls.KIND", "signature-other")
    held(labs, code)
    assert len(set(asked)) == 2 and asked[0].startswith("signature-")


def test_repairs_that_keep_the_same_verdicts_at_once_do_not_clash(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "CACHE", tmp_path)
    release, verdicts = lab.Lab("lib", "lib", "1"), {f"q{i}": "" for i in range(5)}

    def one(_):
        release.keep_answers("signature", verdicts)
        return release.kept_answers("signature", list(verdicts)) == verdicts

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(one, range(80)))
    assert not list(tmp_path.rglob("*.tmp"))


def test_data_classes_are_read_by_their_fields(labs):
    source = """
class Text(BaseModel):
    content: str = Field(alias="page_content")
    note: str = ""
class Strict(BaseModel, extra="forbid"):
    size: int = 1
"""
    labs[0].source, labs[1].source = source, source
    found = held(labs, "from lib.old import Text, Strict\nText(page_content='a')\nText(page_content='a', other=1)\nText('a')\nText(note='a')\nStrict(sizes=2)")
    assert found.fit == 2 and found.never == ["`Text()` on line 4 takes its arguments only by name", "`Text()` on line 5 also needs `content`", "`Strict()` on line 6 does not take `sizes`"]


def test_each_call_is_looked_up_once_and_a_lab_that_stops_holds_nothing_against_anybody(labs):
    code = "from lib.old import Maker\nMaker(1)\nMaker(2)"
    assert held(labs, code) == held(labs, code) == Compared(2, [], []) and labs[1].runs == 1

    def stops(_):
        raise LabError("no answer within 90 seconds")

    labs[1].kept, labs[1].run = {}, stops
    assert held(labs, code) == Compared(0, [], []) and labs[1].kept == {}


def test_only_calls_that_surely_reach_the_library_are_read():
    code = "import lib.tools as t\nimport json\nfrom lib.old import Maker as M\nt.run(1, a=2)\njson.dumps(1)\nprint(1)\nM.from_model(1).make(2)"
    assert [(c["said"], c["module"], c["name"], c["n"], c["keys"]) for c in calls(code, ("lib",))] == [("t.run", "lib.tools", "", 1, ["a"]), ("M.from_model", "lib.old", "Maker", 1, [])]


def mended(code, labs, monkeypatch):
    store = Store()
    store.add_answer(id="a", source="live", person="p", question="q", body=f"```python\n{code}\n```", answered="2024-07-10", release="1", thread_open=True, check_kind="imports", check={"imports": [["lib.old", "Maker"]]}, status="broken")
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(("lib.old", "Maker"), ("lib.new", "Maker"), RELEASE))
    return asyncio.run(engine.mend(store, store.one("select * from answers"), {"gone": [("lib.old", "Maker")]}, Release(*labs, "2024-10-14", date(2024, 10, 15)), use_agent=False))


def test_a_new_import_that_does_not_mend_the_code_is_not_sent(labs, monkeypatch):
    row = mended("from lib.old import Maker\nm = Maker.from_model(1, 2, 3)", labs, monkeypatch)
    assert (row["status"], row["message"]) == ("needs a person", "")
    assert row["steps"] == [{"step": "look up", "about": "moving the imports was not enough: on 2, `Maker.from_model()` on line 2 gets more arguments than it takes", "ok": False}]


def test_the_person_hears_of_a_mistake_that_the_release_did_not_cause(labs, monkeypatch):
    row = mended("from lib.old import Maker\nm = Maker(1)\nm.split_document(2)", labs, monkeypatch)
    assert row["status"] == "repaired" and row["proof"]["calls"] == 1
    assert "I also compared 1 call with what 2 accepts. I did not run the rest of your code." in row["message"]
    assert "2 did not cause it, but a line in my old answer is wrong on 1 too: `m.split_document()` on line 3: `Maker` has no `split_document`. I have not changed it, so the code fails there until you do." in row["message"]


def test_a_correction_without_calls_reads_as_before():
    move = Move(("lib.old", "Maker"), ("lib.new", "Maker"), RELEASE)
    text = moved("lib", "2", [move], "from lib.new import Maker", "10 July 2024", compared=Compared(0, [], []), before="1")
    assert "I checked that the new imports exist. I did not run the rest of your code." in text and "compared" not in text and "did not cause" not in text
