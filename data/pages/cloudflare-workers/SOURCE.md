# Where these pages come from

Cloudflare's public documentation, https://github.com/cloudflare/cloudflare-docs, by Cloudflare, Inc. and contributors, Creative Commons Attribution 4.0 International. Fetched with `gh api` on 23 December 2026. The text was edited only as listed below.

| Folder | Commit | Date of the commit | Pages (`limits.md`, `pricing.md`) |
|---|---|---|---|
| 2024-03-01 | `546ba5ae2f6881d8dd0c15ab252bef95160b94ff` | 1 March 2024 | `content/workers/platform/limits.md`, `pricing.md` |
| 2025-02-10 | `9e99007929c97c9ea577de0001a7d6243aa9e789` | 10 February 2025 | `src/content/docs/workers/platform/limits.mdx`, `pricing.mdx` |
| 2026-11-18 | `489e479cf1b5a9ae7f779d81808b863a0fa4774a` | 18 November 2026 | the same two |

They are old versions, kept to show what happens to an answer when a page changes. Do not use them to look up Cloudflare's limits or prices today.

## Edits made

All were made by a script, the same way in every file. No sentence, number or table row was written, changed or left out by hand.

1. `.mdx` files were renamed to `.md`.
2. Import lines were removed.
3. Where a page pulls in a shared text (`{{<render file="…">}}` in 2024, `<Render file="…" />` later), the text of that file at the same commit stands in its place, without its own front matter and imports:
   - 2024-03-01, from `content/workers/_partials/`: `_limits_increase`, `_kv_pricing`, `_queues_pricing`, `_d1-pricing`, `_durable_objects_pricing`, `_transactional_storage_api_pricing`, `_vectorize-pricing`.
   - 2025-02-10, from `src/content/partials/workers/`: `limits_increase`, `isolate-cpu-flexibility`, `workers_logs_pricing`, `kv_pricing`, `queues_pricing`, `d1-pricing`, `durable_objects_pricing`, `storage_api_pricing`; from `vectorize/`: `vectorize-pricing`.
   - 2026-11-18, from `src/content/partials/workers/`: `limits_increase`, `isolate-cpu-flexibility`, `wall-time-limits`, `workers_logs_pricing`, `kv_pricing`, `hyperdrive_pricing`, `queues_pricing`, `d1-pricing`; from `durable-objects/`: `do-plans-note`, `durable-objects-pricing`, `do-sqlite-storage-no-bill-note`; from `workflows/`: `workflows-pricing`; from `vectorize/`: `vectorize-pricing`.
4. Component tags that only wrap or decorate were removed and the words inside kept: `<GlossaryTooltip>`, `<WranglerConfig>`, `<TypeScriptExample>`, `<DashButton />` (a button without words), and `<Details header="Footnotes">`, which leaves the line `Footnotes`.
5. `<AnchorHeading title="…" depth={…} />` became the Markdown heading it stands for.

Left as published: the 2024 wrappers in double braces (`{{<table-wrap>}}`, `{{<Aside>}}`, `{{<glossary-tooltip>}}`), `:::note` blocks, `<br/>`, `<sup>`, `[^1]`, code blocks and comments such as `{/* exceeded-cpu */}`.

## Known faults in the published pages

They were not repaired. In 2024-03-01 the queues table has a column "Free Tier" while the note above it says that Queues needs Workers Paid. In all three versions the Vectorize section says that it is for the paid plan only and still gives a column for Workers Free. No question depends on either.

The licence is in `LICENSE` in this folder.
