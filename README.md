<h1><picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg"><img src="docs/logo.svg" alt="Putright" height="76"></picture></h1>

**When your docs change, Putright corrects the answers your support bot already gave.**

A bot that reads today's page helps the next person. Whoever asked last month still has the old answer. Putright tests every past answer against the new page or software release, corrects the ones that broke, and drafts a letter to the people who still need it. A person approves, and your helpdesk sends.

**[Watch a recorded run](https://putright.vercel.app/watch?play)** (one minute) · **[Approve a letter yourself](https://putright.vercel.app/desk)** · [Video ⟦2:20⟧](⟦video⟧) · [Run it](#run-it) · [Benchmarks](docs/benchmarks.md)

![⟦alt⟧](docs/loop.gif)

**Future AGI Hacks 2026, Track 04, customer support.** Python, FastAPI, Pydantic AI, SQLite, OpenTelemetry, Future AGI, Docker for code. DeepSeek writes, GLM checks.

## A real case

In the public forum of Railway, a hosting service, the support bot told people in at least 16 threads that the free plan includes $1 of usage a month ([one of them](https://station.railway.com/questions/free-plan-availability-after-trial-and-p-1f1c243e)). The price page [said so then](https://web.archive.org/web/20261201202342/https://railway.com/pricing). Since 2 December 2026 it [says $5](https://web.archive.org/web/20261202191712/https://railway.com/pricing), and on 25 December none of those threads had been corrected. The bot was right on its day, and on 15 December it [told somebody else $5](https://station.railway.com/questions/trial-volume-preservation-and-reversible-f4a1e043). The people from before still read $1. [All 16 threads](evidence/real-bot-answers.json)

## One answer from the recorded run

![One made-up answer through four versions of Docker's page in 2025. 21 January: 40 pulls an hour, and the answer is right. 22 February: corrected to 100 an hour. 27 March: two pages disagree, so nobody is told anything. 2 April: a person approves a letter that says 200 per 6 hours.](docs/how.png)

The letter of 2 April:

> ⟦the letter of 2 April⟧

Docker's pages of [21 January](https://github.com/docker/docs/commit/cd6b6e66f), [22 February](https://github.com/docker/docs/commit/d9eb2332f), [27 March](https://github.com/docker/docs/commit/17c998c2d) and [2 April](https://github.com/docker/docs/commit/477ecdaace) are real. The 24 customers and their old answers are made up. Docker announced the hourly limits and [never applied them](https://www.docker.com/blog/revisiting-docker-hub-policies-prioritizing-developer-experience/).

## Where to look

| What is judged | Where you see it |
|---|---|
| **Real problem** | [A real bot's answers](#a-real-case), and [who needs this](#who-needs-this) |
| **Works live** | [A recorded run](https://putright.vercel.app/watch), and [the same live](#run-it) |
| **Doesn't hallucinate** | [Four checks](#how-it-avoids-making-things-up), the first in plain code |
| **Agent design** | [Tools, memory, planning, human approval](#the-agent) |
| **Future AGI** | [Traces, scores, and a check that can stop an answer](#future-agi) |

## The two questions of Track 04

**How often does it resolve the issue without a human?** On a service it had never seen, [14 of 16 new questions](evidence/pages-cloudflare-workers-first.json) ended right: 12 answered, 2 rightly declined. Of the 24 old answers in the recorded run, ⟦rates⟧. Our rules were mended with those 24 in view, so that is no forecast.

New answers leave at once if every check passes, because somebody is waiting. A correction waits for one click, because a second wrong letter is worse than a late one.

**What happens when it doesn't know the answer?** It says so, in a sentence no model wrote. A person gets the question with what the agent looked up, and their reply appears on the customer's page. If two of your pages disagree, nobody gets an answer until a person has seen both lines. If a page has dropped the subject, the old answer is taken back.

## How it avoids making things up

![Plain code stops a draft that says 200 images per hour, because Docker's page says 200 per 6 hours. The next draft has the right period and goes on to a second model, Future AGI and a person.](docs/checks.png)

The agent never decides that its own answer is right. Each of these can stop it:

- **Plain code** compares every amount, with its unit, period, plan and date, with the lines the answer cites. Repaired code is checked against the exact release.
- **A second model** from another maker looks for a wrong meaning or a missing condition. If it is silent, no answer from a page leaves.
- **Future AGI's `groundedness`** reads the answer beside the page, if its keys are set.
- **A person** approves every correction.

## The agent

- **Tools.** Search the pages, read around a line. For code: search a release, read its source, add a package, run the result in a container without network or keys.
- **Memory.** A ledger of every answer and what became of it. For answers from pages, the agent sees what a person decided in similar cases. ⟦lessons⟧
- **Planning.** Before it writes about a page, it names up to four points its answer has to settle. Plain code holds the draft against that list, and sends it back once if a point is missing or given up too early.
- **Human approval.** On a page for your team, the desk, a person approves, rewords, declines or writes the answer. One click covers everybody who got the same answer. An old answer that is still true closes itself.

The rest is plain code on purpose: testing stored answers, looking up moved Python imports, deciding who is told.

## Future AGI

![⟦dashboard alt⟧](docs/dashboard.jpg)

- **Traces** of every model call, lookup, refusal and decision, through `traceai-openai` and `fi-instrumentation-otel`.
- **A check that counts.** If `groundedness` says no, the agent gets the reason and one more try. Then a person decides. On [60 test answers](docs/benchmarks.md#1-false-answers-about-pages) it was as good as our second model.
- **Scores** for every correction from a page, on the desk and in the trace.
- **It found a bug.** On 3 of 3 repairs our second model gave no opinion. [The traces](evidence/traces-no-opinion.json), written by Future AGI's tracer to a file here, showed why: it had spent its whole reply on thinking. We limited that.

## Who needs this

Teams whose support bot answers from pages that change: prices, limits, plans. One more contact costs a US support centre about [$5.84 by web chat or $7.20 by phone](https://assets.ujet.cx/resource-center-pdfs/US_CC_DMG_2026_UJET.pdf).

Answers with code go out of date too: later releases broke 271 of the 1,179 answers with LlamaIndex code that one support bot had given on GitHub. So do people's answers. Today's pages [contradict 112 of 280](docs/benchmarks.md#13-how-often-answers-go-out-of-date) public answers about prices and limits, in the judgement of an AI agent. 68 of them were right on their day, none of these from a bot.

## What we measured

| | |
|---:|---|
| **⟦blind⟧** | false answers stopped, in a newer set written without sight of the rules |
| **36 of 36** | false answers stopped in the first such set, and [how many true ones passed](docs/benchmarks.md#1-false-answers-about-pages) |
| **⟦real bot test⟧** | outdated answers found among those of [real support bots](docs/benchmarks.md#14-real-answers-of-support-bots) |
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

<details><summary><b>Live, with a model</b> (⟦minutes⟧)</summary>

Copy `.env.example` to `.env` and set `ADAPTION_API_KEY`, or all four provider lines for another OpenAI-compatible service. With `FI_API_KEY` and `FI_SECRET_KEY` the run appears in Future AGI.

```
uv run putright serve --short
```

1. Open the desk link it prints. Three made-up answers are read against Docker's page of 21 January 2025.
2. Choose 22 February in the line of days, and press **Load it and test every answer again**.
3. Open a card and approve it. Then do the same with 27 March and 2 April.

</details>

<details><summary><b>Your own pages and your own bot</b></summary>

```
uv run putright new my-service --name "Docker Hub" https://docs.docker.com/docker-hub/usage/pulls/
uv run putright serve --pages my-service --answers data/pages/docker-hub/past-answers.csv --look-every 6
```

Put in your own addresses, and a file with the columns `question`, `answer` and `date`, or [an export](docs/details.md#old-answers-from-a-file) of Zendesk, GitHub or Slack. A live bot needs [three calls](examples/your_bot.py).

</details>

<details><summary><b>Tests</b></summary>

```
uv run pytest --ignore-glob="*lab*"
```

They need Node.js, no key. [Four more files](.github/workflows/tests.yml) need Docker.

</details>

## Who else does this

Going back to old answers is not our idea alone. [Recall Notice](https://github.com/aravind-dumpeti/recall-notice) and [Recall](https://github.com/nicolaj0/recall-relate) do it for answers their own assistant gave, [AsOf](https://github.com/JustJay7/asof) for answers it checked before they went out, [ReplyProof](https://github.com/Dinesh431786/replyproof) and [Retract](https://github.com/rahulgunwanistudy-2005/Retract) for replies in Jira. In all five a person approves each correction. Intercom's [Fin Operator](https://www.intercom.com/help/en/articles/14804318-use-fin-operator-for-incident-detection-and-response) drafts a message to customers hit by an incident. Putright starts from the past answers of a bot you already run, and it also tests answers with code against a library's new release.

## Good to know

It works in English. Other languages go to a person. Questions and answers go to your model provider and, with its keys, to Future AGI. E-mail addresses, phone numbers, account numbers and keys are hidden first, names are not.

[Details](docs/details.md) · [Fact sheet](docs/fact-sheet.md) · [Build log](docs/build-log.md) · [The review that shaped this version](docs/judge-review.md)

Made by Junaid, team Crashout. The organisers, mentors and judges may run it. Everybody may read it, but it is not open source: [licence](LICENSE).
