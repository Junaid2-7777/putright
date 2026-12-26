"""A new release of a library: found on the package index only when the operator asks for it, and still known after a restart. The index and the lab are stand-ins here."""
import time
from urllib.error import URLError

import httpx
import pytest
from fastapi.testclient import TestClient

from putright import cli, releases, web, work
from putright.lab import Lab, LabError
from putright.libraries import LIBRARIES
from putright.releases import NoIndex, newer

KNOWN = {"0.13.0": "2025-07-30", "0.14.26": "2026-11-13"}


def file(day: str = "2026-12-20", **about) -> dict:
    return {"packagetype": "bdist_wheel", "upload_time": f"{day}T22:37:36", "yanked": False} | about


def on_the_index(more: dict[str, list[dict]]) -> dict:
    """What the package index gives, with only the fields that are read. Its list is in no order of time."""
    return {"releases": {"0.14.9": [file("2025-12-01")], "0.14.26": [file("2026-11-13")], "0.9.56": [file("2024-02-08")]} | more}


def test_the_newest_finished_release_is_found():
    assert newer("llama-index-core", KNOWN, lambda _: on_the_index({})) is None
    index = on_the_index({"0.14.30": [file("2026-12-21"), file("2026-12-20")], "0.14.27": [file("2026-12-01")], "0.13.9": [file("2026-12-22")]})
    assert newer("llama-index-core", KNOWN, lambda _: index) == ("0.14.30", "2026-12-20"), "0.13.9 came later and is older"


@pytest.mark.parametrize("version, about", [
    ("0.15.0rc1", {}), ("0.15.0a2", {}), ("0.15.0.dev3", {}), ("1.0; rm -rf /", {}), ("1.0\n", {}),  # the name goes into a command
    ("0.15.0", {"yanked": True}), ("0.15.0", {"packagetype": "sdist"}), ("0.15.0", None)])  # fmt: skip
def test_what_does_not_count_as_a_release(version, about):
    assert newer("llama-index-core", KNOWN, lambda _: on_the_index({version: [] if about is None else [file(**about)]})) is None


def test_an_index_that_is_down_says_nothing_about_releases(monkeypatch):
    """The last two: an answer that holds no list of releases must not be read as "there is no newer one"."""
    for reply in (httpx.Response(503), httpx.Response(200, text="<html>"), httpx.Response(200, json=[]), httpx.Response(200, json={"info": {}})):
        monkeypatch.setattr(releases.httpx, "get", lambda *_, reply=reply, **__: reply)
        with pytest.raises(NoIndex):
            newer("llama-index-core", KNOWN)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A desk about LlamaIndex. asked: which packages the index was asked for. built: which releases the lab was asked to hold."""
    asked, built = [], []

    def index(package: str) -> dict:
        asked.append(package)
        return on_the_index({"0.14.30": [file()]})

    monkeypatch.setattr(work, "newer", lambda package, known: newer(package, known, index))
    monkeypatch.setattr(Lab, "ready", lambda lab: built.append(lab.version) or lab)
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")

    def start(until, **more) -> dict:
        app = web.create(tmp_path / "a.db", history=False, library="llama-index", **more)
        with TestClient(app) as client:
            client.headers["x-desk-key"] = app.state.desk_key
            for _ in range(60):
                seen = client.get("/api/desk").json()
                seen["log"] = [e["text"] for e in app.state.store.rows("select text from events")]
                if until(seen):
                    break
                time.sleep(0.05)
        return seen

    start.asked, start.built = asked, built
    return start


def test_it_is_used_only_when_told_to_look_and_is_known_after_a_restart(desk):
    typed = list(LIBRARIES["llama-index"].releases)
    seen = desk(lambda _: True)
    assert seen["releases"] == typed and not desk.asked, "nobody told it to look"
    seen = desk(lambda d: d["release"] == "0.14.30", look_every=1)
    assert seen["release"] == "0.14.30" and seen["releases"] == [*typed, "0.14.30"] and desk.asked == ["llama-index-core"] and "0.14.30" in desk.built
    assert any("The package index holds a new release: LlamaIndex 0.14.30." in line for line in seen["log"])
    assert list(LIBRARIES["llama-index"].releases) == typed, "the list of every other ledger"
    seen = desk(lambda _: True)
    assert seen["release"] == "0.14.30" and seen["releases"] == [*typed, "0.14.30"] and len(desk.asked) == 1


@pytest.mark.parametrize("why", [LabError("could not build llama-index-core 0.14.30: no such package"), URLError("no connection")])
def test_a_release_that_the_lab_cannot_run_is_not_used(desk, monkeypatch, why):
    """Else every approved correction would wait for a re-test that never comes."""
    def ready(lab):
        if lab.version == "0.14.30":
            raise why
        return lab

    monkeypatch.setattr(Lab, "ready", ready)
    seen = desk(lambda d: d["release"] == "0.14.26", look_every=1)
    assert seen["release"] == "0.14.26" and "0.14.30" not in seen["releases"]
    assert any("0.14.30 is out, and the lab cannot run it yet" in line for line in seen["log"])


def test_the_command_starts_a_ledger_that_stands_on_a_found_release(desk, tmp_path, monkeypatch, capsys):
    desk(lambda d: d["release"] == "0.14.30", look_every=1)
    for name in ("free", "run", "do_both_answer"):
        monkeypatch.setattr(cli, name, lambda *_, **__: None)
    monkeypatch.setattr("sys.argv", ["putright", "serve", "--library", "llama-index", "--db", str(tmp_path / "a.db"), "--no-history", "--from", "0.13.0"])
    cli.main()
    assert "This ledger stands on 0.14.30 already, so --from 0.13.0 changes nothing." in capsys.readouterr().out
