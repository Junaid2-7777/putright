"""Ragas in the sealed lab. Needs Docker. It asks its model for JSON many times, so it shows that the stand-in keeps to the shape a prompt asks for."""
import pytest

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
