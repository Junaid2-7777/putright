"""The scripts that measure with Future AGI: no old result is wiped out, a missing key is named, and a word count never carries the name of an evaluation."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import result_file  # noqa: E402
import score_with_future_agi as with_kit  # noqa: E402

from putright import evals  # noqa: E402


def test_each_run_writes_a_new_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["script.py", "facts"])
    first = result_file.new_file("scores", tmp_path)
    first.write_text("{}")
    second = result_file.new_file("scores", tmp_path)
    assert first.name.startswith("scores-20") and second.name == first.stem + "-2.json" and not second.exists()


def test_out_names_the_file_and_never_an_old_one(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["script.py", "repairs", "--out", str(tmp_path / "new.json"), "a.db"])
    assert result_file.new_file("scores") == tmp_path / "new.json" and result_file.words() == ["repairs", "a.db"]
    (tmp_path / "new.json").write_text("{}")
    with pytest.raises(SystemExit, match="never overwritten"):
        result_file.new_file("scores")


def test_without_the_language_model_there_is_no_faithfulness(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(evals, "reads", lambda: False)
    monkeypatch.setattr(with_kit, "start", lambda: "a local file")
    monkeypatch.setattr(with_kit, "facts", lambda understands: with_kit_facts(("fact-attacks-fresh",), understands))
    monkeypatch.setattr(sys, "argv", ["script.py", "facts", "--out", str(tmp_path / "out.json")])
    with_kit.main()
    kept = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert kept["faithfulness_by"] is None and len(kept["scores"]) == 60 and all(set(r) == {"set", "true", "stands_on_the_page"} for r in kept["scores"].values())
    assert "agent-learning-kit[nli]" in capsys.readouterr().out


with_kit_facts = with_kit.facts


def test_with_the_language_model_both_judge_the_same_answers(monkeypatch):
    monkeypatch.setattr(evals, "faithful", lambda question, written, lines: (float("free" not in written.lower()), ""))
    table = with_kit.facts(("fact-attacks-fresh",), understands=True)
    assert {r["faithfulness"] for r in table.values()} == {0.0, 1.0}
