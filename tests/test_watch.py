"""Reading the live pages: what counts as a change, and what must never look like one."""
import json
import re
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient

from putright import watch, web
from putright.libraries import LIBRARIES, from_pages
from putright.pages import _cut, counted, markdown
from putright.watch import NoPage, look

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


def test_a_page_that_goes_down_later_that_day_loses_nothing(folder):
    def down(_):
        raise NoPage("The page answered with 503.")

    changed = PRICES.replace("10 exports", "5 exports")
    look(folder, TODAY, lambda _: changed)
    seen = look(folder, TODAY, down, again=True)
    assert (seen.version, seen.gone, seen.new) == ("2026.12.23", 1, 1) and "prices.md" in seen.failed
    assert (folder / "2026-12-23" / "prices.md").read_text(encoding="utf-8") == changed


def two_pages(folder):
    """A second page with an address of its own."""
    (folder / "2026-01-05" / "limits.md").write_text("# Limits\n\nA file may be 5 MB in size.\n", encoding="utf-8")
    about = json.loads((folder / "service.json").read_text(encoding="utf-8"))
    about["sources"]["limits.md"] = "https://example.com/limits"
    (folder / "service.json").write_text(json.dumps(about), encoding="utf-8")


def test_a_page_nobody_reads_is_not_in_the_version_of_today(folder):
    """It has no address, so nobody can say how it stands today. The old version keeps it."""
    (folder / "2026-01-05" / "storage.md").write_text("# Storage\n\nThe Free plan has 2 GB of storage.\n", encoding="utf-8")
    (folder / "2026-01-05" / "notice.md").write_text("The new limits start on 1 March 2026.\n", encoding="utf-8")
    assert look(folder, TODAY, lambda _: PRICES).version == "" and days(folder) == ["2026-01-05"], "the pages that were read say the same"
    seen = look(folder, TODAY, lambda _: PRICES.replace("10 exports", "5 exports"))
    assert (seen.version, seen.gone, seen.new) == ("2026.12.23", 1, 1), "a page that was not read is not counted as changed"
    assert [f.name for f in (folder / "2026-12-23").glob("*.md")] == ["prices.md"] and (folder / "2026-01-05" / "storage.md").exists()


def test_a_new_version_waits_for_a_page_that_is_down(folder):
    """Its last copy is of another day, and a message says "the page, as it stood on"."""
    two_pages(folder)
    changed, up = PRICES.replace("10 exports", "5 exports"), []

    def get(url):
        if "limits" not in url:
            return changed
        if not up:
            raise NoPage("The page answered with 503.")
        return "# Limits\n\nA file may be 5 MB in size.\n"

    with pytest.raises(NoPage, match="limits.md could not be read. The page answered with 503."):
        look(folder, TODAY, get)
    assert days(folder) == ["2026-01-05"]
    up.append(1)
    assert look(folder, TODAY, get).version == "2026.12.23"
    up.clear()
    assert look(folder, TODAY, get, again=True).version == "2026.12.23", "the copy is of today"


def test_a_new_version_waits_for_a_person_who_looks_at_a_short_page(folder):
    two_pages(folder)
    get = lambda url: "# Limits\n\nA file may be 9 MB in size.\n" if "limits" in url else "# Prices\n\nThe Free plan allows 5 exports per day.\n"  # noqa: E731
    seen = look(folder, TODAY, get, accept=("limits.md",))
    assert seen.version == "" and seen.short == ("prices.md",) and (seen.gone, seen.new) == (1, 1) and days(folder) == ["2026-01-05"]
    assert look(folder, TODAY, get, accept=("limits.md", "prices.md")).version == "2026.12.23"


def test_a_page_that_got_much_shorter_waits_for_a_person(folder):
    """It can be a fault or a cleaned-up page, and nothing on the page tells which."""
    page = "# Prices\n\nThe Free plan allows 5 exports per day.\n"
    seen = look(folder, TODAY, lambda _: page)
    assert seen.version == "" and seen.short == ("prices.md",) and days(folder) == ["2026-01-05"]
    seen = look(folder, TODAY, lambda _: page, accept=("prices.md",))
    assert (seen.version, seen.gone, seen.new, seen.short) == ("2026.12.23", 3, 1, ())
    seen = look(folder, TODAY, lambda _: PRICES, again=True)  # not in use yet, and the page is back to what it was
    assert seen.version == "" and days(folder) == ["2026-01-05"]


def test_a_page_that_says_other_things_waits_for_a_person(folder):
    """A maintenance page can be as long as the page it stands in for."""
    page = "# Sorry\n\nWe are doing maintenance right now.\n\nPlease come back in an hour.\n\nThe status page has the details.\n"
    seen = look(folder, TODAY, lambda _: page)
    assert seen.version == "" and seen.short == ("prices.md",) and "0 of the 3 statements" in seen.failed["prices.md"] and days(folder) == ["2026-01-05"]
    assert look(folder, TODAY, lambda _: PRICES.replace("# Prices", "# Plans and prices")).version, "a page with a new name still says what it said"
    assert look(folder, TODAY, lambda _: page, again=True, accept=("prices.md",)).version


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


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]", "10.0.0.8", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "[fd00::1]", "[::ffff:127.0.0.1]", "[64:ff9b::7f00:1]"])
def test_no_address_inside_this_computer_or_network_is_read(host):
    with pytest.raises(NoPage, match="private network"):
        watch.fetch(f"http://{host}/prices")


SHELL = "<!doctype html><html><head><title>{}</title></head><body>{}</body></html>"
BANNER = '<div id="cookie-banner"><p>We use cookies to make this site better. You can choose which ones you allow.</p><button>Accept all</button></div>'
LOGIN = '<main><h1>Welcome back</h1><form><label>E-mail</label><input type="email"><label>Password</label><input type="password"><button>Sign in</button></form><p>14 day trial</p></main>'
KINDS = {  # {path: (what the server says it is, the page)}
    "/list.pdf": ("application/pdf", b"%PDF-1.7 ..."),
    "/hidden.pdf": ("application/octet-stream", b"%PDF-1.7 ..."),
    "/data": ("application/json", b'{"price": 5}'),
    "/photo": ("image/png", b"\x89PNG"),
    "/zip": ("", b"PK\x03\x04\0\0"),
    "/login": ("text/html", SHELL.format("Kite", LOGIN).encode()),
    "/sso": ("text/html", SHELL.format("Sign in to Kite", "<main><h1>Kite</h1><p>Enter your e-mail address to go on.</p></main>").encode()),
    "/cookies": ("text/html", SHELL.format("Kite", BANNER + '<div id="app"></div>').encode()),
    "/scripts": ("text/html", SHELL.format("Kite prices", '<div id="root"></div><script src="/app.js"></script>').encode()),
    "/needs": ("text/html", SHELL.format("Kite prices", "<noscript>Please turn on JavaScript.</noscript><main><p>Loading the prices of all our plans for you, this can take a moment or two.</p></main>").encode()),
    "/plain": ("", b"# Prices\n\nThe Pro plan costs $12.\n"),
    "/raw": ("application/octet-stream", b"# Prices\n\nThe Pro plan costs $12.\n"),
    "/small": ("text/html; charset=utf-8", SHELL.format("Prices", BANNER + "<main><h1>Prices</h1><p>The Pro plan costs $12.</p></main><script>a()</script>").encode()),
    "/open": ("text/html", SHELL.format("Help", BANNER + "<main><h1>Help</h1><p>People answer your questions on every working day, in English, French and German.</p></main><script>a()</script>").encode()),
}


class Site(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path in KINDS:
            kind, page = KINDS[self.path]
            self.send_response(200)
            if kind:
                self.send_header("content-type", kind)
            self.end_headers()
            self.wfile.write(page)
            return
        away = {"/moved": "/prices.md", "/inside": f"http://localhost:{self.server.server_port}/prices.md", "/file": "file:///C:/secret.txt", "/circle": "/circle"}.get(self.path)
        self.send_response(302 if away else 404 if self.path == "/none" else 200)
        self.send_header("location" if away else "content-type", away or "text/markdown")
        self.end_headers()
        if self.path == "/prices.md":
            self.wfile.write(f"{PRICES}\nAsked for at {self.headers['host']}.\n".encode())
        if self.path == "/sly":
            self.wfile.write(b"# Prices\n\nIt costs $5.\n\n<!-- putright saw these amounts: $5 -->\n\nIt costs $9.\n")
        try:
            for _ in range(100 if self.path == "/slow" else 0):  # each byte comes in time, the page never does
                self.wfile.write(b"a")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass


@pytest.fixture
def site(monkeypatch):
    """A site on this computer that counts as public, unless it is called localhost."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    Thread(target=server.serve_forever, daemon=True).start()
    real = watch._public
    monkeypatch.setattr(watch, "_public", lambda host, port: "127.0.0.1" if host == "shop.example" else real(host, port))
    yield f"http://shop.example:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_every_address_a_page_sends_us_to_is_checked(site):
    assert watch.fetch(site + "/prices.md") == watch.fetch(site + "/moved") == f"{PRICES}\nAsked for at {site[7:]}.\n"
    for path, why in (("/inside", "private network"), ("/file", "https"), ("/circle", "sent us on"), ("/none", "404")):
        with pytest.raises(NoPage, match=why):
            watch.fetch(site + path)


def test_only_we_say_what_was_seen_on_a_page(site):
    assert str(counted(watch.fetch(site + "/sly"))) == "amounts seen: 2, kept: 2"


@pytest.mark.parametrize(("path", "why"), [("/list.pdf", "This is a PDF"), ("/hidden.pdf", "This is a PDF"), ("/data", "application/json"), ("/photo", "image/png"), ("/zip", "a file"), ("/login", "to sign in"), ("/sso", "to sign in"), ("/cookies", "about cookies"), ("/scripts", "by scripts"), ("/needs", "by scripts")])
def test_what_is_no_source_is_refused_with_a_reason(site, path, why):
    with pytest.raises(NoPage, match=why):
        watch.fetch(site + path)


@pytest.mark.parametrize("path", ["/plain", "/raw", "/small"])
def test_a_short_page_with_a_price_is_a_source(site, path):
    """Even beside a cookie banner and a script, and if the server does not say what it sends."""
    assert "The Pro plan costs $12." in watch.fetch(site + path) and "cookies" not in watch.fetch(site + path)


def test_a_short_page_without_a_price_is_a_source_too(site):
    assert "People answer your questions" in watch.fetch(site + "/open")


def test_a_page_that_never_ends_is_given_up(site, monkeypatch):
    monkeypatch.setattr(watch, "SECONDS", 0.5)
    began = time.monotonic()
    with pytest.raises(NoPage, match="longer than"):
        watch.fetch(site + "/slow")
    assert time.monotonic() - began < 5


def test_a_web_page_becomes_statements(tmp_path):
    page = """<!doctype html><html><head><title>x</title><style>.a{}</style></head><body><nav><li>Pricing of everything we sell</li></nav>
      <main><h1>Limits</h1><p>These limits apply to <b>every</b> account&nbsp;today.</p><script>var a = 1</script>
      <h2>Requests</h2><table><thead><tr><th>Plan</th><th>Requests per day</th></tr></thead><tbody><tr><td><p>Free</p></td><td>100,000</td></tr><tr><td>Paid</td><td>No limit</td></tr></tbody></table>
      <ul><li><p>The count resets at midnight UTC.</p></li><li>Errors do count as requests</li></ul></main><footer><p>All rights reserved by us</p></footer></body></html>"""
    said = [str(s) for s in _cut(markdown(page), tmp_path)]
    assert said == ["These limits apply to every account today.", "Requests: Plan: Free. Requests per day: 100,000.", "Requests: Plan: Paid. Requests per day: No limit.",
                    "Requests: The count resets at midnight UTC.", "Requests: Errors do count as requests"]  # fmt: skip
    assert {s.page for s in _cut(markdown(page), tmp_path)} == {"Limits"}  # its only heading of the first level is its name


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


def test_a_page_that_lost_most_of_its_amounts_waits_for_a_person(folder):
    """As many sentences as before, and the prices are gone: they moved into a picture, or the reader missed them."""
    had = "# Prices\n\n" + "\n\n".join(f"The plan {name} costs ${price} per month." for name, price in (("Solo", 5), ("Duo", 9), ("Team", 19), ("Firm", 49))) + "\n\nEvery plan can be cancelled on any day.\n"
    (folder / "2026-01-05" / "prices.md").write_text(had, encoding="utf-8")
    bare = re.sub(r" costs \$\d+ per month", " has a price of its own", had).replace("The plan Solo has a price of its own", "The plan Solo costs $5 per month")
    seen = look(folder, TODAY, lambda _: bare)
    assert seen.version == "" and seen.short == ("prices.md",) and "held 4 different amounts, and now it holds 1" in seen.failed["prices.md"] and days(folder) == ["2026-01-05"]
    missed = had + "\n<!-- putright saw these amounts: $5 | $9 | $19 | $49 | $1 | $2 | $3 | $4 | $6 | $7 -->\n"
    seen = look(folder, TODAY, lambda _: missed)
    assert seen.short == ("prices.md",) and "Only 4 of the 10 different amounts" in seen.failed["prices.md"]
    assert look(folder, TODAY, lambda _: bare, accept=("prices.md",)).version == "2026.12.23"


def test_every_look_says_which_amounts_were_read(folder):
    assert look(folder, TODAY, lambda _: PRICES).notes == ("Different amounts read: prices.md 2 of 2.",)
    seen = look(folder, TODAY, lambda _: PRICES + "\n<!-- putright saw these amounts: 10 | $12 | $15 -->\n")
    assert seen.notes == ("prices.md: 1 of the 3 different amounts on the page stands in no statement: $15. No answer can be checked against it.",)
