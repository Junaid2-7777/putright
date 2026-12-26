"""What the measuring scripts share: no key, no start. No result is written over an older one. A rehearsal is never taken for a measurement."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measuring  # noqa: E402

from putright.pace import Pacer  # noqa: E402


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


def test_a_program_that_a_test_starts_finds_no_real_key():
    """A script of ours reads .env. Without the empty setting it took the real key from there, and sent made-up answers to Future AGI."""
    said = subprocess.run([sys.executable, "-c", "import os; print([os.environ.get(name) for name in ('FI_API_KEY', 'FI_SECRET_KEY', 'ADAPTION_API_KEY')])"], capture_output=True, text=True)
    assert said.stdout.strip() == "['', '', 'no-key-in-tests']"


def test_the_minutes_follow_from_what_the_provider_lets_through(monkeypatch):
    monkeypatch.setattr(measuring, "PACER", Pacer())
    least, most = measuring.minutes(360)
    assert (least, most) == (20, 30)  # 18 a minute, because a fifth of 23 stays free for visitors, and 12


def test_every_run_is_reported_and_not_only_the_mean():
    assert measuring.spread([15, 14, 16]) == {"runs": [15, 14, 16], "least": 14, "most": 16, "mean": 15}
    assert measuring.in_words(measuring.spread([15, 14, 16])) == "15 (15, 14, 16)"


def test_how_far_several_runs_agree():
    found = measuring.the_same([{"a": "corrected", "b": "taken back"}, {"a": "corrected", "b": "corrected"}, {"a": "corrected", "b": "corrected"}])
    assert (found["same_in_every_run"], found["cases"], found["with_the_usual_end"]) == (1, 2, [1, 2, 2])
    assert found["differ"] == {"b": ["taken back", "corrected", "corrected"]}


@pytest.fixture
def no_pauses(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(measuring, "PAUSES", (0, 0, 0))


def test_a_case_without_a_reply_is_asked_again_and_never_kept(no_pauses):
    asked = []

    def job(name, silent):
        async def ask():
            asked.append(name)
            return {"no_reply": True, "why": "down"} if asked.count(name) <= silent else {"said": name}

        return ask

    kept = measuring.Kept("t")
    found = asyncio.run(measuring.replies({"a": job("a", 0), "b": job("b", 2), "c": job("c", 99)}, kept, 2))
    assert found == {"a": {"said": "a"}, "b": {"said": "b"}, "c": {"no_reply": True, "why": "down"}}
    assert asked.count("a") == 1 and asked.count("b") == 3 and set(measuring.Kept("t").found) == {"a", "b"}


def test_a_provider_that_is_down_is_not_asked_for_every_case(no_pauses):
    """Each of them takes eight requests, so a set of 300 cases would knock for two hours."""
    asked = []

    async def ask(n):
        asked.append(n)
        return {"no_reply": True}

    found = asyncio.run(measuring.replies({str(n): lambda n=n: ask(n) for n in range(100)}, measuring.Kept("t"), 1))
    assert len(found) == 100 and all(r["no_reply"] for r in found.values())
    assert len(asked) == 4 * measuring.IN_A_ROW == len(set(asked))  # and each round begins with those that were not asked yet


def test_a_result_that_grows_is_replaced_as_a_whole(tmp_path):
    file = tmp_path / "evidence" / "x.json"
    measuring.save(file, {"sets": 1})
    measuring.save(file, {"sets": 2}, grown=True)
    assert json.loads(file.read_text(encoding="utf-8")) == {"sets": 2} and [f.name for f in file.parent.iterdir()] == ["x.json"]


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


def test_a_rehearsal_cannot_reach_the_cloud_although_the_keys_are_set(tmp_path):
    """evals.py takes ask() by name, so it kept the real one. The address here counts who comes."""
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    came = []

    class Door(BaseHTTPRequestHandler):
        def do_POST(self):
            came.append(self.path)
            self.send_response(503)
            self.end_headers()

        def log_message(self, *_):
            pass

    door = HTTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    program = """
import os, sys
sys.path.insert(0, "scripts")
import stand_in
stand_in.play()
from putright import evals
found = evals.objection("How many?", "Ten.", "The page says ten.", lambda *said: print(said[1]))
print(sorted(k for k in os.environ if k.startswith("FI_") and k.endswith("KEY")), evals.grounded("How many?", "Eleven.", "x").why)
"""
    try:
        keys = {"FI_API_KEY": "one", "FI_SECRET_KEY": "two", "FI_BASE_URL": f"http://127.0.0.1:{door.server_port}", "PYTHONIOENCODING": "utf-8"}
        done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, cwd=ROOT, timeout=120, env=os.environ | keys)
    finally:
        door.shutdown()
    assert done.returncode == 0, done.stderr[-800:]
    assert not came and done.stdout.splitlines()[-1] == "[] Played." and "Future AGI" in done.stdout
