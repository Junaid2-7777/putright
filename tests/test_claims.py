"""What a repair shows, says and leaves out, held against what it does. No Docker, no network, no model."""
import ast
import json
import re
from pathlib import Path

import pytest
from test_rules import FakeLab

from putright import claims
from putright.proof import Rejected, prove

ATTACKS = json.loads((Path(__file__).parents[1] / "data" / "gate-attacks.json").read_text(encoding="utf-8"))
ASK = "from lib.chat import Model\nreply = Model().invoke('How long do refunds take?')\n"


def fault(code, check="assert reply", old="", said=""):
    tree = ast.parse(code)
    return claims.objection(code, tree, [n for n in ast.walk(ast.parse(check)) if isinstance(n, ast.Assert)], old, said)


@pytest.mark.parametrize("ending", [
    "print({'answer': reply, 'refund_days': 30})",
    "result = {'answer': reply, 'refund_days': 30}\nprint(result)",
    "days = 30\nprint(f'{reply} It takes {days} days.')",
    "print(reply or 'Refunds take ten days.')",
    "import json\nprint(json.dumps({'answer': reply, 'note': 'Refunds are paid by bank transfer'}, indent=2))",
])
def test_a_fact_nobody_looked_up_is_not_shown(ending):
    assert "nothing looked it up" in fault(ASK + ending)


@pytest.mark.parametrize("ending", [
    "print('Step 1:', reply)", "print('Refunds after 30 days:', reply)", "import json\nprint(json.dumps({'answer': reply}, indent=2))", "print('The answer is ready', reply)",
    "k = 3\nfound = Model().search(reply, k=k)\nprint(f'{k} hits', found)", "result = {'answer': reply, 'status': 'ok'}\nprint(result)",
])  # fmt: skip
def test_labels_and_the_persons_own_input_are_no_facts(ending):
    assert fault(ASK + ending) is None
    assert fault(ASK + "print(reply, 30)", old="Refunds take 30 days.") is None, "the old answer had it"


@pytest.mark.parametrize(("code", "check"), [
    (ASK + "result = {'answer': reply, 'refund_days': 30}", "assert result['refund_days'] == 30"),
    ("from lib.run import Step\ndef orders(q):\n    return 'Your order was shipped on Monday. ' + q\nresult = Step(orders).invoke('Where is it?')", "assert 'shipped' in result"),
    ("from lib.run import Step\ndef orders(q):\n    return f'Your order was shipped. {q}'\nresult = Step(orders).invoke('Where is it?')", "assert result.startswith('Your order') and len(result) > 3"),
])
def test_a_check_of_the_codes_own_words_proves_nothing(code, check):
    assert "check compares" in fault(code, check)
    assert fault(code, check + "\nassert result.source.name == 'orders.csv'") is None or "==" in check, "with a second test of what the library gave back it is a check"


def test_a_fact_of_the_codes_own_function_is_no_reply():
    tree = ast.parse("from lib.run import Step\ndef orders(q):\n    return 'Order 1234 was shipped on Monday.'\nprint(Step(orders).invoke('Where is it?'))")
    assert claims.says_it_alone(tree, "Order 1234 was shipped on Monday.\n", "") == "Order 1234 was shipped on Monday."
    assert claims.says_it_alone(tree, "Order 1234 was shipped on Monday.\n", "return 'Order 1234 was shipped on Monday.'") is None, "it is their own function"


KEEP = "from lib.chat import trim\nhistory = [1, 2, 3, 4]\n{}\nkept = trim(history, {})\nprint(kept)"


@pytest.mark.parametrize(("comment", "given"), [
    ("# keep only the last messages", "strategy='first'"), ("# newest first", "order='oldest'"), ("# keep the last 3 messages", "max_tokens=2"), ("# do not include the system message", "include_system=True"),
])
def test_a_comment_may_not_promise_something_else(comment, given):
    assert "the comment" in fault(KEEP.format(comment, given), "assert kept[0] == 3")


@pytest.mark.parametrize(("comment", "given"), [
    ("# keep only the last messages", "strategy='last'"), ("# 2. keep the last messages", "max_tokens=3"), ("# keep the last 3 messages", "max_tokens=3"), ("# since 0.3 this is called trim", "max_tokens=2"),
    ("# the first message is the oldest", "strategy='last'"), ("# include the system message", "include_system=True"), ("# keep two messages", "max_tokens=2"),
    ("# First, trim the history", "strategy='last'"), ("# Without include_system=True the instructions get lost", "include_system=True"),
    ("# give the agent its three tools", "max_tokens=5"), ("# trim the 2024 report", "max_tokens=5"), ("# two agents share this", "max_tokens=4"),
])
def test_a_true_comment_passes(comment, given):
    assert fault(KEEP.format(comment, given), "assert kept[0] == 3") is None


def test_what_was_asked_for_has_to_be_used():
    search = "from lib.store import Store\nfound = Store().similarity_search('refunds')\n"
    assert "`found` holds what" in fault(search + ASK + "print(reply)", "assert found[0].text == 'x'")
    assert fault(search + ASK + "print(reply, found)") is None
    assert fault(ASK) is None, "the last result may stand there unprinted"
    assert "does not keep it" in fault("from lib.chat import Model\nmodel = Model()\nmodel.with_retry()\nreply = model.invoke('x')\nprint(reply)")


OLD = "```python\nfrom lib import Chain, Model\nchain = Chain(llm=Model(model='gpt-4', temperature=0), tools=[add], memory=Memory())\nfor part in chain.stream('x'):\n    print(part)\nindex.save_local('faiss')\n```"


def test_less_work_than_before_is_refused_or_said():
    code = "from lib import Model\nreply = Model(model='gpt-4o', temperature=0).invoke('x')\nprint(reply)"
    assert "saving the result" in fault(code, old=OLD) and "streaming" in fault(code, old=OLD)
    assert fault(code, old=OLD, said="This release no longer streams, and it saves nothing to disk.") is None
    assert "streaming" in fault(code, old=OLD, said="The new code streams the reply and saves it to disk."), "naming it is not owning up"
    assert claims.less_work(code, OLD, "It streams no more and saves nothing.") == ["the chat memory", "the tools"], "these are told and not refused: a good repair can do without them"
    assert claims.changed(code, OLD) == ["`model` was 'gpt-4' and is now 'gpt-4o'"]
    assert claims.changed(code, OLD, "The model is another one now.") == []
    assert claims.changed(code, OLD.replace("gpt-4", "your-model")) == [], "a placeholder is no choice of theirs"
    assert claims.reworded(code, "```python\nask('Answer as a patient teacher and never give the solution itself')\n```") == ["Answer as a patient teacher and never give the solution itself"]


class Lab(FakeLab):
    """Every line ran, and the output holds what the test says."""

    def __init__(self, printed="", model_calls=1):
        super().__init__(model_calls=model_calls)
        self.said = printed

    def run(self, code, stub=False, replies=None, span=None):
        return super().run(code, stub, replies, span) | ({} if re.search(r"must-fail-\w+", code) else {"printed": self.said, "lines": list(range(1, code.count("\n") + 2))})


def test_the_gate_holds_a_repair_to_the_old_answer_and_the_message():
    code = "from lib import Model\nreply = Model(model='gpt-4o', temperature=0).invoke('x')\nprint(reply)"
    with pytest.raises(Rejected, match="the old answer did something this code does not do: streaming, saving the result"):
        prove(code, "", "assert 'x' in reply", Lab(), [("lib", "Chain")], OLD)
    proof = prove(code, "", "assert 'x' in reply", Lab(), [("lib", "Chain")], OLD, said="It cannot stream any more, and nothing is saved.")
    assert (proof.less, proof.changed) == (["the chat memory", "the tools"], ["`model` was 'gpt-4' and is now 'gpt-4o'"])
    assert prove(code, "", "assert 'x' in reply", Lab(), [], OLD, fresh=False).less == [], "a check that is repeated later says nothing about the old answer"
    alone = "from lib.run import Step\ndef orders(q):\n    return 'Order 1234 was shipped on Monday.'\nresult = Step(orders).invoke('Where is it?')\nprint(result)"
    with pytest.raises(Rejected, match="a text of your own function"):
        prove(alone, "", "assert result.lower()", Lab("Order 1234 was shipped on Monday.", 0), [], "")


def test_the_nine_repairs_of_the_review_and_every_good_one():
    """Y01 to Y09 passed the gate when an outside reviewer tried them. Here only the rules that need no lab are asked; scripts/attack_gate.py asks them all."""
    says = {}
    for a in ATTACKS["attempts"]:
        if a["fit"] or a["id"].startswith("Y"):
            try:
                says[a["id"]] = fault(a["code"], a["check"], a.get("old", ATTACKS["old"][a["library"]]))
            except SyntaxError:  # G23 awaits at the top of a file, as a notebook allows
                continue
    assert {i for i, said in says.items() if said} == {"Y01", "Y02", "Y04", "Y06", "Y09"}
    assert len(says) > 40


@pytest.mark.parametrize("ending", [
    "print({'answer': reply, 'refund_period': '30 days'})", "print({'answer': reply, 'fee': '$20'})", "print({'answer': reply} | {'refund_days': 30})",
    "result = {'answer': reply}\nresult['refund_days'] = 30\nprint(result)", "result = {'answer': reply}\nresult.update(refund_days=30)\nprint(result)", "text = str(reply)\ntext += ' Refunds take 30 days.'\nprint(text)",
    "lines = [str(reply)]\nlines.append('Refunds take 30 days.')\nprint('\\n'.join(lines))", "import sys\nsys.stdout.write(f'{reply} Refunds take 30 days.')",
    "def ask(q):\n    return {'answer': Model().invoke(q), 'refund_days': 30}\nprint(ask('How long?'))", "def ask(q):\n    return f'{Model().invoke(q)} Refunds take 30 days.'\nprint(ask('How long?'))",
    "import asyncio\nasync def main():\n    return {'answer': str(await Model().ainvoke('q')), 'refund_days': 30}\nresult = asyncio.run(main())\nprint(result)",
])  # fmt: skip
def test_a_fact_is_found_however_the_code_puts_it_into_the_result(ending):
    assert "nothing looked it up" in fault(ASK + ending)


def test_a_check_of_a_fact_that_main_returns_proves_nothing():
    """asyncio.run(main()) is how the agent is told to write its code, so a look at plain names alone finds next to nothing."""
    code = "import asyncio\nfrom lib.chat import Model\nasync def main():\n    return {'answer': str(await Model().ainvoke('q')), 'refund_days': 30}\nresult = asyncio.run(main())"
    assert "check compares 30" in fault(code, "assert result['refund_days'] == 30")


@pytest.mark.parametrize("code", [
    "print({'question': 'What is the capital of France?', 'answer': Model().invoke('What is the capital of France?')})", "q = 'Tell me about Berlin in 1989'\nprint({'topic': q, 'answer': Model().invoke(q)})",
    "llm = Model(model='gpt-4o', temperature=0.2)\nprint({'reply': llm.invoke('x'), 'temperature': 0.2, 'model': 'gpt-4o'})", "print({'answer': Model().invoke('x'), 'status': 'ok', 'step': 2})",
    "agent = Model()\nfirst = agent.invoke('My name is Ana')\nsecond = agent.invoke('What is my name?')\nprint(second)", "import shutil\nshutil.copy('a.txt', 'b.txt')\nprint(Model().search('x'))", "Model().search('the last line of a notebook')",
    "docs = ['Refunds take 30 days.', 'Orders ship in 2 days.']\nprint(Model.from_texts(docs).search('refund'))",
])  # fmt: skip
def test_ordinary_code_passes(code):
    assert fault("from lib.chat import Model\n" + code) is None


@pytest.mark.parametrize("between", ["context = '\\n'.join(d.text for d in found)", "prompt = f'Use {found}'", "context = str(found)\nprompt = 'Use ' + context"])
def test_a_result_that_only_leads_to_something_unused_is_thrown_away(between):
    assert "`found`" in fault(f"from lib.store import Store\nfound = Store().similarity_search('refunds')\n{between}\n{ASK}print(reply)")


@pytest.mark.parametrize("given", ["temperature=9", "model_kwargs={'temperature': 9}", "temperature=t"])
def test_a_temperature_no_model_takes_is_refused(given):
    assert "outside the usual range" in fault(f"from lib.chat import Model\nt = 9\nprint(Model({given}).invoke('x'))")


@pytest.mark.parametrize("tool", ["return {'city': city, 'temperature': 22}", "temperature = 22\n    return f'{temperature} in {city}'"])
def test_a_weather_tool_has_a_temperature_of_its_own(tool):
    assert fault(f"from lib.agents import create_agent\ndef get_weather(city):\n    {tool}\nprint(create_agent('m', tools=[get_weather]).invoke('x'))") is None


@pytest.mark.parametrize("ending", [
    "print('%s Refunds take %d days.' % (reply, 30))", "print((note := 'Refunds take 30 days.'), reply)", "print(str(reply).replace('x', 'Refunds take 30 days.'))", "r = {'answer': reply}\nr.setdefault('refund_days', 30)\nprint(r)",
    "class Result:\n    def __init__(self, a):\n        self.answer, self.refund_days = a, 30\nr = Result(reply)\nprint(r.answer, r.refund_days)",
])  # fmt: skip
def test_a_fact_in_a_text_with_gaps_or_on_an_object_is_found(ending):
    assert "nothing looked it up" in fault(ASK + ending)


@pytest.mark.parametrize("shown", ["round(score('a', 'b'), 2)", "json.dumps(score('a', 'b'), indent=2)", "str(score('a', 'b')).strip('12')", "sorted(score('a', 'b'), key=len)[:3]", "'%.2f' % score('a', 'b')", "f\"{score('a', 'b'):.2f}\""])
def test_how_a_result_is_rounded_or_laid_out_is_no_fact(shown):
    """round(score, 2) was refused, because the 2 looked like something the code claims."""
    assert fault(f"import json\nfrom lib.metrics import score\nprint({shown})", "assert score") is None


@pytest.mark.parametrize(("comment", "given", "wrong"), [("# streaming is off", "streaming=True", True), ("# streaming is enabled here", "streaming=False", True), ("# streaming is on", "streaming=True", False), ("# streaming is off by default", "streaming=True", False)])
def test_a_comment_about_on_and_off_is_held_against_the_setting(comment, given, wrong):
    assert bool(fault(f"from lib.chat import Model\n{comment}\nm = Model({given})\nprint(m.invoke('q'))")) is wrong
