"""When something goes wrong around the loop: the lab is slow, the network is gone, the model has no credit. Every test here was a real fault, found in a bug hunt."""
import asyncio
import json
import urllib.error
from datetime import date

import pytest
from pydantic_ai.exceptions import ModelHTTPError, ModelRateLimitError

from putright import engine, wheels
from putright.decide import USUAL
from putright.engine import Release
from putright.lab import LabDown, LabError
from putright.moves import RELEASE, Move
from putright.proof import Proof
from putright.repair import Outcome, Repaired
from putright.store import Store


class FakeLab:
    package, root, roots, family, model, embedder, added, contact, days = "lib", "lib.core", ("lib",), (), "M()", "E()", (), "", USUAL

    def kept_answers(self, _, questions):  # no call is held against this library
        return dict.fromkeys(questions)

    def read(self, *_):
        raise LabDown("daemon")

    def __init__(self, version, missing=(), run=None):
        self.version, self.missing, self.answer = version, set(missing), run

    def probe(self, pairs):
        return {tuple(p): "missing" if tuple(p) in self.missing else "ok" for p in pairs}

    def run(self, code, stub=False, replies=None, span=None):
        if isinstance(self.answer, Exception):
            raise self.answer
        if "must-fail" in code:  # the gate's own line, which has to fail
            return {"ok": False, "error": code.splitlines()[-1]}
        return {"ok": self.answer is None, "error": self.answer, "printed": "", "lines": list(range(1, 50)), "model_calls": 0, "real_replies": 0, "said": [], "asked": []}


OLD, NEW = ("lib.core", "Old"), ("lib.core.new", "Old")
CODE = "from lib.core import Old\nx = Old()"
NEXT = date(2026, 11, 13)


def live(store, id="live", **more):
    store.add_answer(**({"id": id, "source": "live", "person": id, "question": "q", "body": f"Use Old.\n\n```python\n{CODE}\n```", "answered": "2026-11-13", "release": "1", "check_kind": "proof",
                         "check": {"code": CODE, "setup": "", "check": "assert x.size == 1"}, "thread_open": True} | more))  # fmt: skip
    return store.one("select * from answers where id=?", id)


def past(store, id, imports, **more):
    return live(store, id, **({"source": "history", "check_kind": "imports", "check": {"imports": imports}, "thread_open": False} | more))


@pytest.mark.parametrize("trouble", ["no answer within 90 seconds", "lab stopped without a result (exit 137): "])
def test_a_slow_lab_does_not_make_a_working_answer_broken(trouble):
    store = Store()
    row = live(store)
    verdict, _ = engine.check_answer(row, FakeLab("2", run=LabError(trouble)))
    assert verdict == engine.UNKNOWN


def test_a_slow_lab_does_not_confirm_a_persons_report(monkeypatch):
    store = Store()
    row = live(store)
    told = []

    async def mend(*_, **__):
        told.append(1)

    monkeypatch.setattr(engine, "mend", mend)
    asyncio.run(engine.reported(store, row, "it is slow", Release(FakeLab("1"), FakeLab("2", run=LabError("no answer within 90 seconds")), "2026-11-13", NEXT)))
    assert not told and "the re-test agrees" not in " ".join(e["text"] for e in store.rows("select text from events"))


def test_no_network_for_pypi_does_not_stop_every_repair(monkeypatch):
    """names_in() asks pypi.org. Without a network it raises URLError, look_up_moves raises, and no answer is repaired."""
    def offline(*_, **__):
        raise urllib.error.URLError("getaddrinfo failed")

    wheels._published.cache_clear()
    monkeypatch.setattr(wheels.urllib.request, "urlopen", offline)
    monkeypatch.setattr(engine, "look_ahead", lambda *_: None)

    class Indexed(FakeLab):
        def index(self):
            return {"Easy": [["lib.core.new", "lib.core.new"]]} if self.version == "2" else {"Easy": [["lib.core", "lib.core"]]}

        def works(self, pair):
            return pair == ("lib.core.new", "Easy")

        def origins(self, pairs):
            return dict.fromkeys(pairs)

    known = engine.look_up_moves([("lib.core", "Easy"), ("lib.vector_stores.thing", "Hard")], Release(Indexed("1"), Indexed("2"), "2026-11-13", NEXT))
    assert known["lib.core", "Easy"]


def test_a_model_that_is_out_of_credit_leaves_a_result(monkeypatch):
    """DROPPED in repair.py lists four kinds of error. A 429 after the last wait, a 401 or a 402 is none of them, so mend() ends before a row is written."""
    from pydantic_ai.models.function import FunctionModel

    from putright import repair as agent

    def refuse(*_):
        raise ModelHTTPError.for_category(ModelRateLimitError, status_code=429, model_name="m")

    store = Store()
    row = past(store, "a", [OLD])
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    monkeypatch.setattr(agent, "model", lambda _="": FunctionModel(refuse))
    monkeypatch.setattr(agent, "briefing", lambda case: "")
    asyncio.run(engine.mend(store, row, {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)))
    assert store.one("select status from repairs where answer='a'"), "the answer is left with no result"


def test_a_silent_second_model_does_not_throw_away_a_proven_repair(monkeypatch):
    """review() promises None when no opinion can be had. A dropped connection or a 429 is raised instead, and the proven repair is lost."""
    from pydantic_ai.exceptions import ModelTimeoutError
    from pydantic_ai.models.function import FunctionModel

    from putright import review as second

    def drop(*_):
        raise ModelTimeoutError("m", "Request timed out.")

    async def repair(_):
        return Outcome("repaired", Repaired(code="x = 1", check="assert x", explanation="Moved.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 10)

    monkeypatch.setattr(second, "model", lambda _="": FunctionModel(drop))
    monkeypatch.setattr(engine, "find_move", lambda *_: None)
    monkeypatch.setattr(engine, "repair", repair)
    store = Store()
    row = past(store, "a", [OLD])
    asyncio.run(engine.mend(store, row, {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)))
    kept = store.one("select status, code from repairs where answer='a'")
    assert kept == {"status": "repaired", "code": "x = 1"}, "the repair passed the gate and is gone"


def test_docker_going_away_during_a_lookup_repair_leaves_a_result(monkeypatch):
    store = Store()
    row = live(store)
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(OLD, NEW, RELEASE))
    asyncio.run(engine.mend(store, row, {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD], run=LabDown("daemon")), "2026-11-13", NEXT)))
    assert store.one("select status from repairs where answer='live'")


def test_an_answer_that_works_again_is_no_longer_called_broken():
    store = Store()
    past(store, "a", [OLD])
    engine.retest(store, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-01-01", NEXT))
    assert store.one("select status from answers")["status"] == "broken"
    counts = engine.retest(store, Release(FakeLab("2", [OLD]), FakeLab("3"), "2026-11-13", NEXT))
    assert counts == {"fine": 1} and store.one("select status from answers")["status"] != "broken"


def test_a_live_answer_already_broken_is_not_blamed_on_the_next_release():
    """The import check compares with the release before. The proof check does not, so the same break is counted twice."""
    store = Store()
    live(store)
    broken = FakeLab("2", [OLD], run="ImportError")
    assert engine.retest(store, Release(FakeLab("1"), broken, "2026-01-01", NEXT)) == {"broken": 1}
    assert engine.retest(store, Release(broken, FakeLab("3", [OLD], run="ImportError"), "2026-11-13", NEXT)) == {"still broken": 1}
    assert store.one("select status from answers")["status"] == "broken", "it never got a repair, so the new release gets a try"


def test_the_corrected_code_keeps_every_block_of_the_answer(monkeypatch):
    """A block with a notebook line does not parse, so it is dropped from the correction without a word. Saying so would do."""
    store = Store()
    body = f"First:\n\n```python\n{CODE}\n```\n\nThen:\n\n```python\n!pip install lib-extra\nindex = build(x)\nprint(index.query('hello'))\n```\n"
    row = past(store, "a", [OLD], body=body)
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(OLD, NEW, RELEASE))
    out = asyncio.run(engine.mend(store, row, {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT), use_agent=False))
    assert out["status"] != "repaired" or "index.query" in out["message"] or "not repeated here" in out["message"]


def test_a_person_who_chose_to_stay_is_not_messaged(monkeypatch):
    """The rule is applied when the repair is written, not when it is approved, minutes or days later."""
    store = Store()
    row = live(store)
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(OLD, NEW, RELEASE))
    out = asyncio.run(engine.mend(store, row, {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)))
    assert out["action"] == "tell"
    store.write("update answers set stays_on_old=1 where id='live'")  # what /api/stay does
    store.approve(out["id"])
    assert store.inbox("live") == []


def test_an_older_correction_does_not_replace_a_newer_one(monkeypatch):
    store = Store()
    row = live(store)
    ids = {}
    for version in ("2", "3"):
        monkeypatch.setattr(engine, "find_move", lambda *_, v=version: Move(OLD, (f"lib.v{v}", "Old"), RELEASE))
        ids[version] = asyncio.run(engine.mend(store, row, {"gone": [OLD]}, Release(FakeLab("1"), FakeLab(version, [OLD]), "2026-11-13", NEXT)))["id"]
    store.approve(ids["3"])
    with pytest.raises(ValueError, match="later release"):
        store.approve(ids["2"])
    assert store.one("select release from answers")["release"] == "3"


def test_a_repair_that_lost_a_race_is_not_reported_as_done(monkeypatch):
    """The upsert only writes while the old row waits. If it was approved meanwhile, the new repair vanishes but the log says it was made."""
    store = Store()
    row = live(store)
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(OLD, NEW, RELEASE))
    release = Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)
    first = asyncio.run(engine.mend(store, row, {"gone": [OLD]}, release))
    store.approve(first["id"])

    async def repair(_):
        return Outcome("repaired", Repaired(code="better = 1", check="assert better", explanation="Better.", evidence=[]), Proof("ran", "2", 1, 0, []), [], 1.0, 1)

    async def review(*_):
        return None

    monkeypatch.setattr(engine, "repair", repair)
    monkeypatch.setattr(engine, "review", review)
    before = len(store.rows("select id from events where kind='repair'"))
    asyncio.run(engine.mend(store, row, {"gone": [OLD]}, release, note="Do it better."))
    kept = store.one("select code from repairs")["code"]
    assert kept == "better = 1" or len(store.rows("select id from events where kind='repair'")) == before


def test_an_interrupted_first_start_does_not_leave_half_a_ledger(tmp_path, monkeypatch):
    """The release is written before the import, and each answer in its own transaction. A second start skips the import."""
    from putright import web
    from putright.replay import load as read

    threads = tmp_path / ".cache"
    threads.mkdir()
    (tmp_path / "data").mkdir()
    rows = [{"id": f"a{i}", "url": f"u{i}", "date": "2025-01-01", "person": "p", "thread_open": False, "closed": None, "imports": [OLD], "locked": False} for i in range(3)]
    (tmp_path / "data" / "year-2024.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    # u2 was deleted on GitHub between two runs of the import script
    (threads / "year-2024.json").write_text(json.dumps([{"title": "t", "body": "b", "createdAt": "2025-01-01T00:00:00Z", "comments": {"nodes": [{"url": "u0", "body": "x", "createdAt": "2025-01-01T00:00:00Z"}, {"url": "u1", "body": "x", "createdAt": "2025-01-01T00:00:00Z"}]}}]), encoding="utf-8")
    monkeypatch.setattr(web, "ROOT", tmp_path)
    assert read(tmp_path / "data" / "year-2024.jsonl")
    with pytest.raises(KeyError):
        web.create(tmp_path / "x.db")
    (threads / "year-2024.json").write_text(json.dumps([{"title": "t", "body": "b", "createdAt": "2025-01-01T00:00:00Z", "comments": {"nodes": [{"url": f"u{i}", "body": "x", "createdAt": "2025-01-01T00:00:00Z"} for i in range(3)]}}]), encoding="utf-8")
    app = web.create(tmp_path / "x.db")
    assert app.state.store.one("select count(*) as n from answers")["n"] == 3


def test_a_thread_that_closed_long_ago_is_not_called_open(monkeypatch):
    """import_threads() works out "open" once, for the first release. Later releases use the same value."""
    store = Store()
    row = {"id": "a", "url": "u", "date": "2025-07-01", "person": "p", "closed": "2025-07-25", "imports": [OLD]}
    engine.import_threads(store, [row], [{"title": "t", "body": "b", "createdAt": "2025-01-01T00:00:00Z", "comments": {"nodes": [{"url": "u", "createdAt": "2025-07-01T00:00:00Z", "body": f"```python\n{CODE}\n```"}]}}], "1", date(2025, 7, 22))
    monkeypatch.setattr(engine, "find_move", lambda *_: Move(OLD, NEW, RELEASE))
    out = asyncio.run(engine.mend(store, store.one("select * from answers"), {"gone": [OLD]}, Release(FakeLab("1"), FakeLab("2", [OLD]), "2026-11-13", NEXT)))
    assert "still open" not in out["action_reason"], out["action_reason"]


def test_the_desk_and_the_record_page_count_by_the_same_rule():
    """Really happens: 19 broken on the desk for 0.14.26, 13 on /record. Six answers could not be checked on 0.13.0 and are blamed on 0.14.26."""
    from putright.replay import replay

    class Half(FakeLab):
        def probe(self, pairs):
            return {tuple(p): "unknown" for p in pairs}

    store = Store()
    past(store, "a", [OLD])
    before, after = Half("1"), FakeLab("2", [OLD])
    app = engine.retest(store, Release(before, after, "2026-11-13", NEXT)).get("broken", 0)
    assert app == len(replay([{"id": "a", "imports": [OLD]}], before, after).broke)
