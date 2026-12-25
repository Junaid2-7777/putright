"""Reading the live pages: what counts as a change, and what must never look like one."""
import asyncio
import json
import re
import time
from dataclasses import replace
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient

from putright import facts, watch, web, work
from putright.facts import correct, day_they_stood, told, with_copies
from putright.letters import day_they_were_read
from putright.libraries import LIBRARIES, from_pages
from putright.pages import Pages, _cut, addresses, counted, markdown, service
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


def test_a_day_can_have_more_than_one_version(folder):
    """A price that changes at noon is news at noon."""
    prices = lambda n: lambda _: PRICES.replace("10 exports", f"{n} exports")  # noqa: E731
    assert look(folder, TODAY, prices(5)).version == "2026.12.23"
    assert look(folder, TODAY, prices(6), at="0905").version == "2026.12.23.0905"
    assert look(folder, TODAY, prices(7), at="0905").version == "2026.12.23.0906", "two in one minute"
    assert look(folder, TODAY, prices(8), at="1530").version == "2026.12.23.1530"
    assert look(folder, TODAY, prices(9), again=True, at="1600").version == "2026.12.23.1530", "nobody uses that one yet, so it is made anew"
    assert look(folder, TODAY, prices(9), at="1700").version == ""
    assert look(folder, date(2026, 12, 24), prices(4)).version == "2026.12.24"
    assert days(folder) == ["2026-01-05", "2026-12-23", "2026-12-23-0905", "2026-12-23-0906", "2026-12-23-1530", "2026-12-24"]
    releases = service(folder)["releases"]
    assert list(releases) == ["2026.1.5", "2026.12.23", "2026.12.23.0905", "2026.12.23.0906", "2026.12.23.1530", "2026.12.24"] and releases["2026.12.23.1530"] == "2026-12-23"
    assert [next(s.text for s in Pages("", folder, v).statements())[21:29] for v in releases] == ["10 expor", "5 export", "6 export", "7 export", "9 export", "4 export"]
    assert Pages("", folder, "2026.12.23.1530").day == TODAY and list(addresses(folder, "2026.12.23.1530")) == ["Prices"]


def test_a_version_of_tomorrow_is_a_fault_of_a_clock(folder):
    look(folder, date(2026, 12, 24), lambda _: PRICES.replace("10 exports", "5 exports"))
    with pytest.raises(NoPage, match="still to come"):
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


def test_a_page_that_is_down_does_not_hold_back_the_others(folder):
    """Its last copy goes along, and the version says from which day that is, because a letter says "the page, as it stood on"."""
    two_pages(folder)
    changed, up = PRICES.replace("10 exports", "5 exports"), []

    def get(url):
        if "limits" not in url:
            return changed
        if not up:
            raise NoPage("The page answered with 503.")
        return "# Limits\n\nA file may be 5 MB in size.\n"

    seen = look(folder, TODAY, get)
    assert (seen.version, seen.gone, seen.new, seen.kept) == ("2026.12.23", 1, 1, {"limits.md": "2026-01-05"})
    assert seen.problems == ("limits.md: The page answered with 503. Its copy of 5 January 2026 is kept.",)
    pages = Pages("", folder, "2026.12.23")
    line = {s.page: vars(s) for s in pages.statements()}
    assert pages.read_on([line["Prices"]]) == TODAY and pages.read_on([line["Prices"], line["Limits"]]) == date(2026, 1, 5)
    later = look(folder, date(2026, 12, 24), lambda url: get(url).replace("5 exports", "4 exports"))
    assert later.kept == {"limits.md": "2026-01-05"}, "a copy of a copy is as old as the first one"
    up.append(1)
    seen = look(folder, date(2026, 12, 24), lambda url: get(url).replace("5 exports", "4 exports"), again=True)
    assert seen.version == "2026.12.24" and not seen.kept and not (folder / "2026-12-24" / "carried.json").exists()
    up.clear()
    assert not Pages("", folder, "2026.12.24").read_on([line["Limits"]]) < date(2026, 12, 24)
    assert look(folder, date(2026, 12, 24), get, again=True).kept == {"limits.md": "2026-12-24"}, "that copy is of today"


def test_a_new_version_waits_for_a_person_who_looks_at_a_short_page(folder):
    """It did change, so its old copy beside the new pages could say the opposite of them."""
    two_pages(folder)
    get = lambda url: "# Limits\n\nA file may be 9 MB in size.\n" if "limits" in url else "# Prices\n\nThe Free plan allows 5 exports per day.\n"  # noqa: E731
    seen = look(folder, TODAY, get, accept=("limits.md",))
    assert seen.version == "" and seen.short == ("prices.md",) and (seen.gone, seen.new) == (1, 1) and days(folder) == ["2026-01-05"]
    assert seen.notes[1] == "No new version is kept until a person has looked at prices.md."
    seen = look(folder, TODAY, get, accept=("limits.md", "prices.md"))
    assert seen.version == "2026.12.23" and (seen.gone, seen.new) == (4, 2) and not seen.kept


def test_a_page_that_is_new_among_the_sources_is_no_change_of_the_others(folder):
    """The older versions hold no copy of it, so nobody can say that it has changed."""
    about = json.loads((folder / "service.json").read_text(encoding="utf-8"))
    about["sources"]["pricing.md"] = "https://example.com/pricing"
    (folder / "service.json").write_text(json.dumps(about), encoding="utf-8")
    assert Pages("", folder, "2026.1.5").ready() and list(addresses(folder, "2026.1.5")) == ["Prices"]

    def down(url):
        if "pricing" in url:
            raise NoPage("The page answered with 503.")
        return PRICES

    seen = look(folder, TODAY, down)
    assert seen.version == "" and seen.problems == ("pricing.md: The page answered with 503. There is no older copy of it.",) and seen.notes[0] == "The live pages that could be read say the same as before."
    seen = look(folder, TODAY, lambda url: "# Plans\n\nThe Firm plan costs $99 per month.\n" if "pricing" in url else PRICES)
    assert (seen.version, seen.gone, seen.new) == ("2026.12.23", 0, 0) and seen.notes[:2] == ("The live pages say the same as before.", "pricing.md was read for the first time. Its statements (1) do not count as a change.")
    assert "The Firm plan costs $99 per month." in [s.text for s in Pages("", folder, seen.version).statements()]


def test_the_log_says_that_pages_changed_only_if_one_was_read(folder):
    def down(_):
        raise NoPage("The page answered with 503.")

    nobody_knows = "None of the live pages could be read, so nobody knows whether they say something else now."
    assert look(folder, TODAY, down).notes == (nobody_knows,)
    changed = lambda _: PRICES.replace("10 exports", "5 exports")  # noqa: E731
    assert look(folder, TODAY, changed).notes[0] == "The live pages have changed. Statements gone: 1, new: 1."
    assert look(folder, TODAY, down, again=True).notes == (nobody_knows,), "the version of this morning is still there, and that is no news"
    assert look(folder, TODAY, changed, again=True).notes[0] == "The live pages say the same as at the last look."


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
    "/wall": ("text/html", SHELL.format("", "<main><h1>Sign in</h1><p>Sign in to your account to continue reading this article.</p><p>Forgot your password? Reset it here at any time.</p></main>").encode()),
    "/partners": ("text/html", SHELL.format("Kite", "<div class='sp'><h2>We value your privacy</h2><p>We and our 842 partners keep cookies on your device to show you ads. You can refuse these cookies.</p><button>Accept</button></div><script src='/a.js'></script>").encode()),
    "/shop": ("text/html", SHELL.format("Prices", "<main><h1>Prices</h1><p>The Pro plan costs $12.</p></main><div class='modal'><h2>Welcome back</h2><form><input type='email'><input type='password'><button>Sign in</button></form></div>").encode()),
    "/sso-help": ("text/html", SHELL.format("Single sign-on | Kite", "<noscript>Some pictures need JavaScript.</noscript><main><h1>Single sign-on</h1><p>The Pro plan costs $12. Ask the person who runs your workspace to turn it on for everybody.</p></main>").encode()),
    "/passkey": ("text/html", SHELL.format("Sign in with a passkey", "<main><h1>Sign in with a passkey</h1><p>People answer your questions if a passkey is lost. Everybody can have more than one of them, on a phone and on a computer. Ask the person who runs your workspace first.</p></main><footer><input type='email'></footer>").encode()),
    "/euro": ("text/html", SHELL.format("Prices", "<main><h1>Prices</h1><p>The Pro plan costs 12 € for everybody in the café.</p></main>").replace("<head>", '<head><meta charset="windows-1252">').encode("cp1252")),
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


def test_a_page_that_comes_back_with_half_of_its_lines_waits(folder):
    """A table that loads its second half later. The rest says the same as before, so nothing but the count gives it away."""
    table = lambda rows: "# Limits\n\n| What | Free | Pro |\n|---|---|---|\n" + "".join(f"| Limit {chr(65 + n)} | {n + 100} | {n + 200} |\n" for n in range(rows))  # noqa: E731
    (folder / "2026-01-05" / "prices.md").write_text(table(12), encoding="utf-8")
    seen = look(folder, TODAY, lambda _: table(6))
    assert seen.version == "" and seen.short == ("prices.md",) and "had 12 statements, and now it has 6" in seen.failed["prices.md"] and days(folder) == ["2026-01-05"]
    seen = look(folder, TODAY, lambda _: table(8))
    assert seen.version and any("fell from 24 to 16" in note for note in seen.notes), "a page may shrink, and then the note says so"


def test_a_small_page_that_loses_its_only_amount_waits(folder):
    (folder / "2026-01-05" / "prices.md").write_text("# Limits\n\nThe Free plan allows 10 exports per day.\n\nAsk us for more.\n", encoding="utf-8")
    seen = look(folder, TODAY, lambda _: "# Limits\n\nThis part could not be shown.\n\nAsk us for more.\n")
    assert seen.version == "" and seen.short == ("prices.md",) and "held 1 different amount, and now it holds none" in seen.failed["prices.md"]


def test_a_look_names_the_prices_that_it_left_out(folder):
    seen = look(folder, TODAY, lambda _: PRICES.replace("The Pro plan costs $12 per month.", "The Pro plan costs $15 $12 per month."))
    assert any("Taken for prices from before a sale, and left out: $15." in note for note in seen.notes)


@pytest.mark.parametrize(("path", "why"), [("/list.pdf", "This is a PDF"), ("/hidden.pdf", "This is a PDF"), ("/data", "application/json"), ("/photo", "image/png"), ("/zip", "a file"), ("/login", "to sign in"), ("/sso", "to sign in"), ("/cookies", "about cookies"), ("/scripts", "by scripts"), ("/needs", "by scripts"), ("/wall", "to sign in"), ("/partners", "about cookies")])
def test_what_is_no_source_is_refused_with_a_reason(site, path, why):
    with pytest.raises(NoPage, match=why):
        watch.fetch(site + path)


@pytest.mark.parametrize("path", ["/plain", "/raw", "/small", "/shop", "/sso-help"])
def test_a_short_page_with_a_price_is_a_source(site, path):
    """Even beside a cookie banner, a script or a box to sign in, and if the server does not say what it sends."""
    assert "The Pro plan costs $12." in watch.fetch(site + path) and "cookies" not in watch.fetch(site + path)


def test_a_short_page_without_a_price_is_a_source_too(site):
    assert all("People answer your questions" in watch.fetch(site + path) for path in ("/open", "/passkey"))


def test_a_page_in_older_letters_keeps_its_prices(site):
    assert "12 € for everybody in the café" in watch.fetch(site + "/euro")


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
    monkeypatch.setattr(work, "look", lambda where, day, **more: look(where, day, lambda _: PRICES.replace("10 exports", "5 exports"), **more))
    app = web.create(tmp_path / "a.db", library="exporter")
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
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
    monkeypatch.setattr(work, "look", lambda where, day, **more: look(where, day, lambda _: PRICES.replace("10 exports", "5 exports"), **more))

    async def no_repair(*_, **__):
        return None

    monkeypatch.setattr(work, "mend", no_repair)
    app = web.create(tmp_path / "a.db", library="exporter", look_every=1)
    app.state.store.add_answer(id="a1", source="file", person="p1", question="How many exports?", body="The Free plan allows 10 exports per day.", answered="2026-01-06", release="2026.1.5",
                               check_kind="pages", check={"lines": [{"page": "", "under": "Prices", "text": "The Free plan allows 10 exports per day."}]}, thread_open=True)  # fmt: skip
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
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
    assert look(folder, TODAY, lambda _: PRICES).notes[1:] == ("Different amounts read: prices.md 2 of 2.",)
    seen = look(folder, TODAY, lambda _: PRICES + "\n<!-- putright saw these amounts: 10 | $12 | $15 -->\n")
    assert seen.notes[1:] == ("prices.md: 1 of the 3 different amounts on the page stands in no statement: $15. No answer can be checked against it.",)


def test_the_first_look_comes_as_soon_as_the_past_answers_are_read():
    """Not after the first pause of six hours, and it writes down what went wrong instead of a change."""
    log, busy, looks = [], [True, True, False], []

    async def look_now():
        looks.append(len(busy))
        if len(looks) == 1:
            raise NoPage("The page answered with 503.")
        if len(looks) == 2:
            raise ValueError("odd")
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(asyncio.wait_for(watch.keep_looking(look_now, lambda: busy.pop(0) if busy else False, lambda *said: log.append(said), hours=0, pause=0), 5))
    assert looks == [0, 0, 0], "it waited until nothing was being tested"
    assert log == [("looked", "The live pages were not read. The page answered with 503."), ("error", "The look at the live pages failed: ValueError: odd")]


def test_a_letter_names_the_day_on_which_that_page_was_read(folder):
    two_pages(folder)

    def get(url):
        if "limits" in url:
            raise NoPage("The page answered with 503.")
        return PRICES.replace("10 exports", "5 exports")

    look(folder, TODAY, get)
    pages = Pages("", folder, "2026.12.23")
    line = {s.page: vars(s) for s in pages.statements()}
    assert day_they_were_read([line["Prices"]], pages, "23 December 2026") == "23 December 2026"
    assert day_they_were_read([line["Limits"]], pages, "23 December 2026") == "5 January 2026"


def test_an_error_in_one_page_does_not_stop_the_others(folder):
    two_pages(folder)

    def get(url):
        if "limits" in url:
            raise IndexError("list index out of range")
        return PRICES.replace("10 exports", "5 exports")

    seen = look(folder, TODAY, get)
    assert seen.version == "2026.12.23" and seen.kept == {"limits.md": "2026-01-05"} and "limits.md: The page could not be read (IndexError)." in seen.problems[0]


def test_a_page_that_never_gave_all_its_amounts_is_not_new_each_time(folder):
    """It came back as it was. Nobody has to say every six hours that this is right."""
    page = PRICES + "\n<!-- putright saw these amounts: 10 | $12 | $1 | $2 | $3 | $4 | $6 -->\n"
    (folder / "2026-01-05" / "prices.md").write_text(page, encoding="utf-8")
    seen = look(folder, TODAY, lambda _: page)
    assert not seen.short and not seen.failed and seen.notes[0] == "The live pages say the same as before." and "No answer can be checked against them." in seen.notes[1]
    assert look(folder, TODAY, lambda _: page.replace("10 exports", "5 exports")).version == "2026.12.23"


def test_the_day_of_a_line_is_that_of_the_page_that_holds_it(folder):
    """Two pages may have the same title, and a letter that names an old day for a line of today is not true."""
    two_pages(folder)
    (folder / "2026-01-05" / "limits.md").write_text("# Prices\n\nA file may be 5 MB in size.\n\nAsk us for a longer trial of any plan.\n", encoding="utf-8")

    def get(url):
        if "limits" in url:
            raise NoPage("The page answered with 503.")
        return PRICES.replace("10 exports", "5 exports")

    pages = Pages("", folder, look(folder, TODAY, get).version)
    line = {s.text: vars(s) for s in pages.statements()}
    assert pages.read_on([line["The Free plan allows 5 exports per day."]]) == TODAY
    assert pages.read_on([line["A file may be 5 MB in size."]]) == date(2026, 1, 5)
    assert pages.read_on([line["Ask us for a longer trial of any plan."]]) == TODAY, "both pages say it, and one of them was read today"


def test_a_page_that_is_gone_for_good_says_what_to_do(folder):
    two_pages(folder)

    def get(url):
        if "limits" in url:
            raise NoPage("The page answered with 404. There is no page at this address.")
        return PRICES

    assert look(folder, TODAY, get).problems == ("limits.md: The page answered with 404. There is no page at this address. Its copy of 5 January 2026 is kept, and answers are still held against it. If the page is gone for good, take it out of service.json, and the next version is made without it.",)


def test_no_letter_names_a_day_on_which_the_page_was_down(folder, monkeypatch):
    """"The page of 23 December said" is not true of a copy from January, and neither is "the pages I have of 23 December" if one of them is that copy."""
    two_pages(folder)
    down = [True]

    def get(url):
        if "limits" in url:
            if down:
                raise NoPage("The page answered with 503.")
            return "# Limits\n\nAsk us how large a file may be before you send it.\n"
        return PRICES.replace("10 exports", f"{5 - len(down)} exports")

    look(folder, TODAY, get)
    middle = Pages("Kite", folder, "2026.12.23")
    size = next(vars(s) for s in middle.statements() if "5 MB" in s.text)
    down.clear()
    after = replace(middle, version=look(folder, date(2026, 12, 24), get, accept=("limits.md",)).version)
    assert day_they_stood([size], after, "2026.12.23") == "5 January 2026"
    assert with_copies(after, "24 December 2026") == "24 December 2026" and with_copies(middle, "23 December 2026") == "23 December 2026 (one of them is a copy of 5 January 2026)"

    async def nothing(*_, **__):
        return facts.Said(facts.CannotSay(reason="The pages do not say it.", off_topic=False), [], None, [], 1, 1, settled=True)

    monkeypatch.setattr(facts, "state", nothing)
    answer = {"question": "How large may a file be?", "body": "A file may be 5 MB in size.", "release": "2026.12.23", "original_body": None}
    letter = asyncio.run(correct(answer, {"lines": [size], "marks": None}, [size], after, "23 December 2026", "24 December 2026"))["message"]
    assert "The page of 5 January 2026 said so." in letter and "23 December 2026 said" not in letter
    wrong = asyncio.run(correct(answer | {"body": "A file may be 9 MB in size."}, {"lines": [size], "marks": None, "standing": "already broken"}, [size], middle, "23 December 2026", "23 December 2026"))["message"]
    assert "The page, as it stood on 5 January 2026, says:" in wrong


def test_a_letter_names_the_day_of_the_line_it_shows(folder):
    """The line it leaves out may stand on a page that was down. That is no reason to date the other one earlier."""
    two_pages(folder)

    def get(url):
        if "limits" in url:
            raise NoPage("The page answered with 503.")
        return PRICES.replace("10 exports", "4 exports")

    look(folder, TODAY, get)
    pages = Pages("Kite", folder, "2026.12.23")
    exports, size = (next(vars(s) for s in pages.statements() if words in s.text) for words in ("4 exports", "5 MB"))
    letter = told("The Free plan allows 4 exports per day.", [exports, size], "23 December 2026", pages=pages, question="How many exports?")
    assert "The page, as it stood on 23 December 2026, says:" in letter and "5 MB" not in letter and " more" not in letter
    assert "The page, as it stood on 5 January 2026, says:" in told("A file may be 5 MB in size.", [exports, size], "23 December 2026", pages=pages, question="How large?")
