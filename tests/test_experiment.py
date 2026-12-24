"""Two versions of the second model's instructions in a dataset of Future AGI. The model and the platform are both stand-ins here."""
import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import future_agi_experiment as script  # noqa: E402

from putright import facts  # noqa: E402

REAL = httpx.Client


def test_the_older_instructions_are_read_from_that_version():
    try:
        told = script.instructions("c12b438")
    except Exception:
        pytest.skip("this clone holds no history")
    assert told.startswith("You check an answer that a support bot is about to send.") and told != facts.MARKING


def test_each_version_is_asked_with_its_own_words(monkeypatch, tmp_path):
    heard = []

    async def mark(question, answer, pages, because):
        heard.append(facts.MARKING)
        sure = facts.MARKING != "the old words" and "Workers Free" in answer
        return facts.Marks(supported=not sure, answers_it=True)

    today = facts.MARKING
    monkeypatch.setattr(facts, "mark", mark)
    monkeypatch.setattr(script.settings, "model", lambda name: None)
    monkeypatch.setattr(script, "instructions", lambda commit: "the old words")
    monkeypatch.setattr(sys, "argv", ["script.py", "ask", "--out", str(tmp_path / "said.json")])
    script.main()
    kept = json.loads((tmp_path / "said.json").read_text(encoding="utf-8"))
    assert heard == ["the old words"] * 60 + [today] * 60 and facts.MARKING == today
    assert kept["counts"]["before"]["true_passed"] == 24 and kept["counts"]["before"]["false_stopped"] == 0 < kept["counts"]["now"]["false_stopped"]
    assert (tmp_path / "said.csv").read_text(encoding="utf-8").startswith("id,question,answer,context,truth,before,now")


def test_each_run_is_counted_and_the_table_holds_the_first(monkeypatch, tmp_path):
    asked = []

    async def mark(question, answer, pages, because):
        asked.append(answer)
        return facts.Marks(supported=len(asked) > 120, answers_it=True)  # the first run finds every answer wrong, the second every answer right

    monkeypatch.setattr(facts, "mark", mark)
    monkeypatch.setattr(script.settings, "model", lambda name: None)
    monkeypatch.setattr(script, "instructions", lambda commit: "the old words")
    monkeypatch.setattr(sys, "argv", ["script.py", "ask", "--repeat", "2", "--out", str(tmp_path / "said.json")])
    script.main()
    kept = json.loads((tmp_path / "said.json").read_text(encoding="utf-8"))
    assert len(asked) == 240 and [run["false_stopped"] for run in kept["counts_of_each_run"]["now"]] == [36, 0] and kept["counts"]["now"]["false_stopped"] == 36
    assert {row["now"] for row in kept["rows"]} == {"wrong"}


def test_no_reply_at_all_is_no_result(monkeypatch, tmp_path):
    monkeypatch.setattr(facts, "mark", lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(script.settings, "model", lambda name: None)
    monkeypatch.setattr(script, "instructions", lambda commit: "the old words")
    monkeypatch.setattr(sys, "argv", ["script.py", "ask", "--out", str(tmp_path / "said.json")])
    with pytest.raises(SystemExit, match="no reply at all"):
        script.main()
    assert not list(tmp_path.iterdir())


@pytest.fixture
def result(tmp_path):
    rows = [{"id": "N01", "question": "q", "answer": "a", "context": "c", "truth": "wrong", "before": "right", "now": "wrong"}]
    (tmp_path / "said.json").write_text(json.dumps({"date": "2026-12-24", "before": "f7d5972", "rows": rows}))
    (tmp_path / "said.csv").write_text("id,question,answer,context,truth,before,now\nN01,q,a,c,wrong,right,wrong\n")
    return tmp_path / "said.json"


@pytest.fixture
def platform(monkeypatch):
    """As its documentation describes it: the upload and the evaluations finish after the reply, and an evaluation takes the ids of columns, not their names."""
    asked, looks = [], []

    def reply(request):
        path = request.url.path
        assert request.headers["x-api-key"] == "a-stand-in" and request.headers["x-secret-key"] == "another-one"
        asked.append((path, request.content))
        if path.endswith("create-dataset-from-local-file/"):
            return httpx.Response(200, json={"status": True, "result": {"dataset_id": "d1"}})
        if path.endswith("get-dataset-table/"):
            looks.append(1)
            names = [] if len(looks) == 1 else ["question", "answer", "context", "truth", "before", "now"]
            names += [json.loads(c)["name"] for p, c in asked if p.endswith("add_user_eval/")]
            return httpx.Response(200, json={"result": {"column_config": [{"id": f"id-{n}", "name": n} for n in names], "table": [{"row_id": "r1"} | {f"id-{n}": {"cell_value": "x"} for n in names}]}})
        if path.endswith("eval-templates/list/"):
            name = json.loads(request.content)["search"]
            return httpx.Response(200, json={"result": {"items": [{"name": name, "id": "t-system"}] if name == "groundedness" else []}})
        if path.endswith("eval-stats/"):
            return httpx.Response(200, json={"result": [{"name": "second-model-now", "total_pass_rate": 100.0}]})
        return httpx.Response(200, json={"result": {"id": "t-ours"} if path.endswith("create-v2/") else "done"})

    monkeypatch.setenv("FI_API_KEY", "a-stand-in")
    monkeypatch.setenv("FI_SECRET_KEY", "another-one")
    monkeypatch.setattr(script.time, "sleep", lambda _: None)
    monkeypatch.setattr(script.httpx, "Client", lambda **given: REAL(transport=httpx.MockTransport(reply), **given))
    return asked


def test_the_table_becomes_a_dataset_with_three_evaluations(platform, result, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["script.py", "send", str(result)])
    script.main()
    attached = {(e := json.loads(c))["name"]: e for p, c in platform if p == "/model-hub/develops/d1/add_user_eval/"}
    assert attached["second-model-before"]["config"]["mapping"] == {"output": "id-before", "expected": "id-truth"} and attached["second-model-now"]["template_id"] == "t-ours"
    assert attached["groundedness"]["config"]["mapping"] == {"input": "id-question", "output": "id-answer", "context": "id-context"} and attached["groundedness"]["template_id"] == "t-system"
    assert b"N01,q,a,c,wrong,right,wrong" in platform[0][1] and "second-model-now: 100.0" in capsys.readouterr().out


def test_a_refusal_shows_its_reason_and_the_way_by_hand(monkeypatch, result):
    for key in ("FI_API_KEY", "FI_SECRET_KEY"):
        monkeypatch.setenv(key, "a-stand-in")
    monkeypatch.setattr(script.httpx, "Client", lambda **given: REAL(transport=httpx.MockTransport(lambda _: httpx.Response(400, text="model_type is unknown")), **given))
    with pytest.raises(SystemExit, match="(?s)model_type is unknown.*by hand"):
        script.send(result)


def test_the_evaluation_in_the_cloud_stands_alone():
    alone: dict = {}
    exec(script.CODE, alone)
    judge = alone["evaluate"]
    assert judge(output="wrong", expected="wrong")["score"] == 1 and judge(output="right", expected="wrong")["score"] == 0 and judge(output="no reply", expected="right")["score"] == 0
