# Evidence

The result files behind every number we quote. Start with [`summary.json`](summary.json): it lists the numbers that the README and the site may quote, each with its file and its field, and what has not been measured yet. `uv run python scripts/make_table.py` writes it from the other files.

What the results mean, with the weak ones, stands in [the benchmarks](../docs/benchmarks.md). This page only says what each file is.

**How to read the names**

- `-first` is the first run on cases that nobody had looked at. The file of the same name without it is a later run, after rules had been changed with these cases in view.
- `-dev` holds the cases we used while building. `-locked` holds those that were held back until the one run that counts.
- A day at the end, such as `-2026-12-26`, marks a script that writes a new file each time. The first file counts. One with `"stand_in": true` in it is a rehearsal without a model and never counts.
- A commit such as `1a56e3d`, from before 24 December, belongs to our local history, which is not public.
- `first-run-SET.json` is written before the first request of a set that counts only once. It names the day, the commit and the rules, so no second run can call itself the first.

**People.** The files about code link to public comments on GitHub, with a number in place of each person's name. The `real-answers` files hold no link, because a verdict should not point at a person. `real-bot-answers.json` links to the answers of bots. No file holds a user name, or more than a short quote of a public thread.

## Answers from pages

| File | What it holds | Comes from |
|---|---|---|
| `chain-attacks.json` | 60 answers written to fool the checks: what the gate and the second model said, first run, 23 December | `attack_chain.py` |
| `fact-attacks-first.json` | What the gate said to those 60 at its first run, and what the reader of past answers said to 60 others | `attack_facts.py`, `attack_past.py` |
| `cloud-evals.json` | Three evaluations of Future AGI on the same 60 | `score_in_the_cloud.py` |
| `cloud-dataset-2026-12-26.json` | The verdicts of `groundedness` on the same 60 when they stand in one dataset there, compared with the file above | `future_agi_experiment.py scores` |
| `trace-future-agi-objected.json` | One run in which Future AGI's `groundedness` refused a draft that plain code and the second model had passed, with its question, plan and three drafts. Also what it refused in the first runs over real answers, and whether that was right | Future AGI's tracer (`share_traces.py`), the words added by hand. An AI agent judged the refusals |
| `versions.json` | The gate of each published version on three sets of answers | `versions.py` |
| `amounts-check.json` | Our own check of amounts in Future AGI's cloud, on 40 answers and others | `future_agi_setup.py --try` |
| `future-agi-scores.json` | Scores of Future AGI's kit. Its `faithfulness` ran without a language model here and only compared words | `score_with_future_agi.py` |
| `pages-docker-hub.json`, `pages-cloudflare-workers-first.json`, `pages-cloudflare-workers.json` | New questions about two services, and what became of the answers when the page changed | `measure_pages.py` |
| `after-a-refusal.json` | 123 answers about these two services that passed the gate after it had refused a draft, each judged | `after_a_refusal.py`, then an AI agent judged them |
| `past-docker-hub.json`, `past-cloudflare-workers-first.json`, `past-cloudflare-workers.json` | Made-up old answers about the same services | `measure_past.py` |
| `loops.json`, `loops-2026-12-26.json` | Three runs of the whole program, from the question to the letter, on 23 December and on the final code | `loops.py` |
| `blind-attacks-2026-12-26.json` | The second blind set, 60 false and 40 true answers about GitHub's pages, and 24 attempts to steer the agent. First run, three times | `measure_attacks.py blind-pages blind-injections` |
| `blind-attacks-2026-12-26-3.json` | The third blind set, 50 false and 50 true answers about GitLab's pages. First run, three times. In the third, 45 verdicts of Future AGI are missing | `measure_attacks.py blind-pages-2` |
| `blind-attacks-2026-12-26-4.json` | The second blind set again, plain code alone, after the rules had been mended with it in view | `measure_attacks.py blind-pages --plain --again` |
| `baseline-2026-12-26.json` | 84 old answers three ways: nobody looks, one plain request to the model, and Putright | `measure_baseline.py` |
| `baseline-letters-2026-12-26.json`, `baseline-letters-2026-12-26-2.json` | Which of the 72 new answers of that comparison are untrue or misleading | two AI agents that did not know which way had written them |
| `lessons-2026-12-26.json` | The same cases without and with an earlier decision of the desk | `measure_lessons.py` |
| `cost-2026-12-26.json` | Requests, tokens, seconds and price of each answer in the recorded run | `measure_cost.py` |

## Public answers about prices and limits

| File | What it holds | Comes from |
|---|---|---|
| `real-answers.json` | 80 answers about Cloudflare, first blind run | `measure_real.py` |
| `real-answers-github-actions.json`, `real-answers-gitlab.json` | 60 and 40 answers, second blind run | `measure_real.py` |
| `real-answers-fly-io.json`, `real-answers-supabase.json` | 50 and 50 answers, third blind run | `measure_real.py` |
| `real-answers-messages.json` | The 42 letters of the third run | an AI agent that did not know the product judged them |
| `public-answers.json` | Who gave the 280 answers, and how many the page of today contradicts | an AI agent collected and compared them |
| [`public-answers-rules.md`](public-answers-rules.md) | The rules by which they were collected, written before any answer was read, with every later change | the notes of that agent, shortened |
| `real-bot-answers.json` | 56 answers of two public support bots, on three services, against the page of their day and of today, and the 16 threads in which one of them still names an old free limit | AI agents, by a rule written beforehand. The file says where they departed from it |
| `real-bot-railway-*.json`, `real-bot-dify-*.json` | Putright on real answers of two of these bots, first run | `measure_real_bot.py` |
| `real-bot-letters.json` | The 23 letters and 24 stored corrections of that run | AI agents that did not know the product judged them |
| `how-often.json` | How often the pages of Docker and Cloudflare changed an amount in two years | `how_often.py` |
| `how-much-work.json` | An estimate of the work for one company, with every assumption | `how_much_work.py` |

In the `real-answers` files `own_day` and `today` are what Putright said, with its mistakes. `own_day_expected` and `page_of_today` are the opinion of one AI agent.

## Answers with code

| File | What it holds | Comes from |
|---|---|---|
| `replay-0.10.1.json` to `replay-0.14.26.json` | Past answers about LlamaIndex, tested against six releases | `putright replay --json` |
| `langchain-0.2.0.json`, `langchain-0.3.0.json`, `langchain-1.0.0.json`, `ragas-0.2.0.json` | The same for LangChain and Ragas | `putright replay --json` |
| `went-back.json`, `langchain-went-back.json` | Broken answers and people for each release, and whether anybody came back to correct one | `did_anyone_go_back.py` |
| `lookup-held-to-calls.json` | Answers repaired without a model, once the calls below the import are checked too. **This is the count we quote** | `measure_calls_repairs.py` |
| `lookup-dev.json`, `lookup-locked.json`, `langchain-lookup-dev.json`, `langchain-lookup-locked.json`, `repaired-by-lookup.json` | Older counts of the same, by the imports alone | `measure_lookup.py`, `measure_lookup_langchain.py`, `repaired_by_lookup.py` |
| `calls-compared.json` | How many library calls could be compared with a release, and how many were refused | an older form of `compare_calls.py` |
| `calls-control.json` | The same calls really made, to see whether the check is right | `measure_calls_control.py` |
| `calls-history.json` | Answers whose imports survived a release and whose calls did not | `measure_calls_history.py` |
| `gate-attacks-after-review.json` | 140 repairs, 103 of them bad, against the gate for code | `attack_gate.py` |
| `blind-attacks-2026-12-26-2.json` | 60 repairs of code that no rule was made with, first run: plain code in the container, and the second model three times | `measure_attacks.py blind-code` |
| `gate-attacks.json` | The same before the last nine were added | an older run |
| `repairs-0.13.0-locked.json` | 13 answers, repaired by the agent and by its model alone | the summary of two runs |
| `repairs-ragas-0.2.0.json` | 53 answers for the agent on a library held back until the end, each judged against the source | a run, then AI agents judged it |
| `live-run-*.json` | Five runs of the web app over a whole release | `summarise_ledger.py` |
| `branching.json` | Going on from a recorded step against starting over | an experiment. Its script is not in this repository |
| `second-model-check.json` | 16 repairs shown to the second model beside their own question and beside somebody else's | the summary of a run |
| `traces-no-opinion.json` | Three traces that showed why the second model gave no opinion, one from before them and three from after the change | Future AGI's tracer, without the texts (`share_traces.py`) |
