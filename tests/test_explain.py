"""The words a person reads about a code repair are built from what the lab found. No Docker, no network, no model."""
from types import SimpleNamespace

import pytest

from putright import repair
from putright.explain import cannot_say, sentences, sift, stands_on, what_changed
from putright.lab import LabError
from putright.message import rewritten
from putright.proof import Proof

READ = "create_agent(model, tools, *, system_prompt=None, checkpointer=None)\nclass InMemorySaver"
GONE = [("lib.agents", "AgentExecutor"), ("lib.agents", "create_tools_agent")]


@pytest.mark.parametrize("sentence", [
    "Pass the instructions as `system_prompt`.", "`create_agent` takes the model and the tools directly.", "To keep a chat, give it `checkpointer=InMemorySaver()`.", "You no longer need `AgentExecutor`.",
])  # fmt: skip
def test_a_sentence_that_can_be_checked_is_sent(sentence):
    assert cannot_say(sentence, READ, GONE) == ""


@pytest.mark.parametrize(("sentence", "why"), [
    ("`create_agent` is faster and uses less memory.", "cannot show"),
    ("Your error came from a mismatch in `tools`.", "cannot show"),
    ("The identical questions come from the model, so set `tools`.", "cannot show"),
    ("Use `create_graph_agent` with your tools.", "stands in nothing that was read"),
    ("Set system_message to your prompt.", "stands in nothing that was read"),
    ("The class `InMemorySaver` no longer exists.", "nobody checked that"),
    ("The library now works in another way.", "names nothing from the code"),
    ("`create_agent` stops after 25 steps.", "the number 25"),
    (f"`create_agent` takes {'a model and ' * 20}tools.", "longer than"),
])
def test_a_sentence_that_cannot_be_checked_is_left_out_and_the_desk_is_told(sentence, why):
    kept, out = sift(f"Pass the instructions as `system_prompt`. {sentence}", READ, GONE, 3)
    assert kept == "Pass the instructions as `system_prompt`." and len(out) == 1 and why in out[0]


def test_the_agent_gets_one_sentence():
    kept, out = sift("Pass `tools` by name. Pass `model` first.", READ, GONE)
    assert kept == "Pass `tools` by name." and "one sentence" in out[0]
    assert sentences("Import it from `lib. Agents`. Then run it.") == ["Import it from `lib. Agents`.", "Then run it."]


class Lab:
    package, roots, model, embedder, added = "lib", ("lib",), "Model()", "Embedder()", ()

    def __init__(self, version, has):
        self.version, self.has, self.names = version, has, lambda: {}

    def probe(self, pairs):
        return {p: "ok" if p in self.has or not p[1] else "missing" for p in pairs}

    def read(self, module, name, limit=0):
        if (module, name) not in self.has:
            raise LabError("not there")
        return {"signature": "(model, tools, *, system_prompt=None)"}

    def installs(self, modules):
        return {}


OLD, NEW = Lab("0.3", GONE), Lab("1.0", [("lib.agents", "create_agent")])
CODE = "from lib.agents import create_agent\nreply = create_agent(model, [add], system_prompt='Be brief').invoke('x')\nprint(reply)"
WAS = "```python\nfrom lib.agents import AgentExecutor, create_tools_agent\nAgentExecutor(agent=create_tools_agent(model, [add])).invoke('x')\n```"


def test_what_changed_is_said_from_what_the_lab_tried():
    assert what_changed(GONE, CODE, WAS, OLD, NEW) == "`AgentExecutor` and `create_tools_agent` from `lib.agents` worked on 0.3 and no longer do. The new code uses `create_agent`."
    never = Lab("0.3", [])
    assert what_changed(GONE[:1], CODE, WAS, never, NEW).startswith("`AgentExecutor` from `lib.agents` does not work on 1.0."), "it is not blamed on the release if it did not work before either"
    assert what_changed([("lib.old", "")], CODE, WAS, Lab("0.3", []), NEW).startswith("`lib.old` worked on 0.3 and no longer does.")
    many = [("lib.a", "A"), ("lib.b", "B"), ("lib.c", "C"), ("lib.d", "D")]
    assert "`A` from `lib.a`, `B` from `lib.b` and 2 more" in what_changed(many, CODE, WAS, Lab("0.3", []), NEW)
    assert stands_on(CODE, WAS, NEW) == ["lib.agents:create_agent(model, tools, *, system_prompt=None)"]


def test_the_gate_writes_the_explanation_itself():
    case = repair.Case("How do I give an agent a tool?", WAS, GONE, OLD, NEW, proof=Proof("ran", "1.0", 3, 1, []), read=[READ], reminded=True)
    out = repair.Repaired(code=CODE, check="assert reply", evidence=[], explanation="AgentExecutor was removed because it was slow. Pass your instructions as `system_prompt`.", lost="You can no longer use MagicTools.")
    repair.read_the_words(case, out)
    assert out.explanation == "`AgentExecutor` and `create_tools_agent` from `lib.agents` worked on 0.3 and no longer do. The new code uses `create_agent`. Pass your instructions as `system_prompt`."
    assert out.lost == "" and len(case.proof.not_sent) == 2 and "MagicTools" in case.proof.not_sent[1]
    assert case.proof.stands_on and "because" not in rewritten("lib", "1.0", out.explanation, out.lost, CODE, "1 May 2025")


def test_a_loss_the_agent_owned_up_to_in_a_sentence_that_is_not_sent_is_said_by_the_program():
    case = repair.Case("How?", WAS.replace("AgentExecutor(agent", "AgentExecutor(tools=[add], agent"), GONE, OLD, NEW, proof=Proof("ran", "1.0", 3, 1, []), reminded=True)
    out = repair.Repaired(code="from lib.agents import create_agent\nreply = create_agent(model).invoke('x')\nprint(reply)", check="assert reply", evidence=[], explanation="", lost="Tools are slower now, so they are left out.")
    repair.read_the_words(case, out)
    assert out.lost == "" and case.proof.less == ["the tools"]


def test_only_what_was_read_of_the_new_release_counts():
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        ToolCallPart,
        ToolReturnPart,
    )

    asked = ModelResponse([ToolCallPart("read_source", {"module": "lib", "name": "A", "release": "old"}, "1"), ToolCallPart("read_source", {"module": "lib", "name": "B"}, "2")])
    history = [asked, ModelRequest([ToolReturnPart("read_source", {"source": "class A"}, "1"), ToolReturnPart("read_source", {"source": "class B", "methods": ["go"]}, "2")])]
    assert repair.read_before(history) == ["source class B\nmethods go"]


def test_an_answer_keeps_the_sentences_that_can_be_checked():
    case = repair.Case("How do I give an agent instructions?", "", [], NEW, NEW, proof=Proof("ran", "1.0", 3, 1, []), read=[READ])
    out = repair.Answered(code=CODE, check="assert reply", evidence=[], explanation="Pass them as `system_prompt`. This is the best way.", supply=[])
    repair.read_the_words(case, out)
    assert out.explanation == "Pass them as `system_prompt`." and SimpleNamespace(**case.proof.dict()).not_sent
    out.explanation = "This is the best way."
    repair.read_the_words(case, out)
    assert out.explanation == "This code uses `create_agent`."


MORE = f"{READ}\nresult = await agent.run(user_msg='x')\nKeep the history of up to 15 threads, and stream values."
RAN = "agent = create_agent(model, tools=[add], system_prompt=text, checkpointer=InMemorySaver())"


@pytest.mark.parametrize("sentence", [
    "`create_agent` remembers every earlier conversation.", "`create_agent` keeps your chat history automatically.", "`InMemorySaver` works across restarts.", "`create_agent` now supports your provider.", "Your data stays on your machine with `InMemorySaver`.",
    "Set `history=True`.", "Pass `stream=True` to `create_agent`.", "Pass 5 `tools` to `create_agent`.", "Await `agent.run(...)` now.",
])  # fmt: skip
def test_beside_a_repair_only_what_to_do_is_said(sentence):
    """Every name in these stands in the source. What they say the library does was never tested, and the last one is about a line the code does not have."""
    assert cannot_say(sentence, MORE, GONE, RAN)


@pytest.mark.parametrize("sentence", [
    "Pass the instructions as `system_prompt`.", "Give `create_agent` your model and tools directly.", "Call `create_agent` instead of `AgentExecutor`.", "Pass `checkpointer=InMemorySaver()` to `create_agent`.",
])  # fmt: skip
def test_a_plain_instruction_about_the_code_that_ran_is_sent(sentence):
    assert cannot_say(sentence, MORE, GONE, RAN) == ""
