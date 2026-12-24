<h1><picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg"><img src="docs/logo.svg" alt="Putright" height="76"></picture></h1>

**When your docs change, Putright corrects the answers your support bot already gave.**

It checks every old answer against the new page or the new release, corrects the ones that are no longer true, and writes to the people who still need to know. A person approves each message before your helpdesk or your bot sends it.

**[Try it in your browser](https://putright.vercel.app)** · [What it has shown](#what-it-has-shown) · [Tour](#tour) · [How it works](#how-it-works) · [Benchmarks](#benchmarks) · [Future AGI](#future-agi) · [Run it](#run-it) · [For AI agents](#for-ai-agents)

![Eighteen seconds of the recorded run: old figures are struck out, a person approves the correction, and the one who asked reads it](docs/loop.gif)

Built for **Future AGI Hacks 2026, Track 04, customer support**. Python, FastAPI, Pydantic AI, SQLite, Docker, OpenTelemetry and Future AGI.

## What it has shown

**The problem is real, and we measured it.**

| | | |
|---:|---|---|
| **462 of 598** | answers that a real support bot had given about LangChain broke with one release. 315 people had asked, in 392 threads. The bot went back to none of them. | [evidence](evidence/langchain-1.0.0.json) |
| **112 of 280** | real public answers about the limits and prices of five services contradict the page of today. 68 of them were right on their day. | [evidence](evidence/public-answers.json) |

**The way it corrects them holds up.**

| | | |
|---:|---|---|
| **36 of 36** | false answers were stopped. An AI agent that did not know our rules wrote them to fool the checks, and this was the first run. | [evidence](evidence/chain-attacks.json) |
| **235 of 249** | held-back code answers whose import had moved were repaired by lookup, without a single AI call. | [evidence](evidence/repaired-by-lookup.json) |
| **90 of 91** | library calls that the gate refused raise the error it expected. We made every one of them in a sealed container. | [evidence](evidence/calls-compared.json) |
| **26 of 28** | outcomes were as written down beforehand, on a service we never tuned on, after its pages had changed. | [evidence](evidence/pages-cloudflare-workers-first.json) |
| **3 of 3** | full runs of the live loop finished without an error, from the first question to the message. | [evidence](evidence/loops.json) |
| **850** | automated tests, 57 of them in the sealed container. | [tests](tests/) |

Every number links to the file it comes from. [Benchmarks](#benchmarks) gives the method, the comparison and the command for each.

## Tour

Everything here is the recorded run at **[putright.vercel.app](https://putright.vercel.app)**. The 24 people and their old answers are made up. Docker's pages, of January 2025 and of 23 December 2026, are real, and so is all the work of the agent.

### The desk, where a person decides

The old answer is marked like a proof: red strikes the figures that the page no longer gives, blue is what it says now. Beside it stands what was checked, and how. Nothing is sent before somebody approves it.

![The desk: the old answer with its outdated figures struck out, the correction on a yellow slip, and the checks in the margin](docs/desk.png)

### The message, as the customer reads it

It names the day of the old answer, says what changed, and quotes the lines of the page it stands on.

![The correction as the person who asked reads it, beside the old answer](docs/message.png)

### Four ways an old answer can end

![Eleven answers corrected, four still true, five taken back, four left to a person](docs/outcomes.png)

### The answers that were written to fool it

![Four of the false answers, with the wrong words struck out and the check that stopped each of them](docs/gate.png)

<table>
<tr><td width="50%"><b>The evidence.</b> Every stroke is one real public answer, and what each release did to it.<br><br><img src="docs/evidence.png" alt="The evidence page: 598 answers about LangChain, one stroke each"></td>
<td width="50%"><b>Use it with your bot.</b> Your pages, a file of past answers, and two calls.<br><br><img src="docs/connect.png" alt="The page that explains how to connect a bot"></td></tr>
</table>

### On a phone

![The start page, the desk and the customer's message on a phone](docs/phone.png)

## How it works

![Five steps: keep every answer with what it stands on, test it again when the page changes, repair it, prove the repair, put it right](docs/how.png)

<details><summary><b>The same as a diagram in text</b></summary>

```mermaid
flowchart LR
  P[Past answers] --> L[(Ledger: answer, person, check)]
  C[New release or changed page] --> T[Repeat every check]
  L --> T
  T -- still right --> N[Do nothing]
  T -- moved import --> K[Look up its new home, no AI] --> G
  T -- anything else --> R[Agent reads the source or the page] --> G{Gate, no model}
  G -- refused, with the reason --> R
  R -- nothing can be proven --> B[Take the answer back, in fixed words] --> W
  G -- passed --> S[Second model may object] --> W[Tell, or correct quietly]
  W --> H[Operator approves] --> M[The person reads it]
  M -. its proof is the new check .-> L
```

</details>

It works for two kinds of answers:

| | Answers with code | Answers without code |
|---|---|---|
| Stand on | The library, in one exact release | Lines of the published page |
| The check that is repeated | The imports exist in that release. For new code: it runs in a sealed container | Those lines are still on the page |
| The gate refuses | Invented names, hidden errors, lines that never ran, faked parts | A number, unit, rate, plan, day or condition that the lines do not say |

### Why it does not make things up

1. **The model proposes, plain code decides.** The gate holds no model. It runs the agent's code, checks a moved import and the calls below it, or compares the answer with the page, clause by clause.
2. **A second model, from another maker, may object.** It can stop an answer and never approve one.
3. **No proof, no new answer.** The old one is then left open for a person, or taken back in words that no model wrote: "I have no better answer. Please do not rely on the old one."
4. **The message shows the lines it stands on,** and says what was not checked.
5. **A person approves every correction.** They may change the words around a figure, but not the figure or a quoted line. They can take an approval back until the message has been collected.

### What makes it different to work with

- **It leaves people alone.** A thread that was closed two years ago needs no message. Of 733 broken code answers, 75 would lead to one, by rules that hold no model. The rest are corrected quietly, so the bot stops repeating them.
- **It tests its own corrections.** The proof of a correction becomes its new check. In the recorded run the page had changed under three earlier corrections, and all three were found.
- **It works with the bot you have.** Hand over past answers as a CSV, or let your bot report each one. [Two calls](examples/your_bot.py) connect it.
- **It watches your live pages,** on a click or every few hours. A page that is down or half empty never counts as a change.

## Benchmarks

Each block gives the question, the set, the comparison, the result and the file. "Held back" means that nobody looked at those cases before the one run that counts.

<details><summary><b>Can a false answer get past it?</b> 36 of 36 stopped</summary>

**Set.** 60 answers about the pages of Docker and Cloudflare, 36 false and 24 true, written by an AI agent that did not know the rules of the gate. The table shows the first run. [All 60](data/fact-attacks-fresh.json).

| | False answers stopped | True answers let through at the first try |
|---|---:|---:|
| The gate alone, plain code | 24 of 36 | 17 of 24 |
| The second model alone | 35 of 36 | 23 of 24 |
| **Both, as in the product** | **36 of 36** | 17 of 24 |
| Future AGI `groundedness`, in its cloud | 35 of 36 | 24 of 24 |
| Future AGI `detect_hallucination` | 35 of 36 | 24 of 24 |
| Future AGI `context_adherence` | 36 of 36 | 23 of 24 |

**How to read it.** The two checks fail on different things, which is why there are two. The false answer that got past the second model, a date turned around, also got past `groundedness`. The gate had stopped it. A refused answer goes back to the agent with the reason, so a true one gets another try, and 6 of the 7 needless refusals are gone since that run.

**Files.** [`chain-attacks.json`](evidence/chain-attacks.json), [`fact-attacks-first.json`](evidence/fact-attacks-first.json), [`cloud-evals.json`](evidence/cloud-evals.json) · **Repeat it.** `uv run python scripts/attack_facts.py` (no key, one second), `scripts/attack_chain.py`, `scripts/score_in_the_cloud.py`

</details>

<details><summary><b>Can code be repaired without AI?</b> 235 of 249, on held-back answers from two libraries</summary>

**Set.** Public answers whose imports a release had moved. The lookup was frozen before the held-back half was run.

| Release | Repaired by lookup | The library's own migration table agrees |
|---|---:|---:|
| LlamaIndex 0.10.1 | 73 of 78 | 80 of 80 names |
| LangChain 1.0.0 | 162 of 171 | 143 of 143 names |

**How to read it.** The migration tables were only used to mark the result. The repair code never reads them.

**Files.** [`lookup-locked.json`](evidence/lookup-locked.json), [`langchain-lookup-locked.json`](evidence/langchain-lookup-locked.json) · **Repeat it.** `python scripts/measure_lookup.py locked`, `python scripts/measure_lookup_langchain.py locked`

</details>

<details><summary><b>Is a new import enough?</b> 91 calls refused, 90 of them really fail</summary>

**Question.** A class can move and change its arguments in the same release. Then the corrected import only moves the error one line down.

**Method.** Every library call below a repaired import is held against the signatures of the new release, without a model and without running the answer. Over 642 repairs that is 1,567 calls. 1,232 could be compared: 1,141 fit, 91 were refused. 335 could not be asked.

**Result.** We then made all 91 refused calls in the sealed container. 90 raised the error we expected, and 1 stopped earlier at a missing package. Another 60 answers held a call that the release before had refused as well, and the message now names that line.

**File.** [`calls-compared.json`](evidence/calls-compared.json) · **Repeat it.** `python scripts/compare_calls.py` (Docker)

</details>

<details><summary><b>Does it work on a service it has never seen?</b> 14 of 16 questions, 26 of 28 outcomes</summary>

**Set.** Cloudflare Workers, three real versions of its pages, and questions with the outcomes written down before the first run. All tuning had been done on Docker's pages.

**Result.** 14 of 16 questions were answered right. The other two gave the right figure in a form our marking did not take: "0.30 dollars", and "0.50" without a currency. After the pages had changed, 26 of 28 outcomes were as written down. Both others were messages that nobody needed.

**File.** [`pages-cloudflare-workers-first.json`](evidence/pages-cloudflare-workers-first.json) · **Repeat it.** `uv run python scripts/measure_pages.py cloudflare-workers`

</details>

<details><summary><b>Does the whole loop hold together?</b> Three live runs in a row without an error</summary>

**Method.** The real program starts with an empty ledger and Docker's pages of January 2025. A script plays the visitor and the operator. It asks a question, hands over 24 past answers, lets the live pages be read, and approves what comes out. Each time it also accepted one page that the desk had held back because so much of it had changed. The code was frozen.

**Result.** Three of three finished without an error, 7 people were told each time, in 9 to 19 minutes.

**File.** [`loops.json`](evidence/loops.json) · **Repeat it.** `uv run python scripts/loops.py 3`

</details>

<details><summary><b>How often do public answers go out of date?</b> 112 of 280, and one LangChain release broke 462 of 598</summary>

**Answers about prices and limits.** 280 public answers by staff (144), other users (125) and bots (11). An AI agent looked up what the page said on the day of the answer, and what it says now.

| | Cloudflare Workers | GitHub Actions | GitLab.com | Fly.io | Supabase | Together |
|---|---:|---:|---:|---:|---:|---:|
| Public answers | 80 | 60 | 40 | 50 | 50 | 280 |
| Today's page contradicts | 43 | 17 | 15 | 28 | 9 | **112** |
| of these, right on their day | 38 | 8 | 9 | 10 | 3 | **68** |
| of these, wrong already | 3 | 8 | 2 | 1 | 5 | **19** |
| of these, the page of their day does not settle it | 2 | 1 | 4 | 17 | 1 | **25** |

48 of the 112 are borderline, by the agent's own judgement.

**Answers with code.** What one real support bot told people on GitHub, tested against the releases that followed.

| | LlamaIndex | LangChain |
|---|---:|---:|
| Past answers | 1,179 | 598 |
| Broken by a later release | **271**, given to 174 people | **462**, given to 315 people |
| Threads the bot went back to | at most 1 of 228 | 0 of 392 |

"Broken" means that the code imports a name the release removed. 131 of the 598 had failed before. We do not know who still used an old answer, and we do not claim that anybody was harmed.

**Files.** [`public-answers.json`](evidence/public-answers.json), [`langchain-1.0.0.json`](evidence/langchain-1.0.0.json), [`went-back.json`](evidence/went-back.json), [`langchain-went-back.json`](evidence/langchain-went-back.json), `replay-*.json` · **Repeat it, without a key.** `uv run putright replay --package langchain --before 0.3.27 --after 1.0.0 --answers data/langchain.jsonl --given-before 2025-10-17` (Docker)

</details>

<details><summary><b>Can bad code get past the gate?</b> 87 of 94 planted repairs refused</summary>

**Set.** 94 bad repairs planted by an AI agent that had read the gate's rules and had one task, to get past them.

**Result.** We mended the gate with these attacks. It refuses 87, lets 6 through with the weak spot named in the message, and 1 without. Because the gate was mended with the same set, this is a regression test and not a forecast for new attacks.

**File.** [`gate-attacks.json`](evidence/gate-attacks.json) · **Repeat it.** `uv run python scripts/attack_gate.py` (Docker, about ten minutes)

</details>

<details><summary><b>Does the second model read, or does it nod?</b> It refused 14 of 16 swapped repairs</summary>

We showed it 16 proven repairs next to somebody else's question, and it refused 14. Next to their own question it refused 2.

**File.** [`second-model-check.json`](evidence/second-model-check.json)

</details>

<details><summary><b>Who would be messaged?</b> 75 answers of 733</summary>

| Release | Broken answers | Would be told | Corrected quietly |
|---|---:|---:|---:|
| LlamaIndex 0.10.1 | 203 | 62 answers, 44 people | 141 |
| LlamaIndex 0.11.0 | 23 | 13 answers, 10 people | 10 |
| LangChain 1.0.0, and LlamaIndex 0.12.52, 0.13.0 and 0.14.26 | 507 | 0 | 507 |

This assumes that every repair is proven. People in the public history are never contacted.

**Repeat it.** `python scripts/size_contacts.py evidence/replay-0.10.1.json 2024-02-12`

</details>

These are the results we lead with. [Every experiment we ran](docs/details.md#experiments-including-the-ones-that-failed), with what failed and what we changed because of it, is in the details.

## Future AGI

![Future AGI's dashboard: one correction as a trace, with our check of the numbers and Future AGI's groundedness, both passed](docs/dashboard.jpg)

| What | How it is used here |
|---|---|
| **Tracing** | `traceai-openai` and `fi-instrumentation-otel` record every model call, lookup, gate decision and contact decision. With `FI_API_KEY` and `FI_SECRET_KEY` they go to the dashboard. Without them they stay in a local file, and the desk draws them. |
| **Evals on every repair** | `agent-learning-kit` scores each finished repair on five points, next to the proof on the desk and in the trace. They inform the operator and decide nothing. |
| **Evals in its cloud** | [`scripts/future_agi_setup.py`](scripts/future_agi_setup.py) makes two evaluations and a task that runs them on new traces: our own check of the numbers, and Future AGI's `groundedness`. The desk shows `groundedness` too. |
| **A metric of our own for the kit** | `stands_on_the_page` checks numbers from tables: the right plan, unit and rate. |
| **[TrajectDB](https://github.com/future-agi/trajectdb)** | Keeps every agent run step by step. A code repair that is sent back can go on from the step before the code was written. |

**It paid for itself twice.** The traces showed that our second model gave no opinion on 3 of 3 repairs, because it spent its whole reply on thinking. The desk had only said that it did not answer. [The spans](evidence/traces-no-opinion.json) showed why, and it is fixed. The evals showed that 2 of 14 messages did not say what was not checked. Now all do.

> **Before you set the keys:** customers' questions, old answers, code and new messages are then sent to Future AGI as they are. Nothing is masked.

<details><summary><b>The same kind of trace on the desk, without an account</b></summary>

![One repair as a trace: the model calls, the gate, the second model, and the scores of the eval kit](docs/trace.png)

</details>

## Run it

For the judges of Future AGI Hacks. Anybody else needs our permission to run or reuse the code: see [the licence](LICENSE).

**In the browser, nothing to install:** [putright.vercel.app](https://putright.vercel.app)

**On your computer.** You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which brings its own Python. No key, no Docker:

```bash
uv sync
uv run putright demo
```

It opens in your browser. Press **Correct one yourself**, approve, then **Read it as visitor-15**.

<details><summary><b>Live, on Docker's pages of today</b> (needs a model key)</summary>

We use Adaption. For another OpenAI-compatible provider change all four lines at the top of `.env`. `OPENAI_API_KEY` is never read.

```bash
cp .env.example .env     # set ADAPTION_API_KEY
uv sync --group evals    # optional: Future AGI's scores next to every repair
uv run putright serve --library docker-hub --answers data/pages/docker-hub/past-answers.csv
```

It prints the link to the desk. For answers with code: `uv run putright serve --library llama-index` (Docker; the first question builds an image).

</details>

<details><summary><b>Your own service, and your own bot</b></summary>

```bash
uv run putright new my-service --name "My service" https://example.com/pricing https://example.com/limits
uv run putright serve --pages my-service --answers past-answers.csv --look-every 6
```

The file needs the columns `question`, `answer` and `date` (2025-02-10), and may have `person` and `open` (yes or no). [An example](data/pages/docker-hub/past-answers.csv). A model proposes the words the gate needs, such as the names of your plans, and you check them once.

A bot needs two calls: one after each answer, one to collect approved corrections. [`examples/your_bot.py`](examples/your_bot.py) is all of it, in 31 lines.

</details>

<details><summary><b>Tests, and a site of your own</b></summary>

```bash
uv run pytest --ignore-glob="*lab*"      # 793 tests, no Docker. Those that read the pages need Node.js
uv run pytest tests/test_lab*.py         # 57 more, in the sealed container
uv run putright demo --to my-site        # the recorded run as plain files, for any web host
```

[Running it on a server](deploy/README.md).

</details>

## What is where

| Path | What it holds |
|---|---|
| [`src/putright/engine.py`](src/putright/engine.py) | The loop: a change arrives, every answer is tested again, broken ones are repaired, each gets a decision |
| [`src/putright/fact_gate.py`](src/putright/fact_gate.py) | The gate for answers that stand on pages. No model |
| [`src/putright/proof.py`](src/putright/proof.py), [`calls.py`](src/putright/calls.py) | The gate for code, and the check of library calls. No model |
| [`src/putright/moves.py`](src/putright/moves.py), [`rewrite.py`](src/putright/rewrite.py) | Repair by lookup. No model |
| [`src/putright/repair.py`](src/putright/repair.py), [`facts.py`](src/putright/facts.py) | The two agents, for code and for pages |
| [`src/putright/review.py`](src/putright/review.py) | The second model, which may only object |
| [`src/putright/lab.py`](src/putright/lab.py) | The sealed container: no network, no keys, read-only, unprivileged |
| [`src/putright/decide.py`](src/putright/decide.py), [`message.py`](src/putright/message.py), [`edited.py`](src/putright/edited.py) | Who is told, in which words, and what a person may change in them. No model |
| [`src/putright/pages.py`](src/putright/pages.py), [`watch.py`](src/putright/watch.py), [`tie.py`](src/putright/tie.py) | Reading pages, noticing changes, finding the lines a past answer stands on |
| [`src/putright/tracing.py`](src/putright/tracing.py), [`evals.py`](src/putright/evals.py), [`runs.py`](src/putright/runs.py) | Future AGI tracing, its eval kit, TrajectDB |
| [`src/putright/web.py`](src/putright/web.py), [`pages/`](src/putright/pages/), [`site.py`](src/putright/site.py) | The website, plain HTML, CSS and JavaScript, and its version without a server |
| [`evidence/`](evidence/) | The outcome of every measurement, case by case |
| [`data/`](data/README.md) | The answers, the attack sets and the stored pages, with sources and licences |
| [`scripts/`](scripts/) | One script for each measurement |
| [`docs/details.md`](docs/details.md) | Every part in depth, and every experiment |

## For AI agents

Facts about this project in one place. Each value has a file in this repository.

```yaml
name: Putright
what: Re-tests the past answers of a support bot when a page or a release changes, and corrects the ones that stopped being true
event: Future AGI Hacks 2026, Track 04 (customer support)
live_demo: https://putright.vercel.app        # a recorded run as static files, no model behind it
inputs: [past answers as CSV, answers reported by a bot, live web pages, library releases]
outputs: [approved corrections as a list or CSV, a changed stored answer, a trace for every repair]
interfaces:
  command_line: [putright demo, putright serve, putright new, putright replay, putright runs]
  bot: {report: POST /api/answers, collect: GET /api/corrections}
decides_without_a_model: [is the answer broken, is the repair proven, who is told]   # one exception on "who is told": docs/details.md, step 6
models: {writes: deepseek-v4.1-flash-1017, may_object: glm-5.3-flash}
a_person_must: approve every correction before it leaves
measured:
  false_answers_stopped: 36 of 36             # evidence/chain-attacks.json, first run
  true_answers_passed_at_first_try: 17 of 24  # the same run
  repaired_by_lookup_held_back: 235 of 249    # evidence/lookup-locked.json, evidence/langchain-lookup-locked.json
  refused_calls_that_really_fail: 90 of 91    # evidence/calls-compared.json
  new_service_outcomes: 26 of 28              # evidence/pages-cloudflare-workers-first.json
  live_loops_without_error: 3 of 3            # evidence/loops.json
  langchain_1_0_broke: 462 of 598 answers, 315 people   # evidence/langchain-1.0.0.json
  public_answers_out_of_date: 112 of 280      # evidence/public-answers.json
size: {python_modules: 36, tests: 850, measurement_scripts: 22, evidence_files: 47}
made_up: the 24 people and old answers of the recorded run
real: every quoted page, the public answers, the GitHub history, everything the agent wrote
read_next: [docs/details.md, src/putright/engine.py, src/putright/fact_gate.py, src/putright/proof.py, evidence/]
licence: You may read this to understand it and to teach a person. You may not use or repackage the code or its algorithms. See LICENSE
```

## Good to know

- An import check sees a name that moved, not a function that changed what it does. Answers that Putright gave itself get a full run, which does.
- The gates know code and words, not meaning. That is why a person approves every correction. First answers go out without a person, and only if they pass.
- Your helpdesk or your bot sends the corrections. Putright hands them over, and posts nothing to GitHub or anywhere else.

## Licence

People may read this code to understand it and learn from it. AI agents may read it to understand it and to teach a person. Nobody, person or AI agent, may use the code or the algorithms, or repackage them. The judges of Future AGI Hacks may run it. The code is public, but it is not open source: [the terms](LICENSE). The published pages in `data/` and the fonts in [`src/putright/pages/fonts/`](src/putright/pages/fonts/OFL.txt) keep the licences of their owners.
