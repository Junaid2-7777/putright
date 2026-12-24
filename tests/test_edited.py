"""What a person may change in a message, and what an approval by mistake leaves behind. No model."""
import json
import shutil
import subprocess

import pytest
from test_handover import asked, desk, folder, load, mine  # noqa: F401  (the service and its stand-ins)
from test_page_texts import PAGES

from putright.edited import INSTEAD, answer, figures, moved, signed
from putright.site import Path
from putright.store import CHANGES, Store
from putright.web import create

DEMO = Path(__file__).parents[1] / "data" / "demo.db"
MESSAGE = """On 10 February 2025 I gave you an answer that is out of date.

If you are signed in with a free Docker Personal account, your pull rate limit is 200 pulls per 6 hours.

What changed: The old 40-pulls-per-hour figure is gone.

The page, as it stood on 23 December 2026, says:

> Docker Hub pull usage and limits: Pull rate limit per 6 hours: 200.

The page of 21 January 2025 said:

> 40 pulls per hour

I compared every number, unit and name in this answer with the lines above and with your question. I know nothing that the page does not say."""


@pytest.mark.parametrize("old, new, why", [
    ("200 pulls per 6 hours", "200 pulls per hour", "says 200 pulls per 6 hours"),
    ("200 pulls per 6 hours", "40 pulls per 6 hours", "says 200 pulls per 6 hours"),
    ("is 200 pulls per 6 hours", "is unlimited", "says 200 pulls per 6 hours"),
    ("your pull rate limit is 200 pulls per 6 hours", "there is no limit at all for you", "says 200 pulls per 6 hours"),
    ("200 pulls per 6 hours.", "200 pulls per 6 hours. It was 40 pulls per hour.", "does not say 40 pulls per hour"),
    ("200 pulls per 6 hours", "200 image pulls every 6 hours", ""),
    ("If you are signed in", "Hello Kim, if you are signed in", ""),
])  # fmt: skip
def test_the_words_may_change_and_the_figures_may_not(old, new, why):
    assert old in MESSAGE
    said = moved(MESSAGE, MESSAGE.replace(old, new, 1))
    assert why in said if why else said == ""


def test_a_changed_message_claims_no_check_that_came_before_the_change():
    assert "every number, unit and name" not in signed(MESSAGE) and INSTEAD in signed(MESSAGE)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_desk_and_the_program_read_the_same_figures(tmp_path):
    shutil.copyfile(DEMO, tmp_path / "demo.db")
    texts = [*(r["message"] for r in Store(tmp_path / "demo.db").rows("select message from repairs where message != ''")), "It costs $1,000.50 a month, 25K pulls, 5 GiB, 1.5 million rows, 10% off and 3 seats per user.", "On 5 March 2025 or March 5, 2025, a 6-hour window. IPv4 /64, v2.1.3."]
    run = "const fs = require('node:fs'), vm = require('node:vm'), c = vm.createContext({document: {}}); vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), c); c.texts = JSON.parse(fs.readFileSync(0, 'utf8')); console.log(JSON.stringify(vm.runInContext('texts.map(t => [said(t).answer, figures(t).map(f => [f.words, f.rate]), new Set(figures(t).map(f => f.number + \"/\" + f.rate)).size])', c)))"
    done = subprocess.run(["node", "-e", run, str(PAGES / "common.js")], input=json.dumps(texts), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-800:]
    for text, (inside, found, different) in zip(texts, json.loads(done.stdout), strict=True):
        assert inside == answer(text)
        assert len(figures(text)) == different and {(w, r) for w, r in found} >= {(w, k[1]) for k, w in figures(text).items()}, text


def test_taking_an_approval_back_leaves_everything_as_it_was(tmp_path):
    shutil.copyfile(DEMO, tmp_path / "demo.db")
    store = create(tmp_path / "demo.db", library="demo", recorded=True).state.store
    look = lambda r: (store.one(f"select {', '.join(CHANGES)} from answers where id=?", r["answer"]), store.one("select * from repairs where id=?", r["id"]), store.rows("select * from deliveries"))  # noqa: E731
    waits = store.rows("select id, answer from repairs where approval='waiting'")
    assert len(waits) == 19
    for r in waits:
        before = look(r)
        store.approve(r["id"], before[1]["message"] + "\n\nBest wishes")
        assert look(r) != before and store.one("select json_extract(proof, '$.edited') as e from repairs where id=?", r["id"])["e"] == 1
        assert store.take_back(r["id"]) and look(r) == before and not store.take_back(r["id"])
    assert store.one("select count(*) as n from events where kind='undone'")["n"] == 19


def test_a_live_desk_lets_the_gate_read_changed_words(desk):  # noqa: F811
    """Another plan is wrong without a new figure."""
    with desk() as client:
        mine(client)
        load(client, "2026.6.1")
        repair = client.store.one("select id, message from repairs where approval='waiting' order by id desc")
        said = answer(repair["message"])
        assert "Free" in said, said
        refused = client.post(f"/api/approve/{repair['id']}", json={"message": repair["message"].replace(said, said.replace("Free", "Team"), 1)})
        assert refused.status_code == 400 and refused.json()["detail"].startswith("The check says about your wording: ")
        greeted = client.post(f"/api/approve/{repair['id']}", json={"message": repair["message"].replace(said, "Hello Ann. " + said, 1)})
        assert greeted.json() == {"approval": "approved"}
