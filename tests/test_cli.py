"""The commands of the README, one after the other, on a computer that lacks something. No model, no network, no Docker."""
import re
import socket
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from putright import cli, lab, plain, settings, web

ROOT = Path(__file__).parents[1]


@pytest.fixture
def putright(monkeypatch):
    """Type one command. Nothing is really served."""
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    monkeypatch.setattr(cli, "run", lambda *_: None)

    def typed(*args):
        monkeypatch.setattr(sys, "argv", ["putright", *map(str, args)])
        cli.main()

    return typed


@pytest.fixture
def no_key(monkeypatch):
    for name in ("ADAPTION_API_KEY", "PUTRIGHT_BASE_URL", "PUTRIGHT_MODEL"):
        monkeypatch.delenv(name, raising=False)


def a_port():
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def test_the_key_of_another_provider_is_never_sent(no_key, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "a-key-of-somebody-else")
    with pytest.raises(settings.NoKey, match="ADAPTION_API_KEY"):
        settings.model()
    for file in (ROOT / "src").rglob("*.py"):
        assert "OPENAI_API_KEY" not in file.read_text(encoding="utf-8"), file


def test_nothing_the_shell_holds_for_openai_goes_to_another_provider(monkeypatch):
    """The client reads these by itself. The last one can hold a whole key. The request is only built, not sent."""
    from openai._models import FinalRequestOptions

    monkeypatch.setenv("ADAPTION_API_KEY", "ours")
    for name, value in {"OPENAI_API_KEY": "theirs", "OPENAI_ADMIN_KEY": "theirs", "OPENAI_ORG_ID": "theirs", "OPENAI_PROJECT_ID": "theirs", "OPENAI_CUSTOM_HEADERS": "api-key: theirs\nAuthorization: Bearer theirs"}.items():
        monkeypatch.setenv(name, value)
    request = settings.model().client._build_request(FinalRequestOptions(method="post", url="/chat/completions", json_data={}))
    assert request.headers["authorization"] == "Bearer ours" and not [name for name, value in request.headers.items() if "theirs" in value]


def test_every_library_gets_a_ledger_of_its_own(putright, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(cli, "ROOT", tmp_path)  # a served ledger leaves a small file beside it
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(web, "create", lambda db, **more: opened.append((db, more["library"])) or type("App", (), {"state": type("S", (), {"desk_key": "k", "bot_key": "b", "why_empty": ""})})())
    for name in ("docker-hub", "llama-index"):
        putright("serve", "--library", name, "--port", a_port())
    putright("serve", "--db", "mine.db", "--port", a_port())
    assert opened == [(cli.ROOT / "putright-docker-hub.db", "docker-hub"), (cli.ROOT / "putright-llama-index.db", "llama-index"), (Path("mine.db"), "llama-index")]


def test_the_demo_serves_the_files_it_has_written(putright, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(plain, "ready", lambda: tmp_path)
    monkeypatch.setattr(cli, "run", lambda app, host, port, say, show: seen.append((TestClient(app).get("/").text, say, show)))
    (tmp_path / "index.html").write_text("the recorded run", encoding="utf-8")
    port = a_port()
    putright("demo", "--port", port)
    assert seen[0][0] == "the recorded run" and seen[0][2] == f"http://127.0.0.1:{port}/" and "stays in your browser" in seen[0][1]


@pytest.mark.parametrize("command", ["demo", "serve"])
def test_a_port_that_is_taken_is_named_before_anything_else(putright, monkeypatch, command):
    monkeypatch.setattr(web, "create", lambda *_, **__: pytest.fail("a ledger was opened"))
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
        with pytest.raises(SystemExit, match=f"Port {port} is in use.*--port {port + 1}"):
            putright(command, "--port", port)


def test_replay_without_docker_says_so(putright, monkeypatch):
    monkeypatch.setattr(lab.shutil, "which", lambda _: None)
    with pytest.raises(SystemExit, match="This needs Docker.*docker program was not found"):
        putright("replay", "--package", "llama-index", "--before", "0.12.52", "--after", "0.13.0")


def test_a_file_that_is_missing_or_broken_is_named(putright, tmp_path):
    with pytest.raises(SystemExit, match="There is no file .*gone.jsonl"):
        putright("replay", "--before", "1", "--after", "2", "--answers", tmp_path / "gone.jsonl")
    (tmp_path / "notes.txt").write_text("Dear diary\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="These are no stored answers"):
        putright("replay", "--before", "1", "--after", "2", "--answers", tmp_path / "notes.txt")
    with pytest.raises(SystemExit, match="There is no file .*service.json"):
        putright("serve", "--pages", tmp_path / "nowhere", "--port", a_port())
    (tmp_path / "service.json").write_text('{"name": "Exporter",, }', encoding="utf-8")
    with pytest.raises(SystemExit, match="service.json is not valid JSON.*line 1"):
        putright("serve", "--pages", tmp_path, "--port", a_port())


def test_a_new_service_without_a_key_keeps_its_folder(no_key, putright, monkeypatch, tmp_path, capsys):
    from putright import onboard

    whole = onboard.new_service
    page = "# Prices\n\nThe Free plan allows 10 exports per day.\n"
    monkeypatch.setattr(onboard, "new_service", lambda folder, name, urls, today: whole(folder, name, urls, today, lambda _: page))
    putright("new", tmp_path / "exporter", "--name", "Exporter", "https://example.com/prices")
    said = capsys.readouterr().out
    assert (tmp_path / "exporter" / "service.json").exists() and "ADAPTION_API_KEY" in said and 'Fill in "words"' in said


def test_what_the_example_settings_point_to_exists():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for heading, file in re.findall(r'see "([^"]+)" in (\S+\.md)', text):
        assert re.search(rf"(?m)^#+ .*{heading}", (ROOT / file).read_text(encoding="utf-8")), heading
    assert ".cache/traces.jsonl" in text and "traces.jsonl" in (ROOT / "src/putright/tracing.py").read_text(encoding="utf-8")
    code = "".join(f.read_text(encoding="utf-8") for f in [*(ROOT / "src").rglob("*.py"), *(ROOT / "scripts").rglob("*.py")])
    for name in re.findall(r"(?m)^#? ?([A-Z][A-Z_]+)=", text):
        assert name in code or name.startswith("FI_"), name



def test_the_short_look_begins_anew_with_three_answers(putright, no_key, monkeypatch, tmp_path, capsys):
    """Nobody waits a quarter of an hour to see whether something works."""
    monkeypatch.setattr(cli, "SHORT_LEDGERS", tmp_path)
    apps = []
    monkeypatch.setattr(cli, "run", lambda app, host, port, say, show="": (apps.append(app), print(say)))
    putright("serve", "--short", "--port", a_port())
    store, said = apps[0].state.store, capsys.readouterr().out
    assert len(store.rows("select id from answers")) == 3
    assert store.get("release") == "2025.1.21"
    assert "with 2 April" in said and "Open the letter" in said
    assert len(list(tmp_path.glob("*.db"))) == 1
