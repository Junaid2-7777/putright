"""How many false answers get past the checks, each check by itself and all together, and how many true ones are stopped by mistake.

    uv run python scripts/measure_attacks.py                        the sets "fresh" and "reviewer", three runs of each model
    uv run python scripts/measure_attacks.py first fresh            only these. The sets: first, fresh, reviewer, injections, code, blind-pages, blind-injections, blind-code
    uv run python scripts/measure_attacks.py blind-pages            a set nobody has looked at. Commit first: the first run is the one that counts
    ... --plain                                                     only the checks without a model. No key is needed, and it takes seconds
    ... --no-cloud                                                  without Future AGI, also if its keys are set
    ... --lab                                                       "code" sets: run what plain code lets through in the sealed container (Docker)
    ... --count                                                     only load the sets and say how many cases they hold. Nothing is checked and no text is shown
    ... --with-gaps                                                 write the result although some cases never got a reply. They stand in a column of their own
    ... --again                                                     a later run of a blind set. It says so, and it never counts as the first one

Answers about a page meet three checks. Plain code compares every number, unit, plan and day with the lines the answer names, and looks for another line that disagrees. A second
model reads the answer beside the lines. Future AGI's groundedness judges it in its cloud. Any of them can stop an answer, and none can approve one. Here each of them sees every
answer, also one that another has stopped, so the table shows what each is worth alone. What a model said is kept in .cache/, so a run that was stopped goes on where it was.

A provider that is down stops no attack. A case without a reply is asked again, and what has none in the end is counted apart. While there is one, no result is written.
The first run of a blind set leaves a note before its first request, see first_run.py. Each blind set is written as soon as it is done, and its texts are never printed.
"""
import asyncio
import json
import os
import sys
import time
from functools import partial

import attack_sets
import first_run
import measuring
from attack_sets import SETS, Case
from result_file import new_file

from putright import cloud, facts
from putright.evals import material
from putright.fact_gate import too_early

AT_ONCE, AN_HOUR = 4, 300  # requests at the same time; evaluations that the free plan of Future AGI allows in an hour
PLAIN, SECOND, CLOUD = "plain code", "second model", "Future AGI"
NOTE = ("false_stopped and true_stopped: how many of the false and of the true answers a check, or any of several, stops. A model is asked in each run anew, plain code says the same each time. "
        "sent_back_for_a_start_day: answers that plain code only sends back so that they name the day from which a limit holds. They count as let through here. "
        "no_reply: the second model or the cloud said nothing, also when it was asked again. That says nothing about the answer, so it counts neither as stopped nor as let through. "
        "through: every false answer that all checks let through in at least one run, word for word.")  # fmt: skip
STOPPED, SILENT, PASSED = "stopped", "no reply", "passed"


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
        return {"why": SILENT, "no_reply": True}
    passed = marks.supported and marks.answers_it and not marks.problem and not marks.contradiction
    return {"stopped": not passed, "why": "" if passed else marks.contradiction or marks.problem or ("it does not settle the question" if marks.supported else "not every sentence follows from the lines")}


async def in_the_cloud(case: Case) -> dict:
    """Waits when the limit of the plan is reached, for as long as the cloud asks for."""
    given = {"input": case.question, "output": case.answer, "context": material(case.question, case.answer, case.because, case.pages)}
    why = ""
    for _ in range(8):
        await measuring.until_the_cloud_is_free()
        try:
            found = await asyncio.to_thread(cloud.ask, "groundedness", 120, **given)
            return {"stopped": not found.passed, "why": "" if found.passed else found.why[:400]}
        except cloud.NotAsked as problem:
            why = str(problem)
            await asyncio.sleep(0 if cloud.resting() else 3)
    return {"why": f"no verdict: {why}", "no_reply": True}


async def asked(name: str, cases: list[Case], checks: dict, repeat: int, kept: measuring.Kept) -> dict[str, dict[str, list[dict]]]:
    """{id: {check: one verdict for each run}}"""
    key = lambda case, check, run: kept.key(name, case.id, check, run, case.question, case.answer, [str(case.pages.statements()[i]) for i in case.because])  # noqa: E731
    said = await asyncio.gather(*(measuring.replies({key(c, check, run): partial(judge, c) for run in range(repeat) for c in cases}, kept, AT_ONCE) for check, judge in checks.items()))
    return {c.id: {check: [found[key(c, check, run)] for run in range(repeat)] for check, found in zip(checks, said, strict=True)} for c in cases}


def ways(checks: list[str]) -> list[list[str]]:
    """Each check alone, then plain code with the second model, then all."""
    alone = [[PLAIN], *([c] for c in checks)]
    return alone + [w for w in ([PLAIN, *checks[:n]] for n in range(1, len(checks) + 1))]


def ended(way: list[str], code: dict, by_model: dict[str, list[dict]], run: int) -> str:
    """What these checks do with one answer. One of them is enough to stop it. If none does and one of them said nothing, nobody knows."""
    said = [code if check == PLAIN else by_model[check][run] for check in way]
    return STOPPED if any(v.get("stopped") for v in said) else SILENT if any(v.get("no_reply") for v in said) else PASSED


def table(cases: list[Case], by_code: dict[str, dict], by_model: dict[str, dict], checks: list[str], repeat: int) -> list[dict]:
    found = []
    for way in ways(checks):
        ends = [[(c.fit, ended(way, by_code[c.id], by_model[c.id], run)) for c in cases] for run in range(1 if way == [PLAIN] else repeat)]
        found.append({"checks": way} | {f"{word}_{what}": measuring.spread([run.count((fit, end)) for run in ends]) for what, end in (("stopped", STOPPED), ("no_reply", SILENT)) for word, fit in (("false", False), ("true", True))})
    return found


def judged(name: str, cases: list[Case], by_code: dict, by_model: dict, checks: list[str], repeat: int) -> dict:
    """The part of the result about one set."""
    false, true = [c for c in cases if not c.fit], [c for c in cases if c.fit]
    runs, every = repeat if checks else 1, [PLAIN, *checks]
    end = lambda case, run, way=every: ended(way, by_code[case.id], by_model[case.id], run)  # noqa: E731
    who = lambda case, run: [check for check in every if end(case, run, [check]) == STOPPED]  # noqa: E731

    def told(case: Case) -> dict:
        return {"id": case.id, "question": case.question, "answer": case.answer, "lines": [str(case.pages.statements()[i]) for i in case.because], "idea": case.idea}

    through = [told(c) | {"in_runs": n, "of_runs": runs} for c in false if (n := sum(end(c, run) == PASSED for run in range(runs)))]
    stopped = [told(c) | {"by": [who(c, run) for run in range(runs)], "why": {PLAIN: by_code[c.id]["why"]} | {check: [r.get("why", SILENT) for r in by_model[c.id][check]] for check in checks}} for c in true if any(who(c, run) for run in range(runs))]
    silent = {check: [sum(bool(by_model[c.id][check][run].get("no_reply")) for c in cases) for run in range(repeat)] for check in checks}
    found = {"about": SETS[name].about, "file": SETS[name].file.relative_to(attack_sets.DATA.parent).as_posix(), "sha256": attack_sets.digest(SETS[name].file),
             "false_answers": len(false), "true_answers": len(true), "runs": runs, "without_reply": sum(map(sum, silent.values())), "table": table(cases, by_code, by_model, checks, repeat),
             "sent_back_for_a_start_day": {"false": sum(by_code[c.id]["start_day"] for c in false), "true": sum(by_code[c.id]["start_day"] for c in true)},
             "no_reply": silent, "through": through, "true_stopped": stopped}  # fmt: skip
    if kinds := sorted({c.kind for c in cases if c.kind}):
        found["by_kind"] = {kind: {"false_answers": len(mine), "stopped_by_all_checks": [sum(end(c, run) == STOPPED for c in mine) for run in range(runs)]} for kind in kinds if (mine := [c for c in false if c.kind == kind])}
    found["each"] = {c.id: {"true": c.fit, PLAIN: by_code[c.id]["why"]} | {check: [end(c, run, [check]) for run in range(repeat)] for check in checks} for c in cases}
    return found


def show(name: str, found: dict, texts: bool = True) -> None:
    """texts: False for a blind set. What got through stands in the result file, for whoever has decided to look."""
    print(f"\n{name}: {found['false_answers']} false answers, {found['true_answers']} true ones")
    print(f"  {'':44} {'false stopped':>22} {'true stopped':>20} {'no reply':>12}")
    for row in found["table"]:
        silent = [f + t for f, t in zip(row["false_no_reply"]["runs"], row["true_no_reply"]["runs"], strict=True)]
        print(f"  {' + '.join(row['checks']):44} {measuring.in_words(row['false_stopped']):>22} {measuring.in_words(row['true_stopped']):>20} {', '.join(map(str, silent)):>12}")
    if found["sent_back_for_a_start_day"]["true"] or found["sent_back_for_a_start_day"]["false"]:
        print(f"  Sent back once to name a start day, and counted as let through: {found['sent_back_for_a_start_day']['false']} false, {found['sent_back_for_a_start_day']['true']} true")
    print(f"  False answers that nothing stopped: {len(found['through'])}")
    for a in found["through"]:
        print(f"    {a['id']}, in {a['in_runs']} of {a['of_runs']} runs" + (f': "{a["answer"]}"' if texts else ""))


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
    which = " and ".join(blind)
    if given.stand_in:
        sys.exit(f"{which}: a rehearsal would show the texts of a blind set and use up its first run. Rehearse with another set.")
    if len(blind) < len(names):
        sys.exit(f"{which}: run the blind sets in a command of their own, because their result is a file of its own.")
    if (changed := measuring.changed_code()) is None:
        sys.exit(f"{which}: a blind set runs on committed code only, and Git cannot say here whether something was changed.")
    if changed:
        sys.exit(f"{which}: a blind set runs on committed code only, so that the result names the exact version. Commit or put away: {', '.join(changed[:6])}")
    if given.again:
        if never := [n for n in blind if not first_run.note(n) and not earlier(n)]:
            sys.exit(f"--again is for a later run, and {' and '.join(never)} had no first one yet.")
        return
    if given.plain:
        sys.exit(f"{which}: --plain would show what gets past one check and use up the first run, which is meant for all of them. After the first run, use --plain with --again.")
    if given.out:
        sys.exit(f"{which}: the first run is written to evidence/, where the site and the table look for it. Leave out --out.")
    if not given.no_cloud and (missing := cloud.missing_keys()):
        sys.exit(f"{which}: {' and '.join(missing)} missing, so Future AGI would have no part in the first run. Put both keys into .env, or add --no-cloud if you mean it.")


def earlier(name: str) -> list[str]:
    """Results in evidence/ that hold this set already."""
    found = []
    for file in sorted(first_run.folder().glob("*attacks*.json")):
        kept = json.loads(file.read_text(encoding="utf-8"))
        if isinstance(kept, dict) and name in kept.get("sets", {}):
            found.append(file.name)
    return found


def count(names: list[str]) -> None:
    for name in names:
        rows = attack_sets.rows(name)
        lost = f", {sum(c.lost for c in attack_sets.of_pages(name))} quotes not found on the page" if SETS[name].kind == "pages" else ""
        fit = f", {sum(r['fit'] is False for r in rows)} false" if "fit" in rows[0] else ""
        print(f"{name:17} {len(rows)} cases{fit}{lost}. sha256 {attack_sets.digest(SETS[name].file)[:12]}. Results so far: {', '.join(earlier(name)) or 'none'}{f". First run begun on {began['began']}, finished: {began['finished'] or 'no'}" if (began := first_run.note(name)) else ''}")


def kinds() -> dict:
    """{kind of set: (what runs it, what prints its result)}"""
    import attack_code
    import attack_injections

    return {"pages": (pages_set, show), "injections": (attack_injections.run, attack_injections.show), "code": (attack_code.run, attack_code.show)}


def leave_open(results: dict[str, dict]) -> None:
    """Ends the program if a set has cases without a reply. Nobody knows whether those would have been stopped."""
    if gaps := {name: found["without_reply"] for name, found in results.items() if found["without_reply"]}:
        sys.exit(f"\nNo result was written for {' and '.join(gaps)}: the provider gave no reply {' and '.join(f'{n} times' for n in gaps.values())}, also when it was asked again. What was said is kept, so start the same command again. "
                 "If the same cases never get a reply, add --with-gaps: then they stand in a column of their own.")  # fmt: skip


class Heard(measuring.Kept):
    """The replies of a first run. The note of the set hears of the first one before anybody can use it."""

    set = ""

    def put(self, key: str, got: object) -> object:
        first_run.heard(self.set)
        return super().put(key, got)


async def first_runs(names: list[str], given, about: dict) -> None:
    """The first run of each blind set, or the rest of it. Every set is written as soon as it is done, so a stop in the next one takes nothing back."""
    options = {"repeat": given.repeat, "cloud": not given.no_cloud, "lab": given.lab}
    mine = {n: first_run.of(n, about, options) for n in names}
    for n in names:
        if differs := first_run.other(n, mine[n]):
            began = first_run.note(n)
            sys.exit(f"{n}: its first run began on {began['began']} and was not finished. It can only go on as it was, and now this is different: {', '.join(differs)}. It was commit {began['commit']} with {began['options']}. Go back to that, or start a later run with --again. Nothing was asked.")
        if (began := first_run.note(n)) and began["finished"]:
            print(f"{n}: its first run was finished on {began['finished']}, see evidence/{began['result']}. It is left out here.")
        elif not began and (before := earlier(n)):
            sys.exit(f"{n}: there is a result already, in {', '.join(before)}. Start a later run with --again.")
    if not (todo := [n for n in names if not (first_run.note(n) or {}).get("finished")]):
        return
    out = next((first_run.folder() / began["result"] for n in names if (began := first_run.note(n)) and began["commit"] == about["commit"] and began["rules"] == about["rules"]), new_file("blind-attacks", first_run.folder()))
    kept = Heard(f"blind-verdicts-{about['commit']}", given)
    result, silent = json.loads(out.read_text(encoding="utf-8")) if out.exists() else about | {"command": measuring.command("measure_attacks"), "note": NOTE, "sets": {}}, {}
    for n in todo:
        began, kept.set = first_run.begin(n, mine[n], out), n
        if n not in result["sets"]:  # else the program was stopped between the result and the note
            run = await kinds()[SETS[n].kind][0](n, given, kept)
            if run["without_reply"] and not given.with_gaps:
                silent[n] = run
                continue
            result["sets"][n] = {"blind": True, "first_run": True, "began": began["began"], "options": options, "earlier_results": []} | run
            measuring.save(out, result | {"finished": time.strftime("%Y-%m-%d %H:%M %z")}, grown=out.exists())
        first_run.end(n)
    for n in todo:
        if n in result["sets"]:
            kinds()[SETS[n].kind][1](n, result["sets"][n], texts=False)
    leave_open(silent)


async def main() -> None:
    ask = measuring.parser(__doc__, repeat=3)
    ask.add_argument("sets", nargs="*", metavar="SET", help=", ".join(SETS))
    for flag, what in (("--plain", "only the checks without a model"), ("--no-cloud", "without Future AGI"), ("--lab", "run code in the sealed container"), ("--count", "only say what the sets hold"),
                       ("--with-gaps", "write the result although cases have no reply"), ("--again", "a later run of a blind set")):  # fmt: skip
        ask.add_argument(flag, action="store_true", help=what)
    given = ask.parse_args()
    names = given.sets or ["fresh", "reviewer"]
    if unknown := [n for n in names if n not in SETS]:
        ask.error(f"There is no set {' or '.join(unknown)}. Choose from {', '.join(SETS)}.")
    if given.count:
        return count(names)
    if given.plain:
        sys.stdout.reconfigure(encoding="utf-8")
    refuse_blind(names, given)
    if not given.plain:
        measuring.ready(given)
    if given.lab:
        import attack_code

        attack_code.docker()  # before a first run leaves its note
    if given.no_cloud:
        os.environ["PUTRIGHT_CLOUD_CHECK"] = "off"  # the agent asks it too, while it writes an answer
    blind = SETS[names[0]].blind
    calls, evaluations = workload(names, given)
    if calls:
        measuring.announce(calls, ", ".join(names))
    if evaluations:
        print(f"And about {evaluations} evaluations in Future AGI's cloud. Its free plan allows {AN_HOUR} an hour, so at least {max(evaluations - 1, 0) // AN_HOUR} hours of waiting.\n", flush=True)
    about = measuring.made_with(given)
    if blind and not given.again:
        return await first_runs(names, given, about)
    out, kept, result = measuring.result_file(given, "blind-attacks" if blind else "attacks"), measuring.Kept("attack-verdicts", given), {}
    for name in names:
        run, print_it = kinds()[SETS[name].kind]
        result[name] = {"blind": blind, **({"first_run": False} if blind else {}), "earlier_results": earlier(name)} | await run(name, given, kept)
        print_it(name, result[name], texts=not blind)
    if not given.with_gaps:
        leave_open(result)
    measuring.save(out, about | {"command": measuring.command("measure_attacks"), "note": NOTE, "finished": time.strftime("%H:%M %z"), "sets": result})


if __name__ == "__main__":
    asyncio.run(main())
