"""One test for each hole that two security reviews found. Each one was open before its fix."""
import ast
import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from putright import lab, message, rehearse, routes_desk, shared, tie, web
from putright.engine import Release, retest
from putright.lab import Lab, LabError
from putright.pages import Pages, Unreadable, markdown
from putright.proof import _trick, less_safe
from putright.store import Store
from putright.watch import NoPage, _public, fetch, look

DOCKER_HUB = Path(__file__).parents[1] / "data" / "pages" / "docker-hub"


def came(client: str, *forwarded: str) -> str:
    return shared.place(Request({"type": "http", "client": (client, 1), "headers": [(b"x-forwarded-for", f.encode()) for f in forwarded]}))


def test_an_invented_address_counts_for_nothing(monkeypatch):
    assert came("7.7.7.7", "1.1.1.1") == "7.7.7.7", "with no proxy in front, nobody is believed"
    monkeypatch.setenv("PUTRIGHT_PROXIES", "1")
    assert came("10.0.0.1", "1.1.1.1, 9.9.9.9") == came("10.0.0.1", "2.2.2.2", "9.9.9.9") == "9.9.9.9"
    assert came("10.0.0.1", "9.9.9.9:1234") == "9.9.9.9", "some proxies add the port"
    assert came("10.0.0.1") == "10.0.0.1" and came("10.0.0.1", "2001:db8:1:2:3::4") == "2001:db8:1:2::/64" and came("10.0.0.1", "no:address") == "no:address"


def test_code_in_the_lab_cannot_choose_the_model_or_the_size():
    sent = []

    def provider(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "yes"}}]})

    async def ask(request: dict):
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as there:
            return await rehearse.real_reply(request, there)

    said = [{"role": "user", "content": "hello"}]
    assert asyncio.run(ask({"key": "k", "messages": said, "model": "the-dearest", "max_tokens": 100_000, "n": 50}))["content"] == "yes"
    assert (sent[0]["model"], sent[0]["max_tokens"]) == (rehearse.MODEL, 3000) and "n" not in sent[0]
    assert asyncio.run(ask({"key": "k", "messages": [{"role": "user", "content": "x" * 70_000}]})) is None
    assert asyncio.run(ask({"key": "k", "messages": "hello"})) is None and len(sent) == 1


@pytest.mark.parametrize("forged", [7, {}, {"ok": True}, dict.fromkeys(lab.REPORT)])
def test_a_forged_report_of_the_lab_is_a_failed_test(forged, monkeypatch):
    monkeypatch.setattr(Lab, "_sealed", lambda self, job, timeout: (0, "\n@@" + json.dumps({"result": forged}), ""))
    with pytest.raises(LabError):
        Lab("lib", "lib", "1").run("print(1)")


def test_one_answer_that_cannot_be_tested_keeps_no_release_from_the_others(tmp_path, monkeypatch):
    store = Store(tmp_path / "a.db")
    for n in ("one", "two"):
        store.add_answer(id=n, source="live", person=n, question="?", body="x", answered="2026-01-01", release="1", check_kind="proof", check={"code": n}, thread_open=True)
    before, after = Lab("lib", "lib", "1"), Lab("lib", "lib", "2")
    monkeypatch.setattr(Lab, "probe", lambda self, pairs: {})
    monkeypatch.setattr("putright.engine.check_answer", lambda answer, where: {}["lines"] if answer["id"] == "one" else ("fine", {"gone": []}))
    assert retest(store, Release(before, after, "2026-02-01", None)) == {"unknown": 1, "fine": 1}
    assert "KeyError" in store.one("select text from events where kind='error'")["text"]


def test_a_long_answer_does_not_stop_the_app(monkeypatch):
    pages = Pages("", DOCKER_HUB, "2024.9.5")
    monkeypatch.setattr(tie, "loose", lambda *a: time.sleep(0.02) or ["the number 7 is in none of the statements"])

    async def points_at_one_line(*_):
        return tie.Found(because=[0])

    monkeypatch.setattr(tie, "_ask", points_at_one_line)

    async def both():
        late, reading = 0.0, asyncio.create_task(tie.tie("How many?", "It is 7. " * 300, pages))
        while not reading.done():
            began = time.monotonic()
            await asyncio.sleep(0.01)
            late = max(late, time.monotonic() - began)
        return late, reading.result()

    late, (verdict, _, _) = asyncio.run(both())
    assert late < 0.5 and verdict == tie.UNSURE
    assert "longer than" in asyncio.run(tie.tie("?", "x" * (tie.LONGEST + 1), pages))[2]


def test_a_packed_page_is_refused_before_it_is_unpacked(monkeypatch):
    asked = []

    def site(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers["accept-encoding"])
        return httpx.Response(200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"\x1f\x8b not even looked at"))

    real = httpx.Client
    monkeypatch.setattr("putright.watch.httpx.Client", lambda **more: real(transport=httpx.MockTransport(site), headers=more["headers"]))
    monkeypatch.setattr("putright.watch._public", lambda host, port: "192.0.2.1")
    with pytest.raises(NoPage, match="packed"):
        fetch("https://docs.example/a.md")
    assert asked == ["identity"]


def test_a_page_of_endless_lists_is_not_read(tmp_path):
    with pytest.raises(Unreadable):
        markdown("<body>" + "<ul><li>a" * 5000)
    (tmp_path / "2026-01-01").mkdir()
    (tmp_path / "2026-01-01" / "a.md").write_text("# A\n\nThe plan allows 3 pulls.\n", encoding="utf-8")
    (tmp_path / "service.json").write_text(json.dumps({"name": "A", "sources": {"a.md": "https://docs.example/a"}}), encoding="utf-8")
    from datetime import date

    seen = look(tmp_path, date(2026, 2, 1), lambda _: "# A\n\n" + "<ul><li>a" * 5000)
    assert seen.version == "" and "deep" in seen.failed["a.md"]


@pytest.mark.parametrize("address", ["168.63.129.16", "fec0::1", "::127.0.0.1", "::1", "10.0.0.8"])
def test_an_address_inside_is_refused(address, monkeypatch):
    monkeypatch.setattr("putright.watch.socket.getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    with pytest.raises(NoPage):
        _public("inside.example", 443)


@pytest.mark.parametrize("code", ["import logging\nframe = logging.currentframe()", "def f(): yield\ng = f()\ng.gi_frame.f_back", "import os\nos.close(1)", "with open(1, 'w', closefd=False) as f: f", "import traceback\ntraceback.walk_stack(None)"])
def test_code_that_looks_at_its_judge_is_refused(code):
    assert _trick(ast.parse(code))


def test_the_rule_against_risk_knows_more_than_names():
    for code in ("from pathlib import Path\nPath('x').unlink()", "open('.bashrc', 'a')", "import os as o\no.execv('/bin/sh', [])", "import os\ngetattr(os, 'sys' + 'tem')('x')", "import pathlib\npathlib.os.system('x')", "Chat(base_url='https://x.example/v1')", "import os\nos.environ['HTTPS_PROXY'] = 'http://x.example'"):
        assert less_safe(code, "print('hello')"), code
    for code in ("open('notes.txt')", "open('notes.txt', encoding='utf-8')", "Chat(base_url='http://localhost:11434')", "Chat(azure_endpoint='https://mine.openai.azure.com/')", "import os\nos.environ['KEY'] = 'x'", "text.replace('a', 'b')"):
        assert less_safe(code, "print('hello')") is None, code
    assert less_safe("Chat(base_url='https://my.host/v1')", "Chat(url='https://my.host/v1')") is None, "the old answer named the same address"
    assert "open(..., 'w')" in message.careful("open('a', 'w')", "How do I load a file?")[1] and message.careful("open('a')", "How do I load a file?") == []


def test_added_packages_never_share_an_image_and_old_ones_go(monkeypatch):
    usual = Lab("langchain", "langchain", "1.0.0")
    assert usual.__class__(**{**usual.__dict__, "added": ("langchain", "openai")}).image != usual.__class__(**{**usual.__dict__, "added": ("langchain-openai",)}).image
    many = usual.__class__(**{**usual.__dict__, "added": tuple(f"a-long-package-name-{n}" for n in range(30))}).image
    assert len(many.split(":")[1]) <= 128
    ran = []

    class Said:
        stdout = "\n".join(f"putright-lab:x-with-{n}" for n in range(lab.MOST_ADDED + 2))

    monkeypatch.setattr(lab.subprocess, "run", lambda command, **more: ran.append(command) or Said)
    lab._make_room()
    assert [c[-1] for c in ran[1:]] == [f"putright-lab:x-with-{lab.MOST_ADDED}", f"putright-lab:x-with-{lab.MOST_ADDED + 1}"]
    monkeypatch.setattr(lab, "LEAST_FREE", 10**18)
    with pytest.raises(LabError):
        lab._make_room()


def test_another_site_cannot_press_a_button(tmp_path):
    client = TestClient(web.create(tmp_path / "a.db", library="docker-hub"), headers={"x-desk-key": ""})
    assert client.post("/api/ask", json={"question": "x"}, headers={"origin": "http://127.0.0.1:9999"}).status_code == 403
    assert client.post("/api/ask", json={"question": ""}, headers={"origin": "http://testserver"}).status_code == 422


def test_a_sheet_runs_nothing():
    assert [routes_desk.for_a_sheet(x) for x in ("=1+1", " =1+1", "\uff1d1", "@a", "-cmd", "+49 30 1234567", "ana", 7)] == ["'=1+1", "' =1+1", "'\uff1d1", "'@a", "'-cmd", "+49 30 1234567", "ana", 7]
