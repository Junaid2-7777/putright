"""Reading the live pages: what counts as a change, and what must never look like one."""
import json
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from putright import watch, web
from putright.libraries import LIBRARIES, from_pages
from putright.pages import _cut
from putright.watch import NoPage, look, markdown

PRICES = "# Prices\n\nThe Free plan allows 10 exports per day.\n\nThe Pro plan costs $12 per month.\n\nAsk us for a longer trial of any plan.\n"
TODAY = date(2026, 12, 23)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "2026-01-05").mkdir()
    (tmp_path / "2026-01-05" / "prices.md").write_text(PRICES, encoding="utf-8")
    (tmp_path / "service.json").write_text(json.dumps({"name": "Exporter", "sources": {"prices.md": "https://example.com/prices"}, "words": {"plans": ["Free", "Pro"], "counted": {"export": "exports?"}}}), encoding="utf-8")
    return tmp_path


def days(folder):
    return sorted(d.name for d in folder.iterdir() if d.is_dir())


def test_the_same_page_is_not_a_new_version(folder):
    assert look(folder, TODAY, lambda _: PRICES.replace("\n\n", "\n\n\n")).version == ""
    assert days(folder) == ["2026-01-05"]


def test_a_changed_page_is(folder):
    seen = look(folder, TODAY, lambda _: PRICES.replace("10 exports", "5 exports"))
    assert (seen.version, seen.gone, seen.new, seen.failed) == ("2026.12.23", 1, 1, {})
    assert days(folder) == ["2026-01-05", "2026-12-23"]
    with pytest.raises(NoPage, match="one version"):
        look(folder, TODAY, lambda _: PRICES)


def test_a_page_that_is_down_or_empty_is_not_a_change(folder):
    def down(_):
        raise NoPage("The page answered with 503.")

    for get in (down, lambda _: "# Sorry\n\nWe are working on it.\n", lambda _: ""):
        seen = look(folder, TODAY, get)
        assert seen.version == "" and "prices.md" in seen.failed
    assert days(folder) == ["2026-01-05"]


def test_a_page_that_got_much_shorter_waits_for_a_person(folder):
    """It can be a fault or a cleaned-up page, and nothing on the page tells which."""
    page = "# Prices\n\nThe Free plan allows 5 exports per day.\n"
    seen = look(folder, TODAY, lambda _: page)
    assert seen.version == "" and seen.short == ("prices.md",) and days(folder) == ["2026-01-05"]
    seen = look(folder, TODAY, lambda _: page, accept=("prices.md",))
    assert (seen.version, seen.gone, seen.new, seen.short) == ("2026.12.23", 3, 1, ())
    seen = look(folder, TODAY, lambda _: PRICES, again=True)  # not in use yet, and the page is back to what it was
    assert seen.version == "" and days(folder) == ["2026-01-05"]


def test_a_source_cannot_write_outside_the_folder(folder):
    about = json.loads((folder / "service.json").read_text(encoding="utf-8")) | {"sources": {"../prices.md": "https://example.com/prices"}}
    (folder / "service.json").write_text(json.dumps(about), encoding="utf-8")
    with pytest.raises(NoPage, match="plain file name"):
        look(folder, TODAY, lambda _: PRICES)
    assert days(folder) == ["2026-01-05"]


@pytest.mark.parametrize("url", ["file:///C:/secret.txt", "ftp://example.com/a", "prices.html"])
def test_only_web_addresses_are_read(url):
    with pytest.raises(NoPage, match="https"):
        watch.fetch(url)


def test_a_web_page_becomes_statements(tmp_path):
    page = """<!doctype html><html><head><title>x</title><style>.a{}</style></head><body><nav><li>Pricing of everything we sell</li></nav>
      <main><h1>Limits</h1><p>These limits apply to <b>every</b> account&nbsp;today.</p><script>var a = 1</script>
      <h2>Requests</h2><table><thead><tr><th>Plan</th><th>Requests per day</th></tr></thead><tbody><tr><td><p>Free</p></td><td>100,000</td></tr><tr><td>Paid</td><td>No limit</td></tr></tbody></table>
      <ul><li><p>The count resets at midnight UTC.</p></li><li>Errors do count as requests</li></ul></main><footer><p>All rights reserved by us</p></footer></body></html>"""
    said = [str(s) for s in _cut(markdown(page), tmp_path)]
    assert said == ["Limits: These limits apply to every account today.", "Requests: Plan: Free. Requests per day: 100,000.", "Requests: Plan: Paid. Requests per day: No limit.",
                    "Requests: The count resets at midnight UTC.", "Requests: Errors do count as requests"]  # fmt: skip


def test_the_desk_reads_the_live_pages(folder, tmp_path, monkeypatch):
    monkeypatch.setitem(LIBRARIES, "exporter", from_pages(folder))
    monkeypatch.setattr(web, "look", lambda where, day, **more: look(where, day, lambda _: PRICES.replace("10 exports", "5 exports"), **more))
    app = web.create(tmp_path / "a.db", library="exporter")
    with TestClient(app) as client:
        assert client.post("/api/look").status_code == 403
        client.headers["x-desk-key"] = app.state.desk_key
        assert client.get("/api/desk").json()["live"] and client.get("/api/desk").json()["releases"] == ["2026.1.5"]
        assert client.post("/api/look").json()["gone"] == 1
        assert len(client.get("/api/desk").json()["releases"]) == 2
        assert client.post("/api/look").json()["gone"] == 1 and len(client.get("/api/desk").json()["releases"]) == 2, "not in use yet, so it is made anew"
        app.state.store.put("release", "2026.12.23")


def test_it_can_look_by_itself(folder, tmp_path, monkeypatch):
    monkeypatch.setitem(LIBRARIES, "exporter", from_pages(folder))
    monkeypatch.setattr(web, "look", lambda where, day, **more: look(where, day, lambda _: PRICES.replace("10 exports", "5 exports"), **more))

    async def no_repair(*_, **__):
        return None

    monkeypatch.setattr(web, "mend", no_repair)
    app = web.create(tmp_path / "a.db", library="exporter", look_every=1)
    app.state.store.add_answer(id="a1", source="file", person="p1", question="How many exports?", body="The Free plan allows 10 exports per day.", answered="2026-01-06", release="2026.1.5",
                               check_kind="pages", check={"lines": [{"page": "", "under": "Prices", "text": "The Free plan allows 10 exports per day."}]}, thread_open=True)  # fmt: skip
    with TestClient(app) as client:
        client.headers["x-desk-key"] = app.state.desk_key
        for _ in range(50):
            desk = client.get("/api/desk").json()
            if desk["cells"][0]["status"] == "broken":
                break
            time.sleep(0.1)
    assert desk["release"] == desk["releases"][-1] and desk["cells"][0]["status"] == "broken"
