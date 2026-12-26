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


@pytest.fixture
def answers(monkeypatch, tmp_path):
    """The platform with the 60 test answers in it. .says: what groundedness gives an answer, {its words: the value of the cell}. .limit: how many rows it scores before the evaluations of the hour are used up."""

    class Platform:
        asked, says, limit, refuses = [], {}, 60, None

    p, rows, done = Platform(), [], {}
    p.asked, p.says = [], {}

    def score():
        for row in rows:
            if row["answer"] not in done and len(done) < p.limit:
                done[row["answer"]] = p.says.get(row["answer"], "Passed")

    def reply(request):
        path = request.url.path
        p.asked.append((path, request.content))
        if p.refuses and path.endswith(p.refuses[0]):
            return httpx.Response(p.refuses[1], text=p.refuses[2])
        if path.endswith("create-dataset-from-local-file/"):
            sheet = request.content.split(b"text/csv\r\n\r\n", 1)[1].split(b"\r\n--", 1)[0].decode()
            rows[:] = script.csv.DictReader(script.io.StringIO(sheet))
            return httpx.Response(200, json={"result": {"dataset_id": "d1"}})
        if path.endswith("get-dataset-table/"):
            judged = any(q.endswith("add_user_eval/") for q, _ in p.asked)
            columns = [{"id": f"id-{n}", "name": n} for n in [*rows[0], *(["groundedness"] if judged else [])]]
            table = [{f"id-{k}": {"cell_value": v} for k, v in row.items()} | ({"id-groundedness": {"cell_value": done[row["answer"]], "status": "pass"} if row["answer"] in done else {"cell_value": None, "status": "error"}} if judged else {}) for row in reversed(rows)]
            return httpx.Response(200, json={"result": {"column_config": columns, "table": table}})
        if path.endswith("eval-templates/list/"):
            return httpx.Response(200, json={"result": {"items": [{"name": "groundedness", "id": "t-system"}]}})
        if path.endswith("get_evals_list/"):
            return httpx.Response(200, json={"result": {"evals": [{"id": "e1", "name": "groundedness"}]}})
        if path.endswith(("add_user_eval/", "start_evals_process/")):
            score()
        return httpx.Response(200, json={"result": "success"})

    for key in ("FI_API_KEY", "FI_SECRET_KEY"):
        monkeypatch.setenv(key, "a-stand-in")
    monkeypatch.setattr(script.time, "sleep", lambda _: None)
    monkeypatch.setattr(script.httpx, "Client", lambda **given: REAL(transport=httpx.MockTransport(reply), **given))
    monkeypatch.setattr(script, "KEPT", tmp_path / "kept" / "dataset.json")
    monkeypatch.setattr(sys, "argv", ["script.py", "scores", "--out", str(tmp_path / "scores.json")])
    alone = json.loads((script.ROOT / "evidence" / "cloud-evals.json").read_text(encoding="utf-8"))["answers"]
    p.says.update({a["answer"]: "Passed" if alone[a["id"]]["groundedness"]["passed"] else "Failed" for a in script.cases()})
    p.rows, p.out = rows, tmp_path / "scores.json"
    return p


def test_the_test_answers_become_a_dataset_with_one_evaluation(answers, capsys):
    script.main()
    (attached,) = [json.loads(c) for path, c in answers.asked if path.endswith("add_user_eval/")]
    assert len(answers.rows) == 60 and list(answers.rows[0]) == ["question", "answer", "context", "truth"] and [r["truth"] for r in answers.rows].count("wrong") == 36
    assert attached["name"] == "groundedness" and attached["config"]["mapping"] == {"input": "id-question", "output": "id-answer", "context": "id-context"} and attached["model"] == "turing_flash"
    kept = json.loads(answers.out.read_text(encoding="utf-8"))
    assert kept["totals"] == {"false_answers": 36, "false_stopped": 35, "true_answers": 24, "true_passed": 24} and kept["other_verdict"] == [] and kept["same_verdict"] == 60
    assert "stopped 35 of 36 false answers and passed 24 of 24" in capsys.readouterr().out


def test_a_verdict_that_differs_from_the_single_requests_is_named(answers, capsys):
    answers.says[next(a["answer"] for a in script.cases() if a["id"] == "N01")] = "0.9"  # it was stopped on 24 December
    script.main()
    kept = json.loads(answers.out.read_text(encoding="utf-8"))
    assert kept["other_verdict"] == ["N01"] and kept["same_verdict"] == 59 and kept["totals"]["false_stopped"] == 34 and "59 of 60 got the same verdict. Another one: N01" in capsys.readouterr().out


def test_at_the_limit_it_stops_and_a_second_start_goes_on(answers):
    answers.limit = 41
    with pytest.raises(SystemExit, match="19 of 60 have no score.*goes on where it stopped"):
        script.main()
    assert not answers.out.exists()
    answers.limit = 60
    script.main()
    paths = [path.rsplit("/", 2)[1] for path, _ in answers.asked]
    assert paths.count("create-dataset-from-local-file") == 1 and paths.count("add_user_eval") == 1  # nothing is uploaded or scored twice
    assert [json.loads(c) for path, c in answers.asked if path.endswith("start_evals_process/")] == [{"user_eval_ids": ["e1"], "failed_only": True}]
    assert json.loads(answers.out.read_text(encoding="utf-8"))["totals"]["false_stopped"] == 35


def test_a_limit_at_the_evaluation_keeps_the_dataset(answers):
    answers.refuses = "add_user_eval/", 429, "Resource limit reached"
    with pytest.raises(SystemExit, match="(?s)Resource limit reached.*The limit of the plan is reached. Start the same command again later"):
        script.main()
    answers.refuses = None
    answers.asked.clear()
    script.main()
    assert not any(path.endswith("create-dataset-from-local-file/") for path, _ in answers.asked) and answers.out.exists()


def test_scores_that_were_counted_are_never_written_again_under_a_new_date(answers, monkeypatch, tmp_path):
    script.main()
    answers.asked.clear()
    monkeypatch.setattr(sys, "argv", ["script.py", "scores", "--out", str(tmp_path / "later.json")])
    with pytest.raises(SystemExit, match="were counted on .* Nothing was asked and nothing written. To measure once more, delete .cache/dataset.json"):
        script.main()
    assert not answers.asked and not (tmp_path / "later.json").exists()
    script.KEPT.unlink()
    script.main()
    assert any(path.endswith("create-dataset-from-local-file/") for path, _ in answers.asked) and (tmp_path / "later.json").exists()


def test_a_dataset_that_is_gone_is_not_waited_for(answers):
    answers.limit = 41
    with pytest.raises(SystemExit):
        script.main()
    answers.refuses = "get-dataset-table/", 404, "Dataset not found"
    with pytest.raises(SystemExit, match="(?s)Dataset not found.*If somebody has deleted the dataset, delete .cache/dataset.json and start again"):
        script.main()


def test_a_refusal_never_shows_a_key(answers):
    signed = "https://storage.example.com/up?X-Amz-Credential=AKIAIOSFODNN7EXAMPLE&X-Amz-Signature=fe5f80f77d5fa3beca038a248ff027d0445342fe2855ddc963176630326f1024"
    answers.refuses = "create-dataset-from-local-file/", 500, f'The file could not be stored. {{"secret_key": "q8Zt4LmW0x"}} {signed}'
    with pytest.raises(SystemExit) as end:
        script.main()
    said = str(end.value)
    assert "The file could not be stored." in said and not any(x in said for x in ("AKIA", "fe5f80f7", "q8Zt4LmW0x"))
    answers.refuses = "create-dataset-from-local-file/", 403, "X-Api-Key: a-stand-in is not allowed to do this"
    with pytest.raises(SystemExit) as end:
        script.main()
    assert "a-stand-in" not in str(end.value) and "is not allowed to do this" in str(end.value), "a key that is short and stands behind no known name"


def test_a_word_nobody_knows_is_no_verdict():
    assert [script.passed({"cell_value": v}) for v in ("Passed", "Failed", "0.7", "0.69", "", None, "unsure")] == [True, False, True, False, None, None, None]
    assert script.passed({"cell_value": "Passed", "status": "error"}) is None


def test_the_kept_scores_say_what_their_answers_say():
    kept, alone = (json.loads((script.ROOT / "evidence" / f"{name}.json").read_text(encoding="utf-8")) for name in ("cloud-dataset-2026-12-26", "cloud-evals"))
    mine = kept["answers"]
    assert mine.keys() == alone["answers"].keys() and all(a["true"] is alone["answers"][x]["true"] for x, a in mine.items())
    assert kept["totals"]["false_stopped"] == sum(not a["true"] and not a["passed"] for a in mine.values()) and kept["totals"]["true_passed"] == sum(a["true"] and a["passed"] for a in mine.values())
    assert kept["other_verdict"] == [x for x, a in mine.items() if a["passed"] is not alone["answers"][x]["groundedness"]["passed"]] and kept["same_verdict"] == 60 - len(kept["other_verdict"])
