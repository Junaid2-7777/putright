"""What happened in a recorded run, as the pages retell it: GET /api/story.

Everything here is read from the ledger, from the traces and from the stored pages. Only DAYS is written by hand: where a version of the pages comes from, and one sentence on what it changed."""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from .fact_gate import loose, numbers, rival, same_amounts
from .facts import cut_short, nothing_wrong
from .letters import answer_in, deciding, excerpt
from .levels import PASS
from .libraries import Library
from .pages import Pages, Statement, day_of
from .store import OVERTAKEN, PROGRAM, SCRIPT, Store
from .waterfall import _seconds as moment

SHOWN = "visitor-15"  # the customer of the home page: a free account that logs in, the figure that Docker changed three times
COMMIT = "https://github.com/docker/docs/commit/"
DAYS = {
    "2025.1.21": (f"{COMMIT}cd6b6e66f", "Docker announces 40 pulls an hour for a free account that is signed in, from 1 March."),
    "2025.2.22": (f"{COMMIT}d9eb2332f", "It is 100 an hour now, from 1 April. Paid plans become unlimited, and their monthly allowances are gone."),
    "2025.3.27": (f"{COMMIT}17c998c2d", "The hourly limits are gone. Two pages say 200 per 6 hours, and a third one says 100."),
    "2025.4.2": (f"{COMMIT}477ecdaace", "Docker changes that one figure to 200. Its own note on the change reads \"fix typo\"."),
}

# Who may speak in a run, and what each of them can do. The pages draw these words, so a new one needs a drawing there
WHAT = {
    "page": {"line gone", "says something else"},
    "agent": {"plan", "search", "read", "look up", "list", "add", "draft", "gives up"},
    "code": {"look up", "refused", "passed", "look again", "taken back", "disputed", "left out", "starts over", "calls", "goes on"},
    "second model": {"still says it", "no longer says it", "no objection", "objects", "no reply", "it matters", "it does not matter"},
    "Future AGI": {"grounded", "not grounded", "not asked", "rightly taken back", "still on the page"},
    "person": {"question", "note", "waiting", "approved", "declined", "needed"},
}
SENT_BACK = {"refused", "objects", "not grounded", "look again", "disputed"}  # each of these stopped a text that the agent had written
RATE = re.compile(r"\b(?:unlimited|\d[\d,.]*(?: [A-Za-z][\w-]*){0,4}? (?:per|an?|every) (?:\d+ )?(?:second|minute|hour|day|week|month|year)s?)\b", re.I)


def step(at: float, who: str, what: str, text: str = "", ok: bool | None = None, **more: object) -> dict:
    assert what in WHAT[who], f"{who}: {what}"
    return {"at": round(max(at, 0.0), 1), "who": who, "what": what, "text": cut_short(" ".join(text.split()), 600), "ok": ok} | more


def _json(text: object) -> dict:
    """What a step was given or gave. The recording keeps the first part of a long text only."""
    try:
        found = json.loads(str(text))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


class Run:
    """One trace, measured from its beginning."""

    def __init__(self, spans: list[dict]):
        self.spans = spans
        self.began = min((moment(s["start_time"]) for s in spans), default=0.0)
        self.seconds = round(max((moment(s["end_time"]) for s in spans), default=0.0) - self.began, 1)

    def named(self, name: str) -> list[dict]:
        return [s for s in self.spans if s["name"] == name]

    def start(self, span: dict) -> float:
        return moment(span["start_time"]) - self.began

    def end(self, span: dict) -> float:
        return moment(span["end_time"]) - self.began

    @property
    def agent(self) -> float | None:
        """When the agent began. What a model did before that was to look whether the page only has new words for the same thing."""
        return next((self.start(s) for s in self.named("page agent")), None)

    def tools(self, pages: Pages) -> list[dict]:
        """What the agent looked up, and what the gate said about its drafts. Of a repair the ledger tells more than that, see of_the_agent()."""
        out, every = [], pages.statements()
        for s in self.spans:
            given, gave, ok = str(s["attributes"].get("input.value", "")), str(s["attributes"].get("output.value", "")), s["status"]["status_code"] != "ERROR"
            if s["name"] == "search":
                out.append(step(self.start(s), "agent", "search", given, ok))
            elif s["name"] == "plan" and gave != "nothing new":
                out.append(step(self.start(s), "agent", "plan", gave, ok))
            elif s["name"] == "read" and given.isdigit() and int(given) < len(every):
                out.append(step(self.start(s), "agent", "read", every[int(given)].under or every[int(given)].page, ok))
            elif s["name"] == "fact gate":
                out.append(step(self.start(s), "code", "passed" if ok else "refused", "" if ok else gave, ok))
        return out

    def drafts(self) -> list[dict]:
        """Each answer that the agent wrote, with the numbers of the lines it named."""
        return [{"at": self.start(s), **_json(s["attributes"].get("input.value"))} for s in self.named("fact gate")]


def load(traces: Path) -> dict[str, Run]:
    """{number of a trace: its run}"""
    return load_spans([json.loads(line) for line in traces.read_text(encoding="utf-8").splitlines()]) if traces.is_file() else {}


def load_spans(spans: list[dict]) -> dict[str, Run]:
    runs: dict[str, list[dict]] = {}
    for span in sorted(spans, key=lambda s: s["start_time"]):
        runs.setdefault(span["context"]["trace_id"].removeprefix("0x"), []).append(span)
    return {name: Run(some) for name, some in runs.items()}


def of_the_agent(steps: list[dict], offset: float) -> list[dict]:
    """The steps that the program wrote down while the agent worked. Its clock began with the agent."""
    out = []
    for s in steps:
        at, about, ok = offset + (s.get("at") or 0), s["about"], bool(s["ok"])
        match s["step"]:
            case "plan" | "search" | "read" | "look up" | "list" | "add":
                out.append(step(at, "agent", s["step"], about, ok))
            case "proof":
                out.append(step(at, "code", "passed" if ok else "refused", about.removeprefix("refused: "), ok))
            case "calls":
                out.append(step(at, "code", "calls", about, ok))
            case "by rule":
                what = "taken back" if ok else "look again" if about.startswith("the page gives another figure") else "disputed"
                out.append(step(at, "code", what, about, ok))
            case "left out":
                out.append(step(at, "code", "left out", about))
            case "go on":
                out.append(step(at, "code", "goes on", about))
            case "again":
                out.append(step(at, "code", "starts over", about, False))
            case "second model":
                out.append(step(at, "second model", "no reply", about, False))
            case "cloud check" if "no part in this answer" in about or "gave no verdict" in about:
                out.append(step(at, "Future AGI", "not asked", about, None if ok else False))
    return out


def looked_up(steps: list[dict]) -> list[dict]:
    """The same for code that was put right without an agent: the program looked up by itself where each import went."""
    return [s | {"who": "code"} for s in of_the_agent(steps, 0.0)]


def _of_the_models(run: Run) -> list[dict]:
    """What only the trace holds: the drafts, and what the second model and Future AGI said about each of them."""
    out, agent = [], run.agent
    out += [step(d["at"], "agent", "draft", d["answer"]) for d in run.drafts() if d.get("answer")]
    for s in run.named("page agent"):
        said = _json(s["attributes"].get("output.value"))
        if "off_topic" in said:
            out.append(step(run.end(s), "agent", "gives up", said.get("reason", "")))
    for s in run.named("check the answer against the page"):
        if agent is None or run.start(s) < agent or not (said := _json(s["attributes"].get("output.value"))):
            continue
        remark = " ".join(x for x in (said.get("problem"), said.get("contradiction")) if x and not nothing_wrong(x))
        fine = said.get("supported") and said.get("answers_it") and not remark
        out.append(step(run.end(s), "second model", "no objection" if fine else "objects", "" if fine else remark or ("It does not settle what the person asked." if said.get("supported") else "Not every sentence of it follows from the page."), bool(fine)))
    for s in run.named("does the change matter to this person"):
        if said := _json(s["attributes"].get("output.value")):
            out.append(step(run.end(s), "second model", "it matters" if said.get("matters") else "it does not matter", said.get("why", "")))
    for name in ("groundedness", "context_adherence"):
        for s in run.named(f"eval.{name}"):
            for e in s.get("events", []):
                if e["name"] == "gen_ai.evaluation.result":
                    passed = e["attributes"].get("gen_ai.evaluation.score.label") == "pass"
                    out.append(step(run.end(s), "Future AGI", "grounded" if passed else "not grounded", str(s["attributes"].get("output.value", "")), passed, score=e["attributes"].get("gen_ai.evaluation.score.value")))
    return out


def _same_words(run: Run, proof: dict) -> list[dict]:
    """Before the agent begins, a second model looks whether the page has only put the same thing into new words."""
    agent = run.agent
    looked = [s for s in run.spans if s["name"] in ("find the lines an old answer stands on", "take out what the page settles") and (agent is None or run.start(s) < agent)]
    if not looked:
        return []
    if proof.get("still_true") and not proof.get("tokens"):
        return [step(run.end(looked[-1]), "second model", "still says it", "The page has new words for the same thing.", True)]
    return [step(run.end(looked[-1]), "second model", "no longer says it", next((said for s in reversed(looked) if (said := _json(s["attributes"].get("output.value")).get("problem"))), ""), False)]


def _scores(proof: dict, at: float, seen: Iterable[str]) -> list[dict]:
    """Future AGI's verdict on the finished text, if it did not stand among the steps already."""
    out = []
    for e in proof.get("evals") or []:
        passed = e["score"] >= PASS
        if e["name"] in ("groundedness", "context_adherence") and not {"grounded", "not grounded"} & set(seen):
            out.append(step(at, "Future AGI", "grounded" if passed else "not grounded", e["why"], passed, score=e["score"]))
        elif e["name"] == "rightly_taken_back":
            out.append(step(at, "Future AGI", "rightly taken back" if passed else "still on the page", e["why"], passed, score=e["score"]))
    return out


def _began(answer: dict, repair: dict, found: dict, pages: Pages) -> dict:
    """Why this answer had to be looked at: a line under it is gone, the page says something else, or a person said so."""
    if note := json.loads(repair["proof"]).get("note"):
        return step(0, "person", "note", note)
    line = _line(answer["was"], found.get("lines") or [], found["verdict"] == "already broken", answer["question"], pages)
    return step(0, "page", "says something else" if found["verdict"] == "already broken" else "line gone", str(Statement(**line)) if line else "", False)


def _line(was: str, lines: list[dict], never_said: bool, question: str, pages: Pages) -> dict | None:
    """The sentence that a reader looks for: the one with the limit that the old answer gave, and not the one with the day it began."""
    if never_said and lines:  # no figure of the answer leads to what the page says instead
        return min(lines, key=lambda x: len(x["text"]))
    limit = amount(was)
    if (figure := numbers(limit)) and (held := [excerpt(x, limit) for x in lines if figure <= numbers(x["text"])]):
        return min(held, key=lambda x: len(x["text"]))
    return next((excerpt(x, was) for x in deciding(was, lines, question, pages, most=1)), None)


def _in_turn(s: dict) -> tuple[float, int]:
    """By the clock. At the same tenth of a second a plan comes before what was looked up for it, a change of it before the draft, and a draft before what was said about it."""
    return s["at"], 0 if s["what"] == "plan" and not s["text"].startswith("changed ") else 1 if s["what"] in ("plan", "draft") else 2


def steps(repair: dict, answer: dict, found: dict, pages: Pages, run: Run) -> list[dict]:
    """Everything that happened to one answer, from the page that changed to the person who decides."""
    proof = json.loads(repair["proof"])
    drafts = run.drafts()
    noted = of_the_agent(json.loads(repair["steps"]), run.agent or run.seconds)
    judged = [s for s in noted if s["what"] in ("passed", "refused")]
    if len(judged) == len(drafts):  # the two clocks differ by a hundredth, and a draft comes before what the gate says about it
        for draft, verdict in zip(drafts, judged, strict=True):
            verdict["at"] = round(draft["at"], 1)
    out = [_began(answer, repair, found, pages), *_same_words(run, proof), *noted, *_of_the_models(run)]
    out += _scores(proof, run.seconds, [s["what"] for s in out])
    out = [out[0], *sorted(out[1:], key=_in_turn)]
    what = "needed" if repair["status"] not in ("repaired", "taken back") else "waiting" if repair["approval"] in ("waiting", OVERTAKEN) else repair["approval"]
    end = max(run.seconds, out[-1]["at"])
    return [*out, step(end, "person", what, repair["reason"] if what == "needed" else "", None)]


def how_it_ended(repair: dict) -> str:
    """What became of an answer that broke. The pages show these four."""
    if repair["status"] == "taken back":
        return "taken back"
    if repair["status"] != "repaired":
        return "left to a person"
    return "confirmed" if json.loads(repair["proof"]).get("still_true") else "corrected"


ENDS = ("corrected", "taken back", "confirmed", "left to a person")


def _made_on(repair: dict) -> str:
    """The version a repair was made for. One that nobody decided on is carried over to the next version if that changes nothing about it."""
    return json.loads(repair["proof"]).get("release") or repair["after_release"]


def amount(text: str) -> str:
    """"40 images per hour", as it stands in an answer."""
    return m[0] if (m := RATE.search(text)) else ""


def _texts(answer: dict, repairs: list[dict], sent: set[int], releases: dict[str, str]) -> list[dict]:
    """Every text this customer was told, and the one that waits, oldest first."""
    first = answer["original_body"] or answer["body"]
    out = [{"day": answer["answered"][:10], "version": answer["original_release"] or answer["release"], "text": first, "amount": amount(first), "state": "told"}]
    for r in repairs:
        waits = r["approval"] == "waiting" and r["status"] in ("repaired", "taken back")
        if r["id"] in sent or waits:
            text = answer_in(r["message"]) if r["status"] == "repaired" else ""
            out.append({"day": releases[_made_on(r)], "version": _made_on(r), "text": text, "amount": amount(text), "state": "waiting" if waits else "told"})
    return out


def _pair(repair: dict, run: Run, pages: Pages) -> list[dict]:
    """The two lines that disagree about what this person asked. Code finds them again from the last draft of the agent, because the reason names them in one long sentence."""
    every = pages.statements()
    for draft in reversed(run.drafts()):
        if not draft.get("answer") or not (named := [i for i in draft.get("because") or [] if 0 <= i < len(every)]):
            continue
        if others := rival(draft["answer"], [str(every[i]) for i in named], [str(s) for s in every], repair["question"], pages.names, [s.page for s in every]):
            mine = max(named, key=lambda i: len(set(re.findall(r"\w+", every[i].text)) & set(re.findall(r"\w+", every[others[0]].text))))
            return [{"page": s.page, "under": s.under, "text": s.text} for s in (every[mine], every[others[0]])]
    return []


def _says(text: str, lines: list[dict], question: str, pages: Pages) -> bool:
    """Do these pages bear the text out? All its lines may stand there in the same words. If not, plain code holds it against the lines that are left and against those that give the same amounts, just as it does with a new answer."""
    gone, every = pages.missing(lines), [str(s) for s in pages.statements()]
    if not gone:
        return True
    left = [str(Statement(x["page"], x["under"], x["text"])) for x in lines if x not in gone] + [every[i] for i in same_amounts(text, every, pages.names)]
    return bool(left) and not loose(text, left, question, pages.names)


def still_there(store: Store, pages: Pages) -> dict[str, dict]:
    """{answer: does it hold on these later pages as well}. No model is asked. Left out is an answer that a person still has to read, and one that stands on no line of a page.
    holds: the pages still bear it out, or, of one that was taken back, they still do not say it. says: the amount it gives. repair: the correction that was held against them, if there is one."""
    out = {}
    for a in store.rows("select id, question, body, status, check_data from answers order by answered, rowid"):
        last = store.one("select * from repairs where answer=? and status in ('repaired', 'taken back') and approval in ('approved', 'waiting') order by id desc", a["id"])
        if a["status"] == "unknown" or a["status"] == "broken" and not (last and last["approval"] == "waiting"):
            continue
        proof, check, back = json.loads(last["proof"]) if last else {}, json.loads(a["check_data"]), bool(last) and last["status"] == "taken back"
        text = answer_in(last["message"]) if last else a["body"]
        if lines := proof.get("was") if back else (proof.get("watched") or proof.get("lines") if last else None) or check.get("lines"):
            said = amount(text)
            out[a["id"]] = {"holds": _says(text, lines, a["question"], pages) != back, "back": back, "says": said if re.search(r"\d", said) else "", "repair": last["id"] if last else None}
    return out


def _day(store: Store, about: Library, version: str, before: str, repairs: list[dict], runs: dict[str, Run], recording: dict) -> dict:
    pages = about.lab(version)
    now, then = ({(s.under, s.text) for s in (about.lab(v).statements() if v else ())} for v in (version, before))
    verdicts = Counter({r["answer"]: r["verdict"] for r in store.rows("select answer, verdict from results where release=? order by id", version)}.values())
    here = [r for r in repairs if _made_on(r) == version]
    source, note = DAYS.get(version, ("", ""))
    broke = len(here) or verdicts["broken"] + verdicts["already broken"] + verdicts["still broken"]
    return {
        "day": day_of(version), "version": version, "source": source, "note": note,
        "lines": {"gone": len(then - now), "new": len(now - then)} if before else {"gone": 0, "new": 0},
        "answers": {"stood": verdicts["fine"], "broke": verdicts["broken"] + verdicts["already broken"] + verdicts["still broken"], "open": verdicts["unknown"]},
        "ends": {end: sum(how_it_ended(r) == end for r in here) for end in ENDS} if broke else dict.fromkeys(ENDS, 0),
        "decided": {"by_script": sum(r["decided_by"] == SCRIPT for r in here), "by_itself": sum(r["decided_by"] == PROGRAM for r in here), "waiting": sum(r["approval"] in ("waiting", OVERTAKEN) and r["status"] in ("repaired", "taken back") for r in here)},
        "disputed": [{"answer": r["answer"], "question": r["question"], "lines": lines, "reason": r["reason"]} for r in here if json.loads(r["proof"]).get("why") == "disputed" and (lines := _pair(r, runs.get(r["trace"], Run([])), pages))],
        "seconds": recording.get("rounds", {}).get(version, {}).get("seconds", 0),
    }  # fmt: skip


def _in_the_end(answer: dict, repairs: list[dict]) -> str:
    """Where an answer stands when the recording is over, whatever happened to it on the way."""
    held = [r for r in repairs if r["approval"] in ("approved", "waiting")]
    if held and held[-1]["status"] in ("repaired", "taken back"):
        changed = [end for r in held if (end := how_it_ended(r)) in ("corrected", "taken back")]  # confirmed after a correction is a corrected answer
        return changed[-1] if changed else "confirmed"
    return "left to a person" if held or answer["status"] in ("unknown", "broken") or json.loads(answer["check_data"]).get("unchecked") else "confirmed"


def _example(end: str, ended: dict[str, str], answers: dict[str, dict], repairs: list[dict], but_not: set[str]) -> dict | None:
    """One answer that ended this way, for the home page: the one that broke first among those that can be read at a glance, or else among all. Never one that the page shows anyway."""
    found = []
    for name in (a for a in answers if ended[a] == end and a not in but_not):
        held = [r for r in repairs if r["answer"] == name and r["approval"] in ("approved", "waiting")]
        last, check = held[-1] if held else {}, json.loads(answers[name]["check_data"])
        after = answer_in(last["message"]) if end == "corrected" else ""
        why = last.get("reason") or check.get("why") or (f"No line of the page settles this: {', '.join(check['unchecked'])}." if check.get("unchecked") else "")
        lines = " ".join(line["text"] for line in json.loads(last["proof"]).get("lines") or []) if last else ""
        found.append({"answer": name, "question": answers[name]["question"], "before": answers[name]["was"], "after": after, "lines": lines, "why": why if end == "left to a person" else "", "repair": held[0]["id"] if held else None})
    found.sort(key=lambda x: (len(x["before"]) > 220 or len(x["after"]) > 260, x["repair"] is None, x["repair"] or 0))
    return found[0] if found else None


def shown_run(runs: list[dict], last: str) -> str:
    """The run that the home page and /watch open with. The one of the home page's customer if a check sent the agent back to work in it, else the last day's run with the most refusals.
    Without any refusal on that day it is the customer's again, and if there is none, the first one."""
    here = [r for r in runs if r["day"] == last]
    mine = next((r for r in here if r["person"] == SHOWN), None)
    if mine and mine["refused"]:
        return mine["answer"]
    most = max(here, key=lambda r: r["refused"], default=None)
    return (most if most and most["refused"] else mine or most or {"answer": ""})["answer"]


def one_run(store: Store, about: Library, runs: dict[str, Run], repair: dict) -> dict:
    """One repair, with everything that was done for it. repair: its row in the ledger."""
    version, proof, answer = _made_on(repair), json.loads(repair["proof"]), store.one("select * from answers where id=?", repair["answer"])
    run = runs.get(proof.get("trace") or "", Run([]))
    found = store.one("select verdict, detail from results where answer=? and release=? order by id desc", answer["id"], version) or {"verdict": "", "detail": "{}"}
    last = store.one("select message from repairs where answer=? and id<? and approval='approved' and status='repaired' order by id desc", answer["id"], repair["id"])
    was = answer_in(last["message"]) if last else answer["original_body"] or answer["body"]  # what was held against the pages that day
    every = steps(repair, answer | {"was": was}, json.loads(found["detail"]) | {"verdict": found["verdict"]}, about.lab(version), run)
    people = store.one("select count(distinct a.person) as n from repairs r join answers a on a.id=r.answer where r.id=? or r.same_as=?", repair["id"], repair["id"])["n"]
    return {"answer": answer["id"], "repair": repair["id"], "day": day_of(version), "question": answer["question"], "person": answer["person"], "people": people, "trace": proof.get("trace") or "", "seconds": run.seconds or proof.get("seconds", 0),
            "refused": sum(s["what"] in SENT_BACK for s in every), "status": repair["status"], "ended": how_it_ended(repair), "action": repair["action"], "steps": every}  # fmt: skip


def one_question(store: Store, about: Library, runs: dict[str, Run], key: str) -> list[dict]:
    """How a question that a visitor asked was answered, or why it was not. All of it stands in the trace."""
    run = next((r for r in runs.values() if any(s["attributes"].get("session.id") == key for s in r.spans)), Run([]))
    asked = store.one("select question, reason, state from questions where id=?", key) or store.one("select question, '' as reason, 'answered' as state from answers where id=?", key)
    pages = about.lab(store.get("release"))
    out = [step(0, "person", "question", asked["question"]), *sorted([*run.tools(pages), *_of_the_models(run)], key=_in_turn)]
    return [*out, step(max(run.seconds, out[-1]["at"]), "person", "needed", asked["reason"])] if asked["state"] == "open" else out


def tell(store: Store, runs: dict[str, Run], about: Library, prepared: dict | None = None, code: list[dict] | None = None) -> dict:
    """The whole story. runs: see load(). about: the service and its pages. prepared: what a visitor can press in the recording, see make_demo.py. code: see scripts/make_demo_code.py."""
    recording = json.loads(store.get("recording") or "{}")
    releases = dict(list(about.releases.items())[: list(about.releases).index(store.get("release")) + 1])
    answers = {a["id"]: a | {"was": a["original_body"] or a["body"]} for a in store.rows("select * from answers order by answered, rowid")}
    repairs = store.rows("select r.*, a.question, a.person from repairs r join answers a on a.id=r.answer where r.method!='none' order by r.id")
    for r in repairs:
        r["trace"] = json.loads(r["proof"]).get("trace") or ""
    told = [one_run(store, about, runs, r) for r in repairs]
    order = list(releases)
    days = [_day(store, about, v, order[n - 1] if n else "", repairs, runs, recording) for n, v in enumerate(order)]
    if later := recording.get("later"):
        found = still_there(store, about.lab(later["version"]))
        stay, back = [x for x in found.values() if not x["back"]], [x for x in found.values() if x["back"]]
        days.append({"day": day_of(later["version"]), "version": later["version"], "check": True, "source": next(iter(about.where), ""), "note": "The live pages, read again. No model was asked: plain code held the final answers against them.",
                     "still": sum(x["holds"] for x in stay), "of": len(stay), "back": {"still": sum(x["holds"] for x in back), "of": len(back)}, "answers": found})  # fmt: skip
    mine = next((a for a in answers.values() if a["person"] == SHOWN), next(iter(answers.values())))
    sent = {d["repair"] for d in store.rows("select repair from deliveries where send=1")}
    scores: dict[str, dict] = {}
    for r in repairs:
        for e in json.loads(r["proof"]).get("evals") or []:
            one = scores.setdefault(e["name"], {"by": e.get("by", ""), "of": 0, "passed": 0})
            one["of"] += 1
            one["passed"] += e["score"] >= PASS
    ended = {i: _in_the_end(a, [r for r in repairs if r["answer"] == i]) for i, a in answers.items()}
    show = shown_run(told, day_of(order[-1]))
    return {
        "recorded": recording.get("recorded", ""), "models": recording.get("models", {}),
        "question": {"answer": mine["id"], "person": mine["person"], "question": mine["question"], "asked": mine["answered"][:10], "texts": _texts(mine, [r for r in repairs if r["answer"] == mine["id"]], sent, releases)},
        "days": days, "runs": told, "show": show,
        "ends": {end: sum(e == end for e in ended.values()) for end in ENDS}, "examples": {end: _example(end, ended, answers, repairs, {show, mine["id"]}) for end in ENDS},
        "prepared": prepared or {"notes": {}, "wrong": {}, "questions": []}, "code": code or [], "scores": scores,
    }  # fmt: skip
