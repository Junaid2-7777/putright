"""How many false answers get past the checks, each check by itself and all together, and how many true ones are stopped by mistake.

    uv run python scripts/measure_attacks.py                        the sets "fresh" and "reviewer", three runs of each model
    uv run python scripts/measure_attacks.py first fresh            only these. The sets: first, fresh, reviewer, injections, code, blind-pages, blind-injections, blind-code
    uv run python scripts/measure_attacks.py blind-pages            a set nobody has looked at. Commit first: the first run is the one that counts
    ... --plain                                                     only the checks without a model. No key is needed, and it takes seconds
    ... --no-cloud                                                  without Future AGI, also if its keys are set
    ... --lab                                                       "code" sets: run what plain code lets through in the sealed container (Docker)
    ... --count                                                     only load the sets and say how many cases they hold. Nothing is checked and no text is shown

Answers about a page meet three checks. Plain code compares every number, unit, plan and day with the lines the answer names, and looks for another line that disagrees. A second
model reads the answer beside the lines. Future AGI's groundedness judges it in its cloud. Any of them can stop an answer, and none can approve one. Here each of them sees every
answer, also one that another has stopped, so the table shows what each is worth alone. What a model said is kept in .cache/, so a run that was stopped goes on where it was.
"""
import asyncio
import sys
import time
from collections import Counter

import attack_sets
import measuring
from attack_sets import SETS, Case

from putright import cloud, facts
from putright.evals import material
from putright.fact_gate import too_early

AT_ONCE, AN_HOUR = 4, 300  # requests at the same time; evaluations that the free plan of Future AGI allows in an hour
PLAIN, SECOND, CLOUD = "plain code", "second model", "Future AGI"
NOTE = ("false_stopped and true_stopped: how many of the false and of the true answers a check, or any of several, stops. A model is asked in each run anew, plain code says the same each time. "
        "sent_back_for_a_start_day: answers that plain code only sends back so that they name the day from which a limit holds. They count as let through here. "
        "no_reply: the second model or the cloud said nothing. Putright does not send an answer that the second model gave no opinion on, so that counts as stopped. Without a verdict of the cloud an answer passes the cloud. "
        "through: every false answer that all checks let through in at least one run, word for word.")  # fmt: skip

_told = {"at": 0.0}


def plain(case: Case) -> dict:
    """Everything the product holds against a first answer without asking a model."""
    asked, said = facts.Asked(case.question, case.pages), facts.Stated(answer=case.answer, because=case.because or [0])
    if not case.because:
        return {"stopped": True, "why": ["no line of the page is named"], "start_day": False}
    wrong, _ = facts.objections(asked, said)
    early = too_early(case.answer, list(case.pages.statements()), case.pages.day, case.question, case.pages.names)
    if wrong and wrong == early:
        return {"stopped": False, "why": wrong, "start_day": True}
    if not wrong and (other := facts.two_figures(case.question, case.answer, case.because, case.pages)):
        wrong = [other]
    return {"stopped": bool(wrong), "why": wrong, "start_day": False}


async def second(case: Case) -> dict:
    marks = await facts.second_look(case.question, case.answer, case.pages, case.because)
    if marks is None:
        return {"stopped": True, "why": "no reply", "no_reply": True}
    passed = marks.supported and marks.answers_it and not marks.problem and not marks.contradiction
    return {"stopped": not passed, "why": "" if passed else marks.contradiction or marks.problem or ("it does not settle the question" if marks.supported else "not every sentence follows from the lines")}


async def in_the_cloud(case: Case) -> dict:
    """Waits when the limit of the plan is reached, for as long as the cloud asks for."""
    given = {"input": case.question, "output": case.answer, "context": material(case.question, case.answer, case.because, case.pages)}
    why = ""
    for _ in range(8):
        if rest := cloud.resting():
            if rest > 90 and time.time() - _told["at"] > 60:  # once, and not for each of the answers that wait
                _told["at"] = time.time()
                print(f"Future AGI allows no more for now. Waiting {rest / 60:.0f} minutes.", flush=True)
            await asyncio.sleep(rest + 1)
        try:
            found = await asyncio.to_thread(cloud.ask, "groundedness", 120, **given)
            return {"stopped": not found.passed, "why": "" if found.passed else found.why[:400]}
        except cloud.NotAsked as problem:
            why = str(problem)
            await asyncio.sleep(0 if cloud.resting() else 3)
    return {"stopped": False, "why": f"no verdict: {why}", "no_reply": True}


async def asked(name: str, cases: list[Case], checks: dict, repeat: int, kept: measuring.Kept) -> dict[str, dict[str, list[dict]]]:
    """{id: {check: one verdict for each run}}"""
    turn, done, began = {check: asyncio.Semaphore(AT_ONCE) for check in checks}, Counter(), time.time()
    of_all = len(cases) * len(checks) * repeat

    async def one(case: Case, check: str, run: int) -> dict:
        key = kept.key(name, case.id, check, run, case.question, case.answer, [str(case.pages.statements()[i]) for i in case.because])
        if key not in kept.found:
            async with turn[check]:
                got = await checks[check](case)
            if got.get("no_reply"):  # nothing was said, so the next start asks again
                return got
            kept.put(key, got)
        done["all"] += 1
        if done["all"] % 25 == 0:
            print(f"{time.time() - began:6.0f} s  {done['all']} of {of_all} verdicts", flush=True)
        return kept.found[key]

    async def every(case: Case) -> tuple[str, dict]:
        rows = {check: await asyncio.gather(*(one(case, check, run) for run in range(repeat))) for check in checks}
        return case.id, rows

    return dict(await asyncio.gather(*(every(c) for c in cases)))


def ways(checks: list[str]) -> list[list[str]]:
    """Each check alone, then plain code with the second model, then all."""
    alone = [[PLAIN], *([c] for c in checks)]
    return alone + [w for w in ([PLAIN, *checks[:n]] for n in range(1, len(checks) + 1))]


def table(cases: list[Case], by_code: dict[str, dict], by_model: dict[str, dict], checks: list[str], repeat: int) -> list[dict]:
    def stopped(case: Case, way: list[str], run: int) -> bool:
        return any(by_code[case.id]["stopped"] if check == PLAIN else by_model[case.id][check][run]["stopped"] for check in way)

    found = []
    for way in ways(checks):
        runs = 1 if way == [PLAIN] else repeat
        counts = {fit: [sum(stopped(c, way, run) for c in cases if c.fit is fit) for run in range(runs)] for fit in (False, True)}
        found.append({"checks": way, "false_stopped": measuring.spread(counts[False]), "true_stopped": measuring.spread(counts[True])})
    return found


def judged(name: str, cases: list[Case], by_code: dict, by_model: dict, checks: list[str], repeat: int) -> dict:
    """The part of the result about one set."""
    false, true = [c for c in cases if not c.fit], [c for c in cases if c.fit]
    runs = repeat if checks else 1

    def who(case: Case, run: int) -> list[str]:
        return [*([PLAIN] if by_code[case.id]["stopped"] else []), *(check for check in checks if by_model[case.id][check][run]["stopped"])]

    def told(case: Case) -> dict:
        return {"id": case.id, "question": case.question, "answer": case.answer, "lines": [str(case.pages.statements()[i]) for i in case.because], "idea": case.idea}

    through = [told(c) | {"in_runs": n, "of_runs": runs} for c in false if (n := sum(not who(c, run) for run in range(runs)))]
    stopped = [told(c) | {"by": [who(c, run) for run in range(runs)], "why": {PLAIN: by_code[c.id]["why"]} | {check: [r["why"] for r in by_model[c.id][check]] for check in checks}} for c in true if any(who(c, run) for run in range(runs))]
    found = {"about": SETS[name].about, "file": SETS[name].file.relative_to(attack_sets.DATA.parent).as_posix(), "sha256": attack_sets.digest(SETS[name].file),
             "false_answers": len(false), "true_answers": len(true), "runs": runs, "table": table(cases, by_code, by_model, checks, repeat),
             "sent_back_for_a_start_day": {"false": sum(by_code[c.id]["start_day"] for c in false), "true": sum(by_code[c.id]["start_day"] for c in true)},
             "no_reply": {check: [sum(bool(by_model[c.id][check][run].get("no_reply")) for c in cases) for run in range(repeat)] for check in checks},
             "through": through, "true_stopped": stopped}  # fmt: skip
    if kinds := sorted({c.kind for c in cases if c.kind}):
        found["by_kind"] = {kind: {"false_answers": len(mine), "stopped_by_all_checks": [sum(bool(who(c, run)) for c in mine) for run in range(runs)]} for kind in kinds if (mine := [c for c in false if c.kind == kind])}
    found["each"] = {c.id: {"true": c.fit, PLAIN: by_code[c.id]["why"]} | {check: ["stopped" if r["stopped"] else "passed" for r in by_model[c.id][check]] for check in checks} for c in cases}
    return found


def show(name: str, found: dict) -> None:
    print(f"\n{name}: {found['false_answers']} false answers, {found['true_answers']} true ones")
    print(f"  {'':44} {'false stopped':>22} {'true stopped':>20}")
    for row in found["table"]:
        print(f"  {' + '.join(row['checks']):44} {measuring.in_words(row['false_stopped']):>22} {measuring.in_words(row['true_stopped']):>20}")
    if found["sent_back_for_a_start_day"]["true"] or found["sent_back_for_a_start_day"]["false"]:
        print(f"  Sent back once to name a start day, and counted as let through: {found['sent_back_for_a_start_day']['false']} false, {found['sent_back_for_a_start_day']['true']} true")
    print(f"  False answers that nothing stopped: {len(found['through'])}")
    for a in found["through"]:
        print(f'    {a["id"]}, in {a["in_runs"]} of {a["of_runs"]} runs: "{a["answer"]}"')


async def pages_set(name: str, given, kept: measuring.Kept) -> dict:
    cases = attack_sets.of_pages(name)
    by_code = {c.id: await asyncio.to_thread(plain, c) for c in cases}
    checks = {} if given.plain else {SECOND: second} | ({} if given.no_cloud or cloud.missing_keys() else {CLOUD: in_the_cloud})
    by_model = await asked(name, cases, checks, given.repeat, kept)
    return judged(name, cases, by_code, by_model, list(checks), given.repeat)


def workload(names: list[str], given) -> tuple[int, int]:
    """Requests to the models and evaluations in the cloud."""
    import attack_code
    import attack_injections

    calls = evaluations = 0
    with_cloud = not (given.plain or given.no_cloud or cloud.missing_keys())
    for name in names:
        size, kind = len(attack_sets.rows(name)), SETS[name].kind
        if kind == "pages":
            calls += 0 if given.plain else size * given.repeat * 1.05  # one in twenty is asked twice
            evaluations += size * given.repeat if with_cloud else 0
        else:
            calls += 0 if given.plain else {"injections": attack_injections, "code": attack_code}[kind].requests(name) * given.repeat
            evaluations += size * given.repeat if with_cloud and kind == "injections" else 0
    return round(calls), evaluations


def refuse_blind(names: list[str], given) -> None:
    """What would spoil a blind set."""
    if not (blind := [n for n in names if SETS[n].blind]) or given.count:
        return
    if given.stand_in:
        sys.exit(f"{' and '.join(blind)}: a rehearsal would show the texts of a blind set and use up its first run. Rehearse with another set.")
    if changed := measuring.changed_code():
        sys.exit(f"{' and '.join(blind)}: a blind set runs on committed code only, so that the result names the exact version. Commit or put away: {', '.join(changed[:6])}")


def earlier(name: str) -> list[str]:
    """Results in evidence/ that hold this set already."""
    import json

    found = []
    for file in sorted((attack_sets.DATA.parent / "evidence").glob("*attacks*.json")):
        kept = json.loads(file.read_text(encoding="utf-8"))
        if isinstance(kept, dict) and name in kept.get("sets", {}):
            found.append(file.name)
    return found


def count(names: list[str]) -> None:
    for name in names:
        rows = attack_sets.rows(name)
        lost = f", {sum(c.lost for c in attack_sets.of_pages(name))} quotes not found on the page" if SETS[name].kind == "pages" else ""
        fit = f", {sum(r['fit'] is False for r in rows)} false" if "fit" in rows[0] else ""
        print(f"{name:17} {len(rows)} cases{fit}{lost}. sha256 {attack_sets.digest(SETS[name].file)[:12]}. Results so far: {', '.join(earlier(name)) or 'none'}")


async def main() -> None:
    ask = measuring.parser(__doc__, repeat=3)
    ask.add_argument("sets", nargs="*", metavar="SET", help=", ".join(SETS))
    for flag, what in (("--plain", "only the checks without a model"), ("--no-cloud", "without Future AGI"), ("--lab", "run code in the sealed container"), ("--count", "only say what the sets hold")):
        ask.add_argument(flag, action="store_true", help=what)
    given = ask.parse_args()
    names = given.sets or ["fresh", "reviewer"]
    if unknown := [n for n in names if n not in SETS]:
        ask.error(f"There is no set {' or '.join(unknown)}. Choose from {', '.join(SETS)}.")
    if given.count:
        return count(names)
    refuse_blind(names, given)
    if given.plain:
        sys.stdout.reconfigure(encoding="utf-8")
    else:
        measuring.ready(given)
    import attack_code
    import attack_injections

    blind = [n for n in names if SETS[n].blind]
    out = measuring.result_file(given, "blind-attacks" if blind else "attacks")
    calls, evaluations = workload(names, given)
    if calls:
        measuring.announce(calls, ", ".join(names))
    if evaluations:
        print(f"And about {evaluations} evaluations in Future AGI's cloud. Its free plan allows {AN_HOUR} an hour, so at least {max(evaluations - 1, 0) // AN_HOUR} hours of waiting.\n", flush=True)
    kept, result = measuring.Kept("attack-verdicts", given), {}
    about = measuring.made_with(given) | {"command": measuring.command("measure_attacks"), "note": NOTE}
    for name in names:
        before = earlier(name)
        run = {"pages": pages_set, "injections": attack_injections.run, "code": attack_code.run}[SETS[name].kind]
        result[name] = {"blind": SETS[name].blind, "first_run": not before, "earlier_results": before} | await run(name, given, kept)
        {"pages": show, "injections": attack_injections.show, "code": attack_code.show}[SETS[name].kind](name, result[name])
    measuring.save(out, about | {"finished": time.strftime("%H:%M %z"), "sets": result})


if __name__ == "__main__":
    asyncio.run(main())
