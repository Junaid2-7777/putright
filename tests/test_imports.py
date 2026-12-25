"""Files of past answers as people really have them. The small exports here are made up, in the form that Zendesk, Slack and GitHub describe in public."""
import csv
import json
import random

import pytest

from putright.tie import read

ROW = "How many exports are free?,Ten a day.,2025-02-03"


@pytest.fixture
def given(tmp_path):
    """Writes a file and reads it."""

    def write(name, content, order=""):
        file = tmp_path / name
        file.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return read(file, order)

    return write


def test_a_missing_file_is_named(tmp_path):
    with pytest.raises(ValueError, match="There is no file .*nope.csv. Look at the name"):
        read(tmp_path / "nope.csv")


@pytest.mark.parametrize("letters", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "cp1252"])
@pytest.mark.parametrize("mark", [",", ";", "\t", "|"])
def test_every_common_table_is_read(given, letters, mark):
    rows = [["question", "answer", "date"], ["What does Müller's café plan cost?", "It costs €5, and that is all; no more.", "2025-02-03"]]
    text = "\r\n".join(mark.join(f'"{cell}"' for cell in row) for row in rows) + "\r\n"
    [row] = given("a.csv", text.encode(letters))
    assert (row["question"], row["answer"], row["date"], row["open"]) == (*rows[1], None)


def test_an_excel_workbook_is_no_table(given):
    with pytest.raises(ValueError, match="a.csv is a packed file, such as an Excel workbook"):
        given("a.csv", b"PK\x03\x04 and so on")


@pytest.mark.parametrize("header", ["question,answer,date,person,open", "Asked,Reply,created_at,Customer,Status", "customer_question,response,Answered At,email,is open", "Prompt,Bot Answer,Timestamp,user_id,state"])
def test_columns_with_an_obvious_name_are_found_and_named(given, header):
    found = given("a.csv", f"{header}\n{ROW},c-7,open\n")
    assert found == [{"question": "How many exports are free?", "answer": "Ten a day.", "date": "2025-02-03", "person": "c-7", "open": True}]
    assert bool(found.told()) == (not header.startswith("question,")), "a name that had to be guessed is said"


def test_a_column_that_is_missing_is_named_with_those_that_are_there(given):
    with pytest.raises(ValueError, match="a.csv needs the columns question, answer, date; missing: answer. It has: question, text, date."):
        given("a.csv", f"question,text,date\n{ROW}\n")


def test_a_bad_row_is_left_out_and_counted(given):
    text = f'sep=,\nquestion,answer,date\n{ROW}\n\n,,\nAnd now?,,2025-02-03\n"Two\nlines?",Yes.,2025-02-04\nWhen?,Soon.,yesterday\nWhat?,That.,2025-02-31\n{ROW}\n'
    found = given("a.csv", text)
    assert [r["date"] for r in found] == ["2025-02-03", "2025-02-04", "2025-02-03"] and len({r["person"] for r in found}) == 3
    assert found.skipped == ["Line 6: the answer is empty", "Line 9: the date 'yesterday' is not YYYY-MM-DD", "Line 10: the date '2025-02-31' is not YYYY-MM-DD"]
    assert found.told() == ["3 rows were left out. Line 6: the answer is empty. Line 9: the date 'yesterday' is not YYYY-MM-DD. Line 10: the date '2025-02-31' is not YYYY-MM-DD."]
    with pytest.raises(ValueError, match="holds no answer that can be used. 1 row was left out. Line 2: the answer is empty."):
        given("b.csv", "question,answer,date\nWhat?,,2025-02-03\n")


@pytest.mark.parametrize(("written", "day"), [("2025-02-03T23:10:00Z", "2025-02-03"), ("2025/2/3", "2025-02-03"), ("3 Feb 2025", "2025-02-03"), ("February 3, 2025", "2025-02-03"), ("Mon, 03 Feb 2025 14:05:00 +0000", "2025-02-03"), ("03.02.2025 14:05", "2025-02-03"), ("1738584000", "2025-02-03"), ("1738584000123", "2025-02-03"), ("25/02/2025", "2025-02-25"), ("02/25/2025", "2025-02-25"), ("3/3/2025", "2025-03-03")])
def test_a_day_that_can_be_read_in_one_way_is_read(given, written, day):
    assert given("a.csv", f'question,answer,date\nWhat?,That.,"{written}"\n')[0]["date"] == day


def test_a_day_that_can_be_read_in_two_ways_is_never_guessed(given):
    two_ways = "question,answer,date\nWhat?,That.,03/02/2025\n"
    with pytest.raises(ValueError, match=r"a.csv: Line 2 says 03/02/2025, and that can be read in two ways. Start again with --dates day-first \(03/02/2025 is 3 February\) or --dates month-first"):
        given("a.csv", two_ways)
    assert given("a.csv", two_ways, "day-first")[0]["date"] == "2025-02-03" and given("a.csv", two_ways, "month-first")[0]["date"] == "2025-03-02"
    found = given("a.csv", two_ways + "Why?,So.,02/25/2025\n")
    assert [r["date"] for r in found] == ["2025-03-02", "2025-02-25"] and found.told() == ["Days are read month-first, because line 3 says 02/25/2025."], "another row settles it, and the log says so"
    with pytest.raises(ValueError, match="two ways"):
        given("a.csv", two_ways + "Why?,So.,02/25/2025\nHow?,So.,25/02/2025\n")


def test_json_and_json_lines(given):
    one, two = {"question": "What?", "answer": "That.", "date": "2025-02-03", "user": {"email": "c-1"}}, {"question": "Why?", "answer": "So.", "date": "2025-02-04"}
    for text in (json.dumps([one, two]), json.dumps({"answers": [one, two]}, indent=1), f"{json.dumps(one)}\n\n{json.dumps(two)}\n"):
        found = given("a.json", text)
        assert [(r["question"], r["date"]) for r in found] == [("What?", "2025-02-03"), ("Why?", "2025-02-04")] and found[0]["person"] == "c-1"
    found = given("a.jsonl", f"{json.dumps(one)}\n{{broken\n{json.dumps(two | {'answer': None})}\n")
    assert len(found) == 1 and found.skipped == ["Line 2: this is no JSON", "Object 2: the answer is empty"]


def ticket(number, comments, **more):
    return {"ticket": {"id": number, "subject": "My plan", "created_at": "2025-02-03T09:00:00Z", "requester_id": 7, "status": "solved", "comments": [dict(zip(("author_id", "public", "created_at", "plain_body"), c, strict=True)) for c in comments], **more}}


def test_a_zendesk_export(given):
    """Each line is a ticket. The answer is the first public reply by somebody else than the customer."""
    asked = (7, True, "2025-02-03T09:00:00Z", "How many exports are free?")
    lines = [
        ticket(1, [asked, (9, False, "2025-02-03T09:05:00Z", "Does anybody know?"), (8, True, "2025-02-03T09:07:00Z", "I wonder too."), (9, True, "2025-02-04T10:00:00Z", "Ten a day."), (9, True, "2025-02-05T10:00:00Z", "Glad to help.")], collaborator_ids=[8]),
        ticket(2, [asked, (9, False, "2025-02-03T09:05:00Z", "Only for us.")], status="open"),
        {"ticket": {"id": 3, "requester_id": 7, "subject": "Large"}},
        ticket(4, [(9, True, "2025-02-01T10:00:00Z", "Welcome!"), asked, (9, True, "2025-02-06T10:00:00Z", "Twenty a day.")], status="pending"),
    ]
    for text in ("\n".join(map(json.dumps, lines)), json.dumps({"tickets": lines}), json.dumps([line["ticket"] for line in lines])):
        found = given("tickets.json", text)
        assert found == [
            {"question": "My plan\n\nHow many exports are free?", "answer": "Ten a day.", "date": "2025-02-04", "person": "7", "open": False, "ticket": "1"},
            {"question": "My plan\n\nHow many exports are free?", "answer": "Twenty a day.", "date": "2025-02-06", "person": "7", "open": True, "ticket": "4"},
        ]
        assert found.skipped == ["Ticket 2: no public reply to the customer", "Ticket 3: it holds no comments"]


def test_a_ticket_that_an_agent_opened(given):
    """For somebody who called. The agent's note is what was asked, and never the answer. If nobody replied to it, there is none."""
    noted = (9, True, "2025-02-03T09:00:00Z", "She asks how many exports are free.")
    lines = [ticket(1, [noted, (9, True, "2025-02-03T10:00:00Z", "Ten a day.")], description=noted[3]), ticket(2, [noted], description=noted[3]),
             ticket(3, [(9, False, "2025-02-03T09:00:00Z", "Only for us."), (9, True, "2025-02-03T10:00:00Z", "Twenty a day.")], description="Only for us.")]  # fmt: skip
    found = given("tickets.json", json.dumps(lines))
    assert [(r["ticket"], r["answer"]) for r in found] == [("1", "Ten a day."), ("3", "Twenty a day.")] and found.skipped == ["Ticket 2: no public reply to the customer"]


def test_a_file_that_holds_the_question_as_the_description_only(given):
    """Zendesk repeats the description as the first comment. Other programs that write such files do not, and then the only comment is the answer."""
    (row,) = given("tickets.json", json.dumps([ticket(1, [(9, True, "2025-02-03T10:00:00Z", "Ten a day.")], description="How many exports are free?")]))
    assert (row["question"], row["answer"]) == ("My plan\n\nHow many exports are free?", "Ten a day.")


def test_a_ticket_that_putright_opened_is_no_answer(given):
    said = [(9, True, "2025-02-03T09:00:00Z", "On 6 January I told you ten."), (7, True, "2025-02-03T10:00:00Z", "Thanks."), (9, True, "2025-02-03T11:00:00Z", "You are welcome.")]
    found = given("tickets.json", json.dumps([ticket(1, said, external_id="putright-12ab-3"), ticket(2, said, external_id="crm-5")]))
    assert [r["ticket"] for r in found] == ["2"] and found.skipped == ["Ticket 1: Putright opened it for a letter"]


@pytest.mark.parametrize("name", ["ticket", "Ticket ID", "conversation_id"])
def test_a_table_may_number_its_conversations(given, name):
    (row,) = given("past.csv", f"question,answer,date,{name}\n{ROW},4711\n")
    assert row["ticket"] == "4711"
    (row,) = given("past.json", json.dumps([{"question": "How many?", "answer": "Ten.", "date": "2025-02-03", name: 4711}]))
    assert row["ticket"] == "4711"


def test_a_github_export(given):
    said = lambda login, role, text, **more: {"author": {"login": login}, "authorAssociation": role, "body": text, "createdAt": "2025-02-04T10:00:00Z", "isMinimized": False} | more  # noqa: E731
    issue = lambda number, *comments: {"number": number, "title": "How many exports are free?", "body": "<!-- Fill this in. -->\nI need twelve.", "author": {"login": "ann"}, "createdAt": "2025-02-03T09:00:00Z", "state": "OPEN", "comments": list(comments)}  # noqa: E731
    found = given("issues.json", json.dumps([
        issue(1, said("ann", "NONE", "Anybody?"), said("ben", "NONE", "A hundred!"), said("cat", "MEMBER", "Spam", isMinimized=True), said("dan", "MEMBER", "Ten a day.")),
        issue(2, said("helper[bot]", "NONE", "Ten a day, says the page.")),
        issue(3, said("ben", "NONE", "Same here.")),
    ]))  # fmt: skip
    assert [r["answer"] for r in found] == ["Ten a day.", "Ten a day, says the page."] and found[0]["question"] == "How many exports are free?\n\nI need twelve." and found[0]["person"] == "ann" and found[0]["open"]
    assert found.skipped == ["Issue 3: no reply by a bot or by somebody who belongs to the project"]
    with pytest.raises(ValueError, match="without their comments. Export them with: gh issue list"):
        given("issues.json", json.dumps([{"number": 1, "title": "A", "comments": 3, "comments_url": "https://api.example.com/1"}]))


def test_a_slack_channel(tmp_path):
    """A folder with a file for each day. The answer to a thread may stand in the file of the next day."""
    channel = tmp_path / "export" / "help"
    channel.mkdir(parents=True)
    (channel.parent / "users.json").write_text("[]", encoding="utf-8")
    root = "1738584000.000100"
    (channel / "2025-02-03.json").write_text(json.dumps([
        {"type": "message", "subtype": "channel_join", "user": "U1", "text": "joined", "ts": "1738580000.000100"},
        {"type": "message", "user": "U1", "text": "<@U9> how many exports are free &amp; is <https://example.com/p|this page> right?", "ts": root, "thread_ts": root, "reply_count": 2},
        {"type": "message", "user": "U1", "text": "Anybody?", "ts": "1738584100.000100", "thread_ts": root},
        {"type": "message", "user": "U3", "text": "Is anybody there?", "ts": "1738584200.000100", "thread_ts": "1738584200.000100"},
        {"type": "message", "user": "U4", "text": "Good morning", "ts": "1738584300.000100"},
    ]), encoding="utf-8")  # fmt: skip
    (channel / "2025-02-04.json").write_text(json.dumps([{"type": "message", "subtype": "bot_message", "bot_id": "B1", "text": "Ten a day.", "ts": "1738670400.000100", "thread_ts": root}]), encoding="utf-8")
    for folder in (channel, channel.parent):
        found = read(folder)
        assert found == [{"question": "how many exports are free & is this page right?", "answer": "Ten a day.", "date": "2025-02-04", "person": "U1", "open": None, "ticket": f"help {root}"}]
        assert found.skipped == ["Conversation help 1738584200.000100: no public reply to the customer"] and "Slack does not say who works for you" in found.told()[0]
    with pytest.raises(ValueError, match="Give the folder of the channel"):
        read(channel / "2025-02-03.json")
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="it is no export of a Slack channel"):
        read(tmp_path / "empty")


@pytest.mark.parametrize("more", [{"follower_ids": [9]}, {"collaborator_ids": [8, 9], "assignee_id": 9}, {"collaborator_ids": [8, 9], "email_cc_ids": [8], "follower_ids": [9]}])
def test_an_agent_who_is_in_copy_still_answers(given, more):
    """The later reply would be taken for the first one, and the one that the customer went by would never be looked at."""
    lines = [ticket(1, [(7, True, "2025-02-03T09:00:00Z", "How many exports are free?"), (9, True, "2025-02-04T10:00:00Z", "Ten a day."), (5, True, "2025-02-05T10:00:00Z", "Anything else?")], **more)]
    assert [r["answer"] for r in given("tickets.json", json.dumps(lines))] == ["Ten a day."]


PLAIN = {"question": "How many?", "answer": "Ten a day.", "date": "2025-02-03"}
TICKET = ticket(1, [(7, True, "2025-02-03T09:00:00Z", "How many?"), (9, True, "2025-02-03T10:00:00Z", "Ten a day.")], tags=["plan"])["ticket"]


@pytest.mark.parametrize("whole", [PLAIN | {"tags": ["a"]}, TICKET, {"ticket": TICKET}, {"users": [{"id": 7, "name": "Ann"}], "tickets": [TICKET]}, {"meta": {"pages": [1, 2]}, "data": {"items": [PLAIN]}}, {"columns": ["a"], "rows": [PLAIN]}])
def test_the_right_list_of_a_json_file_is_taken(given, whole):
    assert [(r["answer"], r["date"]) for r in given("a.json", json.dumps(whole))] == [("Ten a day.", "2025-02-03")]


def test_a_bot_whose_name_does_not_end_in_a_bracket(given):
    """The command that the page names leaves "[bot]" out. A mark for a machine and a note that nobody was here are no answers."""
    said = lambda login, role, text: {"author": {"login": login}, "authorAssociation": role, "body": text, "createdAt": "2025-02-04T10:00:00Z"}  # noqa: E731
    issue = lambda number, *comments: {"number": number, "title": "How many?", "body": "", "author": {"login": "ann"}, "state": "OPEN", "comments": list(comments)}  # noqa: E731
    found = given("issues.json", json.dumps([
        issue(1, said("talbot", "NONE", "A hundred!"), said("dosubot", "NONE", "Ten a day.")),
        issue(2, said("cat", "MEMBER", "<!-- triage -->"), said("stale-bot", "NONE", "This issue has been automatically marked as stale."), said("dan", "MEMBER", "Twenty a day.")),
    ]))  # fmt: skip
    assert [r["answer"] for r in found] == ["Ten a day.", "Twenty a day."]


@pytest.mark.parametrize(("row", "why"), [
    ("What, then?,2025-02-03,No, that is not so.", "more cells than there are columns"),
    ('What?,2025-02-03,"Ten a day.\nMore?,2025-02-03,Yes.', "a quotation mark is missing"),
    ("What?,2099-02-03,Ten a day.", "still to come"),
])  # fmt: skip
def test_half_an_answer_is_never_taken_for_the_whole(given, row, why):
    text = f'question,date,answer{",open" if why.startswith("a quotation") else ""}\nHow many?,2025-02-03,Ten a day.\n{row}\n'
    found = given("a.csv", text)
    assert len(found) == 1 and why in found.skipped[0]


def test_a_long_conversation_fits_in_a_cell(given):
    long = f'question,date,answer\nHow many?,2025-02-03,"{"a" * 200_000}"\n'
    assert len(given("a.csv", long)[0]["answer"]) == 200_000
    usual = csv.field_size_limit(1000)
    try:
        with pytest.raises(ValueError, match="cannot be read as a CSV"):
            given("a.csv", long)
    finally:
        csv.field_size_limit(usual)


def test_a_file_of_any_shape_is_read_or_refused_in_words(given, tmp_path):
    """No list, name or number stands where it should. Whoever gave the file gets a sentence and no fault of the program."""
    dice, odd = random.Random(5), [None, 5, "x", [], {}, [None], ["a"], {"id": 3}, True, 10**30]

    def spoil(thing):
        if dice.random() < 0.08:
            return dice.choice(odd)
        return {k: spoil(v) for k, v in thing.items()} if isinstance(thing, dict) else [spoil(v) for v in thing] if isinstance(thing, list) else thing

    issue = {"number": 1, "title": "How?", "body": "b", "author": {"login": "ann"}, "state": "OPEN", "comments": [{"author": {"login": "dan"}, "authorAssociation": "MEMBER", "body": "So.", "createdAt": "2025-02-04T10:00:00Z"}] * 2}
    thread = [{"user": "U1", "text": "How?", "ts": "1738584000.1", "thread_ts": "1738584000.1"}, {"bot_id": "B1", "text": "So.", "ts": "1738584001.1", "thread_ts": "1738584000.1"}]
    (tmp_path / "help").mkdir()
    for whole in [[PLAIN, PLAIN], {"tickets": [TICKET, {"ticket": TICKET}]}, [issue, issue], thread] * 250:
        text = json.dumps(spoil(whole))
        try:
            if whole is thread:
                (tmp_path / "help" / "2025-02-03.json").write_text(text, encoding="utf-8")
                found = read(tmp_path / "help")
            else:
                found = given("a.json", text)
            assert all(isinstance(r[k], str) for r in found for k in ("question", "answer", "date", "person")), text
        except ValueError:
            pass
    with pytest.raises(ValueError, match="needs the columns"):
        given("a.json", "[" * 100_000)
