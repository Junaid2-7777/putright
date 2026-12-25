"""examples/zendesk.py asks Putright and Zendesk about a dozen things to post two letters. Before each of these requests something happens here, one after the other, and in the end each customer has one letter.
What can happen: the program stops, its connection breaks, a second computer does the same work, a connected bot sends whatever it can get, or a person takes a letter back and approves other words."""
import copy
import sqlite3
import time
from collections import Counter
from pathlib import Path

import httpx
import pytest
from test_handover import asked, desk, folder, quiet  # noqa: F401
from test_zendesk import approved, example, letter, start, zendesk  # noqa: F401


class Stage:
    """The same two letters again and again, as they were before anybody touched them."""

    def __init__(self, client, zendesk, closed: bool):  # noqa: F811
        self.client, self.zendesk, self.ask, self.kept = client, zendesk, client.request, sqlite3.connect(":memory:")
        zendesk.tickets[41]["status"] = "closed" if closed else "open"
        self.options, self.before = ["--send", *(["--follow-up"] if closed else [])], copy.deepcopy((zendesk.tickets, zendesk.audits))
        client.store.db.backup(self.kept)

    def again(self) -> None:
        self.kept.backup(self.client.store.db)
        self.zendesk.tickets, self.zendesk.audits = copy.deepcopy(self.before)
        self.zendesk.keys, self.by_bot = {}, Counter()
        for file in Path().glob("*.db"):
            if file.name in ("here.db", "there.db"):
                file.unlink()

    def run(self, notes: str = "here.db", before_request=None) -> None:
        """before_request gets the number of the request that comes next. What it does itself is not counted."""
        program, seen = example(), iter(range(1000))
        program.putright, program.NOTES, program.time = self.client, Path(notes), type("Clock", (), {"sleep": lambda _: None})

        def watched(whole):
            def request(*what, **more):
                self.client.request = self.ask
                before_request(next(seen))
                self.client.request = putright
                return whole(*what, **more)

            return request

        putright = watched(self.ask)
        if before_request:
            self.client.request, program.zendesk.request = putright, watched(program.zendesk.request)
        try:
            program.main(self.options)
        finally:
            self.client.request = self.ask

    def bot(self) -> None:
        for row in self.client.get("/api/corrections").json():
            if row["send"] and self.client.post("/api/sent", json={"numbers": [row["number"]], "channel": "bot"}).json()["yours"]:
                self.by_bot[row["ticket"]] += 1

    def other_words(self) -> None:
        for ticket in (42, 41):  # the last one first, because its number is free again then
            repair = letter(self.client, ticket)["repair"]
            if self.client.post(f"/api/undo/{repair}").is_success:
                said = self.client.store.one("select message from repairs where id=?", repair)["message"]
                self.client.post(f"/api/approve/{repair}", json={"message": f"{said}\n\nSorry for the trouble."}).raise_for_status()

    def got(self, ticket: int) -> list[str]:
        """What this customer has read."""
        return [said for number in (ticket, *self.zendesk.tickets[ticket]["followup_ids"]) for said in self.zendesk.replies(number)] + ["by the bot"] * self.by_bot[str(ticket)]


def stop(_):
    raise KeyboardInterrupt


def broken(_):
    raise httpx.ReadError("gone", request=httpx.Request("GET", "http://127.0.0.1"))


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("what", ["stop", "break", "another computer", "a bot", "another computer and a bot", "other words"])
def test_whatever_happens_in_between_each_customer_gets_one_letter(approved, zendesk, what, closed):  # noqa: F811
    stage = Stage(approved.client, zendesk, closed)
    happens = {"stop": stop, "break": broken, "another computer": lambda _: stage.run("there.db"), "a bot": lambda _: stage.bot(),
               "another computer and a bot": lambda _: (stage.run("there.db"), stage.bot()), "other words": lambda _: stage.other_words()}[what]  # fmt: skip
    if what == "other words":
        time.sleep(1.1)  # letters are told apart by the second in which they were approved
    many, stage.by_bot = [], Counter()
    stage.run(before_request=many.append)
    assert len(many) > 10 and len(stage.got(41)) == len(stage.got(42)) == 1
    for moment in many:
        stage.again()
        try:
            stage.run(before_request=lambda n, moment=moment: happens(n) if n == moment else None)
        except (KeyboardInterrupt, SystemExit):
            assert what in ("stop", "break")
        stage.run()
        for ticket in (41, 42):
            assert len(stage.got(ticket)) == 1, f"ticket {ticket}, before request {moment}"
            if what == "other words":
                assert ("Sorry for the trouble." in stage.got(ticket)[0]) == ("Sorry for the trouble." in letter(approved.client, ticket)["message"]), f"ticket {ticket}, before request {moment}"
        assert all(d["sent_by"] for d in approved.client.store.rows("select sent_by from deliveries"))
