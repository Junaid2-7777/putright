"""A model's reply is read also if a nested part comes as a text that holds JSON. On 26 December 2026 the provider of our second model began to send every verdict on code that way."""
import json

from putright.facts import Stated
from putright.repair import Repaired
from putright.review import ASKED, Marks, weighed
from putright.tie import Parts

POINT = {"point": "one tool", "quote": "tools=[look_up]", "seen": "there is one", "met": True}
FAULT = {"quote": "agent = FunctionAgent(tools=[])", "why": "No tool is attached.", "yes": True}


def verdict(pack) -> dict:
    return {"points": [POINT], **{name: pack({"yes": False}) for name in ASKED}, "fails_in_use": pack(FAULT), "verdict": "improve"}


def test_a_verdict_in_packed_parts_says_the_same_as_a_plain_one():
    plain = Marks.model_validate_json(json.dumps(verdict(lambda part: part)))
    assert Marks.model_validate_json(json.dumps(verdict(json.dumps))) == plain
    assert Marks.model_validate_json(json.dumps(verdict(json.dumps) | {"points": json.dumps([POINT])})) == plain
    assert Marks.model_validate_json(json.dumps(verdict(json.dumps) | {"points": [json.dumps(POINT)]})) == plain
    assert weighed(plain, "tools=[look_up]", "agent = FunctionAgent(tools=[])").does_the_job == "no"


def test_a_field_that_holds_a_text_keeps_it_also_if_it_looks_like_json():
    given = {"code": '{"a": 1}', "check": "[1]", "explanation": "x", "evidence": '["json:loads"]', "supply": '[{"name": "llm", "how": "{}"}]'}
    found = Repaired.model_validate_json(json.dumps(given))
    assert found.code == '{"a": 1}' and found.check == "[1]" and found.evidence == ["json:loads"] and found.supply[0].how == "{}"


def test_the_replies_about_pages_are_read_that_way_too():
    assert Stated.model_validate({"answer": "[See below] 200 pulls", "because": "[3, 4]"}).because == [3, 4]
    assert Parts.model_validate({"facts": '[{"said": "200 pulls", "because": [1]}]'}).facts[0].because == [1]


def test_what_is_no_json_is_refused_as_before():
    try:
        Marks.model_validate(verdict(json.dumps) | {"made_up": "{yes: false"})
    except ValueError as error:
        assert "made_up" in str(error)
    else:
        raise AssertionError("a broken part went through")
