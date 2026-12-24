# Putright

**A support bot gives an answer. Later the product changes, and the answer is wrong. Putright finds it, corrects it, and tells the people it still matters to.**

![Eighteen seconds of the recorded run: the page changed, a person approves a correction, and the one who asked reads it](docs/loop.gif)

In January 2025 Docker's page announced 40 image pulls an hour for free accounts, from 1 March. Today it says something else. We wrote 24 answers that a helpdesk bot could have given back then, and let Putright compare them with [docs.docker.com](https://docs.docker.com/docker-hub/usage/pulls/) as it stood on 23 December 2026. The people are made up. The pages, and the correction it wrote, are real. Shortened:

> On 10 February 2025 I gave you an answer that is out of date.
>
> **If you are signed in with a free Docker Personal account, your pull rate limit is 200 pulls per 6 hours.**
>
> What changed: The old 40-pulls-per-hour figure and the March 1, 2025 start date are gone; the limit is now stated as 200 pulls per 6 hours for authenticated Personal users.
>
> The page, as it stood on 23 December 2026, says: *"User type: Personal (authenticated). Pull rate limit per 6 hours: 200."*
>
> The page of 21 January 2025 said: *"User type: Personal (authenticated). [...] Pull rate limit per hour: 40."*

A person approves it before anyone receives it. Built for Future AGI Hacks, **Track 04, customer support**. Stack: Python, FastAPI, Pydantic AI, SQLite, Docker, OpenTelemetry, Future AGI.

## The problem, measured

Better answers from today's documentation help the next person who asks. They do nothing for the people who already have the old one.

**112 of 280 real public answers contradict today's page.** 68 of them were right on their day, and then the page changed. 19 were wrong already, and 25 could not be settled from the page of their day. The answers are about the limits and prices of Cloudflare Workers, GitHub Actions, GitLab.com, Fly.io and Supabase. Staff gave 144 of them, other users 125, and bots only 11. An AI agent compared each with the page. 64 of the 112 are clear, 48 borderline.

**It happens to code too.** One real support bot gave 598 answers about LangChain with code. On the last version before 1.0, everything that 467 of them import still existed. On 1.0, that holds for 5. The bot went back to none of the threads whose answers broke.

**Most of these people need no message.** The LangChain threads are old and closed, so Putright would correct all of those answers quietly, and the bot would stop repeating them. Over both libraries we tested, 75 of 733 broken answers would lead to a message.

[The numbers by service and by release](docs/details.md#the-problem-in-numbers). We do not know who still used an old answer, and we do not claim that anyone was harmed.

## How it works

```mermaid
flowchart LR
  P[Past answers] --> L[(Ledger: answer, person, check)]
  C[New release or changed page] --> T[Repeat every check]
  L --> T
  T -- still right --> N[Do nothing]
  T -- moved import --> K[Look up its new home, no AI] --> G
  T -- anything else --> R[Agent reads the source or page] --> G{Gate, no model}
  G -- refused, with the reason --> R
  R -- nothing can be proven --> B[Take the answer back, in fixed words] --> W
  G -- passed --> S[Second model may object] --> W[Tell, or correct quietly]
  W --> H[Operator approves] --> M[The person sees it]
  M -. its proof is the new check .-> L
```

| | Answers with code | Answers without code |
|---|---|---|
| Stands on | The library, in one exact release | Lines of the published page |
| Its check | Its imports exist in that release. For new code: it runs in a sealed container | Those lines are still there |
| The gate refuses | Invented names, hidden errors, lines that never ran, faked parts | A number, unit, rate, plan, day or condition that the lines do not say |

**It works with the bot you already have.** Hand it past answers as a CSV, or let your bot report each answer as it gives it. Putright reads your live pages on a click or every few hours.

## Why it does not make things up

1. **The model proposes, the gate decides.** The gate holds no model. It runs the agent's code, checks a moved import and the calls below it, or compares the answer with the page.
2. **Another maker's model may object.** It can stop an answer and never approve one.
3. **No proof, no new answer.** The old one is then left open for a person, or taken back in words that no model wrote: "I have no better answer. Please do not rely on the old one."
4. **The message shows the lines it stands on, and says what was not checked.**

An agent that did not know the rules of the page gate wrote 60 answers to test it, 36 false and 24 true. First run ([all 60](data/fact-attacks-fresh.json)):

| | False answers stopped | True answers let through |
|---|---|---|
| Gate alone | 24 of 36 | 17 of 24 |
| Second model alone | 35 of 36 | 23 of 24 |
| **Both, as in the product** | **36 of 36** | 17 of 24 |
| For comparison: Future AGI's `groundedness` | 35 of 36 | 24 of 24 |

On this set the second model did more than the rules. We keep both, because each stops something the other lets through. The one false answer that got past the second model, a date turned around, got past `groundedness` too. The gate had stopped it. A refused answer goes back to the agent with the reason, so a true one gets another try. Since that run we removed 6 of the 7 needless refusals.

The gate for code is weaker. An agent that had read its rules planted 94 bad repairs, and it first stopped 17. After we mended it with them it refuses 87. That is a regression test and says little about new attacks.

## Results

The first six rows, except the library calls, were run once, on cases that were held back or came from services we never tuned on. The library calls were counted over all broken answers, and counted again after a review. The files in [`evidence/`](evidence/) hold every outcome, except for the last row, which has no file. [Details](docs/details.md#experiments-including-the-ones-that-failed) names the faults.

| Works | |
|---|---|
| Moved imports, repaired by lookup without AI | 235 of 249 |
| Library calls below a moved import, compared with the new release | 91 of 1,232 refused. Really made, 90 fail for that reason, and 1 stops earlier at a missing package |
| Questions about the pages of a new service | 14 of 16, and 26 of 28 handled as planned after the pages changed |
| False answers about help pages, written to fool it | 36 of 36 stopped, but 7 of 24 true ones as well |

| Weak | |
|---|---|
| Long public answers about two new services | Of 100: 42 handled right, **45 left open for a person**, 8 changed without need, 5 missed. Of the 37 that today's page contradicts it corrected 16 |
| Messages from that run, read by another AI | Of 42: 13 fit to send as they were, 13 with small edits, 16 not. 3 said something the page does not bear out, and 20 could mislead. 25 of the 42 change an answer: of those, 4 fit as they were, 8 with small edits |
| Real answers that were wrong from the start | In two blind runs it noticed 1 of 19, and took 12 as right |
| Code rewritten after a class is removed | 23 of 82 fit to send, say other AI agents that read them. On Ragas, a library held back until the end, it also gave up on 29 of 53, and 28 of those had a way out |

The usual fault in those messages was "out of date" where nothing that matters had changed. Answers with numbers have a rule for this since; the figures are from before it. This is why a person approves every correction.

**How often does it finish without a human?** It writes alone and never sends alone. In the recorded run it read 24 old answers and could not settle 4. 3 were wrong from the start, and it corrected them. Then the lines under 19 of the 24 were gone from Docker's page, among them the 3 it had just corrected. It corrected 11, confirmed 3, and took 5 back. By its rules 8 people get a message about that, and 1 heard earlier that the first answer was wrong. A person approves every one of these, and had to write none.

## Try it

For the judges of Future AGI Hacks. Anybody else needs our permission to run or reuse the code: see [the licence](LICENSE).

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It brings its own Python.

**A recorded run.** No key, no Docker:

```bash
uv sync
uv run putright demo
```

Open the desk link that it prints. Approve a correction, then press "See it as" to read it as the person who asked.

**Live, on Docker's pages of today.** Needs a key. We use Adaption; for another OpenAI-compatible provider change all four lines at the top of `.env`. `OPENAI_API_KEY` is never read.

```bash
cp .env.example .env     # set ADAPTION_API_KEY
uv sync --group evals    # optional: Future AGI's scores next to every repair
uv run putright serve --library docker-hub --answers data/pages/docker-hub/past-answers.csv
```

**Your own service:**

```bash
uv run putright new my-service --name "My service" https://example.com/pricing https://example.com/limits
uv run putright serve --pages my-service --answers past-answers.csv --look-every 6
```

The file needs the columns `question`, `answer` and `date` (2025-02-10), and may have `person` and `open` (yes or no). [An example](data/pages/docker-hub/past-answers.csv). A model (it needs the key too) proposes the words the gate needs, such as the names of your plans. You check them once. Every service and library has a ledger of its own, `putright-NAME.db`.

**Your own bot.** Two calls connect it: one after each answer, one to collect approved corrections. [`examples/your_bot.py`](examples/your_bot.py) is all of it, in 31 lines.

**Our main number, without a key.** Needs Docker:

```bash
uv run putright replay --package langchain --before 0.3.27 --after 1.0.0 --answers data/langchain.jsonl --given-before 2025-10-17
```

Code answers live: `uv run putright serve --library llama-index` (Docker; the first question builds an image). Tests: `uv run pytest --ignore-glob="*lab*"` (those that read the pages need Node.js).

## Future AGI

![Future AGI's dashboard: one correction as a trace, with our check of the numbers and Future AGI's groundedness, both passed](docs/dashboard.jpg)

<details><summary>The same kind of trace on the desk, without an account</summary>

![One repair as a trace: the model calls, the gate, the second model, and the scores of the eval kit](docs/trace.png)

</details>

- **Tracing.** `traceai-openai` and `fi-instrumentation-otel` record the model calls of the agent and of the second model, every lookup, gate decision and contact decision. With `FI_API_KEY` and `FI_SECRET_KEY` they also go to Future AGI's dashboard. **Then customers' questions, old answers, code and new messages are sent there as they are. Nothing is masked.** Without the keys they stay in a local file, and the desk draws them.
- **It found a real fault.** In the traces, our second model gave no opinion on 3 of 3 repairs, because it spent its whole reply on thinking, and so did the second try with twice the room. The desk only said that it had not answered. The trace showed why, and now its thinking is limited ([the spans](evidence/traces-no-opinion.json)).
- **Evals on every repair.** After `uv sync --group evals`, Future AGI's `agent-learning-kit` scores each finished repair. The scores stand on the desk, next to the proof, and in the trace. Does the message quote its proof? Does it name its limits? They inform the operator and decide nothing. Two of the five repeat our own gate and second model, so that their verdicts are in Future AGI too. Two check that every message carries its proof and its limits. `faithfulness` is the kit's own.
- **The evals found a fault too.** In an earlier recording 2 of 14 messages did not say what was not checked. Looking for the cause, we saw that first answers did not say it either. Now all do.
- **Its cloud judges every answer from a page.** `uv run python scripts/future_agi_setup.py` makes two evaluations and a task that runs them on new traces: our own check of the numbers, in plain code, and Future AGI's `groundedness`. The desk shows `groundedness` too.
- **How good is it?** On the 60 answers written to fool our gate, `groundedness` stopped 35 of the 36 false ones and passed all 24 true ones. That is as good as our second model. The one it missed is a price that holds *from* a date, told as *until* that date ([all 180 verdicts, with two more of its evaluations](evidence/cloud-evals.json)).
- **A metric for the kit.** `stands_on_the_page` checks numbers from tables: the right plan, unit and rate. The kit's own `faithfulness` needs an extra language model for that. Without it, it only compares words, and we have not tested it with that model.
- **[TrajectDB](https://github.com/future-agi/trajectdb)** can keep every agent run step by step (`--trajectdb http://127.0.0.1:4318`). A code repair by the agent can then go on from the step before the code was written when you send it back. A page correction starts again with your note.

## Limits

- An import check does not notice a function that kept its name and changed its behaviour. Answers that Putright gave itself get a full run, which does.
- The gates know code and words, not meaning. "It passed" is not "it is what you needed", so a person approves every correction. First answers go out without a person, and only if they pass.
- For your own past answers, your helpdesk or your bot sends the approved corrections. Putright hands them over.
- Nothing is ever posted to GitHub, and the people in the public history are never contacted.

[Details](docs/details.md): every experiment, and what failed. [Data sources and licences](data/README.md). [Running it on a server](deploy/README.md).

**Licence.** People may read this code to understand it and learn from it. AI agents may read it to understand it and to teach a person. Nobody, person or AI agent, may use the code or the algorithms, or repackage them. The judges of Future AGI Hacks may run it. The code is public, but it is not open source: [the terms](LICENSE). The published pages in `data/` keep the licences of their owners.
