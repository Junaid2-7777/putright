"""What really goes out to a provider, taken from under the client: to our own two models as ever, to OpenAI itself, and to Google. No network and no key. No live run of the last two exists yet."""
import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from pydantic_ai import Agent, ToolOutput
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from test_agent import GOOD, FakeLab
from test_facts import FREE, pages  # noqa: F401  (the page of a service)

from putright import facts, mask, pace, rehearse, repair, review, settings

OPENAI, GOOGLE = "https://api.openai.com/v1", "https://generativelanguage.googleapis.com/v1beta/openai"
THOUGHT = "gAAAAABq3VtR9xKfZ0pLw7YcT2mN8sJd4HbQeUoA1iGyXvC6"  # what a model of OpenAI thought, locked. It has to come back as it was
YES = {"supported": True, "answers_it": True}


def completion(n: int, calls: list, cut: bool) -> dict:
    tools = [{"id": f"call_{n}_{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(given)}} for i, (name, given) in enumerate(calls)]
    return {"id": f"chat_{n}", "object": "chat.completion", "created": 1, "model": "m", "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            "choices": [{"index": 0, "finish_reason": "length" if cut else "tool_calls", "message": {"role": "assistant", "content": None} | ({} if cut else {"tool_calls": tools})}]}  # fmt: skip


def response(n: int, calls: list, cut: bool) -> dict:
    tools = [{"type": "function_call", "id": f"fc_{n}_{i}", "call_id": f"call_{n}_{i}", "name": name, "arguments": json.dumps(given), "status": "completed"} for i, (name, given) in enumerate(calls)]
    return {"id": f"resp_{n}", "object": "response", "created_at": 1, "model": "m", "status": "incomplete" if cut else "completed", "incomplete_details": {"reason": "max_output_tokens"} if cut else None, "error": None, "instructions": None, "metadata": {},
            "parallel_tool_calls": True, "tool_choice": "required", "tools": [], "output": [{"type": "reasoning", "id": f"rs_{n}", "summary": [], "encrypted_content": THOUGHT}, *([] if cut else tools)],
            "usage": {"input_tokens": 1, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 1, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 2}}  # fmt: skip


@pytest.fixture
def provider(monkeypatch):
    """Replies with these calls, in order, and the last one repeats. "cut" is a reply that ran out of room, and a number is a refusal. Returns every request."""
    sent, replies = [], []
    monkeypatch.setattr(pace, "PACER", pace.Pacer(per_minute=999, tokens_per_minute=99_999_999))

    async def send(self, request, **_):
        sent.append(request)
        said = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(said, int):
            return httpx.Response(said, json={"error": {"message": "no", "code": "insufficient_quota"}}, request=request)
        shape = response if request.url.path.endswith("/responses") else completion
        return httpx.Response(200, json=shape(len(sent), [] if said == "cut" else said if isinstance(said, list) else [said], said == "cut"), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)

    def replies_with(*calls) -> list[httpx.Request]:
        replies[:] = calls
        sent.clear()
        return sent

    return replies_with


def use(monkeypatch, address: str, name: str) -> None:
    monkeypatch.setattr(settings, "BASE_URL", address)
    monkeypatch.setattr(settings, "MODEL", name)
    monkeypatch.setattr(review, "REVIEWER", name)


def body(request: httpx.Request) -> dict:
    return json.loads(request.content)


def settings_in(request: httpx.Request) -> dict:
    return {k: v for k, v in body(request).items() if k not in ("messages", "input", "instructions", "tools", "model", "stream")}


# ---- Our own two models


def test_our_second_model_is_asked_byte_for_byte_as_before(provider):
    """Every measured result was made with these requests. The old way is written out here once more."""
    sent = provider(("result", {"wants": "x", "must": ["y"]}))
    assert asyncio.run(review.set_exam("How do I use A?", "Like this.")).wants == "x"
    old = mask.MaskedModel(OpenAIChatModel("glm-5.3-flash", provider=OpenAIProvider(openai_client=settings.model().wrapped.client)))
    agent = Agent(old, instructions=review.EXAM, output_type=ToolOutput(review.Need, name="result"), retries=2, model_settings={"temperature": 0, "openai_reasoning_effort": "low"})
    asyncio.run(agent.run("<conversation>\nHow do I use A?\n</conversation>\n\n<old_answer>\nLike this.\n</old_answer>", model_settings={"max_tokens": 3500}))
    assert len(sent) == 2 and sent[0].content == sent[1].content and sent[0].url == sent[1].url
    assert settings_in(sent[0]) == {"max_completion_tokens": 3500, "reasoning_effort": "low", "temperature": 0, "tool_choice": "required"}


def test_our_writer_is_asked_as_before(provider, pages):  # noqa: F811
    sent = provider(("search", {"words": "free pulls"}), ("stated", FREE), ("result", YES))
    assert asyncio.run(facts.state("How many pulls are free?", pages[0])).result.answer == FREE["answer"]
    assert [r.url.path for r in sent] == ["/v1/chat/completions"] * 3 and body(sent[0])["model"] == "deepseek-v4.1-flash-1017"
    assert settings_in(sent[0]) == settings_in(sent[1]) == {"max_completion_tokens": 6500, "temperature": 0.1, "tool_choice": "required"}


# ---- Others. A setting that is not in these lists was not looked up, so the test fails until somebody has


IN_SHORT = {"max_output_tokens": 6500, "store": False, "tool_choice": "required"}
THINKS = IN_SHORT | {"include": ["reasoning.encrypted_content"], "reasoning": {"context": "all_turns"}}
CHAT = {"max_completion_tokens": 6500, "tool_choice": "required"}
ASKED = [  # address, model, and what goes with a request to it as the page agent, as the code agent and as the second model
    (OPENAI, "gpt-5.6-terra", THINKS, THINKS, THINKS | {"max_output_tokens": 3500, "reasoning": {"context": "all_turns", "effort": "low"}}),
    (OPENAI, "gpt-5.6-luna", THINKS, THINKS, THINKS | {"max_output_tokens": 3500, "reasoning": {"context": "all_turns", "effort": "low"}}),
    (OPENAI, "gpt-4.1", IN_SHORT | {"temperature": 0.1}, IN_SHORT | {"temperature": 0.2}, IN_SHORT | {"max_output_tokens": 3500, "temperature": 0}),
    (GOOGLE, "gemini-4-hydrogen", CHAT | {"temperature": 0.1}, CHAT | {"temperature": 0.2}, CHAT | {"max_completion_tokens": 3500, "temperature": 0}),
]


@pytest.mark.parametrize(("address", "name", "page_agent", "code_agent", "second"), ASKED)
def test_another_provider_gets_only_settings_that_the_model_takes(monkeypatch, provider, pages, address, name, page_agent, code_agent, second):  # noqa: F811
    use(monkeypatch, address, name)
    sent = provider([("plan", {"points": ["How many pulls are free?"]}), ("search", {"words": "free pulls"})], ("stated", FREE | {"settles": [{"point": 1, "by": [1]}]}), ("result", YES))
    said = asyncio.run(facts.state("How many pulls are free?", pages[0]))
    assert said.result.answer == FREE["answer"] and said.marks.supported and len(sent) == 3, "nothing was refused on the way"
    assert {(str(r.url), body(r)["model"]) for r in sent} == {(f"{address}/{'responses' if address == OPENAI else 'chat/completions'}", name)}
    turn = settings_in(sent[1])
    if turn.pop("prompt_cache_options", None):  # it only asks OpenAI to say why something was not in its cache
        assert name.startswith("gpt-5.6")
    assert settings_in(sent[0]) == turn == page_agent and settings_in(sent[2]) == second
    named = [[t.get("name") or t["function"]["name"] for t in body(r)["tools"]] for r in sent]
    assert named == [["plan", "search", "read", "stated", "cannot_say"]] * 2 + [["result"]]

    monkeypatch.setattr(repair, "read_the_words", lambda *_: None)
    monkeypatch.setattr(repair, "prove", lambda *_, **__: repair.Proof("ran", "1", 2, 0, []))
    sent = provider(("answered", GOOD))
    asyncio.run(repair.build(FakeLab(), answering=True).run("How do I use A?", deps=repair.Case("How do I use A?", "", [], FakeLab(), FakeLab())))
    assert len(sent) == 1 and settings_in(sent[0]) == code_agent and "answered" in str(body(sent[0])["tools"])


def test_what_openai_sent_locked_goes_back_as_it_was(monkeypatch, provider, pages):  # noqa: F811
    """Private values are hidden before a request leaves. A locked thought looks like a key, and with one letter changed OpenAI refuses it."""
    use(monkeypatch, OPENAI, "gpt-5.6-terra")
    sent = provider(("search", {"words": "free pulls"}), ("stated", FREE), ("result", YES))
    asyncio.run(facts.state("How many pulls are free? Write to jane@example.org.", pages[0]))
    thought, call, found = body(sent[1])["input"][1:]
    assert (thought["id"], thought["encrypted_content"]) == ("rs_1", THOUGHT) and call["call_id"] == found["call_id"] == "call_1_0"
    assert "40" in found["output"] and "jane@example.org" not in str([r.content for r in sent])


@pytest.mark.parametrize(("address", "itself"), [
    ("https://api.openai.com/v1", True), ("https://API.OpenAI.com/v1/", True), ("https://eu.api.openai.com/v1", True), ("https://api.prod.adaptionlabs.ai/api/v1", False),
    ("https://openrouter.ai/api/v1", False), ("https://api.openai.com.example.org/v1", False), ("https://example.org/api.openai.com/v1", False), ("https://notapi.openai.com.example/v1", False), ("http://127.0.0.1:9/v1", False), ("", False),
])  # fmt: skip
def test_only_openai_itself_is_asked_in_its_newer_way(monkeypatch, address, itself):
    monkeypatch.setattr(settings, "BASE_URL", address)
    assert settings.at_openai() is itself


def test_the_example_settings_for_openai_are_the_ones_tested_here():
    text = (Path(__file__).parents[1] / ".env.example").read_text(encoding="utf-8")
    given = dict(re.findall(r"(?m)^# (PUTRIGHT_\w+)=(\S+)$", text))
    assert given["PUTRIGHT_BASE_URL"] == OPENAI and {given["PUTRIGHT_MODEL"], given["PUTRIGHT_REVIEWER"]} <= {name for address, name, *_ in ASKED if address == OPENAI}


# ---- The limits of the provider


def test_a_response_that_ran_out_of_room_is_asked_for_again_with_all_of_it(monkeypatch, provider, pages):  # noqa: F811
    use(monkeypatch, OPENAI, "gpt-4.1")
    sent = provider("cut", ("search", {"words": "free pulls"}), ("stated", FREE), ("result", YES))
    assert asyncio.run(facts.state("How many pulls are free?", pages[0])).result.answer == FREE["answer"]
    assert [body(r)["max_output_tokens"] for r in sent] == [6500, 8000, 6500, 3500]
    assert pace.PACER.spent()[1] > 6500 + 8000 + 6500 + 3500, "and all of it counts against the limit"


def test_nobody_waits_for_an_account_without_credit(monkeypatch, provider):
    """OpenAI says so with the status of a limit. Five pauses of half a minute would change nothing."""
    use(monkeypatch, OPENAI, "gpt-4.1")
    sent = provider(429)
    monkeypatch.setattr(pace.PACER, "block", lambda _: pytest.fail("it waits"))
    assert asyncio.run(review.set_exam("How?", "So.")) is None and sent


def test_our_own_provider_is_waited_for_whatever_word_comes_with_its_limit(monkeypatch, provider):
    """The same word means a limit of a minute at some providers. There one pause is enough, as it was before."""
    waits = []
    monkeypatch.setattr(pace.PACER, "block", waits.append)
    sent = provider(429, ("result", {"wants": "x", "must": ["y"]}))
    assert asyncio.run(review.set_exam("How?", "So.")).wants == "x" and len(sent) == 2 and waits == [31]


def test_the_code_in_the_lab_gets_real_replies_from_openai_as_well(monkeypatch, provider):
    monkeypatch.setattr(settings, "BASE_URL", OPENAI)
    monkeypatch.setattr(rehearse, "BASE_URL", OPENAI)

    async def ask():
        async with pace.PacedClient() as web:
            return await rehearse.real_reply({"messages": [{"role": "user", "content": "hello"}]}, web)

    sent = provider(("look", {}))
    assert asyncio.run(ask())["tool_calls"]
    assert settings_in(sent[0]) == {"max_completion_tokens": 3000, "store": False}


def test_an_operator_is_not_told_at_every_request_that_a_model_takes_no_temperature():
    code = """import warnings, putright.settings
warnings.warn("Sampling parameters ['temperature'] are not supported when reasoning is enabled. These settings will be ignored.")
warnings.warn("something else")"""
    said = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stderr
    assert "something else" in said and "Sampling" not in said
