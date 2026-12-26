"""Real answers mix a fact from the page with advice. Only the fact is tested, and only the fact is corrected."""
import asyncio
import json

import pytest

from putright import facts, tie
from putright.fact_gate import Names, bears, narrower, unchecked
from putright.pages import Pages

ROW = "Limits: Feature: Worker size. Workers Free: 3 MB. Workers Paid: 10 MB."
NAMES = Names(plans=("Workers Free", "Workers Paid"), paid=("Workers Paid",))
QUESTION = "My deploy fails. What now?"
ANSWER = "Your bundle is too big for the **3 MiB limit**, so try to drop some packages, see https://a.example/tips. I would also turn the source maps off."


@pytest.mark.parametrize(("said", "line", "held"), [
    ("Your bundle is too big for the 3 MiB limit", ROW, True),
    ("the ~3000 KB size limit", ROW, True),
    ("the 1MB size limit", ROW, False),
    ("Workers have a memory limit of 128MB", "Limits: Feature: Memory. Workers Free: 128 MB. Workers Paid: 128 MB.", True),
    ("the limit was raised in October 2025", ROW, False),
    ("Queues are only available on the Workers Paid plan", "Pricing: Queues are only available on the Workers Paid plan.", True),
    ("source maps are slow", ROW, False),
    ("there is a limitation of 3mbyte worker script", ROW, True),
    ("a size limit of 3MB on behalf of one incoming request", ROW, True),
    ("each value can be up to 25MB", "KV: Values of up to 25 MiB", True),
])  # fmt: skip
def test_a_part_is_tied_to_a_line_only_if_the_line_has_its_figures(said, line, held):
    assert bears(said, [line], "", NAMES) is held


@pytest.fixture
def two(tmp_path):
    for day, size in (("2025-01-01", "3 MB"), ("2026-01-01", "64 MB"), ("2026-02-01", "3 MB, counted after compression")):
        (tmp_path / day).mkdir()
        (tmp_path / day / "limits.md").write_text(f"# Limits\n\nA Worker on the Workers Free plan can have a size of {size}.\n\nThere are six connections.\n", encoding="utf-8")
    return [Pages("Workers", tmp_path, day) for day in ("2025-01-01", "2026-01-01", "2026-02-01")]


def model(monkeypatch, *found, rest="advice about packages"):
    asked = []

    async def ask(name, rules, prompt, kind, model_name):
        asked.append(prompt)
        return tie.Parts(facts=[tie.Part(**f) for f in found], rest=rest) if kind is tie.Parts else tie.Found(problem="The lines say nothing about packages.", everything_is_said=False)

    monkeypatch.setattr(tie, "_ask", ask)
    return asked


def second(monkeypatch, supported=True, problem=""):
    """The second model's look at an answer that is about to be kept."""
    asked = []

    async def mark(question, answer, pages, because):
        asked.append((question, answer, because))
        return facts.Marks(supported=supported, problem=problem, answers_it=True)

    monkeypatch.setattr(facts, "mark", mark)
    return asked


def test_advice_around_a_fact_does_not_hide_the_fact(monkeypatch, two):
    model(monkeypatch, {"said": "too big for the 3 MiB limit", "because": [0]}, {"said": "words it never said", "because": [0]}, {"said": "turn the source maps off", "because": [1]})
    found = asyncio.run(tie.reading(QUESTION, ANSWER, two[0]))
    assert found["standing"] == tie.FINE and [p["said"] for p in found["parts"]] == ["too big for the 3 MiB limit"] and found["rest"] == "advice about packages"
    assert [x["text"] for x in found["lines"]] == ["A Worker on the Workers Free plan can have a size of 3 MB."]


def test_an_answer_with_no_fact_of_the_page_stays_open(monkeypatch, two):
    model(monkeypatch)
    assert asyncio.run(tie.reading(QUESTION, ANSWER, two[0]))["standing"] == tie.UNSURE


def test_only_the_part_that_broke_is_corrected(monkeypatch, two):
    seen = {}

    async def state(question, pages, watch, old, gone, note, was_wrong, only_part, *_):
        seen.update(old=old, only_part=only_part)
        lines = [{"page": s.page, "under": s.under, "text": s.text} for s in pages.statements()[:1]]
        return facts.Said(facts.Stated(answer="A Worker on the Workers Free plan can now have 64 MB.", because=[0], changed="The size went up."), lines, None, [], 1, 1)

    async def no(*_):
        return ""

    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "nothing_changes", no)
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in two[0].statements()[:1]]
    check = {"lines": old, "standing": tie.FINE, "why": "", "parts": [{"said": "too big for the **3 MiB limit**", "standing": tie.FINE, "lines": old}], "rest": "advice"}
    answer = {"question": QUESTION, "body": ANSWER, "original_body": None}
    model(monkeypatch, {"said": "too big for the 3 MiB limit", "against": [0]})
    row = asyncio.run(facts.correct(answer, check, old, two[1], "1 May 2025", "1 January 2026"))
    assert seen == {"old": "too big for the **3 MiB limit**", "only_part": True} and row["proof"]["part"] == "too big for the **3 MiB limit**"
    assert 'I told you, in part: "too big for the 3 MiB limit." That is out of date, and I am sorry.' in row["message"] and "source maps" not in row["message"] and "a.example" not in row["message"]
    json.dumps(row)


def test_a_page_written_anew_breaks_nothing(monkeypatch, two):
    """The line has other words now and still says it. No agent is needed for that, and nobody hears of it."""
    async def never(*_, **__):
        raise AssertionError("the agent was called")

    monkeypatch.setattr(facts, "state", never)
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in two[0].statements()[:1]]
    check = {"lines": old, "standing": tie.FINE, "why": "", "parts": [{"said": "too big for the 3 MiB limit", "standing": tie.FINE, "lines": old}], "rest": ""}
    model(monkeypatch, {"said": "too big for the 3 MiB limit", "because": [0]})
    asked = second(monkeypatch)
    row = asyncio.run(facts.correct({"question": QUESTION, "body": ANSWER, "original_body": None}, check, old, two[2], "1 May 2025", "1 February 2026"))
    assert row["status"] == "repaired" and row["proof"]["still_true"] and "compression" in row["proof"]["lines"][0]["text"]
    assert asked[0][2] == [0] and row["proof"]["marks"]["supported"]
    assert "Only this part of the answer was checked: " in row["message"] and "in this answer with" not in row["message"]  # it holds advice that nobody checked
    assert facts.answer_in(row["message"]) == ANSWER


TRIAL_BODY = "The free trial ends after 30 days, or sooner once the $5 trial credit runs out. The Free plan includes $1 of usage credit each month."


@pytest.fixture
def trial(tmp_path):
    """One line gives both amounts. Then there is a line for each, and then one of the two is another."""
    texts = {"2026-10-01": "After 30 days pass or $5 is spent, the trial reverts to the Free plan, which provides $1 of free credit each month.",
             "2026-11-01": "The trial ends after 30 days or when its credit of $5 is spent.\n\nThe Free plan includes $1 of usage credit each month.",
             "2026-12-01": "The trial ends after 30 days or when its credit of $5 is spent.\n\nThe Free plan includes $5 of usage credit each month."}  # fmt: skip
    for day, text in texts.items():
        (tmp_path / day).mkdir()
        (tmp_path / day / "plans.md").write_text(f"# Plans\n\n{text}\n", encoding="utf-8")
    pages = [Pages("Rail", tmp_path, day) for day in texts]
    lines = [{"page": s.page, "under": s.under, "text": s.text} for s in pages[0].statements()]
    said = "The free trial ends after 30 days, or sooner once the $5 trial credit runs out."
    return pages, {"lines": lines, "standing": tie.FINE, "why": "", "parts": [{"said": said, "standing": tie.FINE, "lines": lines}], "rest": "", "unchecked": []}


def reads_both(monkeypatch):
    """The model finds each of the two sentences on the line that has its words."""
    asked = []

    async def ask(name, rules, prompt, kind, model_name):
        asked.append(prompt)
        told = prompt.split("<answer>")[1].split("</answer>")[0]
        facts_found = [tie.Part(said=x, because=[i]) for i, x in enumerate(TRIAL_BODY.replace("out. ", "out.|").split("|")) if x in told]
        return tie.Parts(facts=facts_found, rest="")

    monkeypatch.setattr(tie, "_ask", ask)
    return asked


def test_an_amount_beside_the_checked_part_is_watched_once_its_line_is_gone(monkeypatch, trial):
    """It stood on the same line as the part, so nobody had named it as missing. The new page gives it on a line of its own, and that one has to be watched."""
    async def never(*_, **__):
        raise AssertionError("the agent was called")

    pages, check = trial
    monkeypatch.setattr(facts, "state", never)
    reads_both(monkeypatch)
    second(monkeypatch)
    row = asyncio.run(facts.correct({"question": "What happens after the trial?", "body": TRIAL_BODY, "original_body": None}, check, check["lines"], pages[1], "1 October 2026", "1 November 2026"))
    assert row["proof"]["still_true"] and not row["proof"]["unchecked"]
    assert [p["said"].split()[1] for p in row["proof"]["parts"]] == ["Free", "free"] and any("$1 of usage" in x["text"] for x in row["proof"]["watched"])


def test_an_amount_beside_the_checked_part_is_corrected_if_no_page_gives_it_any_more(monkeypatch, trial):
    """Seen in a run on real answers: "the trial ends after 30 days" was confirmed, and "$1 of usage credit" stayed in the same answer after it had become $5."""
    seen = {}

    async def state(question, pages, watch, old, gone, note, was_wrong, only_part, *_):
        seen.update(old=old, only_part=only_part)
        lines = [{"page": s.page, "under": s.under, "text": s.text} for s in pages.statements()[1:]]
        return facts.Said(facts.Stated(answer="The Free plan now includes $5 of usage credit each month.", because=[1], changed="The credit went up."), lines, None, [], 1, 1)

    async def no(*_):
        return ""

    pages, check = trial
    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "nothing_changes", no)
    reads_both(monkeypatch)
    second(monkeypatch)
    row = asyncio.run(facts.correct({"question": "What happens after the trial?", "body": TRIAL_BODY, "original_body": None}, check, check["lines"], pages[2], "1 October 2026", "1 December 2026"))
    assert seen == {"old": "The Free plan includes $1 of usage credit each month.", "only_part": True}
    assert not row["proof"]["still_true"] and 'in part: "The Free plan includes $1 of usage credit each month." That is out of date' in row["message"] and "$5 of usage credit" in row["message"]
    assert "30 days" not in row["message"].split("The page, as it stood")[0] and len(row["proof"]["parts"]) == 2  # the part that still holds stays watched, and nobody is told that it changed


def test_an_answer_that_is_all_facts_is_kept_if_the_new_page_still_says_them(monkeypatch, two):
    """The agent looks at the question, and gave up on "which hosts can do this?" although the price in the answer still stood."""
    async def never(*_, **__):
        raise AssertionError("the agent was called")

    monkeypatch.setattr(facts, "state", never)
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in two[0].statements()[:1]]
    check = {"lines": old, "standing": tie.FINE, "why": "", "parts": [{"said": "The limit is 3 MB.", "standing": tie.FINE, "lines": old}], "rest": ""}
    model(monkeypatch, {"said": "The limit is 3 MB.", "because": [0]})
    second(monkeypatch)
    row = asyncio.run(facts.correct({"question": QUESTION, "body": "The limit is 3 MB.", "original_body": None}, check, old, two[2], "1 May 2025", "1 February 2026"))
    assert row["proof"]["still_true"] and "part" not in row["proof"] and row["message"].startswith("The limit is 3 MB.")


def test_nobody_is_told_that_it_was_wrong_if_no_page_of_that_day_says_so():
    said = facts.Said(facts.Stated(answer="It is 3 MB.", because=[1], changed="The page gives 3 MB for each file."), [{"page": "", "under": "Limits", "text": "3 MB."}], None, [], 1, 1)
    message = facts.corrected(said, [], "1 May 2025", "1 January 2026", was_wrong=True, before_the_pages=True, part="the 2 MB limit")
    assert "does not match the page" in message and "What differs: " in message and "wrong" not in message


def test_a_part_may_be_the_words_of_a_link(monkeypatch, two):
    linked = "We bumped the [size limit to 3 MB](https://a.example/log), which should help."
    model(monkeypatch, {"said": "We bumped the [size limit to 3 MB]", "because": [0]})
    assert asyncio.run(tie.reading(QUESTION, linked, two[0]))["standing"] == tie.FINE


def test_a_refused_part_gets_one_more_try_with_the_reason(monkeypatch, two):
    asked = model(monkeypatch, {"said": "too big for the 3 MiB limit", "because": [1]})
    kept, _ = asyncio.run(tie.parts(QUESTION, ANSWER, two[0]))
    assert not kept and len(asked) == 2 and "Your last attempt was refused" in asked[1] and "3 MiB" in asked[1].split("refused:")[1]


def test_nothing_found_is_not_asked_twice(monkeypatch, two):
    asked = model(monkeypatch)
    asyncio.run(tie.parts(QUESTION, ANSWER, two[0]))
    assert len(asked) == 1


def test_the_search_reads_six_and_6_as_the_same(two):
    assert facts.closest(two[0], "only 6 of them at once", 1) == [1]


def test_a_number_of_the_question_alone_ties_a_part_to_nothing():
    asked = "Why does my 7 MB Worker fail?"
    assert not bears("Your Worker of 7 MB is over the limit", [ROW], asked, NAMES)
    assert bears("Your Worker of 7 MB is over the limit of 3 MB", [ROW], asked, NAMES)


GITLAB = Names(plans=("Free", "Premium", "Ultimate"), paid=("Premium", "Ultimate"), free="Free")
ONCE, FREE, PAID = "Limits: Setting: Repository size including LFS. Default: 10 GB.", "Limits: Setting: Repository size including LFS - Free. Default: 10 GiB.", "Limits: Setting: Repository size including LFS - Premium and Ultimate. Default: 500 GiB."


@pytest.mark.parametrize(("said", "before", "now", "narrow"), [
    ("GitLab.com has a repository size limit of 10GB", ONCE, FREE, True),
    ("On the Free plan the repository size limit is 10GB", ONCE, FREE, False),
    ("GitLab.com has a repository size limit of 10GB", FREE, FREE, False),
    ("GitLab.com has a repository size limit of 10GB", ONCE, ONCE.replace("GB", "GiB"), False),
    ("GitLab.com has a repository size limit of 10GB", "Limits: Repositories on Free, Premium and Ultimate can have 10 GB.", FREE, True),
    ("Push early and push often", ONCE, FREE, False),
])  # fmt: skip
def test_an_amount_that_holds_for_fewer_plans_now_is_not_the_same(said, before, now, narrow):
    assert narrower(said, [before], [now], "", GITLAB) is narrow


def test_an_answer_is_not_kept_if_the_second_model_objects(monkeypatch, two):
    async def state(*_, **__):
        return facts.Said(facts.CannotSay(off_topic=False, reason="It does not say."), [], None, [], 1, 1, True)

    monkeypatch.setattr(facts, "state", state)
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in two[0].statements()[:1]]
    check = {"lines": old, "standing": tie.FINE, "why": "", "parts": [{"said": "The limit is 3 MB.", "standing": tie.FINE, "lines": old}], "rest": ""}
    model(monkeypatch, {"said": "The limit is 3 MB.", "because": [0]})
    second(monkeypatch, supported=False, problem="It is counted after compression now.")
    row = asyncio.run(facts.correct({"question": QUESTION, "body": "The limit is 3 MB.", "original_body": None}, check, old, two[2], "1 May 2025", "1 February 2026"))
    assert row["status"] == "taken back" and not row["proof"].get("still_true")


def test_a_correction_of_one_part_can_be_corrected_again():
    line = [{"page": "", "under": "Limits", "text": "3 MB."}]
    said = facts.Said(facts.Stated(answer="It is 3 MB.\n\nIt counts per file.", because=[1], changed="It was 2 MB."), line, None, [], 1, 1)
    assert facts.answer_in(facts.corrected(said, line, "1 May 2025", "1 January 2026", part="the 2 MB limit")) == "It is 3 MB.\n\nIt counts per file."


ACTIONS = Names(plans=("Free", "Pro"), paid=("Pro",), free="Free", counted=(("minute", "minutes?"), ("core", "cores?|v?CPUs?")))
LINUX, MAC = "Runners: Virtual Machine: Linux. Processor (CPU): 2. Memory (RAM): 8 GB.", "Runners: Virtual Machine: macOS. Processor (CPU): 3. Memory (RAM): 7 GB."


def test_amounts_from_two_rows_do_not_make_one_machine():
    assert not bears("Standard runners have 2 CPU and 7 GB of memory", [LINUX, MAC], "", ACTIONS)
    assert bears("Standard runners have 2 CPU and 8 GB of memory", [LINUX, MAC], "", ACTIONS)
    assert bears("Standard runners have 2 CPU and 7 GB of memory", ["Hardware: 2-core CPU (x86_64)", "Hardware: 7 GB of RAM"], "", ACTIONS)


def test_an_amount_that_no_checked_part_speaks_of_is_named():
    answer = "On the Free plan you have 2,000 minutes a month and 500 MB of storage."
    storage, both = "Plan: Free. Storage: 500 MB.", "Plan: Free. Storage: 500 MB. Minutes (per month): 2,000."
    assert unchecked(answer, ["500 MB of storage"], [storage], "", ACTIONS) == ["2000 minutes"]
    assert unchecked(answer, ["500 MB of storage"], [both], "", ACTIONS) == []  # the line carries it
    assert unchecked(answer, ["2,000 minutes a month", "500 MB of storage"], [storage], "", ACTIONS) == []
    assert unchecked(answer, ["500 MB of storage"], [storage], "Why did it stop after 2,000 minutes?", ACTIONS) == []  # their own figure


def test_the_reader_is_asked_again_about_an_amount_it_left_out(monkeypatch, two):
    answer = "The limit is 3 MB, and you may upload 10 MB in one go if you wish to do so today."
    asked = []

    async def _ask(name, rules, prompt, kind, model_name):
        asked.append(prompt)
        return kind(facts=[tie.Part(said="The limit is 3 MB", because=[0])]) if kind is tie.Parts else None

    monkeypatch.setattr(tie, "_ask", _ask)
    found, _ = asyncio.run(tie.parts(QUESTION, answer, two[0]))
    assert [p["said"] for p in found] == ["The limit is 3 MB"] and len(asked) == 2 and "10 MB" in asked[1].split("The answer also says:")[1]


def test_a_shorter_part_cannot_stand_in_for_the_one_with_the_number(monkeypatch, two):
    """The new page still speaks of a limit, and no longer says 3 MB. A model that copies only "The limit" must not get the old answer confirmed."""
    model(monkeypatch, {"said": "The limit", "because": [0]})
    second(monkeypatch)
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in two[0].statements()[:1]]
    lines, marks = asyncio.run(facts._still(QUESTION, "The limit is 77 MB.", 1, old, two[2]))
    assert lines == [] and marks is None


@pytest.mark.parametrize(("supported", "standing"), [(True, tie.FINE), (False, tie.UNSURE)])
def test_a_claim_without_a_number_needs_the_second_model(monkeypatch, two, supported, standing):
    """The gate sees shared words only: "The Worker size limit grows with your team" has them, and no line says it."""
    model(monkeypatch, {"said": "The Worker size limit grows with your team", "because": [0]})
    asked = []

    async def mark(question, answer, *_):
        asked.append(answer)
        return facts.Marks(supported=supported, answers_it=True)

    monkeypatch.setattr(tie, "mark", mark)
    found = asyncio.run(tie.reading(QUESTION, "The Worker size limit grows with your team, so talk to them first.", two[0]))
    assert found["standing"] == standing and asked == ["The Worker size limit grows with your team"]


@pytest.mark.parametrize(("objects_to", "standing"), [(facts.MARKING, tie.FINE), (tie.OLD_PART, tie.UNSURE)])
def test_an_old_part_is_not_held_to_the_rules_for_a_new_answer(monkeypatch, two, objects_to, standing):
    """The rules for an answer that is about to leave object to every condition that is left out. Nobody is sent an old one, so it has rules of its own, and they still can object."""
    model(monkeypatch, {"said": "The Worker size limit is higher on Paid", "because": [0]})

    async def ask(name, rules, prompt, kind, model_name):
        return kind(supported=rules != objects_to, problem="It leaves out the figures." if rules == objects_to else "", answers_it=True)

    monkeypatch.setattr(facts, "_ask", ask)
    assert asyncio.run(tie.reading(QUESTION, "The Worker size limit is higher on Paid, so think about that.", two[0]))["standing"] == standing


@pytest.mark.parametrize(("said", "objection", "standing"), [
    ("The size of a Worker is higher on Workers Paid", "", tie.FINE), ("The size of a Worker is higher on Workers Paid", "Another line says that it is the same.", tie.UNSURE),
    ("Only the Workers Paid plan has a higher size of a Worker", "", tie.UNSURE), ("The size of a Worker is never higher", "", tie.UNSURE)])  # fmt: skip
def test_the_second_model_alone_does_not_carry_an_old_part(monkeypatch, tmp_path, said, objection, standing):
    """It said yes to "only" where the lines name one plan of several. And what it writes down as a contradiction counts, also if it says yes beside it."""
    (tmp_path / "2025-01-01").mkdir()
    (tmp_path / "2025-01-01" / "limits.md").write_text("# Limits\n\nThe size of a Worker is higher if you are on Workers Paid.\n", encoding="utf-8")
    model(monkeypatch, {"said": said, "because": [0]})

    async def mark(*_):
        return facts.Marks(supported=True, contradiction=objection, answers_it=True)

    monkeypatch.setattr(tie, "mark", mark)
    assert asyncio.run(tie.reading(QUESTION, f"{said}, so think about that.", Pages("Workers", tmp_path, "2025-01-01", names=NAMES)))["standing"] == standing


HOURS, CACHE = "A job may run for 6 hours", "A cache may be 5 GB in size"


@pytest.fixture
def rewritten(tmp_path):
    """Both lines have other words now. The hours still hold, and the cache has grown."""
    for day, lines in (("2025-01-01", f"{HOURS}.\n\n{CACHE}."), ("2026-01-01", "Every job may run for up to 6 hours in one go.\n\nA cache may be 10 GB in size, for all branches together.")):
        (tmp_path / day).mkdir()
        (tmp_path / day / "limits.md").write_text(f"# Limits\n\n{lines}\n", encoding="utf-8")
    return [Pages("Actions", tmp_path, day) for day in ("2025-01-01", "2026-01-01")]


def reads(monkeypatch, one_by_one, together=()):
    """What the model takes out of an old text: of each part alone, and of all of them in one go."""
    async def ask(name, rules, prompt, kind, model_name):
        answer = prompt.split("<answer>\n")[1].split("\n</answer>")[0]
        return tie.Parts(facts=[tie.Part(**f) for f in (together if "\n" in answer else one_by_one[answer])])

    monkeypatch.setattr(tie, "_ask", ask)


def correct_both(monkeypatch, before, after, parts=(HOURS, CACHE), objects=(), silent=False, advice="I would split the job."):
    """The old answer said two things, and both lines are gone. Returns the repair and what the agent was given.
    objects: the texts to which the second model objects. silent: the agent finds nothing to say instead."""
    given = []

    async def state(question, pages, watch, old, gone, note, was_wrong, only_part, *_):
        given.append((old, [x["text"] for x in gone]))
        if silent:
            return facts.Said(facts.CannotSay(off_topic=False, reason="It does not say."), [], None, [], 1, 1, True)
        line = pages.statements()[1]
        return facts.Said(facts.Stated(answer="A cache may be 10 GB in size.", because=[1], changed="The size went up."), [{"page": line.page, "under": line.under, "text": line.text}], None, [], 1, 1)

    async def mark(question, answer, *_):
        return facts.Marks(supported=answer not in objects, problem="Only on paid plans." if answer in objects else "", answers_it=True)

    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "mark", mark)
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in before.statements()]
    check = {"lines": old, "standing": tie.FINE, "why": "", "parts": [{"said": said, "standing": tie.FINE, "lines": [line]} for said, line in zip(parts, old, strict=True)], "rest": "advice"}
    answer = {"question": "Why did my job stop?", "body": f"{parts[0]}. {parts[1]}. {advice}".strip(), "original_body": None}
    return asyncio.run(facts.correct(answer, check, old, after, "1 May 2025", "1 January 2026", before=before)), given


def test_a_part_that_is_out_of_date_does_not_take_the_others_with_it(monkeypatch, rewritten):
    before, after = rewritten
    reads(monkeypatch, {HOURS: [{"said": HOURS, "because": [0]}], CACHE: [{"said": CACHE, "against": [1]}]}, [{"said": HOURS, "because": [0]}, {"said": CACHE, "against": [1]}])
    row, given = correct_both(monkeypatch, before, after)
    assert given == [(CACHE, [f"{CACHE}."])]
    assert row["status"] == "repaired" and "5 GB" in row["message"] and "6 hours" not in row["message"]
    assert [(p["said"], p["lines"][0]["text"]) for p in row["proof"]["parts"]] == [(HOURS, "Every job may run for up to 6 hours in one go."), ("A cache may be 10 GB in size.", "A cache may be 10 GB in size, for all branches together.")]
    assert len(row["proof"]["watched"]) == 2 and any(HOURS in step["about"] for step in row["steps"])


def now_says(before, *lines):
    """One more day of the same pages."""
    (before.folder / "2026-02-01").mkdir()
    (before.folder / "2026-02-01" / "limits.md").write_text("# Limits\n\n" + "\n\n".join(lines) + "\n", encoding="utf-8")
    return Pages("Actions", before.folder, "2026-02-01")


STILL_BOTH = "Every job may run for up to 6 hours in one go.", "Caches can have a size of 5 GB each."


def test_parts_that_all_still_hold_alone_need_no_agent(monkeypatch, rewritten):
    """The gate does not always carry two parts at once. The two are "150s on Free" and "400s on Pro", and one line of today says both."""
    before, _ = rewritten
    after, refused = now_says(before, *STILL_BOTH), []
    reads(monkeypatch, {HOURS: [{"said": HOURS, "because": [0]}], CACHE: [{"said": CACHE, "because": [1]}]}, [{"said": HOURS, "because": [0]}, {"said": CACHE, "because": [1]}])
    real = facts.bears
    monkeypatch.setattr(facts, "bears", lambda said, *more: real(said, *more) if "\n" not in said else bool(refused.append(said)))
    row, given = correct_both(monkeypatch, before, after)
    assert refused and not given and row["proof"]["still_true"] and len(row["proof"]["lines"]) == 2


def test_an_objection_to_all_parts_together_is_not_overruled_by_a_yes_to_each(monkeypatch, rewritten):
    """Asked about both, the second model objects. Asked about each, it does not. Nobody knows which one it meant, so the agent looks at both."""
    before, _ = rewritten
    after = now_says(before, *STILL_BOTH)
    reads(monkeypatch, {HOURS: [{"said": HOURS, "because": [0]}], CACHE: [{"said": CACHE, "because": [1]}]}, [{"said": HOURS, "because": [0]}, {"said": CACHE, "because": [1]}])
    row, given = correct_both(monkeypatch, before, after, objects=(f"{HOURS}\n{CACHE}",))
    assert given == [(f"{HOURS}\n{CACHE}", [f"{HOURS}.", f"{CACHE}."])] and not row["proof"].get("still_true")


ON_PRO = "and it runs for 400 seconds on Pro"


@pytest.mark.parametrize("more", [[], [{"said": "400 seconds on Pro", "against": [1]}]])
def test_a_part_that_did_not_stand_among_the_others_does_not_stand_alone(monkeypatch, tmp_path, more):
    """Alone it has lost the words around it: the 400 seconds were for a build, and today the page gives them for an idle request."""
    for day, lines in (("2025-01-01", f"{HOURS}.\n\nA build runs for 400 seconds on Pro."), ("2026-01-01", f"{STILL_BOTH[0]}\n\nA build runs for 600 seconds on Pro.\n\nAn idle request on Pro is closed after 400 seconds.")):
        (tmp_path / day).mkdir()
        (tmp_path / day / "limits.md").write_text(f"# Limits\n\n{lines}\n", encoding="utf-8")
    before, after = (Pages("Actions", tmp_path, day) for day in ("2025-01-01", "2026-01-01"))
    reads(monkeypatch, {HOURS: [{"said": HOURS, "because": [0]}], ON_PRO: [{"said": ON_PRO, "because": [2]}]}, [{"said": HOURS, "because": [0]}, *more])
    row, given = correct_both(monkeypatch, before, after, parts=(HOURS, ON_PRO))
    assert given == [(ON_PRO, ["A build runs for 400 seconds on Pro."])] and [p["said"] for p in row["proof"]["parts"]][0] == HOURS and not row["proof"].get("still_true")


def test_a_part_that_still_holds_is_not_taken_back_with_a_long_one(monkeypatch, rewritten):
    """The outdated part is most of the answer. It was then taken for the whole, and the letter took back six hours that the page still gives."""
    before, _ = rewritten
    after, part = now_says(before, STILL_BOTH[0], "Caches are there for all branches."), f"{CACHE}, and it is there for all of the branches of a repository until you clear it by hand"
    reads(monkeypatch, {HOURS: [{"said": HOURS, "because": [0]}], part: []}, [{"said": HOURS, "because": [0]}])
    row, given = correct_both(monkeypatch, before, after, parts=(HOURS, part), silent=True, advice="")
    assert given == [(part, [f"{CACHE}."])] and row["status"] == "taken back"
    assert "I told you, in part:" in row["message"] and "6 hours" not in row["message"] and "that part" in row["message"]
    assert [p["said"] for p in row["proof"]["parts"]] == [HOURS] and row["proof"]["watched"][0]["text"] == STILL_BOTH[0]


def test_parts_that_are_all_gone_go_to_the_agent_together(monkeypatch, rewritten):
    before, after = rewritten
    reads(monkeypatch, {HOURS: [], CACHE: [{"said": CACHE, "against": [1]}]})
    row, given = correct_both(monkeypatch, before, after)
    assert given == [(f"{HOURS}\n{CACHE}", [f"{HOURS}.", f"{CACHE}."])] and "parts" not in row["proof"]


def test_a_part_without_a_figure_is_not_called_out_of_date_because_the_page_fell_silent(monkeypatch, tmp_path):
    """The letter said "That is out of date" about a way to make backups, because the page of today only speaks of other backups."""
    for day, line in (("2025-01-01", "You can set up your own backups with tools like pg_dump."), ("2026-01-01", "Backups cannot be downloaded on the Free plan.")):
        (tmp_path / day).mkdir()
        (tmp_path / day / "backups.md").write_text(f"# Backups\n\n{line}\n", encoding="utf-8")
    before, after = (Pages("Host", tmp_path, day) for day in ("2025-01-01", "2026-01-01"))
    old = [{"page": s.page, "under": s.under, "text": s.text} for s in before.statements()]

    async def state(question, pages, *_, **__):
        line = pages.statements()[0]
        return facts.Said(facts.Stated(answer="Backups cannot be downloaded on the Free plan.", because=[0], changed="The sentence on pg_dump is gone."), [{"page": line.page, "under": line.under, "text": line.text}], None, [], 1, 1)

    async def no(*_):
        return ""

    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "nothing_changes", no)
    reads(monkeypatch, {"You can do your own back ups with pg_dump": []})
    said = "You can do your own back ups with pg_dump"
    check = {"lines": old, "standing": tie.FINE, "why": "", "parts": [{"said": said, "standing": tie.FINE, "lines": old}], "rest": "advice"}
    row = asyncio.run(facts.correct({"question": "How do I restore a table?", "body": f"{said}, and I would do that every single day before I touch anything.", "original_body": None}, check, old, after, "1 May 2025", "1 January 2026", before=before))
    assert "out of date" not in row["message"] and "This is what the page says about that now." in row["message"]


@pytest.mark.parametrize(("found", "answer", "requests", "verdict"), [
    # the gate finds the figure in the line, and the model objects all the same. It has read all that we know
    ({"because": [0], "problem": "The line does not speak of scripts."}, "Workers Free allows a Worker size of 3 MB.", 1, tie.UNSURE), ({"because": [0], "everything_is_said": False}, "Workers Free allows a Worker size of 3 MB.", 1, tie.UNSURE),
    ({"because": [0], "everything_is_said": True}, "Workers Free allows a Worker size of 3 MB.", 1, tie.FINE), ({"problem": "No line says it."}, "Workers Free allows a Worker size of 3 MB.", 1, tie.UNSURE),
    # the gate does not find it there, and the second request says what is missing
    ({"because": [1], "everything_is_said": True}, "Workers Free allows a Worker size of 3 MB.", 2, tie.UNSURE),
])  # fmt: skip
def test_the_reader_is_asked_again_only_if_there_is_something_new_to_tell_it(monkeypatch, tmp_path, found, answer, requests, verdict):
    (tmp_path / "1").mkdir()
    (tmp_path / "1" / "limits.md").write_text("# Limits\n\n| Feature | Workers Free | Workers Paid |\n| --- | --- | --- |\n| Worker size | 3 MB | 10 MB |\n\nQueues have no such limit.\n", encoding="utf-8")
    prompts = []

    async def reply(name, rules, prompt, kind, model_name):
        prompts.append(prompt)
        return tie.Found(**found)

    monkeypatch.setattr(tie, "_ask", reply)
    said = asyncio.run(tie.tie("How big may it be?", answer, Pages("Workers", tmp_path, "1", names=NAMES)))
    assert (len(prompts), said[0]) == (requests, verdict), said
    assert requests == 1 or prompts[1].startswith(prompts[0]) and "do not carry the whole answer" in prompts[1]
