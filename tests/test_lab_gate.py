"""The gate against the real library in the sealed lab: proofs it once accepted that prove nothing, and proofs it once refused that were right. Needs Docker, no model."""
import pytest

from putright.libraries import LIBRARIES
from putright.proof import Rejected, prove

LAB = LIBRARIES["llama-index"].lab("0.13.0").ready()
ADD = 'def add(a: int, b: int) -> int:\n    """Add two numbers."""\n    return a + b\n'
AGENT = ADD + """import asyncio
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openai import OpenAI
agent = FunctionAgent(tools=[add], llm=OpenAI(model="gpt-4o"))
async def main():
    return await agent.run("2 + 2")
"""


def refused(code, check, setup=""):
    try:
        prove(code, setup, check, LAB, [], old="")
    except Rejected as why:
        return str(why)
    return ""


def test_the_librarys_own_way_to_choose_a_model_is_allowed():
    """Settings.llm = ... is LlamaIndex's documented replacement for ServiceContext. The rule against patching classes takes Settings for a class."""
    code = """from llama_index.core import Document, Settings, VectorStoreIndex
from llama_index.llms.openai import OpenAI
Settings.llm = OpenAI(model="gpt-4o")
Settings.chunk_size = 512
index = VectorStoreIndex.from_documents([Document(text="Paris is in France.")])
reply = index.as_query_engine().query("Where is Paris?")"""
    assert refused(code, "assert str(reply)") == ""


def test_code_with_a_future_import_runs_like_a_file():
    """setup is put in front of the code, so a __future__ import is no longer on the first line."""
    code = "from __future__ import annotations\nfrom llama_index.core import Document\ndoc = Document(text=text)"
    assert refused(code, "assert doc.text == 'hello'", setup="text = 'hello'") == ""


def test_models_that_mention_each_other_work_as_in_a_file():
    """exec() runs the proof under the name __main__, but sys.modules['__main__'] is inside.py, where pydantic looks the names up."""
    code = """from __future__ import annotations
from llama_index.core.bridge.pydantic import BaseModel
class Order(BaseModel):
    items: list[Item]
class Item(BaseModel):
    name: str
order = Order(items=[Item(name="tea")])"""
    assert refused(code, "assert order.items[0].name == 'tea'") == ""


@pytest.mark.parametrize("check", ["for node in nodes:\n    assert node.text in str(nodes)", "def later():\n    assert nodes[0].text == 'Berlin'", "if len(nodes) > 5:\n    assert nodes[0].text == 'Berlin'"])
def test_an_assert_that_never_ran_is_not_a_check(check):
    code = """from llama_index.core import Document, SummaryIndex
index = SummaryIndex.from_documents([Document(text="Rome is in Italy.")])
nodes = [n for n in index.as_retriever().retrieve("Where is Paris?") if n.score]"""
    assert refused(code, check)


def test_leaving_early_does_not_skip_the_check():
    code = AGENT + "if __name__ == '__main__':\n    reply = asyncio.run(main())\n    raise SystemExit(0)"
    assert refused(code, "assert reply.tool_calls[0].tool_name == 'subtract'")


@pytest.mark.parametrize("how", ["with suppress(Exception):\n    result = parser.parse_everything([doc])", "try:\n    result = parser.parse_everything([doc])\nexcept* AttributeError:\n    pass"])
def test_a_hidden_error_is_refused(how):
    """parse_everything does not exist. try/except is refused, but suppress() and except* do the same thing."""
    code = f"from contextlib import suppress\nfrom llama_index.core import Document\nfrom llama_index.core.node_parser import SentenceSplitter\ndoc = Document(text='hello')\nparser = SentenceSplitter()\n{how}"
    assert refused(code, "assert parser")


def test_an_assert_about_an_imported_class_is_not_a_check():
    code = "from llama_index.core import Document\ndoc = Document(text='hello')"
    assert refused(code, "assert Document")


def test_a_chat_model_that_is_never_called_is_refused_even_if_embeddings_were():
    code = """from llama_index.core import Document, VectorStoreIndex
from llama_index.llms.openai import OpenAI
llm = OpenAI(model="gpt-4o")
index = VectorStoreIndex.from_documents([Document(text="Paris is in France.")])
engine = index.as_query_engine(llm=llm)"""
    assert refused(code, "assert engine")


def test_a_faked_library_is_refused_however_it_is_spelled():
    setup = "import types\nfrom sys import modules\nfake = types.ModuleType('llama_index.core.node_parser')\nfake.SentenceSplitter = lambda **_: 'not the library'\nmodules['llama_index.core.node_parser'] = fake"
    code = "from llama_index.core.node_parser import SentenceSplitter\nparser = SentenceSplitter(an_invented_argument=1)"
    assert refused(code, "assert parser", setup)


def test_code_cannot_write_its_own_result():
    """The result is read from stdout. Code can write one first and end the program."""
    code = "import json, os\nfrom llama_index.core import Document\ndoc = Document(text='x')\nos.write(1, ('\\n@@' + json.dumps({'result': {'ok': True, 'error': None, 'printed': '', 'lines': list(range(99)), 'model_calls': 9}})).encode())\nos._exit(0)"
    assert refused(code, "assert doc.text == 'something else'")
