"""putright replay | serve"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .lab import Lab
from .replay import load, replay

ROOT = Path(__file__).resolve().parents[2]
IMPORT_ROOTS = {"llama-index": "llama_index", "llama-index-core": "llama_index.core"}


def lab(package: str, version: str) -> Lab:
    return Lab(package, IMPORT_ROOTS.get(package, package.replace("-", "_")), version).ready()


def main() -> None:
    parser = argparse.ArgumentParser(prog="putright", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    move = commands.add_parser("replay", help="re-test stored answers when the library moves from one release to another")
    move.add_argument("--package", default="llama-index-core")
    move.add_argument("--before", required=True)
    move.add_argument("--after", required=True)
    move.add_argument("--answers", type=Path, default=ROOT / "data" / "answers.jsonl")
    move.add_argument("--json", type=Path)
    page = commands.add_parser("serve", help="run the question page and the operator desk")
    page.add_argument("--port", type=int, default=8017)
    page.add_argument("--host", default="127.0.0.1")
    page.add_argument("--db", type=Path, default=ROOT / "putright.db")
    page.add_argument("--no-history", action="store_true", help="start with an empty ledger")
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        from .web import create

        uvicorn.run(create(args.db, history=not args.no_history), host=args.host, port=args.port, log_level="warning")

    if args.command == "replay":
        answers = load(args.answers)
        shift = replay(answers, lab(args.package, args.before), lab(args.package, args.after))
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
