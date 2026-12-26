<h1><picture><source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg"><img src="docs/logo.svg" alt="Putright" height="76"></picture></h1>

**When your docs change, Putright corrects the answers your support bot already gave.**

For teams whose bot answers from pages that change: prices, limits, plans. Putright tests every past answer against the new page or software release, corrects the ones that broke, and drafts a letter to the people who still need it. A person approves, and your helpdesk sends.

**[Watch a recorded run](https://putright.vercel.app/watch?play)** (one minute) · **[Approve a letter yourself](https://putright.vercel.app/desk)** · **[Try to fool the first check](https://putright.vercel.app/try)** (live, in your browser) · **[The film](https://putright.vercel.app/#film)** (2:55) · [Slides](docs/slides.pdf) · [Run it](#run-it) · [Benchmarks](docs/benchmarks.md)

## A real case

In Railway's public forum the support bot told people in at least 16 threads that the free plan includes $1 of usage a month ([one of them](https://station.railway.com/questions/free-plan-availability-after-trial-and-p-1f1c243e)). The price page [said so then](https://web.archive.org/web/20261201202342/https://railway.com/pricing). Since 2 December 2026 it [says $5](https://web.archive.org/web/20261202191712/https://railway.com/pricing), and on 25 December none of those threads had been corrected.

The bot was right on its day, and on 15 December it [told somebody else $5](https://station.railway.com/questions/trial-volume-preservation-and-reversible-f4a1e043). The people from before still read $1. Whoever left because that was too little does not know that it is five times as much now. The same bot told three others that an idle service falls asleep after 10 minutes, and since about the end of August the page says 5 to 10.

**We ran Putright over these 16 answers, and all 16 got the $5.** 10 of these corrections would go out as a letter, and 6 are made quietly. One of the letters begins like this:

> On 9 October 2026 I told you, in part: "You get $1 of usage credit each month" That is out of date, and I am sorry.
>
> On the Free plan you now get $5 of resource usage each month, not $1. That $5 resets every billing cycle and does not roll over.

Railway does not use Putright, and nothing was sent. We only read the forum. [All 16 threads](evidence/real-bot-answers.json) are listed, and so is [what became of each answer](evidence/real-bot-railway-2026-12-26.json). [What a reader made of the letters](docs/benchmarks.md#14-real-answers-of-support-bots) stands in the benchmarks.

![Twenty seconds of a recorded run: two old figures are struck out, three checks read the correction, a person approves it, and the customer reads the letter](docs/loop.gif)

**Future AGI Hacks 2026, Track 04, customer support.** Python, FastAPI, Pydantic AI, SQLite, OpenTelemetry, Future AGI, Docker for code. DeepSeek writes, GLM checks.

## One answer from the recorded run

![One made-up answer through four versions of Docker's page in 2025. 21 January: 40 pulls an hour, and the answer is right. 22 February: corrected to 100 an hour. 27 March: two pages disagree, so nobody is told anything. 2 April: a person approves a letter that says 200 per 6 hours.](docs/how.png)

The letter of 2 April:

> On 10 February 2025 I answered you. My correction said: "From April 1, 2025, you can pull 100 images per hour when you are signed in with a free Docker Personal account." That is out of date, and I am sorry.
>
> When you're signed in with a free Docker Personal account, you can pull 200 images per 6 hours.

A letter gives the new answer, and quotes the line of the page that decides it.

Docker's pages of [21 January](https://github.com/docker/docs/commit/cd6b6e66f), [22 February](https://github.com/docker/docs/commit/d9eb2332f), [27 March](https://github.com/docker/docs/commit/17c998c2d) and [2 April](https://github.com/docker/docs/commit/477ecdaace) are real. The 24 customers and their old answers are made up. Docker announced the hourly limits and [never applied them](https://www.docker.com/blog/revisiting-docker-hub-policies-prioritizing-developer-experience/).

## Where to look

| What is judged | Where you see it |
|---|---|
| **Real problem** | [A real bot's answers](#a-real-case), and [who needs this](#who-needs-this) |
| **Works live** | [Try to fool the first check](https://putright.vercel.app/try), live in your browser. [The film](https://putright.vercel.app/#film) shows a live run on Docker's pages of today, and you can [run it yourself](#run-it) |
| **Doesn't hallucinate** | [Three checks](#how-it-avoids-making-things-up), the first in plain code, and then a person |
| **Agent design** | [Tools, memory, planning, human approval](#the-agent) |
| **Future AGI** | [Traces, scores, and a check that can stop an answer](#future-agi) |

## The two questions of Track 04

**How often does it resolve the issue without a human?** On a service it had never seen, [14 of 16 new questions](evidence/pages-cloudflare-workers-first.json) ended right: 12 answered, 2 rightly declined, one of them for a person to settle. Of the 24 old answers in the recorded run, 9 were still true and closed without anybody, 12 were corrected or taken back, and 3 went to a person. No letter leaves without a click. A script gave it for the pages of January and February, and 8 corrections still wait for yours on [the desk](https://putright.vercel.app/desk). Our rules were mended with those 24 in view, so that is no forecast.

A new answer leaves at once if every check passes, because somebody is waiting. A correction waits for one click, because a second wrong answer is worse than a late one.

**What happens when it doesn't know the answer?** It says so, in a sentence no model wrote. A person gets the question with what the agent looked up, and their reply appears on the customer's page. If two of your pages disagree, nobody gets an answer until a person has seen both lines. If a page has dropped the subject, the old answer is taken back.

## How it avoids making things up

![A drawn example, with both drafts written for it. Plain code stops a draft that says 200 images per hour, because Docker's page says 200 per 6 hours. The next draft has the right period and goes on to a second model, Future AGI and a person.](docs/checks.png)

The agent never decides that its own answer is right. Each of these can stop it:

- **Plain code** compares every amount, with its unit, period, plan and date, with the lines the answer cites. Repaired code is checked against the exact release. It also looks for sentences that ask the customer for something, make a promise or name a strange address, because [somebody may try to steer the bot](docs/benchmarks.md#9-people-who-try-to-steer-it). [The rules, with examples](docs/gate.md)
- **A second model** from another maker looks for a wrong meaning or a missing condition. If it is silent, no answer from a page leaves.
- **Future AGI's `groundedness`** reads the answer beside the page, if its keys are set and its limit is not used up.
- **A person** approves every correction.

## The agent

- **Tools.** It searches the pages and reads around a line. For code it searches a release, reads its source, adds a package, and runs the result in a container without network or keys. Rewritten code is a draft for a person to finish.
- **Memory.** A ledger keeps every answer and what became of it. For an answer from a page, the agent sees what a person decided in similar cases. With that in view its first try was what the desk wanted in **17 of 18** test cases, and without it in 11 ([the test](docs/benchmarks.md#11-does-it-learn), [every case](evidence/lessons-2026-12-26.json)).
- **Planning.** Before it writes about a page, it names up to four points its answer has to settle. Plain code holds the draft against that list, and sends it back once if a point is missing or given up too early.
- **Human approval.** On the desk, a page for your team, a person approves, rewords, declines or writes the answer. One click covers everybody who got the same answer to the same question, and corrections that message nobody can be approved together. An old answer that is still true closes itself.
- **Limits.** After an outage it tries again by itself, up to three times. If one change leaves it more than 200 different answers to correct, it asks before it goes on.

The agent finds and writes. Testing stored answers, looking up moved Python imports and the rules for who is told are plain code, because they have to come out the same every time. One thing the rules may get from the second model: whether a change matters to this person.

<details><summary><b>One real run</b></summary>

A run of 25 December 2026, on a made-up question about real Cloudflare pages: "Can I use Durable Objects on the Workers Free plan?" We picked it because Future AGI stopped a draft in it. The run behind the letter of 2 April [can be watched](https://putright.vercel.app/watch).

1. **The plan.** The agent names three points: whether the free plan has it, with which kind of storage, and what else limits it there.
2. **The lookups.** Two searches and four reads.
3. **Draft 1.** Plain code refuses it. The sentence on what changed says "Paid-only", and the page has no plan of that name.
4. **Draft 2.** Plain code and the second model pass it. Future AGI refuses it, because it lets some free accounts use a storage type that Cloudflare gives only to paid ones.
5. **Draft 3.** It leaves that out and passes all three. A person has the last word.

[Every step, with the three drafts](evidence/trace-future-agi-objected.json)

</details>

## Future AGI

![One run of 24 December 2026 in Future AGI's dashboard. On the left its steps, with the lines looked up and the agent's searches. On the right two scores of 100%: the numbers stand on the page, and the answer is grounded, with the reason.](docs/dashboard.jpg)

- **It has stopped what our own checks let through.** A draft let some free accounts use a storage type that Cloudflare gives only to paid ones. Plain code and our second model had passed it. `groundedness` refused it, and the next draft left it out ([the run, step by step](evidence/trace-future-agi-objected.json)). In the first runs over 129 real answers it refused 14 drafts that both had passed, [4 of them rightly](docs/benchmarks.md#14-real-answers-of-support-bots).
- **A check that counts.** If it says no, the agent gets the reason and one more try. If it has had that try already, a person decides. On [three blind sets](docs/benchmarks.md#1-false-answers-about-pages) it stopped 138 of 146 false answers and passed 113 of 114 true ones. Our second model stopped 141 and passed 106 to 109.
- **Watch it stop a draft.** [Open this card](https://putright.vercel.app/desk#past-513d7728b27e), press “It is wrong” and choose the note. Plain code and the second model pass a draft that does not say when the limit resets. Future AGI refuses it, and the last draft says that the pages give no clock time. Every step stays there under “Everything it did”.
- **Traces** of every model call, lookup and refusal, through `traceai-openai` and `fi-instrumentation-otel`.
- **Scores** on the desk and in the trace, for every correction from a page that its check has read. Where its free limit was used up, the card says so.
- **It found a bug.** On 3 repairs of code that ran together our second model gave no opinion. [The traces](evidence/traces-no-opinion.json), written by Future AGI's tracer to a file here, showed why: it had spent its whole reply on thinking. We limited that.

## Who needs this

Whoever runs customer support for a bot that states prices, limits, deadlines or what a plan covers. Once the page is updated, the bot gives the new answer, and the people who got the old one do not hear of it by themselves. In 228 public threads where a release of LlamaIndex had broken a bot's answer, the bot went back to correct it in 1, and a person did in 3 ([every release](evidence/went-back.json)).

Answers with code go out of date too: later releases broke 733 of 1,777 answers with code that one support bot had given on GitHub about LlamaIndex and LangChain. Of these, 75 were recent or open enough for a letter. The rest are corrected quietly, so the bot stops repeating them. So do answers by people: an AI agent found that today's pages [contradict 112 of 280](docs/benchmarks.md#13-how-often-answers-go-out-of-date) public ones about prices and limits, nearly all by staff and other users. Of the 112, 68 were right on their day.

**How many there are.** We drew 488 threads about prices and limits at random from Railway's forum. In 31 the bot had stated such a value, so there should be [about 260](docs/benchmarks.md#13-how-often-answers-go-out-of-date) in all. A person cannot go back over them after every change of a page. What an outdated answer costs nobody has measured. We found [cases that come close](docs/details.md#cost).

**Why not simply announce the change?** An announcement reaches everybody and tells nobody that their own answer was wrong. Putright writes only to those whose answer broke and who may still act on it. It corrects the others quietly, because an apology for something that nobody had noticed [can cost trust](https://doi.org/10.1093/jcr/ucaf064).

## What we measured

| | |
|---:|---|
| **145 of 146** | false answers stopped, over three test sets written without sight of the rules. [The one that got through, and how many true ones passed](docs/benchmarks.md#1-false-answers-about-pages) |
| **35 of 36** | unfit repairs of code stopped in the weakest of three runs, in a set written the same way. [How many good ones passed](docs/benchmarks.md#8-bad-code-against-the-gate) |
| **26 of 37** | outdated answers of two real support bots now name the new value, at the first run. [What a reader made of them, and of the others](docs/benchmarks.md#14-real-answers-of-support-bots) |
| **2 of 35** | right answers corrected without need, against 7 of 35 for one plain request to the same model. Neither took an outdated one for right. [The whole comparison, with what went to a person](docs/benchmarks.md#2-against-one-plain-request-and-against-doing-nothing) |
| **17 of 18** | first tries as the desk wanted them, once the agent had seen an earlier decision, against 11 of 18 without one. [An example](docs/benchmarks.md#11-does-it-learn) |
| **26 of 28** | outcomes as written down beforehand, on [a service it had never seen](docs/benchmarks.md#4-a-service-it-had-never-seen) |
| **203 of 249** | code answers with a removed import mended [by lookup](docs/benchmarks.md#5-code-repaired-by-lookup), without AI, and compared with the new release |
| **0.7 US cents** | for the models and Future AGI's check, for each repair of an old answer, [at list prices](docs/benchmarks.md#12-what-one-answer-costs) |
| **5,338** | automated tests |

**[Where it is weak, and every other result](docs/benchmarks.md#3-real-public-answers-the-weakest-result)**

## Run it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which brings its own Python. The recorded run opens in your browser, without a key or Docker. The organisers, mentors and judges may run it ([licence](LICENSE)).

```
git clone https://github.com/Junaid2-7777/putright
cd putright
uv run putright demo
```

<details><summary><b>Live, with a model</b> (about five minutes)</summary>

Copy `.env.example` to `.env` and set `ADAPTION_API_KEY` ([how to make one](https://docs.adaptionlabs.ai/introduction/create-api-keys/)). For another OpenAI-compatible service, change all four provider lines (lines for OpenAI are in the file). With `FI_API_KEY` and `FI_SECRET_KEY` the run appears in Future AGI.

```
uv run putright serve --short
```

1. Open the desk link it prints. Three made-up answers are read against Docker's page of 21 January 2025.
2. Choose 22 February in the line of days, and press **Load it and test every answer again**.
3. Open a card and approve it. Then do the same with 27 March and 2 April.

Timed once, on 26 December: 86 seconds for the first of the three changes, then 134 and 25.

</details>

<details><summary><b>Your own pages and your own bot</b></summary>

With the key set as above:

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

They need no key. Those that need Node.js, Chrome or Future AGI's eval kit are skipped without it. [Four more files](.github/workflows/tests.yml) need Docker.

</details>

## Who else does this

Going back to old answers is not our idea alone, and neither is asking a person to approve. [Recall Notice](https://github.com/aravind-dumpeti/recall-notice) and [Recall](https://github.com/nicolaj0/recall-relate) do both for answers of their own assistant, [AsOf](https://github.com/JustJay7/asof) for answers it checked before they went out, [ReplyProof](https://github.com/Dinesh431786/replyproof) and [Retract](https://github.com/rahulgunwanistudy-2005/Retract) for replies in Jira, and Intercom's [Fin Operator](https://www.intercom.com/help/en/articles/14804318-use-fin-operator-for-incident-detection-and-response) drafts a message to customers hit by an incident. Putright starts from the past answers of a bot you already run, and it also tests answers with code against a library's new release.

## Good to know

It works in English. Other languages go to a person. The question page is no chat: each question stands alone. Questions and answers go to your model provider and, with its keys, to Future AGI. E-mail addresses, phone numbers, account numbers and keys are hidden first, names are not.

Python for the browser in `src/putright/pages/python/` is [Pyodide](https://pyodide.org), under the Mozilla Public License 2.0.

The first ten commits condense a longer history, told in the [build log](docs/build-log.md).

[Details](docs/details.md) · [Fact sheet](docs/fact-sheet.md) · [What changed](CHANGELOG.md)

Made by Junaid, team Crashout. Everybody may read the code, but it is not open source.
