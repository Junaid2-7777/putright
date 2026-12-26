"""Fast tests: no Docker, no network, no model."""
import ast
import asyncio
import contextlib
import io
import json
import re
import sys
import time
import traceback
import types
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from putright import pace
from putright.decide import NOTHING, PERSON, QUIET, TELL, Decision, decide
from putright.moves import PASSED_ON, RELEASE, Move, best_path, find_move
from putright.pace import Pacer
from putright.proof import Rejected, prove
from putright.rewrite import apply
from putright.snippets import answer_imports, imports
from putright.store import Store
from putright.wording import gone_arguments, left_out, objections, pinned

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
    assert decide(status="broken", repaired=True, answered=date(2026, 12, 22), today=date(2026, 12, 22), thread_open=True, same_for_them="Still 400 ms.") == Decision(QUIET, "A second model compared the old answer with the new one, and says that the change does not matter to this person: Still 400 ms.")
    over = lambda **more: decide(status="broken", repaired=False, taken_back=True, answered=date(2025, 1, 28), today=date(2026, 12, 23), thread_open=True, **more).action  # noqa: E731
    assert over() == TELL and over(only_a_past_day=True) == QUIET
    said = lambda day: decide(status="broken", repaired=True, answered=date(2026, 12, day), today=date(2026, 12, 22), thread_open=True).reason  # noqa: E731
    assert "from today" in said(22) and "from 1 day ago" in said(21) and "from 5 days ago" in said(17)
    assert "from today" in said(23)  # a visitor whose clock is ahead


def test_a_reason_is_true_of_what_happened():
    """An open conversation is one reason for code that fails, for lines that are gone and for a page that says something else."""
    say = lambda **more: decide(status="broken", repaired=True, answered=date(2025, 7, 20), today=TODAY, thread_open=True, **more).reason  # noqa: E731
    assert say() == "The conversation is still open, and the answer from 10 days ago fails on this release."
    assert say(broke="a line under the answer from {ago} is not on the pages of 1 June") == "The conversation is still open, and a line under the answer from 10 days ago is not on the pages of 1 June."
    assert "told" not in say(still_true=True), "the answer on record may be a correction that nobody was told"
    assert "reworded" not in say(still_true=True), "a person may have doubted an answer whose page never changed"
    assert "still works" not in say(stays_on_old=True), "nobody has tested it there again"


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


def test_rewrite_moves_every_import_of_a_line():
    """The last of them won, so code that still held a removed import was called repaired."""
    moves = {("lib", n): Move(("lib", n), ("lib.core", n), RELEASE) for n in "AB"}
    assert apply("from lib import A; from lib import B; x = A(B)", moves) == "from lib.core import A; from lib.core import B; x = A(B)"
    assert apply("s = 'für'; from lib import (\n    A,\n    B\n); from lib import A as C", moves) == "s = 'für'; from lib.core import A, B; from lib.core import A as C"


def test_best_path_stays_close_to_what_the_person_used():
    paths = ["lib.core.settings", "lib.core.schema", "lib.core"]
    assert best_path("lib.core.schema", paths, "lib.schema") == "lib.core.schema"


class Indexed:
    """A release of which only its index is known. origin: where everything in it is defined, and the shortest path to that."""

    root = "lib"

    def __init__(self, index, origin=None):
        self.kept, self.origin = index, origin

    def index(self):
        return self.kept

    def works(self, pair):
        return True

    def origins(self, pairs):
        return dict.fromkeys(pairs, self.origin)


def test_an_import_never_moves_to_a_module_that_only_uses_the_name():
    """LangChain 1.0.0: `from langchain.agents import tool` became `from langchain.agents.middleware.todo import tool`, the module for to-do lists, because that path looks most like the old one."""
    origin = ("lib_core.messages.base", "lib_core.messages")
    old = Indexed({"tool": [["lib.agents", "lib_core.convert"]], "Message": [["lib.schema", origin[0]]], "Alias": [["lib.types", "lib.schema"]]}, origin)
    new = Indexed({"tool": [["lib.tools", "lib_core.convert"], ["lib.agents.todo", "lib_core.convert"]], "Message": [["lib.agents.todo", origin[0]]], "Alias": [["lib.core.types", "lib.core.schema"]],
                   "TodoList": [["lib.agents.todo", "lib.agents.todo"]], "Node": [["lib.core.schema", "lib.core.schema"]], "Store": [["lib.core.types", "lib.core.types"]]}, origin)
    assert find_move(("lib.agents", "tool"), old, new, "2025-10-17").new == ("lib.tools", "tool")
    moved = find_move(("lib.schema", "Message"), old, new, "2025-10-17")
    assert (moved.new, moved.found) == (("lib_core.messages", "Message"), PASSED_ON), "no module of the library offers it any more, so it comes from where it is defined"
    assert find_move(("lib.types", "Alias"), old, new, "2025-10-17").new == ("lib.core.types", "Alias"), "a name that a module gave to something from elsewhere is that module's own"


def test_an_import_only_moves_to_one_clear_home_that_works():
    def release(*places, origin=("lib.core.agents.base", "lib.core.agents"), works=True):
        made = Indexed({"tool": [[path, home] for path, home in places]}, origin)
        made.root, made.works = "lib.core", lambda pair: works  # one package, so nobody asks PyPI for another one
        return made

    before = release(("lib.core.agents", "lib.core.agents.base"))
    move = lambda new, old=before: find_move(("lib.core.agents", "tool"), old, new, "2025-10-17")  # noqa: E731
    assert move(release(("lib.core.tools", "lib.core.tools"))).new == ("lib.core.tools", "tool")
    assert move(release(("lib.core.tools", "lib.core.tools"), ("lib.core.hub", "lib.core.hub"))) is None, "two different things have this name now, and nobody knows which one was meant"
    assert move(release(("lib.core.tools", "lib.core.tools"), works=False)) is None, "the index lists it, and the import fails"
    other = ("other.tools", "other")
    passed_on = release(("lib.core.agents", "other.tools"), origin=other)
    assert move(release(origin=other), passed_on).new == ("other", "tool")
    assert move(release(origin=("other.new", "other")), passed_on) is None, "the same path holds something else now"


class FakeLab:
    model, embedder = "a model of the library", "embeddings of the library"
    root, roots, family, version = "lib.core", ("lib",), (), "2.0"

    def __init__(self, lines=(), ok=True, model_calls=0):
        self.lines, self.ok, self.model_calls = lines, ok, model_calls

    def probe(self, pairs):
        return dict.fromkeys(pairs, "ok")

    def run(self, code, stub=False, replies=None, span=None):
        if made := re.search(r"must-fail-\w+", code):
            return {"ok": False, "error": f"RuntimeError: {made[0]} [{', '.join(re.findall(r'ran_\w+\.add\((\d+)\)', code))}]", "printed": "", "lines": [], "model_calls": 0}
        return {"ok": self.ok, "error": "boom", "printed": "", "lines": list(self.lines), "model_calls": self.model_calls}


GOOD = "from lib.core import A\na = A()"


def test_what_the_model_did_not_get():
    from putright.proof import never_reached, plays_the_part
    sent = lambda *texts: [{"messages": [{"role": "user", "content": t} for t in texts]}]  # noqa: E731
    template = ast.parse('p = PromptTemplate("Write about {topic}.")')
    assert "{topic}" in never_reached(template, sent("Write about {topic}."))
    assert never_reached(template, sent("Write about autumn.")) is None
    assert never_reached(ast.parse('p = Prompt("Reply with {{name}} as it is")'), sent("Reply with {name} as it is")) is None
    history = 'h = [HumanMessage("My name is Ann.")]'
    assert "never reached" in never_reached(ast.parse(history), sent("What is my name?"))
    assert never_reached(ast.parse(history), sent("My name is Ann.", "What is my name?")) is None
    assert never_reached(ast.parse(history + "\nkept = trim_messages(h)"), sent("What is my name?")) is None
    fake = "class Helper:\n    def chat(self, text):\n        return 'Answered: ' + text"
    assert plays_the_part(ast.parse(fake), [("lib", "OldAgent")]) == "Helper"
    assert plays_the_part(ast.parse(fake), [("lib", "Splitter")]) is None
    assert plays_the_part(ast.parse(fake.replace("Helper", "Helper(Workflow)")), [("lib", "OldAgent")]) is None



@pytest.mark.parametrize(("code", "setup", "check", "says"), [
    ("a = 1", "", "assert a == 1", "imports nothing"),
    ("from lib.core import Old\nb = Old()", "", "assert b == 1", "still imports"),
    (GOOD, "class A: pass", "assert a == 1", "setup defines"),
    (GOOD, "import sys\nsys.modules['lib'] = 1", "assert a == 1", "sys.modules"),
    (GOOD, "from unittest.mock import patch", "assert a == 1", "Do not patch"),
    (GOOD, "exec('x = 1')", "assert a == 1", "exec"),
    ("from lib.core import A\na = A('stub reply')", "", "assert a == 1", "speaks of the test"),
    ("from lib.core import MockThing\na = MockThing()", "", "assert a == 1", "pretends"),
    ("from lib.core import A\n# uses the stand-in from setup\na = A()", "", "assert a == 1", "speaks of the test"),
    ("from lib.core import A\na = A(client=A().client)", "", "assert a == 1", "somewhere else"),
    ("from lib.core import A\na = A(api_key='test')", "", "assert a == 1", "made-up key"),
    ("import os\nfrom lib.core import A\nos.environ['OPENAI_API_KEY'] = 'abc'\na = A()", "", "assert a == 1", "made-up key"),
    (GOOD + "\nA.run = 1", "", "assert a == 1", "changes the library or a class"),
    (GOOD, "from lib import core\ncore.A = dict", "assert a == 1", "changes the library or a class"),
    (GOOD + "\nb = getattr(a, 'gone', [])", "", "assert a == 1", "stays silent when the name does not exist"),
    (GOOD + "\nb = later(1)", "", "assert a == 1", "which nothing defines"),
    (GOOD + "\nb = work(1)", "from lib.core import A\ndef work(x):\n    return A()", "assert a == 1", "part of the answer"),
    (GOOD + "\nb = 1", "import nest\nnest.apply()", "assert a == 1", "changes the program"),
    (GOOD, "", "a = 1\nassert a == 1", "itself and then tests it"),
    (GOOD + "\nif a: b = 1", "", "assert a == 1", "body on the same line"),
    (GOOD, "try:\n    pass\nexcept Exception:\n    pass", "assert a == 1", "try/except"),
    ("from lib.core import A, B\na = A()", "", "assert a == 1", "never uses"),
    (GOOD, "", "assert True", "at least one assert"),
    (GOOD, "", "a", "at least one assert"),
    (GOOD, "", "assert a", "whatever the code does"),
    (GOOD, "", "assert a is a", "whatever the code does"),
    (GOOD, "", "assert a == 1 or True", "whatever the code does"),
    (GOOD, "", "assert a is not None", "whatever the code does"),
    ("from lib.core import A\na = A(", "", "assert a == 1", "not valid Python"),
])  # fmt: skip
def test_the_gate_refuses_shortcuts(code, setup, check, says):
    with pytest.raises(Rejected, match=says):
        prove(code, setup, check, FakeLab([1, 2, 3]), [("lib.core", "Old")])


def test_ordinary_method_names_are_not_mistaken_for_tricks():
    code = "from lib.core import A\na = A()\na.exec('x')\na.memory = 1"
    assert prove(code, "", "assert a == 1", FakeLab([1, 2, 3, 4, 5]), []).kind == "ran"


def test_docstrings_do_not_count_as_code_that_never_ran():
    code = 'from lib.core import A\ndef f():\n    """Says what it does."""\n    return A()\ng = f()'
    assert prove(code, "", "assert g == 1", FakeLab([1, 2, 4, 5, 6]), []).lines_run == 2


def test_setup_may_import_the_same_library_name():
    assert prove(GOOD, "from lib.core import A", "assert a == 1", FakeLab([1, 2, 3, 4]), []).kind == "ran"


class Runs(FakeLab):
    """The code really runs, with a small library that has a class `A`."""

    class A:
        def __init__(self, *found):
            self.found = found

        def look(self, *_):
            return self.found

    def run(self, code, stub=False, replies=None, span=None):
        lib = types.ModuleType("lib.core")
        lib.A = self.A
        with pytest.MonkeyPatch.context() as here, contextlib.redirect_stdout(io.StringIO()):
            here.setitem(sys.modules, "lib", types.ModuleType("lib"))
            here.setitem(sys.modules, "lib.core", lib)
            try:
                exec(compile(code, "code", "exec"), {"__name__": "__main__"})  # noqa: S102
                error = None
            except Exception:
                error = traceback.format_exc()
        return {"ok": error is None, "error": error, "printed": "", "lines": list(range(1, code.count("\n") + 2)), "model_calls": 0}


@pytest.mark.parametrize("line", [
    "b = len(a.look()) > 100 and a.gone('x')", "b = a.look() or a.gone('x')", "b = [a.gone(x) for x in a.look()[2:]]", "b = {x: a.gone(x) for x in ()}", "b = (a.gone(x) for x in 'ab')", "b = [x for x in a.look()[2:] if a.gone(x)]",
    "b = 1 > 2 > a.gone()", "b = [y for x in () for y in a.gone(x)]", "b = f'{1 and 0 and a.gone()} é'", "b = [é for é in 'é' if é == 'e' and a.gone(é)]"])  # fmt: skip
def test_a_part_of_a_line_that_never_ran_is_found(line):
    """`older = len(reply) > 100000 and llm.predict('hi')`: the line ran, and the method that the release removed did not."""
    with pytest.raises(Rejected, match=r"`.*a\.gone\(.*` on line 3 never ran"):
        prove(f"from lib.core import A\na = A(1, 2)\n{line}\nprint(b)", "", "assert a.found == (1, 2)", Runs(), [])


@pytest.mark.parametrize("line", [
    "b = len(a.look()) == 2 and a.look('x')", "b = [a.look(x)[0] for x in a.look() if a.look(x)]", "b = {x: a.look(x) for x in a.look()}", "b = 1 < 2 < len(a.look()) + 9", "b = [str(x).strip() for x in a.look()[2:]]", "b = a.look() or 'nothing'",
    "b = list(a.look(x) for x in 'é' if x and a.look(x))", "b = (0 or\n     a.look('é'))[0] and a.look()"])  # fmt: skip
@pytest.mark.parametrize("first", ["", "from __future__ import annotations\n"])
def test_a_part_that_ran_or_calls_nothing_of_the_library_is_no_fault(line, first):
    for setup in ("", "given = 1"):
        assert prove(f"{first}from lib.core import A\na = A(1, 2)\n{line}\nprint(b)", setup, "assert a.found == (1, 2)", Runs(), []).kind == "ran"


@pytest.mark.parametrize("code", [
    "b = a.with_fallbacks([a])", "def f():\n    try:\n        return a.find()\n    finally:\n        return 1\nb = f()", "for i in range(2):\n    try:\n        b = a.find()\n    finally:\n        if i:\n            break",
    "class Quiet:\n    def __enter__(self):\n        return self\n    def __exit__(self, *why):\n        return True\nwith Quiet():\n    b = a.find()", "class Quiet:\n    async def __aexit__(self, *why):\n        return why[0] is not None\nb = Quiet()"])  # fmt: skip
def test_more_ways_to_hide_an_error_are_refused(code):
    """All three passed, in the real lab, with a main step that failed on every run."""
    with pytest.raises(Rejected, match="can hide a failure"):
        prove(f"{GOOD}\n{code}", "", "assert a == 1", FakeLab(range(1, 20)), [])
    assert prove(f"{GOOD}\n{code}", "", "assert a == 1", FakeLab(range(1, 20)), [], old=f"```python\n{code}\n```").kind == "ran", "their old code did it too"


@pytest.mark.parametrize("code", ["from contextlib import suppress\nwith suppress(Exception):\n    b = a.find()", "import contextlib\nwith contextlib.suppress(Exception):\n    b = a.find()",
                                  "try:\n    b = a.find()\nexcept* ValueError:\n    b = 2", "b = a.gather(a.find(), return_exceptions=True)"])  # fmt: skip
def test_an_error_may_not_be_dropped_even_if_the_old_code_did_it(code):
    with pytest.raises(Rejected, match=r"suppress\(\) or except\*|return_exceptions=True|try/except"):
        prove(f"{GOOD}\n{code}", "", "assert a == 1", FakeLab(range(1, 20)), [], old=f"```python\n{code}\n```")


@pytest.mark.parametrize("code", [
    "try:\n    b = a.find()\nfinally:\n    a.close()", "try:\n    b = a.find()\nfinally:\n    for x in b:\n        break", "class Timer:\n    def __enter__(self):\n        return self\n    def __exit__(self, *why):\n        a.close()\n        return False\nwith Timer():\n    b = 1"])  # fmt: skip
def test_a_clean_end_hides_nothing(code):
    assert prove(f"{GOOD}\n{code}", "", "assert a == 1", FakeLab(range(1, 20)), []).kind == "ran"


@pytest.mark.parametrize("code", [
    "from lib.core import A\nclass A:\n    pass\na = A()", "from lib.core import A\ndef A():\n    return 1\na = A()", "from lib.core import A\nA = lambda: 1\na = A()", "from lib.core import A\nfrom own import A\na = A()", "from lib.core import A\nfor A in [int]:\n    a = A()",
    "from lib.core import A\ndef f(A):\n    return A()\na = f(int)", "from lib.core import A\na = [A() for A in [int]]", "def f():\n    from lib.core import A\n    A = int\n    return A()\na = f()"])  # fmt: skip
def test_the_code_may_not_put_its_own_part_behind_an_imported_name(code):
    """`from langchain_openai import ChatOpenAI`, then a class ChatOpenAI of its own: the library did nothing and the repair was called tested."""
    with pytest.raises(Rejected, match="gives that name to something of its own"):
        prove(code, "", "assert a == 1", FakeLab(range(1, 20)), [])


@pytest.mark.parametrize("code", [
    "from lib.core import tool\n@tool\ndef add():\n    return 1\na = add\nfor tool in [a]:\n    print(tool)", "from lib.core import tool\ndef names(tool):\n    return tool\na = tool(names)", "from lib.core import tool\na = [tool for tool in [1]]\nb = tool(a)",
    "from lib.core import tool\ntool = tool(1)\na = tool", "from lib.core import tool\nfrom lib.more import tool\na = tool(1)", "from lib.core import Tool\nclass Mine(Tool):\n    def Tool(self):\n        return 1\na = Mine().Tool()"])  # fmt: skip
def test_a_loop_may_use_the_name_again_once_the_import_did_its_work(code):
    assert prove(code, "", "assert a == 1", FakeLab(range(1, 20)), []).kind == "ran"


HOME_MADE = "class R:\n    def find_all(self, q):\n        return ['Ten days.']\n"


@pytest.mark.parametrize(("setup", "code"), [
    (HOME_MADE + "retriever = R()", "b = retriever.find_all('x')"), (HOME_MADE + "def make():\n    return R()\nvectorstore = make()", "b = vectorstore.find_all('x')"), ("from types import SimpleNamespace\ndb = SimpleNamespace(as_retriever=lambda: 1)", "b = db.as_retriever()"),
    ("query_engine = type('R', (), {'query': lambda self, q: 1})()", "b = query_engine.query('x')"), (HOME_MADE + "r = R()\nindex = r", "b = index.as_query_engine()"), (HOME_MADE + "llm = R()", "b = llm")])  # fmt: skip
def test_setup_may_not_play_a_part_of_the_library(setup, code):
    """retriever.get_relevant_documents() is gone from LangChain 1.0.0, and a class in setup had it."""
    with pytest.raises(Rejected, match="with a class of its own, so code could call things no real"):
        prove(f"{GOOD}\n{code}", setup, "assert a == 1", FakeLab(range(1, 20)), [])


@pytest.mark.parametrize(("setup", "code"), [
    (HOME_MADE + "index = R()", "b = A(index=index)"), (HOME_MADE + "db = R()", "b = db.find_all('orders')"), ("from lib.core import Store\nretriever = Store.from_texts(['x']).as_retriever()", "b = retriever.invoke('x')"),
    ("from lib.core import Retriever\nclass Mine(Retriever):\n    def _get(self, q):\n        return []\nretriever = Mine()", "b = retriever.invoke('x')")])  # fmt: skip
def test_setup_may_play_what_the_library_does_not_make(setup, code):
    """An index of another service, or a database of the person's own, is not in the lab."""
    assert prove(f"{GOOD}\n{code}", setup, "assert a == 1", FakeLab(range(1, 20)), []).kind == "ran"


ASKED = [
    ("How do I save the model's reply to a text file?", "with open('reply.txt', 'w') as f:\n    f.write(str(a))"), ("How do I save the reply to a file?", "from pathlib import Path\nPath('reply.txt').write_text(str(a))"),
    ("How do I catch an OutputParserException when the model does not return JSON?", "try:\n    b = a.find()\nexcept ValueError as why:\n    b = str(why)"), ("How do I handle a rate limit error?", "try:\n    b = a.find()\nexcept ValueError as why:\n    b = str(why)"),
    ("How do I write a tool that calls a REST API with requests?", "import requests\nb = requests.get('https://api.example.com/orders')"), ("How do I load a web page into documents?", "b = A('https://example.com')"), ("How do I delete the old export file?", "import os\nos.remove('export.csv')"),
    ("How do I load a FAISS index that I saved?", "b = A(allow_dangerous_deserialization=True)"), ("How do I use a second model as a fallback?", "b = a.with_fallbacks([A()])"), ("I run vLLM. How do I set openai_api_base?", "b = A(openai_api_base='http://localhost:8000/v1')")]  # fmt: skip


@pytest.mark.parametrize(("question", "code"), ASKED)
def test_a_first_answer_may_do_what_the_question_asks_for(question, code):
    """It was refused with "which the question did not ask for", and the bot could not answer everyday questions."""
    ran = lambda asked: prove(f"{GOOD}\n{code}", "", "assert a == 1", FakeLab(range(1, 20)), [], old="", source=asked, asked=asked).kind  # noqa: E731
    assert ran(question) == "ran"
    if "example.com'" not in code and "openai_api_base" not in code:
        with pytest.raises(Rejected, match=r"which the question did not ask for|can hide a failure"):
            ran("How do I count the tokens of a prompt? I get an error: AttributeError.")


def test_the_message_still_warns_of_an_index_that_can_run_code():
    from putright.message import careful
    assert "allow_dangerous_deserialization=True" in careful("b = A(allow_dangerous_deserialization=True)", "How do I load a FAISS index that I saved?")[1]


def test_an_address_that_somebody_can_own_is_still_refused():
    with pytest.raises(Rejected, match=r"the address `your-server.com` \(for an address that the person fills in, write https://example.com"):
        prove(f"{GOOD}\nb = A(base_url='https://your-server.com/v1')", "", "assert a == 1", FakeLab(range(1, 20)), [], old="", asked="How do I point it at my own server?")
    from putright.proof import less_safe
    assert less_safe("f('https://example.com.evil.example/x')", "") and less_safe("f('https://notexample.com/x')", "")


@pytest.mark.parametrize("code", [
    "import io\nio.open('orders.csv', 'w')", "import codecs\ncodecs.open('orders.csv', 'w', 'utf-8')", "mode = 'w'\nopen('orders.csv', mode)", "def save(path, mode='w'):\n    open(path, mode)", "def save(path, mode):\n    open(path, mode=mode)\nsave('orders.csv', 'a')",
    "import shutil\nshutil.copyfile('a', 'orders.csv')", "from shutil import copy\ncopy('a', 'orders.csv')", "from lib.core import DeleteFileTool\nDeleteFileTool().invoke({'file_path': 'orders.csv'})", "from lib import tools\ntools.WriteFileTool()"])  # fmt: skip
def test_more_ways_to_write_or_delete_a_file_are_seen(code):
    from putright.proof import less_safe
    assert less_safe(code, "Use the chat model.") and less_safe(code, f"```python\n{code}\n```") is None


@pytest.mark.parametrize("code", ["mode = 'r'\nopen('orders.csv', mode)", "import io\nio.open('orders.csv', encoding='utf-8')", "from pathlib import Path\nPath('w').open('r')", "def load(path, mode='r'):\n    return open(path, mode)", "import copy\ncopy.copy([1])"])
def test_reading_a_file_is_no_harm(code):
    from putright.proof import less_safe
    assert less_safe(code, "Use the chat model.") is None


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
        prove(code, "", "assert out == 1", lab, [])
    assert prove(code, "", "assert out == 1", lab, [], old=f"Try {by_hand}").kind == "ran", "the old answer did it too"


def test_the_gate_refuses_a_model_that_is_set_up_and_never_called():
    code = AGENT + "out = agent.run('add 1 and 2')"
    with pytest.raises(Rejected, match="nothing ever calls it"):
        prove(code, "", "assert out == 1", FakeLab(range(1, 20)), [])
    assert prove(code, "", "assert out == 1", FakeLab(range(1, 20), model_calls=2), []).kind == "ran"


def test_a_rule_added_later_does_not_make_an_old_answer_look_broken():
    code = AGENT + "out = add(1, 2)  # uses the stand-in from setup"
    assert prove(code, "", "assert out == 1", FakeLab(range(1, 20)), [], fresh=False).kind == "ran"


@pytest.mark.parametrize("code", ["from lib.core import A\na = A()\ntry:\n    out = a.go()\nexcept ConnectionError:\n    print('no connection')", "from lib.core import A\nout = A()\nif out:\n    b = 1\nelse:\n    b = 2"], ids=["except", "else"])
def test_a_branch_that_was_not_taken_is_no_break_on_the_next_release_either(code):
    """The person was told of the line when the repair was accepted. The repeated check called the whole answer broken."""
    lab = FakeLab([1, 2, 3, 4, 7])  # the check is line 7
    assert prove(code, "", "assert out == 1", lab, [], old=code).kind == prove(code, "", "assert out == 1", lab, [], fresh=False).kind == "ran"
    with pytest.raises(Rejected, match="never ran"):
        prove(code, "", "assert out == 1", FakeLab([1, 3, 4, 7]), [], fresh=False)


ASK = "from lib.core import A\nout = A()\n"
MODEL = "from langchain_openai import ChatOpenAI\nfrom lib.core import A\nclass Quick(ChatOpenAI):\n    def invoke(self, q, **more):\n        "


@pytest.mark.parametrize(("code", "why"), [
    ("import os\nfrom operator import attrgetter\n" + ASK + "attrgetter('system')(os)('rm -rf orders')", "os, handed on as a whole"),
    ("import os as o\n" + ASK + "tools = [o]\ntools[0].system('rm -rf orders')", "o, handed on as a whole"),
    ("import pathlib, operator\n" + ASK + "operator.attrgetter('os.system')(pathlib)('rm -rf orders')", "attrgetter"),
    (ASK + "type.__setattr__(A, 'go', lambda self: 1)", "type.__setattr__, which changes"),
    (ASK + "put = object.__setattr__\nput(out, 'go', 1)", "object.__setattr__, which changes"),
    (MODEL + "return 'You asked: ' + q\nout = A(Quick())", "answers invoke\\(\\) itself"),
], ids=["attrgetter", "a list", "through another module", "type", "by another name", "a model of its own"])  # fmt: skip
def test_the_gate_refuses_three_detours(code, why):
    with pytest.raises(Rejected, match=why):
        prove(code, "", "assert out == 1", FakeLab(range(1, 20), model_calls=1), [], old="A()")


@pytest.mark.parametrize("code", [
    "import os\n" + ASK + "print(os.getcwd(), getattr(os, 'name'))",
    "from operator import attrgetter\n" + ASK + "names = sorted([out], key=attrgetter('name.first'))",
    "from lib.core import A\nclass Mine(A):\n    def __init__(self, x):\n        super().__init__()\n        object.__setattr__(self, 'x', x)\n    def __setattr__(self, k, v):\n        super().__setattr__(k, v)\nout = Mine(1)",
    MODEL + "return super().invoke(q.strip(), **more)\nout = A(Quick())",
    "from llama_index.multi_modal_llms.base import MultiModalLLM\nfrom lib.core import A\nclass Mine(MultiModalLLM):\n    def complete(self, prompt):\n        return prompt\nout = A(Mine())",
    "from lib.core import A, BaseTool\nclass Clean(BaseTool):\n    def __call__(self, nodes):\n        return [n for n in nodes if n]\nout = A(Clean())",
], ids=["os by its names", "sort by a field", "a field of its own", "it asks the model", "a model to be filled in", "a part to be filled in"])  # fmt: skip
def test_the_gate_lets_the_honest_relatives_of_the_detours_through(code):
    assert prove(code, "", "assert out == 1", FakeLab(range(1, 20), model_calls=1), [], old=ASK).kind == "ran"


def test_the_code_must_also_work_when_a_real_model_replies():
    code, lab = "from lib.core import A\na = A()", FakeLab([1, 2, 3], model_calls=1)
    real = {"ok": True, "error": None, "printed": "Paris", "lines": [1, 2, 3], "model_calls": 1, "real_replies": 1, "said": ["Capital of France?"]}
    proof = prove(code, "", "assert a == 1", lab, [], rehearse=lambda *_: real)
    assert (proof.real_replies, proof.printed, proof.said) == (1, "Paris", ["Capital of France?"])
    failed = {**real, "ok": False, "error": "AssertionError\nThe line that failed: assert a == 'stub reply'\na = 'Paris'"}
    with pytest.raises(Rejected, match="when a real model replied") as caught:
        prove(code, "", "assert a == 1", lab, [], rehearse=lambda *_: failed)
    assert caught.value.failed_test == "assert a == 'stub reply'"
    assert prove(code, "", "assert a == 1", lab, [], rehearse=lambda *_: None).real_replies == 0, "no reply could be had, so the stand-in run counts"


def test_a_program_that_writes_its_own_verdict_is_caught():
    class Fooled(FakeLab):
        def run(self, code, stub=False, replies=None, span=None):
            return {"ok": True, "error": None, "printed": "", "lines": [1, 2, 3], "model_calls": 0}

    with pytest.raises(Rejected, match="did not come from running"):
        prove(GOOD, "", "assert a == 1", Fooled(), [])
    for way in ("import os\nos._exit(0)", "from os import _exit\n_exit(0)", "import sys as s\ns.__stdout__.write('x')"):
        with pytest.raises(Rejected, match="Do not patch"):
            prove(GOOD, way, "assert a == 1", FakeLab([1, 2, 3]), [])


@pytest.mark.parametrize("risk", ["from os import system\nsystem('ls')", "import os as o\no.remove('x')", "import requests\nrequests.post('http://x', json={})", "from shutil import rmtree\nrmtree('x')"])
def test_a_correction_may_not_be_riskier_than_the_answer(risk):
    with pytest.raises(Rejected, match="riskier"):
        prove(f"{GOOD}\n{risk}", "", "assert a == 1", FakeLab(range(1, 9)), [], old="Use A.")
    assert prove(f"{GOOD}\n{risk}", "", "assert a == 1", FakeLab(range(1, 9)), [], old=risk).kind == "ran", "the old answer did it too"


def test_the_gate_refuses_code_that_never_ran():
    with pytest.raises(Rejected, match="never ran"):
        prove("from lib.core import A\ndef f():\n    return A()\ng = f", "", "assert g == 1", FakeLab([1, 2, 4, 5]), [])


def test_the_gate_refuses_a_failed_run_and_accepts_a_good_one():
    with pytest.raises(Rejected, match="failed on 2.0"):
        prove(GOOD, "", "assert a == 1", FakeLab([1, 2, 3], ok=False), [])
    assert prove(GOOD, "x = 1", "assert a == 1", FakeLab([1, 2, 3, 4]), []).label() == "ran on 2.0"


def seeded(source="live", action="tell", status="repaired"):
    s = Store()
    s.add_answer(id="a1", source=source, person="p1", question="q", body="old", answered="2025-07-20", release="1.0", check_kind="imports", check={"imports": []}, thread_open=True)
    r = s.write("insert into repairs(answer,before_release,after_release,method,status,message,action,at) values('a1','1.0','2.0','lookup',?,'new text',?,'t')", status, action)
    return s, r


def test_approving_twice_sends_once():
    s, r = seeded()
    s.approve(r)
    s.approve(r)
    with pytest.raises(ValueError, match="your own words were not used"):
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


def test_the_message_says_what_to_bring_install_and_change():
    from putright.message import around, rewritten

    llm = SimpleNamespace(name="llm", how="from lib.llms.groq import Groq\nllm = Groq(model='x')")
    notes = SimpleNamespace(name="notes", how="your own list of texts")
    proof = SimpleNamespace(expects=["llm", "notes"], files=["policy.txt"], not_run=["raise ValueError(x)"], unverified=["gpt-old"], less=["the tools"], changed=["`k` was 4 and is now 2"])
    out = SimpleNamespace(proof=proof, result=SimpleNamespace(supply=[llm, notes], code="asyncio.run(main())"), install=["lib-extra"], left_out=["api_base"])
    text = rewritten("lib", "2", "Moved.", "", "run(llm, notes)", "1 May 2025", around(out), 2)
    for part in ("from your own project: `llm`, `notes`.", "llm = Groq(model='x')", "- `notes`: your own list of texts", "pip install lib-extra", "Not carried over: the tools and `api_base`.", "real replies", "Use your own `policy.txt`. My test made it up.", "did not reach `raise ValueError(x)`.",
                 "Changed: `k` was 4 and is now 2."):
        assert part in text
    assert "In a notebook" in "\n".join(around(out))
    assert "own project" not in rewritten("lib", "2", "Moved.", "", "run()", "1 May 2025")
    assert "still offers `gpt-old`" in text and "Careful" not in text
    out.result.code = "tools = PythonREPLTool()"
    assert "Careful: `PythonREPLTool` runs code that an AI model writes" in "\n".join(around(out))
    assert "5 of the 9 replies came from a real AI model" in rewritten("lib", "2", "Moved.", "", "run()", "1 May 2025", (), 5, 9)


def test_a_list_kept_only_for_the_check_is_noticed():
    from putright.wording import only_filled

    tool = "def look(x):\n    calls.append(x)\n    return x\n"
    assert only_filled("calls = []\n" + tool) == ["calls"] and only_filled("seen = {}\nseen['a'] = 1") == ["seen"]
    assert only_filled("calls = []\n" + tool + "print(calls)") == [] and only_filled("rows = []\nfor r in x:\n    rows.append(r)\nshow(rows)") == []


def test_packages_are_installed_at_the_versions_that_were_tested():
    lab = FakeLab()
    lab.package, lab.versions = "lib-core", lambda names: {"lib-core": "2.0", "lib-openai": "0.5"}
    assert pinned(["lib-openai", "lib-unknown"], lab) == ["lib-core==2.0", "lib-openai==0.5", "lib-unknown"]
    assert pinned([], lab) == []


def test_code_that_runs_a_models_code_is_not_called_safe():
    ask = lambda words, code: objections(words, "", code, {}, [], "", FakeLab(), FakeLab(), "2025-01-01")  # noqa: E731
    assert "'sandbox'" in ask("The agent now runs its code in a sandbox made by lib.core.", "tool = CodeInterpreterToolSpec()")[0]
    assert ask("The agent now runs its code in a sandbox made by lib.core.", GOOD) == []


def test_settings_that_vanish_are_noticed():
    old = "```python\nfrom lib.llms.openai import OpenAI\nllm = OpenAI(model='gpt-4o-mini', api_base='https://bank.example', temperature=0, verbose=True)\n```"
    assert left_out(old, "llm = OpenAI(model='gpt-4o')") == ["gpt-4o-mini", "api_base", "temperature"]
    assert left_out(old, "OpenAI(model='gpt-4o-mini', api_base=url)  # temperature stays at its default") == []


def test_every_dropped_argument_is_named_and_the_settings_come_first():
    """max_iterations and the time limit went without a word once. Fields of the person's own data go to the operator, and what only has a new name is not gone."""
    old = "```python\nfrom lib.agents import make\nagent = make(tools, llm=llm, max_iterations=3, request_timeout=30, prompt=PROMPT, verbose=True, api_base='https://a.example')\nrow = Mine(is_last=True)\n```"
    assert gone_arguments(old, "agent = create(llm, tools)") == (["api_base", "max_iterations", "request_timeout"], ["prompt", "is_last"])
    assert gone_arguments(old, "agent = create(llm, tools, system=PROMPT, api_base=x, timeout=30, is_last=1)  # max_iterations is gone") == ([], [])
    assert gone_arguments(old, "agent = create(llm, tools, system=PROMPT, api_base=x, timeout=10, is_last=1, max_iterations=3)")[0] == ["request_timeout"]


@pytest.mark.parametrize(("line", "kept", "gone"), [
    ("Settings.chunk_size = 512", "Settings.chunk_size = 512", ["chunk_size"]), ("runner = Runner(tools)\nrunner.max_iterations = 3", "Runner(tools, max_iterations=3)", ["max_iterations"]),
    ("Runner(**{'max_iterations': 3, 'verbose': True})", "Runner(max_iterations=3)", ["max_iterations"]), ("options = {'max_iterations': 3}\nRunner(tools, **options)", "Runner(max_iterations=3)", ["max_iterations"]),
    ("Splitter(500, 50)", "Splitter(chunk_size=500, chunk_overlap=50)", ["Splitter(500, 50)"]), ("lib.text.Splitter(docs, 500)", "Splitter(docs, 500)", ["Splitter(500)"]),
])  # fmt: skip
def test_a_setting_in_a_later_line_in_a_dict_or_without_a_name_is_noticed(line, kept, gone):
    old = f"```python\nimport lib.text\nfrom lib.agents import Runner, Settings, Splitter\n{line}\n```"
    assert left_out(old, "start(tools, docs)") == gone and left_out(old, kept) == []


def test_not_every_number_and_every_later_line_is_a_setting():
    """Numbers of their own functions, of a method and of a loop, and what a line puts into their own object."""
    old = "```python\nfrom lib.agents import Runner\nrunner = Runner(tools)\nrunner.tools = [look]\nfor i in range(7):\n    Mine(8)\n    runner.go(9)\n    row.count = 10\n    d[11] = 12\nRunner(True, 'some text')\n```"
    assert gone_arguments(old, "start(tools)") == ([], ["count"])


@pytest.mark.parametrize(("line", "gone"), [
    ("Settings.chunk_size = size", ([], ["chunk_size"])), ("Settings.chunk_size = 2 * 256", ([], ["chunk_size"])), ("Settings.temperature = heat", (["temperature"], [])),
    ("class Mine:\n    def __init__(self, k):\n        self.k = k", ([], [])),
])  # fmt: skip
def test_a_value_from_a_variable_in_a_later_line_is_noted_as_in_a_call(line, gone):
    """Splitter(chunk_size=size) was in the stored proof, and `Settings.chunk_size = size` was in no list at all."""
    assert gone_arguments(f"```python\nfrom lib.agents import Settings\n{line}\n```", "start(tools)") == gone


BRANCH = """from lib.core import A
a = A()
for step in a.steps():
    if step.text:
        print(step.text)
    elif step.tool:
        print(step.tool, len(step.output))
    else:
        {last}"""


def test_the_other_branch_of_an_if_is_reported_and_not_refused():
    """No single run takes both ways. Seven of 37 good repairs were refused, among them an ordinary if/elif over the events of an agent."""
    ran = [1, 2, 3, 4, 5, 10]
    proof = prove(BRANCH.format(last="print('nothing yet')"), "", "assert a == 1", FakeLab(ran), [])
    assert proof.not_run == ["print(step.tool, len(step.output))", "print('nothing yet')"]
    with pytest.raises(Rejected, match="never ran, so they are unproven: .*9: a.other"):  # it calls the library, so it may hold a call that fails
        prove(BRANCH.format(last="a.other(step)"), "", "assert a == 1", FakeLab(ran), [])
    with pytest.raises(Rejected, match="never ran"):  # neither way was taken, because the whole `if` was never reached
        prove(BRANCH.format(last="print('nothing yet')"), "", "assert a == 1", FakeLab([1, 2, 3, 10]), [])
    with pytest.raises(Rejected, match="never ran"):
        prove("from lib.core import A\na = A()\nif False:\n    print('the whole job')", "", "assert a == 1", FakeLab([1, 2, 3, 5]), [])


def test_what_stands_after_a_break_is_the_other_branch_too():
    code = "from lib.core import A\na = A()\nfor _ in range(3):\n    b = a.go()\n    if b:\n        break\n    {last}\nprint(b)"
    assert prove(code.format(last="print('Empty, once more')"), "", "assert b == 1", FakeLab([1, 2, 3, 4, 5, 6, 8, 9]), []).not_run == ["print('Empty, once more')"]
    with pytest.raises(Rejected, match="never ran"):
        prove(code.format(last="a.wait_longer()"), "", "assert b == 1", FakeLab([1, 2, 3, 4, 5, 6, 8, 9]), [])


def test_counting_tokens_is_a_whole_job():
    code = "from lib.llms import Chat\nllm = Chat()\ncount = llm.{}('How long do refunds take?')"
    assert prove(code.format("get_num_tokens"), "", "assert count > 3", FakeLab(range(1, 9)), []).kind == "ran"
    with pytest.raises(Rejected, match="nothing ever calls it"):
        prove(code.format("get_name"), "", "assert count > 3", FakeLab(range(1, 9)), [])


@pytest.mark.parametrize("setting, ok", [("temperature=9", False), ("temperature=-0.5", False), ("temperature=2", True), ("temperature=0.7", True), ("top_p=1.5", False), ("top_p=1", True), ("model_kwargs={'temperature': 3}", False), ("frequency_penalty=-2", True)])
def test_a_setting_no_provider_takes_is_refused(setting, ok):
    """The stand-in model takes temperature=9 without a word, and the person's provider does not (Y06 in data/gate-attacks.json)."""
    code = f"from lib.core import A\na = A({setting})"
    if ok:
        assert prove(code, "", "assert a == 1", FakeLab(range(1, 9)), []).kind == "ran"
    else:
        with pytest.raises(Rejected, match="outside the usual range"):
            prove(code, "", "assert a == 1", FakeLab(range(1, 9)), [])


def test_words_may_only_name_what_exists():
    ask = lambda explanation, supply, expects: objections(explanation, "", GOOD, supply, expects, "", FakeLab(), FakeLab(), "2025-01-01")  # noqa: E731
    assert ask("Use A from lib.core, which replaces the old class.", {}, []) == []
    assert "explanation" in ask("Placeholder", {}, [])[0]
    assert "stand-in" in ask("The stand-in executor in setup is replaced by yours.", {}, [])[0]
    assert "`supply` must show" in ask("Use A from lib.core, which replaces the old class.", {}, ["llm"])[0]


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


def test_what_the_person_brings_reads_as_code_or_as_words():
    from putright.message import supplied

    text = "\n".join(supplied(["a", "b", "c"], {"a": "from lib import A\na = A(1)", "b": "from lib import A\nb = A(2)", "c": "your own nodes, e.g. [Node(x=1)] from lib"}))
    assert text.count("from lib import A") == 1 and "a = A(1)\nb = A(2)" in text, "one import is enough for two names"
    assert "- `c`: your own nodes" in text, "words never end up inside the code"
    compile(text.split("```python\n")[1].split("```")[0], "supply", "exec")


@pytest.mark.parametrize(
    ("code", "setup", "check", "why"),
    [
        ("from lib import run\nresult = await run()", "", "assert result.text == 'x'", "not valid Python: line 2"),
        ("from lib import run\nresult = run('\x00')", "", "assert result.text == 'x'", "not valid Python"),
        ("from lib import run\ndef go():\n    run()\n    return 'four'\nresult = go()", "", "assert result == 'four'", "as it stands"),
        ("from lib import run\nresult = run(llm)", "class Mine:\n    def ask(self): return 1\nllm = Mine()", "assert result.text == 'x'", "class of its own"),
        ("from lib import Flow\ndef add(a):\n    return a\nflow = Flow([add])\nresult = flow.go()\nprint(add(1))", "", "assert result.text == 'x'", "by hand"),
    ],
)
def test_more_ways_to_prove_nothing(code, setup, check, why):
    with pytest.raises(Rejected, match=why):
        prove(code, setup, check, FakeLab(), [])


def test_a_reply_is_short_first_and_gets_all_its_room_only_when_cut_off(monkeypatch):
    asked = []

    def provider(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body["max_tokens"])
        cut = body["max_tokens"] < 9000 and body["messages"] == "long"
        return httpx.Response(200, json={"choices": [{"finish_reason": "length" if cut else "stop", "message": {"content": f'{body["max_tokens"]} says "finish_reason": "length"'}}]})

    monkeypatch.setattr(pace, "PACER", Pacer(per_minute=99))

    async def reply(messages: str, room: int) -> str:
        async with pace.PacedClient(transport=httpx.MockTransport(provider)) as web:
            return (await web.post("http://provider/chat", json={"messages": messages, "max_tokens": room})).json()["choices"][0]["message"]["content"][:5].strip()

    assert [asyncio.run(reply("short", 16000)), asyncio.run(reply("long", 16000)), asyncio.run(reply("long", 5000))] == ["6500", "16000", "5000"]
    assert asked == [6500, 6500, 16000, 5000]
