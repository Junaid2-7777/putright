"""A model that does not answer: the program says why when it starts, in the log and on the desk, and never repeats what the provider wrote. No network and no key."""
import asyncio
import json
import shutil

import httpx
import pytest
from pydantic_ai.exceptions import (
    ModelHTTPError,
    ModelRequestRejectedError,
    ModelTimeoutError,
    UnexpectedModelBehavior,
)
from test_cli import a_port, no_key, putright  # noqa: F401
from test_handover import asked, desk, folder, given, quiet, statuses  # noqa: F401
from test_other_providers import OPENAI, body, completion, response, settings_in, use
from test_page_texts import on_the_desk

from putright import cli, facts, pace, review, settings, tie, work

AT_THE_START = cli.do_both_answer  # the fixture `putright` puts a stand-in in its place
FIRST, SECOND = settings.MODEL, settings.REVIEWER
READY = ("result", {"response": True})
KEY_IN_IT = {"error": {"message": "Incorrect key provided: sk-1234. You can find yours at example.com.", "type": "auth"}}


@pytest.fixture
def does(monkeypatch):
    """What each model does when it is asked: a status, an error, a wait in seconds, or a call. Returns every request."""
    sent, each = [], {}
    monkeypatch.setattr(pace, "PACER", pace.Pacer(per_minute=999, tokens_per_minute=99_999_999))
    monkeypatch.setattr(review, "_last_fault", "")

    async def send(self, request, **_):
        sent.append(request)
        act = each[body(request)["model"]]
        if isinstance(act, Exception):
            raise act
        if isinstance(act, float):
            await asyncio.sleep(act)
        if isinstance(act, int):
            return httpx.Response(act, json=KEY_IN_IT, request=request)
        shape = response if request.url.path.endswith("/responses") else completion
        return httpx.Response(200, json=shape(len(sent), [act], False), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)

    def now(first, second=None):
        each.update({settings.MODEL: first, settings.REVIEWER: second or first})
        sent.clear()
        return sent

    return now


# ---- At the start


@pytest.mark.parametrize(("first", "second", "said"), [
    (READY, READY, "Both models answer."),
    (READY, 401, "The second model does not answer: the provider does not accept the key (status 401). Look at ADAPTION_API_KEY in .env."),
    (401, 401, "Neither model answers: the provider does not accept the key (status 401). Look at ADAPTION_API_KEY in .env."),
    (402, 402, "Neither model answers: the account has no credit left (status 402). Look at the account that the key belongs to."),
    (404, READY, f"The first model does not answer: the provider does not know this model (status 404). Look at PUTRIGHT_MODEL in .env, which is {FIRST} now, and at PUTRIGHT_BASE_URL if that is right."),
    (READY, 404, f"The second model does not answer: the provider does not know this model (status 404). Look at PUTRIGHT_REVIEWER in .env, which is {SECOND} now, and at PUTRIGHT_BASE_URL if that is right."),
    (READY, 400, f"The second model does not answer: the provider refused the request (status 400). Look at PUTRIGHT_REVIEWER in .env, which is {SECOND} now."),
    (READY, 503, "The second model does not answer: the provider's server failed (status 503). This may be over in a few minutes."),
    (httpx.ConnectError("no route to sk-1234"),) * 2 + ("Neither model answers: there is no connection to the provider (ModelConnectionError). Look at PUTRIGHT_BASE_URL in .env, and at the network of this computer.",),
    (9.0, READY, "The first model does not answer: there was no reply within 0.5 seconds. The provider may be slow today, or its limit is used up for now."),
    (READY, ("another", {}), "The second model does not answer: its reply does not have the form that Putright asks for. Choose a model that can call tools: PUTRIGHT_REVIEWER in .env. A wrong PUTRIGHT_BASE_URL can be the reason too."),
    (READY, 403, "The second model does not answer: the provider does not allow this with this key (status 403). Look at ADAPTION_API_KEY in .env."),
    (READY, 405, f"The second model does not answer: the provider refused the request (status 405). Look at PUTRIGHT_REVIEWER in .env, which is {SECOND} now, and at PUTRIGHT_BASE_URL if that is right."),
])  # fmt: skip
def test_the_start_says_which_model_does_not_answer_and_why(putright, does, monkeypatch, tmp_path, capsys, first, second, said):  # noqa: F811
    does(first, second)
    monkeypatch.setattr(cli, "PATIENCE", 0.5 if first == 9.0 else 20)
    monkeypatch.setattr(cli, "do_both_answer", AT_THE_START)
    monkeypatch.setattr(cli, "run", lambda app, host, port, say: print(say))
    putright("serve", "--db", tmp_path / "a.db", "--port", a_port())
    out = capsys.readouterr().out
    before, there, after = out.partition(said + "\n")
    assert there and "Questions  http://" in after and "Questions" not in before and "Desk" in after, out
    assert "sk-1234" not in out and out.count("answer:") + out.count("answers:") == (said != "Both models answer.")


def test_both_are_wrong_in_ways_of_their_own(does):
    does(404, 402)
    first, second = cli.do_both_answer().split("\n")
    assert first.startswith("The first model does not answer: the provider does not know this model") and second.startswith("The second model does not answer: the account has no credit left")


@pytest.mark.parametrize("key", ["sk-12\u202634", "sk-1234\n", "sk-1234 and more", " "])
def test_a_key_that_was_not_copied_whole_is_not_called_a_missing_connection(does, monkeypatch, key):
    """A list of keys may show them shortened. The request cannot even be sent then."""
    sent = does(READY)
    monkeypatch.setenv("ADAPTION_API_KEY", key)
    said = cli.do_both_answer()
    assert not sent and said.startswith("Neither model answers: the key holds a character that no key has") and "sk-12" not in said


def test_a_model_that_the_library_refuses_to_ask_is_named(does, monkeypatch):
    """At another address than OpenAI's own, the library sends no tools to this model. Neither the address nor the network is broken."""
    monkeypatch.setattr(settings, "BASE_URL", "https://example.org/v1")
    monkeypatch.setattr(settings, "REVIEWER", "gpt-5.6-terra")
    sent = does(READY)
    assert cli.do_both_answer() == "The second model does not answer: the model does not take such a request (ModelRequestRejectedError). Look at PUTRIGHT_REVIEWER in .env, which is gpt-5.6-terra now."
    assert [body(r)["model"] for r in sent] == [FIRST]


def test_the_small_request_has_the_shape_of_the_real_ones(does):
    """A model that takes a plain request may still refuse tools or a setting, and then every real one fails."""
    sent = does(READY)
    assert cli.do_both_answer() == "Both models answer."
    small = {body(r)["model"]: r for r in sent}
    assert len(sent) == 2 and all(body(r)["tools"][0]["function"]["name"] == "result" for r in sent) and max(len(r.content) for r in sent) < 1000
    does(("result", {"wants": "x", "must": ["y"]}))
    asyncio.run(review.set_exam("How?", "So."))
    (real,) = sent
    assert settings_in(small[SECOND]) == settings_in(real) and small[SECOND].url == real.url
    assert settings_in(small[FIRST]) == {"max_completion_tokens": 3500, "temperature": 0.1, "tool_choice": "required"}, "as in test_other_providers.py, with less room"


def test_openai_is_asked_in_its_own_way_at_the_start_too(does, monkeypatch):
    use(monkeypatch, OPENAI, "gpt-5.6-terra")
    monkeypatch.setattr(settings, "REVIEWER", "gpt-4.1")
    sent = does(READY)
    assert cli.do_both_answer() == "Both models answer."
    assert {str(r.url) for r in sent} == {f"{OPENAI}/responses"} and all(settings_in(r)["store"] is False for r in sent)
    assert {body(r)["model"]: settings_in(r).get("temperature") for r in sent} == {"gpt-5.6-terra": None, "gpt-4.1": 0}


def test_nobody_is_asked_without_a_key(putright, no_key, does, monkeypatch, tmp_path, capsys):  # noqa: F811
    sent = does(READY)
    monkeypatch.setattr(cli, "do_both_answer", AT_THE_START)
    putright("serve", "--db", tmp_path / "a.db", "--port", a_port())
    out = capsys.readouterr().out
    assert not sent and "No model key." in out and "Both models" not in out


# ---- In the log and on the desk


@pytest.mark.parametrize(("act", "why"), [
    (401, "the AI provider does not accept the key"), (402, "the account has no credit left"), (404, "the AI provider does not know this model"), (500, "the AI provider's server failed"),
    (httpx.ConnectError("no route to sk-1234"), "there is no connection to the AI provider"), (("another", {}), "the AI model gave no reply"),
])  # fmt: skip
def test_past_answers_that_nobody_could_read_say_why(desk, does, monkeypatch, act, why):  # noqa: F811
    does(act)
    monkeypatch.setattr(tie, "_ask", review._ask)
    with desk() as client:
        client.post("/api/answers", json=[given(10), given(10, "ben")]).raise_for_status()
        seen = quiet(client)
        log = [e["text"] for e in seen["events"]]
        assert seen["unread"] == 2 and seen["why_unread"] == why and f"2 past answers could not be read, because {why}." in log
        assert "sk-1234" not in json.dumps(seen) and set(statuses(client).values()) == {"unchecked"}
        if shutil.which("node"):
            assert f"2 past answers could not be read, because {why}." in on_the_desk(client)["notices"]
        monkeypatch.delenv("ADAPTION_API_KEY")
        if shutil.which("node"):
            assert "because no key for an AI model is set. Copy .env.example" in on_the_desk(client)["notices"]


def test_the_desk_keeps_the_reason_that_the_log_gave(desk, does, monkeypatch):  # noqa: F811
    """The provider answers again, or fails in another way, while the past answers still wait. Neither is why they were not read."""
    does(503)
    monkeypatch.setattr(tie, "_ask", review._ask)
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        assert quiet(client)["why_unread"] == "the AI provider's server failed"
        for later in (("result", {"wants": "x", "must": ["y"]}), 401):
            does(later)
            asyncio.run(review.set_exam("How?", "So."))
            seen = quiet(client)
            assert seen["unread"] == 1 and seen["why_unread"] == "the AI provider's server failed"


def test_a_check_that_stopped_is_not_blamed_on_the_model(desk, does, monkeypatch):  # noqa: F811
    async def stops(*_):
        raise OSError("a file is gone")

    monkeypatch.setattr(work, "first_reading", stops)
    with desk() as client:
        client.post("/api/answers", json=[given(10)]).raise_for_status()
        seen = quiet(client)
        assert seen["unread"] == 1 and seen["why_unread"] == "the check stopped early. The log says why"
        assert any("The first check stopped: OSError" in e["text"] for e in seen["events"])
        if shutil.which("node"):
            assert "1 past answer could not be read, because the check stopped early. The log says why." in on_the_desk(client)["notices"]


def test_a_fault_that_is_over_is_not_named_any_more(does):
    does(503)
    assert asyncio.run(review.set_exam("How?", "So.")) is None and review.why_no_reply() == "the AI provider's server failed"
    does(("result", {"wants": "x", "must": ["y"]}))
    assert asyncio.run(review.set_exam("How?", "So.")) and review.why_no_reply() == "the AI model gave no reply"


@pytest.mark.parametrize(("problem", "words"), [
    (ModelHTTPError(429, "m", None), "its limit is used up (status 429)"), (ModelHTTPError(418, "m", None), "it refused the request (status 418)"),
    (ModelTimeoutError("m", "slow"), "it took too long (ModelTimeoutError)"), (ModelRequestRejectedError("m", "tools and thinking"), "the model does not take such a request (ModelRequestRejectedError)"),
    (ModelHTTPError(403, "m", None), "it does not allow this with this key (status 403)"), (settings.NoKey("No model key."), "no key is set (NoKey)"), (UnexpectedModelBehavior("empty"), "something went wrong (UnexpectedModelBehavior)"),
])  # fmt: skip
def test_each_fault_has_words(problem, words):
    """A request that the library itself refuses has no status, and it was called a missing connection."""
    assert facts.failure(problem) == words


def test_an_account_of_openai_without_credit_is_not_called_a_limit(does, monkeypatch):
    """OpenAI answers 429 to both. Only its code tells them apart."""
    use(monkeypatch, OPENAI, "gpt-4.1")
    monkeypatch.setitem(KEY_IN_IT["error"], "code", "insufficient_quota")
    does(429)
    assert asyncio.run(review.set_exam("How?", "So.")) is None and review.why_no_reply() == "the account has no credit left"
