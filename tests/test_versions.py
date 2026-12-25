"""Which version made a trace, and whether the versions get better."""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from putright import version

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import versions  # noqa: E402

TRACED = '''
import json, sys
from pathlib import Path
from putright.tracing import span, start
start(Path(sys.argv[1]))
from opentelemetry import trace
with span("answer one question", "AGENT", "How many?"):
    with trace.get_tracer("a library of another maker").start_as_current_span("chat"):
        pass
'''


def test_every_span_says_which_version_made_it(tmp_path, monkeypatch):
    """Also the spans that other packages make, such as the calls of the model. The dashboard compares versions by these."""
    for key in ("FI_API_KEY", "FI_SECRET_KEY", "TRAJECTDB_URL"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("PUTRIGHT_COMMIT", "abc1234")
    subprocess.run([sys.executable, "-c", TRACED, str(tmp_path / "traces.jsonl")], check=True, cwd=ROOT, timeout=120)
    spans = [json.loads(line)["attributes"] for line in (tmp_path / "traces.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(spans) == 2 and all((s["putright.version"], s["putright.rules"], s["putright.commit"]) == (spans[0]["putright.version"], version.rules(), "abc1234") for s in spans)


def test_the_rules_have_the_same_name_on_every_computer(tmp_path):
    for name in version.RULES:
        (tmp_path / f"{name}.py").write_bytes((version.HERE / f"{name}.py").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert version.rules(tmp_path) == version.rules(), "Windows ends a line with two characters"
    (tmp_path / "fact_gate.py").write_text("LIMIT = 1\n")
    assert version.rules(tmp_path) != version.rules()


def test_no_rule_is_forgotten():
    """What a rule file takes from another file of this package is a rule as well, unless that file only carries, stores or runs things."""
    only_carry = {"imports", "lab", "outbox", "rehearse", "runs", "settings", "tracing", "wheels"}
    taken = set()
    for name in version.RULES:
        for node in ast.walk(ast.parse((version.HERE / f"{name}.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.level == 1 or (node.module or "").partition(".")[0] == "putright"):
                inside = (node.module or "").removeprefix("putright").strip(".")
                taken |= {inside} if inside else {a.name for a in node.names}
    taken = {name for name in taken if (version.HERE / f"{name}.py").exists()}
    assert taken - set(version.RULES) <= only_carry and only_carry <= taken, taken - set(version.RULES)


def test_the_commit_is_read_without_git(tmp_path, monkeypatch):
    monkeypatch.delenv("PUTRIGHT_COMMIT", raising=False)
    assert version.commit(tmp_path) == "", "an installed package has no clone around it"
    main, other = tmp_path / "main", tmp_path / "other"
    (main / ".git" / "refs" / "heads").mkdir(parents=True)
    (main / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (main / ".git" / "refs" / "heads" / "main").write_text("a" * 40 + "\n")
    assert version.commit(main) == "a" * 12
    (main / ".git" / "refs" / "heads" / "main").unlink()
    (main / ".git" / "packed-refs").write_text(f"# pack-refs\n{'b' * 40} refs/heads/main\n{'c' * 40} refs/heads/next\n")
    assert version.commit(main) == "b" * 12
    second = main / ".git" / "worktrees" / "other"
    second.mkdir(parents=True)
    other.mkdir()
    (other / ".git").write_text(f"gitdir: {second}\n")
    (second / "HEAD").write_text("ref: refs/heads/next\n")
    (second / "commondir").write_text("../..\n")
    assert version.commit(other) == "c" * 12


def test_the_table_measures_the_files_as_they_are():
    """The last row of evidence/versions.json is today's gate. After a change of a gate or a prompt: uv run python scripts/versions.py"""
    kept = json.loads(versions.OUT.read_text(encoding="utf-8"))
    last = kept["versions"][-1]
    if last["rules"] != version.rules():
        pytest.skip("The rules have changed since the table was made. Run scripts/versions.py again.")
    assert versions.measure(ROOT) == last["sets"]


def test_the_table_shows_published_versions_only():
    kept = json.loads(versions.OUT.read_text(encoding="utf-8"))
    assert kept["sets"].keys() == versions.SETS.keys() == kept["versions"][0]["sets"].keys() and len(kept["versions"]) > 5
    assert all(row["commit"] is None or re.fullmatch("[0-9a-f]{7,12}", row["commit"]) for row in kept["versions"])


def test_an_older_version_runs_by_its_own_code(tmp_path):
    try:
        folder = versions.unpacked("c12b438", tmp_path)
    except subprocess.CalledProcessError:
        pytest.skip("this clone holds no history")
    kept = {row["commit"]: row for row in json.loads(versions.OUT.read_text(encoding="utf-8"))["versions"]}
    assert version.rules(folder / "src" / "putright") == kept["c12b438"]["rules"] and versions.measure(folder) == kept["c12b438"]["sets"]
