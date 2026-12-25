"""The start command of the container, without a container: which pages and which past answers it hands to the program."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SHELL = shutil.which("sh")


@pytest.fixture
def start(tmp_path):
    """Runs deploy/start.sh with a stand-in for uv that writes down its words. Returns them, or what was said when it stopped."""
    if not SHELL:
        pytest.skip("there is no sh on this computer")
    (tmp_path / "bin").mkdir()
    (tmp_path / "keep").mkdir()
    (tmp_path / "bin" / "uv").write_text('#!/bin/sh\nfor word in "$@"; do echo "$word"; done\n', encoding="utf-8", newline="\n")
    (tmp_path / "bin" / "uv").chmod(0o755)

    def run(keep=tmp_path / "keep", **settings):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PUTRIGHT_") and k != "PORT"} | {"PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}"} | settings
        done = subprocess.run([SHELL, "deploy/start.sh", keep.as_posix()], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
        return done.stdout.splitlines() if done.returncode == 0 else done.stderr

    run.keep = tmp_path / "keep"
    return run


def service(folder: Path, *files: str) -> Path:
    folder.mkdir()
    for file in files:
        (folder / file).write_text("{}", encoding="utf-8")
    return folder


def test_what_comes_with_the_image_is_copied_once(start):
    pages = start.keep / "docker-hub"
    said = start()
    assert said == ["run", "--no-sync", "putright", "serve", "--host", "0.0.0.0", "--port", "8080", "--pages", pages.as_posix(), "--db", (start.keep / "ledger.db").as_posix(), "--answers", (pages / "past-answers.csv").as_posix()]
    (pages / "service.json").write_text("mine", encoding="utf-8")
    assert start() == said and (pages / "service.json").read_text(encoding="utf-8") == "mine" and not (start.keep / "docker-hub.new").exists()


def test_a_service_of_ones_own_needs_no_past_answers(start):
    mine = service(start.keep / "my service", "service.json")
    assert "--answers" not in (said := start(PUTRIGHT_SERVICE="my service")) and said[said.index("--pages") + 1] == mine.as_posix()
    (mine / "past-answers.json").write_text("[]", encoding="utf-8")
    assert start(PUTRIGHT_SERVICE="my service")[-1] == (mine / "past-answers.json").as_posix()


def test_the_settings_reach_the_program(start):
    said = start(PORT="9000", PUTRIGHT_OPTIONS="--look-every 6 --open-desk")
    assert said[said.index("--port") + 1] == "9000" and said[-3:] == ["--look-every", "6", "--open-desk"]


def test_it_says_what_is_missing(start):
    said = start(PUTRIGHT_SERVICE="my-service")
    assert "There is no folder" in said and "/my-service" in said and "docker-hub" in said
    service(start.keep / "my-service")
    assert "holds no service.json" in start(PUTRIGHT_SERVICE="my-service")
    assert "cannot write to" in start(keep=start.keep / "nowhere")


def test_the_image_holds_what_its_start_command_needs():
    made = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert 'CMD ["sh", "deploy/start.sh", "/keep"]' in made and "COPY deploy/start.sh deploy/" in made
    left_out = [line.strip("/") for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").split()]
    needs = [Path(word) for line in re.findall(r"^COPY (.+) \S+$", made, re.M) for word in line.split()]
    assert all((ROOT / path).exists() and path.parts[0] not in left_out for path in needs)
