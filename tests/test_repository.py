"""What a reader meets who opens the repository itself: hints that can be typed as they stand, and no file that nobody needs."""
import ast
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]
CODE = [f for folder in ("src", "scripts", "examples") for f in sorted((ROOT / folder).rglob("*.py"))]
A_COMMAND = re.compile(r"(?<![\w`/.-])putright (?:serve|new|demo|forget|replay|runs)\b(?! \|)")  # one in backticks speaks of a command, and is none to type


def said(file: Path) -> list[str]:
    """Every text in a file of Python, also those in f-strings."""
    return [n.value for n in ast.walk(ast.parse(file.read_text(encoding="utf-8"))) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def test_every_hint_names_a_command_that_can_be_typed():
    """`putright new` and `python scripts/x.py` fail in a fresh clone: the program is only installed in the folder that uv made."""
    hints = [(f.name, text) for f in CODE for text in said(f)] + [("start.sh", (ROOT / "deploy" / "start.sh").read_text(encoding="utf-8"))]
    assert not [(name, m[0]) for name, text in hints for m in A_COMMAND.finditer(text) if not re.search(r"uv run (?:--[\w-]+ )*$", text[: m.start()])]
    assert not [(name, m[0]) for name, text in hints for m in re.finditer(r"(?m)^ *python scripts/\S+", text)]


def tracked() -> list[Path]:
    try:
        named = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):  # a copy without its history
        return [f for folder in ("data", "docs") for f in (ROOT / folder).iterdir() if f.is_file()]
    return [ROOT / name for name in named if (ROOT / name).is_file()]


def test_no_history_and_no_picture_lies_here_unused():
    """Four histories of other libraries and nine pictures stood here, and no result, page or text used them."""
    code = "\n".join(f.read_text(encoding="utf-8") for f in [*CODE, *(ROOT / "tests").glob("*.py")] if f.name != Path(__file__).name)
    texts = "\n".join(f.read_text(encoding="utf-8") for f in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")] if f.name != "judge-review.md")
    files = tracked()
    histories = [f for f in files if f.parent == ROOT / "data" and f.suffix in (".json", ".jsonl", ".db")]
    pictures = [f for f in files if f.parent == ROOT / "docs" and f.suffix in (".png", ".jpg", ".gif", ".svg")]
    assert histories and pictures
    assert not [f.name for f in histories if not re.search(rf"(?<![\w-]){re.escape(f.stem)}(?![\w-])", code)]
    assert not [f.name for f in pictures if f.name not in texts]


def test_the_version_is_the_same_everywhere_and_the_list_of_changes_begins_with_it():
    """The installed version stands on every trace, so two numbers in the repository would point at two programs."""
    ours = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    locked = next(p["version"] for p in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"] if p["name"] == "putright")
    newest = re.search(r"(?m)^## (\d+\.\d+\.\d+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))[1]
    assert ours == locked == newest
