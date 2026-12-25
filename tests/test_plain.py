"""What `putright demo` serves: plain files, written once and again when something changes. No model and no network."""
import os

import pytest
from fastapi.testclient import TestClient

from putright import plain


@pytest.fixture
def places(tmp_path, monkeypatch):
    """What a site is made from, and a stand-in that writes it."""
    source, written = tmp_path / "data", []
    source.mkdir()
    (source / "demo.db").write_text("one", encoding="utf-8")

    def export(to):
        written.append(1)
        to.mkdir()
        (to / "index.html").write_text(f"site {len(written)}", encoding="utf-8")

    monkeypatch.setattr(plain, "MADE_FROM", (source,))
    monkeypatch.setattr(plain.site, "export", export)
    return source / "demo.db", tmp_path / "cache" / "demo", written


def test_the_files_are_written_once_and_again_when_something_changed(places):
    source, folder, written = places
    said = []
    for _ in range(3):
        assert plain.ready(folder, said.append) == folder
    assert len(written) == len(said) == 1
    was = source.stat()
    source.write_text("two", encoding="utf-8")
    os.utime(source, (was.st_atime - 90, was.st_mtime - 90))  # an older recording that came back
    plain.ready(folder, said.append)
    assert (folder / "index.html").read_text(encoding="utf-8") == "site 2"


def test_a_start_that_was_cut_off_is_done_again(places, monkeypatch):
    source, folder, written = places
    plain.ready(folder, str)
    source.write_text("another one", encoding="utf-8")
    whole = plain.site.export

    def cut_off(to):
        to.mkdir()
        (to / "index.html").write_text("half", encoding="utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(plain.site, "export", cut_off)
    with pytest.raises(KeyboardInterrupt):
        plain.ready(folder, str)
    monkeypatch.setattr(plain.site, "export", whole)
    plain.ready(folder, str)
    assert (folder / "index.html").read_text(encoding="utf-8") == "site 2"


@pytest.fixture
def browser(tmp_path):
    folder = tmp_path / "site"
    (folder / "pages").mkdir(parents=True)
    for name in ("index.html", "desk.html", "404.html", "vercel.json", "pages/common.js"):
        (folder / name).write_text(name, encoding="utf-8")
    (tmp_path / "private.txt").write_text("private", encoding="utf-8")
    return TestClient(plain.serve(folder))


def test_the_addresses_are_those_of_the_site(browser):
    for path, name in {"/": "index.html", "/desk": "desk.html", "/desk?all=1": "desk.html", "/pages/common.js": "pages/common.js"}.items():
        found = browser.get(path)
        assert (found.status_code, found.text) == (200, name), path
        assert found.headers["x-content-type-options"] == "nosniff" and "default-src 'self'" in found.headers["content-security-policy"] and found.headers["cache-control"] == "no-cache"
    assert browser.get("/pages/common.js").headers["content-type"].startswith("text/javascript"), "Windows may call it plain text, and then no browser runs it"
    assert browser.head("/desk").status_code == 200 and browser.get("/health").json() == {"ok": True}


def test_what_is_not_there_is_a_page_for_people_and_a_short_reply_for_programs(browser):
    lost = browser.get("/desks", headers={"accept": "text/html"})
    assert (lost.status_code, lost.text) == (404, "404.html")
    assert browser.get("/api/story", headers={"accept": "application/json"}).json() == {"detail": "Not Found"}
    for path in ("/vercel.json", "/%2e%2e/private.txt", "/..%2fprivate.txt", "/pages/..%5c..%5cprivate.txt"):
        found = browser.get(path)
        assert found.status_code == 404 and "private" not in found.text, path


def test_nothing_can_be_sent_to_it(browser):
    for path in ("/api/approve/1", "/api/ask", "/"):
        refused = browser.post(path, json={})
        assert refused.status_code == 405 and "stays in your browser" in refused.json()["detail"]


def test_no_address_makes_windows_ask_another_computer_for_a_file(browser, monkeypatch):
    """//host/share/x and \\\\host\\share\\x are files of another computer to Windows. It asks that one as soon as somebody looks whether they exist, and may send it the name and the password hash of the user."""
    from pathlib import Path

    looked_at = []
    for name in ("resolve", "is_file", "exists", "stat"):
        whole = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda self, *more, whole=whole, **named: looked_at.append(str(self)) or whole(self, *more, **named))
    for path in ("/%5C%5Cnobody%5Cshare%5Cx", "/%2F%2Fnobody/share/x", "/%2Fnobody/share/x", "/a%00b", "/C:%5CWindows%5Cwin.ini", "/" + "a" * 4000):
        assert browser.get(f"http://testserver{path}").status_code == 404, path
    assert not [p for p in looked_at if "nobody" in p or "win.ini" in p]
