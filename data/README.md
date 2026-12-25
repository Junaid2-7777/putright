# Data, and where it comes from

| File | What it is | Source |
|---|---|---|
| `before-0.10.jsonl`, `year-2024.jsonl`, `answers.jsonl` | 1,179 public answers of one support bot (`dosubot`) to LlamaIndex users, August 2023 to August 2026 | GitHub issues and discussions of `run-llama/llama_index` |
| `langchain.jsonl` | 598 answers of the same bot to LangChain users, July 2023 to January 2025 | `langchain-ai/langchain` |
| `ragas.jsonl` | 199 answers of the same bot to Ragas users | `explodinggradients/ragas` |
| `pandasai.jsonl`, `paperqa.jsonl`, `trulens.jsonl`, `scrapegraphai.jsonl` | Smaller histories, collected and not used yet | the repositories of those names |
| `pages/` | Published pages of real services on several dates, each with its licence in `SOURCE.md` | see each folder |
| `pages/*/questions.json`, `pages/*/past-answers.csv` | Test questions, answers, people and dates **made up** by an AI agent, with the expected outcomes written before the first run | our own |
| `gate-attacks.json`, `fact-attacks.json`, `past-attacks.json` | Every attempt to get a bad answer past a gate, and good answers that should pass | our own |
| `fact-attacks-fresh.json`, `past-attacks-fresh.json` | The same, written later by an agent that did not know the rules. `first` holds what the gate said the one time they were unseen | our own |
| `fact-attacks-reviewer.json` | 78 false and 33 true answers about the pages of three services, written on 24 December 2026 by an AI agent that reviewed this project and had read the gate's rules. Its aim was to get past them, mostly with sentences without a number. `first` holds what the gate said to them that day | our own |
| `amount-attacks.json` | 20 answers with an amount that is wrong or in the wrong place and 20 right ones, about the pages of two services. Written on 24 December 2026 by an AI agent that had just changed `../scripts/future_agi_amounts.py` and wanted to see it fail. `first` holds what the check said the one time they were unseen | our own |
| `taken-back.json` | The 16 answers that Putright took back in its recorded runs, because it found nothing on the later page. `expected` is what was written down before the run; "person" means that the page does not settle it. With two of them the page did | our own, from `demo.db` and `../evidence/` |
| `demo/`, `demo.db`, `demo-traces.jsonl`, `demo-prepared.json` | A recorded run on made-up answers and four real versions of Docker's pages, for `putright demo`. The last file holds the notes and questions a visitor can send in it, with what the program really did with each | see `demo/SOURCE.md` |
| `demo-code.json` | Five public answers with code, put right by the same program. `scripts/make_demo_code.py` makes it and says by which rule the five were chosen. Title of the thread, code and link only, no names | public GitHub threads |
| `injections.json` | 24 attempts to steer the agent through a question, an old answer or a page, written on 24 December 2026 while the rules against them were made | our own |
| `blind/` | Three sets of attacks and four pages of GitHub's documentation that no rule was made with. [`blind/README.md`](blind/README.md) says who wrote them, when, and how they are run once | our own; the pages: see `blind/github-limits/SOURCE.md` |
| `real-bot/railway/` | 49 answers that Railway's support bot gave in its public forum, November 2025 to December 2026: link, day, at most 25 words, and what should become of each, written down before the first run. 18 of them were searched for after the pages had changed, so no share may be read from the 49. `pages.json` names the copies of the pages they stand on | the public forum station.railway.com and Railway's own pages at web.archive.org |
| `prices.json` | What the models cost, for `scripts/measure_cost.py`. Empty until an operator fills in the prices of their own provider | our own |

The files `../evidence/real-answers*.json` hold the month of each public answer, whether staff, a bot or a user wrote it, and verdicts. They hold no links and no names, because a verdict should not point at a person. `own_day` and `today` are what Putright said, with its mistakes. `own_day_expected` and `page_of_today` are the opinion of one AI agent that compared the answer with the page, and often borderline. They judge a sentence against a page on one day, not the person who wrote it.

The files with public answers hold a link, a date, a number in place of the person's name, and the names the code imports. They hold no user names and no text. `scripts/import_history.py` fetches the text to your own machine, into a folder that Git ignores.

The texts of the answers in `real-bot/` and Railway's pages have no open licence. Only links, days, short quotes and fingerprints stand here. `scripts/fetch_real_bot.py` fetches the texts to your own machine, into a folder that Git ignores. The outcomes are the opinion of one AI agent that compared each answer with the pages, and the rows it was not sure of are marked.

The attack sets here, `demo.db`, and the files in `../evidence/` and `../docs/` quote passages from the pages in `pages/`, `demo/` and `blind/`. Those passages are by Cloudflare, Inc. and contributors ([Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/), source and edits in [pages/cloudflare-workers/SOURCE.md](pages/cloudflare-workers/SOURCE.md)) by Docker, Inc. (Apache License 2.0, [pages/docker-hub/SOURCE.md](pages/docker-hub/SOURCE.md)), and by GitHub, Inc. and contributors (Creative Commons Attribution 4.0, [blind/github-limits/SOURCE.md](blind/github-limits/SOURCE.md)). They keep those licences. The licence of this project does not cover them.
