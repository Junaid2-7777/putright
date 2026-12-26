"""docs/gate.md lists the rules of the two gates. Every example on it runs through the code here, and every function and test it names has to exist."""
import ast
import contextlib
import importlib
import io
import re
import sys
import traceback
import types
from datetime import date
from functools import cache, cached_property
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_calls import Here
from test_rules import FakeLab

from putright import fact_gate, facts
from putright.calls import compare
from putright.libraries import LIBRARIES
from putright.moves import RELEASE, Move
from putright.pages import Statement
from putright.proof import Rejected, prove
from putright.rewrite import apply
from putright.wording import objections

ROOT = Path(__file__).parents[1]
PAGE = (ROOT / "docs" / "gate.md").read_text(encoding="utf-8")
NAMES = LIBRARIES["docker-hub"].names
TODAY = date(2025, 2, 22)  # the page names this day
LIB = '''
class Model:
    """A chat model that repeats what it is asked."""
    calls = 0
    def __init__(self, name="small", temperature=0): self.name = name
    def invoke(self, text):
        Model.calls += 1
        return f"Reply to: {text}"
class Agent:
    def __init__(self, model, tools=()): self.model, self.tools = model, tools
    def run(self, text): return self.model.invoke(" ".join([text, *(str(tool(text)) for tool in self.tools)]))
class Index:
    def __init__(self, texts): self.texts = list(texts)
    def find(self, words): return [x for x in self.texts if words in x]
    def delete(self, *names): self.texts = []
def trim(history, max_tokens=3, strategy="last"): return history[-max_tokens:] if strategy == "last" else history[:max_tokens]
'''
BEFORE = LIB.replace('name="small"', "engine=None").replace("= name", "= engine").replace("def invoke", "def predict").replace("def __init__(self, texts)", "def __init__(self, texts=())")
LEFT_OUT = ("Model", "Agent", "Index", "trim")  # the page leaves out their import where it is not the point


def tables() -> list[tuple[str, list[str], list[str]]]:
    """Every row of every table on the page, with the heading above it and the names of its columns."""
    found, heading, columns = [], "", []
    for line in PAGE.splitlines():
        if line.startswith("#"):
            heading = line.lstrip("# ")
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")] if line.startswith("|") else []
        if not cells:
            columns = []
        elif not columns:
            columns = cells
        elif set(line) - set("| -"):
            found.append((heading, columns, cells))
    return found


ROWS = tables()
of = lambda *columns: [pytest.param(*cells, id=f"{heading}: {cells[0][:50]}") for heading, names, cells in ROWS if names == list(columns)]  # noqa: E731


def labelled(cell: str) -> dict[str, list[str]]:
    """The lines of a cell by the word before them: "Asked: What does Pro cost?" stands under "Asked", and a line without such a word under ""."""
    out: dict[str, list[str]] = {}
    for line in cell.split("<br>"):
        m = re.match(r"(Asked|Elsewhere|Old answer|New answer|Page before|Page then|Page now|Another page|Setup|Test): (.*)", line, re.S)
        label, text = (m[1], m[2]) if m else ("", line)
        out.setdefault(label, []).append(text[1:-1] if text.startswith("`") and text.endswith("`") else text)
    return out


def refused(cell: str) -> tuple[str, str]:
    """What is refused, and the part of the reason that the page quotes."""
    text, _, reason = cell.rpartition("<br>")
    assert reason.startswith("*") and reason.endswith("*"), cell
    return text, reason.strip("*")


def test_every_row_was_read():
    assert len(ROWS) == sum(line.startswith("| ") for line in PAGE.splitlines()) - 2 * len({(heading, tuple(names)) for heading, names, _ in ROWS})
    assert len(ROWS) > 80 and all(len(cells) == len(names) for _, names, cells in ROWS)


def test_every_function_and_test_on_the_page_exists():
    prose = [line for line in PAGE.splitlines() if "::" in line and not line.startswith(("|", "**How to read"))]
    where = "\n".join([*(cells[-1] for *_, cells in ROWS), *prose])
    named = re.findall(r"`([a-z_]+)\.((?:Names\.|Plan\.|Cell\.)?\w+)`", where)
    assert len(named) >= len(ROWS)
    for module, path in named:
        thing = importlib.import_module(f"putright.{module}")
        for part in path.split("."):
            thing = getattr(thing, part)  # an AttributeError here names what the page still promises
        assert callable(thing) or isinstance(thing, cached_property), path
    tests = re.findall(r"`(test_\w+)::(test_\w+)`", where)
    assert len(tests) >= len(ROWS)
    for file, name in tests:
        assert name in {n.name for n in ast.parse((ROOT / "tests" / f"{file}.py").read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}, f"{file}::{name}"


# Answers from pages


def page_of(lines: list[str]) -> SimpleNamespace:
    return SimpleNamespace(statements=lambda: [Statement("Limits", "", x) for x in lines], names=NAMES, day=TODAY, package="Docker", version="2025.2.22", folder=ROOT / "no older version")


@cache
def not_let_through(lines: str, wrong: str) -> list[str]:
    """What the gate has against the refused draft of a row."""
    said = labelled(lines)
    return against(refused(wrong)[0], list(range(len(said[""]))), said)


def against(text: str, on: list[int], said: dict[str, list[str]]) -> list[str]:
    """What the gate has against a draft that stands on these lines."""
    before = said.get("Page before", [])
    case = facts.Asked((said.get("Asked") or ["What applies?"])[0], page_of([*said[""], *said.get("Elsewhere", [])]), None, (said.get("Old answer") or [""])[0],
                       [{"page": "Limits", "under": "", "text": x} for x in before[:1]], page_of(before) if before else None, False)  # fmt: skip
    return facts.objections(case, facts.Stated(answer=text, because=on, still_true=False, changed=""))[0]


@pytest.mark.parametrize(("stops", "lines", "wrong", "right", "where"), of("What it stops", "The page says", "Refused, and why", "Let through", "Where, and its test"))
def test_a_sentence_about_a_page_comes_out_as_written(stops, lines, wrong, right, where):
    said = labelled(lines)
    every = len(said[""]) + len(said.get("Elsewhere", []))
    assert any(refused(wrong)[1] in why for why in not_let_through(lines, wrong)), not_let_through(lines, wrong)
    drafts = [against(right, on, said) for on in (list(range(every)), *([i] for i in range(every)))]
    assert [] in drafts, drafts


def decide(function: str, cell: str) -> bool:
    said = labelled(cell)
    first = lambda label: (said.get(label) or [""])[0]  # noqa: E731
    old, new, then, now, other, ask = first("Old answer"), first("New answer"), said.get("Page then", []), said.get("Page now", []), said.get("Another page", []), "What applies?"
    here = said.get("Elsewhere", [])  # another line of the same page
    return bool({
        "bears": lambda: fact_gate.bears(old, now, ask, NAMES),
        "clash": lambda: fact_gate.clash(old, now, ask, NAMES),
        "against": lambda: fact_gate.against(old, now, ask, NAMES),
        "narrower": lambda: fact_gate.narrower(old, then, now, ask, NAMES),
        "replaced_by": lambda: fact_gate.replaced_by(old, then, now, ask, NAMES, then),
        "nothing_instead": lambda: fact_gate.nothing_instead(old, new, now, ask, NAMES, then),
        "jump": lambda: fact_gate.jump(old, then, new, now, ask, NAMES, then),
        "another_matter": lambda: fact_gate.another_matter(old, new, ask, NAMES),
        "rival": lambda: fact_gate.rival(new, now, [*now, *here, *other], ask, NAMES, ["Limits"] * len([*now, *here]) + ["Prices"] * len(other)),
    }[function]())  # fmt: skip


@pytest.mark.parametrize(("asks", "yes", "no", "where"), of("What the program asks", "Yes", "No", "Where, and its test"))
def test_an_old_answer_is_decided_as_written(asks, yes, no, where):
    function = re.search(r"`fact_gate\.(\w+)`", where)[1]
    assert decide(function, yes) and not decide(function, no)


# Answers with code


class Small(FakeLab):
    """A lab without a container. The code really runs, on the small library of the page, and the lab writes down which lines ran."""

    root, version, package = "lib.chat", "2.0", "lib"

    def library(self) -> types.ModuleType:
        exec(LIB, (made := types.ModuleType("lib.chat")).__dict__)  # noqa: S102
        return made

    def probe(self, pairs):
        return {(module, name): "ok" if module == "lib.chat" and hasattr(self.library(), name) else "missing" for module, name in pairs}

    def run(self, code, stub=False, replies=None, span=None):
        chat, lib, lines, by_code, error, out = self.library(), types.ModuleType("lib"), set(), set(), None, io.StringIO()
        end = max(span) if span else 0  # the last line of the code. What runs while a later line is on belongs to the test
        lib.chat = chat

        def follow(frame, *_):
            if frame.f_code.co_filename != "code":
                return None
            lines.add(frame.f_lineno)
            top = frame
            while top.f_code.co_name != "<module>":
                top = top.f_back
            by_code.update([frame.f_lineno] if top.f_lineno <= end else [])
            return follow

        kept = sys.gettrace()
        with pytest.MonkeyPatch.context() as here, contextlib.redirect_stdout(out):
            here.setitem(sys.modules, "lib", lib)
            here.setitem(sys.modules, "lib.chat", chat)
            here.setenv("LIB_KEY", "a key")
            try:
                sys.settrace(follow)
                exec(compile(code, "code", "exec"), {"__name__": "__main__"})  # noqa: S102
            except Exception:
                error = traceback.format_exc()
            finally:
                sys.settrace(kept)
        return {"ok": error is None, "error": error, "printed": out.getvalue(), "lines": sorted(lines), "code_lines": sorted(by_code), "model_calls": chat.Model.calls, "models": ["Model"]}


def whole(lines: list[str]) -> str:
    """The code of a cell, with the import that the page leaves out."""
    code = "\n".join(lines)
    read = re.sub(r"#.*", "", code)
    used = [name for name in LEFT_OUT if re.search(rf"\b{name}\b", read)]
    return code if "from lib.chat import" in read or not used else f"from lib.chat import {', '.join(used)}\n{code}"


@cache
def verdict(cell: str) -> str:
    said = labelled(cell)
    old = "```python\n" + "\n".join(said["Old answer"]) + "\n```" if "Old answer" in said else "Use lib.chat for this."
    try:
        prove(whole(said[""]), "\n".join(said.get("Setup", [])), "\n".join(said.get("Test", ["assert 'refunds' in reply"])), Small(), [("lib.chat", "OldModel")], old=old)
    except Rejected as why:
        return str(why)
    return ""


CODE = of("What it stops", "Refused, and why", "Let through", "Where, and its test")


@pytest.mark.parametrize(("stops", "wrong", "right", "where"), [row for row in CODE if not re.search("`(calls|wording)[.]", row.values[3])])
def test_code_comes_out_as_written(stops, wrong, right, where):
    code, reason = refused(wrong)
    assert reason in verdict(code), verdict(code)
    assert verdict(right) == ""


@pytest.mark.parametrize(("stops", "wrong", "right", "where"), [row for row in CODE if "`calls." in row.values[3]])
def test_a_call_comes_out_as_written(tmp_path, monkeypatch, stops, wrong, right, where):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    labs = [Here("1.0", BEFORE, "old", tmp_path / "lib"), Here("2.0", LIB, "new", tmp_path / "lib")]
    held = lambda code, was: compare(*(whole(labelled(code)[""]).replace("lib.chat", module) for module in (was, "lib.new")), *labs)  # noqa: E731
    try:
        code, reason = refused(wrong)
        assert any(reason in why for why in held(code, "lib.old").broke), held(code, "lib.old")
        found = held(right, "lib.old")
        assert not found.broke and not found.never and found.fit, found
    finally:
        for name in ("lib", "lib.old", "lib.new"):
            sys.modules.pop(name, None)


@pytest.mark.parametrize(("does", "before", "after", "where"), of("What it does", "Before", "After", "Where, and its test"))
def test_an_import_is_rewritten_as_written(does, before, after, where):
    code = lambda cell: "\n".join(labelled(cell)[""])  # noqa: E731
    assert apply(code(before), {("lib", "A"): Move(("lib", "A"), ("lib.core", "A"), RELEASE)}) == code(after)


@pytest.mark.parametrize(("stops", "wrong", "right", "where"), [row for row in CODE if "`wording." in row.values[3]])
def test_words_come_out_as_written(stops, wrong, right, where):
    text, reason = refused(wrong)
    assert any(reason in why for why in against_words(text)), against_words(text)
    assert against_words(right) == []


def against_words(text: str) -> list[str]:
    return objections(text, "", "from lib.chat import Model\nreply = Model().invoke('refunds')", {}, [], "from lib.chat import OldModel", Small(), Small(), "2025-01-01")


def test_an_answer_is_short_and_names_lines_that_exist():
    said = {"": ["Personal allows 40 pulls per hour."]}
    assert against("Personal allows 40 pulls per hour.", [0], said) == []
    assert any("no statement has the number" in why for why in against("Personal allows 40 pulls per hour.", [0, 1], said))
    assert any("longer than 110 words" in why for why in against("Personal allows 40 pulls per hour. " * 19, [0], said))


# Is every rule on the page?

REASONS = {
    "fact_gate": "_loose unsaid unproven for_another misjudged denies_alone promises_alone too_early", "facts": "objections unreadable _slips _left_standing _named_wrongly", "steered": "steered", "plan": "account", "language": "",
    "proof": "prove hides_errors _trick only_for_the_test setup_does_too_much hidden_lines never_reached _must_fail _tree", "claims": "comment_contradicts thrown_away out_of_range objection", "harm": "shows_a_secret new_harm destroys", "wording": "objections",
}  # fmt: skip
SAID_BEFORE = "holds for people who are not signed in. Say so"  # no sentence was found that gets as far as this: "say for whom it holds" always speaks first


def reasons() -> list[tuple[str, str]]:
    """Every text with which one of these functions refuses something, as a pattern. Pieces of less than a few words are put into a longer reason by whoever called."""
    out = []
    for module, names in REASONS.items():
        tree = ast.parse((ROOT / "src" / "putright" / f"{module}.py").read_text(encoding="utf-8"))
        for f in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names.split()):
            for n in ast.walk(f):
                adds = isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and getattr(n.value.func, "attr", "") == "append" and getattr(n.value.func.value, "id", "") in ("out", "wrong", "slips")
                many = isinstance(n, ast.AugAssign) and isinstance(n.value, ast.ListComp) and getattr(n.target, "id", "") in ("out", "wrong", "slips")
                said = n.value.args[0] if adds else n.value.elt if many else n.exc.args[0] if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) else n.value if isinstance(n, ast.Return) else None
                texts = [t for t in ast.walk(said) if isinstance(t, (ast.JoinedStr, ast.Constant))] if said else []
                fixed = lambda t: [x.value if isinstance(x, ast.Constant) else None for x in getattr(t, "values", [t])]  # noqa: E731
                best = max((fixed(t) for t in texts if any(isinstance(x, str) for x in fixed(t))), key=lambda parts: sum(len(x or "") for x in parts), default=[])
                if sum(len(x or "") for x in best) > 14:
                    out.append((f"{module}.{f.name}", "".join("[^|]*?" if x is None else re.escape(x) for x in best)))
    return out


def test_every_reason_of_the_two_gates_is_on_the_page():
    """A rule that is added has to be added there: with an example, or with its reason in the last table."""
    given = [why for _, names, (_, lines, wrong, *_) in ROWS if "The page says" in names for why in not_let_through(lines, wrong)]
    given += [verdict(refused(row.values[1])[0]) for row in CODE if not re.search("`(calls|wording)[.]", row.values[3])]
    given += [why for row in CODE if "`wording." in row.values[3] for why in against_words(refused(row.values[1])[0])]
    quoted = [cells[1].strip("*") for _, names, cells in ROWS if "The reason it gives" in names]
    found = reasons()
    assert len(found) > 90
    left = [(name, pattern) for name, pattern in found if not any(re.search(pattern, why) for why in given) and not any(re.escape(q) in pattern for q in (*quoted, SAID_BEFORE))]
    assert not left, "\n".join(map(str, left))


@pytest.mark.parametrize(("stops", "reason", "where"), of("What it stops", "The reason it gives", "Where, and its test"))
def test_a_quoted_reason_is_the_one_of_the_code(stops, reason, where):
    module = re.match(r"`(\w+)", where)[1]
    texts = [n.value for n in ast.walk(ast.parse((ROOT / "src" / "putright" / f"{module}.py").read_text(encoding="utf-8"))) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert any(reason.strip("*") in text for text in texts), reason
