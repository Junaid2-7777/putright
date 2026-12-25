"""scripts/recorded.py: who made a recording, and what of a computer must not stand in it."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import recorded  # noqa: E402

NOW = {"commit": "aaaaaaaaaaaa", "rules": "11111111", "program": "22222222", "writer": "one", "second": "two", "provider": "models.example", "judge": "groundedness"}


@pytest.mark.parametrize("text", [
    'File "C:\\Users\\jane\\work\\pace.py", line 3', '{"error": "C:\\\\Users\\\\jane\\\\pace.py"}', "D:/work/notes/a.py", "/home/jane/work/a.py", "it is in /Users/jane/work", "~\\AppData\\Local\\uv",
])  # fmt: skip
def test_a_folder_of_a_computer_is_found(text):
    assert recorded.places({"steps": [{"said": text}]})
    assert "jane" not in recorded.without_places(text) and "work" not in recorded.without_places(text)


@pytest.mark.parametrize("text", [
    "The numbers of the pages:\n[97] User type: Personal", '{"answer": "Two plans.\\nPlan A:\\n40 pulls\\nPlan B:\\n100 pulls"}', "https://docs.docker.com/home/pulls", "C: the drive", "200 pulls/6 hours", "at 9:00/10:00", "/usr/local/lib",
])  # fmt: skip
def test_and_nothing_else_is_taken_for_one(text):
    assert recorded.places([text]) == []


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A small copy of the program, which a test may change."""
    for name in ("src/putright/facts.py", "src/putright/story.py", "data/pages/x/1.md", "uv.lock", "README.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"a = 1\n")
    monkeypatch.setattr(recorded, "ROOT", tmp_path)
    recorded.program.cache_clear()
    yield tmp_path
    recorded.program.cache_clear()


@pytest.mark.parametrize("name, other", [
    ("src/putright/facts.py", True), ("data/pages/x/1.md", True), ("uv.lock", True), ("src/putright/story.py", False), ("README.md", False),
])  # fmt: skip
def test_code_that_was_not_committed_makes_another_program(tree, name, other):
    """What only shows a finished recording does not, or a mended page would cost a new one."""
    before = recorded.program("data/pages/x")
    (tree / name).write_bytes(b"a = 1\r\n")
    recorded.program.cache_clear()
    assert recorded.program("data/pages/x") == before, "the ends of the lines depend on the computer"
    (tree / name).write_bytes(b"a = 2\n")
    assert recorded.program("data/pages/x") == before, "what this program loaded goes on working"
    recorded.program.cache_clear()
    assert (recorded.program("data/pages/x") != before) == other
    assert recorded.program("data/pages/x", words="other questions") != recorded.program("data/pages/x")


def test_files_that_no_commit_has_are_named(tree):
    def git(*words):
        return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "core.autocrlf=false", *words], cwd=tree, check=True, capture_output=True)

    git("init")
    git("add", ".")
    git("commit", "-m", "x")
    assert recorded.not_committed("data/pages/x") == []
    for name in ("src/putright/facts.py", "src/putright/story.py", "src/putright/home.html", "data/pages/x/1.md", "README.md"):
        (tree / name).write_bytes(b"a = 3\n")
    assert sorted(recorded.not_committed("data/pages/x")) == ["data/pages/x/1.md", "src/putright/facts.py"], "the others change no recording"


def test_nothing_that_works_on_an_answer_reads_the_files_that_only_show():
    """Else a change there could change a recording, and nobody would be told."""
    reads = {}
    for file in (ROOT / "src" / "putright").glob("*.py"):
        for line in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(line, ast.ImportFrom) and line.level == 1:
                reads.setdefault(file.stem, set()).update([line.module] if line.module else [x.name for x in line.names])
    assert {name for name, those in reads.items() if those & recorded.ONLY_SHOW} - recorded.ONLY_SHOW == {"cli", "web", "routes_desk"}


@pytest.mark.parametrize("name, said", [("rules", "the gate or what a model is told"), ("program", "the code, the pages"), ("writer", "the model that writes"), ("second", "the second model"), ("judge", "the part that Future AGI has"), ("commit", "only the commit")])
def test_a_part_that_another_program_made_is_refused(name, said):
    recorded.refuse_another(NOW, NOW, "The round")
    with pytest.raises(SystemExit) as stopped:
        recorded.refuse_another(NOW | {name: "bbbbbbbb"}, NOW, "The round")
    assert said in str(stopped.value) and "--anew" in str(stopped.value)
    assert ("git switch --detach bbbbbbbb" if name == "commit" else "undo what was changed since") in str(stopped.value)


def test_the_commit_is_named_as_the_only_difference_only_if_it_is():
    with pytest.raises(SystemExit) as stopped:
        recorded.refuse_another(NOW | {"commit": "bbbb", "rules": "3"}, NOW, "The round")
    assert "only the commit" not in str(stopped.value) and "What is different: the gate or what a model is told." in str(stopped.value)
    with pytest.raises(SystemExit, match="commit unknown, and this is aaaaaaaaaaaa"):  # finished before this was written down
        recorded.refuse_another({}, NOW, "The round")


def test_who_makes_it_is_what_the_steps_carry(monkeypatch):
    monkeypatch.delenv("PUTRIGHT_CLOUD_CHECK", raising=False)
    made = recorded.maker("data/pages/docker-hub")
    assert made["rules"] == recorded.stamp()["putright.rules"] and made["program"] and made["judge"] == "", "the tests hold no keys of Future AGI"
    monkeypatch.setenv("FI_API_KEY", "a")
    monkeypatch.setenv("FI_SECRET_KEY", "b")
    assert recorded.maker()["judge"] == "groundedness"
    monkeypatch.setenv("PUTRIGHT_CLOUD_CHECK", "off")
    assert recorded.maker()["judge"] == ""
