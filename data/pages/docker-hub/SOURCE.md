# Where these pages come from

Docker's public documentation, https://github.com/docker/docs, Apache License 2.0. Copied unchanged with `gh api` on 23 December 2026, the last one on 24 December.

| Folder | Commit | Date of the commit | Files, and their paths under `content/` |
|---|---|---|---|
| 2025.1.21 | `cd6b6e66f` | 21 January 2025 | `manuals/docker-hub/usage/_index.md`, `pulls.md`, `storage.md`; `manuals/subscription/details.md`; `includes/hub-limits.md` (here `notice.md`) |
| 2025.2.22 | `d9eb2332f` | 22 February 2025 | the same, with `repositories.md` in place of `storage.md` |
| 2025.3.27 | `17c998c2d` | 27 March 2025 | the same, without `repositories.md` and the notice |
| 2025.4.2 | `477ecdaace` | 2 April 2025 | the same three as on 27 March. Only one line differs: `subscription/details.md` now says 200 pulls per 6 hours where it said 100. The commit calls it "hub: fix typo (#22351)" |

They are old versions, kept to show what happens to an answer when a page changes. Do not use them to look up Docker's limits today.

The full licence is in `LICENSE` in this folder.

`three-answers.csv` holds three of the made-up answers in `past-answers.csv`, for the short look at the live loop: `uv run putright serve --short`.
