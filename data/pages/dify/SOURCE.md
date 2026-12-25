# Where these pages come from

The public documentation of Dify, an open source program for building AI apps: https://github.com/langgenius/dify-docs, by LangGenius, Inc. and contributors, Creative Commons Attribution 4.0 International. Fetched with `gh api` on 25 December 2026.

| Folder | Commit | Date of the commit | What it is |
|---|---|---|---|
| 2025-03-18 | `54212338b6570e91d1ed2d08aa474eb4be1ef8b7` | 18 March 2025 | the first commit of the settings page in this repository. There is no older one |
| 2026-03-30 | `752bf16111bbbb42f4cc989598b6b761dbea6d0b` | 30 March 2026 | the settings page was written anew "based on latest code". It gives more than 600 settings with their defaults, most of them for the first time |
| 2026-08-04 | `abce6abc73274d67211f78128b142f4acf5b63c8` | 4 August 2026 | the last version before the change of 25 August |
| 2026-08-25 | `e4e1ecc1c42a911426b6a6d0d9b513e0b85c5b21` | 25 August 2026 | the longest run of a workflow goes from 1200 to 3600 seconds, with release 1.17.0 of Dify |
| 2026-12-23 | `495b6bee1d6e137ed73a2cc1d17c5adf8782212c` | 23 December 2026 | the newest one. On 25 December the four files were still the same |

| File | Path in 2025-03-18 | Path in 2026-03-30 | Path from 2026-08-04 on |
|---|---|---|---|
| `settings.md` | `en/getting-started/install-self-hosted/environments.mdx` | `en/self-host/configuration/environments.mdx` | `en/self-host/deploy/configuration/environments.mdx` |
| `code.md` | `en/user-guide/build-app/flow-app/nodes/code.mdx` | `en/use-dify/nodes/code.mdx` | `en/self-host/use-dify/nodes/code.mdx` |
| `uploads.md` | `en/user-guide/knowledge-base/create-knowledge-and-upload-documents/import-content-data/readme.mdx` | `en/use-dify/knowledge/create-knowledge/import-text-data/readme.mdx` | `en/self-host/use-dify/knowledge/create-knowledge/import-text-data/readme.mdx` |
| `features.md` | `en/user-guide/build-app/flow-app/additional-features.mdx` | `en/use-dify/build/additional-features.mdx` | `en/self-host/use-dify/build/additional-features.mdx` |

They are old versions, kept to show what happens to an answer when a page changes. Do not use them to look up Dify's settings today.

**Edits.** None. The files were renamed from `.mdx` to `.md`, and every byte is as published. The settings page is taken whole, although it is long: 23 kB in 2025, 211 kB in December 2026. The program reads the four pages of the newest version into 1,289 statements in less than half a second.

**Which pages.** The settings page, and the three pages for people who run Dify themselves that repeat defaults of settings most users meet: the code node, uploads to a knowledge base, and files in an app. Other pages repeat a few of the same numbers. They were left out.

## Known faults in the published pages

They were not repaired.

- 2025-03-18: a tool had damaged some lines of the settings page, for example "the number of gevent wo`number of cpu cores x 2 + 1`u cores x 2 + 1`". In the version of 9 July 2025 they are mended. We compared six versions from March 2025 to January 2026, and no default that is a number changed between them.
- 2025-03-18: for the web server's timeout (`GUNICORN_TIMEOUT`) the page gives a default of 200 and recommends 360.
- 2025-03-18: many settings that existed in the program, such as the longest run of a workflow, are not on the page yet.

## The words in service.json

They were written from these pages on 25 December 2026, before any answer of the support bot was read for this test. The pages name no plans with limits of their own, so there are none. `contact` is one of the places for help that https://docs.dify.ai names on the first page about running Dify oneself.

The licence is in `LICENSE` in this folder.
