"""The commands of the README, one after the other, on a computer that lacks something. No model, no network, no Docker."""
import json
import os
import re
import socket
import subprocess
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
    monkeypatch.setattr(cli, "do_both_answer", lambda: "")  # see test_provider_faults.py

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
    assert opened == [(cli.ROOT / "putright-docker-hub.db", "docker-hub"), (cli.ROOT / "putright-llama-index.db", "llama-index"), (Path("mine.db"), "docker-hub")]


def test_the_demo_serves_the_files_it_has_written(putright, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(plain, "ready", lambda: tmp_path)
    monkeypatch.setattr(cli, "run", lambda app, host, port, say, show: seen.append((TestClient(app).get("/").text, say, show)))
    (tmp_path / "index.html").write_text("the recorded run", encoding="utf-8")
    (tmp_path / "data").mkdir()
    story = {"answers": [{}] * 24, "days": [{"day": day} for day in ("2025-01-21", "2025-02-22", "2025-04-02")] + [{"day": "2026-12-23", "check": True}]}
    (tmp_path / "data" / "story.json").write_text(json.dumps(story), encoding="utf-8")
    port = a_port()
    putright("demo", "--port", port)
    assert "24 made-up answers met Docker's own pages of 21 January, 22 February and 2 April 2025. No model is asked now" in seen[0][1], "the days are those of the recording that is served"
    (tmp_path / "data" / "story.json").write_text(json.dumps(story | {"days": [{"day": "2025-01-21"}, {"day": "2026-12-23"}]}), encoding="utf-8")
    putright("demo", "--port", port)
    assert "pages of 21 January 2025 and 23 December 2026. No model" in seen[1][1]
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
    code = "".join(f.read_text(encoding="utf-8") for f in [*(ROOT / "src").rglob("*.py"), *(ROOT / "scripts").rglob("*.py"), *(ROOT / "examples").rglob("*.py")])
    for name in re.findall(r"(?m)^#? ?([A-Z][A-Z_]+)=", text):
        assert name in code or name.startswith("FI_"), name


def test_serve_without_options_watches_pages_and_takes_what_the_example_bot_says(putright, monkeypatch, tmp_path):
    """Whoever types the shortest command has no Docker and no history of a library. The desk has to work, and the example has to find its place on it."""
    from test_handover import example_bot

    served, bot = [], example_bot()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "run", lambda app, *_: served.append(app))
    monkeypatch.setattr(web, "read_new_ones", lambda _: None)
    putright("serve", "--port", a_port())
    client = TestClient(served[0], headers={"x-bot-key": served[0].state.bot_key, "x-desk-key": served[0].state.desk_key})
    monkeypatch.setattr(bot, "putright", client)
    seen = client.get("/api/desk").json()
    assert seen["pages"] and "Docker Hub" in seen["package"] and not seen["why_empty"]
    (question, answer), = bot.answers.items()
    assert bot.remember("user-42", question, answer)["taken"] == 1


@pytest.mark.parametrize("key", ["q3+8ZkPl/ab9Vw0x+T1mNg==", "a&b=c#d%25 e?f", 'semi;colon"quote'])
def test_the_printed_link_opens_the_desk_whatever_the_key_holds(putright, monkeypatch, tmp_path, key):
    """`openssl rand -base64 32` makes keys with a + in them."""
    said = []
    monkeypatch.setenv("PUTRIGHT_DESK_KEY", key)
    monkeypatch.setattr(cli, "run", lambda app, host, port, say: said.append((app, say)))
    putright("serve", "--db", tmp_path / "a.db", "--port", a_port())
    (app, say), = said
    client = TestClient(app)
    assert client.get("/desk").status_code == 403
    assert client.get(re.search(r"(?m)^Desk +http://[^/]+(/desk\S+)$", say)[1]).status_code == 200
    assert client.get("/desk").status_code == 200, "the key has moved into a cookie"


def test_a_slip_in_an_option_gets_a_sentence(putright, monkeypatch, tmp_path, capsys):
    (tmp_path / "notes.txt").write_text("Dear diary, " * 100, encoding="utf-8")
    (tmp_path / "a folder").mkdir()
    for wrong in ("notes.txt", "a folder"):
        with pytest.raises(SystemExit, match=f"{wrong} cannot be opened as a ledger"):
            putright("serve", "--db", tmp_path / wrong, "--port", a_port())
        with pytest.raises(SystemExit, match=f"{wrong} cannot be opened as a ledger"):
            putright("forget", "ann", "--db", tmp_path / wrong)
    for command in ("demo", "serve"):
        for port in ("99999", "-1", "http"):
            with pytest.raises(SystemExit):
                putright(command, f"--port={port}")
            assert f"{port} is no port" in capsys.readouterr().err
    monkeypatch.setenv("PUTRIGHT_PROXIES", "yes")
    with pytest.raises(SystemExit, match="PUTRIGHT_PROXIES has to be a number"):
        putright("serve", "--db", tmp_path / "a.db", "--port", a_port())


def test_what_a_page_holds_can_be_written_into_a_file(no_key, tmp_path):
    """On Windows a pipe has the old letters of the system, and they lack arrows. The first try made the folder and then broke off, and the second said that it was there."""
    page = "# Prices\\n\\nThe Free plan allows 10 exports per day → the Pro plan ≥ 100 for ₹900.\\n"
    code = f"""import sys
from putright import cli, onboard
whole = onboard.new_service
onboard.new_service = lambda folder, name, urls, today: whole(folder, name, urls, today, lambda _: "{page}")
sys.argv = ["putright", "new", "my-service", "--name", "Exporter", "https://example.com/prices"]
cli.main()
"""
    (tmp_path / "typed.py").write_text(code, encoding="utf-8")
    done = subprocess.run([sys.executable, "typed.py"], cwd=tmp_path, capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}, timeout=300)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-600:]
    assert "→ the Pro plan ≥ 100 for ₹900" in done.stdout.decode("utf-8")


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
