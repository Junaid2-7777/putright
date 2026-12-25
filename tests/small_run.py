"""A small recording for the tests: scripts/make_demo.py with nine of its 24 answers, and with a stand-in for the models and for Future AGI. The program, its gate and the pages are the real ones.

  python tests/small_run.py FOLDER > log.txt     writes demo.db, demo-traces.jsonl and demo-prepared.json into it. Two tests also read what it prints, as log.txt in the same folder

It runs in a process of its own, because tracing can be turned on only once in each. The provider breaks down on the third day, and the script is started again, as it would be after a real failure.
Then it breaks down once more while a visitor's question is recorded, and that one is asked again on a new copy.
"""
import contextlib
import csv
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MADE = ("demo.db", "demo-traces.jsonl", "demo-prepared.json", "log.txt")

PULLS, LAPTOP, BUSINESS, PRIVATE, CODE = "What is my pull limit?", "How often can I pull?", "What is the pull allowance?", "more than one private repository", "Which response code means"
RESET, PRICE, BACK, PUBLIC = "does the hourly limit reset?", "How much is Docker Pro?", "What does my CI get back", "extra for public repositories"
ASKED = (PULLS, LAPTOP, BUSINESS, PRIVATE, CODE, RESET, PRICE, BACK, PUBLIC)

# Which lines bear an old answer out, and which speak against it. Of the others no line says anything
FOR = {LAPTOP: r"Personal \(authenticated\).*per hour: 40\b|take effect on March 1", BUSINESS: r"Business \(auth.*per month: 1M|take effect on March 1", BACK: r"returns a 429 response code", PUBLIC: r"Plan: Personal\. (Number of p|P)ublic repositories: Unlimited"}
AGAINST = {PULLS: r"Personal \(auth.*(per hour: \d+|hours: 200)", PRIVATE: r"Plan: Pro\..*rivate repositories: Unlimited", CODE: r"returns a 429 response code"}

# What the agent hands in, for a question and a version: the answer, the lines it names, and whether the old answer still holds. Where there are two, the gate has to refuse the first one
FREE = r"^User type: Personal \(authenticated\)\. .*Pull rate limit per (6 hours|hour): \d+"
OVER = r"returns a 429 response code"
FROM = "From which day does it hold?"  # the second point of each plan, which stays open
A_CODE = ("Docker Hub returns a 429 response code when you issue a pull and you are over the limit.", OVER)
HANDS_IN = {
    (PULLS, "2025.1.21"): [("On Docker Personal you get 400 pulls per hour once you are signed in.", FREE), ("From March 1, 2025, on Docker Personal the pull rate limit is 40 per hour when you are authenticated.", rf"{FREE}|take effect on March 1")],
    (PRIVATE, "2025.1.21"): [("Docker Pro includes unlimited private repositories.", r"^Plan: Pro\.")],
    (LAPTOP, "2025.2.22"): [("From April 1, 2025, you can pull 100 images per hour when you are signed in with a free Docker Personal account.", rf"{FREE}|pull limits: Authenticated")],
    (PULLS, "2025.2.22"): [("From April 1, 2025, you can pull 100 images per hour when you are signed in with a free Docker Personal account.", rf"{FREE}|pull limits: Authenticated")],
    (BUSINESS, "2025.2.22"): [("Docker Business comes with 5 million pulls per month.", r"^User type: Business"), ("From April 1, 2025, Docker Business has unlimited Docker Hub pulls with fair use.", r"^Starting April 1, 2025, all users with a Pro, Team, or Business")],
    (PRIVATE, "2025.2.22"): [("Docker Pro includes unlimited private repositories.", r"^Plan: Pro\.", True)],
    (PUBLIC, "2025.2.22"): [("Docker Personal includes unlimited public repositories.", r"^Plan: Personal\.", True)],
    (LAPTOP, "2025.3.27"): [("On Docker Personal the pull rate limit is 200 pulls per 6 hours when you are authenticated.", FREE)],
    (PULLS, "2025.3.27"): [("On Docker Personal the pull rate limit is 200 pulls per 6 hours when you are authenticated.", FREE)],
    (BUSINESS, "2025.3.27"): [("Docker Business has an unlimited pull rate.", r"^User type: Business|Business users benefit from an unlimited pull rate")],
    (PRIVATE, "2025.3.27"): [("Docker Pro includes unlimited private repositories.", r"^User type: Pro", True)],
    (PUBLIC, "2025.3.27"): [("Docker Personal includes unlimited public repositories.", r"^User type: Personal.*public", True)],
    (BUSINESS, "2025.4.2"): [("Docker Business has an unlimited pull rate.", r"^User type: Business|Business users benefit from an unlimited pull rate")],
    (LAPTOP, "2025.4.2"): [("On Docker Personal the pull rate limit is 200 pulls per 6 hours when you are authenticated.", FREE)],
    (PULLS, "2025.4.2"): [("On Docker Personal the pull rate limit is 200 pulls per 6 hours when you are authenticated.", FREE)],
    ("images can I pull without an account", ""): [("Without an account you can make 100 pulls per 6 hours per IPv4 address or IPv6 /64 subnet.", r"unauthenticated Docker Personal users, get 100 pulls|^User type: Unauthenticated")],
    ("Does Docker Team have a pull limit", ""): [("No. Docker Team users benefit from an unlimited pull rate.", r"Team, and Business users benefit from an unlimited")],
}  # fmt: skip


def inside(text: str, tag: str) -> str:
    return m[1] if (m := re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", text, re.S)) else ""


def picked(table: dict, question: str) -> str:
    return next((v for k, v in table.items() if k in question), "")


class Models:
    """Says what the tables above say, in the form in which the provider sends it."""

    down = False  # the third day begins, and nobody answers

    def __init__(self, statements):
        self.statements = statements

    def numbers(self, version: str, wanted: str) -> list[int]:
        return [i for i, s in enumerate(self.statements(version)) if re.search(wanted, s.text)][:4]

    def reply(self, asked: dict) -> tuple[str, dict] | list[tuple[str, dict]]:
        tools = {t["function"]["name"]: t["function"]["parameters"].get("properties", {}) for t in asked["tools"]}
        user = next(m["content"] for m in asked["messages"] if m["role"] == "user")
        question, version = inside(user, "question"), (re.search(r"Pages as they stood on ([\d.]+\d)", user) or ["", ""])[1]
        if "stated" in tools:
            return self.agent(asked["messages"], question, version, user)
        lines = [(int(m[1]), m[2]) for m in re.finditer(r"^\[(\d+)\] (?:\([^)]*\) )?(.*)$", inside(user, "lines"), re.M)]
        fields = tools["result"]
        if "supported" in fields:
            return "result", {"supported": True, "answers_it": True}
        if "matters" in fields:
            return "result", {"matters": True, "why": "The figure is another one."}
        named = {side: [i for i, text in lines if (wanted := picked(table, question)) and re.search(wanted, text)][:3] for side, table in (("because", FOR), ("against", AGAINST))}
        if "facts" in fields:
            return "result", {"facts": [{"said": inside(user, "answer"), "against": named["against"]}] if named["against"] else []}
        return "result", named | {"everything_is_said": bool(named["because"]), "problem": "" if named["because"] else "No line says this."}

    def agent(self, messages: list[dict], question: str, version: str, user: str) -> tuple[str, dict] | list[tuple[str, dict]]:
        turns = sum(m["role"] == "assistant" for m in messages)
        if turns == 0:
            return [("search", {"words": question}), ("plan", {"points": [question, FROM]})]
        old = inside(user, "old_answer")
        drafts = next((d for (q, v), d in HANDS_IN.items() if q in question and v == (version if old else "")), [])
        if CODE in question:
            drafts = [(*A_CODE, "429" in old)]
        if not drafts:
            return "cannot_say", {"off_topic": False, "reason": "The pages say nothing about this."}
        text, wanted, still, *_ = (*drafts[min(turns - 1, len(drafts) - 1)], False)
        if "One short sentence" in inside(user, "note"):
            text = "On Docker Personal you get 200 pulls per 6 hours when you are authenticated."
        because = self.numbers(version, wanted)
        return "stated", {"answer": old if still else text, "because": because, "still_true": still, "changed": "" if still or not old else "The page says it in other words.", "settles": [{"point": 1, "by": because[:1]}, {"point": 2, "open": "The lines name no day."}]}

    def handle(self, request):
        import httpx

        if self.down:
            return httpx.Response(503, json={"error": {"message": "The service is overloaded."}})
        asked = json.loads(request.content)
        said = self.reply(asked)
        calls = [{"id": f"call-{len(asked['messages'])}-{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(given)}} for n, (name, given) in enumerate(said if isinstance(said, list) else [said])]
        return httpx.Response(200, json={"id": "stand-in", "object": "chat.completion", "created": 1, "model": asked["model"], "usage": {"prompt_tokens": 900, "completion_tokens": 30, "total_tokens": 930},
                                         "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": None, "tool_calls": calls}}]})  # fmt: skip


def script():
    if (beside := str(ROOT / "scripts")) not in sys.path:  # what the script shares with others lies there
        sys.path.insert(0, beside)
    found = importlib.util.spec_from_file_location("make_demo", ROOT / "scripts" / "make_demo.py")
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    return module


def make(to: Path) -> None:
    import httpx

    from putright import cloud, evals, pace
    from putright.libraries import LIBRARIES

    models = Models(lambda version: LIBRARIES["demo"].lab(version or "2025.4.2").statements())
    pace.PacedClient = lambda **_: httpx.AsyncClient(transport=httpx.MockTransport(models.handle))
    on_the_page = lambda name, limit=20, **given: cloud.Verdict(float("rate limit is 40" not in given["output"]), "A stand-in said this.")  # noqa: E731
    evals.ask, evals.missing_keys = on_the_page, lambda: []

    demo, work = script(), to / "work"
    demo.TRIES, demo.PAUSE = 1, 0
    demo.LEDGER, demo.TRACES, demo.PREPARED = (to / name for name in MADE[:3])
    demo.ANSWERS = to / "answers.csv"
    with (ROOT / "data" / "pages" / "docker-hub" / "past-answers.csv").open(encoding="utf-8", newline="") as file:
        some = [row for row in csv.DictReader(file) if any(q in row["question"] for q in ASKED)]
    with demo.ANSWERS.open("w", encoding="utf-8", newline="") as file:
        table = csv.DictWriter(file, some[0])
        table.writeheader()
        table.writerows(some)

    decide = demo.decide

    def and_then_it_breaks(client, version, seen):
        models.down = version == "2025.2.22"
        return decide(client, version, seen)

    demo.decide = and_then_it_breaks
    try:
        demo.record(work)
        raise AssertionError("The provider was down, and the script went on.")
    except demo.Stopped as stopped:
        print(f"STOPPED: {stopped}")
    models.down, demo.decide = False, decide
    on_a_copy, broke = demo.on_a_copy, []

    def and_once_more(work, last, what, question, given):
        models.down = not broke and question == demo.QUESTIONS[0][0]
        broke.extend([question] * models.down)
        return on_a_copy(work, last, what, question, given)

    demo.on_a_copy, demo.TRIES = and_once_more, 2
    demo.record(work)


@functools.lru_cache
def made() -> Path:
    """The folder with the small recording. All tests of one run share it. PUTRIGHT_SMALL_RUN names one that was made before, for whoever starts the same tests again and again."""
    if before := os.getenv("PUTRIGHT_SMALL_RUN"):
        return Path(before)
    to = Path(tempfile.mkdtemp(prefix="putright-small-run-"))
    done = subprocess.run([sys.executable, __file__, str(to)], capture_output=True, text=True, encoding="utf-8", env=os.environ | {"ADAPTION_API_KEY": "no-key-in-tests", "FI_API_KEY": "", "FI_SECRET_KEY": "", "PUTRIGHT_CLOUD_CHECK": "", "PYTHONUTF8": "1"})
    (to / "log.txt").write_text(done.stdout, encoding="utf-8")
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    return to


if __name__ == "__main__":
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(encoding="utf-8")
    make(Path(sys.argv[1]))
