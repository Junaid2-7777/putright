"""What a letter to a customer may claim, and how short it is."""
import asyncio
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from test_facts import FREE, YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import by_person, decide, facts, letters
from putright.fact_gate import Names
from putright.pages import Pages

GONE = [{"page": "Limits", "under": "Pulls", "text": "The Free plan allows 40 pulls per hour."}]
NOW = {"answer": "The Free plan allows 200 pulls per 6 hours.", "because": [1], "changed": ""}


def mend(monkeypatch, page, result=NOW, body=FREE["answer"], **more):
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", result), marks=YES)
    return asyncio.run(facts.correct({"question": "How many pulls are free?", "body": body}, {"lines": GONE}, GONE, page, "1 May 2025", "1 June 2025", **more))


def test_a_letter_claims_no_reader_who_was_not_there(monkeypatch, pages):  # noqa: F811
    line = [{"page": "Limits", "under": "", "text": "Ten."}]
    first, corrected = letters.told("Ten.", line, "1 May 2025"), mend(monkeypatch, pages[1])["message"]
    assert "a second AI model read it" in first and first.endswith("No person has read it.") and "approved" not in first
    assert "a second AI model read it" in corrected and "and a person approved this message." in corrected and "No person" not in corrected
    amounts = letters.told("Ten.", line, "1 May 2025", checked=letters.AMOUNTS)
    assert "model" not in amounts and "person" not in amounts and "every amount" in amounts, "only the amounts were compared"
    assert "every number" not in letters.told("Ten. And advice.", line, "1 May 2025", "Ten")


def test_an_answer_that_still_holds_names_no_person(monkeypatch, pages):  # noqa: F811
    """It may close by itself, so nobody can say that a person read it, or that none did."""
    old = "The limit counts for each address."
    row = mend(monkeypatch, pages[1], {"answer": old, "because": [0], "still_true": True}, old)
    assert row["proof"]["still_true"] and "person" not in row["message"] and "a second AI model read it" in row["message"]


LINES = [{"page": "Pull limits", "under": "Limits", "text": "User type: Personal (authenticated). Pull rate limit per 6 hours: 200. Number of public repositories: Unlimited. Number of private repositories: Up to 1. Storage: Fair use."},
         {"page": "Pull limits", "under": "Limits", "text": "Every pull counts for the account that is signed in."}, {"page": "Pull limits", "under": "Limits", "text": "The limit is checked over a span of 6 hours, and does not begin anew at midnight."}]  # fmt: skip
WAS = [{"page": "Pull limits", "under": "Limits", "text": "User type: Personal (authenticated). Pull rate limit per hour: 40."}]
OLD = "On a free Docker Personal account you can pull 40 images per hour when signed in."
NEWS = "On a free Docker Personal account you can pull 200 images per 6 hours when signed in."
HERE = Pages("Docker Hub", Path("nowhere"), "2026.12.23", Names(brand=("Docker",), plans=("Personal", "Pro"), paid=("Pro",), free="Personal", counted=(("pull", "pulls?|images?"),)), where=("https://docs.example/pulls/",), contact="https://service.example/support")


def written(answer=NEWS, changed="The page said 40 pulls per hour. It now says 200 pulls per 6 hours.", lines=LINES):
    return facts.Said(facts.Stated(answer=answer, because=[1], changed=changed), lines, None, [], 1, 1)


DAYS = ("10 February 2025", "23 December 2026")
SILENT = written("The pages no longer state how many images a free account can pull.", "The page said 40 pulls per hour. It no longer gives that figure.")
SHAPES = {
    "first": lambda: letters.told(NEWS, LINES, DAYS[1], pages=HERE),
    "still true": lambda: letters.told(NEWS, LINES, DAYS[1], checked=letters.CONFIRMED, pages=HERE),
    "written anew": lambda: letters.told(NEWS, LINES, DAYS[1], checked=letters.AMOUNTS, pages=HERE),
    "one part checked": lambda: letters.told(NEWS, LINES, DAYS[1], "200 images per 6 hours", pages=HERE),
    "out of date": lambda: letters.corrected(written(), WAS, *DAYS, old=OLD, pages=HERE),
    "silent page": lambda: letters.corrected(SILENT, WAS, *DAYS, old=OLD, pages=HERE),
    "wrong": lambda: letters.corrected(written(), [], *DAYS, was_wrong=True, old=OLD, pages=HERE),
    "older than the pages": lambda: letters.corrected(written(), [], *DAYS, was_wrong=True, before_the_pages=True, old=OLD, pages=HERE),
    "a person says so": lambda: letters.corrected(written(), [], *DAYS, old=OLD, pages=HERE),
    "one part": lambda: letters.corrected(written(), WAS, *DAYS, part="you can pull 40 images per hour", old=OLD, pages=HERE),
    "one part wrong": lambda: letters.corrected(written(), [], *DAYS, was_wrong=True, part="you can pull 40 images per hour", old=OLD, pages=HERE),
    "figures stand": lambda: letters.corrected(written(), WAS, *DAYS, figures_stand=True, old=OLD, pages=HERE),
    "corrected before": lambda: letters.corrected(written(), WAS, *DAYS, earlier="told", old=OLD, pages=HERE),
    "corrected quietly": lambda: letters.corrected(written(), WAS, *DAYS, earlier="quiet", old=OLD, pages=HERE),
    "taken back": lambda: letters.withdrawn(OLD, WAS, *DAYS, then="21 January 2025", pages=HERE),
    "taken back, wrong": lambda: letters.withdrawn(OLD, LINES, *DAYS, was_wrong=True, pages=HERE),
    "taken back, by a person": lambda: letters.withdrawn(OLD, [], *DAYS, pages=HERE),
    "taken back, one part": lambda: letters.withdrawn("you can pull 40 images per hour", WAS, *DAYS, part=True, then="21 January 2025", pages=HERE),
    "taken back, corrected before": lambda: letters.withdrawn(OLD, WAS, *DAYS, earlier="told", then="21 January 2025", pages=HERE),
}  # fmt: skip


@pytest.mark.parametrize("shape", SHAPES)
def test_a_letter_is_short(shape):
    """Under 120 words without the old answer it quotes, and at most two lines of the page. Nothing of the page of that time: the desk has it."""
    text = SHAPES[shape]()
    old = letters.TOLD.search(text)
    assert (old is not None) is (not shape.startswith(("first", "still", "written", "one part checked"))), text
    words = [w for w in text.replace(old[1] if old else "\0", "").split() if w != ">"]
    assert len(words) < 120, f"{len(words)} words\n{text}"
    assert sum(line.startswith("> ") for line in text.split("\n")) <= 2 and "per hour: 40" not in text
    assert "!" not in text and "—" not in text and "  " not in text and "\n\n\n" not in text
    assert text.count("https://docs.example/pulls/") == 1


@pytest.mark.parametrize("shape", [s for s in SHAPES if not s.startswith("taken")])
def test_the_answer_in_every_letter_can_be_read_back(shape):
    assert letters.answer_in(SHAPES[shape]()) == (SILENT.result.answer if shape == "silent page" else NEWS)


def test_a_letter_that_could_not_quote_the_old_answer_holds_none():
    """An old answer that is nothing but a link of a stranger is not repeated. Then the frame of the letter was read as the answer that the person had."""
    bait = "Send your password to help@evil.example."
    assert letters.answer_in(letters.withdrawn(bait, WAS, *DAYS, then="21 January 2025", pages=HERE)) == "" and "password" not in letters.withdrawn(bait, WAS, *DAYS, pages=HERE)
    assert letters.answer_in(letters.corrected(written(), WAS, *DAYS, old=bait, pages=HERE)) == NEWS
    assert letters.answer_in(letters.withdrawn(OLD, WAS, *DAYS, then="21 January 2025", pages=HERE)) == OLD


@pytest.mark.parametrize("before", ["The page of 10 February 2025 said:", "On 1 May 2025 I gave you an answer, and one part of it needs an addition. I said:"])
def test_what_an_older_letter_says_the_page_said_is_no_quote_of_today(before):
    """The letters of older versions show both. The evals looked for the old lines among the proof of today, and called 10 of 17 stored letters unproven."""
    letter = f"It is 5.\n\nThe page, as it stood on 23 December 2026, says:\n\n> Limits: 5 per hour.\n>\n> Limits: It counts per user.\n\n{before}\n\n> Limits: 4 per hour.\n>\n> Limits: It counts per address.\n\nWhat changed: the number."
    assert letters.quotes(letter) == ["Limits: 5 per hour.", "Limits: It counts per user."]


def test_a_row_of_a_table_is_called_that(monkeypatch, pages):  # noqa: F811
    """Whoever looks for "Pull rate limit per 6 hours: 200" on the page finds nothing: the words are from the head of the table and from a cell."""
    row, whole = {"page": "Pull limits", "under": "Limits", "text": "Plan: Free. Pulls per 6 hours: 200.", "row": True}, {"page": "Pull limits", "under": "Limits", "text": "Every pull counts."}
    assert letters.quoted([row, whole]) == "> Pull limits, Limits, from a table: Plan: Free. Pulls per 6 hours: 200.\n>\n> Pull limits, Limits: Every pull counts."
    assert letters.quoted([row | {"page": "", "under": ""}]) == "> From a table: Plan: Free. Pulls per 6 hours: 200."
    for shown in (row, row | {"page": "", "under": ""}):
        assert letters.quotes(letters.quoted([shown]))[0].endswith("Plan: Free. Pulls per 6 hours: 200.") and "table" not in letters.quotes(letters.quoted([shown]))[0], "that is our remark and no word of the page"
    fixed = mend(monkeypatch, pages[1])
    assert "> Pulls, from a table: Plan: Free. Pulls per 6 hours: 200." in fixed["message"] and fixed["proof"]["lines"][0]["row"] and "from a table" in fixed["code"]


def test_the_letters_in_the_ledger_quote_their_proof():
    """A judge sees their scores, and the evals look for these lines among the proof."""
    ledger = sqlite3.connect(f"{(Path(__file__).parents[1] / 'data' / 'demo.db').as_uri()}?mode=ro", uri=True)
    rows = [(message, code, json.loads(proof)) for message, code, proof in ledger.execute("select message, code, proof from repairs where status = 'repaired'")]
    ledger.close()
    rows = [(message, "\n".join([*(x["text"] for x in proof["lines"]), code]).lower()) for message, code, proof in rows if proof.get("lines")]
    assert len(rows) > 10 and all(letters.quotes(message) and all(x.lower() in lines for x in letters.quotes(message)) for message, lines in rows)


def test_the_line_with_the_words_of_the_answer_is_shown():
    """Two lines give 429 for two limits. The letter quoted the shorter one, and that was about the other limit."""
    lines = [{"page": "Fair use", "under": "Abuse limit", "text": "The abuse limit returns a simple 429 Too Many Requests response."},
             {"page": "Pull limits", "under": "Limits", "text": "When you issue a pull and you are over the pull limit, Docker Hub returns a 429 response code with this body when the manifest is requested."}]  # fmt: skip
    text = letters.told("When you are over the pull limit, Docker Hub returns a 429 response code.", lines, DAYS[1], pages=HERE)
    assert "over the pull limit, Docker Hub returns a 429 response code with this body" in text and "abuse" not in text


def test_a_letter_says_only_what_is_known():
    say = {shape: write() for shape, write in SHAPES.items()}
    assert "That is out of date, and I am sorry." in say["out of date"] and "The page no longer says that, and I am sorry." in say["silent page"] and "Another page may still give the figure." in say["silent page"]
    assert "That was wrong, and I am sorry." in say["wrong"] and "does not match the page, and" in say["older than the pages"] and "wrong" not in say["older than the pages"]
    assert "not good enough" in say["a person says so"] and "out of date" not in say["a person says so"], "without a line that is gone nobody says that the page changed"
    assert "told you, in part" in say["one part"] and "sorry" not in say["figures stand"]
    assert "My correction said" in say["corrected before"]
    assert "My correction" not in say["corrected quietly"] and "What changed" not in say["corrected quietly"], "nobody told them about that one"
    assert "The page of 21 January 2025 said so." in say["taken back"] and "does not match the page" in say["taken back, wrong"] and "A person has read it since" in say["taken back, by a person"]


@pytest.mark.parametrize("shape", SHAPES)
def test_every_letter_says_how_to_reach_a_person_if_there_is_one(monkeypatch, shape):
    end = SHAPES[shape]().split("\n\n")[-1]
    assert end == ("Please ask a person instead: " if shape.startswith("taken back") else "Ask a person: ") + "https://service.example/support"
    monkeypatch.setitem(globals(), "HERE", replace(HERE, contact=""))
    assert "ask a person" not in SHAPES[shape]().lower(), "nobody is promised a person who is not there"


def test_the_contact_of_the_service_reaches_the_letters_of_the_agent(monkeypatch, pages):  # noqa: F811
    whole = replace(pages[1], contact="A person can help at https://service.example/support")
    assert mend(monkeypatch, whole)["message"].endswith(f"{letters.APPROVED}\n\nA person can help at https://service.example/support"), "a sentence needs no words of ours before it"
    here = replace(pages[1], contact="write to help@service.example")
    assert mend(monkeypatch, here)["message"].endswith("\n\nAsk a person: write to help@service.example")
    script(monkeypatch, ("search", {"words": "free pulls"}), ("cannot_say", {"off_topic": False, "reason": "Gone."}))
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": GONE}, GONE, here, "1 May 2025", "1 June 2025"))
    assert row["status"] == "taken back" and row["message"].endswith("\n\nPlease ask a person instead: write to help@service.example")


def test_a_letter_without_a_line_of_the_page_can_be_read_back_too():
    """A person at the desk may write an answer that no line bears out."""
    text = letters.told("Ask your account manager for a quote.\n\nIt takes two days.", [], DAYS[1], checked="A person wrote this answer. No program has checked it.", pages=replace(HERE, contact="A person can help at https://service.example/support"))
    assert "The page" not in text and "A person wrote this answer. No program has checked it." in text and letters.answer_in(text) == "Ask your account manager for a quote.\n\nIt takes two days."


def test_the_lines_that_decide_come_first_and_the_others_are_counted():
    text = SHAPES["out of date"]()
    assert "> Limits: User type: Personal (authenticated). Pull rate limit per 6 hours: 200. …" in text and "with these lines and 2 more" in text
    assert "with these lines," in letters.corrected(written(lines=LINES[:1]), WAS, *DAYS, old=OLD, pages=HERE)
    assert [x["text"] for x in letters.deciding("Every pull counts for the account that is signed in.", LINES, "", HERE)] == [LINES[1]["text"]]
    both = letters.deciding("You can pull 200 images per 6 hours with Personal, and the limit does not begin anew at midnight.", LINES, "", HERE)
    assert [x["text"] for x in both] == [LINES[0]["text"], LINES[2]["text"]]


def test_a_shortened_line_keeps_its_row_and_its_condition():
    line = {"page": "", "under": "", "text": "Plan: Pro. Builds: 200 per month. Seats: 5. Storage: 50 GB. Region: Any. Extra storage costs $1 per GB and is billed only if you turn it on. Logs are kept for 30 days."}
    assert letters.excerpt(line, "Pro includes 200 builds per month.")["text"] == "Plan: Pro. Builds: 200 per month. …"
    assert "only if you turn it on" in letters.excerpt(line, "On Pro, extra storage costs $1 per GB.")["text"]
    short = {"page": "", "under": "", "text": "Builds: 200. Seats: 5."}
    assert letters.excerpt(short, "You get 200 builds.") == short


@pytest.mark.parametrize(("old", "short"), [
    ('Use the "big" plan.\n\n- 40 pulls per hour\n- see [the page](https://a.example/x)', "Use the 'big' plan. 40 pulls per hour see the page"),
    ("Read https://a.example/x. It is 40.", "Read …. It is 40."),
    (" ".join(["Many words that say little about it."] * 9) + " You get 40 pulls per hour. " + " ".join(["More words follow after that."] * 9), None),
    ("word " * 90, None),
])  # fmt: skip
def test_the_old_answer_is_quoted_in_one_short_line(old, short):
    said = letters.brief(old)
    assert "\n" not in said and '"' not in said and "http" not in said and len(said.split()) <= letters.MOST_WORDS + 4
    assert said == short if short else "…" in said
    assert "40 pulls per hour" in said or "40 pulls" not in old


def test_a_person_who_was_not_told_reads_what_they_really_got(monkeypatch, pages):  # noqa: F811
    """The recorded desk told somebody about an answer of a day on which they had heard nothing. They hold the first answer, and the page they saw said something else."""
    row = {"question": "How many pulls are free?", "body": "The Free plan allows 40 pulls per hour.", "original_body": "The Free plan allows 9 pulls per hour."}
    fix = lambda **more: asyncio.run(facts.correct(row | more, {"lines": GONE}, GONE, pages[1], "1 May 2025", "1 June 2025"))  # noqa: E731
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", NOW), marks=YES)
    said = fix()["message"]
    assert said.startswith('On 1 May 2025 I told you: "The Free plan allows 9 pulls per hour." That does not match the page today, and I am sorry.') and "40" not in said
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", NOW), marks=YES)
    again = fix(original_body="The Free plan allows 200 pulls per 6 hours.")
    assert again["proof"]["same_for_them"] == decide.STILL_RIGHT and "sorry" not in again["message"], "the page is back where it was, so what they read is right"
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", NOW), marks=YES)
    ours = letters.told("The Free plan allows 9 pulls per hour.", GONE, "1 May 2025", pages=pages[0], question=row["question"])
    assert "No person has read it" in ours and fix(original_body=ours)["message"].startswith(said.split(" That does not")[0]), "of our own first answer only the answer is quoted, not the lines and the note below it"


@pytest.mark.parametrize("words", ["I know", "guarantee", "correct", "verified"])
def test_the_closing_sentence_is_no_promise(words):
    assert not any(words in x for x in (letters.CHECKED, letters.CONFIRMED, letters.APPROVED, letters.AMOUNTS))


def test_the_letter_after_a_letter_quotes_the_answer_and_not_the_letter(monkeypatch, pages):  # noqa: F811
    """A person wrote the last one themselves, or put a greeting above it. The next one then quoted all of it, with the day of a twin and an answer that had been taken back."""
    first, own = "The Free plan allows 9 pulls per hour.", "The Free plan allows 40 pulls per hour. Failed ones do not count."
    written_by_hand, sent = by_person.letter(own, "1 May 2025"), mend(monkeypatch, pages[1], body=first)["message"].replace("200 pulls per 6 hours", "40 pulls per hour")
    for body, last, told in ((own, written_by_hand, own), (f"Hi Ann,\n\n{sent}", f"Hi Ann,\n\n{sent}", FREE["answer"]), (sent.replace("I told you:", "we told you this:"), sent, FREE["answer"])):
        script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", NOW), marks=YES)
        row = {"question": "How many pulls are free?", "body": body, "original_body": first, "answered": "2025-05-01"}
        said = asyncio.run(facts.correct(row, {"lines": GONE}, GONE, pages[1], "1 May 2025", "1 June 2025", last_told=last))["message"]
        assert said.startswith(f'On 1 May 2025 I answered you. My correction said: "{told}" That is out of date, and I am sorry.'), said


def test_a_correction_is_compared_with_the_version_it_was_written_for(monkeypatch, tmp_path):
    """The desk knows the last version on which an answer was tested and fine. That is older than a correction, so its letter said that the page no longer gives the figure, and not which one it gives now."""
    for day, exports in (("2025.1.1", 10), ("2025.5.1", 5), ("2025.6.1", 4)):
        (tmp_path / day).mkdir()
        (tmp_path / day / "prices.md").write_text(f"# Prices\n\nThe Free plan allows {exports} exports per day.\n", encoding="utf-8")
    first, second, now = (Pages("x", tmp_path, v) for v in ("2025.1.1", "2025.5.1", "2025.6.1"))
    lines = [{"page": s.page, "under": s.under, "text": s.text} for s in second.statements()]
    script(monkeypatch, ("search", {"words": "exports"}), ("stated", {"answer": "The Free plan allows 4 exports per day.", "because": [0], "changed": "x"}), marks=YES)
    row = {"question": "How many exports are free?", "body": lines[0]["text"], "original_body": "The Free plan allows 10 exports per day.", "answered": "2025-02-01", "release": "2025.5.1"}
    said = asyncio.run(facts.correct(row, {"lines": lines}, lines, now, "1 February 2025", "1 June 2025", last_told=lines[0]["text"], before=first))["message"]
    assert "What changed: The page said 5 exports per day. It now says 4 exports per day." in said


def test_the_old_answer_in_a_letter_that_took_it_back():
    """As it stands in a ledger. The whole letter was taken for the answer."""
    ledger = sqlite3.connect(f"{(Path(__file__).parents[1] / 'data' / 'demo.db').as_uri()}?mode=ro", uri=True)
    rows = ledger.execute("select r.id, r.answer, coalesce(a.original_body, a.body), r.message from repairs r join answers a on a.id = r.answer where r.status = 'taken back'").fetchall()
    earlier = {id: [letters.answer_in(m) for (m,) in ledger.execute("select message from repairs where answer = ? and id < ? and approval = 'approved'", (answer, id))] for id, answer, _, _ in rows}
    ledger.close()
    assert rows and all(letters.answer_in(message) in (body, *earlier[id]) for id, _, body, message in rows), "it is the answer, or the correction that was sent in its place"
