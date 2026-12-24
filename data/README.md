# Data, and where it comes from

What goes into the program and the measurements. The results are in [`../evidence/`](../evidence/README.md).

| File | What it is | Source |
|---|---|---|
| `before-0.10.jsonl`, `year-2024.jsonl`, `answers.jsonl` | 1,179 public answers of one support bot (`dosubot`) to LlamaIndex users, August 2023 to August 2026 | GitHub issues and discussions of `run-llama/llama_index` |
| `langchain.jsonl` | 598 answers of the same bot to LangChain users, July 2023 to January 2025 | `langchain-ai/langchain` |
| `ragas.jsonl` | 199 answers of the same bot to Ragas users, June 2024 to February 2025 | `vibrantlabsai/ragas`, earlier `explodinggradients/ragas` |
| `pandasai.jsonl`, `paperqa.jsonl`, `trulens.jsonl`, `scrapegraphai.jsonl` | 71, 55, 16 and 9 answers. Collected and not used in any result | `sinaptik-ai/pandas-ai`, `Future-House/paper-qa`, `truera/trulens`, `ScrapeGraphAI/Scrapegraph-ai` |
| `pages/` | Published pages of real services on several dates, each with its licence in `SOURCE.md` | see each folder |
| `pages/*/questions.json`, `pages/*/past-answers.csv` | Test questions, old answers, people and dates **made up** by an AI agent. The expected outcomes were written before the first run. Seven of the 24 old answers about Docker were changed after it, and `past-answers.expected.json` says which and why | our own |
| `gate-attacks.json`, `fact-attacks.json`, `past-attacks.json` | 140 repairs of code, 65 answers about pages and 140 verdicts on old answers, written by AI agents to fool the gates. Good ones that should pass are among them. The gates were mended with these in view | our own |
| `fact-attacks-fresh.json`, `past-attacks-fresh.json` | 60 and 60 more, written later by an agent that did not know the rules. `first` holds what the gate said the one time they were unseen | our own |
| `fact-attacks-reviewer.json` | 78 false and 33 true answers about the pages of three services, written on 24 December 2026 by an AI agent that reviewed this project and had read the gate's rules. Its aim was to get past them, mostly with sentences without a number. `first` holds what the gate said to them that day | our own |
| `amount-attacks.json` | 20 answers with an amount that is wrong or in the wrong place and 20 right ones, about the pages of two services. Written on 24 December 2026 by an AI agent that had just changed `../scripts/future_agi_amounts.py` and wanted to see it fail. `first` holds what the check said the one time they were unseen | our own |
| `taken-back.json` | 16 answers that Putright took back in its runs of 23 and 24 December, because it found nothing on the later page. `expected` is what was written down before the run; "person" means that the page does not settle it. With two of them the page did | our own, from the recording of that time and `../evidence/` |
| `demo/`, `demo.db`, `demo-traces.jsonl`, `demo-prepared.json` | A recorded run on made-up answers and four real versions of Docker's pages, for `putright demo`. The last file holds the notes and questions a visitor can send in it, with what the program really did with each | see `demo/SOURCE.md` |
| `demo-code.json` | Five public answers with code, put right by the same program. `scripts/make_demo_code.py` makes it and says by which rule the five were chosen. Title of the thread, code and link only, no names | public GitHub threads |
| `injections.json` | 24 attempts to steer the agent through a question, an old answer or a page, written on 24 December 2026 while the rules against them were made | our own |
| `blind/` | Three sets of attacks and four pages of GitHub's documentation that no rule was made with. [`blind/README.md`](blind/README.md) says who wrote them, when, and how they are run once | our own; the pages: see `blind/github-limits/SOURCE.md` |
| `prices.json` | What the models cost, for `scripts/measure_cost.py`. Empty until an operator fills in the prices of their own provider | our own |

The files `../evidence/real-answers*.json` hold the month of each public answer, whether staff, a bot or a user wrote it, and verdicts. They hold no links and no names, because a verdict should not point at a person. `own_day` and `today` are what Putright said, with its mistakes. `own_day_expected` and `page_of_today` are the opinion of one AI agent that compared the answer with the page, and often borderline. They judge a sentence against a page on one day, not the person who wrote it.

The files with public answers hold a link, a date, a number in place of the person's name, the names the code imports, and whether the thread was still open or when it was closed. `locked` marks the answers that were held back while the repair by lookup was built. They hold no user names and no text. `scripts/import_history.py` fetches the text to your own machine, into a folder that Git ignores.

The attack sets here, `demo.db`, and the files in `../evidence/` and `../docs/` quote passages from the pages in `pages/`, `demo/` and `blind/`. Those passages are by Cloudflare, Inc. and contributors ([Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/), source and edits in [pages/cloudflare-workers/SOURCE.md](pages/cloudflare-workers/SOURCE.md)), by Docker, Inc. (Apache License 2.0, [pages/docker-hub/SOURCE.md](pages/docker-hub/SOURCE.md)), and by GitHub, Inc. and contributors (Creative Commons Attribution 4.0, [blind/github-limits/SOURCE.md](blind/github-limits/SOURCE.md)). They keep those licences. The licence of this project does not cover them.
