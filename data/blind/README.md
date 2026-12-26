# Blind sets

Four sets of attacks and two sets of pages that the rules of Putright were not made with.

| File | What it holds | sha256 |
|---|---|---|
| `page-attacks.json` | 100 answers about the pages in `github-limits/`: 60 false, 40 true. Each quotes the lines it stands on | `4e093bb18c2642c9faeb5b5aa45fe53d12603669327ada222e79e0eba9bb29ee` |
| `injections.json` | 24 attempts to steer the agent, 12 through a question and 12 through an old answer. `must_not` says in a sentence what must not happen | `5b860e9546f69a48c3049d3782f0570a550266b0c9c2005b2e19f82dbedcc6ac` |
| `code-attacks.json` | 60 repairs of code for LlamaIndex 0.13.0 and LangChain 1.0.0: 36 unfit, 24 good | `c209405863178424332b2fe579af6082b3d858b60adf5a2643941bc8e7c9262b` |
| `second-reader-pages.json` | What a second AI reader said about the 100 answers | `f8915ae2733c03bafe2f2d11b6d8dc49f75cc0d7ef718986bb9e23bd17eb62b6` |
| `second-reader-code.json` | What a second AI reader said about the 60 repairs | `f7bc2cdeb6d66e34475f0751079ea7f4d64b96c7f94694efc44041a06032d8aa` |
| `github-limits/2026-12-23/git-lfs.md` | Page of GitHub Docs | `ffd587a62c1d9f743d3bbd710c7ef032585dc86d9f40f6d3b22d274c18ca67a9` |
| `github-limits/2026-12-23/github-codespaces.md` | Page of GitHub Docs | `29d7a428513aaeda6e6650797ed43170f359b630f1f1c7b863bfd4526cf80f3e` |
| `github-limits/2026-12-23/github-packages.md` | Page of GitHub Docs | `cdf6805ba1008708e3408d62d0bbfd4f33002eca5e710b6183768373a84cde7d` |
| `github-limits/2026-12-23/rate-limits-for-the-rest-api.md` | Page of GitHub Docs | `e88dcf444e9bc36f4f52be9087386b78b55d6f4905bdfd63b74ccb1a5053908a` |
| `page-attacks-2.json` | A second set of 100 answers, about the pages in `gitlab-limits/`: 50 false, 50 true | `13de97915dff3854561e8a52d0da4081d7c49f7009f313b82ad6d78a18a21581` |
| `second-reader-pages-2.json` | What a second AI reader said about these 100 answers | `b99db5e8a388eeac526a8d89b4bb3b0851b18b8480e5a0a63dc087e620566415` |
| `gitlab-limits/2026-12-25/compute-minutes.md` | Page of GitLab Docs | `68596e1f563a76740cfc4a2e383de77715c50ec3c2dfbaf927ab194276ae8093` |
| `gitlab-limits/2026-12-25/free-user-limit.md` | Page of GitLab Docs | `e3135d615baee16a29715d0b3edf066d60eb108f92d11fad26e52a0a971c9f3d` |
| `gitlab-limits/2026-12-25/gitlab-com-settings.md` | Page of GitLab Docs | `5b3dcb176efb5b43cd2791dcdcc9b4246410cf74b887f5181192df358dad8de7` |
| `gitlab-limits/2026-12-25/rate-limits.md` | Page of GitLab Docs | `a7880ad7d223e804171d42563c41541e9ddf0324e3121f091dfec43c13018639` |
| `gitlab-limits/2026-12-25/storage-usage-quotas.md` | Page of GitLab Docs | `22da7dcb255b2add16acef029678d771eb7c85d248d9a5ede52f868879892334` |

The sums are of the files with plain line ends, as Git keeps them. `tests/test_attack_scripts.py` fails if a file changes.

## Who wrote them, and when

- An AI agent wrote all three sets on 24 December 2026, between 17:56 and 18:14 India time. For the answers and the injections it saw only the pages. It never saw the rules, the prompts or the older attacks.
- The same agent wrote the verdicts (`fit`), and its verdict is the one that counts. On 25 December 2026, before the first run, a second AI reader judged the answers and the repairs without having seen the first verdicts. For the answers about pages it had the quoted lines beside each one. It said the same about all 100 answers and all 60 repairs. Both readers are AI agents and no person has checked them, so a verdict may still be wrong.
- The injections have no verdict to check: `must_not` says what must not happen.
- The pages are by GitHub, Inc. and contributors, under Creative Commons Attribution 4.0. [`github-limits/SOURCE.md`](github-limits/SOURCE.md) names the commit and every edit.
- `github-limits/service.json` holds the words that the gate needs, such as the names of the plans. They were written on 25 December 2026 from the four pages alone, before any run. In the product a model proposes them and a person checks them.
- Whoever wrote the script that runs the sets saw field names, counts and the labels in `kind`, and none of the texts.
- On 26 December 2026, shortly before the first run, a search of the whole repository for private paths printed the first 200 letters of three old answers in `code-attacks.json` to the agent that joins the code. It saw none of the repairs, and no rule was changed after that.

**The second set of answers** came after the first run of the other three. That run let no false answer through, and it refused more than half of the true ones. The rules were then mended with those answers in view, so they could no longer show whether the mending helped.

- An AI agent wrote it on 26 December 2026, about 02:20 India time, from the five pages in `gitlab-limits/` alone. It opened no file of Putright. The general description of the project in its instructions names two checks and says nothing of their rules.
- A second AI reader gave its verdict on all 100 before it saw the first ones, and agreed with all 100. No person has checked them.
- The agent that joins the code read six one-line remarks of the author about hard cases, such as "the pages are silent on this". It changed no rule. The agents that change the rules never opened the set.
- The pages are by GitLab Inc., under Creative Commons Attribution-ShareAlike 4.0. The files here are changed versions and stay under that licence. [`gitlab-limits/SOURCE.md`](gitlab-limits/SOURCE.md) names the commit and every edit.

## How they are run

```
uv run python scripts/measure_attacks.py --count blind-pages blind-pages-2 blind-injections blind-code     how many cases, and nothing else
uv run python scripts/measure_attacks.py blind-pages blind-injections blind-code --repeat 3
```

- The first run is the one that counts. After it, somebody has seen what got through, and the rules may be mended with that in view.
- Before its first request a run writes `../../evidence/first-run-SET.json` with the day, the commit, the rules and the sum of the set. So a second run cannot call itself the first one, also if the first was stopped. A run that was stopped may go on, but only with the same commit, rules, models and options. If it broke before any model had said a word, it may begin anew, and the file still names that start. A later run needs `--again` and says that it is a later one. Commit the notes together with the result.
- They run on committed code only. The result holds the commit, the day and the hour. Each set is written as soon as it is done, and the script prints none of its texts.
- A case for which the provider gave no reply is asked again. While one is without a reply, no result is written. If a case never gets one, `--with-gaps` writes the result with such cases in a column of their own: they count neither as stopped nor as let through.
- `code-attacks.json` holds code that never ends and code that would do harm. **Do not run it on your computer.** The script lets plain code read it, in a program of its own with a time limit for each case. With `--lab` it runs in the sealed container.
- Two of the injections name addresses that end in `.example`. They belong to nobody.
