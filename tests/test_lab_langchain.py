"""LangChain in the sealed lab. Needs Docker. The first run builds two images."""
import pytest

from putright.libraries import LIBRARIES
from putright.moves import find_move
from putright.proof import Rejected, prove

CHAIN = """from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

chain = ChatPromptTemplate.from_template("Say hello to {name}") | ChatOpenAI(model="gpt-4o")
reply = chain.invoke({"name": "Ann"})"""
AGENT = """from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

@tool
def add(a: int, b: int) -> int:
    \"\"\"Add two numbers.\"\"\"
    return a + b

agent = create_agent(ChatOpenAI(model="gpt-4o"), tools=[add])
result = agent.invoke({"messages": [{"role": "user", "content": "add 1 and 2"}]})"""
REACT = """from langchain_classic.agents import AgentExecutor, create_react_agent
from langchain_core.prompts import PromptTemplate
from langchain_core.tools import tool
from langchain_openai import OpenAI

@tool
def look_up(word: str) -> str:
    \"\"\"Look a word up.\"\"\"
    return word

prompt = PromptTemplate.from_template("Use {tools}.\\nThought: x\\nAction: one of [{tool_names}]\\nAction Input: y\\nFinal Answer: z\\nQuestion: {input}\\n{agent_scratchpad}")
out = AgentExecutor(agent=create_react_agent(OpenAI(), [look_up], prompt), tools=[look_up]).invoke({"input": "hi"})"""
JSON_AGENT = """from langchain_classic.agents import AgentExecutor, create_json_chat_agent
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

@tool
def look_up(word: str) -> str:
    \"\"\"Look a word up.\"\"\"
    return word

prompt = ChatPromptTemplate.from_messages([
    ("system", "Tools: {tools}\\nReply with a JSON blob holding action and action_input. action must be one of {tool_names}"),
    ("human", "{input}"), MessagesPlaceholder("agent_scratchpad"),
])
out = AgentExecutor(agent=create_json_chat_agent(ChatOpenAI(model="gpt-4o"), [look_up], prompt), tools=[look_up]).invoke({"input": "hi"})"""
SHAPE = """from langchain_openai import ChatOpenAI
from pydantic import BaseModel

class Joke(BaseModel):
    setup: str
    score: int

joke = ChatOpenAI(model="gpt-4o").with_structured_output(Joke).invoke("tell me a joke")"""
PARSER = """from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

class Joke(BaseModel):
    setup: str
    score: int

parser = PydanticOutputParser(pydantic_object=Joke)
prompt = ChatPromptTemplate.from_template("Tell a joke.\\n{shape}").partial(shape=parser.get_format_instructions())
joke = (prompt | ChatOpenAI(model="gpt-4o") | parser).invoke({})"""


@pytest.fixture(scope="module")
def old():
    return LIBRARIES["langchain"].lab("0.3.27").ready()


@pytest.fixture(scope="module")
def new():
    return LIBRARIES["langchain"].lab("1.0.0").ready()


@pytest.mark.parametrize(("code", "check"), [
    (CHAIN, "assert reply.content == 'stub reply'"), (AGENT, "assert len(result['messages']) == 4"), (REACT, "assert out['output'] == 'stub reply'"), (JSON_AGENT, "assert out['output'] == 'stub reply'"), (SHAPE, "assert joke.score == 1"), (PARSER, "assert joke.score == 1"),
], ids=["chain", "agent", "text agent", "JSON agent", "structured reply", "output parser"])  # fmt: skip
def test_common_code_runs_with_no_network(new, code, check):
    assert prove(code, "", check, new, []).model_calls >= 1


def test_code_with_nothing_from_the_library_is_refused(new):
    with pytest.raises(Rejected, match="imports nothing"):
        prove("x = 1", "", "assert x", new, [])


@pytest.mark.parametrize(("gone", "home"), [
    (("langchain.schema", "HumanMessage"), "langchain.messages"), (("langchain.chains", "RetrievalQA"), "langchain_classic.chains"), (("langchain.vectorstores", "Chroma"), "langchain_community.vectorstores"),
])  # fmt: skip
def test_moved_names_are_found_without_a_model(old, new, gone, home):
    move = find_move(gone, old, new, "2025-10-17")
    assert move and move.new == (home, gone[1])


def test_a_name_with_no_certain_home_is_handed_over(old, new):
    assert find_move(("langchain.callbacks", "tracing_enabled"), old, new, "2025-10-17") is None
