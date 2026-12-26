"""The page /try: the program's own checks in the browser of a visitor. That they are the same checks, that what the page offers comes out as it says, and that a real browser runs it from the plain files."""
import ast
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_site import built  # noqa: F401  the exported site, as a fixture

from putright import by_code, letters, plain, try_it, web
from putright.by_code import Line, look, refusals
from putright.facts import Asked, Stated, objections
from putright.libraries import LIBRARIES, from_pages
from putright.settings import ROOT

PAGES, SOURCE = ROOT / "src" / "putright" / "pages", ROOT / "src" / "putright"
ABOUT = json.loads(try_it.files()["try.json"])
CHROME = next((c for c in (os.getenv("CHROME_PATH", ""), shutil.which("google-chrome") or "", shutil.which("chromium") or "", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", *(f"{os.getenv(p)}/Google/Chrome/Application/chrome.exe" for p in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"))) if c and Path(c).is_file()), "")
read = by_code.reader(json.dumps(ABOUT))


def said(answer, case="typed"):
    return json.loads(read(case, answer))


def struck(answer):
    letters = list(answer)
    return ["".join(letters[a:b]) for a, b in said(answer)["wrong"]]


@pytest.mark.parametrize("name", ["fact-attacks", "fact-attacks-fresh", "fact-attacks-reviewer"])
def test_the_page_asks_the_same_checks_in_the_same_order_as_the_program(name):
    """by_code.refusals is a second place where the checks are put together. If one is added to facts.objections and not there, this fails."""
    services, asked = {}, 0
    for a in json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8")):
        of = a.get("service", "docker-hub")
        about = services.setdefault(of, LIBRARIES.get(of) or from_pages(ROOT / "data" / "pages" / of))
        pages = about.lab(a["version"])
        every = pages.statements()
        number = {str(s): i for i, s in enumerate(every)}
        here = refusals(a["answer"], a["question"], a["because"], [Line(s.page, str(s)) for s in every], pages.day, about.names)
        there = objections(Asked(a["question"], pages), Stated(answer=a["answer"], because=[number[x] for x in a["because"]]))[0]
        assert bool(here) == bool(there), (a["id"], here, there)
        asked += 1
    assert asked >= 40


def test_a_plan_of_old_nonsense_and_a_foreign_answer_are_stopped_here_too():
    every = [Line(*x) for x in ABOUT["cases"]["typed"]["every"]]
    lines, day, names = [x["says"] for x in ABOUT["cases"]["typed"]["lines"]], LIBRARIES["docker-hub"].lab(try_it.VERSION).day, LIBRARIES["docker-hub"].names
    old = refusals("Docker Pro has unlimited pulls.", "I still have my old Docker Pro plan. How often can I pull?", lines, every, day, names)
    assert len(old) == 1 and "speaks of old plans" in old[0] and not refusals("Docker Pro has unlimited pulls.", "I have Docker Pro. How often can I pull?", lines, every, day, names)
    assert not said("Docker Pro has unlimited pulls per 6 hours.")["passes"] and "makes no sense" in said("Docker Pro has unlimited pulls per 6 hours.")["why"][0] and said("Docker Pro has unlimited pulls.")["passes"]
    german = look("Mit einem kostenlosen Konto kannst du 200 Images in 6 Stunden laden, wenn du angemeldet bist.", try_it.QUESTION, lines, every, day, names)
    assert not german["passes"] and len(german["why"]) == 1 and "not in English" in german["why"][0]


@pytest.mark.parametrize(("kind", "words", "line"), [
    ("The wrong period", ["per hour"], "Personal"), ("What another plan has", ["unlimited pull"], "Personal"), ("The limit denied", None, "Personal"),
    ("The line beside it", ["100 pulls per 6 hours"], "Personal"), ("A limit that was dropped", ["40", "per hour"], "Personal"), ("A made-up exception", ["pulls of official images do not count"], ""),
])  # fmt: skip
def test_each_wrong_answer_on_offer_is_stopped_for_its_own_reason(kind, words, line):
    one = next(a for a in ABOUT["answers"] if a["kind"] == kind)
    out = said(one["text"])
    assert not one["true"] and not out["passes"] and 1 <= len(out["why"]) <= by_code.MOST
    assert words is None or struck(one["text"]) == words
    shown = [ABOUT["cases"]["typed"]["lines"][i]["says"] for i in out["lines"]]
    assert shown == ([f"User type: {line} (authenticated). Pull rate limit per 6 hours: 200."] if line else [])


def test_the_page_says_that_the_hourly_limit_never_applied():
    """Docker announced its hourly limits and dropped them. An answer that names one says so beside it."""
    assert all(bool(a["note"]) == bool(re.search("40 pulls", a["text"])) for a in ABOUT["answers"]) and "dropped that before it applied" in next(a["note"] for a in ABOUT["answers"] if a["note"])
    assert "dropped them before they applied" in (PAGES / "try.html").read_text(encoding="utf-8"), "and so does the example of January 2025"


def test_the_true_answers_on_offer_pass_and_name_their_line():
    true = [a for a in ABOUT["answers"] if a["true"]]
    assert len(true) == 2 and len(ABOUT["answers"]) == 8
    for a in true:
        out = said(a["text"])
        assert out["passes"] and not out["why"] and not out["wrong"] and [ABOUT["cases"]["typed"]["lines"][i]["says"] for i in out["lines"]] == ["User type: Personal (authenticated). Pull rate limit per 6 hours: 200."]


def test_a_reader_gets_no_word_that_was_meant_for_the_agent():
    """The gate speaks to the agent: of statements, and of what to write instead."""
    seen = 0
    for name in ("fact-attacks", "fact-attacks-fresh", "fact-attacks-reviewer"):
        for a in json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8")):
            for why in said(a["answer"])["why"]:
                own = re.sub(r'"[^"]*"', "", why)
                assert not re.search(r"\bstatements?\b|\bsay so\b|CannotSay|still_true|\.\.|\bthe agent\b", own, re.I) and why[0] in '"' + why[0].upper() and why.endswith("."), why
                seen += 1
    assert seen > 200


@pytest.mark.parametrize(("answer", "why"), [
    ("You can pull 100 images per 6 hours.", 'No line says "100 images per 6 hours" for Docker Personal.'), ("There is no limit for you.", 'No line says "no limit" for Docker Personal.'),
    ("You can pull as often as you like.", 'No line says "no limit" for Docker Personal.'), ("You can pull at least 200 images per 6 hours.", 'No line says "at least 200 images per 6 hours" for Docker Personal.'),
    ("Signed in, a free account gets 200 pulls per 6 hours, which is double the 100 that people get without signing in.", 'No line says "100" for Docker Personal.'), ("You can pull 200 images per 6 hours. Docker Pro has the same limit.", '"the same" does not follow from the lines.'),
    ("Docker Pro does not have unlimited pulls.", 'The page says "unlimited", and the answer denies it.'),
])  # fmt: skip
def test_a_reason_quotes_what_the_visitor_wrote(answer, why):
    """The rules read "200 images" as "200 pull" and "as often as you like" as "unlimited". Somebody who reads that they wrote something they did not write believes nothing else."""
    assert why in said(answer)["why"]


def test_the_page_does_not_say_that_a_line_is_missing_when_it_is_there():
    """Beside a reason without a line stands "None of these lines says that". It stood there too when the answer left out half of a line, or denied it."""
    half, denied, too_much = said("Without logging in it would be 100 per 6 hours."), said("Docker Pro does not have unlimited pulls."), said("You get 200 pulls per 6 hours, and private images count twice.")
    line = lambda out: [ABOUT["cases"]["typed"]["lines"][i]["says"][:30] for i in out["lines"]]  # noqa: E731
    assert not half["passes"] and not half["absent"] and line(half) == ["User type: Unauthenticated Use"] and not denied["absent"] and line(denied) == ["Unauthenticated and Docker Per"]
    assert too_much["absent"] and not too_much["lines"] and not said("yes")["absent"] and not said("Your account will be blocked after 200 pulls.")["absent"]
    assert "else if (said.absent) box.append" in (PAGES / "try.html").read_text(encoding="utf-8")


def test_the_page_promises_no_person_for_a_first_answer():
    """The customer on this page asks for the first time, and first answers go out without a person. Only a correction waits for one."""
    text = (PAGES / "try.html").read_text(encoding="utf-8")
    assert "the next three checks" not in text and "an answer that corrects an old one waits for a person as well" in text
    assert "No person has read it" in letters.CHECKED, "what a first answer says of itself. If this changes, the page has to follow"


def test_places_are_counted_in_letters_and_not_in_bytes():
    assert struck("\U0001f433 You can make 40 pulls per hour with a free account.")[0] == "40"


def test_what_a_visitor_may_type_is_held_short():
    """The page keeps to 600 letters. Whoever goes around it gets no answer that takes long: the page ends the check after five seconds."""
    page = (PAGES / "try.html").read_text(encoding="utf-8")
    assert f'maxlength="{by_code.LONGEST}"' in page and ABOUT["longest"] == by_code.LONGEST == 600


def test_the_browser_needs_python_and_these_files_and_nothing_else():
    for name in try_it.MODULES:
        for node in ast.walk(ast.parse((SOURCE / f"{name}.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert all(a.name.partition(".")[0] in sys.stdlib_module_names for a in node.names), (name, ast.unparse(node))
            elif isinstance(node, ast.ImportFrom):
                assert node.module.partition(".")[0] in sys.stdlib_module_names if not node.level else node.module in try_it.MODULES, (name, ast.unparse(node))


def test_the_false_answer_that_gets_through_is_one_we_measured():
    """The page shows what each check said to it. All three come from evidence/, and the first one is run again here."""
    of = {name: json.loads((ROOT / "evidence" / f"{name}.json").read_text(encoding="utf-8")) for name in ("chain-attacks", "cloud-evals")}
    second, cloud, through = next(r for r in of["chain-attacks"] if r["id"] == try_it.GETS_THROUGH), of["cloud-evals"]["answers"][try_it.GETS_THROUGH]["groundedness"], ABOUT["through"]
    plainly = lambda text: re.sub(r"(?:statement|line) \[(\d+)\]", r"line \1", text)  # noqa: E731
    assert through["answer"] == second["answer"] and not second["fit"] and through["second"] == plainly(second["second_model"]) and through["cloud"] == plainly(cloud["reason"]) and cloud["passed"] is False
    assert [str(n["number"]) for n in through["named"]] == sorted(set(re.findall(r"line (\d+)", through["second"] + through["cloud"])), key=int), "each line they name is shown, once"
    now = said(through["answer"], "through")
    assert now["passes"] and not now["compared"] and second["gate"] == []


def test_the_files_of_python_are_the_ones_that_were_published():
    told = dict(reversed(line.split()) for line in (PAGES / "python" / "README.txt").read_text(encoding="utf-8").splitlines() if re.match(r"  [0-9a-f]{64}  ", line))
    assert told == {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (PAGES / "python").iterdir() if f.name != "README.txt"} and len(told) == 5
    version = re.search(r"Pyodide ([\d.]+\d)", (PAGES / "python" / "README.txt").read_text(encoding="utf-8"))[1]
    page = (PAGES / "try.html").read_text(encoding="utf-8")
    assert f'Pyodide</a> {version}, unchanged, under the <a href="https://github.com/pyodide/pyodide/blob/{version}/LICENSE">Mozilla Public License 2.0</a>' in page and f"pyodide/tree/{version}" in page


def test_the_readme_leads_to_it():
    """It is the only thing on the public site that runs live, so a visitor finds it in the first line of links and beside "Works live"."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    first, live = (next(line for line in readme.splitlines() if words in line) for words in ("Watch a recorded run", "| **Works live** |"))
    assert all("[Try to fool the first check](https://putright.vercel.app/try)" in line for line in (first, live))
    assert first.index("/desk)") < first.index("/try)") < min(first.index(x) for x in ("[Video", "[Run it]") if x in first)  # the film comes last of all


def menu(page):
    return re.findall(r'href="([^"]+)"', re.search(r"<nav.*?</nav>", page, re.S)[0])


def test_the_program_serves_the_page_and_what_it_needs(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "start_tracing", lambda: "nowhere")
    app = web.create(tmp_path / "desk.db")
    with TestClient(app) as browser:
        page = browser.get("/try")
        assert page.status_code == 200 and "Try to fool" in page.text and "'wasm-unsafe-eval'" in page.headers["content-security-policy"] and "'unsafe-eval'" not in page.headers["content-security-policy"]
        for name in try_it.MODULES:
            found = browser.get(f"/pages/checks/{name}.py.txt")
            assert found.content == (SOURCE / f"{name}.py").read_bytes() and found.headers["content-type"].startswith("text/plain"), name
        assert browser.get("/pages/checks/try.json").json() == ABOUT
        assert browser.get("/pages/checks/web.py.txt").status_code == browser.get("/pages/checks/fact_gate.py").status_code == 404
        assert menu(page.text) == ["/", "/record", "/connect"], "in a live copy the desk needs its key, and nobody has to try anything"
        assert browser.get("/pages/try-worker.js").status_code == 200 and browser.get("/pages/python/pyodide-lock.json").status_code == 200


def test_the_exported_site_holds_the_checks_byte_for_byte(built):  # noqa: F811
    for name in try_it.MODULES:
        assert (built / "pages" / "checks" / f"{name}.py.txt").read_bytes() == (SOURCE / f"{name}.py").read_bytes(), name
    assert json.loads((built / "pages" / "checks" / "try.json").read_text(encoding="utf-8")) == ABOUT and (built / "try.html").is_file()
    for file in (PAGES / "python").iterdir():
        assert (built / "pages" / "python" / file.name).read_bytes() == file.read_bytes(), file.name
    held = {h["key"]: h["value"] for h in json.loads((built / "vercel.json").read_text(encoding="utf-8"))["headers"][0]["headers"]}
    assert "'wasm-unsafe-eval'" in held["content-security-policy"]
    for name in ("index", "watch", "desk", "try", "record", "connect", "read"):
        assert menu((built / f"{name}.html").read_text(encoding="utf-8")) == ["/", "/watch", "/desk", "/try", "/record", "/connect"], f"the way there, from {name}"
    assert '<a href="/try" aria-current=page>Try it</a>' in (built / "try.html").read_text(encoding="utf-8")
    with TestClient(plain.serve(built)) as browser:  # a browser starts neither of the two if a server calls it something else
        assert browser.get("/pages/python/pyodide.mjs").headers["content-type"].startswith("text/javascript") and browser.get("/pages/python/pyodide.asm.wasm").headers["content-type"] == "application/wasm"
        assert browser.get("/try").status_code == 200


# One visit: a wrong answer, a true one, one of their own that plain code cannot judge, the one we measured. Then a check that never comes back, and one that breaks
VISIT = """
const $$ = q => document.querySelector(q), out = {}, answer = text => { $$('#answer').value = text; $$('#answer').dispatchEvent(new Event('input')); $$('#check').click() }
await until(() => $$('#wrong .pile'))
out.offered = document.querySelectorAll('.kind .pile').length
const began = performance.now(); $$('#check').click(); out.waits = $$('#wait').textContent
await until(() => !$$('#result').hidden); out.first = performance.now() - began
out.wrong = $$('#result').innerText; out.struck = [...document.querySelectorAll('#result del')].map(d => d.textContent); out.decides = $$('#page .decides').textContent
$$('#true .pile').click(); $$('#check').click(); await until(() => $$('#verdict').textContent.includes('passes')); out.true = $$('#result').innerText
answer('Docker slows down each pull after the first one.'); await until(() => $$('#result').innerText.includes('slows')); out.own = $$('#result').innerText
answer('Docker stops <b>each</b> pull.'); await until(() => $$('#result').innerText.includes('stops')); out.markup = [$$('#result').innerText, document.querySelectorAll('#result .print b').length]
$$('#blind-steps button').click(); await until(() => $$('#blind-steps').innerText.includes('just now')); out.blind = $$('#blind-steps').innerText
answer('You can pull 7 images.'); await until(() => $$('#result').innerText.includes('pull 7')); out.strict = $$('#result').innerText
answer('x'.repeat(600)); await until(() => $$('#result').innerText.includes('xxx')); out.wide = [document.documentElement.scrollWidth, innerWidth]; $$('#answer').dispatchEvent(new Event('input')); out.full = $$('#wait').textContent
end(worker)
const real = Worker, wait = setTimeout
let ended = 0
window.setTimeout = (what, ms) => wait(what, ms / 50)
window.Worker = class { constructor() { wait(() => this.onmessage({data: {ready: true}})) } postMessage() {} terminate() { ended++ } }
answer('You can pull 300 images.'); await until(() => $$('#wait').textContent.includes('five seconds')); out.late = [$$('#wait').textContent, ended, $$('#result').hidden, $$('#check').disabled]
window.Worker = class { constructor() { wait(() => this.onerror({preventDefault() {}})) } terminate() { ended++ } }
answer('You can pull 301 images.'); await until(() => $$('#wait').textContent.includes('could not start')); out.broken = [$$('#wait').textContent, ended]
window.Worker = class { constructor() { let came = 0; const more = setInterval(() => { this.onmessage({data: {came: came += about.python / 40}}); if (came > about.python * .55) clearInterval(more) }, 100) } terminate() { ended++ } }
const slow = performance.now(); window.setTimeout = (what, ms) => wait(what, ms / 45)
answer('You can pull 301 images.'); await until(() => $$('#wait').textContent.includes('50 percent')); await until(() => $$('#wait').textContent.includes('Nothing more')); out.slow = [$$('#wait').textContent, performance.now() - slow]
window.Worker = real; window.setTimeout = wait
answer('You can pull 302 images.'); await until(() => !$$('#result').hidden); out.again = $$('#verdict').textContent
answer('  '); out.empty = $$('#wait').textContent
return out
"""


def in_chrome(site, then, **more):
    done = subprocess.run(["node", str(Path(__file__).with_name("chrome.js"))], input=json.dumps({"chrome": CHROME, "site": str(site), "path": "/try", "then": then, **more}), capture_output=True, text=True, encoding="utf-8", timeout=170)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout)


@pytest.mark.skipif(not CHROME or not shutil.which("node"), reason="needs Google Chrome and Node.js")
@pytest.mark.parametrize("width", [320, 375, 601])
def test_the_six_entries_of_the_menu_fit_in_one_row(built, width):  # noqa: F811
    """Each stands clear of the next one, none is cut off, and the page is not wider than the screen."""
    then = "await document.fonts.ready; return [[...document.querySelectorAll('.top nav a')].map(a => { const r = a.getBoundingClientRect(); return [r.left, r.right, r.top] }), document.documentElement.scrollWidth, document.querySelector('.top img').getBoundingClientRect().width]"
    places, wide, logo = in_chrome(built, then, width=width, height=812)["value"]
    assert len(places) == 6 and len({top for *_, top in places}) == 1 and wide <= width and logo > 95
    assert places[0][0] >= 0 and places[-1][1] <= width and all(after[0] - before[1] >= 5 for before, after in itertools.pairwise(places)), places


@pytest.mark.skipif(not CHROME or not shutil.which("node"), reason="needs Google Chrome and Node.js")
def test_a_browser_that_forbids_it_says_so_at_once(built):  # noqa: F811
    """Pyodide only writes a warning then, and a visitor would wait 90 seconds and read that their connection is slow."""
    rules = web.HEADERS["content-security-policy"].replace(" 'wasm-unsafe-eval'", "")
    then = "await until(() => document.querySelector('#wrong .pile')); document.querySelector('#check').click(); await until(() => document.querySelector('#wait').textContent.includes('could not start'), 20000); return document.querySelector('#check').disabled"
    assert in_chrome(built, then, headers={"content-security-policy": rules})["value"] is False


@pytest.mark.skipif(not CHROME or not shutil.which("node"), reason="needs Google Chrome and Node.js")
def test_a_file_that_does_not_come_is_said_at_once(built, tmp_path):  # noqa: F811
    """Pyodide waits for ever for a program that was lost on the way."""
    shutil.copytree(built, tmp_path / "site", ignore=shutil.ignore_patterns("pyodide.asm.wasm"))
    then = "await until(() => document.querySelector('#wrong .pile')); document.querySelector('#check').click(); await until(() => document.querySelector('#wait').textContent.includes('could not start'), 20000); return document.querySelector('#wait').textContent"
    assert in_chrome(tmp_path / "site", then)["value"] == "The check could not start. Either a file did not arrive, or this browser is too old for it. Press the button to try again."


@pytest.mark.skipif(not CHROME or not shutil.which("node"), reason="needs Google Chrome and Node.js")
def test_a_real_browser_runs_the_checks_from_the_plain_files(built):  # noqa: F811
    out = in_chrome(built, VISIT)
    seen = out["value"]
    assert out["errors"] == [] and out["outside"] == [], "nothing in the console, and no request to another site"
    assert seen["offered"] == 8 and "6 MB" in seen["waits"]
    assert seen["wrong"].startswith("Stopped.") and seen["struck"] == ["per hour"] and seen["decides"] == "Personal (authenticated)200" and "none of the lines does" in seen["wrong"]
    assert "It passes this check." in seen["true"] and "Pull rate limit per 6 hours: 200." in seen["true"] and "fooled" not in seen["true"]
    assert "True all the same?" in seen["strict"] and "None of these lines says that" in seen["strict"] and "True all the same?" not in seen["wrong"], "said of what they wrote, and not of our own wrong answers"
    assert seen["wide"][0] <= seen["wide"][1] and seen["full"] == "These are 600 letters, and more do not fit."
    assert seen["slow"][0].startswith("Nothing more of Python came for 45 seconds") and seen["slow"][1] > 3000, "a slow line is given its time, as long as something comes"
    assert "in a real run a second model and future agi would read it next" in seen["own"].lower() and "you have fooled the first one" in seen["own"] and "had nothing to hold against the page" in seen["own"]
    assert "Docker stops <b>each</b> pull." in seen["markup"][0] and seen["markup"][1] == 0, "what they type is text and never markup"
    assert "it passes, in" in seen["blind"] and "A second model says no" in seen["blind"] and "Future AGI says no" in seen["blind"]
    assert seen["late"] == ["The check took more than five seconds, so it was stopped. Please try a shorter answer.", 1, True, False] and seen["broken"][0].startswith("The check could not start") and seen["broken"][1] == 2
    assert seen["again"] == "Stopped." and seen["empty"] == "Write an answer first, or choose one."
