# Putright

**A support bot gives an answer. Later the product changes, and the answer is wrong. Putright finds everyone who still holds it, and puts it right.**

![Seventeen seconds of the recorded run: the page changed, a person approves a correction, and the one who asked reads it](docs/loop.gif)

In January 2025 Docker's page said 40 image pulls an hour for a free account. Today it says something else. We wrote 24 answers that a helpdesk bot could have given back then, and let Putright read [docs.docker.com](https://docs.docker.com/docker-hub/usage/pulls/) on 23 December 2026. The people are made up. The pages, and the correction it wrote, are real:

> On 10 February 2025 I gave you an answer that is out of date.
>
> **Signed in with a free Docker Personal account, you can pull up to 200 images per 6 hours, subject to fair use.**
>
> What changed: The old 40-pulls-per-hour figure is gone; the current limit is 200 pulls per 6 hours.
>
> The page, as it stood on 23 December 2026, says: *"User type: Personal (authenticated). Pull rate limit per 6 hours: 200."*

A person approves it before anyone receives it. Built for Future AGI Hacks, **Track 04, customer support**. Stack: Python, FastAPI, Pydantic AI, SQLite, Docker, OpenTelemetry, Future AGI.

## The problem, measured

Better answers from today's documentation help the next person who asks. They do nothing for the people who already have the old one.

**How often does that happen?** We collected 180 answers that people and bots had given in public about the limits and prices of three services. An agent looked up what each page said on the day of the answer, and what it says now.

| | Cloudflare Workers | GitHub Actions | GitLab.com | Together |
|---|---|---|---|---|
| Public answers | 80 | 60 | 40 | 180 |
| Today's page contradicts | 43 | 17 | 15 | **75** |

The same thing happens to code: a release removes a name, and every old answer that uses it stops working. We took what one real support bot told people on GitHub and tested it against the releases that followed.

| | LlamaIndex | LangChain |
|---|---|---|
| Past answers we could test | 1,179 | 598 |
| Broken by a later release | **271**, given to 174 people | **462**, given to 315 people |
| Threads the bot went back to | at most 1 of 228 | 0 of 392 |

"Broken" means the code imports a name that the release removed. We do not know who still used it, and we do not claim that anyone was harmed.

**Putright would not message all of them.** A thread that was closed two years ago needs no new message, so by its own rules 75 of these 733 answers lead to one, to 51 people. The others are corrected quietly, so the bot does not repeat them.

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
  G -- passed --> S[Second model may object] --> W[Rules: tell, or correct quietly]
  W --> H[Operator approves] --> M[The person sees it]
  M -. its proof is the new check .-> L
```

| | Answers with code | Answers without code |
|---|---|---|
| Stands on | The library, in one exact release | Lines of the published page |
| Its check | The code runs in a sealed container | Those lines are still there |
| The gate refuses | Invented names, hidden errors, lines that never ran, faked parts | A number, unit, rate, plan, day or condition that the lines do not say |

**It works with the bot you already have.** Hand it past answers as a CSV, or let your bot report each answer as it gives it. Putright reads your live pages on a click or every few hours.

## Why it does not make things up

1. **The model proposes, the gate decides.** The gate holds no model. It runs the code, or compares the answer with the page.
2. **Another maker's model may object.** It can stop an answer and never approve one.
3. **No proof, no answer.** The old answer is then taken back in words that no model wrote: "Please do not rely on the old one. I have no better answer."
4. **The message shows the lines it stands on, and says what was not checked.**

We had both gates attacked by an agent that did not know their rules, and we publish every attempt. First run, on attempts nobody had seen:

| | False answers stopped | True answers let through |
|---|---|---|
| Gate alone | 24 of 36 | 17 of 24 |
| Second model alone | 35 of 36 | 23 of 24 |
| **Both, as in the product** | **36 of 36** | 17 of 24 |

On this set the second model did more than the rules. We keep both, because each stops something the other lets through. A refused answer goes back to the agent with the reason, so a true one gets another try. Since that run we removed 6 of the 7 needless refusals.

The gate for code first stopped only 17 of 94 bad repairs. We used the attacks to mend it. It now refuses 87, lets 6 through with the weak spot named in the message, and lets 1 through. It also refuses 7 of 37 good ones. That is a regression test, not an estimate for attacks nobody has thought of.

## Results

Answers and pages held back until the test, each run once. Every wrong outcome is in [details](docs/details.md).

| | |
|---|---|
| Moved imports repaired by lookup, no AI | 73 of 78 (LlamaIndex), 162 of 171 (LangChain) |
| Code the lookup cannot repair | The agent's code passes the gate in 12 of 13. The same model alone 10 of 13, and it cannot say which 3 failed |
| Questions on Cloudflare's pages, a service we never tuned on | 14 of 16 right. After the pages changed, 26 of 28 handled as we had written down before the run |
| Old helpdesk answers there: right, wrong or not settled? | 13 of 20 as written down before the run, 7 left "not settled". **No right answer called wrong, no wrong one called right**, but it caught only 1 of the 3 wrong ones |

13 and 20 cases are few, so we claim no lead over a strong model.

**The weak part is rewriting code after a class is removed.** Passing the gate means that it runs. Another AI read 58 such repairs as a support engineer would: 15 were fit to send, 29 weak, 14 unfit. Moved imports and page answers are the strong part, and the desk marks the rest for a careful look.

**How often does it finish without a human?** It writes alone and never sends alone. In the recorded run it read 24 old answers. For 5 of them no line of the page settled whether they were right, so a person has to look. 3 were wrong from the start, and it corrected them. Then Docker's page of today broke 18: it corrected 8, confirmed 2 that were only reworded, and took 8 back because the page no longer says. A person approves all of these, and had to write none.

## Try it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It brings its own Python.

**A recorded run.** No key, no Docker:

```bash
uv sync
uv run putright demo
```

Open the desk link that it prints. Approve a correction, then press "See it as" to read it as the person who asked.

**Live, on Docker's pages of today.** Needs a key for an OpenAI-compatible provider:

```bash
cp .env.example .env     # add your key
uv run putright serve --library docker-hub --answers data/pages/docker-hub/past-answers.csv
```

**Your own service:**

```bash
uv run putright new my-service --name "My service" https://example.com/pricing https://example.com/limits
uv run putright serve --pages my-service --answers past-answers.csv --look-every 6
```

A model proposes the words the gate needs, such as the names of your plans. You check them once.

**Your own bot.** Two calls connect it: one after each answer, one to collect approved corrections. [`examples/your_bot.py`](examples/your_bot.py) is all of it, in 27 lines.

**Our main number, without a key.** Needs Docker:

```bash
uv run putright replay --package langchain --before 0.3.27 --after 1.0.0 --answers data/langchain.jsonl --given-before 2025-10-17
```

Code answers live: `uv run putright serve --library llama-index` (Docker; the first question builds an image). Tests: `uv run pytest --ignore-glob="*lab*"`.

## Future AGI

- **Tracing.** `traceai-openai` and `fi-instrumentation-otel` record every model call, lookup, gate decision and contact decision. With `FI_API_KEY` and `FI_SECRET_KEY` the spans go to the dashboard. Without them the same spans stay in a local file, and the desk draws them.
- **It found a real fault.** In the traces, our second model gave no opinion on 3 of 3 repairs, because it spent its whole reply on thinking. The desk had shown nothing wrong. Now it gets a limit on thinking and one more try.
- **Evals on every repair.** After `uv sync --group evals`, Future AGI's `agent-learning-kit` scores each finished repair. The scores stand on the desk, next to the proof, and in the trace. Does the message quote its proof? Does it name its limits? Does the answer stand on the page? They inform the operator and decide nothing.
- **They found a fault too.** In an earlier recording 2 of 14 messages did not say what was not checked, and nor did any first answer. Now they all do.
- **A metric for the kit.** `stands_on_the_page` checks numbers from tables: the right plan, unit and rate. The kit's own `faithfulness` needs an extra language model for that. Without it, it compares words, and let 15 of the 36 false answers above pass. We have not tested it with that model.
- **[TrajectDB](https://github.com/future-agi/trajectdb)** can keep every agent run step by step (`--trajectdb http://127.0.0.1:4318`). A repair that you send back goes on from the step before the code was written, instead of from the start.

## Limits

- An import check does not notice a function that kept its name and changed its behaviour. Answers that Putright gave itself get a full run, which does.
- The gates know code and words, not meaning. "It passed" is not "it is what you needed", so a person approves.
- For your own past answers, your helpdesk or your bot sends the approved corrections. Putright hands them over.
- Nothing is ever posted to GitHub, and the people in the public history are never contacted.

[Details](docs/details.md): every experiment, and what failed. [Data sources and licences](data/README.md). [Running it on a server](deploy/README.md).
