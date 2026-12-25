"""The letters go out from a file that somebody downloaded on the desk, and a bot is connected as well. Nobody gets a letter twice. No model and no network."""
from test_handover import approved, as_file, asked, desk, folder, given, load, quiet, rows  # noqa: F401

from putright.forget import forget
from putright.store import Store


def files(client):
    return client.get("/api/desk").json()["files"]


def test_the_letters_of_a_file_are_sent_and_no_bot_gets_them(approved):  # noqa: F811
    assert files(approved) == []
    (letter,) = as_file(approved)
    (file,) = files(approved)
    assert letter["send"] == "yes" and (file["letters"], file["sent"]) == (1, 0) and rows(approved)[0]["send"], "downloading alone claims nothing"
    assert approved.post(f"/api/file/{file['id']}/sent", json={"by": "Kim"}).raise_for_status().json() == {"letters": 1, "others": []}
    (row,) = rows(approved)
    assert (row["send"], row["message"], row["sent_by"], row["new_answer"]) == (False, "", "the file from the desk", "The Free plan allows 5 exports per day."), "the bot still learns the new answer"
    assert approved.post("/api/sent", json={"numbers": [row["number"]], "channel": "chat"}).json()["others"] == [{"number": row["number"], "sent_by": "the file from the desk"}]
    assert (files(approved)[0]["letters"], files(approved)[0]["sent"]) == (0, 1)
    assert approved.get("/api/desk").json()["events"][0]["text"] == "Kim says that 1 letter from the file is sent. No bot gets it any more."


def test_that_was_a_mistake(approved):  # noqa: F811
    as_file(approved)
    number = files(approved)[0]["id"]
    approved.post(f"/api/file/{number}/sent", json={}).raise_for_status()
    assert approved.post(f"/api/file/{number}/sent", json={"sent": False}).raise_for_status().json()["letters"] == 1
    assert rows(approved)[0]["send"] and files(approved)[0]["letters"] == 1


def test_only_the_letters_that_were_in_the_file(approved):  # noqa: F811
    """Somebody approves another one between the download and the click."""
    as_file(approved)
    first = files(approved)[0]["id"]
    approved.post("/api/answers", json=[given(77, "bob")]).raise_for_status()
    quiet(approved)
    approved.post(f"/api/approve/{next(r['id'] for r in approved.get('/api/desk').json()['repairs'] if r['person'] == 'bob')}", json={}).raise_for_status()
    approved.post(f"/api/file/{first}/sent", json={}).raise_for_status()
    assert {r["person"]: r["send"] for r in rows(approved)} == {"ann": False, "bob": True}


def test_what_a_bot_had_sent_before_is_named(approved):  # noqa: F811
    as_file(approved)
    (row,) = rows(approved)
    approved.post("/api/sent", json={"numbers": [row["number"]], "channel": "chat"}).raise_for_status()
    assert approved.post(f"/api/file/{files(approved)[0]['id']}/sent", json={}).json() == {"letters": 0, "others": [{"number": row["number"], "sent_by": "chat"}]}


def test_a_letter_that_is_out_of_date_by_now_was_sent_all_the_same(approved):  # noqa: F811
    """The next correction has to know that this person got it."""
    as_file(approved)
    load(approved, "2026.9.1")
    assert approved.post(f"/api/file/{files(approved)[0]['id']}/sent", json={}).json()["letters"] == 1
    assert approved.store.one("select sent_by, unsent from deliveries") == {"sent_by": "the file from the desk", "unsent": 0}


def test_an_unknown_file(approved):  # noqa: F811
    assert approved.post("/api/file/9/sent", json={}).status_code == 404


def test_whoever_is_forgotten_leaves_the_file_as_well(approved):  # noqa: F811
    as_file(approved)
    assert forget(approved.store, "ann")["files"] == 1 and files(approved) == []


def test_the_same_letter_in_two_files(approved):  # noqa: F811
    """It was counted twice, and "Not sent after all" for the second file let a bot send what had gone out with the first."""
    as_file(approved)
    as_file(approved)
    second, first = (f["id"] for f in files(approved))
    approved.post(f"/api/file/{first}/sent", json={}).raise_for_status()
    (row,) = rows(approved)
    twice = approved.post(f"/api/file/{second}/sent", json={}).json()
    assert twice == {"letters": 0, "others": [{"number": row["number"], "sent_by": "the file from the desk"}]}, "this person may have got it twice, so it is named"
    assert approved.post(f"/api/file/{second}/sent", json={"sent": False}).json()["letters"] == 0 and not rows(approved)[0]["send"]
    assert approved.post(f"/api/file/{first}/sent", json={"sent": False}).json()["letters"] == 1 and rows(approved)[0]["send"]


def test_a_ledger_that_did_not_keep_which_file_went_out(approved):  # noqa: F811
    as_file(approved)
    approved.post(f"/api/file/{files(approved)[0]['id']}/sent", json={}).raise_for_status()
    approved.store.db.execute("alter table files drop column went")
    again = Store(approved.store.db.execute("pragma database_list").fetchone()["file"])
    assert again.files()[0]["sent"] == 1 and again.sent_from_file(1, False) == ([1], [])
