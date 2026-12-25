"""Fetch the texts of what two real support bots told people in public, and for Railway the pages of those days. They have no licence to be copied, so they do not come with the code.

  uv run python scripts/fetch_real_bot.py railway        the answers in its forum and the copies of its pages, into .cache/real-bot/railway/
  uv run python scripts/fetch_real_bot.py dify           the answers on GitHub, into .cache/real-bot/dify/. The pages come with the code. Needs the `gh` command, signed in
  uv run python scripts/fetch_real_bot.py dify search    looks for Dify's answers again, by the rule in scripts/dify_bot.py

It reads public pages and writes to nobody. The names of the people who asked are never written down. An answer or a page that is no longer as it was read is named at the end,
because what was written down about it may no longer hold.
"""
import argparse
import sys

import dify_bot
import railway_bot
import real_bot

BOTS = {"railway": railway_bot, "dify": dify_bot}


def matched(rows: list[dict], found: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """The text for each row, the numbers of the rows whose answer is gone, and of those that were edited. The bot may have written several times in one thread, so the text itself decides."""
    out, gone, edited = [], [], []
    for row in rows:
        same = [a for a in found if a["url"] == row["url"] and a["date"] == row["date"]]
        exact = [a for a in same if real_bot.fingerprint(a["answer"]) == row["fingerprint"]]
        if not (exact or same):
            gone.append(row["number"])
            continue
        if not exact:
            edited.append(row["number"])
        out.append({"number": row["number"]} | {k: (exact or same)[0][k] for k in ("url", "date", "open", "question", "answer")})
    return out, gone, edited


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("service", choices=real_bot.SERVICES)
    ask.add_argument("step", nargs="?", choices=["search"])
    given = ask.parse_args()
    if given.step:
        if given.service != "dify":
            ask.error("Railway's answers were not found by a search of this script. data/real-bot/railway/expected.json says how.")
        return dify_bot.search()
    rows, file = real_bot.expected(given.service)["rows"], real_bot.kept(given.service) / "answers.json"
    out, gone, edited = matched(rows, BOTS[given.service].texts(rows))
    real_bot.save(file, out)
    print(f"{len(out)} of {len(rows)} answers are in {file.relative_to(real_bot.ROOT).as_posix()}." + (f" No longer there: {', '.join(gone)}." if gone else "") + (f" Edited since they were read: {', '.join(edited)}." if edited else ""))
    if given.service == "railway":
        other = railway_bot.fetch_pages()
        print(f"The pages are in {real_bot.pages('railway').relative_to(real_bot.ROOT).as_posix()}." + (f" Not as they were read: {', '.join(other)}." if other else ""))


if __name__ == "__main__":
    main()
