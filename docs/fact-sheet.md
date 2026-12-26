# Fact sheet

One page for a judge, or for an AI agent that reviews this project. It says what Putright claims, where each number comes from, what is weak, and how to check it. State: 26 December 2026.

## What it is

Putright goes back over the answers a support bot has already given. When a page or a software release changes, it tests every stored answer again, repairs the ones that no longer hold, and drafts a letter to the people who still need one. A person approves each correction.

It is a prototype. Team Crashout built it with AI agents for Future AGI Hacks 2026, Track 04, customer support.

## What it is not

- **It does not send anything.** Your bot or your helpdesk collects the approved letters and sends them.
- **It corrects nothing alone.** A person approves every correction. An old answer that is still true, on other lines of the page, closes by itself, sends nothing and can be opened again. Only a new question is answered without a person, if every check passes.
- **It does not know what is true.** It compares an answer with your published page or with an installed release. If the page is wrong, so is the correction.
- **It is not in use anywhere.** No support team has tried it on its own answers.
- **It is not open source.** The organisers, mentors and judges of the event may run it, and anybody may read it. [Licence](../LICENSE)

## What is made up, and what is real

| Made up, by AI agents | Real |
|---|---|
| The 24 customers and old answers of the recorded run, with the note whether a conversation is still open, and the 20 for Cloudflare Workers | The pages of Docker and Cloudflare, copied from their public history |
| All attacks on the checks, and all test questions | 1,976 answers that one support bot gave on GitHub about LlamaIndex, LangChain and Ragas |
| The approvals in the recorded run. A script clicked, by a rule that stands in it | 280 public answers about prices and limits, by staff, other users and bots |
| | The answers of two public support bots about prices, limits and defaults on three services: Railway's own bot, and `dosubot` for Dify and Langfuse |

The recorded run on the website is a set of plain files with no model behind it. The pages with Docker's hourly limits are real too, but Docker [never applied those limits](https://www.docker.com/blog/revisiting-docker-hub-policies-prioritizing-developer-experience/).

**AI agents wrote the test cases and judged the results. No person has checked those verdicts.**

## Claims

"Held back" means that nobody had looked at the cases before the run that counts. "Seen" means that the rules were mended with these cases in view, so the number is no forecast.

| Claim | Number | File in `evidence/` | Repeat it |
|---|---|---|---|
| A real support bot's answers went out of date when a page changed | Railway's bot named $1 of free usage a month in at least 16 threads. The price page says $5 since 2 December 2026, and on 25 December none was corrected. It is an example and no rate: in a count by a fixed rule, 2 out of 56 bot answers were outdated | `real-bot-answers.json` | open the links in the file |
| Putright corrects such answers | First run over 37 outdated answers of the bots of Railway and Dify: 26 got the new value, among them all 16 that name $1, 4 were corrected without it, 6 were left to a person and 1 was missed. Two AI readers, one for each service, found 3 of these 26 untrue and 7 misleading. 14 of 75 true ones were corrected without need. They would send 3 of the 23 letters unchanged, 11 with small edits and 9 not at all | `real-bot-railway-2026-12-26.json`, `real-bot-dify-2026-12-26.json`, `real-bot-letters.json` | I |
| On answers drawn by a fixed rule most of its rewrites were needless | Of the 37 outdated answers 35 were picked because their value had changed. Of Railway's 49 answers 31 were drawn by a fixed rule before anybody had read one. Of the 31 only 1 was outdated and 26 were still true. Putright rewrote 7 of them, 6 without need, and drafted 5 letters. The AI reader would have sent none of the 5 | `real-bot-railway-2026-12-26.json`, `real-bot-letters.json` | I |
| One release of LangChain broke many of the bot's answers | 462 of the 598 whose code imports LangChain, given to 315 people. Another 131 of 598 had failed before | `langchain-1.0.0.json`, `langchain-went-back.json` | A |
| So did the releases of LlamaIndex | 271 of 1,179, given to 174 people | `went-back.json` | A, with other versions and files |
| Few of them would lead to a letter | 75 of 733 | `replay-*.json`, `langchain-1.0.0.json` | B, once for each release |
| Public answers about prices go out of date too | Today's page contradicts 112 of 280. Of these 68 were right on their day, none of them from a bot, and 48 of 112 are borderline | `public-answers.json`, `real-answers*.json` | needs the texts |
| The checks stop false answers about pages | Three blind sets, each at its first run: all checks together stopped 145 of 146 false answers, and passed 56 to 57 of 114 true ones at the first try. The one that got through is about GitLab's pages | `chain-attacks.json`, `blind-attacks-2026-12-26.json`, `blind-attacks-2026-12-26-3.json` | C, the first set only |
| Future AGI's `groundedness` stops false answers too | On three blind sets 138 of 146 false ones stopped and 113 of 114 true ones passed. Our second model: 141 of 146, and 106 to 109 of 114 | `cloud-evals.json`, `chain-attacks.json`, `blind-attacks-2026-12-26.json`, `blind-attacks-2026-12-26-3.json` | D, the first set only |
| It has stopped a draft that our own checks had passed | One example from a run over known questions. In the first runs over 129 real answers it refused 14 such drafts, 4 of them rightly | `trace-future-agi-objected.json` | read the file |
| It corrects fewer right answers than one plain request to the same model | 2 of 35 right ones corrected without need, against 7 of 35. Of the outdated ones it corrected 26 of 33 and left 7 to a person, the request 29 of 33 and 4. Neither took one for right. Two AI readers found one of its new answers untrue, and four of the request's, of 32 and 40 in all. Seen, one run | `baseline-2026-12-26.json`, `baseline-letters-2026-12-26.json` | J, the 40 public ones need the texts |
| An earlier decision of the desk improves the next first try | 17 of 18 as the desk wanted them, against 11 of 18 without one. An AI agent made up the cases and the decisions. One run | `lessons-2026-12-26.json` | K |
| It works on a service it was not tuned for | Cloudflare Workers, first run: 14 of 16 questions ended right, 12 answered and 2 rightly not answered. 26 of 28 outcomes as written down before, where 9 had allowed two | `pages-cloudflare-workers-first.json` | E |
| Moved imports are repaired without a model | 203 of 249, held back. No answer was run | `lookup-held-to-calls.json` | F, imports only |
| The check of library calls is right | 90 of 97 refused calls fail as named. Of 726 accepted ones 1 raises an error about the call. With stand-in values, 582 of them raise an error of some kind | `calls-control.json` | needs the texts |
| Unfit repairs of code are stopped | First run on a blind set, three times: plain code and the second model together 35, 35 and 36 of 36, plain code alone 13. They also stopped 8, 6 and 6 of 24 good ones | `blind-attacks-2026-12-26-2.json` | M |
| Bad code is refused | 96 of 103, 6 of 103 let through with a warning, 1 of 103 without. 32 of 37 good repairs passed. Seen | `gate-attacks-after-review.json` | G |
| A repair costs little | 0.7 US cents at list prices, for the models and Future AGI's check, without the person's time | `cost-2026-12-26.json` | L |
| The whole loop runs without an error | 3 of 3 on the final code, 26 December, in 11 to 13 minutes, without Future AGI's check, whose free credits were used up. 3 of 3 on 23 December, with older code | `loops-2026-12-26.json`, `loops.json` | H |

The commands. Run `uv sync` first.

```bash
# counts every pair such as "36 of 36" on this page again, from its file. No key
uv run python scripts/make_table.py --check docs/fact-sheet.md
# opens the recorded run in your browser. No key
uv run putright demo
# holds 236 stored answers against today's rules in plain code. No key
uv run python scripts/versions.py HEAD

# A, Docker
uv run putright replay --package langchain --before 0.3.27 --after 1.0.0 --answers data/langchain.jsonl --given-before 2025-10-17
# B, no key
uv run python scripts/size_contacts.py evidence/replay-0.10.1.json 2024-02-12
# C, a model key
uv run python scripts/attack_chain.py data/fact-attacks-fresh.json
# D, keys of Future AGI
uv run python scripts/score_in_the_cloud.py answers
# E, a model key
uv run python scripts/measure_pages.py cloudflare-workers
# F, Docker
uv run python scripts/measure_lookup_langchain.py locked
# G, Docker
uv run python scripts/attack_gate.py
# H, a model key
uv run python scripts/loops.py 3
# I, a model key and the texts, which the first command fetches
uv run python scripts/fetch_real_bot.py railway
uv run python scripts/measure_real_bot.py railway --again
# J, a model key
uv run python scripts/measure_baseline.py
# K, a model key
uv run python scripts/measure_lessons.py --repeat 1
# L, no key
uv run python scripts/measure_cost.py --broken 0.04
# M, Docker and a model key
uv run python scripts/measure_attacks.py blind-code --lab --again
```

The rules have changed since some of these runs, and a model does not answer the same way twice, so C, E, H, I, J, K and M can give other numbers. Some commands write their result over the old file in `evidence/`, and `git diff` shows what changed. Three rows need the texts of public threads, which are not in this repository.

## Weak results

Numbers with "out of" are not in the table that the first command reads. Open the file beside them.

- **Public answers from forums are the weakest point.** On two services it was never tuned for, it handled 42 out of 100 right and left 45 open for a person. It missed 5 outdated ones and raised 8 false alarms. `real-answers-fly-io.json`, `real-answers-supabase.json`
- **Of the 42 letters from that run** 3 said something untrue. A reader, also an AI agent, found 20 misleading and would have sent 13 unchanged. `real-answers-messages.json`
- **Code rewritten by the agent.** On Ragas, held back until the end, 8 of 24 repairs were fit to send, and 17 of 24 messages held an untrue sentence. It gave up on 29 more, 28 of them without need. `repairs-ragas-0.2.0.json`
- **False sentences without a figure.** Against answers written by an AI agent that had read the rules, plain code alone stops 40 of 78 and lets 25 of 33 true ones pass. The two models have to stop the rest. Seen. `versions.json`
- **Answers that were wrong from the start.** Of 19 such public answers it noticed 1, took 12 for right and left 6 open. `real-answers-github-actions.json` and the three others of that kind
- **A page that contradicts itself later.** If a new line contradicts an old answer while its old line still stands on the page, the re-test takes the answer for right. We saw this on a made-up page.
- **Private data.** E-mail addresses, phone numbers, account numbers and keys are hidden before anything leaves the computer. Names, streets and illnesses are not.

The mistakes of 23 December led to new rules. We have not measured whether they help on new public answers.

## Not measured yet

[`summary.json`](../evidence/summary.json) names the command for this, under `not_measured`.

- How often the recorded run ends the same way when it is repeated

## Not tried

- A support team, or anybody outside our own, using it on their own answers. We have not interviewed a support team either.
- A letter to a real customer
- A real export from Zendesk, GitHub or Slack. The readers were tested on files we wrote ourselves.
- The server for answers with code, as [`deploy/`](../deploy/README.md) describes it, and the container for pages on a rented host
- Answering in another language than English. It notices one and leaves the answer to a person.

**More:** [benchmarks](benchmarks.md) · [details](details.md) · [every evidence file](../evidence/README.md) · [data and licences](../data/README.md)
