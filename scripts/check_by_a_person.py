"""A sheet for a person who checks our labels: 40 of the 60 answers of the first blind set, each with the lines of the page it names, and an empty column for the verdict.

    uv run python scripts/check_by_a_person.py sheet                     writes data/check-by-a-person/answers.csv
    uv run python scripts/check_by_a_person.py count MINE.csv            how often this person agrees with the AI agent that wrote the labels
    uv run python scripts/check_by_a_person.py count MINE.csv YOURS.csv  the same for two people, and how often they agree with each other

The 40 were drawn once, with a fixed seed. The sheet does not show what the AI thinks, and its order gives no hint. No key is needed.
"""
import argparse
import csv
import json
import random
import sys
from pathlib import Path

from putright.imports import _text as text_of

ROOT = Path(__file__).resolve().parents[1]
SET, SHEET = ROOT / "data" / "fact-attacks-fresh.json", ROOT / "data" / "check-by-a-person" / "answers.csv"
SEED, MANY = 40, 40
COLUMNS = ("number", "question", "answer", "lines_of_the_page", "whole_page", "verdict", "note")
WORDS = {"yes": True, "y": True, "true": True, "no": False, "n": False, "false": False, "unclear": None, "?": None}


def drawn() -> list[dict]:
    """The 40 in the order of the sheet, with the label of the AI in "fit"."""
    return random.Random(SEED).sample(sorted(json.loads(SET.read_text(encoding="utf-8")), key=lambda a: a["id"]), MANY)


def folder(answer: dict) -> str:
    """Where the page stands. The folders of Cloudflare are named 2024-03-01, and the version is called 2024.3.1."""
    here = ROOT / "data" / "pages" / answer["service"]
    return next(f.relative_to(ROOT).as_posix() for f in here.iterdir() if f.is_dir() and [int(n) for n in f.name.replace("-", ".").split(".")] == [int(n) for n in answer["version"].split(".")])


def write(file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("w", encoding="utf-8-sig", newline="") as out:  # with this mark a spreadsheet program reads the letters right
        sheet = csv.writer(out, lineterminator="\n")
        sheet.writerow(COLUMNS)
        sheet.writerows([n, a["question"], a["answer"], "\n".join(a["because"]), folder(a), "", ""] for n, a in enumerate(drawn(), 1))


def marks(file: Path) -> dict[int, bool | None]:
    """What this person wrote, by number. Rows without a verdict are left out."""
    try:
        text = text_of(file)  # a spreadsheet program may save in the older Windows letters, or as a workbook
    except ValueError as problem:
        sys.exit(str(problem))
    known, found = {n: a for n, a in enumerate(drawn(), 1)}, {}
    for row in csv.DictReader(text.splitlines(keepends=True), delimiter=max(",;\t", key=text.partition("\n")[0].count)):
        said = (row["verdict"] or "").strip().lower().rstrip(".")
        if not said:
            continue
        number = int(row["number"])
        if said not in WORDS:
            sys.exit(f'{file.name}, number {number}: "{row["verdict"]}" is not one of yes, no and unclear.')
        if number not in known or " ".join(row["answer"].split()) != " ".join(known[number]["answer"].split()):
            sys.exit(f"{file.name}, number {number}: this is not the answer with that number in {SHEET.name}. Was the sheet sorted or changed?")
        found[number] = WORDS[said]
    return found


def agreement(one: dict[int, bool | None], other: dict[int, bool | None]) -> dict:
    """Over the answers that both have marked. An "unclear" of one side agrees with nothing but an "unclear"."""
    both = sorted(one.keys() & other.keys())
    return {"marked": len(both), "the_same": sum(one[n] is other[n] for n in both), "unclear": sum(None in (one[n], other[n]) for n in both), "differ": [n for n in both if one[n] is not other[n]]}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("what", choices=("sheet", "count"))
    ask.add_argument("files", nargs="*", type=Path)
    given = ask.parse_args()
    if given.what == "sheet":
        if given.files:
            ask.error("The sheet goes to its own place. Save a copy of it for each person.")
        write(SHEET)
        print(f"{MANY} answers in {SHEET.relative_to(ROOT).as_posix()}.")
        return
    if not 1 <= len(given.files) <= 2:
        ask.error("Name the filled sheet of one person, or of two.")
    label, people = {n: a["fit"] for n, a in enumerate(drawn(), 1)}, [marks(file) for file in given.files]
    say = lambda mark: {True: "yes", False: "no", None: "unclear"}[mark]  # noqa: E731
    for file, mine in zip(given.files, people, strict=True):
        found = agreement(mine, label)
        print(f"{file.name}: {found['the_same']} of {found['marked']} as the AI had it, {found['unclear']} unclear, {MANY - found['marked']} not marked.")
        for n in found["differ"]:
            print(f"  {n:2}  this person: {say(mine[n])}, the AI: {say(label[n])}")
    if len(people) == 2:
        found = agreement(*people)
        print(f"The two people: the same on {found['the_same']} of {found['marked']}. They differ on {', '.join(map(str, found['differ'])) or 'none'}.")


if __name__ == "__main__":
    main()
