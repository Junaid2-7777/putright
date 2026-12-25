"""The check of calls runs in the lab. Here it runs against two small libraries made on the spot, so it needs no Docker."""
import asyncio
import contextlib
import importlib
import io
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace

import pytest

from putright import engine, lab
from putright.calls import Compared, calls, compare, unseen
from putright.decide import USUAL
from putright.engine import Release
from putright.lab import LabError
from putright.message import around, beside, moved, opening, rewritten, topic
from putright.moves import RELEASE, Move
from putright.proof import Proof
from putright.repair import CannotRepair, Outcome, _brief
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

    roots, family, root, package, contact, days = ("lib",), (), "lib", "lib", "", USUAL

    def __init__(self, version, source, name, folder):
        self.version, self.source, self.name, self.folder, self.kept, self.runs = version, source, name, folder, {}, 0

    def kept_answers(self, _, questions):
        return {q: self.kept[q] for q in questions if q in self.kept}

    def keep_answers(self, _, answers):
        self.kept |= answers

    def probe(self, pairs):
        return dict.fromkeys(pairs, "ok")

    def run(self, code):
        self.runs += 1
        sys.modules.pop(f"lib.{self.name}", None)  # two releases may have a module of the same name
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
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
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
    assert found.broke == [] and found.never == ["`Maker().split()` on line 2: `Maker` has no `split`", "`m.split_document()` on line 4: `Maker` has no `split_document`", "`score()` on line 5 gets more arguments than it takes",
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
    assert found == Compared(0, [], [], ("Any", "Any.make"))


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
    assert found.fit == 1 and found.unread == ("Text",) and found.never == ["`Text()` on line 4 takes its arguments only by name", "`Text()` on line 5 also needs `content`", "`Strict()` on line 6 does not take `sizes`"]


LOST_OLD = """
class Chat(BaseModel):
    name: str = "x"
    manager: object = None
    def ask(self, text): return "hi"
class Agent:
    def __init__(self, tools, memory=None, steps=10): pass
class Moved:
    def __init__(self, memory=None): pass
class Passed(Moved): pass
class Open(BaseModel):
    note: str = ""
class Part(Agent): pass
"""
LOST_NEW = """
class Chat(BaseModel):
    name: str = "x"
    more: dict = {}
    @model_validator(mode="before")
    @classmethod
    def rest(cls, values): return {**{k: v for k, v in values.items() if k == "name"}, "more": {k: v for k, v in values.items() if k != "name"}}
    def ask(self, text): return "hi"
class Flow:
    def __init__(self, timeout=None, **more): pass
class Agent(Flow):
    def __init__(self, tools, **kwargs):
        used = {k: v for k, v in kwargs.items() if k in ("timeout",)}
        super().__init__(**used)
class Moved:
    def __init__(self, **kwargs): self.kept = kwargs.pop("memory", None)
class Passed:
    def __init__(self, **kwargs): self.inner = dict(**kwargs)
class Open(BaseModel, extra="allow"): pass
class Part(Agent):
    def __init__(self, tools, steps=3, **kwargs): super().__init__(tools, **kwargs)
"""


def test_an_argument_that_the_new_class_takes_and_does_not_know_is_no_fit(labs):
    """LangChain 1.0.0 dropped callback_manager and ChatOpenAI still takes any keyword, so "4 calls fit" went out beside code that crashes. ReActAgent of LlamaIndex 0.13.0 lost its memory= in the same way."""
    labs[0].source, labs[1].source = LOST_OLD, f"from pydantic import model_validator\n{LOST_NEW}"
    found = held(labs, "from lib.old import Agent, Chat, Part\nllm = Chat(name='a', manager=1)\nllm.ask('hi')\nAgent([], memory=1, steps=5)\nAgent([], steps=5)\nPart([], steps=5)\nPart([], memory=1)")
    assert found.broke == ["`Chat()` on line 2 does not take `manager`", "`Agent()` on line 4 does not take `memory`", "`Agent()` on line 5 does not take `steps`", "`Part()` on line 7 does not take `memory`"]
    assert (found.never, found.unread, found.fit) == ([], (), 2)


def test_an_argument_that_may_still_be_used_under_its_old_name_is_not_held_against_the_code(labs):
    labs[0].source, labs[1].source = LOST_OLD, f"from pydantic import model_validator\n{LOST_NEW}"
    found = held(labs, "from lib.old import Agent, Chat, Moved, Open, Passed\nMoved(memory=1)\nPassed(memory=1)\nOpen(note='a')\nChat(seed=1)\nAgent([], timeout=5)")
    assert (found.broke, found.never) == ([], [])
    assert found.fit == 2 and found.unread == ("Passed", "Open", "Chat"), "kwargs.pop('memory') still takes it, and nobody can tell of the others"


def test_a_name_imported_from_two_places_means_the_last_one_above_the_call(labs):
    """"With the old class ... or with the new one": the calls of the first block were held against the class of the second, and the answer was called already broken."""
    more = "class Maker2(Maker): pass"
    code = "from lib.old import Maker\nm = Maker.from_model(1)\nfrom lib.old import Maker2 as Maker\nn = Maker(1)\nm.make([], 5)\ndef go():\n    return Maker(2)"
    assert [(c["name"], c["said"]) for c in calls(code, ("lib",))] == [("Maker", "Maker.from_model"), ("Maker2", "Maker"), ("Maker", "m.make")]
    assert unseen(code, ("lib",)) == ["Maker"], "nobody knows when a function runs"
    two = "from lib.old import Maker\nm = Maker(1)\nm.gone()\nfrom lib.old import Loose as Maker\nMaker()"
    assert held(labs, two, more=more).broke == ["`m.gone()` on line 3: `Maker` has no `gone`"]
    guarded = "try:\n    from lib.old import Maker\nexcept ImportError:\n    from lib.old import Maker2 as Maker\nMaker(1).gone()"
    assert calls(guarded, ("lib",)) == [] and unseen(guarded, ("lib",)) == ["Maker", "Maker().gone"], "either of them may be in force"


def test_each_call_is_looked_up_once_and_a_lab_that_stops_holds_nothing_against_anybody(labs):
    code = "from lib.old import Maker\nMaker(1)\nMaker(2)"
    assert held(labs, code) == held(labs, code) == Compared(2, [], []) and labs[1].runs == 1

    def stops(_):
        raise LabError("no answer within 90 seconds")

    labs[1].kept, labs[1].run = {}, stops
    assert held(labs, code) == Compared(0, [], [], ("Maker",)) and labs[1].kept == {}


def test_only_calls_that_surely_reach_the_library_are_read():
    code = "import lib.tools as t\nimport json\nfrom lib.old import Maker as M\nt.run(1, a=2)\njson.dumps(1)\nprint(1)\nM.from_model(1).make(2)"
    assert [(c["said"], c["module"], c["name"], c["steps"]) for c in calls(code, ("lib",))] == [
        ("t.run", "lib.tools", "", ["run", [1, ["a"], False]]), ("M.from_model", "lib.old", "Maker", ["from_model", [1, [], False]]), ("M.from_model().make", "lib.old", "Maker", ["from_model", [1, [], False], "make", [1, [], False]])]  # fmt: skip


TALKS_OLD = """
class Found: pass
class Finder(BaseModel):
    def get(self, text) -> "list": return []
    def look(self, text) -> "list": return []
class Store:
    def as_finder(self) -> Finder: return Finder()
    @classmethod
    def of(cls, texts) -> "Store": return cls()
class Chat(BaseModel):
    name: str = "x"
    def __call__(self, messages): return "hi"
    def predict(self, text) -> str: return "hi"
    def ask(self, text) -> Found: return Found()
"""
TALKS_NEW = TALKS_OLD.replace("    def get(self, text) -> \"list\": return []\n", "").replace('    def __call__(self, messages): return "hi"\n    def predict(self, text) -> str: return "hi"\n', "")


def test_methods_the_release_removed_are_found_in_the_release_itself(labs):
    """LangChain 1.0.0: llm.predict(), llm([...]) and retriever.get_relevant_documents() are gone, and every import still works. No list of such names is kept anywhere."""
    labs[0].source, labs[1].source = TALKS_OLD, TALKS_NEW
    found = held(labs, "from lib.old import Chat, Store\nllm = Chat()\nllm.predict('hi')\nllm(['hi'])\nChat(name='y').predict('hi')\nstore = Store.of(['a'])\nfinder = store.as_finder()\nfinder.get('a')\nstore.as_finder().get('a')\nfinder.look('a')\nllm.ask('a')")
    assert found.never == [] and found.broke == [
        "`llm.predict()` on line 3: `Chat` has no `predict`", "`llm()` on line 4: a `Chat` object cannot be called", "`Chat().predict()` on line 5: `Chat` has no `predict`",
        "`finder.get()` on line 8: `Finder` has no `get`", "`store.as_finder().get()` on line 9: `Finder` has no `get`"]  # fmt: skip


def test_what_only_an_annotation_says_counts_only_if_the_old_release_took_the_call(labs):
    """as_finder() may hand back a subclass that has more. A call the old release did not know either is therefore left open, and named."""
    labs[0].source, labs[1].source = TALKS_OLD, TALKS_NEW
    found = held(labs, "from lib.old import Store\nstore = Store()\nstore.as_finder().rank('a')\nstore.as_finder().look('a', 'b')")
    assert (found.broke, found.never, found.unread) == ([], [], ("store.as_finder().rank", "store.as_finder().look"))


def test_many_calls_share_one_container_and_a_reply_that_is_too_long_is_asked_for_again_in_parts(labs):
    code = "from lib.old import Maker\nm = Maker(1)\n" + "\n".join(f"m.make_{i}(1)" for i in range(120))
    assert len(held(labs, code).never) == 120 and labs[1].runs == 1
    whole, labs[1].kept, labs[1].runs = labs[1].run, {}, 0
    labs[1].run = lambda code: whole(code) if code.count("make_") < 70 else {"ok": True, "printed": "cut off"}
    assert len(held(labs, code).never) == 120 and labs[1].runs == 2


def mended(code, labs, monkeypatch):
    store = Store()
    store.add_answer(id="a", source="live", person="p", question="q", body=f"```python\n{code}\n```", answered="2024-07-10", release="1", thread_open=True, check_kind="imports", check={"imports": [["lib.old", "Maker"]]}, status="broken")
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(("lib.old", "Maker"), ("lib.new", "Maker"), RELEASE))
    return asyncio.run(engine.mend(store, store.one("select * from answers"), {"gone": [("lib.old", "Maker")]}, Release(*labs, "2024-10-14", date(2024, 10, 15)), use_agent=False))


def test_a_new_import_that_does_not_mend_the_code_is_not_sent(labs, monkeypatch):
    row = mended("from lib.old import Maker\nm = Maker.from_model(1, 2, 3)", labs, monkeypatch)
    assert (row["status"], row["message"]) == ("needs a person", "")
    assert row["steps"] == [{"step": "look up", "about": "moving the imports was not enough: on 2, `Maker.from_model()` on line 2 gets more arguments than it takes", "ok": False}]


def test_a_repair_says_how_far_it_was_tested(labs, monkeypatch):
    """Two levels, and neither is called proven: it ran, or its imports and calls were compared and it was not run."""
    proof = mended("from lib.old import Loose, Maker\nm = Maker(1)\nLoose(1).any()", labs, monkeypatch)["proof"]
    assert (proof["level"], proof["level_says"]) == ("imports", "Checked, not run: the imports exist on 2 and 1 call fits. 2 calls could not be checked.")
    ran = Proof("ran", "2", 3, 1, []).dict()
    assert (ran["level"], ran["level_says"]) == ("ran", "Tested: it ran on 2 in a sealed lab, with test data and a stand-in for the AI model.")
    assert "real replies" in Proof("ran", "2", 3, 1, [], real_replies=1).dict()["level_says"] and "AI model" not in Proof("ran", "2", 3, 0, []).dict()["level_says"]


def test_code_that_is_known_to_fail_is_not_called_repaired(labs, monkeypatch):
    """Both releases refuse the call, so moving the import mends nothing. It was sent as "repaired" once, with a line that said so. Now a person or the agent gets it, with the failing line."""
    row = mended("from lib.old import Maker\nm = Maker(1)\nm.split_document(2)", labs, monkeypatch)
    assert (row["status"], row["message"], row["code"]) == ("needs a person", "", "")
    assert row["reason"] == "Moving the imports is not enough. 2 refuses: `m.split_document()` on line 3: `Maker` has no `split_document`."


def test_a_correction_without_calls_reads_as_before():
    move = Move(("lib.old", "Maker"), ("lib.new", "Maker"), RELEASE)
    text = moved("lib", "2", [move], "from lib.new import Maker", "10 July 2024", compared=Compared(0, [], []))
    assert "I checked that the new imports exist on 2. I did not run the code." in text and "compared" not in text


IMPORT = "from lib.old import Bent, Chat\n"


def desk(labs, **answers):
    """A ledger of answers whose imports work in both releases, and the two releases."""
    labs[0].source, labs[1].source, labs[1].name = TALKS_OLD + OLD, TALKS_NEW + NEW, "old"
    store = Store()
    for name, code in answers.items():
        store.add_answer(id=name, source="file", person=name, question="How do I ask the model?", body=f"```python\n{code}\n```", answered="2024-07-10", release="1", thread_open=True, check_kind="imports", check={"imports": [["lib.old", "Chat"]]})
    return store, Release(*labs, "2024-10-14", date(2024, 10, 15))


def found_out(store, name):
    row = store.one("select verdict, detail from results where answer=? order by id desc", name)
    return row["verdict"], json.loads(row["detail"])


def test_an_answer_whose_import_works_and_whose_call_fails_is_broken(labs):
    """The re-test said "Nothing to do: this answer still works on this release" about llm.predict(), because it looked at the imports alone."""
    store, release = desk(labs, gone=IMPORT + "Chat().predict('hi')", fits=IMPORT + "Chat().ask('hi')", never=IMPORT + "Chat().sing('hi')", open=IMPORT + "Chat().ask('hi')\nBent().any(1)", unread="from lib.old import Chat")
    store.write("insert into answers(id,source,person,question,body,answered,release,check_kind,check_data,thread_open,status) select 'part',source,person,question,body||?,answered,release,check_kind,check_data,1,status from answers where id='fits'", "\n```python\nthis is = not Python\n```")
    assert engine.retest(store, release) == {"broken": 1, "fine": 4, "already broken": 1}
    forgot = f"{IMPORT}Chat().ask('hi')\nReActAgent.from_tools([])"
    stranger = engine.with_calls({}, {"id": "s", "body": f"```python\n{forgot}\n```", "check_kind": "imports", "check_data": "{}"}, compare(forgot, forgot, *labs), "2")
    assert (stranger[1]["checked"], stranger[1]["calls_not_checked"]) == ("imports exist, some calls not checked", ["ReActAgent.from_tools"]), "a class the answer forgot to import may be the library's"
    for loose in ("await Chat().ask('hi')", "def f(llm):\n    llm.go()\nreturn Chat().ask('hi')", "try:\n    Chat().ask('hi')\nexcept ValueError as e:\n    e.add_note('x')"):
        said = engine.with_calls({}, {"id": "s", "body": f"```python\n{IMPORT}{loose}\n```", "check_kind": "imports", "check_data": "{}"}, Compared(1, [], []), "2")
        assert said[1]["checked"] == "imports exist and calls fit", "code for a notebook has an `await` with no function around it, and must not stop the re-test"
    verdict, detail = found_out(store, "gone")
    assert verdict == "broken" and detail["calls"] == ["`Chat().predict()` on line 2: `Chat` has no `predict`"] and detail["gone"] == [] and detail["about"] == [["lib.old", "Chat"]]
    assert found_out(store, "never")[0] == "already broken"
    level = {name: found_out(store, name)[1]["checked"] for name in ("fits", "open", "unread", "part")}
    assert level == {"fits": "imports exist and calls fit", "open": "imports exist, some calls not checked", "unread": "imports exist, calls not checked", "part": "imports exist, some calls not checked"}
    assert found_out(store, "open")[1]["calls_not_checked"] == ["Bent().any"]
    assert "Of the fine ones, 3 have calls that could not be checked" in store.one("select text from events where kind='retested'")["text"]
    assert labs[0].runs == labs[1].runs == 1, "one container for all answers, and the old release is asked only about the refused calls"


def test_the_first_check_and_a_report_look_at_the_calls_too(labs):
    store, release = desk(labs, gone=IMPORT + "Chat().predict('hi')", fits=IMPORT + "Chat().ask('hi')")
    store.write("update answers set status='unchecked'")
    assert engine.first_check(store, lambda v: Ready(release.before if v == "1" else release.after), {"1": "2024-01-01", "2": "2024-10-14"}, "2") == {"broken": 1, "fine": 1}
    verdict, detail = engine.check_answer(store.one("select * from answers where id='gone'"), release.after)
    assert verdict == "broken" and "2 refuses: `Chat().predict()`" in detail["error"]
    assert engine.check_answer(store.one("select * from answers where id='gone'"), release.before)[0] == "fine"


class Ready:
    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def ready(self):
        return self.inner


def test_a_broken_call_goes_to_the_agent_with_the_line_that_fails(labs, monkeypatch):
    store, release = desk(labs, gone=IMPORT + "Chat().predict('hi')")
    engine.retest(store, release)
    seen = []

    async def nothing(*_):
        return None

    async def gives_up(case):
        seen.append(case)
        return Outcome("needs a person", CannotRepair(reason="I found nothing that asks the model."), None, [], 1.0, 10)

    monkeypatch.setattr(engine, "set_exam", nothing)
    monkeypatch.setattr(engine, "repair", gives_up)
    row = asyncio.run(engine.mend(store, store.one("select * from answers"), found_out(store, "gone")[1], release))
    assert seen[0].fails == ["`Chat().predict()` on line 2: `Chat` has no `predict`"] and seen[0].about == [("lib.old", "Chat")] and "2 refuses: `Chat().predict()`" in seen[0].answer
    assert row["status"] == "taken back" and "On 2, `Chat().predict()` fails: `Chat` has no `predict`." in row["message"]
    assert "2 refuses: `Chat().predict()` on line 2" in row["reason"], "the operator reads which line fails"
    labs[1].read = labs[0].read = lambda module, name, limit=0: {"signature": "()", "methods": ["ask"], "source": "class Chat"}
    labs[1].outline = lambda module: {}
    prompt = asyncio.run(_brief(seen[0]))
    assert "Every import of the old answer still works." in prompt and "Calls the new release refuses: `Chat().predict()`" in prompt and "NEW lib.old:Chat()\nmethods: ask" in prompt
    row = asyncio.run(engine.mend(store, store.one("select * from answers"), found_out(store, "gone")[1], release, use_agent=False))
    assert row["reason"] == "The imports still work, and the code does not. 2 refuses: `Chat().predict()` on line 2: `Chat` has no `predict`."


def test_a_letter_about_code_is_short_and_has_the_parts_of_every_letter(labs, monkeypatch):
    """The day, what it was about, sorry, what changed, the code, what was tested and what was not. Under 90 words beside the code."""
    code = "from lib.old import Bent, Loose, Maker\nm = Maker(1)\nLoose(1).any()\nBent().go()"
    text = mended(code, labs, monkeypatch)["message"]
    assert text.startswith('On 10 July 2024 I gave you code') and "It fails on lib 2, and I am sorry." in text
    for part in ("What changed: th", "- `Maker`: from `lib.old` to `lib.new`", "1 call fits what it accepts. I did not run the code. I could not check `Loose()`, `Loose().any()`, `Bent()` and `Bent().go()`.", "Not on 2? Then keep the code that works."):
        assert part in text, text
    assert beside(text) < 90 and not re.search(r"!|\u2014|\bprove", text)


@pytest.mark.parametrize("question, says", [
    ("How do I ask the model?", "How do I ask the model?"), ("## [Bug]: `load_qa` fails\n\nTraceback (most recent call last)", "load_qa fails"), ("", ""), ("```python\nx = 1\n```", ""), ("from lib import a", ""), ("https://a.example/b c d", ""),
    ('Why does "x" say no "y"', "Why does 'x' say no 'y'"), ("I want to load many documents from a folder and then ask questions about them", "I want to load many documents from a folder..."), ("help", ""), ("Getting error 'KeyError: the variable agent_scratchpad is missing' here", "Getting error...")])  # fmt: skip
def test_the_old_answer_is_named_by_what_they_asked(question, says):
    assert topic(question) == says
    assert opening("lib", "2", "1 May 2025", False, question) == (f'On 1 May 2025 I gave you code for "{says}". ' if says else "On 1 May 2025 I gave you code. ") + "It fails on lib 2, and I am sorry."
    assert "later I corrected it" in opening("lib", "2", "1 May 2025", True, question)


def test_a_letter_with_many_remarks_stays_short():
    names = [f"setting_{i}" for i in range(9)]
    proof = Proof("ran", "2", 9, 2, [], expects=["llm"], files=["a.txt", "b.txt"], not_run=["print('a')", "print('b')", "print('c')"], unverified=["gpt-9"], less=["the tools"], changed=["`k` was 5 and is now 2"])
    out = SimpleNamespace(proof=proof, result=SimpleNamespace(supply=[], code="asyncio.run(main())"), install=["lib-extra==1.0"], left_out=names)
    text = rewritten("lib", "2", "`Old` from `lib.agents` works on 1 and no longer on 2. The new code uses `new` from `lib.agents`.", "", "asyncio.run(main())", "1 May 2025", around(out), question="How do I ask the model?")
    assert "Not carried over: the tools, `setting_0`, `setting_1`, `setting_2` and 6 more." in text and "My test did not reach `print('a')` and 2 more lines." in text
    assert "It has not run with your data." in text and beside(text) < 150, "every remark at once"
    assert "notebook" in "\n".join(around(out)) and "notebook" not in text, "a tip is the first thing to go"
    plain = SimpleNamespace(proof=Proof("ran", "2", 9, 2, []), result=SimpleNamespace(supply=[], code="x"), install=["lib-extra==1.0"], left_out=names[:1])
    assert beside(rewritten("lib", "2", "`Old` from `lib.agents` works on 1 and no longer on 2. The new code uses `new` from `lib.agents`.", "", "x", "1 May 2025", around(plain), question="How do I ask the model?")) < 90


CHAT = "from lib.old import Chat\n"


@pytest.mark.parametrize("code", ["llm = Chat()\nllm = Chat()\nllm.predict('hi')", "llm = Chat()\nllm.ask('hi')\nllm = Chat()\nllm.predict('hi')", "llm.predict('hi')\nllm = Chat()"])
def test_a_name_that_is_set_again_in_the_next_block_is_still_followed(code):
    """Two pieces of code in one answer often both begin with `llm = ...`. The second was not looked at, and the answer was called fine."""
    assert "llm.predict" in [c["said"] for c in calls(CHAT + code, ("lib",))]
    assert unseen(CHAT + code, ("lib",)) == []


def test_a_name_with_two_meanings_is_followed_line_by_line():
    code = "llm.ask('hi')\nllm = Chat()\nllm.predict('hi')\nllm = other()\nllm.sing('hi')"
    assert [c["said"] for c in calls(CHAT + code, ("lib",))] == ["Chat", "llm.predict"]
    assert unseen(CHAT + code, ("lib",)) == ["llm.ask", "other", "llm.sing"]


@pytest.mark.parametrize(("code", "left"), [
    ("def ask(llm):\n    return llm.predict('hi')\nask(Chat())", "llm.predict"), ("for llm in [Chat()]:\n    llm.predict('hi')", "llm.predict"), ("chain = prompt | Chat()\nchain.run('hi')", "chain.run"), ("def make():\n    return Chat()\nmake().predict('hi')", "make().predict"),
    ("models = {'a': Chat()}\nmodels['a'].predict('hi')", "models[...].predict"), ("class A:\n    def __init__(self):\n        self.llm = Chat()\n    def go(self):\n        return self.llm.predict('hi')\nA().go()", "self.llm.predict"),
    ("llm = Chat()\nif lib.__version__ < '2':\n    llm.predict('hi')", "llm.predict"), ("llm = Chat()\ntry:\n    llm.predict('hi')\nexcept Exception:\n    llm.ask('hi')", "llm.predict"), ("Chat(...)", "Chat"),
])  # fmt: skip
def test_a_call_that_reading_cannot_follow_is_named_and_never_counted_as_checked(labs, code, left):
    assert left in unseen(CHAT + code, ("lib",))
    answer = {"id": "a", "check_kind": "imports", "body": f"```python\n{CHAT}{code}\n```", "check_data": "{}"}
    verdict, detail = engine.with_calls({}, answer, compare(CHAT + code, CHAT + code, *labs), "2")
    assert detail.get("checked") != "imports exist and calls fit"
    assert verdict == "broken" or left in detail["calls_not_checked"]


def test_calls_that_are_surely_not_the_librarys_are_not_listed():
    code = "import json\nllm = Chat()\nout = []\nfor part in 'a,b'.split(','):\n    out.append(llm.ask(part))\nprint(len(out), json.dumps(out), os.getenv('A'))\ndef add(a, b):\n    return a + b\nprint(add(1, 2))"
    assert unseen(CHAT + code, ("lib",)) == []


@pytest.mark.parametrize("question", ["my key is sk-proj-abcdef1234567890 and it fails", "write to someone@example.com when it works", "### Checked other resources\n\n- I searched", "Question: Validation", "Error code: 401 - {'error': {'message': 'no'}}"])
def test_a_key_an_address_and_a_form_heading_are_no_topic(question):
    """The first line of a question goes into the letter, and a helpdesk may show that letter to others."""
    assert topic(question) == "" and opening("lib", "2", "1 May 2025", False, question).startswith("On 1 May 2025 I gave you code. It fails")


@pytest.mark.parametrize("question", ["How do I use ConversationalRetrievalChain with Milvus?", "Why does llama-index-vector-stores-milvus fail?", "What does gpt-4o-mini cost here?", "Is text-embedding-ada-002 still offered?", "[Bug]: the agent does not stop"])
def test_an_ordinary_question_is_named(question):
    assert topic(question)
