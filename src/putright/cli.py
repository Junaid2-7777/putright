"""putright replay | serve"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .lab import Lab
from .libraries import LIBRARIES
from .replay import load, replay

ROOT = Path(__file__).resolve().parents[2]
IMPORT_ROOTS = {"llama-index": "llama_index", "llama-index-core": "llama_index.core"}


def lab(package: str, version: str, also: tuple[str, ...] = ()) -> Lab:
    # Core releases before 0.11 use pydantic without asking for it, so people had it from another package.
    extras = ("pydantic",) if package == "llama-index-core" and version.startswith("0.10.") else ()
    # LangChain passes many old import paths on to this package, and told people to install it.
    if package == "langchain":
        extras = ("langchain-community", "langchain-classic") if version.startswith("1.") else ("langchain-community",)
    return Lab(package, IMPORT_ROOTS.get(package, package.replace("-", "_")), version, (*extras, *also)).ready()


def main() -> None:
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
    page.add_argument("--port", type=int, default=8017)
    page.add_argument("--host", default="127.0.0.1")
    page.add_argument("--db", type=Path, default=ROOT / "putright.db")
    page.add_argument("--library", choices=list(LIBRARIES), default="llama-index")
    page.add_argument("--trajectdb", metavar="URL", help="keep every agent run in this TrajectDB, for example http://127.0.0.1:4318")
    page.add_argument("--no-history", action="store_true", help="start with an empty ledger")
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

    if args.command == "serve":
        import uvicorn

        if args.trajectdb:
            os.environ["TRAJECTDB_URL"] = args.trajectdb

        from .settings import model
        from .web import create

        try:
            model()
        except RuntimeError as missing:
            print(f"{missing} Without it, questions and agent repairs fail. The rest works.")

        app = create(args.db, history=not args.no_history, library=args.library)
        print(f"Questions  http://{args.host}:{args.port}/\nDesk       http://{args.host}:{args.port}/desk?key={app.state.desk_key}\nThe desk link is for the operator only.", flush=True)
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")

    if args.command == "replay":
        answers = [a for path in args.answers for a in load(path)]
        if args.given_before:
            answers = [a for a in answers if a["date"] < args.given_before]
        shift = replay(answers, lab(args.package, args.before, tuple(args.also)), lab(args.package, args.after, tuple(args.also)))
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
