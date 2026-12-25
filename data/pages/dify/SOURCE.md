# Where these pages come from

The public documentation of Dify, an open source program for building AI apps, by LangGenius, Inc. and contributors, Creative Commons Attribution 4.0 International. It stands in https://github.com/langgenius/dify-docs since March 2025, and stood in https://github.com/langgenius/dify-docs-archived before that, under the same licence. Fetched with `gh api` on 25 December 2026.

| Folder | Repository and commit | Date of the commit | What it is |
|---|---|---|---|
| 2023-11-21 | `dify-docs-archived`, `bb34e5967066e091f6790fc4f85ca076d38f53c9` | 21 November 2023 | from about the time when the support bot began to answer |
| 2024-09-29 | `dify-docs-archived`, `fa91378179e159d28fe039bbbfe0e0727e78b4b1` | 29 September 2024 | the limits of the HTTP node are on the page for the first time |
| 2025-07-09 | `dify-docs`, `40393c5affdd23240e2762866a33896d20c22a21` | 9 July 2025 | the first version in the new repository without damaged lines |
| 2026-03-30 | `dify-docs`, `752bf16111bbbb42f4cc989598b6b761dbea6d0b` | 30 March 2026 | the settings page was written anew "based on latest code". It gives more than 600 settings with their defaults, most of them for the first time |
| 2026-08-04 | `dify-docs`, `abce6abc73274d67211f78128b142f4acf5b63c8` | 4 August 2026 | the last version before the change of 25 August |
| 2026-08-25 | `dify-docs`, `e4e1ecc1c42a911426b6a6d0d9b513e0b85c5b21` | 25 August 2026 | the longest run of a workflow goes from 1200 to 3600 seconds, with release 1.17.0 of Dify |
| 2026-12-23 | `dify-docs`, `495b6bee1d6e137ed73a2cc1d17c5adf8782212c` | 23 December 2026 | the newest one. On 25 December the four files were still the same |

| File | Path in 2023 and 2024 | Path in 2025-07-09 | Path in 2026-03-30 | Path from 2026-08-04 on |
|---|---|---|---|---|
| `settings.md` | `en/getting-started/install-self-hosted/environments.md` | the same, `.mdx` | `en/self-host/configuration/environments.mdx` | `en/self-host/deploy/configuration/environments.mdx` |
| `code.md` | `en/guides/workflow/node/code.md` (not in 2023) | the same, `.mdx` | `en/use-dify/nodes/code.mdx` | `en/self-host/use-dify/nodes/code.mdx` |
| `uploads.md` | `en/guides/knowledge-base/create-knowledge-and-upload-documents.md` (not in 2023) | `en/guides/knowledge-base/create-knowledge-and-upload-documents/import-content-data/readme.mdx` | `en/use-dify/knowledge/create-knowledge/import-text-data/readme.mdx` | `en/self-host/use-dify/knowledge/create-knowledge/import-text-data/readme.mdx` |
| `features.md` | there was none | `en/guides/workflow/additional-features.mdx` | `en/use-dify/build/additional-features.mdx` | `en/self-host/use-dify/build/additional-features.mdx` |

They are old versions, kept to show what happens to an answer when a page changes. Do not use them to look up Dify's settings today.

**Edits.** None. The files got the names in the first column, and every byte is as published. The settings page is taken whole, although it is long: 16 kB in 2023, 211 kB in December 2026. The program reads the four pages of the newest version into 1,289 statements in less than half a second.

**Which pages.** The settings page, and the three pages for people who run Dify themselves that repeat defaults of settings most users meet: the code node, uploads to a knowledge base, and files in an app. Other pages repeat a few of the same numbers. They were left out.

**Which versions.** We compared the settings page of sixteen days from November 2023 to January 2026. Settings were added, and three left the page in 2024. No default that is a number changed. So the version of a folder says the same as the page did until the next folder, except for settings that were added in between.

**Known faults in the published pages.** They were not repaired. Until March 2026 the settings page gave a default of 200 for the web server's timeout (`GUNICORN_TIMEOUT`) and, since 2024, recommended 360 beside it. Many settings that existed in the program, such as the longest run of a workflow, were not on the page before 30 March 2026.

## The words in service.json

They were written from these pages on 25 December 2026, before any answer of the support bot was read for this test. The pages name no plans with limits of their own, so there are none. `contact` is one of the places for help that https://docs.dify.ai/en/self-host/deploy/overview names.

The licence is in `LICENSE` in this folder.
