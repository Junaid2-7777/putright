"""What a letter to a customer may claim, and how short it is."""
import asyncio
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from test_facts import FREE, YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import by_person, decide, edited, evals, facts, letters, outbox, twins
from putright.fact_gate import Names
from putright.libraries import LIBRARIES, from_pages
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
    assert "A person approved this message." in corrected and "AI model" not in corrected and "No person" not in corrected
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
    """At most 120 words without the old answer it quotes, and at most two lines of the page. Nothing of the page of that time: the desk has it."""
    text = SHAPES[shape]()
    old = letters.TOLD.search(text)
    assert (old is not None) is (not shape.startswith(("first", "still", "written", "one part checked"))), text
    words = [w for w in text.replace(old[1] if old else "\0", "").split() if w != ">"]
    assert len(words) <= 120 and len(words) == letters.length(text), f"{len(words)} words\n{text}"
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


def test_a_row_of_a_table_is_read_out(monkeypatch, pages):  # noqa: F811
    """"From a table: Plan: Free. Pulls per 6 hours: 200." read like a dump of data. The first cell names the row, and "Plan" adds nothing to it."""
    row, whole = {"page": "Pull limits", "under": "Limits", "text": "Plan: Free. Pulls per 6 hours: 200.", "row": True}, {"page": "Pull limits", "under": "Limits", "text": "Every pull counts."}
    assert letters.quoted([row, whole]) == "> Pull limits, Limits: Free. Pulls per 6 hours: 200.\n>\n> Pull limits, Limits: Every pull counts."
    assert letters.quoted([row | {"page": "", "under": ""}]) == "> Free. Pulls per 6 hours: 200."
    for older in ("> Pull limits, Limits, from a table: Plan: Free.", "> From a table: Plan: Free."):
        assert letters.quotes(older)[0].endswith("Plan: Free.") and "table" not in letters.quotes(older)[0], "that was our remark in older letters, and no word of the page"
    fixed = mend(monkeypatch, pages[1])
    assert "> Pulls: Free. Pulls per 6 hours: 200." in fixed["message"] and fixed["proof"]["lines"][0]["row"]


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
    assert mend(monkeypatch, whole)["message"].endswith(f"{letters.SENT}\n\nA person can help at https://service.example/support"), "a sentence needs no words of ours before it"
    here = replace(pages[1], contact="write to help@service.example")
    assert mend(monkeypatch, here)["message"].endswith("\n\nAsk a person: write to help@service.example")
    script(monkeypatch, ("search", {"words": "free pulls"}), ("cannot_say", {"off_topic": False, "reason": "Gone."}))
    row = asyncio.run(facts.correct({"question": "How many pulls are free?", "body": FREE["answer"]}, {"lines": GONE}, GONE, here, "1 May 2025", "1 June 2025"))
    assert row["status"] == "taken back" and row["message"].endswith("\n\nPlease ask a person instead: write to help@service.example")


def test_a_letter_without_a_line_of_the_page_can_be_read_back_too():
    """A person at the desk may write an answer that no line bears out."""
    text = letters.told("Ask your account manager for a quote.\n\nIt takes two days.", [], DAYS[1], checked="A person wrote this answer. No program has checked it.", pages=replace(HERE, contact="A person can help at https://service.example/support"))
    assert "The page" not in text and "A person wrote this answer. No program has checked it." in text and letters.answer_in(text) == "Ask your account manager for a quote.\n\nIt takes two days."


def test_the_lines_that_decide_are_shown():
    text = SHAPES["out of date"]()
    assert "> Limits: User type: Personal (authenticated). Pull rate limit per 6 hours: 200. …" in text and text.count("\n> ") == 1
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


def test_an_answer_that_was_only_confirmed_is_still_the_one_they_hold(monkeypatch, pages):  # noqa: F811
    """A trial on Cloudflare's pages: after a quiet confirmation the letter no longer said what had changed, only that all of it "does not match"."""
    held = "The Free plan allows 9 pulls per hour."
    row = {"question": "How many pulls are free?", "body": letters.told(held, GONE, "1 May 2025", pages=pages[0], question="How many pulls are free?"), "original_body": held}
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", NOW), marks=YES)
    said = asyncio.run(facts.correct(row, {"lines": GONE}, GONE, pages[1], "1 May 2025", "1 June 2025"))["message"]
    assert "That is out of date" in said and "does not match the page today" not in said, said


@pytest.mark.parametrize("words", ["I know", "guarantee", "correct", "verified"])
def test_the_closing_sentence_is_no_promise(words):
    assert not any(words in x for x in (letters.CHECKED, letters.CONFIRMED, letters.APPROVED, letters.AMOUNTS))


def test_the_letter_after_a_letter_quotes_the_answer_and_not_the_letter(monkeypatch, pages):  # noqa: F811
    """A person wrote the last one themselves, or put a greeting above it. The next one then quoted all of it, with the day of a twin and an answer that had been taken back."""
    first, own = "The Free plan allows 9 pulls per hour.", "The Free plan allows 40 pulls per hour. Failed ones do not count."
    written_by_hand, sent = by_person.letter(own, "1 May 2025"), mend(monkeypatch, pages[1], body=first)["message"].replace("200 pulls per 6 hours", "40 pulls per hour")
    for body, last, told in ((own, written_by_hand, "The Free plan allows 40 pulls per hour. …"), (f"Hi Ann,\n\n{sent}", f"Hi Ann,\n\n{sent}", FREE["answer"]), (sent.replace("I told you:", "we told you this:"), sent, FREE["answer"])):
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
    said = asyncio.run(facts.correct(row, {"lines": lines}, lines, now, "1 February 2025", "1 June 2025", last_told=lines[0]["text"], before=first))
    assert said["proof"]["changed"] == "The page said 5 exports per day. It now says 4 exports per day."
    assert "What changed" not in said["message"] and 'said: "The Free plan allows 5 exports per day." That is out of date' in said["message"], "the first two sentences of the letter say it already"


def test_the_old_answer_in_a_letter_that_took_it_back():
    """As it stands in a ledger. The whole letter was taken for the answer."""
    ledger = sqlite3.connect(f"{(Path(__file__).parents[1] / 'data' / 'demo.db').as_uri()}?mode=ro", uri=True)
    rows = ledger.execute("select r.id, r.answer, coalesce(a.original_body, a.body), r.message from repairs r join answers a on a.id = r.answer where r.status = 'taken back'").fetchall()
    earlier = {id: [letters.answer_in(m) for (m,) in ledger.execute("select message from repairs where answer = ? and id < ? and approval = 'approved'", (answer, id))] for id, answer, _, _ in rows}
    ledger.close()
    assert rows and all(letters.answer_in(message) in (body, *earlier[id]) for id, _, body, message in rows), "it is the answer, or the correction that was sent in its place"


DOCKER = {  # what the old answer said, the new one, the note on what changed, words of the lines in the proof, and what the letter shows of them
    "a code": ("Docker Hub answers with a 503 response code when a pull is over the limit.",
               "Docker Hub returns a 429 response code when you issue a pull and you are over the pull limit. The pull limit's 429 carries a longer error message that includes a link to documentation, which is how you tell it apart from the abuse rate limit's simple 429 Too Many Requests response.",
               "The page says an over-limit pull returns a 429 response code, not a 503.", ["you are over the limit, Docker Hub returns a 429", "The abuse limit returns a simple 429"], ["you are over the limit, Docker Hub returns a 429"], "2025.1.21"),
    "a day in front": ("From March 1, 2025, you can pull 40 images per hour when you are signed in with a free Docker Personal account.", "With a free Docker Personal account you get 100 pulls per hour starting April 1, 2025.",
                       "The page said 40 pulls per hour. It now says 100 pulls per hour.", ["Authenticated users with a free account: 100 pulls/hour"], ["Starting April 1, 2025, … Unauthenticated users and users with a free Personal account have the following pull limits: Authenticated users with a free account: 100 pulls/hour"], "2025.2.22"),
    "no limit any more": ("From March 1, 2025, Docker Pro includes 25,000 pulls per month, with no hourly pull rate limit. Anything above that is charged at an on-demand rate.",
                          "Starting April 1, 2025, Docker Pro has unlimited Docker Hub pulls with fair use. Excessive use can still lead to throttling or additional charges.",
                          "The page said 25,000 pulls per month. It no longer gives that figure.", ["have the following pull limits: Unauthenticated users: 10 pulls/hour", "excessive data transfer, pull rates, or data storage can lead to throttling"],
                          ["Starting April 1, 2025, all users with a Pro, Team, or Business subscription will have unlimited Docker Hub pulls with fair use. …"], "2025.2.22"),
}  # fmt: skip


@pytest.mark.parametrize("case", DOCKER)
def test_a_letter_with_real_lines_of_a_page_is_short(case):
    """These lines are what Docker's pages say, up to 60 words long. The letters of a trial had 115 to 256 words."""
    old, answer, changed, proof, shows, version = DOCKER[case]
    here = LIBRARIES["docker-hub"].lab(version)
    lines = [next(s for s in here.statements() if words in s.text).line() for words in proof]
    text = letters.corrected(written(answer, changed, lines), WAS, "10 February 2025", "22 February 2025", was_wrong=case == "a code", old=old, pages=here, question="What is my limit?")
    quotes = [line for line in text.split("\n") if line.startswith("> ")]
    assert letters.length(text) <= 120 and len(quotes) == len(shows) and all(words in line for words, line in zip(shows, quotes, strict=True)), text
    assert all(len(line.split()) <= letters.MOST_OF_A_LINE + 1 for line in quotes) and "What " not in text, text
    assert text.count("https://docs.docker.com/") == 1 and text.count("https://www.docker.com/support/") == 1 and letters.answer_in(text) == answer
    assert all(any(piece in line["text"] or piece == line["under"] or f"{line['under']}: " in piece for line in lines) for piece in letters.quotes(text)), "and every word of it is on the page"


def test_a_letter_that_would_be_too_long_says_less_around_the_answer():
    """The answer, its figures and its conditions stay as they are."""
    ends = []
    for more in range(60):
        answer = f"{NEWS} It counts only if you are signed in{' and well' * (more // 2)}{' too' * (more % 2)}."
        text = letters.corrected(written(answer), WAS, *DAYS, old=OLD, pages=HERE)
        ends.append("whole" if ", and I am sorry." in text else "bare")
        assert answer in text and "Pull rate limit per 6 hours: 200." in text and letters.SENT in text and ("> Limits: " in text) is (ends[-1] == "whole")
        assert letters.length(text) <= 120 or ends[-1] == "bare", "the answer itself is never cut"
    assert set(ends) == {"whole", "bare"} and ends == sorted(ends, reverse=True)


PARAGRAPH = ("Builds run on machines that you share with others, and a project may start a build if one of them is free. A project can start 40 builds a day. If a build of a project waits, it does not run until another build of this project ends. "
             "A build of a project is not started twice, except if you ask for it, and a project that was moved keeps its builds only if both owners agree. If builds of a project fail, they do not start again unless the project says so in its file. "
             "A project without a file has no builds, and a build that nobody started is not shown, except to the owner of the project.")


def test_a_long_paragraph_is_cut_to_the_sentence_with_the_figure():
    """Every sentence of it speaks of builds and projects and holds an "if", so all of it was quoted, and the two letters had 159 and 171 words."""
    line = {"page": "Builds", "under": "Builds", "text": PARAGRAPH}
    for text in (letters.corrected(written("A project can start 40 builds a day.", "", [line]), WAS, *DAYS, old="A project can start 90 builds a day."), letters.withdrawn("A project can start 40 builds a day.", [line], *DAYS, was_wrong=True)):
        assert letters.length(text) <= 120 and "… A project can start 40 builds a day. …" in text, text
        assert all(piece.removeprefix("Builds: ") in PARAGRAPH for piece in letters.quotes(text)), "and every word of it is on the page"


@pytest.mark.parametrize(("text", "said", "shown"), [
    ("Builds are quick. Pro has 40 builds a day. Files are kept.", "Pro has 40 builds a day.", "… Pro has 40 builds a day. …"), ("Pro has 40 builds. It costs $9. Files are kept.", "Pro has 40 builds and costs $9.", "Pro has 40 builds. It costs $9. …"),
    ("Pro has 40 builds. This applies only to new teams. Files are kept.", "Pro has 40 builds.", "Pro has 40 builds. This applies only to new teams. …"), ("Pro has 40 builds. Files are kept. Ask if you need more.", "Pro has 40 builds, and more if you ask.", "Pro has 40 builds. … Ask if you need more."),
    ("Pro has 40 builds. If you joined before March 1, 2025, you keep 90. Files are kept.", "Pro has 40 builds.", "Pro has 40 builds. If you joined before March 1, 2025, you keep 90. …"),
    ("Plan: Pro. Builds: 40. Files: 5 GB. Seats: 3.", "Pro has 40 builds.", "Plan: Pro. Builds: 40. …"), ("Pro has 40 builds.", "Pro has 40 builds.", "Pro has 40 builds."), ("Files are kept. Payments are not refunded. Pro is new.", "Payments are not refunded.", "… Payments are not refunded. …"),
])  # fmt: skip
def test_what_stays_of_a_line_that_is_cut(text, said, shown):
    """The figures of the answer, the name of the row, a condition that the answer names, and a sentence that limits the one before it."""
    assert letters._only_what_decides(text, said) == shown


@pytest.mark.parametrize("closing", [letters.CHECKED, letters.CONFIRMED, letters.APPROVED, letters.AMOUNTS, letters.SENT, letters.by_script(letters.APPROVED), letters.by_script(letters.SENT)])
def test_the_closing_sentence_is_short(closing):
    assert len(closing.split()) <= 20 and ("person approved" in closing) is (closing in (letters.APPROVED, letters.SENT))


@pytest.mark.parametrize(("old", "now", "quoted"), [
    ("Yes. On Pro, storage is capped at 5 GB. These limits start on March 1, 2025.", "Yes. Pro has no cap.", "Yes. On Pro, storage is capped at 5 GB. These limits start on March 1, 2025."),
    ("Pro includes 5 seats. It costs $9.", "Pro includes 5 seats. It costs $12.", "… It costs $9."),
    ("Pro includes 5 seats. The limits start on March 1, 2025.", "Pro includes 5 seats. The limits start on April 1, 2025.", "… The limits start on March 1, 2025."),
    ("Seats are free. Guests are free.", "Seats are free. Guests are not.", "Seats are free. Guests are free."),
    ("Pro has unlimited builds. Storage is 5 GB.", "Pro includes 200 builds. Storage is 5 GB.", "Pro has unlimited builds. …"),
    ("Pro allows 100 builds per hour. Storage is 5 GB.", "Pro allows 100 builds per 6 hours. Storage is 5 GB.", "Pro allows 100 builds per hour. …"),
])  # fmt: skip
def test_of_the_old_answer_the_letter_quotes_what_changed(old, now, quoted):
    text = letters.corrected(written(now, "", [{"page": "p", "under": "", "text": now}]), WAS, *DAYS, old=old)
    assert letters.TOLD.search(text)[1] == quoted


@pytest.mark.parametrize(("old", "gone", "page", "now", "quoted"), [
    # the new answer speaks of what changed, and the rest of the old one still stands on the page
    ("Pro has unlimited pulls. Storage on Pro is 5 GB.", "Pro has unlimited pulls.", "Pro includes 25,000 pulls per month.\n\nStorage on Pro is 5 GB.", "Pro includes 25,000 pulls per month.", "Pro has unlimited pulls. …"),
    ("Pro allows 100 pulls per hour. Storage on Pro is 5 GB.", "Pro allows 100 pulls per hour.", "Pro allows 100 pulls per 6 hours.\n\nStorage on Pro is 5 GB.", "Pro allows 100 pulls per 6 hours.", "Pro allows 100 pulls per hour. …"),
    ("Pro costs $9 per month. It includes 25,000 pulls per month.", "Pro costs $9 per month.", "Pro costs $11 per month.\n\nPro includes 25,000 pulls per month.", "Pro costs $11 per month.", "Pro costs $9 per month. …"),
    ("Refunds are given on request. Pro costs $9 per month.", "Refunds are given on request.", "Refunds are never given.\n\nPro costs $9 per month.", "Refunds are never given.", "Refunds are given on request. …"),
    # the same figure stands there for another plan, or for another thing
    ("Pro costs $9 per month. It includes 25,000 pulls per month.", "Pro includes 25,000 pulls per month.", "Pro costs $9 per month.\n\nPro has unlimited pulls.\n\nTeam includes 25,000 pulls per month.", "Pro has unlimited pulls.", "… It includes 25,000 pulls per month."),
    ("Pro costs $9 per month. Storage on Pro is 5 GB.", "Storage on Pro is 5 GB.", "Pro costs $9 per month.\n\nOn Pro an image may have 5 GB.\n\nStorage on Pro is 8 GB.", "Storage on Pro is 8 GB.", "… Storage on Pro is 5 GB."),
    # the same figure stands there for people without an account, and the new answer gives another one. The letter quoted the storage alone
    ("Personal allows 100 pulls per 6 hours when you are signed in. Storage on Personal is 2 GB. Failed pulls are free.", "Storage on Personal is 2 GB.", "Personal allows 200 pulls per 6 hours when you are signed in.\n\nAll unauthenticated users, including unauthenticated Personal users, get 100 pulls per 6 hours per IPv4 address.\n\nStorage on Personal is 5 GB.\n\nFailed pulls are free.",
     "Personal allows 200 pulls per 6 hours when you are signed in.", "Personal allows 100 pulls per 6 hours when you are signed in. Storage on Personal is 2 GB. …"),
    # a long answer, whose sentence without a figure is the one that changed
    ("On Pro, the refund goes to the card that you paid with, and our team sends it on the day that you ask. A build may run for up to 30 minutes if it is started by hand. A build may run for up to 15 minutes if it is started by a schedule.",
     "On Pro, the refund goes to the card that you paid with, and our team sends it on the day that you ask. A build may run for up to 30 minutes if it is started by hand. A build may run for up to 15 minutes if it is started by a schedule.",
     "On Pro, the refund goes to your balance. A build may run for up to 30 minutes if it is started by hand. A build may run for up to 15 minutes if it is started by a schedule.", "On Pro, the refund goes to your balance.",
     "On Pro, the refund goes to the card that you paid with, and our team sends it on the day that you ask. …"),
    # a sentence that leans on the one that changed, and a day that changed as well
    ("Pro includes 25,000 pulls per month. Anything above that is charged at an on-demand rate.", "Pro includes 25,000 pulls per month.", "Pro has unlimited pulls.", "Pro has unlimited pulls.", "Pro includes 25,000 pulls per month. Anything above that is charged at an on-demand rate."),
    ("Storage on Pro is 5 GB. This starts on March 1, 2025.", "Storage on Pro is 5 GB.", "Storage on Pro is 8 GB.\n\nThe limits start on April 1, 2025.", "Storage on Pro is 8 GB.", "Storage on Pro is 5 GB. This starts on March 1, 2025."),
])  # fmt: skip
def test_a_letter_calls_no_sentence_out_of_date_that_still_stands(tmp_path, old, gone, page, now, quoted):
    """The letter quoted "… Storage on Pro is 5 GB." as out of date, because the new answer did not repeat it, and left out the sentence that had changed."""
    (tmp_path / "2025-06-01").mkdir()
    (tmp_path / "2025-06-01" / "limits.md").write_text(f"# Limits\n\n{page}\n", encoding="utf-8")
    here = Pages("x", tmp_path, "2025.6.1", replace(HERE.names, plans=("Personal", "Pro", "Team"), paid=("Pro", "Team")))
    lines = [s.line() for s in here.statements() if s.text.startswith(now)]
    text = letters.corrected(written(now, "", lines), [{"page": "Limits", "under": "", "text": gone}], *DAYS, old=old, pages=here, question="What does Pro include?")
    assert lines and letters.TOLD.search(text)[1] == quoted


@pytest.mark.parametrize(("note", "stays"), [
    ("The page said 40 pulls per hour. It now says 200 pulls per 6 hours.", False),
    ("The limit was 40 images per hour, not 200.", False),
    ("It now counts only if you are signed in.", True),  # a condition that the answer does not name
    ("The page now gives 200 pulls per 6 hours, and 300 from May.", True),
    ("The page now speaks of tokens as well.", True),
])  # fmt: skip
def test_the_note_on_what_changed_stays_if_it_says_more(note, stays):
    assert (f"What changed: {note}" in letters.corrected(written(NEWS.replace(" when signed in", ""), note, LINES[:1]), WAS, *DAYS, old=OLD.replace(" when signed in", ""), pages=HERE)) is stays


def test_a_figure_that_is_gone_is_named_as_gone():
    """The answer speaks of the number of repositories, and the person was told a size."""
    lines = [{"page": "Plans", "under": "", "text": "Docker Pro has unlimited private repositories."}]
    was = [{"page": "Plans", "under": "", "text": "Docker Pro has private repositories with up to 5 GB of storage."}]
    say = lambda answer: letters.corrected(written(answer, "The page said 5 GB for private storage. It no longer gives that figure.", lines), was, *DAYS, old="On Docker Pro you get private repositories with up to 5 GB of storage.", pages=HERE)  # noqa: E731
    assert "What changed: The page said 5 GB for private storage. It no longer gives that figure." in say("Docker Pro has unlimited private repositories.")
    assert "What changed" not in say("Docker Pro has unlimited private repositories. The page no longer states a size for them."), "the answer says it itself"
    said = written("Docker Pro has unlimited private repositories.", "", lines)
    for note in ("", "Private repositories are unlimited now.", "The page no longer speaks of add-ons."):
        said.result.changed = note
        text = letters.corrected(said, was, *DAYS, old="On Docker Pro you get private repositories with up to 5 GB of storage.", pages=HERE)
        assert "What changed: " in text and "The page no longer gives 5 GB." in text and letters.answer_in(text) == said.result.answer, "a model wrote the note, and did not say it"
        text = letters.corrected(said, was, *DAYS, old="On Docker Pro you get private repositories with up to 5 GB of storage. The first setup is 10 minutes long.", pages=HERE)
        assert "no longer gives 5 GB." in text and "10 minutes." not in text.partition('" ')[2], "no page ever gave these minutes, so none has dropped them"
    assert "no longer gives 5 GB." in letters.corrected(written("Docker Pro has unlimited private repositories, and is no longer in beta.", "", lines), was, *DAYS, old="On Docker Pro you get private repositories with up to 5 GB of storage.", pages=HERE)


def test_a_cut_never_takes_a_condition_away():
    said, long = "Pro includes 200 builds per month.", "Starting April 1, 2025, only for teams that pay by the year, seats are free. Pro includes 200 builds per month."
    line = {"page": "", "under": "", "text": long}
    assert letters._tighter(line, f"From April 1, 2025, {said}")["text"] == long
    assert letters._tighter(line | {"text": long.replace("only for", "for")}, f"From April 1, 2025, {said}")["text"] == f"Starting April 1, 2025, … {said}"
    leans = "Pro includes 200 builds per month. This is only so for teams that pay by the year. Seats are free for all of them, and guests as well."
    assert letters.excerpt(line | {"text": leans}, said)["text"] == f"{said} This is only so for teams that pay by the year. …"
    many = "Pro includes 200 builds per month for each workspace that belongs to the account of the person who pays, and our team in Berlin is proud of how quickly all of them run on the machines there, but only if the workspace is not archived; archived ones have none."
    assert letters._tighter(line | {"text": many}, said)["text"] == many.replace("and our team in Berlin is proud of how quickly all of them run on the machines there,", "…").replace(" archived ones have none.", " …")


@pytest.mark.parametrize(("starts", "gives"), [
    ("Starting April 1, 2025, Team members get all their pulls for free.", "Pro accounts have 100 pulls per hour, and this has been so since we began."),
    ("Starting April 1, 2025, Team members get all their pulls for free.", "Pro accounts still have 100 pulls per hour."),
    ("Starting April 1, 2025, existing customers move to the new prices.", "Pro accounts have 100 pulls per hour."),
])  # fmt: skip
def test_a_day_is_not_pulled_in_front_of_a_figure_that_did_not_begin_then(starts, gives):
    """ "Starting April 1, 2025, … Pro accounts still have 100 pulls per hour." reads as if the page said that they get them from April on."""
    line = {"page": "", "under": "", "text": f"{starts} {gives}"}
    assert letters._tighter(line, "From April 1, 2025, Pro accounts have 100 pulls per hour.")["text"] == line["text"]


@pytest.mark.parametrize("limits", ["but customers who signed up before March keep the old quota of the plan they had at that time.", "and older accounts must ask our support team first."])
def test_a_cut_keeps_what_the_page_says_for_other_customers(limits):
    """Whoever gets the letter may be one of them."""
    said = "Pro includes 100 GB of storage."
    line = {"page": "", "under": "", "text": f"Pro includes 100 GB of storage for each of the workspaces that belong to the account of the person who pays the bill, and our team in Berlin is proud of that, {limits}"}
    assert letters._tighter(line, said)["text"] == line["text"].replace("and our team in Berlin is proud of that,", "…")


@pytest.mark.parametrize("limits", ["Customers from before March 2024 keep their old quota.", "It requires a yearly plan.", "This is subject to fair use."])
def test_a_sentence_that_limits_the_one_before_it_stays(limits):
    said = "Pro includes 100 GB of storage."
    line = {"page": "", "under": "", "text": f"{said} {limits} We are happy to help you with this, and with all other questions."}
    assert letters.excerpt(line, said)["text"] == f"{said} {limits} …"


def test_the_line_with_the_condition_of_the_answer_stays():
    lines = [{"page": "Plans", "under": "", "text": "Docker Pro includes 25,000 pulls per month."}, {"page": "Plans", "under": "", "text": "The included pulls are only for accounts that pay by the year."}]
    say = lambda more: letters.corrected(written(f"Docker Pro includes 25,000 pulls per month{more}", "", lines), WAS, *DAYS, old="Docker Pro includes 10,000 pulls per month.", pages=HERE)  # noqa: E731
    assert "only for accounts that pay by the year" in say(", only if you pay by the year.") and "pay by the year" not in say(".")


def test_the_link_belongs_to_the_line_that_decides(tmp_path):
    """The page of the first line has no address in service.json, and the letter then gave the address of the second one, which says nothing about it."""
    (tmp_path / "2025-06-01").mkdir()
    for name, text in {"storage": "Pro has 5 GB of storage.", "usage": "Pro has 7 seats.", "all": "Pro has 5 GB of storage.", "both": "Pro has 5 GB of storage.\n\nPro has 9 builds.", "builds": "Pro has 9 builds."}.items():
        (tmp_path / "2025-06-01" / f"{name}.md").write_text(f"# {name.title()}\n\n{text}\n", encoding="utf-8")
    sources = {f"{name}.md": f"https://a.example/{name}/" for name in ("usage", "all", "both")}
    (tmp_path / "service.json").write_text(json.dumps({"name": "x", "sources": sources}), encoding="utf-8")
    there = Pages("x", tmp_path, "2025.6.1", Names(plans=("Pro",)), where=tuple(sources.values()))
    storage, seats, builds = (next(s.line() for s in there.statements() if s.page == page) for page in ("Storage", "Usage", "Builds"))
    assert letters._look([storage, seats], there) == [f"{letters.LOOK}https://a.example/all/"] and letters._look([seats, storage], there) == [f"{letters.LOOK}https://a.example/usage/"]
    assert letters._look([storage, builds], there) == [f"{letters.LOOK}https://a.example/both/"], "of two pages with the first line, the one that holds the second as well"


def test_a_letter_that_takes_a_part_back_says_which_line_still_holds_and_which_is_the_rule_now():
    still, about = [{"page": "Plans", "under": "", "text": "Docker Pro has 3 projects."}], [{"page": "Plans", "under": "", "text": "Storage is subject to fair use."}]
    say = lambda **more: letters.withdrawn("Docker Pro has 3 projects with up to 5 GB each.", [{"page": "Plans", "under": "", "text": "Docker Pro has 3 projects with up to 5 GB each."}], *DAYS, then="21 January 2025", pages=HERE, lost=["5 GB"], **more)  # noqa: E731
    assert "The pages still say this:\n\n> Docker Pro has 3 projects.\n\nWhat they say about it now:\n\n> Storage is subject to fair use.\n\n" in say(still=still, about=about)
    assert "about it now" not in say(still=still) and "still say" not in say(about=about) and "about it now" not in say(still=[*still, still[0] | {"text": "Docker Pro has 4 seats."}], about=about)


def test_the_link_leads_to_a_page_that_holds_the_line(tmp_path):
    """service.json names no address for the page on storage. The letter then named every page that was read, three links in a row."""
    (tmp_path / "2025-06-01").mkdir()
    texts = {"storage": "# Storage\n\n| Plan | Seats | Storage |\n|---|---|---|\n| Pro | 9 | 5 GB |\n", "usage": "# Usage\n\n| User type | Pulls | Storage |\n|---|---|---|\n| Pro (signed in) | 7 | 5 GB |\n", "other": "# Other\n\nWe like whales.\n"}
    for name, text in texts.items():
        (tmp_path / "2025-06-01" / f"{name}.md").write_text(text, encoding="utf-8")
    sources = {"other.md": "https://a.example/other/", "usage.md": "https://a.example/usage/"}
    (tmp_path / "service.json").write_text(json.dumps({"name": "x", "sources": sources}), encoding="utf-8")
    there = Pages("x", tmp_path, "2025.6.1", Names(plans=("Pro",)), where=tuple(sources.values()))
    row = next(s for s in there.statements() if s.page == "Storage").line()
    assert letters._look([row], there) == [f"{letters.LOOK}https://a.example/other/ and https://a.example/usage/"], "it says 9 seats, and no other page does"
    assert letters._look([row | {"text": "Plan: Pro. … Storage: 5 GB."}], there) == [f"{letters.LOOK}https://a.example/usage/"]


def test_a_letter_that_the_script_of_a_recording_approved_names_no_person():
    for write in SHAPES.values():
        text = letters.by_script(write())
        assert "person approved" not in text and letters.by_script(text) == text and letters.answer_in(text) == letters.answer_in(write())


@pytest.mark.parametrize("greeting", ["Hi,", "Dear customer,", "Good day,"])
@pytest.mark.parametrize("shape", SHAPES)
def test_a_service_may_greet_and_sign(monkeypatch, shape, greeting):
    """Every reader of a letter still finds the answer in it, and a first answer in a chat has neither."""
    plain, name = SHAPES[shape](), "Your Docker Hub team"
    monkeypatch.setitem(globals(), "HERE", replace(HERE, greeting=greeting, signature=name))
    text = SHAPES[shape]()
    if not letters.BEGINS.match(plain):
        assert text == plain
        return
    assert text.startswith(f"{greeting}\n\nOn 10 February 2025 I ") and text.endswith(f"https://service.example/support\n\n{name}") and letters.length(text) <= 120
    assert letters.answer_in(text) == letters.answer_in(plain) and outbox.clean(text, "", True) == outbox.clean(plain, "", True) and letters.quotes(text) == letters.quotes(plain)
    assert evals.withdrawn_words(text) == evals.withdrawn_words(plain) and (edited.answer(text) == edited.answer(plain) or "The page, as it stood" not in plain)
    assert not edited.moved(text, text) and outbox.for_somebody_else(text) == text
    assert twins.for_day(text, text, "2025-02-10", "2025-02-12").startswith(f"{greeting}\n\nOn 12 February 2025 I "), "the next customer with the same answer got it on another day"


def test_the_greeting_comes_from_the_file_of_the_service(tmp_path):
    (tmp_path / "2025-06-01").mkdir()
    (tmp_path / "2025-06-01" / "limits.md").write_text(f"# Limits\n\n{NEWS}\n", encoding="utf-8")
    say = lambda **more: (tmp_path / "service.json").write_text(json.dumps({"name": "x"} | more), encoding="utf-8") and letters.corrected(written(), WAS, *DAYS, old=OLD, pages=from_pages(tmp_path).lab("2025.6.1"))  # noqa: E731
    without = say()
    assert without == say(letters={}) == say(letters={"greeting": "", "signature": " "}) and without.startswith("On ")
    assert say(letters={"greeting": " Hi, ", "signature": "Kind regards,\n\nYour Docker Hub team"}) == f"Hi,\n\n{without}\n\nKind regards,\nYour Docker Hub team"
    assert say(letters={"signature": "Your Docker Hub team"}) == f"{without}\n\nYour Docker Hub team"


@pytest.mark.parametrize(("said", "why"), [
    ({"greeting": "Hi {name},"}, "the greeting of the letters holds a placeholder"), ({"greeting": "Dear [customer],"}, "holds a placeholder"), ({"signature": "<your team>"}, "the signature of the letters holds a placeholder"),
    ({"greeting": "Hi %s,"}, "holds a placeholder"), ({"greeting": "Dear customer name,"}, "holds a placeholder"),
    ({"greeting": "Hi,\nand welcome"}, "longer than 6 words or 1 line."), ({"signature": "One\nTwo\nThree"}, "longer than 12 words or 2 lines."), ({"signature": "word " * 13}, "longer than 12 words"),
    ({"signature": "Call us, 0800 123"}, 'belongs in "contact"'), ({"signature": "help@service.example"}, 'belongs in "contact"'), ({"greeting": 'Hi "you",'}, "quotation mark"), ({"greeting": "Hi Ann,"}, "has to fit everybody"), ({"greeting": "Thanks for asking,"}, "has to fit everybody"),
    ({"greeting": 5}, "each as text"), ({"farewell": "Bye"}, "and nothing else"), ("Hi,", "and nothing else"),
])  # fmt: skip
def test_a_greeting_that_cannot_go_out_is_refused_when_the_folder_is_read(tmp_path, said, why):
    (tmp_path / "2025-06-01").mkdir()
    (tmp_path / "service.json").write_text(json.dumps({"name": "x", "letters": said}), encoding="utf-8")
    with pytest.raises(ValueError, match="service.json") as refused:
        from_pages(tmp_path)
    assert why in str(refused.value)
