"""The website: / where people ask and receive corrections, /desk where an operator approves them, and the pages around them.
What each side can do is in routes_visitor.py, routes_desk.py and routes_bot.py, what runs in the background in work.py, and what they share in shared.py."""
from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import routes_bot, routes_desk, routes_visitor, try_it
from .engine import hand_over, import_threads
from .keep import days, every_day, tidy, without_old
from .libraries import LIBRARIES
from .limits import most
from .record import RECORDS, record
from .releases import with_found
from .replay import load
from .settings import ROOT, check_proxies
from .shared import Shared
from .store import Store, how_many
from .tie import read
from .tracing import TRACES
from .tracing import start as start_tracing
from .webhook import address as webhook
from .webhook import keep_telling
from .work import (
    ask_again,
    carry_on,
    gone_versions,
    keep_looking,
    name_a_missing_key,
    plan_a_try,
    read_new_ones,
)

PAGES = Path(__file__).parent / "pages"
TOP = '<header class="top"><a href="/" aria-label="Putright, first page"><img src="/pages/marks/logo.svg" alt="Putright" width="126" height="40"></a><nav aria-label="Pages">{nav}</nav></header>'
WATCH, BOT = "<span class=wide>Watch a recorded run</span><span class=narrow>Watch</span>", "<span class=wide>Use it with your bot</span><span class=narrow>Your bot</span>"  # six entries have to fit on a phone
FOOT = """<footer class="foot"><p>Built by team Crashout for Future AGI Hacks 2026, Track 04, customer support.</p>
<a href="https://github.com/Junaid2-7777/putright">Code</a><a href="https://github.com/Junaid2-7777/putright/blob/main/docs/benchmarks.md">Every test, with its result</a><a href="https://github.com/Junaid2-7777/putright/blob/main/LICENSE">Licence</a>
<p class="note">Quoted pages: Docker docs (Apache 2.0), Cloudflare docs (CC BY 4.0) and GitLab docs (CC BY-SA 4.0).</p></footer>"""
LARGEST_REQUEST, LARGEST_HAND_OVER = 100_000, 6_000_000
HEADERS = {
    "cache-control": "no-cache",  # browsers ask again before reusing a page, so nobody sees an old page beside new data
    "content-security-policy": "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}


def create(db: Path | str, history: bool = True, library: str = "llama-index", answers: Path | None = None, dates: str = "", traces: Path = TRACES, look_every: float = 0, open_desk: bool = False, recorded: bool = False, begin: str = "") -> FastAPI:
    """open_desk: anyone may look at the desk, for a public demonstration. Deciding still needs the key.
    recorded: a run that is over. Its corrections can be approved and read, and nothing that would ask a model can be started.
    begin: the version a new ledger stands on. Without it, that is the newest one of a page and the first one of a library: see first_version()."""
    check_proxies()
    keep_for = 0 if recorded else days()
    if not recorded:
        most()  # a slip in the setting is said now, and not in the middle of the work
    store, to_tell = open_ledger(db, library), "" if recorded else webhook()

    @asynccontextmanager
    async def life(_: FastAPI):
        if recorded:  # no model is asked, so there is nothing to trace
            yield
            return
        here.after_work = lambda: plan_a_try(here)
        store.event("tracing", f"Traces go to {start_tracing()}.")
        name_a_missing_key(here)
        gone_versions(here)
        if keep_for:
            tidy(here, keep_for)  # before anything is read or repaired again
            here.background(every_day(here, keep_for))
        carry_on(here)
        ask_again(here)
        read_new_ones(here)  # nothing happens if a re-test is being carried on. It is followed by this anyway
        if look_every and (here.about.live or not here.about.pages):
            here.background(keep_looking(here, look_every))
        if to_tell:
            here.background(keep_telling(here, to_tell))
        yield
        here.after_work = lambda: None  # the program is being stopped, so nothing is planned any more

    app = FastAPI(title="Putright", docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    here = Shared(app, store, library, traces, open_desk, recorded)
    app.state.store, app.state.desk_key, app.state.bot_key = store, here.desk_key, here.bot_key
    load_history(here, history, begin)
    app.state.why_empty = here.why_empty()
    if answers:
        load_file(here, answers, dates)
    guard(here)
    show_pages(here)
    for side in (routes_visitor, routes_desk, routes_bot):
        app.routes.extend(side.routes(here).routes)  # as one flat list, so a test can go through every address there is
    return app


def opened(db: Path | str) -> Store:
    try:
        return Store(db)
    except sqlite3.DatabaseError as why:
        raise SystemExit(f"{db} cannot be opened as a ledger: {why}. Look at the name after --db. If the file is not there yet, it is made.") from why


def open_ledger(db: Path | str, library: str) -> Store:
    store = opened(db)
    releases = with_found(LIBRARIES[library], store).releases
    if (held := store.get("library", library)) != library:
        raise SystemExit(f"This ledger holds {held} answers. Use another file with --db for {library}{f', or start with --library {held}' if held in LIBRARIES else ''}.")
    store.put("library", library)
    if store.get("release", next(iter(releases))) not in releases:
        raise SystemExit(f"This ledger stands on version {store.get('release')}, which is not among the versions of {LIBRARIES[library].name}. Put it back, or use another file with --db.")
    return store


def first_version(here: Shared, begin: str = "") -> str:
    """Pages: the newest one we hold. Nobody may be told a limit of last year because the program was installed today, and past answers are held against the page of their own day in any case.
    A library: the first release, so that its public history can be followed from there. begin: a version or its day, if somebody chose one."""
    releases = here.releases
    if begin:
        named = begin if begin in releases else next((version for version, day in releases.items() if day == begin), "")
        if not named:
            raise SystemExit(f"{here.about.name} has no version {begin}. There are {', '.join(f'{version} ({day})' if here.about.pages else version for version, day in releases.items())}.")
        return named
    return list(releases)[-1 if here.about.pages else 0]


def load_history(here: Shared, history: bool, begin: str = "") -> None:
    """What a new ledger begins with: a version, and what the bot has said in public until the next one."""
    store, releases = here.store, here.releases
    if store.get("release"):
        return
    start = first_version(here, begin)
    years = [name for name in here.about.history if (ROOT / ".cache" / f"{name}.json").exists()]
    if history and years:
        until = [*releases.values(), "9999"][list(releases).index(start) + 1]  # everything the bot said before the next release
        rows = [r for name in years for r in load(ROOT / "data" / f"{name}.jsonl") if r["date"] < until]
        threads = [t for name in years for t in json.loads((ROOT / ".cache" / f"{name}.json").read_text(encoding="utf-8"))]
        count = import_threads(store, rows, threads, start, date.fromisoformat(releases[start]))
        store.event("imported", f"Loaded {how_many(count, 'past answer')} from the bot's public history.")
    elif history and here.about.history:
        store.put("without_history", "yes")
        store.event("imported", here.why_empty())
    store.put("began_with", start)
    store.put("release", start)  # last, so a first start that was cut short begins again


def load_file(here: Shared, answers: Path, dates: str = "") -> None:
    """On every start, because the file may have grown. Those already here are skipped, and one whose conversation the bot has closed since is not opened again by an old file.
    dates: "day-first" or "month-first", for days such as 03/02/2025."""
    try:
        took = hand_over(here.store, new := without_old(here, rows := read(answers, dates)), here.releases, here.roots, here.who_hears_now, reopens=False)
    except ValueError as problem:
        raise SystemExit(str(problem)) from problem
    for note in rows.told():
        here.store.event("imported", f"{answers.name}: {note}")
    if left := len(rows) - len(new):
        here.store.event("imported", f"{answers.name}: {how_many(left, 'answer')} older than {how_many(days(), 'day')} {'was' if left == 1 else 'were'} not taken in, as PUTRIGHT_KEEP_DAYS says.")
    if took["taken"]:
        name = here.about.name
        here.store.event("imported", f"Loaded {how_many(took['taken'], 'past answer')} from {answers.name}." + (f" {took['without_code']} hold{'s' if took['without_code'] == 1 else ''} no code that imports {name}, so no release can break them." if took["without_code"] else ""))


def guard(here: Shared) -> None:
    @here.app.middleware("http")
    async def every_request(request: Request, call_next) -> Response:
        size = request.headers.get("content-length", "0")
        most = LARGEST_HAND_OVER if request.url.path == "/api/answers" and here.is_bot(request) else LARGEST_REQUEST
        if request.headers.get("transfer-encoding"):  # its size is known only when all of it has been read
            return Response("Send the request in one piece, with the header Content-Length. This one came in pieces (Transfer-Encoding: chunked), as some HTTP clients send it by themselves.", 411)
        if not size.isdigit() or int(size) > most:
            return Response("Too large.", 413)
        # Browsers share cookies between the ports of a computer, so another program on it could press buttons here.
        if request.method != "GET" and (origin := request.headers.get("origin")) and urlsplit(origin).netloc not in (request.headers.get("host"), request.headers.get("x-forwarded-host")):
            return Response("This request came from another site.", 403)
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @here.app.exception_handler(RequestValidationError)
    def not_understood(_: Request, problem: RequestValidationError) -> JSONResponse:
        """What is wrong, and where. The input itself is left out: JSON that comes in can hold half of an emoji or NaN, and no reply can."""
        return JSONResponse({"detail": [{k: error[k] for k in ("type", "loc", "msg")} for error in problem.errors()]}, 422)


def show_pages(here: Shared) -> None:
    app, recorded = here.app, here.recorded

    @app.get("/health")
    def health() -> dict:
        """For whatever watches over this program: it answers, and its ledger can be read. Nothing else is said, because anybody may ask."""
        here.store.one("select 1 from settings")
        return {"ok": True}

    def page(name: str, request: Request, status: int = 200) -> HTMLResponse:
        """Every page has the same top and the same foot. The desk is only listed for people it opens for."""
        links = {"/": "Home" if recorded else "Ask", **({"/watch": WATCH} if recorded else {}), **({"/desk": "Desk"} if here.holds_key(request) or here.open_desk else {}), **({"/try": "Try it"} if recorded else {}), "/record": "Evidence", "/connect": BOT}
        there = {"home.html": "/", "ask.html": "/" if not recorded else "", "watch.html": "/watch", "desk.html": "/desk", "try.html": "/try", "record.html": "/record", "connect.html": "/connect"}.get(name)
        nav = "".join(f'<a href="{to}"{" aria-current=page" if to == there else ""}>{text}</a>' for to, text in links.items())
        text = (PAGES / name).read_text(encoding="utf-8")
        return HTMLResponse(text.replace("<!--top-->", TOP.format(nav=nav)).replace("<!--foot-->", FOOT), status)

    @app.get("/")
    def first_page(request: Request) -> HTMLResponse:
        """The recorded run opens with what it is about."""
        return page("home.html" if recorded else "ask.html", request)

    if recorded:

        @app.get("/read")
        def read_page(request: Request) -> HTMLResponse:
            """What one of the made-up people reads: /read?as=visitor-15"""
            return page("ask.html", request)

        if (PAGES / "watch.html").is_file():

            @app.get("/watch")
            def watch_page(request: Request) -> HTMLResponse:
                """One answer after the other goes through the loop, as it was recorded."""
                return page("watch.html", request)

    if (PAGES / "missing.html").is_file():

        @app.exception_handler(404)
        def nothing_here(request: Request, problem: HTTPException) -> Response:
            """A person who mistyped an address gets a page with the way back. A program gets the short reply it can read."""
            if request.url.path.startswith(("/api/", "/pages/")) or "text/html" not in request.headers.get("accept", ""):
                return JSONResponse({"detail": problem.detail}, 404)
            return page("missing.html", request, 404)

    @app.get("/try")
    def try_page(request: Request) -> HTMLResponse:
        """The checks in plain code, run by the visitor's browser on what they type."""
        return page("try.html", request)

    @app.get("/pages/checks/{name}")
    def checks(name: str) -> Response:
        """The files of this program that the browser runs there. Declared before /pages, which only knows the files of its own folder."""
        if name not in try_it.files():
            raise HTTPException(404, "Not Found")
        return Response(try_it.files()[name], media_type="application/json" if name.endswith(".json") else "text/plain")

    @app.get("/record")
    def record_page(request: Request) -> HTMLResponse:
        return page("record.html", request)

    @app.get("/connect")
    def connect_page(request: Request) -> HTMLResponse:
        return page("connect.html", request)

    @app.get("/api/record")
    def the_record(library: str = "") -> dict:
        mine = (here.store.get("library") or "").removesuffix("-2024")
        library = library or (mine if mine in RECORDS else "langchain")
        if library not in RECORDS:
            raise HTTPException(404, "There is no record for that library.")
        return record(library)

    app.mount("/pages", StaticFiles(directory=PAGES), name="pages")

    @app.get("/desk")
    def desk_page(request: Request) -> Response:
        """A key in the address moves into a cookie, so it does not stay in the address bar or in a shared link."""
        if not here.holds_key(request) and not here.open_desk:
            return page("closed.html", request, 403)
        if (key := request.query_params.get("key")) and here.holds_key(request):
            moved = RedirectResponse("/desk", status_code=303)
            moved.set_cookie(here.desk_cookie, key, httponly=True, samesite="strict", secure=request.url.scheme == "https")
            return moved
        return page("desk.html", request)
