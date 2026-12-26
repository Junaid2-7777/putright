"""Every script that asks a model: it can be loaded without starting, says in one sentence that a key is missing, takes --repeat, and never writes over a result."""
import ast
import asyncio
import importlib
import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

ASKS = {  # {script: words it is started with}
    "loops": ["1"], "measure_past": ["docker-hub"], "measure_pages": ["docker-hub"], "measure": ["ragas", "0.2.0", "all", "putright"], "attack_chain": ["data/fact-attacks-fresh.json"],
    "check_examiner": ["verdicts.json", "a-model"], "measure_reader": [], "measure_baseline": [], "measure_attacks": ["fresh"], "measure_lessons": [], "measure_recording": [],
    "measure_real_bot": ["railway"],
}  # fmt: skip


@pytest.mark.parametrize("name", list(ASKS))
def test_without_a_key_there_is_one_clear_sentence_and_nothing_is_written(name, monkeypatch):
    monkeypatch.chdir(ROOT)
    before = sorted((ROOT / "evidence").iterdir())
    script = importlib.import_module(name)
    monkeypatch.delenv("ADAPTION_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", [f"{name}.py", *ASKS[name]])
    with pytest.raises(SystemExit, match="no key is set"):
        asyncio.run(script.main()) if inspect.iscoroutinefunction(script.main) else script.main()
    assert sorted((ROOT / "evidence").iterdir()) == before


@pytest.mark.parametrize("name", [*ASKS, "measure_real", "score_in_the_cloud"])
def test_it_takes_repeat(name, monkeypatch, capsys):
    script = importlib.import_module(name)
    monkeypatch.setattr(sys, "argv", [f"{name}.py", "--help"])
    with pytest.raises(SystemExit) as end:
        asyncio.run(script.main()) if inspect.iscoroutinefunction(script.main) else script.main()
    assert end.value.code == 0 and "--repeat" in capsys.readouterr().out


def test_no_script_that_asks_a_model_starts_when_it_is_loaded():
    """Except the recorder, which belongs to somebody else."""
    for file in (ROOT / "scripts").glob("*.py"):
        text = file.read_text(encoding="utf-8")
        if file.stem != "make_demo" and any(word in text for word in ("mend(", "first_reading(", "set_exam(", "mark(", "cloud.ask(")):
            started = [ast.unparse(line) for line in ast.parse(text).body if isinstance(line, ast.Expr) and isinstance(line.value, ast.Call)]
            assert not [line for line in started if "run(" in line or "main(" in line], file.name


def test_a_result_on_old_answers_says_which_of_them_were_changed_after_the_first_run(tmp_path, monkeypatch):
    """Seven answers about Docker were. The words come from the file with the expected outcomes, so each service tells its own story."""
    script = importlib.import_module("measure_past")

    async def one_run(*_):
        return {"seconds": {}, "as_expected": {"first_reading": 24, "after_the_change": 24, "of": 24}, "answers": {}}

    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(script, "one_run", one_run)
    monkeypatch.setenv("ADAPTION_API_KEY", "nothing is asked")
    monkeypatch.setattr(sys, "argv", ["measure_past.py", "docker-hub", "--out", str(tmp_path / "out.json")])
    asyncio.run(script.main())
    kept = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert "Changed on 24 December 2026, after the program had read them: six answers" in kept["about_the_answers"] and "first run" not in kept["note"]
    known = json.loads((ROOT / "evidence" / "past-docker-hub.json").read_text(encoding="utf-8"))
    assert "Seven of the 24 answers were changed on 24 December 2026, after this run" in known["note"]


def test_a_repeated_code_run_goes_into_files_of_its_own():
    measure = importlib.import_module("measure")
    assert measure.tags("first", 3) == ["first", "first-2", "first-3"] and measure.tags("", 2) == ["", "2"]


@pytest.fixture
def public_set(tmp_path, monkeypatch):
    """A set of two public answers, made up here, with the page of Docker behind them."""
    import shutil

    script, here = importlib.import_module("measure_real"), tmp_path / "real-answers-9"
    shutil.copytree(ROOT / "data/pages/docker-hub", here / "pages" / "docker-hub")
    (here / "answers.csv").write_text("url,person,date,question,answer,kind\nu1,p1,2025-01-25,How many?,40 pulls per hour.,staff\nu2,p2,2025-01-26,How much?,Nine dollars.,user\n", encoding="utf-8")
    (here / "expected.csv").write_text('url,verdict,today,sure\nu1,"was true, no longer",contradicts,yes\nu2,not on the page then,silent,yes\n', encoding="utf-8")
    monkeypatch.setattr(script, "HERE", here)
    monkeypatch.chdir(tmp_path)

    async def reading(store, lab, releases, last, *_):
        for a in store.rows("select * from answers"):
            store.write("insert into results(answer,release,verdict,detail,at) values(?,?,?,?,?)", a["id"], last, "unknown", '{"lines": []}', "2026-12-25")
            store.write("update answers set status='unknown', check_data=? where id=?", json.dumps({"own_day": "unknown"}), a["id"])
        return {}, []

    monkeypatch.setattr(script, "first_reading", reading)
    return script


def test_real_answers_are_read_once_and_each_result_is_a_new_file(public_set, tmp_path, monkeypatch):
    def start(*words):
        monkeypatch.setattr(sys, "argv", ["measure_real.py", *words])
        asyncio.run(public_set.main())

    start("read", "--repeat", "2")
    kept = json.loads(next((tmp_path / "evidence").glob("real-answers-20*.json")).read_text(encoding="utf-8"))
    assert kept["commit"] and kept["read"]["counts"]["result: open"] == 2 and len(kept["runs_after_the_first"]) == 1 and kept["spread"]["result: open"]["runs"] == [2, 2]
    assert not any(word in json.dumps(kept) for word in ("p1", "u1", "Nine dollars"))  # no person, link or text of a public answer
    with pytest.raises(SystemExit, match="A first run happens once"):
        start("read")
    start("score")
    assert len(list((tmp_path / "evidence").glob("real-answers-20*.json"))) == 2
    with pytest.raises(SystemExit, match="Not read yet"):
        start("repair", "--repeat", "3")


def test_the_cloud_is_asked_anew_in_each_run(monkeypatch, tmp_path):
    script, asked = importlib.import_module("score_in_the_cloud"), []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script.cloud, "missing_keys", lambda: [])
    monkeypatch.setattr(script.cloud, "ask", lambda name, limit, **given: asked.append(name) or script.cloud.Verdict(1.0, "Because.", "Passed"))
    monkeypatch.setattr(sys, "argv", ["score_in_the_cloud.py", "taken-back", "--repeat", "2", "--out", str(tmp_path / "out.json")])
    script.main()
    kept = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert len(asked) == 2 * 32 and len(kept["taken_back"]["still_on_the_page_in_each_run"]) == 2 and kept["commit"]
