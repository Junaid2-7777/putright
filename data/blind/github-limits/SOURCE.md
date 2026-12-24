# Source of these pages

- Repository: https://github.com/github/docs
- Commit: `4810584fb4e8cbac9a162cda0bdcad0b35de0dea` (branch `main`, committed 2026-12-23T20:31:10Z). The folder name is the date of this commit.
- Fetched: 24 December 2026.
- Licence of the content: Creative Commons Attribution 4.0 International (CC BY 4.0), https://github.com/github/docs/blob/main/LICENSE. Credit: GitHub Docs.

| File in `2026-12-23/` | Path in the repository | Last commit that changed the page | Published page |
| --- | --- | --- | --- |
| `rate-limits-for-the-rest-api.md` | `content/rest/using-the-rest-api/rate-limits-for-the-rest-api.md` | `ad4064a77bcecd12ee5a5ae9c0280c060ef8a6af`, 2026-09-29 | https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api |
| `github-packages.md` | `content/billing/concepts/product-billing/github-packages.md` | `24f28346f249ceb59111a5f193fadd61088de7a3`, 2026-12-23 | https://docs.github.com/en/billing/concepts/product-billing/github-packages |
| `git-lfs.md` | `content/billing/concepts/product-billing/git-lfs.md` | `7c06b1d8a446c632b1df2cf4dac7a1da70627bbb`, 2026-07-09 | https://docs.github.com/en/billing/concepts/product-billing/git-lfs |
| `github-codespaces.md` | `content/billing/concepts/product-billing/github-codespaces.md` | `833dbd441dce61cbbd07497566383e8fa6fcc227`, 2026-11-16 | https://docs.github.com/en/billing/concepts/product-billing/github-codespaces |

## Changes made to the files

- Liquid tags were resolved for the version "Free, Pro, & Team", with `data/variables` and `data/reusables` from the same commit.
- The front matter was replaced by the page's title and introduction.
- `AUTOTITLE` links carry the titles that the published page shows, and site links start with `/en/`.
- Tables were written with one space around each cell.

The result was compared with the Markdown that docs.github.com served on 24 December 2026. Apart from spacing, table layout, layout-only `<div>` tags and backslash escapes, the texts differ only in emphasis marks (`_` or `*`) and one empty quote line.

## Known oddity on the source page

In `github-packages.md`, the section "Example of estimating usage" speaks of 1.5 GB in the text and 0.5 GB in the sum, and divides April's hours by 744. It stands like this on the published page. No test entry uses that example.
