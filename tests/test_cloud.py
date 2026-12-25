"""Future AGI's cloud, played by a small server on this computer. Its verdict may stop an answer, and nothing it does or fails to do lets one pass."""
import asyncio
import json
import socket
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from test_facts import FREE, Marks, pages, script  # noqa: F401  (the page and the stand-in for the page agent)

from putright import cloud, evals, facts, levels
from putright.facts import state
from putright.pages import Pages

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
    ((429, {"retry-after": "30"}, {}), 20, 31), ((429, {}, {"reset_at": "in 20 minutes"}), 1190, 1201),
    ((429, {}, {"reset_at": None}), 590, 601), ((402, {}, {}), 590, 601), ((401, {}, {}), 3590, 3601), ((403, {}, {}), 50, 61),
])  # fmt: skip
def test_after_a_limit_or_a_refusal_nothing_is_sent_for_a_while(theirs, reply, least, most):
    """After a 403 only for a minute: a firewall may answer that to the words of one visitor, who must not switch the check off for everybody."""
    if reply[2].get("reset_at"):  # from now, and not from when the tests were collected
        reply = (*reply[:2], {"reset_at": (datetime.now(UTC) + timedelta(minutes=20)).isoformat().replace("+00:00", "Z")})
    theirs.replies[:] = [reply]
    for _ in range(3):
        with pytest.raises(cloud.NotAsked, match="limit of the plan|refused the (?:keys|request)"):
            cloud.ask("groundedness", **GIVEN)
    assert len(theirs.asked) == 1 and least < cloud._rest["until"] - time.time() < most


def test_without_a_key_it_says_which(monkeypatch):
    monkeypatch.setenv("FI_API_KEY", "a-stand-in")
    with pytest.raises(cloud.NotAsked, match="^FI_SECRET_KEY is not set$"):
        cloud.ask("groundedness", **GIVEN)


@pytest.mark.parametrize("setting", [("FI_API_KEY", "schl\u00fcssel"), ("FI_API_KEY", "two\nlines"), ("FI_BASE_URL", "http://[half"), ("FI_BASE_URL", "no address")])
def test_a_setting_that_cannot_be_sent_is_no_verdict(theirs, monkeypatch, setting):
    """A key copied with a wrong character must not end every answer in an error."""
    monkeypatch.setenv(*setting)
    with pytest.raises(cloud.NotAsked, match="could not be reached"):
        cloud.ask("groundedness", **GIVEN)


def test_a_reply_that_drips_does_not_hold_an_answer_up(theirs, monkeypatch):
    door = socket.create_server(("127.0.0.1", 0))

    def drip():
        line, _ = door.accept()
        line.recv(65536)
        line.sendall(b"HTTP/1.1 200 OK\r\ncontent-length: 1000\r\n\r\n")
        try:
            for _ in range(60):
                line.sendall(b" ")
                time.sleep(0.1)
        except OSError:
            pass  # they hung up, as they should

    threading.Thread(target=drip, daemon=True).start()
    monkeypatch.setenv("FI_BASE_URL", f"http://127.0.0.1:{door.getsockname()[1]}")
    began = time.monotonic()
    with pytest.raises(cloud.NotAsked, match="no reply came within"):
        cloud.ask("groundedness", limit=0.5, **GIVEN)
    assert time.monotonic() - began < 3


def test_while_nothing_is_sent_the_reason_says_so(theirs):
    """The next answer was never asked about, so it must not read "no reply came"."""
    theirs.replies[:] = [("slow", {}, {})]
    with pytest.raises(cloud.NotAsked, match="^no reply came"):
        cloud.ask("groundedness", limit=0.4, **GIVEN)
    with pytest.raises(cloud.NotAsked, match=r"^nothing is sent before \d\d:\d\d, because no reply came"):
        cloud.ask("groundedness", limit=0.4, **GIVEN)
    assert len(theirs.asked) == 1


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
    monkeypatch.setattr(cloud.httpx, "stream", lambda *_, **__: pytest.fail("nothing may be sent"))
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
    assert scores["groundedness"]["score"] == 1 and scores["groundedness"]["why"] == "A line on the page of 1 May 2025 says so." and len(theirs.asked) == 1
    evals.score({"id": "a", "question": "How many pulls are free?"}, done, pages[1])
    assert len(theirs.asked) == 2, "another version of the page is another question"


def test_a_page_that_lost_a_line_is_asked_about_anew(theirs):
    """The lines before the lost one are still the same. The verdict may have stood on the lost one."""
    evals.grounded("q", "a", "[0] one\n[1] two\n[2] three")
    evals.grounded("q", "a", "[0] one\n[1] two")
    assert len(theirs.asked) == 2


def test_what_a_rule_found_out_goes_along_and_the_verdict_is_still_found(theirs):
    evals.grounded("q", "a", "the lines", known="\n(No line gives 40 any more.)")
    assert theirs.asked[0].body["inputs"]["context"] == "the lines\n(No line gives 40 any more.)"
    evals.grounded("q", "a", "the lines")
    assert len(theirs.asked) == 1


def test_many_answers_at_once_do_not_trip_over_the_kept_verdicts(monkeypatch):
    monkeypatch.setattr(evals, "ask", lambda *_, **__: cloud.Verdict(1, ""))
    monkeypatch.setattr(evals, "_told", {})
    trouble, pause = [], sys.getswitchinterval()

    def work(n):
        try:
            for i in range(2000):
                evals.grounded(f"{n} {i}", "a", "c")
        except Exception as problem:
            trouble.append(problem)

    sys.setswitchinterval(1e-6)
    try:
        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        for step in (threading.Thread.start, threading.Thread.join):
            for thread in threads:
                step(thread)
    finally:
        sys.setswitchinterval(pause)
    assert not trouble and len(evals._told) <= 501


def test_a_second_model_that_gives_no_reason_leaves_no_empty_one(monkeypatch, pages):  # noqa: F811
    """The operator reads this sentence. Without keys and with them."""
    said = answered(monkeypatch, pages, ("stated", FREE), marks=Marks(supported=True, answers_it=False))
    assert said.result.reason == "A second model still objects to the answer: this does not settle what the person asked"


def test_a_correction_that_it_does_not_find_on_the_page_goes_to_a_person(monkeypatch, pages, theirs):  # noqa: F811
    theirs.replies[:] = [says("Failed", "The page says 200 per 6 hours.")]
    script(monkeypatch, ("stated", {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": "It was 40 pulls per hour."}), marks=Marks(supported=True, answers_it=True))
    gone = [{"page": "Limits", "under": "Pulls", "text": "Plan: Free. Pulls per hour: 40."}]
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025"))
    assert (row["status"], row["message"]) == ("needs a person", "") and row["reason"].startswith("Future AGI's groundedness does not find it")
    assert any(s["step"] == "cloud check" and not s["ok"] for s in row["steps"])


def test_an_objection_that_stands_is_not_called_no_part(monkeypatch, pages, theirs):  # noqa: F811
    theirs.replies[:] = [says("Failed", "The page says 40."), (500, {}, {})]
    said = answered(monkeypatch, pages, ("stated", FREE), ("stated", FREE | {"answer": "On the Free plan you get 40 pulls per hour."}))
    assert cloud_steps(said)[-1] == ("Future AGI gave no verdict on this try, so its objection to the last one stands: it answered with the error 500", False)


def test_its_objection_is_not_put_into_the_mouth_of_the_second_model(monkeypatch, pages, theirs):  # noqa: F811
    """The desk read "The second model remarked: Future AGI's groundedness does not find it", and the second model had said yes."""
    theirs.replies[:] = [says("Failed", "The page says 40.")]
    said = answered(monkeypatch, pages, ("stated", FREE))
    assert said.result.reason.startswith("Future AGI's groundedness") and (said.marks.supported, said.marks.problem) == (True, "")
    assert not levels.flags({"marks": said.marks.model_dump()}, {})


def test_the_numbers_of_the_lines_stay_with_the_models(monkeypatch, pages, theirs):  # noqa: F811
    """It is given the lines with their numbers, and names them. The desk shows its words in the steps and beside the score, and no number of a line anywhere."""
    theirs.replies[:] = [says("Failed", "Line [1] says 40, and [2] is about Pro.")]
    heard = []
    script(monkeypatch)
    monkeypatch.setattr(facts, "model", lambda _="": FunctionModel(lambda messages, info: heard.append(str(messages[-1])) or ModelResponse(parts=[ToolCallPart("stated", FREE)])))
    said = asyncio.run(state("How many pulls are free?", pages[0]))
    here = "A line on the page of 1 May 2025 says 40, and a line on the page of 1 May 2025 is about Pro."
    assert "Line [1] says 40" in heard[-1], "the agent looks them up by number"
    assert here in said.result.reason and cloud_steps(said)[-1] == (f"Future AGI's groundedness objects: {here}", False)
    done = {"status": "repaired", "method": "agent", "code": "", "message": facts.told(FREE["answer"], LINES, "1 May 2025"), "proof": {"tokens": 1, "lines": LINES}}
    assert [s["why"] for s in evals.score({"id": "a", "question": "How many pulls are free?"}, done, pages[0])] == [here]


LINES = [{"page": "Limits", "under": "Pulls", "text": "Plan: Free. Pulls per hour: 40. Private repositories: Up to 1."}]


def test_a_reason_about_a_private_value_comes_back_with_the_value(theirs):
    """It never sees the address, so it writes [email]. The agent took that for a word of the customer, and could write it into the answer."""
    theirs.replies[:] = [says("Failed", "The lines do not say that a letter goes to [email].")]
    said = cloud.ask("groundedness", input="Do you write to ann@example.org?", output="Yes, we write to ann@example.org.", context="We write to nobody.")
    assert "example.org" not in json.dumps(theirs.asked[0].body) and said.why == "The lines do not say that a letter goes to ann@example.org."


def test_a_long_reason_is_not_cut_inside_a_word(theirs):
    theirs.replies[:] = [says("Failed", "Unsupported claims. " * 60)]
    why = evals.objection("q", "a", "[0] one")
    assert why.endswith((" Unsupported …", " claims. …")) and len(why) < 700


def test_a_line_that_stands_on_two_pages_costs_no_second_verdict(monkeypatch, tmp_path, theirs):
    """The answer named one of the two. Its score was asked for with both, which is another question and was paid for again."""
    for name in ("prices", "limits"):
        (tmp_path / "2025.5.1").mkdir(exist_ok=True)
        (tmp_path / "2025.5.1" / f"{name}.md").write_text(f"---\ntitle: {name}\n---\n## Plans\n\nThe Free plan allows 10 exports per day.\n\nMore about {name} and exports.\n", encoding="utf-8")
    both, answer = Pages("x", tmp_path, "2025.5.1"), "The Free plan allows 10 exports per day."
    [first, second] = [i for i, s in enumerate(both.statements()) if s.text == answer]
    script(monkeypatch, ("search", {"words": "exports"}), ("stated", {"answer": answer, "because": [second]}), marks=Marks(supported=True, answers_it=True))
    said = asyncio.run(state("How many exports are free?", both))
    done = {"status": "repaired", "method": "agent", "code": "", "message": facts.told(answer, said.lines, "1 May 2025"), "proof": {"tokens": 1, "lines": said.lines}}
    [score] = evals.score({"id": "a", "question": "How many exports are free?"}, done, both)
    assert score["score"] == 1 and len(theirs.asked) == 1
    done["proof"]["lines"] = [said.lines[0] | {"page": "a name it had before"}]
    evals.score({"id": "a", "question": "How many exports are free?"}, done, both)
    assert "names:\n[" in theirs.asked[-1].body["inputs"]["context"], "a page with a new name still holds the line"
