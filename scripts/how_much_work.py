"""How much would there be to do for one company? An estimate from what was counted elsewhere, with everything that is assumed named.

  uv run python scripts/how_much_work.py                                20 pages and 2,000 bot answers a month
  uv run python scripts/how_much_work.py --pages 60 --answers 30000     your own numbers

It asks nobody. It reads evidence/how-often.json (changes of public pages) and the evidence/real-answers files (dated public answers).
Each result is a range from the lowest to the highest count we have, because the services differ much and no company was measured.
Written to evidence/how-much-work.json, unless other numbers than the usual ones are given. Then it is only printed.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path

from putright.decide import RECENT_DAYS

ROOT = Path(__file__).resolve().parents[1]
PAGES, ANSWERS, KEPT = 20, 2000, 365  # the company in the example: pages the bot answers from, answers a month, and days its past answers are kept
CONTACT = {"web chat": 5.84, "phone": 7.20}  # US dollars, mean of 207 US contact centres, ContactBabel 2026, figure 50. It is the cost of any contact
SETS = {"Cloudflare Workers": "real-answers", "GitHub Actions": "real-answers-github-actions", "GitLab.com": "real-answers-gitlab", "Fly.io": "real-answers-fly-io", "Supabase": "real-answers-supabase"}

# how-often.json matches old and new sentences by a program. An AI agent then read all 37 pairs, which stand first in the lines of each change: in 26 the old number is wrong now.
# Four are the output of an example, and in seven the number still holds, or two different things were matched. {commit: how many of its pairs are real}
READ = {
    "477ecdaacebb": 1, "17c998c2da9a": 6, "1f684b9b92b5": 0, "d9eb2332f958": 2,
    "04701229ade7": 1, "489e479cf1b5": 2, "8f9c77fd3fbd": 2, "a9454f339b19": 1, "e436863592c8": 0, "8de2357c1519": 3, "97b060720f6a": 2, "857af7062c07": 2,
    "099850a237af": 1, "6833339f2d15": 0, "019245012f32": 1, "556742ff85f4": 1, "bf77f14f810c": 1,
}  # fmt: skip

# Which share of a bot's answers says a price, a limit or another value that a page of the service gives? Counted in Railway's public forum on 25 December 2026, with the threads that were
# drawn for the study of real bot answers: 4,157 of 36,610 threads have a word such as price or limit in their address. Of these, 488 were drawn at random, the bot had answered in 210, and in 31 it said such a value.
FORUM = {"threads": 36_610, "with_such_a_word": 4_157, "drawn": 488, "answered_by_the_bot": 210, "said_such_a_value": 31}


def read(name: str) -> dict:
    return json.loads((ROOT / "evidence" / f"{name}.json").read_text(encoding="utf-8"))


def of_pages(service: dict, years: float) -> dict:
    """How often a page changes a number, and which share of the statements with a number gets another one in a year."""
    changed = [row for row in service["changes"] if row["statements_with_another_number"]]
    if unread := [row["commit"] for row in changed if row["commit"] not in READ]:
        raise SystemExit(f"Nobody has read the changed lines of {', '.join(unread)} yet. Read them, and say in READ how many of them are real.")
    real = [(READ[row["commit"]], row["statements_before"]) for row in changed if READ[row["commit"]]]
    return {"pages": service["pages_with_an_amount"], "versions_of_a_page": service["versions_of_a_page"], "changes_that_replaced_a_number": len(real),
            "a_year_for_one_page": round(len(real) / years / service["pages_with_an_amount"], 3), "statements_hit_by_one_change": [min(hit for hit, _ in real), max(hit for hit, _ in real)],
            "outdated_a_year": round(sum(hit / all_of_them for hit, all_of_them in real) / years, 3)}  # fmt: skip


def rate(rows: list[tuple[float, bool]]) -> float:
    """The yearly rate at which right answers went out of date that fits these best. rows: (age in years, is it outdated now). We only know that an answer went out of date
    between its day and today, not when, so its share is 1 - e^(-rate x age). The best fit is searched for in steps of 0.001."""
    likely = lambda r: sum(math.log(-math.expm1(-r * age)) if outdated else -r * age for age, outdated in rows)  # noqa: E731
    return max((step / 1000 for step in range(1, 3000)), key=likely)


def of_answers(name: str) -> list[tuple[float, bool]]:
    """Public answers that were right on their day, and about which the page of today says something. The month is known, so the 15th stands for the day."""
    study = next(iter(read(name).values()))
    asked = date.fromisoformat(study["date"])
    return [((asked - date.fromisoformat(f"{a['date']}-15")).days / 365.25, a["page_of_today"] == "contradicts")
            for a in study["answers"] if a["own_day_expected"] == "stands" and a["page_of_today"] in ("agrees", "contradicts")]  # fmt: skip


def estimate(counted: dict, pages: int, answers: int, kept: int = KEPT) -> dict:
    """[lowest, highest] for a company of this size, over one year in which nothing else changes."""
    rates = [row["outdated_a_year"] for row in (*counted["pages"].values(), *counted["public_answers"].values())]
    share = [FORUM["said_such_a_value"] / FORUM["answered_by_the_bot"] * part for part in (FORUM["with_such_a_word"] / FORUM["threads"], 1)]
    changes = sorted(row["a_year_for_one_page"] * pages for row in counted["pages"].values())
    month = [answers * part for part in share]
    in_store = lambda days: [each * 12 / 365 * days for each in month]  # noqa: E731
    hit = lambda days: [round(one * rate, 1) for one, rate in zip(in_store(days), (min(rates), max(rates)), strict=True)]  # noqa: E731
    recent = hit(RECENT_DAYS)
    return {"pages": pages, "answers_a_month": answers, "changes_of_a_number_a_year": [round(c, 1) for c in changes], "answers_a_month_that_state_such_a_value": [round(m) for m in month],
            "outdated_a_year_of_such_answers": [min(rates), max(rates)], f"past_answers_that_go_out_of_date_in_a_year_if_kept_{kept}_days": hit(kept),
            f"of_these_given_in_the_last_{RECENT_DAYS}_days": recent, "one_more_contact_from_each_of_these_in_dollars_a_year": {kind: [round(n * price) for n in recent] for kind, price in CONTACT.items()}}  # fmt: skip


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--pages", type=int, default=PAGES)
    options.add_argument("--answers", type=int, default=ANSWERS, help="the bot's answers in a month")
    options.add_argument("--kept", type=int, default=KEPT, metavar="DAYS", help="how long past answers are kept and gone over")
    given = options.parse_args()
    changes, public = read("how-often"), {name: of_answers(file) for name, file in SETS.items()}
    years = (date.fromisoformat(changes["to"]) - date.fromisoformat(changes["from"])).days / 365.25
    counted = {
        "pages": {s["name"]: of_pages(s, years) for s in changes["services"]},
        "public_answers": {name: {"right_on_their_day": len(rows), "outdated_now": sum(out for _, out in rows), "outdated_a_year": rate(rows)} for name, rows in public.items()},
    }
    result = {
        "what": "An estimate and no measurement of any company. outdated_a_year: of 1 answer or statement with a number that is right today, the yearly rate at which it goes out of date. For pages it is counted on the statements, for public answers it is fitted to their ages. Every range goes from the lowest count to the highest.",
        "assumed": [
            "The company's pages change like Docker's or Cloudflare's. These are services for developers. A shop or an insurer may change more seldom, and nobody has counted it here.",
            "Its bot states prices and limits as often as Railway's bot does. The low end takes it that only questions with such a word in their title get such an answer, and the high end that all questions are like these.",
            "All answers with a number go out of date at the same rate. The public answers were collected by search and are mostly by people, so their rate may be too high.",
            f"Somebody whose answer is at most {RECENT_DAYS} days old may still use it. This is Putright's own rule. Conversations that are still open come on top.",
            "The dollars suppose that each outdated answer of these days leads to one more contact. Nobody has measured how many do.",
        ],
        "counted": counted | {"forum": FORUM},
        "for_one_company": estimate(counted, given.pages, given.answers, given.kept),
    }
    print(json.dumps(result["for_one_company"], indent=1))
    if (given.pages, given.answers, given.kept) == (PAGES, ANSWERS, KEPT):
        (ROOT / "evidence" / "how-much-work.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
