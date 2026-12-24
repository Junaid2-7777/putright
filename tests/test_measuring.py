"""What the measuring scripts share: no key, no start. No result is written over an older one. A rehearsal is never taken for a measurement."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measuring  # noqa: E402


def given(*words):
    return measuring.parser("what it does").parse_args(words)


def test_without_a_key_it_says_so_in_one_sentence_and_ends(monkeypatch):
    monkeypatch.delenv("ADAPTION_API_KEY")
    with pytest.raises(SystemExit) as end:
        measuring.ready(given())
    assert "no key is set" in str(end.value) and "Nothing was asked" in str(end.value)


def test_a_result_is_never_written_over(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["x"])
    first = measuring.result_file(given(), "loops")
    measuring.save(first, {"run": 1})
    second = measuring.result_file(given(), "loops")
    assert first != second and first.parent == Path("evidence")
    with pytest.raises(FileExistsError):
        measuring.save(first, {"run": 2})
    with pytest.raises(SystemExit):
        measuring.result_file(given("--out", str(first)), "loops")
    assert json.loads(first.read_text(encoding="utf-8")) == {"run": 1}


def test_a_rehearsal_goes_to_the_cache_and_says_what_it_is(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x"])
    assert measuring.result_file(given("--stand-in"), "loops").parts[0] == ".cache"
    about = measuring.made_with(given("--stand-in"))
    assert about["stand_in"] and about["model"] == "none"


def test_a_result_names_the_commit_the_hour_and_what_was_changed_since():
    about = measuring.made_with(given())
    assert len(about["commit"]) == 12 and about["time"] and isinstance(about["changed_files"], list) and "stand_in" not in about


def test_the_minutes_follow_from_what_the_provider_lets_through():
    least, most = measuring.minutes(360)
    assert (least, most) == (20, 30)  # 18 a minute, because a fifth of 23 stays free for visitors, and 12


def test_every_run_is_reported_and_not_only_the_mean():
    assert measuring.spread([15, 14, 16]) == {"runs": [15, 14, 16], "least": 14, "most": 16, "mean": 15}
    assert measuring.in_words(measuring.spread([15, 14, 16])) == "15 (15, 14, 16)"


def test_how_far_several_runs_agree():
    found = measuring.the_same([{"a": "corrected", "b": "taken back"}, {"a": "corrected", "b": "corrected"}, {"a": "corrected", "b": "corrected"}])
    assert (found["same_in_every_run"], found["cases"], found["with_the_usual_end"]) == (1, 2, [1, 2, 2])
    assert found["differ"] == {"b": ["taken back", "corrected", "corrected"]}


def test_traces_of_a_measurement_reach_no_dashboard_and_the_keys_stay_set(monkeypatch, tmp_path):
    from putright import tracing

    held = []
    monkeypatch.setenv("FI_API_KEY", "one")
    monkeypatch.setenv("FI_SECRET_KEY", "two")
    monkeypatch.setattr(tracing, "start", lambda path: held.append((os.getenv("FI_API_KEY"), os.getenv("FI_SECRET_KEY"))))
    measuring.traces_here(tmp_path / "t.jsonl")
    assert held == [(None, None)] and os.environ["FI_API_KEY"] == "one"


def test_the_command_to_repeat_it_leaves_out_the_file(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x", "docker", "--repeat", "3", "--out", "a.json"])
    assert measuring.command("measure_baseline") == "uv run python scripts/measure_baseline.py docker --repeat 3"


def test_the_stand_in_runs_the_real_program_and_opens_no_connection():
    """In a program of its own, because it changes how this one reaches a model."""
    import subprocess

    program = """
import asyncio, sys
sys.path.insert(0, "scripts")
import stand_in
stand_in.play()
from putright.facts import Stated, state
from putright.libraries import LIBRARIES
said = asyncio.run(state("What is the pull rate limit for Docker Personal users?", LIBRARIES["docker-hub"].lab("2025.3.27")))
print(type(said.result).__name__, said.tokens > 0, said.why)
"""
    done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, cwd=ROOT, timeout=120, env=os.environ | {"PUTRIGHT_BASE_URL": "http://127.0.0.1:9/v1"})
    assert done.returncode == 0, done.stderr[-800:]
    assert done.stdout.split()[1] == "True"
