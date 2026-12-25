"""The script that runs the whole loop on its own: another question each time, an old page on purpose, and no key means one clear sentence instead of a failed result."""
import json
import re
import socket
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import loops  # noqa: E402

from putright.libraries import LIBRARIES  # noqa: E402


@pytest.fixture
def started(monkeypatch, tmp_path):
    """main() with a loop that is played, in an empty folder. Returns what each loop was asked."""
    asked = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(loops, "is_free", lambda port: True)  # another program on this computer may use it
    monkeypatch.setattr(loops, "loop", lambda n, question, other, *_: asked.append((question, other)) or {"ok": n != 2, "asked": question})

    def start(*words):
        monkeypatch.setattr(sys, "argv", ["loops.py", *words])
        loops.main()
        return asked

    return start


def test_without_a_key_nothing_starts_and_no_result_is_written(started, monkeypatch, tmp_path):
    monkeypatch.delenv("ADAPTION_API_KEY")
    with pytest.raises(SystemExit, match="no key is set"):
        started("3")
    assert not (tmp_path / "evidence").exists()


def test_each_loop_asks_something_else_and_the_result_names_the_commit_and_the_page(started, tmp_path):
    asked = started("3", "--first", "4")
    assert asked == [loops.QUESTIONS[3], loops.QUESTIONS[4], loops.QUESTIONS[0]]
    kept = json.loads(next((tmp_path / "evidence").glob("loops-*.json")).read_text(encoding="utf-8"))
    assert (kept["ran_to_the_end"], kept["of"], kept["starts_on"]) == (2, 3, "2025.1.21") and kept["commit"] and "On purpose" in kept["why_that_page"]
    started("1")
    assert len(list((tmp_path / "evidence").glob("loops-*.json"))) == 2  # the older result stays


def test_a_loop_that_fails_is_a_result_too(started, monkeypatch, tmp_path):
    def broken(*_):
        raise TimeoutError("The answer took more than 600 s")

    monkeypatch.setattr(loops, "loop", broken)
    monkeypatch.setattr(sys, "argv", ["loops.py", "1"])
    loops.main()
    kept = json.loads(next((tmp_path / "evidence").glob("loops-*.json")).read_text(encoding="utf-8"))
    assert kept["ran_to_the_end"] == 0 and "600 s" in kept["loops"][0]["stopped"]


def test_a_program_that_never_came_up_is_no_result(started, monkeypatch, tmp_path):
    """A port that was in use became "0 of 1 loops ran to the end", and the first file of its kind counts for good."""
    def never(*_):
        raise loops.NeverStarted("the program ended by itself")

    monkeypatch.setattr(loops, "loop", never)
    monkeypatch.setattr(sys, "argv", ["loops.py", "1"])
    with pytest.raises(SystemExit, match="no result was written"):
        loops.main()
    monkeypatch.undo()
    monkeypatch.chdir(tmp_path)
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        monkeypatch.setattr(sys, "argv", ["loops.py", "1", "--port", str(other.getsockname()[1])])
        with pytest.raises(SystemExit, match="Another program uses port"):
            loops.main()
    assert not (tmp_path / "evidence").exists()


def test_the_result_repeats_no_text_of_the_program_and_counts_what_was_not_clean():
    seen = httpx.HTTPStatusError("Traceback in C:/somewhere/app.py", request=httpx.Request("GET", "http://x"), response=httpx.Response(500))
    assert loops.in_short(seen) == "HTTPStatusError: the program answered 500" and loops.in_short(OSError("C:/somewhere/ledger.db")) == "OSError"
    found = loops.summed([{"ok": True, "errors": [], "pages_a_person_had_to_confirm": ["usage.md"]}, {"ok": True, "errors": ["x"], "pages_a_person_had_to_confirm": []}, {"ok": False, "stopped": "OSError"}])
    assert found == {"ran_to_the_end": 2, "of": 3, "without_an_error": 1, "with_pages_confirmed_by_the_script": 1}
    assert loops.in_one_sentence(found) == "2 of 3 loops ran to the end, 1 of them without an error. In 1 the script confirmed pages that a person should have looked at."


def test_the_questions_fit_the_pages():
    """The first of a pair names something whose line changed between the old page and a newer one. The second names something that neither page mentions."""
    then, now = (" ".join(map(str, LIBRARIES[name].lab(version).statements())).lower() for name, version in (("docker-hub", loops.BEGIN), ("demo", list(LIBRARIES["demo"].releases)[-1])))
    assert len({q for pair in loops.QUESTIONS for q in pair}) == 2 * len(loops.QUESTIONS) >= 10
    for line in ("pull rate limit per hour: 40", "pull rate limit per hour: 10 per ip address", "pulls per month: 25k", "up to 50 gb", "pulls per month: 1m"):
        assert line in then and line not in now
    for word in ("uptime", "paypal", "student", "city", "podman"):
        assert not re.search(rf"\b{word}", then) and not re.search(rf"\b{word}", now), word


def test_the_copy_holds_the_old_page_only_and_no_price_page(tmp_path):
    folder = loops.pages_for(tmp_path, "")
    assert [p.name for p in folder.iterdir() if p.is_dir()] == [loops.BEGIN]
    assert "pricing.md" not in json.loads((folder / "service.json").read_text(encoding="utf-8"))["sources"]
    assert {p.name for p in loops.pages_for(tmp_path / "b", "2025.3.27").iterdir() if p.is_dir()} == {loops.BEGIN, "2025.3.27"}
