"""What one answer costs: requests, tokens and seconds for each past answer that is read and for each repair, counted from the traces of a run.

    uv run python scripts/measure_cost.py                                  the traces of the recording, data/demo-traces.jsonl
    uv run python scripts/measure_cost.py .cache/traces.jsonl              another run, or several files
    ... --prices data/prices.json                                          the prices the operator filled in. Without any, there are tokens and no money
    ... --broken 0.3                                                       of 1,000 past answers, the share that needs a repair. Without it, the share in these traces

The share is one of answers and not of work: an answer that is repaired after each of four changes is still one answer. Of the recording it is taken from its ledger, for one change of
the pages: how many of its answers got a repair, as a mean over the versions. Of other traces it is every answer with at least one repair. The past answers of the recording were written
so that the pages break many of them, so its share is no forecast for a real desk. Give --broken for that.

No key is needed and nothing is asked. The seconds are what somebody waits: they hold the pauses for the provider's limit, so they fall with a larger plan. The tokens do not.
"""
import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from statistics import mean, median

from measuring import SLOWEST, digest, fastest, save
from result_file import new_file

ROOT = Path(__file__).resolve().parents[1]
RECORDING, TRACES = ROOT / "data" / "demo.db", ROOT / "data" / "demo-traces.jsonl"
WORK = {"read a past answer": "reading", "put right one answer": "repair", "answer one question": "question"}  # the step that all requests for one case stand under
CLOUD = "eval.groundedness"


def spans(files: Iterable[Path]) -> list[dict]:
    """Every whole line of the trace files. The last one may be half written while the server is running."""
    found = []
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
    return found


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def seconds(span: dict) -> float:
    return (_when(span["end_time"]) - _when(span["start_time"])).total_seconds()


def cases(found: list[dict], work: dict[str, str] = WORK) -> list[dict]:
    """One row for each case: what kind of work it was, how long it took, and the requests and tokens under it. Requests under no such step are in a last row of the kind "other"."""
    by_id = {s["context"]["span_id"]: s for s in found}
    rows = {i: {"kind": work[s["name"]], "of": s["attributes"].get("session.id", ""), "seconds": round(seconds(s), 1), "requests": 0, "failed": 0, "evaluations": 0, "tokens": defaultdict(Counter)} for i, s in by_id.items() if s["name"] in work}
    rest = {"kind": "other", "of": "", "seconds": 0.0, "requests": 0, "failed": 0, "evaluations": 0, "tokens": defaultdict(Counter)}
    for s in found:
        if s["name"] not in ("ChatCompletion", CLOUD):
            continue
        above = s
        while above and above["context"]["span_id"] not in rows:
            above = by_id.get(above["parent_id"])
        row = rows[above["context"]["span_id"]] if above else rest
        if s["name"] == CLOUD:
            row["evaluations"] += 1
            continue
        said = s["attributes"]
        row["requests"] += 1
        row["failed"] += "gen_ai.usage.output_tokens" not in said  # it ended without a reply, for example because the connection was lost
        tokens, cached = row["tokens"][said.get("gen_ai.request.model") or "unknown"], said.get("gen_ai.usage.input_tokens.cache_read") or 0
        tokens.update(input=(said.get("gen_ai.usage.input_tokens") or 0) - cached, cached_input=cached, output=said.get("gen_ai.usage.output_tokens") or 0)
    return [*rows.values(), *([rest] if rest["requests"] else [])]


def total(rows: list[dict]) -> dict[str, Counter]:
    """{model: tokens} over several cases."""
    found: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        for model, tokens in row["tokens"].items():
            found[model].update(tokens)
    return found


def money(tokens: dict[str, Counter], evaluations: int, prices: dict) -> float | None:
    """None if a price is missing for anything that was used. A sum with a gap in it would look like a low price."""
    judged = prices.get("per_evaluation_in_the_cloud")
    if evaluations and judged is None:
        return None
    paid = evaluations * (judged or 0)
    for model, used in tokens.items():
        asked = prices.get("per_million_tokens", {}).get(model, {})
        for kind, count in used.items():
            price = asked.get(kind)
            if price is None and kind == "cached_input":  # a provider that names no price for it bills it as input
                price = asked.get("input")
            if count and price is None:
                return None
            paid += count * (price or 0) / 1_000_000
    return paid


def one_kind(rows: list[dict], prices: dict) -> dict:
    """What one case of this kind takes: the mean, and for time and requests also the middle and the longest."""
    if not rows:
        return {"cases": 0}
    all_tokens, judged = total(rows), sum(r["evaluations"] for r in rows)
    paid = money(all_tokens, judged, prices)
    share = lambda number: round(number / len(rows), 1)  # noqa: E731
    return {
        "cases": len(rows),
        "requests": {"mean": share(sum(r["requests"] for r in rows)), "median": median(r["requests"] for r in rows), "most": max(r["requests"] for r in rows)},
        "failed_requests": sum(r["failed"] for r in rows),
        "evaluations_in_the_cloud": share(judged),
        "tokens": {model: {kind: round(count / len(rows)) for kind, count in used.items()} for model, used in sorted(all_tokens.items())},
        "all_tokens": round(sum(sum(used.values()) for used in all_tokens.values()) / len(rows)),
        "seconds": {"mean": round(mean(r["seconds"] for r in rows), 1), "median": round(median(r["seconds"] for r in rows), 1), "most": max(r["seconds"] for r in rows)},
        "price": None if paid is None else round(paid / len(rows), 6),
    }  # fmt: skip


def repaired_by_version(ledger: Path) -> dict:
    """{"answers": how many there are, "repaired": {version of the pages: how many of them got a repair}}. Read only, so that counting cannot change the recording."""
    db = sqlite3.connect(f"{ledger.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {"answers": db.execute("select count(*) from answers").fetchone()[0], "repaired": dict(db.execute("select after_release, count(distinct answer) from repairs where method != 'none' group by after_release order by after_release"))}
    finally:
        db.close()


def share_repaired(rows: list[dict]) -> float:
    """Of the answers in these traces, how many got a repair at least once."""
    read, repaired = ({r["of"] for r in rows if r["kind"] == kind} for kind in ("reading", "repair"))
    return len(repaired) / len(read | repaired) if read and repaired else 0.0


def thousand(read: dict, repaired: dict, broken: float) -> dict:
    """A thousand past answers: all are read once, and this share of them is put right."""
    if not read["cases"]:
        return {}
    each = lambda key: read[key] + broken * (repaired.get(key) or 0)  # noqa: E731
    requests = 1000 * (read["requests"]["mean"] + broken * (repaired["requests"]["mean"] if repaired["cases"] else 0))
    known = read["price"] is not None and (not repaired["cases"] or repaired["price"] is not None)
    rates = max(fastest(), SLOWEST), SLOWEST
    return {"share_that_needs_a_repair": round(broken, 3), "requests": round(requests), "tokens": round(1000 * each("all_tokens")), "price": round(1000 * each("price"), 2) if known else None,
            "hours": {f"at {rate} requests a minute": round(requests / rate / 60, 1) for rate in rates}}  # fmt: skip


def measure(found: list[dict], prices: dict, broken: float | None = None) -> dict:
    rows = cases(found)
    kinds = {kind: one_kind([r for r in rows if r["kind"] == kind], prices) for kind in [*WORK.values(), "other"]}
    if broken is None:
        broken = share_repaired(rows)
    return {"each": kinds, "of_1000_past_answers": thousand(kinds["reading"], kinds["repair"], broken)}


def made_by(found: list[dict]) -> list[dict]:
    """The versions that wrote these traces. An older recording does not carry them all."""
    seen = Counter(tuple((name, s["attributes"].get(f"putright.{name}")) for name in ("version", "commit", "rules")) for s in found)
    return [dict(which) | {"spans": count} for which, count in seen.most_common()]


def show(result: dict, currency: str) -> None:
    print(f"{'':10} {'cases':>6} {'requests':>9} {'most':>5} {'tokens':>8} {'seconds':>8} {'longest':>8} {'price':>10}")
    for kind, row in result["each"].items():
        if row["cases"]:
            price = "unknown" if row["price"] is None else f"{row['price']:.5f}"
            print(f"{kind:10} {row['cases']:6} {row['requests']['mean']:9} {row['requests']['most']:5} {row['all_tokens']:8,} {row['seconds']['median']:8} {row['seconds']['most']:8} {price:>10}")
    if big := result["of_1000_past_answers"]:
        hours = " or ".join(f"{h} hours {rate}" for rate, h in big["hours"].items())
        print(f"\n1,000 past answers, of which {big['share_that_needs_a_repair']:.0%} need a repair: {big['requests']:,} requests, {big['tokens'] / 1e6:.1f} million tokens, {hours}.")
        print(f"Price: {big['price']} {currency}." if big["price"] is not None else "Price: unknown. Fill in data/prices.json, with the page and the day the prices are from.")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("traces", nargs="*", type=Path, default=[TRACES])
    ask.add_argument("--prices", type=Path, default=ROOT / "data" / "prices.json")
    ask.add_argument("--broken", type=float)
    ask.add_argument("--out", default="")
    given = ask.parse_args()
    if missing := [str(f) for f in given.traces if not f.exists()]:
        sys.exit(f"There is no file {' or '.join(missing)}. A server writes its traces to .cache/traces.jsonl.")
    out, prices, found = new_file("cost", chosen=given.out), json.loads(given.prices.read_text(encoding="utf-8")), spans(given.traces)
    ours = [f.resolve() for f in given.traces] == [TRACES]
    changes = repaired_by_version(RECORDING) if ours else {}
    of_each = [n / changes["answers"] for n in changes.get("repaired", {}).values()]
    result = measure(found, prices, mean(of_each) if of_each and given.broken is None else given.broken)
    if not result["each"]["reading"]["cases"] and not result["each"]["repair"]["cases"] and not result["each"]["question"]["cases"]:
        sys.exit("These traces hold no answer that was read, repaired or asked for.")
    show(result, prices["currency"])
    days = sorted(s["start_time"][:10] for s in found)
    note = ("Counted from the traces of one run. seconds: from the start of a case to its end, with the waits for the provider's limit. tokens: per case and model, input without what the provider had cached. "
            "price: null while a price is missing in the price table. of_1000_past_answers: each is read once, and the share that needs a repair after one change of the pages is put right. "
            "answers_and_repairs: how many past answers the recording has, and how many of them got a repair at each version of the pages.")  # fmt: skip
    about = {"recording_file": digest(RECORDING), "answers_and_repairs": changes} if ours else {}  # make_table.py takes only the one that was counted from the present recording
    save(out, {"date": days[-1], "note": note, "traces": [f.name for f in given.traces], **about, "made_by": made_by(found), "prices": prices, **result})


if __name__ == "__main__":
    main()
