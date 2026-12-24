"""Future AGI's cloud, played by a small server on this computer. Its verdict may stop an answer, and nothing it does or fails to do lets one pass."""
import asyncio
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from test_facts import FREE, Marks, pages, script  # noqa: F401  (the page and the stand-in for the page agent)

from putright import cloud, evals, facts
from putright.facts import state

GIVEN = {"input": "How many pulls are free?", "output": FREE["answer"], "context": "Plan: Free. Pulls per hour: 40."}


def says(output, reason="Line 1 says so.", status=200, headers=(), **more):
    """A reply in the form their documentation shows."""
    return status, dict(headers), {"result": [{"evaluations": [{"name": "groundedness", "output": output, "reason": reason, "eval_id": "e1", "output_type": "Pass/Fail"} | more]}]}


@pytest.fixture
def theirs(monkeypatch):
    """The server. `replies` are given in order, and the last one repeats."""
    asked, replies = [], [says("Passed")]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # the kit reads here which fields an evaluation takes
            self.send({"result": [{"name": name, "config": {"required_keys": list(takes)}} for name, takes in cloud.TAKES.items()]})

        def do_POST(self):
            asked.append(SimpleNamespace(path=self.path, headers=dict(self.headers), body=json.loads(self.rfile.read(int(self.headers["content-length"])))))
            status, headers, body = replies.pop(0) if len(replies) > 1 else replies[0]
            if status == "slow":
                time.sleep(1)
                status = 200
            self.send(body, status, headers)

        def send(self, body, status=200, headers=()):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for name, value in dict(headers).items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("FI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("FI_API_KEY", "a-stand-in")
    monkeypatch.setenv("FI_SECRET_KEY", "another-one")
    monkeypatch.delenv("PUTRIGHT_CLOUD_CHECK", raising=False)
    monkeypatch.setattr(cloud, "_rest", {"until": 0.0, "why": ""})
    monkeypatch.setattr(evals, "_told", {})
    yield SimpleNamespace(asked=asked, replies=replies)
    server.shutdown()


def test_it_is_asked_the_way_its_documentation_says(theirs):
    verdict = cloud.ask("groundedness", **GIVEN)
    [sent] = theirs.asked
    assert (sent.path, sent.body) == ("/sdk/api/v1/new-eval/", {"eval_name": "groundedness", "model": "turing_flash", "inputs": GIVEN})
    assert sent.headers["X-Api-Key"] == "a-stand-in" and sent.headers["X-Secret-Key"] == "another-one"
    assert verdict.passed and verdict.why == "Line 1 says so." and verdict.id == "e1"
    cloud.ask("context_adherence", **GIVEN)
    assert set(theirs.asked[1].body["inputs"]) == {"output", "context"}, "it refuses a field too many"


def test_its_own_kit_sends_the_same(theirs):
    """So that we notice when the kit's next version speaks to another address or names a field differently."""
    Evaluator = pytest.importorskip("fi.evals").Evaluator
    for name in evals.GUARDS:
        cloud.ask(name, **GIVEN)
        Evaluator().evaluate(eval_templates=name, inputs=dict(GIVEN), model_name=cloud.MODEL)
        ours, kits = theirs.asked[-2:]
        assert ours.path == kits.path and ours.body == {k: v for k, v in kits.body.items() if v not in (None, False)}, name
        assert all(ours.headers[h] == kits.headers[h] for h in ("X-Api-Key", "X-Secret-Key"))


@pytest.mark.parametrize(("output", "passed"), [("Passed", True), ("Failed", False), (0.0, False), (0.69, False), (0.7, True), (1, True)])
def test_a_verdict_is_a_word_or_a_number(theirs, output, passed):
    theirs.replies[:] = [says(output)]
    assert cloud.ask("groundedness", **GIVEN).passed is passed


@pytest.mark.parametrize(("reply", "why"), [
    (says(None, "It was not graded."), "gave no verdict: It was not graded."), (says("Perhaps"), "gave no verdict"), ((200, {}, {"result": []}), "holds no verdict"),
    ((200, {}, b"<html>"), "holds no verdict"), ((500, {}, {}), "error 500"), ((302, {"location": "http://127.0.0.1:9/"}, {}), "error 302"), (("slow", {}, {}), "no reply came within"),
])  # fmt: skip
def test_anything_else_is_no_verdict(theirs, reply, why):
    theirs.replies[:] = [reply]
    with pytest.raises(cloud.NotAsked, match=why):
        cloud.ask("groundedness", limit=0.4, **GIVEN)


@pytest.mark.parametrize(("reply", "least", "most"), [
    ((429, {"retry-after": "30"}, {}), 20, 31), ((429, {}, {"reset_at": (datetime.now(UTC) + timedelta(minutes=20)).isoformat().replace("+00:00", "Z")}), 1000, 1201),
    ((429, {}, {"reset_at": None}), 590, 601), ((402, {}, {}), 590, 601), ((403, {}, {}), 3590, 3601),
])  # fmt: skip
def test_after_a_limit_or_a_refusal_nothing_is_sent_for_a_while(theirs, reply, least, most):
    theirs.replies[:] = [reply]
    for _ in range(3):
        with pytest.raises(cloud.NotAsked, match="limit of the plan|refused the keys"):
            cloud.ask("groundedness", **GIVEN)
    assert len(theirs.asked) == 1 and least < cloud._rest["until"] - time.time() < most


def test_without_a_key_it_says_which(monkeypatch):
    monkeypatch.setenv("FI_API_KEY", "a-stand-in")
    with pytest.raises(cloud.NotAsked, match="^FI_SECRET_KEY is not set$"):
        cloud.ask("groundedness", **GIVEN)


def answered(monkeypatch, pages, *calls, marks=None):  # noqa: F811
    script(monkeypatch, ("search", {"words": "free pulls"}), *calls, marks=marks or Marks(supported=True, answers_it=True))
    return asyncio.run(state("How many pulls are free?", pages[0]))


def cloud_steps(said):
    return [(s["about"], s["ok"]) for s in said.steps if s["step"] == "cloud check"]


def test_a_failed_verdict_sends_the_answer_back_and_then_to_a_person(monkeypatch, pages, theirs):  # noqa: F811
    theirs.replies[:] = [says("Failed", "The page says 40.")]
    said = answered(monkeypatch, pages, ("stated", FREE))
    assert isinstance(said.result, facts.CannotSay) and said.lines == [] and len(theirs.asked) == 1, "the agent said the same again, and the same question is not paid for twice"
    assert said.result.reason == "Future AGI's groundedness does not find it in the lines of the page: The page says 40."
    assert cloud_steps(said) == [("Future AGI's groundedness objects: The page says 40.", False)] * 2
    context = theirs.asked[0].body["inputs"]["context"]
    assert context.index("[1] (Limits) Pulls: Plan: Free") < context.index("Other lines of the same page") < context.index("Plan: Pro")


def test_an_answer_that_was_put_right_leaves(monkeypatch, pages, theirs):  # noqa: F811
    theirs.replies[:] = [says("Failed", "Per hour is missing."), says("Passed")]
    said = answered(monkeypatch, pages, ("stated", FREE | {"answer": "The Free plan allows 40 pulls."}), ("stated", FREE))
    assert said.result.answer == FREE["answer"] and [ok for _, ok in cloud_steps(said)] == [False, True]


def test_silence_takes_no_objection_back(monkeypatch, pages, theirs):  # noqa: F811
    theirs.replies[:] = [says("Failed", "The page says 40."), (500, {}, {})]
    said = answered(monkeypatch, pages, ("stated", FREE), ("stated", FREE | {"answer": "On the Free plan you get 40 pulls per hour."}))
    assert isinstance(said.result, facts.CannotSay) and "It gave no reply to the next try." in said.result.reason


def test_without_a_reply_the_answer_leaves_and_the_steps_say_so(monkeypatch, pages, theirs):  # noqa: F811
    theirs.replies[:] = [(500, {}, {})]
    said = answered(monkeypatch, pages, ("stated", FREE))
    assert said.result.answer == FREE["answer"] and cloud_steps(said) == [("Future AGI has no part in this answer: it answered with the error 500", True)]


def test_without_keys_the_steps_say_so_too(monkeypatch, pages):  # noqa: F811
    monkeypatch.setattr(cloud.httpx, "post", lambda *_, **__: pytest.fail("nothing may be sent"))
    assert cloud_steps(answered(monkeypatch, pages, ("stated", FREE))) == [("Future AGI has no part in this answer: no keys for it are set", True)]


def test_it_can_be_switched_off_or_made_stricter(monkeypatch, pages, theirs):  # noqa: F811
    monkeypatch.setenv("PUTRIGHT_CLOUD_CHECK", "off")
    said = answered(monkeypatch, pages, ("stated", FREE))
    assert said.result.answer == FREE["answer"] and not theirs.asked and not cloud_steps(said)
    monkeypatch.setenv("PUTRIGHT_CLOUD_CHECK", "context_adherence")
    theirs.replies[:] = [says(0.4)]
    assert isinstance(answered(monkeypatch, pages, ("stated", FREE)).result, facts.CannotSay) and theirs.asked[0].body["eval_name"] == "context_adherence"


def test_it_is_not_asked_about_what_the_second_model_refused(monkeypatch, pages, theirs):  # noqa: F811
    said = answered(monkeypatch, pages, ("stated", FREE), marks=Marks(supported=False, answers_it=True, problem="Per account."))
    assert isinstance(said.result, facts.CannotSay) and not theirs.asked, "a yes from the cloud changes nothing"


def test_a_verdict_is_paid_for_once(monkeypatch, pages, theirs):  # noqa: F811
    said = answered(monkeypatch, pages, ("stated", FREE))
    done = {"status": "repaired", "method": "agent", "code": "", "message": facts.told(said.result.answer, said.lines, "1 June 2025"), "proof": {"tokens": 1, "lines": said.lines, "marks": said.marks.model_dump()}}
    scores = {s["name"]: s for s in evals.score({"id": "a", "question": "How many pulls are free?"}, done, pages[0])}
    assert scores["groundedness"]["score"] == 1 and scores["groundedness"]["why"] == "Line 1 says so." and len(theirs.asked) == 1
    evals.score({"id": "a", "question": "How many pulls are free?"}, done, pages[1])
    assert len(theirs.asked) == 2, "another version of the page is another question"
