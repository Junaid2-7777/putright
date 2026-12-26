"""putright demo | serve | new | forget | replay | runs"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import errno
import json
import os
import re
import socket
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from .alone import alone
from .lab import Lab, LabDown, LabError
from .libraries import LIBRARIES, from_pages
from .replay import load, replay

ROOT = Path(__file__).resolve().parents[2]
TABLES = {  # what the tables of a ledger hold: one of it, and more
    "answers": ("answer", "answers"), "questions": ("question", "questions"), "repairs": ("repair", "repairs"), "readings": ("reading", "readings"), "results": ("test result", "test results"),
    "events": ("line of the log", "lines of the log"), "deliveries": ("letter", "letters"), "before_approval": ("earlier text", "earlier texts"), "lessons": ("lesson", "lessons"),
    "files": ("line about a downloaded file", "lines about downloaded files"),
}  # fmt: skip
PATIENCE = 30  # seconds that the start waits for the two models
SHORT_LEDGERS = ROOT / ".cache" / "short"
IMPORT_ROOTS = {"llama-index": "llama_index", "llama-index-core": "llama_index.core"}


def lab(package: str, version: str, also: tuple[str, ...] = ()) -> Lab:
    # Core releases before 0.11 use pydantic without asking for it, so people had it from another package.
    extras = ("pydantic",) if package == "llama-index-core" and version.startswith("0.10.") else ()
    # LangChain passes many old import paths on to this package, and told people to install it.
    if package == "langchain":
        extras = ("langchain-community", "langchain-classic") if version.startswith("1.") else ("langchain-community",)
    return Lab(package, IMPORT_ROOTS.get(package, package.replace("-", "_")), version, (*extras, *also)).ready()


def a_port(text: str) -> int:
    if not text.isdecimal() or int(text) > 65535:
        raise argparse.ArgumentTypeError(f"{text} is no port. Choose a number up to 65535, for example 8017.")
    return int(text)


def free(host: str, port: int) -> None:
    """Asked before anything else is started or copied."""
    try:
        socket.create_server((host, port), family=socket.AF_INET6 if ":" in host else socket.AF_INET).close()
    except OSError as why:
        if why.errno == errno.EADDRINUSE:
            raise SystemExit(f"Port {port} is in use, perhaps by another Putright. Choose another one, for example --port {port + 1}.") from why


def run(app, host: str, port: int, say: str, show: str = "") -> None:
    """Serve, and give out the addresses only once they answer. `show` is opened in the browser of whoever sits at this computer."""
    import uvicorn

    class Server(uvicorn.Server):
        async def startup(self, sockets=None) -> None:
            await super().startup(sockets=sockets)
            if self.started:
                print(say, flush=True)
                if show and sys.stdout.isatty():
                    webbrowser.open(show)

    server = Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        raise SystemExit(3)


def make_short(args: argparse.Namespace) -> None:
    """Three answers instead of 24, on a ledger of their own, so that a look at the live loop does not take a quarter of an hour."""
    args.library, args.begin, args.no_history, args.pages = "docker-hub", "2025.1.21", True, None
    args.answers = ROOT / "data" / "pages" / "docker-hub" / "three-answers.csv"
    args.db = SHORT_LEDGERS / f"{datetime.now():%Y-%m-%d-%H%M%S}.db"
    args.db.parent.mkdir(parents=True, exist_ok=True)


SHORT = """
What to do:
1. Open the desk. Three answers of January and February 2025 are read against Docker's page of 21 January 2025.
2. Press 22 February in the line of days, then "Load it and test every answer again". Docker had changed its pull limits by then.
3. Do the same with 27 March and with 2 April. It changed them each time.
4. Watch the agent work, then open a card and approve it.
5. Open the letter from the card, and read what the customer reads."""


async def ask_once(name: str, how: dict, setting: str) -> str:
    """One tiny request, in the shape and with the settings of the real ones. "" if the model answers, else what is wrong and where to look."""
    from pydantic_ai import Agent, ToolOutput
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .settings import failure, model

    try:
        asked = model(name)
        async with asyncio.timeout(PATIENCE), asked.client:
            await Agent(asked, output_type=ToolOutput(bool, name="result"), retries=2, model_settings=how | {"max_tokens": 3500}).run("This only tests the connection. Reply with true.")
        return ""
    except TimeoutError:
        return f"there was no reply within {PATIENCE} seconds. The provider may be slow today, or its limit is used up for now."
    except UnexpectedModelBehavior:
        return f"its reply does not have the form that Putright asks for. Choose a model that can call tools: {setting} in .env. A wrong PUTRIGHT_BASE_URL can be the reason too."
    except Exception as error:  # whatever it is, the server starts: the desk works without a model
        return f"{failure(error, 'the provider')}. {where_to_look(error, name, setting)}"


def where_to_look(problem: Exception, name: str, setting: str) -> str:
    from pydantic_ai.exceptions import ModelRequestRejectedError

    from .settings import fault

    code = getattr(problem, "status_code", None)
    if code in (401, 403):
        return "Look at ADAPTION_API_KEY in .env."
    if "credit" in fault(problem):
        return "Look at the account that the key belongs to."
    if code in (408, 429) or code and code >= 500:
        return "This may be over in a few minutes."
    if code or isinstance(problem, ModelRequestRejectedError):  # without a status it is the library that knows the model and sends nothing
        return f"Look at {setting} in .env, which is {name} now{', and at PUTRIGHT_BASE_URL if that is right' if code in (404, 405) else ''}."
    return "Look at PUTRIGHT_BASE_URL in .env, and at the network of this computer." if fault(problem) else "Look at the four lines for the provider in .env."


def do_both_answer() -> str:
    """Asked at the start. A key that the provider does not take would otherwise show only as past answers that nobody could read."""
    from .facts import _agent
    from .pace import URGENT
    from .review import how_it_is_asked
    from .settings import MODEL, REVIEWER

    if re.search(r"[^!-~]", os.getenv("ADAPTION_API_KEY", "")):  # such a request cannot even be sent, and that looks like a missing connection
        return "Neither model answers: the key holds a character that no key has, such as a space or an ellipsis. Copy the whole key once more to ADAPTION_API_KEY in .env."

    async def both() -> list[str]:
        URGENT.set(True)  # somebody sits there and waits for the addresses
        return await asyncio.gather(ask_once(MODEL, _agent().model_settings, "PUTRIGHT_MODEL"), ask_once(REVIEWER, how_it_is_asked(REVIEWER), "PUTRIGHT_REVIEWER"))

    first, second = asyncio.run(both())
    if first == second:
        return f"Neither model answers: {first}" if first else "Both models answer."
    return "\n".join(f"The {which} model does not answer: {why}" for which, why in (("first", first), ("second", second)) if why)


def serve(args: argparse.Namespace, create) -> None:
    app = create(args.db, history=not args.no_history, library=args.library, answers=args.answers, dates=args.dates, look_every=args.look_every, open_desk=args.open_desk, begin=args.begin)
    if args.begin and (stands := app.state.store.get("release")) != args.begin and LIBRARIES[args.library].releases.get(stands) != args.begin:
        print(f"This ledger stands on {stands} already, so --from {args.begin} changes nothing. A new one begins there: use another file with --db.")
    if why := app.state.why_empty:
        print(why)
    if os.getenv("ADAPTION_API_KEY"):  # else main() has said that there is none
        print(do_both_answer(), flush=True)
    run(app, args.host, args.port, f"Questions  http://{args.host}:{args.port}/\nDesk       http://{args.host}:{args.port}/desk?key={quote(app.state.desk_key, safe='')}\nThe desk link is for the operator only.\nYour bot   POST http://{args.host}:{args.port}/api/answers with the header x-bot-key: {app.state.bot_key}" + (SHORT if args.short else ""))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # in a pipe or a file Windows writes its old letters, and a page may hold signs that they lack
    parser = argparse.ArgumentParser(prog="putright", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    move = commands.add_parser("replay", help="re-test stored answers when the library moves from one release to another")
    move.add_argument("--package", default="llama-index-core")
    move.add_argument("--before", required=True)
    move.add_argument("--after", required=True)
    move.add_argument("--answers", type=Path, nargs="+", default=[ROOT / "data" / "answers.jsonl"])
    move.add_argument("--given-before", help="only answers given before this day, normally the new release's date")
    move.add_argument("--with", dest="also", nargs="+", default=[], metavar="PACKAGE", help="packages the library needs but does not install, such as nltk for ragas 0.2")
    move.add_argument("--json", type=Path)
    page = commands.add_parser("serve", help="run the question page and the operator desk")
    page.add_argument("--port", type=a_port, default=8017)
    page.add_argument("--host", default="127.0.0.1")
    page.add_argument("--db", type=Path, help="the ledger. If you leave it out, it is putright-NAME.db in the project folder, one for each library or service")
    page.add_argument("--library", choices=list(LIBRARIES), default="docker-hub", help="what the answers are about. Left out, it is Docker Hub, whose pages need no Docker. LlamaIndex, LangChain and Ragas are code, and every test of code needs Docker")
    page.add_argument("--trajectdb", metavar="URL", help="keep every agent run in this TrajectDB, for example http://127.0.0.1:4318")
    page.add_argument("--pages", type=Path, metavar="FOLDER", help="your own service: a folder with service.json and one folder of Markdown pages for each day they changed")
    page.add_argument("--answers", type=Path, metavar="FILE", help="past answers to go over: a CSV or JSON file with question, answer, date, and if you have them person and open, or an export of Zendesk (JSON), GitHub issues (JSON) or a Slack channel (its folder)")
    page.add_argument("--dates", choices=("day-first", "month-first"), default="", help="how to read days such as 03/02/2025 in that file")
    page.add_argument("--look-every", type=float, default=0, metavar="HOURS", help="read the live pages this often, and re-test by itself when they change. For a library: ask the package index for a newer release, and go straight to the newest. Nothing is sent without approval")
    page.add_argument("--open-desk", action="store_true", help="for a public demonstration: anyone may look at the desk, and only the key can decide")
    page.add_argument("--from", dest="begin", default="", metavar="VERSION", help="the version a new ledger begins with, such as 2025.1.21, to watch the later ones arrive. Left out, it is the newest version of a page and the first release of a library")
    page.add_argument("--no-history", action="store_true", help="start with an empty ledger")
    page.add_argument("--short", action="store_true", help="a short look at the whole loop, with the real models: three past answers about Docker Hub, and the day its page changed. Begins anew each time")
    show = commands.add_parser("demo", help="open a recorded run in your browser. Needs no key and no Docker")
    show.add_argument("--port", type=a_port, default=8017)
    show.add_argument("--host", default="127.0.0.1")
    show.add_argument("--to", type=Path, metavar="FOLDER", help="write it as plain files for a web host, and stop")
    show.add_argument("--address", default="", help="with --to: where it will be found, such as https://example.com. Previews of a link need it")
    new = commands.add_parser("new", help="set up a service of your own from the addresses of its live pages")
    new.add_argument("folder", type=Path)
    new.add_argument("--name", required=True, help="what the service is called on the desk")
    new.add_argument("url", nargs="+", help="its pages with limits, prices or rules, in Markdown or HTML")
    gone = commands.add_parser("forget", help="delete everything about one person from a ledger, because they asked for it")
    gone.add_argument("person", help="the name as it stands on the desk")
    gone.add_argument("--db", type=Path, help="the ledger. If you leave it out, it is found as in serve")
    gone.add_argument("--library", choices=list(LIBRARIES), default="docker-hub", help="as in serve")
    gone.add_argument("--pages", type=Path, metavar="FOLDER", help="your own service, as in serve")
    runs = commands.add_parser("runs", help="what the recorded agent runs in TrajectDB say together (needs TRAJECTDB_URL)")
    runs.add_argument("--load", type=Path, nargs="+", default=[], help="first add the runs from these trace files")
    args = parser.parse_args()

    if args.command == "runs":
        from . import runs as recorded

        try:
            for path in args.load:
                print(f"{path}: {recorded.load(path)} steps sent")
            for name, value in recorded.summary().items():
                print(f"  {name.replace('_', ' '):32}{value}")
        except recorded.Down as why:
            raise SystemExit(f"TrajectDB: {why}") from why

    if args.command == "new":
        from .onboard import new_service
        from .settings import model
        from .store import today
        from .watch import NoPage

        try:
            model()
        except RuntimeError as missing:
            print(f"{missing} Without it, no model can propose the words of your service.")
        try:
            about = asyncio.run(new_service(args.folder, args.name, args.url, today()))
        except NoPage as why:
            raise SystemExit(str(why)) from why
        print(*about["read"].values(), "Compare these lines with the pages. If one of them was not read well, remove the folder and give another address.", sep="\n\n")
        if about["proposed"]:
            print("A model proposed these words, and the names that are not on the pages were removed. Under \"counted\" it may have put other words for the same thing, and nobody looked for those on the pages. Read all of them once: the gate uses them to tell plans and limits apart.")
            print(json.dumps(about["words"], indent=1, ensure_ascii=False))
        else:
            print("No model proposed the words of this service, so the gate cannot tell its plans apart yet. Fill in \"words\", as in data/pages/docker-hub/service.json.")
        print('"letters" is empty, so a correction begins with the day of the old answer and has no signature. You can fill in both, for example "Hi," and "Your support team". They go out as you write them, without the name of the customer.')
        print(f"Change them in {args.folder / 'service.json'}. Then:\n  uv run putright serve --pages {args.folder} --look-every 6")

    if args.command == "demo":
        if args.to:
            from .site import export

            count = export(args.to, address=args.address)
            print(f"The recorded run is in {args.to} as {count} plain files. Any web host can serve them, and nothing runs on a server.")
            return
        free(args.host, args.port)
        from . import plain, site

        folder = plain.ready()
        address = f"http://{args.host}:{args.port}/"
        run(plain.serve(folder), args.host, args.port, f"Putright, a recorded run  {address}\n{site.in_short(folder)} No model is asked now, and what you decide stays in your browser.", show=address)

    if args.command == "serve":
        free(args.host, args.port)
        if args.trajectdb:
            os.environ["TRAJECTDB_URL"] = args.trajectdb

        from .settings import model
        from .web import create

        try:
            model()
        except RuntimeError as missing:
            print(f"{missing} Without it no question can be answered, no past answer read and nothing repaired by the agent. For a look without a key: uv run putright demo")

        if args.short:
            make_short(args)
        if args.pages:
            args.library = args.pages.resolve().name
            try:
                LIBRARIES[args.library] = from_pages(args.pages)
            except ValueError as why:
                raise SystemExit(str(why)) from why
        args.db = args.db or ROOT / f"putright-{args.library}.db"  # a ledger belongs to one library
        with alone(args.db):
            serve(args, create)

    if args.command == "forget":
        from .forget import ELSEWHERE, answers_of, forget, forget_runs
        from .tracing import TRACES
        from .web import opened

        ledger = args.db or ROOT / f"putright-{args.pages.resolve().name if args.pages else args.library}.db"
        if not ledger.exists():
            raise SystemExit(f"There is no ledger {ledger.name}.")
        with alone(ledger):
            store = opened(ledger)
            theirs = answers_of(store, args.person)
            steps, rows = forget_runs(TRACES, theirs), forget(store, args.person)
            store.db.close()
        if not rows:
            raise SystemExit(f"Nobody with this name is in {ledger.name}. The desk shows the names as your bot or your file gave them.")
        deleted = [f"{count} {TABLES[table][count != 1]}" for table, count in rows.items()] + ([f"{steps} step{'s' if steps != 1 else ''} of agent runs"] if steps else [])
        print(f"Deleted: {', '.join(deleted)}.")
        print(ELSEWHERE)

    if args.command == "replay":
        try:
            answers = [a for path in args.answers for a in load(path)]
        except FileNotFoundError as missing:
            raise SystemExit(f"There is no file {missing.filename}. Look at the name and the folder.") from missing
        except (KeyError, TypeError, ValueError) as why:
            raise SystemExit("These are no stored answers. Such a file has one JSON object on each line, as in data/answers.jsonl.") from why
        if args.given_before:
            answers = [a for a in answers if a["date"] < args.given_before]
        try:
            shift = replay(answers, lab(args.package, args.before, tuple(args.also)), lab(args.package, args.after, tuple(args.also)))
        except (LabDown, LabError, OSError) as why:
            raise SystemExit(f"This needs Docker, and the test lab could not be used: {why}") from why
        print(f"{args.package} {args.before} -> {args.after}: {len(answers)} stored answers")
        print(f"  still fine       {shift.still_fine}")
        print(f"  broken by this   {len(shift.broke)}")
        print(f"  already bad      {len(shift.already_bad)}")
        print(f"  could not check  {len(shift.could_not_check)}")
        print(f"  people affected  {len({a['person'] for a in shift.broke})}")
        for answer in shift.broke[:10]:
            print(f"  - {answer['date']} {answer['person']} {answer['url'].split('#')[0]}  gone: {', '.join(m + ':' + n for m, n in answer['gone'])}")
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(shift.__dict__, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
