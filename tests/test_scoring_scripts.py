"""The scripts that measure with Future AGI: no old result is wiped out, a missing key is named, and a word count never carries the name of an evaluation."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import result_file  # noqa: E402
import score_in_the_cloud as script  # noqa: E402
import score_with_future_agi as with_kit  # noqa: E402

from putright import evals  # noqa: E402

KEPT = Path(".cache/cloud-verdicts.jsonl")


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


@pytest.fixture
def in_cloud(monkeypatch, tmp_path):
    """The script with both keys set and a stand-in for the cloud, which knows the truth unless told otherwise."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script.cloud, "missing_keys", lambda: [])
    monkeypatch.setattr(script.cloud, "_rest", {"until": 0.0, "why": ""})
    monkeypatch.setattr(script.time, "sleep", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["script.py", "taken-back", "--out", str(tmp_path / "out.json")])
    truth = {c["given"]["output"]: c["true"] for c in script.of_answers().values()}
    asked = []

    def ask(name, limit, **given):
        asked.append((name, given))
        passed = truth.get(given["output"], False)
        return script.cloud.Verdict(float(passed), "Because.", "Passed" if passed else "Failed")

    monkeypatch.setattr(script.cloud, "ask", ask)
    return asked


def test_taken_back_answers_are_held_against_the_later_page(in_cloud, tmp_path, monkeypatch, capsys):
    script.main()
    kept = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["taken_back"]
    assert kept["answers"] == len(kept["each"]) == 16 and kept["still_on_the_page"] == kept["the_page_may_settle_it"] == [] and len(in_cloud) == 32
    name, given = next(x for x in in_cloud if "Cache API" in x[1]["input"])
    assert "The closest lines of the page" in given["context"] and "(Limits)" in given["context"] and "gone" not in given["context"]
    monkeypatch.setattr(sys, "argv", ["script.py", "taken-back", "--out", str(tmp_path / "again.json")])
    script.main()
    assert len(in_cloud) == 32, "what has been judged is not paid for twice"


def test_a_half_written_verdict_costs_only_itself(in_cloud, tmp_path):
    """The program was stopped while it wrote. The verdicts before that are paid for."""
    script.main()
    file = tmp_path / KEPT
    lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
    file.write_text("".join(lines[:-1]) + lines[-1][:30], encoding="utf-8")
    assert len(script.verdicts(script.measuring.parser("").parse_args([])).found) == 31


def test_a_rehearsal_leaves_nothing_that_a_real_run_would_take_for_a_verdict(in_cloud, tmp_path, monkeypatch):
    played = {"passed": True, "output": "Passed", "reason": "Played."}
    script.main()  # a real one first, so that the key of a verdict is known
    real = (tmp_path / KEPT).read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["script.py", "taken-back", "--stand-in"])
    monkeypatch.setattr(script.measuring, "ready", lambda _: monkeypatch.setattr(script.cloud, "ask", lambda *_, **__: script.cloud.Verdict(1.0, "Played.", "Passed")))
    script.main()
    assert (tmp_path / KEPT).read_text(encoding="utf-8") == real
    rehearsed = json.loads(next((tmp_path / ".cache" / "stand-in").glob("cloud-evals-*.json")).read_text(encoding="utf-8"))
    assert rehearsed["stand_in"] and rehearsed["model"] == "none"
    of = json.loads(real.splitlines()[0])["of"]
    (tmp_path / KEPT).write_text(json.dumps({"of": of, "got": played}) + "\n", encoding="utf-8")  # as an older rehearsal left it
    assert not script.verdicts(script.measuring.parser("").parse_args([])).found


def test_the_60_answers_are_counted_right(in_cloud, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["script.py", "answers", "--out", str(tmp_path / "out.json")])
    script.main()
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["totals"]["groundedness"] == {"false_answers": 36, "false_stopped": 36, "true_answers": 24, "true_passed": 24}


def test_at_the_limit_nothing_is_written_and_the_verdicts_stay(in_cloud, tmp_path, monkeypatch):
    good, calls = script.cloud.ask, []

    def ask(name, limit, **given):
        calls.append(name)
        if len(calls) > 5:
            raise script.cloud._pause(600, "the limit of the plan is reached")
        return good(name, limit, **given)

    monkeypatch.setattr(script.cloud, "ask", ask)
    with pytest.raises(SystemExit, match="gave no verdict: the limit of the plan is reached.*in 10 minutes"):
        script.main()
    assert not (tmp_path / "out.json").exists() and len((tmp_path / KEPT).read_text(encoding="utf-8").splitlines()) == 5


def test_a_missing_key_is_named_and_nothing_is_sent(monkeypatch):
    monkeypatch.setenv("FI_SECRET_KEY", "a-stand-in")
    monkeypatch.setattr(script.cloud, "ask", lambda *_, **__: pytest.fail("nothing may be sent"))
    monkeypatch.setattr(sys, "argv", ["script.py"])
    with pytest.raises(SystemExit, match="^FI_API_KEY missing"):
        script.main()
