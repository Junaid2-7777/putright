"""Ragas in the sealed lab. Needs Docker. It asks its model for JSON many times, so it shows that the stand-in keeps to the shape a prompt asks for."""
import pytest

from putright.calls import compare
from putright.libraries import LIBRARIES
from putright.proof import prove

SCORES = """from datasets import Dataset
from ragas import evaluate
from ragas.metrics import faithfulness

rows = Dataset.from_dict({"question": ["What is x?"], "answer": ["x is one."], "contexts": [["x is one."]]})
scores = evaluate(rows, metrics=[faithfulness]).to_pandas()"""


@pytest.fixture(scope="module")
def new():
    return LIBRARIES["ragas"].lab("0.2.0").ready()


def test_an_evaluation_runs_to_its_end(new):
    assert prove(SCORES, "", "assert 0 <= scores['faithfulness'][0] <= 1", new, []).model_calls >= 2


def test_a_class_that_moved_and_changed_is_not_mended_by_its_import(new):
    """The bot's answers from July 2024 call from_langchain(generator_llm=..., critic_llm=...). Release 0.2.0 takes one model."""
    old = "from ragas.testset.generator import TestsetGenerator\nmaker = TestsetGenerator.from_langchain(generator_llm=a, critic_llm=b, embeddings=c)\nmaker.generate_with_langchain_docs(docs, test_size=5)"
    found = compare(old, old.replace("ragas.testset.generator", "ragas.testset"), LIBRARIES["ragas"].lab("0.1.21").ready(), new)
    assert len(found.broke) == 2 and found.never == [] and "`TestsetGenerator.from_langchain()` on line 2" in found.broke[0] and "`test_size`" in found.broke[1]
