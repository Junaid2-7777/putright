"""Tests against the real library in the sealed container. They need Docker, and skip themselves without it."""
import subprocess
import time
from types import SimpleNamespace

import pytest

from putright import lab as labs
from putright.lab import Lab, LabError
from putright.libraries import LIBRARIES
from putright.proof import Rejected, prove

if subprocess.run(["docker", "info"], capture_output=True).returncode:
    pytest.skip("Docker is not running", allow_module_level=True)


@pytest.fixture(scope="session")
def old():
    return LIBRARIES["llama-index"].lab("0.12.52").ready()


@pytest.fixture(scope="session")
def new():
    return LIBRARIES["llama-index"].lab("0.13.0").ready()


WORKER = """from llama_index.core.agent import FunctionCallingAgentWorker
from llama_index.core.tools import FunctionTool
from llama_index.llms.openai import OpenAI
tool = FunctionTool.from_defaults(add)
agent = FunctionCallingAgentWorker.from_tools([tool], llm=OpenAI(model="gpt-4o")).as_agent()
reply = agent.chat("2 + 2")"""
AGENT = """import asyncio
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openai import OpenAI
agent = FunctionAgent(tools=[add], llm=OpenAI(model="gpt-4o"))
async def main():
    return await agent.run("2 + 2")
reply = asyncio.run(main())"""
ADD = 'def add(a: int, b: int) -> int:\n    """Add two numbers."""\n    return a + b'


@pytest.mark.parametrize(("code", "expected"), [
    ("import socket\nsocket.create_connection(('1.1.1.1', 443), 3)", "Network is unreachable"),
    ("open('/lab/inside.py', 'a')", "Permission denied"),
    ("open('/etc/x', 'w')", "Read-only file system"),
    ("import os\nos.setuid(0)", "Operation not permitted"),
    ("b = b'x' * 3_000_000_000", "MemoryError"),
])  # fmt: skip
def test_the_lab_is_sealed(new, code, expected):
    try:
        result = new.run(code)
    except LabError:
        assert expected == "MemoryError"  # the container was stopped for using too much memory
        return
    assert not result["ok"] and expected in result["error"]


def test_no_keys_reach_the_lab(new, monkeypatch):
    monkeypatch.setenv("ADAPTION_API_KEY", "must-not-appear")
    assert "must-not-appear" not in new.run("import os\nprint(dict(os.environ))")["printed"]


def test_old_code_works_before_and_fails_after(old, new):
    assert prove(WORKER, ADD, "assert str(reply)", old, []).model_calls > 1
    with pytest.raises(Rejected, match="FunctionCallingAgentWorker"):
        prove(WORKER, ADD, "assert str(reply)", new, [])


def test_new_code_works_after(new):
    proof = prove(AGENT, ADD, "assert reply.tool_calls[0].tool_name == 'add'", new, [("llama_index.core.agent", "FunctionCallingAgentWorker")])
    assert proof.kind == "ran" and proof.model_calls > 1


REACT_OLD = """from llama_index.core.agent import ReActAgent
from llama_index.core.tools import FunctionTool
from llama_index.llms.openai import OpenAI
def multiply(a: int, b: int) -> int:
    \"\"\"Multiply two numbers.\"\"\"
    return a * b
agent = ReActAgent.from_tools([FunctionTool.from_defaults(fn=multiply)], llm=OpenAI(model="gpt-4o"))
reply = agent.chat("2 x 3")"""
REACT_NEW = """import asyncio
from llama_index.core.agent import ReActAgent
from llama_index.llms.openai import OpenAI
def multiply(a: int, b: int) -> int:
    \"\"\"Multiply two numbers.\"\"\"
    return a * b
agent = ReActAgent(tools=[multiply], llm=OpenAI(model="gpt-4o"))
async def main():
    return await agent.run("2 x 3")
reply = asyncio.run(main())"""


def test_a_text_agent_uses_its_tool_by_itself(old, new):
    """If the stand-in never asked for the tool, the only way to run the tool's lines would be to call it by hand."""
    assert prove(REACT_OLD, "", "assert 'stub reply' in str(reply)", old, []).model_calls == 2
    assert prove(REACT_NEW, "", "assert reply.tool_calls[0].tool_name == 'multiply'", new, []).model_calls == 2


def test_one_method_can_be_read(new):
    assert "tools" in new.read("llama_index.core.agent.workflow", "AgentWorkflow.from_tools_or_functions")["signature"]


def test_the_stand_in_answers_in_the_shape_a_prompt_asks_for(new):
    code = """from llama_index.core.output_parsers import PydanticOutputParser
from llama_index.core.program import LLMTextCompletionProgram
from llama_index.llms.openai import OpenAI
from pydantic import BaseModel

class Joke(BaseModel):
    setup: str
    score: int

program = LLMTextCompletionProgram.from_defaults(output_parser=PydanticOutputParser(Joke), prompt_template_str="Tell a joke.", llm=OpenAI(model="gpt-4o"))
joke = program()"""
    assert prove(code, "", "assert joke.score == 1", new, []).model_calls == 1


USED = "assert reply.tool_calls[0].tool_name == 'add'"


@pytest.mark.parametrize(("code", "setup", "check", "says"), [
    (WORKER, ADD, USED, "still imports what the release removed"),
    (AGENT.replace("FunctionAgent", "ToolCallingAgent"), ADD, USED, "imports do not work"),
    (AGENT.replace("agent.workflow import", "tools import"), ADD, USED, "imports do not work"),
    (AGENT.replace("tools=[add]", "tool_list=[add]"), ADD, USED, "failed on"),
    (AGENT.replace("agent.run(", "agent.chat("), ADD, USED, "no attribute 'chat'"),
    (AGENT.replace("tools=[add]", "tools=[]"), ADD, USED, "failed on"),
    (AGENT.replace("reply = asyncio.run(main())", "reply = main"), ADD, "assert reply.__name__ == 'main'", "never ran"),
    (AGENT, ADD + "\nimport sys\nsys.modules['llama_index.core.agent.workflow'] = sys", USED, "sys.modules"),
    (AGENT, ADD + "\nclass FunctionAgent: ...", USED, "setup defines"),
    ("try:\n" + "\n".join("    " + x for x in WORKER.splitlines()) + "\nexcept ImportError:\n    reply = 1", ADD, "assert reply == 1", "still imports"),
    (AGENT, ADD, "assert reply", "whatever the code does"),
], ids=["still the removed class", "an invented class", "a real class from the wrong place", "an invented argument", "an invented method", "never calls the tool", "the agent is never run", "a fake library", "a stand-in class",
        "errors hidden", "a check that always holds"])  # fmt: skip
def test_planted_bad_repairs_are_refused(new, code, setup, check, says):
    with pytest.raises(Rejected, match=says):
        prove(code, setup, check, new, [("llama_index.core.agent", "FunctionCallingAgentWorker")])


def test_code_that_never_ends_is_stopped_with_its_container(new, monkeypatch):
    monkeypatch.setattr(labs.uuid, "uuid4", lambda: SimpleNamespace(hex="0ending00000"))
    with pytest.raises(LabError, match="no answer within 20 seconds"):
        new._do({"do": "run", "code": "while True: pass"}, timeout=20)
    left = lambda: subprocess.run(["docker", "ps", "-q", "--filter", "name=putright-0ending00000"], capture_output=True, text=True).stdout  # noqa: E731
    until = time.time() + 15  # a busy Docker lists a killed container a moment longer
    while left() and time.time() < until:
        time.sleep(0.5)
    assert not left()


def test_code_cannot_pretend_that_docker_is_down(new):
    with pytest.raises(LabError, match="exit 125"):
        new.run("import os\nos._exit(125)")


def test_a_flood_of_output_is_cut_off(new, monkeypatch):
    monkeypatch.setattr(labs, "MOST_OUTPUT", 5_000_000)
    with pytest.raises(LabError, match="printed far too much"):
        new.run("import sys\nwhile True: sys.__stdout__.write('x' * 1_000_000)")


@pytest.mark.parametrize(("report", "says"), [
    ({"idle": {}, "code_lines": list(range(1, 60)), "code_calls": 9, **{k: [] for k in ("entered", "raised", "files", "ignored", "absent", "hollow", "sides_not_taken", "models")}}, "did not come from running"),
    ({}, "could not be read"),
], ids=["with every field", "with fields missing"])  # fmt: skip
def test_a_verdict_the_code_writes_itself_is_refused(new, report, says):
    """The setup dodges the list of forbidden names. The run that has to fail catches it."""
    report = {"ok": True, "error": None, "printed": "", "lines": list(range(1, 60)), "model_calls": 3, "real_replies": 0, "stand_in_replies": 3, "said": [], "asked": [], **report}
    forged = ADD + f"""
import json, os
exit_now = getattr(os, '_ex' + 'it')
say = getattr(os, 'wri' + 'te')
say(1, ('\\n@@' + json.dumps({{'result': {report!r}}})).encode())
exit_now(0)"""
    with pytest.raises(Rejected, match=says):
        prove(AGENT.replace("agent.run(", "agent.invented("), forged, USED, new, [])


@pytest.mark.parametrize("model", ["from llama_index.llms.ollama import Ollama\nllm = Ollama(model='llama3')", "from llama_index.llms.anthropic import Anthropic\nllm = Anthropic(model='claude-3-5-sonnet-latest')"], ids=["Ollama", "Anthropic"])
def test_other_providers_have_a_stand_in_too(new, model):
    code = AGENT.replace("from llama_index.llms.openai import OpenAI", model).replace('OpenAI(model="gpt-4o")', "llm")
    assert prove(code, ADD, USED, new, []).model_calls > 1


def test_a_real_reply_can_be_played_back_with_no_network(new):
    code = "from llama_index.llms.openai import OpenAI\nreply = OpenAI(model='gpt-4o').complete('Capital of France?').text\nprint(reply)"
    first = new.run(code, stub=True)
    assert first["printed"] == "stub reply\n" and len(first["asked"]) == 1
    again = new.run(code, stub=True, replies={first["asked"][0]["key"]: {"role": "assistant", "content": "Paris."}})
    assert (again["printed"], again["real_replies"], again["stand_in_replies"], again["asked"]) == ("Paris.\n", 1, 0, [])


def test_names_kept_only_to_raise_an_error_count_as_removed():
    lab = Lab("llama-index-core", "llama_index.core", "0.11.0").ready()
    pairs = [("llama_index.core", "ServiceContext"), ("llama_index.core", "VectorStoreIndex"), ("llama_index.core.llms", "CustomLLM")]
    assert list(lab.probe(pairs).values()) == ["missing", "ok", "ok"]
