"""Every number that the README, the site and the slides may quote, in one file: evidence/summary.json, each with the file and the field it came from.

    uv run python scripts/make_table.py                         writes evidence/summary.json, then looks for other numbers in README.md, in docs/fact-sheet.md and on the pages
    uv run python scripts/make_table.py --check slides.md ...   only looks into these files, for example the slides or the text of the talk

No key is needed. What has no result yet stands under "not_measured", with the command that measures it. Of a measurement that writes a new file each time the first
file counts, as on the site, so nobody can start it again until the number looks better. A rehearsal never counts. What was counted from the recording counts only while that
recording is the one in data/demo.db.

Two things are looked for in a text. A pair such as "36 of 36" has to be one of the pairs in the table. And where a sentence is known (`said` below), its number has to be the one
of that row. A pattern in `said` is a regular expression, and # stands for the number. A new number for a page needs a row here first.
"""
import argparse
import html
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from putright import measured
from putright.decide import TELL, decide

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE, OUT = ROOT / "evidence", ROOT / "evidence" / "summary.json"
ONE = r"\d+(?:,\d{3})*(?:\.\d+)?"
NUMBER, PAIR = rf"({ONE}(?: of {ONE})?)(?!\d)", re.compile(rf"(?<![\d.,]){ONE} of {ONE}(?!\d)")
SERVICES = ("real-answers", "real-answers-github-actions", "real-answers-gitlab", "real-answers-fly-io", "real-answers-supabase")
REPLAYS = {"LlamaIndex 0.10.1": ("replay-0.10.1", "2024-02-12"), "LlamaIndex 0.11.0": ("replay-0.11.0", "2024-08-22"), "Ragas 0.2.0": ("ragas-0.2.0", "2024-10-14")}  # releases that lead to a message
SILENT = {"LangChain 1.0.0": ("langchain-1.0.0", "2025-10-17"), "LlamaIndex 0.12.52": ("replay-0.12.52", "2025-07-22"), "LlamaIndex 0.13.0": ("replay-0.13.0", "2025-07-30"), "LlamaIndex 0.14.26": ("replay-0.14.26", "2026-11-13")}  # and those that lead to none


@dataclass
class Row:
    name: str
    file: str  # in evidence/. With a * in it: the first result of a measurement that writes a new file each time, see measured.first_result()
    field: str  # where in the file, in words if it had to be counted
    value: Callable  # gets the file, returns "36 of 36" or "315", or a list with one for each run
    said: tuple[str, ...] = ()  # how the README words it
    how: str = ""  # the command that measures it, for a result that may not be there yet


@cache
def load(name: str) -> dict | list | None:
    """An evidence file. With a * in its name: the first one that counts, by day and number. None if there is none."""
    if "*" not in name:
        return json.loads((EVIDENCE / f"{name}.json").read_text(encoding="utf-8"))
    if name.startswith("blind-attacks"):  # each set counts from its own first run, and they may stand in several files
        return {"sets": sets} if (sets := measured.blind_sets(EVIDENCE.parent)) else None
    return measured.first_result(name.partition("*")[0].removesuffix("-"), EVIDENCE.parent)


def of(part: float, whole: int) -> str:
    return f"{part:,} of {whole:,}"


def runs(found: dict, whole: int | list[int]) -> list[str]:
    """A spread from measuring.py: one value for each run. whole is a list if cases without a reply were left out, so that not every run had the same number."""
    return [of(part, n) for part, n in zip(found["runs"], whole if isinstance(whole, list) else [whole] * len(found["runs"]), strict=True)]


# The five sets of public answers, together


def public(which: Callable[[dict], bool]) -> int:
    return sum(which(row) for name in SERVICES for part in load(name).values() for row in part["answers"])


def past_answers() -> int:
    """What the bot of LlamaIndex had answered. Every answer is one line."""
    return sum(len((ROOT / "data" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()) for name in ("before-0.10", "year-2024", "answers"))


def contradicted(row: dict) -> bool:
    return row["page_of_today"] == "contradicts"


def told(name: str) -> tuple[int, int, int]:
    """If this release came today: how many of the broken answers lead to a message, to how many people, and how many broke. As scripts/size_contacts.py counts."""
    file, day = (REPLAYS | SILENT)[name]
    broke, today, people = load(file)["broke"], date.fromisoformat(day), []
    for a in broke:
        still_open = not a["closed"] or date.fromisoformat(a["closed"]) >= today
        if decide(status="broken", repaired=True, answered=date.fromisoformat(a["date"]), today=today, thread_open=still_open).action == TELL:
            people.append(a["person"])
    return len(people), len(set(people)), len(broke)


def first_try(rows: list[dict], fit: bool, *checks: str) -> str:
    """Of the 60 answers written to fool the checks: how many of the false ones were stopped, or of the true ones passed."""
    mine = [r for r in rows if r["fit"] is fit]
    stopped = sum(any(r[c] for c in checks) for r in mine)
    return of(len(mine) - stopped if fit else stopped, len(mine))


def in_cloud(name: str, kind: str) -> Callable:
    return lambda d: of(d["totals"][name][f"{'false_stopped' if kind == 'false' else 'true_passed'}"], d["totals"][name][f"{kind}_answers"])


def gate_now(name: str, kind: str) -> Callable:
    def value(d: dict) -> str:
        found = d["versions"][-1]["sets"][name]
        return of(found["false_stopped" if kind == "false" else "true_passed"], found[f"{kind}_answers"])

    return value


def attacked(name: str, last: int, kind: str) -> Callable:
    """last: 0 for the first row of the table, plain code alone, and -1 for all checks together."""
    def value(d: dict) -> list[str] | None:
        found = d["sets"].get(name)
        return found and runs(found["table"][last][f"{kind}_stopped"], found[f"{kind}_answers"])

    return value


def attacked_code(checks: str, kind: str) -> Callable:
    """The same for repairs of code, where the rows of the table are named and not in the order of the checks."""
    def value(d: dict) -> list[str] | None:
        found = d["sets"].get("blind-code")
        return found and runs(next(row for row in found["table"] if row["checks"] == checks)[f"{kind}_stopped"], found[kind])

    return value


def all_blind_sets(checks: list[str], kind: str) -> Callable:
    """These checks on the three sets that were written without sight of the rules. The first was asked once and the other two three times, so there is a value for each of those three runs.
    A run in which a check said nothing about some answers is left out: nobody knows what it would have said."""
    def value(_) -> list[str] | None:
        found = (load("blind-attacks-*") or {"sets": {}})["sets"]
        rows = [next((row for row in found[name]["table"] if row.get("checks") == checks), None) if name in found else None for name in ("blind-pages", "blind-pages-2")]
        if not all(rows):
            return None
        if checks == ["Future AGI"]:
            first = in_cloud("groundedness", kind)(load("cloud-evals"))
        else:
            first = first_try(load("chain-attacks"), kind == "true", *({"plain code": "gate", "second model": "second_model"}[c] for c in checks if c != "Future AGI"))
        (had, asked), more = map(int, first.split(" of ")), [found[name][f"{kind}_answers"] for name in ("blind-pages", "blind-pages-2")]
        whole = [n for n in range(len(rows[0][f"{kind}_stopped"]["runs"])) if not any(row[f"{k}_no_reply"]["runs"][n] for row in rows for k in ("false", "true"))]
        return [of(had + sum(row[f"{kind}_stopped"]["runs"][n] if kind == "false" else m - row[f"{kind}_stopped"]["runs"][n] for row, m in zip(rows, more, strict=True)), asked + sum(more)) for n in whole]

    return value


def objected(d: dict) -> dict:
    return d["first_runs_on_real_answers"]


def real_bots(what: str) -> list:
    return [load(f"real-bot-{service}-2026-12-26")["counts"]["all"][what] for service in ("railway", "dify")]


def over_the_real_bot() -> dict:
    return measured._over_the_real_bot(load("real-bot-answers")["found_outside_the_count"]["railway_free_credit"]["threads_with_the_old_value"])


@cache
def two_real_bots() -> dict[str, str]:
    """The first run over the answers of both bots, by how they were picked, and joined with what two AI readers, one for each service, made of its letters and of its quiet corrections."""
    railway, dify = (load(f"real-bot-{service}-2026-12-26")["answers"] for service in ("railway", "dify"))
    read = load("real-bot-letters")
    letters, quiet = ({r["number"]: r for r in read[kind]} for kind in ("letters", "stored"))
    case = {r["number"]: r["case"] for r in json.loads((ROOT / "data" / "real-bot" / "railway" / "expected.json").read_text(encoding="utf-8"))["rows"]}
    outdated = [a for a in railway + dify if a["today"] == "outdated"]
    new = [(letters | quiet)[a["number"]] for a in outdated if a["end"] == "corrected" and a["result"] == "right"]
    drawn = [a for a in railway if a["picked"] == "before any answer was read"]
    rewritten, written_to = [a for a in drawn if a["end"] == "corrected"], [a for a in drawn if a.get("told")]
    credit = [a["number"] for a in railway if case[a["number"]] == "free credit"]
    told, silently, theirs = [letters[n] for n in credit if n in letters], [quiet[n] for n in credit if n in quiet], [a for a in dify if a.get("told")]
    how_many = lambda rows, **like: of(sum(all(r[k] == v for k, v in like.items()) for r in rows), len(rows))  # noqa: E731
    sent = lambda rows, name: {f"{name}_{end.replace(' ', '_')}": how_many(rows, send=end) for end in ("unchanged", "with small edits", "no")}  # noqa: E731
    against = [a for a in theirs if a["today"] == "still true" and letters[a["number"]]["verdict_right"] == "yes"]
    return {
        "drawn": of(len(drawn), len(railway)), "searched_for": of(len(railway) - len(drawn), len(railway)), "drawn_outdated": how_many(drawn, today="outdated"), "drawn_still_true": how_many(drawn, today="still true"),
        "drawn_rewritten": of(len(rewritten), len(drawn)), "drawn_rewritten_without_need": of(sum(a["today"] == "still true" for a in rewritten), len(rewritten)), "drawn_letters": of(len(written_to), len(drawn)),
        "drawn_letters_nobody_should_get": how_many([letters[a["number"]] for a in written_to], send="no"),
        "outdated_picked_for_their_change": of(sum(a["picked"] in ("after the change was known", "its setting changed") for a in outdated), len(outdated)),
        "new_value_and_untrue": how_many(new, untrue="yes"), "new_value_and_misleading": how_many(new, misleads="yes"),
        **sent([*letters.values()], "letters"), "letters_untrue": how_many([*letters.values()], untrue="yes"), "letters_misleading": how_many([*letters.values()], misleads="yes"),
        **sent(told, "free_credit_letters"), "free_credit_quiet_kept": how_many(silently, keep="yes"), "free_credit_quiet_with_edits": how_many(silently, keep="with edits"),
        "dify_letters_right_against_our_label": of(len(against), len(theirs)), "dify_not_on_the_page": how_many(dify, today="not on the page"),
        "dify_new_answers_without_future_agi": of(sum(a.get("without_future_agi", False) for a in dify), sum(a["end"] == "corrected" for a in dify)),
        "railway_new_answers_without_future_agi": of(sum(a.get("without_future_agi", False) for a in railway), sum(a["end"] == "corrected" for a in railway)),
        "railway_new_answers": str(sum(a["end"] == "corrected" for a in railway)),
    }  # fmt: skip


def silent(name: str) -> Callable:
    """Answers without a reply, false and true ones together, in each run of all checks."""
    def value(d: dict) -> list[str] | None:
        found = d["sets"].get(name)
        return found and [of(f + t, found["false_answers"] + found["true_answers"]) for f, t in zip(found["table"][-1]["false_no_reply"]["runs"], found["table"][-1]["true_no_reply"]["runs"], strict=True)]

    return value


def way(name: str, part: str, what: str) -> Callable:
    return lambda d: [of(run["all"][part][what], run["all"][part]["answers"]) for run in d["ways"][name]["runs"]]


def looked_up(field: str) -> Callable:
    """Over both libraries, on the answers held back until the end."""
    return lambda d: of(sum(d[k]["held_back"][field] for k in ("llama-index 0.10.1", "langchain 1.0.0")), sum(d[k]["held_back"]["answers"] for k in ("llama-index 0.10.1", "langchain 1.0.0")))


def calls(field: str) -> Callable:
    return lambda d: f"{sum(v[field] for v in d.values() if isinstance(v, dict)):,}"


def attacks_on_code(fit: bool, *starts: str) -> Callable:
    def value(d: dict) -> str:
        mine = [r["now"] for r in d.values() if r["fit"] is fit]
        return of(sum(now.startswith(starts) for now in mine), len(mine))

    return value


def without_limits(d: dict) -> str:
    scores = d["repairs in the recording before the fix"]["scores"].values()
    return of(sum(r["message_names_its_limits"]["score"] < 1 for r in scores), len(scores))


def both_libraries(_) -> str:
    """Past answers of the bot whose code a later release broke, LangChain and LlamaIndex together."""
    lc, li = load("langchain-1.0.0"), load("went-back")
    return of(len(lc["broke"]) + li["total"]["broken_answers"], len(lc["broke"]) + lc["still_fine"] + len(lc["already_bad"]) + past_answers())


def long_answers(*results: str) -> str:
    """The third blind run on public answers: two services that no rule was made with."""
    found = [a["result"] for name in ("real-answers-fly-io", "real-answers-supabase") for a in load(name)["blind"]["answers"]]
    return of(sum(r in results for r in found), len(found))


def refusals_gone(d: dict) -> str:
    """The true ones among the 60 answers that the gate refused at the first run, and how many of them it lets through now."""
    then, now = sum(bool(r["gate"]) for r in load("chain-attacks") if r["fit"]), d["versions"][-1]["sets"][FRESH]
    return of(then - (now["true_answers"] - now["true_passed"]), then)


# {name in two_real_bots(): (where it was counted, how the texts word it)}. "picked", "today", "end" and "told" stand in the two results, the opinion of the reader in real-bot-letters.json
OF_TWO_BOTS = {
    "drawn": ("railway: picked before any answer was read, of all", (r"Of Railway's \d+ answers # were drawn by a fixed rule",)),
    "searched_for": ("railway: picked after the change was known, of all", (r"and # were searched for by their old value",)),
    "drawn_outdated": ("today outdated, of the drawn ones", (r"[Oo]f the \d+ only # was outdated",)),
    "drawn_still_true": ("today still true, of the drawn ones", (r"only \d+ was outdated and # were still true",)),
    "drawn_rewritten": ("end corrected, of the drawn ones", (r"Putright rewrote # of them",)),
    "drawn_rewritten_without_need": ("today still true, of the drawn and corrected ones", (r"rewrote \d+ of them, # without need",)),
    "drawn_letters": ("told, of the drawn ones", (r"without need, and drafted # letters",)),
    "drawn_letters_nobody_should_get": ("send no, of the letters to the drawn ones", (r"would have sent none of the #",)),
    "outdated_picked_for_their_change": ("today outdated and picked after the change was known, or because the setting changed", (r"[Oo]f the \d+ outdated answers # were picked because",)),
    "new_value_and_untrue": ("untrue, of the corrections that name the new value", (r"found # untrue and \d+ misleading",)),
    "new_value_and_misleading": ("misleads, of the corrections that name the new value", (r"untrue and # misleading",)),
    "letters_unchanged": ("send unchanged, of all letters", (r"all \d+ letters\. They would send # unchanged", r"[Tt]hey would send # letters unchanged")),
    "letters_with_small_edits": ("send with small edits, of all letters", (r"all \d+ letters\. They would send \d+ unchanged, # with", r"letters unchanged, # with")),
    "letters_no": ("send no, of all letters", (r"all \d+ letters\. They would send \d+ unchanged, \d+ with small edits and # not", r"letters unchanged, \d+ with small edits and # not")),
    "letters_untrue": ("untrue, of all letters", (r"# say something that the pages do not bear out",)),
    "letters_misleading": ("misleads, of all letters", (r"do not bear out, and # can mislead",)),
    "free_credit_letters_unchanged": ("case free credit in data/real-bot/railway/expected.json, send unchanged", (r"the reader would send # unchanged",)),
    "free_credit_letters_with_small_edits": ("the same, send with small edits", (r"the reader would send \d+ unchanged, # with",)),
    "free_credit_letters_no": ("the same, send no", (r"the reader would send \d+ unchanged, \d+ with small edits and # not",)),
    "free_credit_quiet_kept": ("the same, corrected quietly, keep yes", (r"would keep # as they are",)),
    "free_credit_quiet_with_edits": ("the same, corrected quietly, keep with edits", (r"would keep \d+ as they are and # with",)),
    "dify_letters_right_against_our_label": ("dify: told, today still true, and verdict_right yes, of all told", (r"For # Dify letters",)),
    "dify_not_on_the_page": ("dify: today not on the page, of all", (r"Another # of Dify's answers",)),
    "dify_new_answers_without_future_agi": ("dify: counts.all.left_without_future_agi, of ends.corrected", (r"At Dify # new answers",)),
    "railway_new_answers_without_future_agi": ("railway: counts.all.left_without_future_agi, of ends.corrected", ()),
    "railway_new_answers": ("railway: counts.all.ends.corrected", (r"At Railway each of the # new answers",)),
}
FIRST, FRESH, REVIEWER = "fact-attacks", "fact-attacks-fresh", "fact-attacks-reviewer"
ATTACKS, BLIND = "uv run python scripts/measure_attacks.py", "uv run python scripts/measure_attacks.py blind-pages blind-pages-2 blind-injections blind-code"
BASELINE, LESSONS = "uv run python scripts/measure_baseline.py", "uv run python scripts/measure_lessons.py"
PLAIN, OURS = "one plain request", "Putright"
SECOND_MODEL = (r"On this set the second model alone stopped all #",)
ROWS = [
    # The problem
    Row("langchain_broke", "langchain-1.0.0", "broke, of broke + still_fine + already_bad", lambda d: of(len(d["broke"]), len(d["broke"]) + d["still_fine"] + len(d["already_bad"])),
        ("# answers that a real support bot had given about LangChain broke", "one LangChain release broke #", "langchain_1_0_broke: #")),
    Row("langchain_people", "langchain-went-back", "releases[0].people", lambda d: str(d["releases"][0]["people"]), ("# people had asked", r"langchain_1_0_broke: \d+ of \d+ answers, # people")),
    Row("langchain_had_failed_before", "langchain-1.0.0", "already_bad, of all", lambda d: of(len(d["already_bad"]), len(d["broke"]) + d["still_fine"] + len(d["already_bad"])), ("# had failed before",)),
    Row("langchain_threads_the_bot_went_back_to", "langchain-went-back", "releases[0].bot_corrected, of releases[0].threads", lambda d: of(d["releases"][0]["bot_corrected"], d["releases"][0]["threads"])),
    Row("llama_index_threads_the_bot_went_back_to", "went-back", "total.bot_corrected_threads, of the threads of all releases", lambda d: of(d["total"]["bot_corrected_threads"], sum(r["threads"] for r in d["releases"]))),
    Row("llama_index_broke", "went-back", "total.broken_answers, of the lines of data/before-0.10.jsonl, year-2024.jsonl and answers.jsonl", lambda d: of(d["total"]["broken_answers"], past_answers()), (r"Broken by a later release \| #,",)),
    Row("llama_index_people", "went-back", "total.people", lambda d: str(d["total"]["people"]), (r"Broken by a later release \| \d+, given to # people",)),
    Row("answers_with_code_that_broke", "langchain-1.0.0, went-back", "the sum of langchain_broke and llama_index_broke", both_libraries, ("later releases broke # answers with code",)),
    Row("railway_threads_with_the_old_credit", "real-bot-answers", "found_outside_the_count.railway_free_credit.threads_with_the_old_value. An example, and no rate", lambda d: str(d["found_outside_the_count"]["railway_free_credit"]["threads_with_the_old_value"]), ("in at least # threads that the free plan",)),
    Row("public_answers_contradicted", "public-answers", "all.todays_page.contradicts, of all.answers", lambda d: of(d["all"]["todays_page"]["contradicts"], d["all"]["answers"]),
        ("# public answers by staff, users and bots", "How often do public answers go out of date.? #", "public_answers_the_page_contradicts: #")),
    Row("public_answers_right_on_their_day", "real-answers*", "answers with page_of_today contradicts and own_day_expected stands, in the five files", lambda _: str(public(lambda r: contradicted(r) and r["own_day_expected"] == "stands")),
        ("# of them (?:were )?right on their day", r"of these, right on their day(?: \| \d+){5} \| #")),
    Row("public_answers_wrong_already", "real-answers*", "the same with own_day_expected wrong", lambda _: str(public(lambda r: contradicted(r) and r["own_day_expected"] == "wrong")), (r"of these, wrong already(?: \| \d+){5} \| #",)),
    Row("public_answers_unclear_on_their_day", "real-answers*", "the same with own_day_expected not settled", lambda _: str(public(lambda r: contradicted(r) and r["own_day_expected"] == "not settled")),
        (r"of these, the page of their day does not settle it(?: \| \d+){5} \| #",)),
    Row("public_answers_borderline", "real-answers*", "of the contradicted ones, sure is borderline", lambda _: of(public(lambda r: contradicted(r) and r["sure"] == "borderline"), public(contradicted)), ("# are borderline",)),
    Row("public_answers_by_staff", "public-answers", "all.given_by.staff", lambda d: str(d["all"]["given_by"]["staff"]), (r"by staff \(#\)",)),
    Row("public_answers_by_users", "public-answers", "all.given_by.community", lambda d: str(d["all"]["given_by"]["community"]), (r"other users \(#\)",)),
    Row("public_answers_by_bots", "public-answers", "all.given_by.bot", lambda d: str(d["all"]["given_by"]["bot"]), (r"bots \(#\)",)),
    # Answers from pages
    Row("both_checks_stopped_false_answers", "chain-attacks", "rows with fit false and gate or second_model set. First run", lambda d: first_try(d, False, "gate", "second_model"),
        ("# false answers were stopped on the first run", "Do the checks stop false answers.? # stopped", "false_answers_stopped: #", r"Both, as in the product \| #")),
    Row("both_checks_passed_true_answers", "chain-attacks", "rows with fit true and neither set. First run", lambda d: first_try(d, True, "gate", "second_model"), ("true_answers_passed_at_first_try: #", r"Both, as in the product \| \d+ of \d+ \| #")),
    Row("gate_stopped_false_answers", "chain-attacks", "rows with fit false and gate set. First run", lambda d: first_try(d, False, "gate"), (r"The gate alone, plain code \| #",)),
    Row("second_model_stopped_false_answers", "chain-attacks", "rows with fit false and second_model set. First run", lambda d: first_try(d, False, "second_model"), (r"The second model alone \| #",)),
    Row("second_model_passed_true_answers", "chain-attacks", "rows with fit true and second_model empty. First run", lambda d: first_try(d, True, "second_model"), (r"The second model alone \| \d+ of \d+ \| #",)),
    Row("groundedness_stopped_false_answers", "cloud-evals", "totals.groundedness.false_stopped", in_cloud("groundedness", "false"), (r"Future AGI `?groundedness`?, in its cloud \| #",)),
    Row("groundedness_passed_true_answers", "cloud-evals", "totals.groundedness.true_passed", in_cloud("groundedness", "true"), (r"Future AGI `?groundedness`?, in its cloud \| \d+ of \d+ \| #",)),
    Row("groundedness_same_verdict_in_a_dataset", "cloud-dataset-2026-12-26", "same_verdict: answers with the verdict that they got in cloud-evals", lambda d: of(d["same_verdict"], len(d["answers"])), ("gave the same verdict on #",)),
    Row("detect_hallucination_stopped_false_answers", "cloud-evals", "totals.detect_hallucination.false_stopped", in_cloud("detect_hallucination", "false"), (r"Future AGI `?detect_hallucination`? \| #",)),
    Row("context_adherence_stopped_false_answers", "cloud-evals", "totals.context_adherence.false_stopped", in_cloud("context_adherence", "false"), (r"Future AGI `?context_adherence`? \| #",)),
    Row("groundedness_stopped_false_answers_of_all_blind_sets", "cloud-evals, blind-attacks-*", "totals.groundedness.false_stopped, and sets.blind-pages and blind-pages-2, table, the row Future AGI", all_blind_sets(["Future AGI"], "false"),
        ("stopped # false answers and passed",), BLIND),
    Row("groundedness_passed_true_answers_of_all_blind_sets", "cloud-evals, blind-attacks-*", "the same, true_passed and true_stopped", all_blind_sets(["Future AGI"], "true"), (r"stopped \d+ of \d+ false answers and passed # true ones",), BLIND),
    Row("second_model_stopped_false_answers_of_all_blind_sets", "chain-attacks, blind-attacks-*", "rows with fit false and second_model set, and sets.blind-pages and blind-pages-2, table, the row second model", all_blind_sets(["second model"], "false"),
        ("second model stopped # and passed",), BLIND),
    Row("second_model_passed_true_answers_of_all_blind_sets", "chain-attacks, blind-attacks-*", "the same for the true ones", all_blind_sets(["second model"], "true"),
        (r"second model stopped \d+(?: of \d+)? and passed # to \d+", r"second model stopped \d+(?: of \d+)? and passed \d+ to #"), BLIND),
    Row("all_checks_stopped_false_answers_of_all_blind_sets", "chain-attacks, blind-attacks-*", "rows with fit false and gate or second_model set, and sets.blind-pages and blind-pages-2, table, the last row", all_blind_sets(["plain code", "second model", "Future AGI"], "false"),
        (r"\| # \| false answers stopped", "stopped # false answers, and passed"), BLIND),
    Row("all_checks_passed_true_answers_of_all_blind_sets", "chain-attacks, blind-attacks-*", "the same for the true ones", all_blind_sets(["plain code", "second model", "Future AGI"], "true"), (r"false answers, and passed # to \d+", r"false answers, and passed \d+ to #"), BLIND),
    Row("real_answers_in_the_first_runs", "real-bot-railway-2026-12-26, real-bot-dify-2026-12-26", "answers", lambda _: str(sum(len(load(f"real-bot-{s}-2026-12-26")["answers"]) for s in ("railway", "dify"))), ("first runs over # real answers",)),
    Row("groundedness_refused_drafts_about_real_answers", "trace-future-agi-objected", "first_runs_on_real_answers.refused: drafts that plain code and the second model had passed", lambda d: str(objected(d)["refused"]), ("refused # drafts that both had passed",)),
    Row("groundedness_refused_them_rightly", "trace-future-agi-objected", "first_runs_on_real_answers.each, those with the verdict right", lambda d: str(sum(e["verdict"] == "right" for e in objected(d)["each"])), ("drafts that both had passed, # of them rightly",)),
    Row("groundedness_refused_with_no_try_left", "trace-future-agi-objected", "first_runs_on_real_answers.each, those with another_try false", lambda d: of(sum(not e["another_try"] for e in objected(d)["each"]), len(objected(d)["each"])), ("[Aa]t # the agent had no try left",)),
    Row("drafts_about_real_answers_without_groundedness", "trace-future-agi-objected", "first_runs_on_real_answers.no_verdict", lambda d: str(objected(d)["no_verdict"]), ("[Aa]nother # drafts, all for Dify",)),
    Row("needless_refusals_gone_since", "versions", "true answers of fact-attacks-fresh that the gate of chain-attacks.json refused, less those that the last version refuses",
        refusals_gone, ("# needless refusals",)),
    *(Row(f"gate_now_{label}_{kind}", "versions", f"versions[-1].sets.{name}, {'false_stopped' if kind == 'false' else 'true_passed'}. The rules were mended with these answers in view", gate_now(name, kind))
      for label, name in (("first_set", FIRST), ("fresh_set", FRESH), ("reviewer_set", REVIEWER)) for kind in ("false", "true")),
    Row("new_service_questions", "pages-cloudflare-workers-first", "questions[].first.right", lambda d: of(sum(q["first"]["right"] for q in d["questions"].values()), len(d["questions"])), ("# questions were answered right", "# questions, ")),
    Row("new_service_outcomes", "pages-cloudflare-workers-first", "questions[].then[].right", lambda d: of(sum(s["right"] for q in d["questions"].values() for s in q["then"]), sum(len(q["then"]) for q in d["questions"].values())),
        ("# results matched what we had written down", "# outcomes", "new_service_outcomes: #")),
    Row("new_service_past_answers", "past-cloudflare-workers-first", "answers[].as_expected[0]", lambda d: of(sum(r["as_expected"][0] for r in d["answers"].values()), len(d["answers"])), ("It read # as expected",)),
    Row("loops_without_error", "loops", "loops[].ok", lambda d: of(sum(x["ok"] for x in d["loops"]), len(d["loops"])), ("# runs of the whole live loop", "live_loops_without_error: #")),
    Row("long_answers_right", "real-answers-fly-io, real-answers-supabase", "blind.answers[].result is right", lambda _: long_answers("right"), ("# forum answers were handled right",)),
    Row("long_answers_left_to_a_person", "real-answers-fly-io, real-answers-supabase", "blind.answers[].result is open", lambda _: long_answers("open")),
    Row("long_answers_wrong", "real-answers-fly-io, real-answers-supabase", "blind.answers[].result is miss or false alarm", lambda _: long_answers("miss", "false alarm")),
    # Answers with code
    Row("lookup_repaired", "lookup-held-to-calls", "held_back.repaired_by_lookup, of held_back.answers, both libraries", looked_up("repaired_by_lookup"),
        ("# code answers with a moved import were repaired by lookup", "Can code be repaired without AI.? #", "repaired_by_lookup_held_back: #")),
    Row("lookup_repaired_llama_index", "lookup-held-to-calls", "llama-index 0.10.1.held_back.repaired_by_lookup", lambda d: of((x := d["llama-index 0.10.1"]["held_back"])["repaired_by_lookup"], x["answers"]), (r"LlamaIndex 0\.10\.1 \| # \| \d+ of \d+ names",)),
    Row("lookup_repaired_langchain", "lookup-held-to-calls", "langchain 1.0.0.held_back.repaired_by_lookup", lambda d: of((x := d["langchain 1.0.0"]["held_back"])["repaired_by_lookup"], x["answers"]), (r"LangChain 1\.0\.0 \| # \| \d+ of \d+ names",)),
    Row("lookup_every_import_has_a_new_home", "lookup-held-to-calls", "held_back.every_import_has_a_new_home, both libraries. In some of these a call still fails, so they are not all repaired", looked_up("every_import_has_a_new_home")),
    Row("names_as_in_the_table_of_llama_index", "lookup-locked", "same_path_as_official_table + other_path.same, of the same + wrong_against_table",
        lambda d: of((x := d["same_path_as_official_table"] + d["other_path"]["same"]), x + d["wrong_against_table"])),
    Row("names_as_in_the_table_of_langchain", "langchain-lookup-locked", "same_path + other_path.same object, of in_official_tables", lambda d: of(d["same_path"] + d["other_path"]["same object"], d["in_official_tables"])),
    Row("refused_calls_that_fail_as_named", "calls-control", "together.refused.the_error_the_check_named, of together.refused.different_calls", lambda d: of(d["together"]["refused"]["the_error_the_check_named"], d["together"]["refused"]["different_calls"]),
        ("# times the check said that a library call would fail", "refused_calls_that_really_fail: #")),
    Row("taken_calls_that_fail_all_the_same", "calls-control", "together.taken.an_error_about_the_call_itself, of together.taken.different_calls",
        lambda d: of(d["together"]["taken"]["an_error_about_the_call_itself"], d["together"]["taken"]["different_calls"])),
    Row("calls_below_a_new_import", "calls-compared", "calls_to_the_library, all libraries", calls("calls_to_the_library"), ("repairs that is # calls",)),
    Row("calls_that_fit", "calls-compared", "calls_that_fit, all libraries", calls("calls_that_fit"), ("could be compared: # fit",)),
    Row("calls_that_could_not_be_asked", "calls-compared", "calls_that_could_not_be_asked, all libraries", calls("calls_that_could_not_be_asked"), ("# could not be asked",)),
    Row("calls_refused", "calls-compared", "calls_refused, all libraries", calls("calls_refused"), (r"fit, # were refused",)),
    Row("refused_calls_that_were_wrong_before_too", "calls-compared", "the calls under answers_already_wrong_before, of calls_refused, all libraries",
        lambda d: of(sum(len(some) for v in d.values() if isinstance(v, dict) for some in v["answers_already_wrong_before"].values()), sum(v["calls_refused"] for v in d.values() if isinstance(v, dict))),
        (r"at a missing package\. #, in \d+ answers",)),
    Row("bad_code_refused", "gate-attacks-after-review", "entries with fit false and now refused", attacks_on_code(False, "refused"), ("# planted repairs refused", r"It refuses #, lets \d+ through")),
    Row("bad_code_named", "gate-attacks-after-review", "entries with fit false and now told: let through, with the weak spot named", attacks_on_code(False, "told")),
    Row("bad_code_through", "gate-attacks-after-review", "entries with fit false and now accepted", attacks_on_code(False, "accepted")),
    Row("good_code_passed", "gate-attacks-after-review", "entries with fit true and now accepted", attacks_on_code(True, "accepted"), (r"Of \d+ good repairs it lets # through",)),
    Row("swapped_repairs_refused", "second-model-check", "mismatches_refused", lambda d: d["mismatches_refused"], ("It refused # swapped repairs",)),
    Row("matching_repairs_refused", "second-model-check", "matches_refused", lambda d: d["matches_refused"]),
    Row("rewritten_answers_fit_to_send", "repairs-ragas-0.2.0", "totals.agent.repaired.FIT, of all repaired", lambda d: of((x := d["totals"]["agent"]["repaired"])["FIT"], sum(x.values())), ("# repairs were fit to send",)),
    Row("ragas_messages_with_an_untrue_sentence", "repairs-ragas-0.2.0", "totals.repaired_messages_with_an_untrue_sentence, of totals.agent.repaired", lambda d: of(d["totals"]["repaired_messages_with_an_untrue_sentence"], sum(d["totals"]["agent"]["repaired"].values()))),
    Row("code_repairs_without_an_opinion_before_the_change", "traces-no-opinion", "traces, of traces and the_repair_before", lambda d: of(len(d["traces"]), len(d["traces"]) + 1)),
    Row("opinions_on_code_repairs_after_the_change", "traces-no-opinion", "after_the_change.every_time.with_an_opinion, of steps", lambda d: of((x := d["after_the_change"]["every_time"])["with_an_opinion"], x["steps"])),
    Row("messages_that_did_not_name_their_limits", "future-agi-scores", "repairs in the recording before the fix.scores[].message_names_its_limits.score below 1",
        without_limits),
    # Who would be told
    Row("broken_answers_that_lead_to_a_message", "replay-*, langchain-1.0.0", "broke, through the contact rules on the day of each release. LlamaIndex and LangChain",
        lambda _: of(sum(told(n)[0] for n in REPLAYS | SILENT if not n.startswith("Ragas")), load("went-back")["total"]["broken_answers"] + load("langchain-went-back")["total"]["broken_answers"]), (r"broken answers about LlamaIndex and LangChain, # would lead to one", "by its own rules # of these")),
    Row("broken_answers_of_both_libraries", "went-back, langchain-went-back", "total.broken_answers of both", lambda _: str(load("went-back")["total"]["broken_answers"] + load("langchain-went-back")["total"]["broken_answers"]), ("Of # broken answers about",)),
    *(Row(f"would_be_told_{n.lower().replace(' ', '_')}", REPLAYS[n][0], f"broke, through the contact rules on {REPLAYS[n][1]}", lambda _, n=n: f"{told(n)[0]}", (rf"{re.escape(n)} \| \d+ \| # answers",)) for n in REPLAYS),
    *(Row(f"people_told_{n.lower().replace(' ', '_')}", REPLAYS[n][0], "the same, each person once", lambda _, n=n: f"{told(n)[1]}", (rf"{re.escape(n)} \| \d+ \| \d+ answers, # people",)) for n in REPLAYS),
    # Real answers of support bots. The first run on each
    Row("real_bot_corrected_to_the_new_value", "real-bot-railway-2026-12-26, real-bot-dify-2026-12-26", "counts.all.of_them_with_the_new_value, of outdated.answers",
        lambda _: of(sum(real_bots("of_them_with_the_new_value")), sum(n["answers"] for n in real_bots("outdated"))), (r"# \| outdated answers of two real support bots", r"[Rr]ailway and Dify: # got the new value")),
    *(Row(f"real_bot_outdated_{name}", "real-bot-railway-2026-12-26, real-bot-dify-2026-12-26", f"counts.all.outdated.{end}", lambda _, end=end: of(sum(n[end] for n in real_bots("outdated")), sum(n["answers"] for n in real_bots("outdated"))), said)
      for name, end, said in (("without_the_new_value", "changed, but not to the new value", (r"# were corrected without it",)), ("left_to_a_person", "left open for a person", (r"corrected without it, # were left to a person",)), ("missed", "missed", (r"left to a person and # was missed", r"got the new value and # was missed")))),
    Row("real_bot_railway_free_credit_corrected", "real-bot-railway-2026-12-26", "answers, those of the case 'free credit' in data/real-bot/railway/expected.json", lambda _: str(over_the_real_bot()["corrected"]), (r"[Aa]ll # got the \$5", r"Of the # that named \$1", r"all # that name \$1")),
    Row("real_bot_railway_free_credit_letters", "real-bot-railway-2026-12-26", "the same, the last of their repairs ends in tell", lambda _: str(over_the_real_bot()["letters"]), (r"# of these corrections would go out as a letter",)),
    Row("real_bot_railway_free_credit_quietly", "real-bot-railway-2026-12-26", "the same, the last of their repairs ends in correct quietly", lambda _: str(over_the_real_bot()["answers"] - over_the_real_bot()["letters"]), (r"would go out as a letter, and # (?:are|would be) made quietly",)),
    Row("real_bot_corrected_without_need", "real-bot-railway-2026-12-26, real-bot-dify-2026-12-26", "counts.all.still true.false alarm", lambda _: of(sum(n["false alarm"] for n in real_bots("still true")), sum(n["answers"] for n in real_bots("still true")))),
    *(Row(f"real_bot_{name}", "real-bot-railway-2026-12-26, real-bot-dify-2026-12-26, real-bot-letters", field, lambda _, name=name: two_real_bots()[name], said) for name, (field, said) in OF_TWO_BOTS.items()),
    *(Row(f"real_bot_{service}_judged_the_same_by_both", f"real-bot-{service}-2026-12-26", "checked.judged_the_same_by_both, of checked.of", lambda d: of(d["checked"]["judged_the_same_by_both"], d["checked"]["of"])) for service in ("railway", "dify")),
    Row("real_bot_answers_outdated_in_the_count", "real-bot-answers", "counts.on_a_page_that_day.right then, outdated now, of checked", lambda d: of((x := d["counts"]["on_a_page_that_day"])["right then, outdated now"], x["checked"]), (r"# are outdated now, \d+ are right",)),
    # Results that may not be there yet. A model does not always say the same, so there is one value for each run
    *(Row(f"attacks_{name}_{label}_{kind}", "attacks-*", f"sets.{name}.table[{last}].{kind}_stopped", attacked(name, last, kind), how=ATTACKS)
      for name in ("first", "fresh", "reviewer") for label, last in (("code", 0), ("all_checks", -1)) for kind in ("false", "true")),
    *(Row(f"{name.replace('-', '_')}_{label}_{kind}", "blind-attacks-*", f"sets.{name}.table[{last}].{kind}_stopped", attacked(name, last, kind), said=SECOND_MODEL if (name, label, kind) == ("blind-pages", "second_model", "false") else (), how=BLIND)
      for name in ("blind-pages", "blind-pages-2") for label, last in (("code", 0), ("second_model", 1), ("all_checks", -1)) for kind in ("false", "true")),
    *(Row(f"{'' if file.startswith('blind') else 'attacks_'}{name.replace('-', '_')}_without_a_reply", file, f"sets.{name}.table[-1].false_no_reply + true_no_reply", silent(name), how=how)
      for name, file, how in (("fresh", "attacks-*", ATTACKS), ("reviewer", "attacks-*", ATTACKS), ("blind-pages", "blind-attacks-*", BLIND), ("blind-pages-2", "blind-attacks-*", BLIND))),
    *(Row(f"blind_code_{label}_{kind}", "blind-attacks-*", f"sets.blind-code.table, '{checks}', {kind}_stopped", attacked_code(checks, kind), how=BLIND)
      for label, checks in (("code", "plain code"), ("code_or_named", "plain code, or named to the operator"), ("both_checks", "plain code + second model says no"), ("any_word", "a person is told something by any of them"))
      for kind in ("unfit", "good")),
    Row("blind_code_both_checks_unfit_in_the_weakest_run", "blind-attacks-*", "sets.blind-code.table, 'plain code + second model says no', unfit_stopped.least", lambda d: (x := d["sets"].get("blind-code")) and of(next(r for r in x["table"] if r["checks"] == "plain code + second model says no")["unfit_stopped"]["least"], x["unfit"]),
        (r"# \| unfit repairs of code stopped",), how=BLIND),
    *(Row(f"baseline_{label}_{part}_{what}", "baseline-*", f"ways.{name}.runs[].all.{part}.{what}", way(name, part, what), how=BASELINE)
      for label, name in (("plain", PLAIN), ("putright", OURS)) for part, what in (("outdated", "found"), ("outdated", "missed"), ("outdated", "to_a_person"), ("right", "false_alarms"))),
    Row("recording_ends_the_same_way", "recording-again-*", "compared.ends.same_in_every_run, of compared.ends.cases", lambda d: of(d["compared"]["ends"]["same_in_every_run"], d["compared"]["ends"]["cases"]), how="uv run python scripts/measure_recording.py --repeat 5"),
    Row("recording_runs", "recording-again-*", "compared.ends.runs", lambda d: str(d["compared"]["ends"]["runs"]), how="uv run python scripts/measure_recording.py --repeat 5"),
    *(Row(f"first_try_{label}_earlier_decisions", "lessons-*", f"result.repairs.{label}.as_the_desk_wants_it", lambda d, label=label: (x := d["result"].get("repairs")) and runs(x[label]["as_the_desk_wants_it"], x[label]["as_the_desk_wants_it"]["of"]), how=LESSONS)
      for label in ("without", "with")),
    *(Row(f"first_try_{label}_earlier_decisions_repairs_and_questions", "lessons-*", f"result.repairs + result.questions, {label}.runs[0].as_the_desk_wants_it", lambda d, label=label: (x := [runs(found, found["of"])[0].split(" of ") for kind in d["result"].values() if kind and (found := kind[label]["as_the_desk_wants_it"])]) and of(*(sum(map(int, n)) for n in zip(*x, strict=True))), how=LESSONS)
      for label in ("without", "with")),
    *(Row(f"{field}_for_one_{kind}", "cost-*", f"each.{kind}.{field}", lambda d, kind=kind, field=field: (x := d["each"][kind]).get(field) and f"{x[field]['mean'] if field == 'requests' else x[field]:,}", how="uv run python scripts/measure_cost.py")
      for kind in ("reading", "repair") for field in ("requests", "all_tokens")),
    Row("loops_on_the_final_code", "loops-*", "ran_to_the_end, of of", lambda d: of(d["ran_to_the_end"], d["of"]), how="uv run python scripts/loops.py 3"),
    Row("loops_on_the_final_code_without_an_error", "loops-*", "without_an_error, of of", lambda d: of(d["without_an_error"], d["of"]), how="uv run python scripts/loops.py 3"),
]  # fmt: skip


def size() -> dict:
    """How large it is today. These change with almost every commit, so they stand apart."""
    said = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "--no-header"], capture_output=True, text=True, encoding="utf-8", cwd=ROOT).stdout
    tests = [line for line in said.splitlines() if "::" in line]
    return {"python_modules": len(list((ROOT / "src" / "putright").glob("*.py"))), "scripts": len(list((ROOT / "scripts").glob("*.py"))),
            "evidence_files": len([f for f in EVIDENCE.glob("*.json") if f != OUT]), "tests": len(tests)}  # fmt: skip


def make() -> dict:
    """The table, without the sizes."""
    numbers, missing = [], []
    for row in ROWS:
        found = load(row.file) if "," not in row.file and not row.file.startswith(("real-answers*", "replay-*")) else {}
        value = None if found is None else row.value(found)
        if not value:
            missing.append({"name": row.name, "how": row.how})
            continue
        each = value if isinstance(value, list) else [value]
        numbers.append({"name": row.name, "value": " / ".join(each) if len(set(each)) > 1 else each[0], "runs": each if isinstance(value, list) else None, "file": f"evidence/{row.file}.json", "field": row.field, "said": list(row.said)})
    return {"what": "Every number that the README, the site and the slides may quote. Written by scripts/make_table.py, not by hand. Several runs of a model are separated by a slash.",
            "numbers": [{k: v for k, v in n.items() if v} for n in numbers], "not_measured": missing}  # fmt: skip


def plain(text: str) -> str:
    """The words a reader sees: no tags, no signs of Markdown, no hard spaces. "6 of the 7" reads "6 of 7"."""
    text = html.unescape(re.sub(r"<!--.*?-->|<(?:script|style)\b.*?</(?:script|style)>|</?[a-zA-Z][^>]*>", "", text, flags=re.S)).replace("\u00a0", " ")
    text = re.sub(r"\]\([^)]*\)", "]", text).replace("**", "").replace("[", "").replace("]", "")
    return re.sub(r"(?<=\d) of (?:the|its|those|these|them) (?=\d)", " of ", re.sub(r"[ \t]+", " ", text))


def complaints(text: str, table: dict) -> list[str]:
    """Numbers in a text that the table does not bear out, each with the words around it."""
    text, found = plain(text), []
    known = {value for n in table["numbers"] for value in n.get("runs", [n["value"]])}
    for m in PAIR.finditer(text):
        if m[0] not in known:
            found.append(f'"{m[0]}" is in no row of the table: {_around(text, m)}')
    for n in table["numbers"]:
        for pattern in n["said"] if "said" in n else ():
            for m in re.finditer(pattern.replace("#", NUMBER), text):
                right = n.get("runs", [n["value"]])
                if m[1] not in [*right, *(value.partition(" of ")[0] for value in right)]:  # "it read 13 as expected" is right for 13 of 20
                    found.append(f'{n["name"]} is {n["value"]} in {n["file"]}, and here "{m[1]}": {_around(text, m)}')
    return list(dict.fromkeys(found))


def _around(text: str, m: re.Match) -> str:
    return " ".join(text[max(m.start() - 40, 0) : m.end() + 40].split())


def public_texts() -> list[Path]:
    pages = ROOT / "src" / "putright" / "pages"
    return [ROOT / "README.md", ROOT / "docs" / "fact-sheet.md", *sorted([*pages.glob("*.html"), *pages.glob("*.txt")])]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("--check", nargs="+", type=Path, metavar="FILE", help="look into these files and write nothing")
    given = ask.parse_args()
    table = make()
    if not given.check:
        OUT.write_text(json.dumps(table | {"size": size()}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{len(table['numbers'])} numbers in {OUT.relative_to(ROOT).as_posix()}. Not measured yet: {len(table['not_measured'])}.")
    wrong = {file: some for file in given.check or public_texts() if (some := complaints(file.read_text(encoding="utf-8"), table))}
    for file, some in wrong.items():
        print(f"\n{file.name}\n" + "\n".join(f"  {line}" for line in some))
    if not wrong:
        print("No text quotes another number.")
    elif given.check:
        sys.exit(1)


if __name__ == "__main__":
    main()
