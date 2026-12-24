"""Files of past answers as people really have them. The small exports here are made up, in the form that Zendesk, Slack and GitHub describe in public."""
import json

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
    assert (row["question"], row["answer"], row["date"], row["open"]) == (*rows[1], False)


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
            {"question": "My plan\n\nHow many exports are free?", "answer": "Ten a day.", "date": "2025-02-04", "person": "7", "open": False},
            {"question": "My plan\n\nHow many exports are free?", "answer": "Twenty a day.", "date": "2025-02-06", "person": "7", "open": True},
        ]
        assert found.skipped == ["Ticket 2: no public reply to the customer", "Ticket 3: it holds no comments"]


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
        assert found == [{"question": "how many exports are free & is this page right?", "answer": "Ten a day.", "date": "2025-02-04", "person": "U1", "open": False}]
        assert found.skipped == ["Conversation help 1738584200.000100: no public reply to the customer"] and "Slack does not say who works for you" in found.told()[0]
    with pytest.raises(ValueError, match="Give the folder of the channel"):
        read(channel / "2025-02-03.json")
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="it is no export of a Slack channel"):
        read(tmp_path / "empty")
