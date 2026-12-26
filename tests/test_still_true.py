"""Ways an old answer could pass as still true although it is not. Found by an attack on 23 December. Stand-ins: the first model points at the line, the second one does not object."""

import asyncio

import pytest

from putright import facts, tie
from putright.fact_gate import Names, bears, numbers, unchecked
from putright.pages import Pages

N = Names(
    plans=("Free", "Premium"),
    paid=("Premium",),
    free="Free",
    counted=(("minute", "minutes?"), ("pull", "pulls?"), ("core", "cores?|v?CPUs?")),
)


def pages(tmp_path, *texts):
    out = []
    for i, text in enumerate(texts):
        d = tmp_path / f"2026-0{i + 1}-01"
        d.mkdir()
        (d / "limits.md").write_text("# Limits\n\n" + text + "\n", encoding="utf-8")
        out.append(Pages("Svc", tmp_path, d.name, N))
    return out


def kept(p, *which):
    return [
        {"page": s.page, "under": s.under, "text": s.text} for i, s in enumerate(p.statements()) if i in which
    ]


def models(monkeypatch, *found, rest="", supported=True):
    async def ask(name, rules, prompt, kind, model_name):
        return (
            tie.Parts(facts=[tie.Part(**f) for f in found], rest=rest)
            if kind is tie.Parts
            else tie.Found(problem="Advice.", everything_is_said=False)
        )

    async def mark(*_):
        return facts.Marks(supported=supported, answers_it=True) if supported is not None else None

    async def agent(*_, **__):
        return facts.Said(facts.CannotSay(off_topic=False, reason="AGENT"), [], None, [], 1, 1, True)

    monkeypatch.setattr(tie, "_ask", ask)
    monkeypatch.setattr(tie, "mark", mark)
    monkeypatch.setattr(facts, "mark", mark)
    monkeypatch.setattr(facts, "state", agent)


def confirm(monkeypatch, tmp_path, said, before, now, question="What is the limit?"):
    then, today = pages(tmp_path, before, now)
    old = kept(then, 0)
    models(monkeypatch, {"said": said, "because": list(range(len(today.statements())))})
    check = {
        "lines": old,
        "standing": tie.FINE,
        "why": "",
        "parts": [{"said": said, "standing": tie.FINE, "lines": old}],
        "rest": "",
    }
    body = f"{said}, so I would log in first and then try the whole thing once more from a clean folder."
    return asyncio.run(
        facts.correct(
            {"question": question, "body": body, "original_body": None},
            check,
            old,
            today,
            "1 May 2025",
            "1 June 2026",
        )
    )


@pytest.mark.parametrize(
    ("said", "before", "now", "question"),
    [
        (
            "You can make 100 pulls per hour",
            "You can make 100 pulls per hour.",
            "Everybody can make 100 pulls per 6 hours.",
            "What is the limit?",
        ),
        ("A file may be 5 GB", "A file may be 5 GB.", "One file may be 5 MB.", "What is the limit?"),
        (
            "Premium costs $20 per month",
            "Premium costs $20 per month.",
            "The Premium plan costs $20 per week.",
            "What is the price?",
        ),
        (
            "You get 10 GB per repository and up to 5 users",
            "You get 10 GB per repository and up to 5 users.",
            "You get 2 GB per repository.\n\nYou get up to 5 users.",
            "We are 10 people. What do we get?",
        ),
        (
            "Premium repositories can have 10 GB",
            "Premium repositories can have 10 GB.",
            "Repositories on Free can have 10 GB and 400 minutes, on Premium 5 GB and 10,000 minutes.",
            "What is the limit?",
        ),
        (
            "You can have 500 projects",
            "You can have 500 projects.",
            "On Premium you can have 500 projects.",
            "What is the limit?",
        ),
        (
            "Runners have 7 GB of memory and 14 GB of storage",
            "Runners have 7 GB of memory and 14 GB of storage.",
            "| Machine | Memory | Storage |\n|---|---|---|\n| Linux runners | 16 GB | 14 GB |\n| macOS runners | 7 GB | 30 GB |",
            "What do I get?",
        ),
    ],
    ids=[
        "rate",
        "unit",
        "price per week",
        "number of the question",
        "plan swapped",
        "fewer plans, uncounted noun",
        "two rows, one unit",
    ],
)
def test_an_old_answer_is_not_confirmed(monkeypatch, tmp_path, said, before, now, question):
    row = confirm(monkeypatch, tmp_path, said, before, now, question)
    assert not row["proof"].get("still_true")


def test_first_reading_calls_a_wrong_unit_fine_without_a_second_look(monkeypatch, tmp_path):
    (now,) = pages(tmp_path, "A job may run for 6 hours.")
    models(monkeypatch, {"said": "a job may run for 6 minutes", "because": [0]}, supported=False)
    got = asyncio.run(
        tie.reading("Why?", "I think a job may run for 6 minutes, so split it up into smaller ones.", now)
    )
    assert got["standing"] != tie.FINE


def test_gib_on_the_page_does_not_break_a_right_answer():
    assert bears(
        "Standard runners have 2 CPUs and 7 GB of memory",
        ["Runners: Machine: Linux. CPUs: 2. Memory: 7 GB."],
        "",
        N,
    )
    assert bears(
        "Standard runners have 2 CPUs and 7 GB of memory",
        ["Runners: Machine: Linux. CPUs: 2. Memory: 7 GiB."],
        "",
        N,
    )


@pytest.mark.parametrize(
    ("answer", "parts", "line", "question"),
    [
        (
            "You have 10 GB of storage, and a single file may be 10 GB.",
            ["10 GB of storage"],
            "Limits: You have 10 GB of storage.",
            "",
        ),
        (
            "You get 400 minutes and 2 GB of memory.",
            ["400 minutes"],
            "Limits: 400 minutes.",
            "I have 2 projects. What do I get?",
        ),
        ("You get 400 minutes and 20 projects.", ["400 minutes"], "Limits: 400 minutes.", ""),
    ],
    ids=["same amount twice", "number of the question", "uncounted noun"],
)
def test_every_amount_nobody_checked_is_named(answer, parts, line, question):
    assert unchecked(answer, parts, [line], question, N)


def test_a_claim_the_second_model_rejects_is_shown_to_the_operator(monkeypatch, tmp_path):
    (now,) = pages(tmp_path, "A repository may be 10 GB in size.")
    models(
        monkeypatch,
        {"said": "a repository may be 10 GB", "because": [0]},
        {"said": "the repository size grows with your team", "because": [0]},
        supported=False,
    )
    got = asyncio.run(
        tie.reading(
            "How big?",
            "On this service a repository may be 10 GB, and the repository size grows with your team.",
            now,
        )
    )
    assert got["standing"] != tie.FINE or got["unchecked"] or got["rest"]


def test_no_reply_of_the_second_model_is_no_yes(monkeypatch, tmp_path):
    (now,) = pages(tmp_path, "A repository may be 10 GB in size.")
    models(monkeypatch, {"said": "the repository size grows with your team", "because": [0]}, supported=None)
    got = asyncio.run(
        tie.reading("How big?", "Well, the repository size grows with your team, I believe.", now)
    )
    assert got["standing"] != tie.FINE


def test_a_digit_in_a_name_does_not_skip_the_second_model(monkeypatch, tmp_path):
    (now,) = pages(tmp_path, "HTTP/2 server push is not supported on any plan.")
    models(
        monkeypatch, {"said": "HTTP/2 server push is supported on any plan", "because": [0]}, supported=False
    )
    got = asyncio.run(
        tie.reading("Push?", "Yes, HTTP/2 server push is supported on any plan, just turn it on.", now)
    )
    assert got["standing"] != tie.FINE


def test_what_was_not_checked_survives_the_second_try(monkeypatch, tmp_path):
    (now,) = pages(tmp_path, "A repository may be 10 GB in size.")
    n = []

    async def ask(name, rules, prompt, kind, model_name):
        n.append(1)
        return (
            tie.Parts(
                facts=[tie.Part(said="a repository may be 10 GB", because=[0])], rest="advice about branches"
            )
            if len(n) == 1
            else None
        )

    monkeypatch.setattr(tie, "_ask", ask)
    got = asyncio.run(
        tie.parts("How big?", "On it a repository may be 10 GB, a file 77 MB, and delete old branches.", now)
    )
    assert got[1]


def test_the_same_fact_is_kept_once(monkeypatch, tmp_path):
    then, now = pages(
        tmp_path, "A repository may be 10 GB in size.", "Any repository may be 10 GB in size, on disk."
    )
    n = []

    async def ask(name, rules, prompt, kind, model_name):
        n.append(1)
        return tie.Parts(
            facts=[tie.Part(said="may be 10 GB" if len(n) == 1 else "a repository may be 10 GB", because=[0])]
        )

    monkeypatch.setattr(tie, "_ask", ask)
    got, _ = asyncio.run(
        tie.parts("How big?", "On it a repository may be 10 GB, a file 77 MB, and delete old branches.", then)
    )
    assert len(got) == 1


def test_the_other_part_is_still_watched_after_one_part_was_corrected(monkeypatch, tmp_path):
    then, now = pages(
        tmp_path,
        "A repository may be 10 GB in size.\n\nA job may run for 6 hours.",
        "A repository may be 10 GB in size.\n\nA job may run for 2 hours.",
    )
    lines = kept(then, 0, 1)
    body = "A repository may be 10 GB, and also note that a job may run for 6 hours."
    models(monkeypatch, {"said": "a job may run for 6 hours", "against": [1]})

    async def state(*_, **__):
        return facts.Said(
            facts.Stated(answer="A job may run for 2 hours.", because=[1], changed="It was 6."),
            kept(now, 1),
            None,
            [],
            1,
            1,
        )

    async def no(*_):
        return ""

    monkeypatch.setattr(facts, "state", state)
    monkeypatch.setattr(facts, "nothing_changes", no)
    check = {
        "lines": lines,
        "standing": tie.FINE,
        "why": "",
        "parts": [
            {"said": "A repository may be 10 GB", "standing": tie.FINE, "lines": lines[:1]},
            {"said": "a job may run for 6 hours", "standing": tie.FINE, "lines": lines[1:]},
        ],
        "rest": "",
    }
    row = asyncio.run(
        facts.correct(
            {"question": "?", "body": body, "original_body": None},
            check,
            lines[1:],
            now,
            "1 May 2025",
            "1 June 2026",
        )
    )
    assert lines[0] in row["proof"]["watched"] and [p["said"] for p in row["proof"]["parts"]] == ["A repository may be 10 GB", "A job may run for 2 hours."]
    again = {"question": "?", "body": row["message"], "original_body": body}  # approved, and then the other part breaks
    row = asyncio.run(facts.correct(again, {"lines": row["proof"]["watched"], "parts": row["proof"]["parts"]}, lines[:1], now, "1 May 2025", "1 July 2026"))
    assert 'in part: "A repository may be 10 GB." This is what the page says about that now.' in row["message"], "it stands on the page, so nobody calls it out of date"


def test_fewer_plans_for_a_noun_the_service_does_not_count(monkeypatch, tmp_path):
    row = confirm(
        monkeypatch,
        tmp_path,
        "Each group can hold 500 active projects",
        "Each group can hold 500 active projects.",
        "On Premium, each group can hold 500 active projects.",
    )
    assert not row["proof"].get("still_true")


def test_an_unrelated_amount_in_the_row_does_not_refuse_a_right_answer():
    assert bears(
        "a job may run for 6 hours and has 2 CPUs",
        ["Limits: A job may run for 6 hours.", "Runners: Machine: Linux. CPUs: 2. Boot time: 30 seconds."],
        "",
        N,
    )


def test_a_space_can_separate_thousands():
    for text in ("up to 10 000 MB", "up to 10\u00a0000 MB", "up to 10\u202f000 MB"):
        assert numbers(text) == {"10000"}
    assert numbers("Python 3 100 jobs") == {"3", "100"}


def test_a_side_remark_does_not_stand_for_the_whole_answer(monkeypatch, tmp_path):
    (now,) = pages(tmp_path, "You are billed for the volumes that you create.\n\nA repository may be 10 GB in size.")
    models(monkeypatch, {"said": "you are billed for volumes", "because": [0]})
    got = asyncio.run(tie.reading("Limits?", "There should be no limits on the number of apps or on how often you scale them, though you are billed for volumes.", now))
    assert got["standing"] == tie.FINE and got["unchecked"] == ['"there should be no limits on the number of apps or on how often you scale them, though"']
    models(monkeypatch, {"said": "a repository may be 10 GB", "because": [1]})
    got = asyncio.run(tie.reading("Limits?", "You could try to clean up old branches and tags first, since a repository may be 10 GB, and then push once more.", now))
    assert not got["unchecked"]  # the fact is what they asked for, and the rest is advice


def test_every_24_hours_is_daily():
    line = "Volume snapshots: We take daily block-level snapshots of volumes."
    assert bears("volume snapshots are scheduled every 24 hours", [line], "", N)
    assert not bears("volume snapshots are scheduled every 6 hours", [line], "", N) and not bears("volume snapshots are scheduled every 24 hours", [line.replace("daily", "hourly")], "", N)


def test_a_number_said_of_another_thing_carries_nothing():
    from putright.fact_gate import loose

    row = "Network prices / Managed SSL certificates: Wildcard certificates: $1/mo"
    assert loose("New accounts get $1 of credit without a card.", [row], "Is it free?", N)
    assert not loose("A wildcard certificate is $1 per month.", [row], "What does a certificate cost?", N)
    assert not loose("It is $1 per month.", [row], "What does a wildcard certificate cost?", N), "a short sentence is about what was asked"


@pytest.mark.parametrize("quiet", [True, False])
def test_a_second_model_decides_whether_a_change_without_a_number_matters(monkeypatch, tmp_path, quiet):
    """Without its yes the person is told, also if every amount stood on the old page as well: the gate does not see what an amount means."""
    then, now = pages(tmp_path, "- A job may run for 6 hours. An owner can raise it to 12 hours. It has a shared CPU.", "- A job may run for 6 hours. An owner can raise it to 12 hours.")
    old, new = kept(then, 0), kept(now, 0)
    models(monkeypatch, supported=False)

    async def agent(*_, **__):
        return facts.Said(facts.Stated(answer="A job may run for 6 hours. An owner can raise it to 12 hours.", because=[0], changed="An owner can raise it to 12 hours."), new, None, [], 1, 1)

    async def matters(*_):
        return "The same two times." if quiet else ""

    monkeypatch.setattr(facts, "state", agent)
    monkeypatch.setattr(facts, "nothing_changes", matters)
    answer = {"question": "How long may a job run?", "body": "A job may run for 6 hours.", "original_body": None}
    row = asyncio.run(facts.correct(answer, {"lines": old, "standing": tie.FINE, "why": ""}, old, now, "1 May 2025", "1 June 2026", before=then))
    assert bool(row["proof"].get("same_for_them")) is quiet
    assert ("This is what the page says about that now." in row["message"]) is not quiet and "out of date" not in row["message"]


@pytest.mark.parametrize("was_wrong", [False, True])
def test_the_second_model_knows_what_counts_as_an_answer_to_a_dropped_figure(monkeypatch, tmp_path, was_wrong):
    """It objected to "unlimited", because the old monthly figure was not mentioned, and a good correction was thrown away."""
    then, now = pages(tmp_path, "- Pulls per month: 25,000.", "- The pull rate is unlimited.")
    asked, prompts = [], []

    class Run:
        output = facts.Stated(answer="The pull rate is unlimited.", because=[0], changed="The monthly figure is gone.")
        usage = type("U", (), {"total_tokens": 1})()
        all_messages = staticmethod(lambda: [])

    class Agent:
        async def run(self, prompt, **_):
            prompts.append(prompt)
            return Run()

    async def mark(question, *_):
        asked.append(question)
        return facts.Marks(supported=True, answers_it=len(asked) > 1, problem="" if len(asked) > 1 else "Nothing on the monthly figure.")

    monkeypatch.setattr(facts, "_agent", Agent)
    monkeypatch.setattr(facts, "mark", mark)
    said = asyncio.run(facts.state("How many pulls?", now, None, "You get 25,000 pulls per month.", kept(then, 0), was_wrong=was_wrong))
    assert isinstance(said.result, facts.Stated) and len(asked) == 2
    assert all(("what applies instead answers this" in q) is not was_wrong for q in asked)
    assert ("they no longer state the rest" in prompts[1]) is not was_wrong


def test_nobody_says_what_the_rest_of_the_page_does_not_say():
    """A demo message said that a figure "appears only in an example". Another line gave it to people who are not signed in."""
    from putright.fact_gate import loose

    row = "User type: Personal. Pull rate limit per 6 hours: 200. Example: ratelimit-limit: 100;w=21600."
    for claim in ("The 100 figure appears only in an example.", "The 100 only appears in an example.", "The 100 is mentioned nowhere else."):
        assert any("all of the pages" in w for w in loose(f"Personal allows 200 pulls per 6 hours. {claim}", [row], "How many pulls?", N)), claim
    assert not any("all of the pages" in w for w in loose("The pages now list only 200 pulls per 6 hours.", [row], "How many pulls?", N))


def test_a_page_that_falls_silent_does_not_make_an_answer_wrong():
    lines = [{"page": "Limits", "under": "Limits", "text": "Each plan includes a base allocation of minutes."}]
    said = facts.Said(facts.Stated(answer="The pages no longer state how many minutes Pro includes.", because=[0], changed="The figure is gone."), lines, None, [], 1, 1)
    for more in ({}, {"earlier": "told"}, {"part": "Pro includes 100 minutes"}):
        message = facts.corrected(said, lines, "1 May 2025", "1 June 2025", **more)
        assert "The page no longer says that, and I am sorry." in message and "out of date" not in message
        assert facts.answer_in(message) == "The pages no longer state how many minutes Pro includes."
