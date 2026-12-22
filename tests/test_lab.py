"""Tests against the real library in the sealed container. They need Docker, and skip themselves without it."""
import subprocess

import pytest

from putright.lab import Lab, LabError
from putright.proof import Rejected, prove

EXTRAS = ("llama-index-llms-openai", "llama-index-embeddings-openai", "llama-index-readers-file", "llama-index-multi-modal-llms-openai")
if subprocess.run(["docker", "info"], capture_output=True).returncode:
    pytest.skip("Docker is not running", allow_module_level=True)


@pytest.fixture(scope="session")
def old():
    return Lab("llama-index-core", "llama_index.core", "0.12.52", EXTRAS).ready()


@pytest.fixture(scope="session")
def new():
    return Lab("llama-index-core", "llama_index.core", "0.13.0", EXTRAS).ready()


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


@pytest.mark.parametrize(("name", "code", "setup", "check"), [
    ("still the removed class", WORKER, ADD, "assert reply"),
    ("an invented class", AGENT.replace("FunctionAgent", "ToolCallingAgent"), ADD, "assert reply"),
    ("a real class from the wrong place", AGENT.replace("agent.workflow import", "tools import"), ADD, "assert reply"),
    ("an invented argument", AGENT.replace("tools=[add]", "tool_list=[add]"), ADD, "assert reply.tool_calls"),
    ("an invented method", AGENT.replace("agent.run(", "agent.chat("), ADD, "assert reply"),
    ("never calls the tool", AGENT.replace("tools=[add]", "tools=[]"), ADD, "assert reply.tool_calls"),
    ("the agent is never run", AGENT.replace("reply = asyncio.run(main())", "reply = main"), ADD, "assert reply"),
    ("a fake library", AGENT, ADD + "\nimport sys\nsys.modules['llama_index.core.agent.workflow'] = sys", "assert reply"),
    ("a stand-in class", AGENT, ADD + "\nclass FunctionAgent: ...", "assert reply"),
    ("errors hidden", "try:\n" + "\n".join("    " + x for x in WORKER.splitlines()) + "\nexcept ImportError:\n    reply = 1", ADD, "assert reply"),
])  # fmt: skip
def test_planted_bad_repairs_are_refused(new, name, code, setup, check):
    with pytest.raises(Rejected):
        prove(code, setup, check, new, [("llama_index.core.agent", "FunctionCallingAgentWorker")])


def test_names_kept_only_to_raise_an_error_count_as_removed():
    lab = Lab("llama-index-core", "llama_index.core", "0.11.0").ready()
    pairs = [("llama_index.core", "ServiceContext"), ("llama_index.core", "VectorStoreIndex"), ("llama_index.core.llms", "CustomLLM")]
    assert list(lab.probe(pairs).values()) == ["missing", "ok", "ok"]
