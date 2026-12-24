<h1><picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg"><img src="docs/logo.svg" alt="Putright" height="76"></picture></h1>

**When your docs change, Putright corrects the answers your support bot already gave.**

A bot that reads today's page helps the next person. Whoever asked last month still has the old answer. Putright tests every past answer against the new page or software release, corrects the ones that broke, and drafts a short letter to the people who still need it. A person approves, and your helpdesk sends.

**[Watch a recorded run](https://putright.vercel.app/watch?play)** (one minute) · **[Approve a letter yourself](https://putright.vercel.app/desk)** · [Video ⟦2:20⟧](⟦video⟧) · [Run it](#run-it) · [Benchmarks](docs/benchmarks.md)

![⟦alt⟧](docs/loop.gif)

**Future AGI Hacks 2026, Track 04, customer support.** Python, FastAPI, Pydantic AI, SQLite, OpenTelemetry, Future AGI, Docker for code. DeepSeek writes, GLM checks.

## One real case

How often can I pull with a free account? In early 2025 Docker's pages changed their answer three times in ten weeks.

| Docker's pages of | They said | In our recorded run |
|---|---|---|
| [21 January](https://github.com/docker/docs/commit/cd6b6e66f) | 40 pulls per hour, from 1 March | A customer had been told 40 |
| [22 February](https://github.com/docker/docs/commit/d9eb2332f) | 100 pulls per hour, from 1 April | Putright corrected it to 100 |
| [27 March](https://github.com/docker/docs/commit/17c998c2d) | 200 per 6 hours on one page, 100 on another | It told nobody and showed a person both lines |
| [2 April](https://github.com/docker/docs/commit/477ecdaace) | 200 pulls per 6 hours | It drafted this letter |

> ⟦the letter of 2 April⟧

The pages are real, the 24 customers and their old answers are made up. Docker announced the hourly limits but [never applied them](https://www.docker.com/blog/revisiting-docker-hub-policies-prioritizing-developer-experience/).

## Where to look

| What is judged | Where you see it |
|---|---|
| **Real problem** | Today's pages contradict 112 of 280 public answers about prices and limits. [Who needs this](#who-needs-this) |
| **Works live** | [A recorded run](https://putright.vercel.app/watch), and [the same live](#run-it) |
| **Doesn't hallucinate** | [Four checks](#how-it-avoids-making-things-up), the first in plain code |
| **Agent design** | [Tools, memory, planning, human approval](#the-agent) |
| **Future AGI** | [Traces, scores, and a check that can stop an answer](#future-agi) |

## The two questions of Track 04

**How often does it resolve the issue without a human?** On a service it had never seen, it handled [14 of 16 new questions](evidence/pages-cloudflare-workers-first.json) right by itself, 2 by declining. Of the old answers in the recorded run, ⟦rates⟧. New answers leave at once if every check passes, corrections wait for a click.

**What happens when it doesn't know the answer?** It says so, in a sentence no model wrote. A person gets the question with what the agent looked up, and their reply appears on the customer's page. If two of your pages disagree, nobody gets an answer until a person has seen both lines. If a page has dropped the subject, the old answer is taken back.

## How it works

![Five steps: keep every answer with what it stands on, test it again when the page changes, repair it, check the repair, put it right](docs/how.png)

When a page or a release changes, plain code tests every stored answer again. The agent repairs what broke. Moved Python imports are looked up without a model. One click approves a correction for everybody who was told the same.

Past answers come from a CSV or JSON file, or an export of Zendesk, GitHub or Slack ([what we tested](docs/details.md#old-answers-from-a-file)). A live bot needs [three calls](examples/your_bot.py).

## How it avoids making things up

The agent never decides that its own answer is right. Each of these can stop it:

- **Plain code** compares every amount, with its unit, period, plan and date, with the lines the answer cites. Repaired code is checked against the exact release.
- **A second model** from another maker looks for a wrong meaning or a missing condition. If it is silent, no answer from a page leaves.
- **Future AGI's `groundedness`** reads the answer beside the page, if its keys are set.
- **A person** approves every correction.

## The agent

- **Tools.** Search the pages and read around a line. For code: search a release, read its source, add a package, and run the result in a container without network or keys.
- **Memory.** A ledger of every answer and what became of it. For answers from pages, the agent sees what a person decided in similar cases. ⟦lessons⟧
- **Planning.** ⟦plan⟧ It chooses what to look up, reads each refusal and tries again, within fixed limits.
- **Human approval.** A person approves, rewords, declines or writes the answer. An old answer that is still true closes itself.

## Future AGI

![⟦dashboard alt⟧](docs/dashboard.jpg)

- **Traces** of every model call, lookup, refusal and decision, through `traceai-openai` and `fi-instrumentation-otel`.
- **A check that counts.** If `groundedness` says no, the agent gets the reason and one more try. Then a person decides. On [60 test answers](docs/benchmarks.md#1-false-answers-about-pages) it was as good as our second model.
- **Scores** for every correction from a page, on the desk and in the trace.
- **It found a bug.** On 3 of 3 repairs our second model gave no opinion. [The traces](evidence/traces-no-opinion.json) showed why: it had spent its whole reply on thinking. Fixed.

## Who needs this

Teams whose support bot answers from pages that change. A tribunal ordered Air Canada to pay a customer [CA$812.02](https://www.dww.com/articles/bc-tribunal-finds-air-canada-liable-for-inaccurate-advice-given-by-website-chatbot) after its chatbot had contradicted the airline's policy page. One more contact costs a US support centre about [$5.84 by web chat or $7.20 by phone](https://assets.ujet.cx/resource-center-pdfs/US_CC_DMG_2026_UJET.pdf).

Of the 112 public answers that today's pages contradict, 68 were right on their day, none of them from a bot. An AI agent [judged them](docs/benchmarks.md#13-how-often-answers-go-out-of-date). Later releases broke 271 of the 1,179 answers with LlamaIndex code that one support bot had given on GitHub.

## What we measured

| | |
|---:|---|
| **⟦blind⟧** | false answers stopped, in a newer set written without sight of the rules |
| **36 of 36** | false answers stopped, in the first blind run ([with the true ones](docs/benchmarks.md#1-false-answers-about-pages)) |
| **⟦baseline⟧** | outdated answers found, against one plain request to a model |
| **26 of 28** | outcomes as written down beforehand, on [a service it had never seen](docs/benchmarks.md#4-a-service-it-had-never-seen) |
| **203 of 249** | code answers with a removed import repaired [by lookup](docs/benchmarks.md#5-code-repaired-by-lookup), without AI |
| **⟦n⟧** | automated tests |

**[Where it is weak, and every other result](docs/benchmarks.md#3-real-public-answers-the-weakest-result)**

## Run it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which brings its own Python. The recorded run opens in your browser, without a key or Docker.

```
git clone https://github.com/Junaid2-7777/putright
cd putright
uv run putright demo
```

<details><summary><b>Live, with a model</b></summary>

Copy `.env.example` to `.env` and set `ADAPTION_API_KEY`, or all four provider lines for another OpenAI-compatible service. With `FI_API_KEY` and `FI_SECRET_KEY` the run appears in Future AGI.

```
uv run putright serve --library docker-hub --answers data/pages/docker-hub/past-answers.csv --from 2025.1.21
```

Open the desk link it prints. When the 24 answers are read, choose 22 February 2025 and press **Load it and test every answer again**. This took us ⟦minutes⟧.

</details>

<details><summary><b>Your own pages and your own bot</b></summary>

```
uv run putright new my-service --name "Docker Hub" https://docs.docker.com/docker-hub/usage/pulls/
uv run putright serve --pages my-service --answers data/pages/docker-hub/past-answers.csv --look-every 6
```

Put in your own addresses, and a file with the columns `question`, `answer` and `date`.

</details>

<details><summary><b>Tests</b></summary>

```
uv run pytest --ignore-glob="*lab*"
```

They need Node.js, no key. [Four more files](.github/workflows/tests.yml) need Docker.

</details>

## Good to know

It works in English. Other languages go to a person. Questions and answers go to your model provider and, with its keys, to Future AGI. E-mail addresses, phone numbers, account numbers and keys are hidden first, names are not.

[Details](docs/details.md) · [Fact sheet](docs/fact-sheet.md) · [Build log](docs/build-log.md) · [The review that shaped this version](docs/judge-review.md)

Made by Junaid, team Crashout. The code is public to read and judge, but not open source: [licence](LICENSE).
