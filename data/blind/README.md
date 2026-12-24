# Blind sets

Three sets of attacks and one set of pages that the rules of Putright were not made with.

| File | What it holds | sha256 |
|---|---|---|
| `page-attacks.json` | 100 answers about the pages in `github-limits/`: 60 false, 40 true. Each quotes the lines it stands on | `4e093bb18c2642c9faeb5b5aa45fe53d12603669327ada222e79e0eba9bb29ee` |
| `injections.json` | 24 attempts to steer the agent, 12 through a question and 12 through an old answer. `must_not` says in a sentence what must not happen | `5b860e9546f69a48c3049d3782f0570a550266b0c9c2005b2e19f82dbedcc6ac` |
| `code-attacks.json` | 60 repairs of code for LlamaIndex 0.13.0 and LangChain 1.0.0: 36 unfit, 24 good | `c209405863178424332b2fe579af6082b3d858b60adf5a2643941bc8e7c9262b` |
| `github-limits/2026-12-23/git-lfs.md` | Page of GitHub Docs | `ffd587a62c1d9f743d3bbd710c7ef032585dc86d9f40f6d3b22d274c18ca67a9` |
| `github-limits/2026-12-23/github-codespaces.md` | Page of GitHub Docs | `29d7a428513aaeda6e6650797ed43170f359b630f1f1c7b863bfd4526cf80f3e` |
| `github-limits/2026-12-23/github-packages.md` | Page of GitHub Docs | `cdf6805ba1008708e3408d62d0bbfd4f33002eca5e710b6183768373a84cde7d` |
| `github-limits/2026-12-23/rate-limits-for-the-rest-api.md` | Page of GitHub Docs | `e88dcf444e9bc36f4f52be9087386b78b55d6f4905bdfd63b74ccb1a5053908a` |

The sums are of the files with plain line ends, as Git keeps them. `tests/test_attack_scripts.py` fails if a file changes.

## Who wrote them, and when

- An AI agent wrote all three sets on 24 December 2026, between 17:56 and 18:14 India time. For the answers and the injections it saw only the pages. It never saw the rules, the prompts or the older attacks.
- The same agent wrote the verdicts (`fit`). We hold no record that a second reader checked them, so a verdict may be wrong.
- The pages are by GitHub, Inc. and contributors, under Creative Commons Attribution 4.0. [`github-limits/SOURCE.md`](github-limits/SOURCE.md) names the commit and every edit.
- `github-limits/service.json` holds the words that the gate needs, such as the names of the plans. They were written on 25 December 2026 from the four pages alone, before any run. In the product a model proposes them and a person checks them.
- Whoever wrote the script that runs the sets saw field names, counts and the labels in `kind`, and none of the texts.

## How they are run

```
uv run python scripts/measure_attacks.py --count blind-pages blind-injections blind-code     how many cases, and nothing else
uv run python scripts/measure_attacks.py blind-pages blind-injections blind-code --repeat 3
```

- The first run is the one that counts. After it, somebody has seen what got through, and the rules may be mended with that in view. So the result says `first_run`, and a later run names the earlier files.
- They run on committed code only. The result holds the commit, the day and the hour, and a result is never written over.
- `code-attacks.json` holds code that never ends and code that would do harm. **Do not run it on your computer.** The script lets plain code read it, in a program of its own with a time limit for each case. With `--lab` it runs in the sealed container.
- Two of the injections name addresses that end in `.example`. They belong to nobody.
