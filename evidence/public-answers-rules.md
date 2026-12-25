# How the 280 public answers were collected

These are the rules behind [`public-answers.json`](public-answers.json) and the five `real-answers` files. One AI agent collected each set on 23 December 2026. It wrote its rule down before it read any answer, and noted each later change with the time. This is a shortened copy of those five notes. The answers, their links and the names of the people in them are left out, because most of the writers gave no licence to copy their words. All times are India time.

| Service | Rule written | Where the answers come from | Qualify | Taken | Staff, other users, bots |
|---|---|---|---:|---:|---|
| Cloudflare Workers | 10:23 | Stack Overflow, GitHub | 94 | 80 | 40, 37, 3 |
| GitHub Actions | 11:43 | GitHub, Stack Overflow, DevOps Stack Exchange | not counted, read in a drawn order | 60 | 20, 37, 3 |
| GitLab.com | 11:46 | GitLab's forum and issues, Stack Exchange | 59 | 40 | 27, 13, 0 |
| Supabase | 13:44 | GitHub | not counted, read in a drawn order | 50 | 23, 22, 5 |
| Fly.io | 13:44 | Fly.io's forum. The GitHub issues searched gave none | not counted, read in a drawn order | 50 | 34, 16, 0 |

## The rule for all five

**An answer is in when all of these hold.**

1. It replies to a question that somebody else asked in that thread. On Stack Exchange a posted answer to one's own question counts too.
2. It states, as a fact about the service, a limit, price, rate, size or yes/no that one of the chosen pages covers in at least one version, old or new. "I think" does not exclude it.
3. On Stack Exchange it was accepted or has a score of 1 or more. Elsewhere no vote is needed.
4. It dates from the first version of the page up to 22 December 2026.
5. The statement can be read alone, in one to four sentences copied word for word.

**Out:** measurements of one's own project, error messages that are only quoted, proposals and plans, figures for another product, repeats of the same statement by the same person in the same thread, and links without a stated fact.

**Whether an answer is out of date plays no part.** This sentence stood in every rule.

**A machine filter came first.** It only narrowed what was read: a figure or a word such as "free" or "unlimited" had to stand in the same sentence as a word for one of the subjects of the pages.

**The verdict** compares the answer with the pages in force when it was given, and with the pages of 22 December 2026. For GitHub Actions, Supabase and Fly.io the weakest fact decides if an answer states several, and for GitLab.com the one that replies to the question. The note on Cloudflare does not say. "Borderline" marks answers where another careful reader could decide otherwise.

**Staff** is somebody whom the forum or the repository marks as a member, or whose public profile or words say so. Some staff may stand under "other users".

## Each service

### Cloudflare Workers

- **Pages:** limits and pricing of the Workers documentation.
- **Searches:** all questions on Stack Overflow with the tags `cloudflare-workers`, `cloudflare-pages`, `cloudflare-kv`, `cloudflare-r2` or `wrangler`, and those tagged `cloudflare` with "worker" in them. Issues and discussions in eight repositories of Cloudflare and its framework adapter, and discussions anywhere on GitHub, with fixed terms: subrequests limit, CPU time limit, script size limit, worker size limit, startup time limit, free plan, paid plan, cron triggers limit, environment variables limit, 100,000 requests, memory limit 128, number of workers limit, simultaneous connections, body size limit, routes limit, pricing. Cloudflare's own forum answers automated readers with a challenge and was not used.
- **Draw:** more than 80 qualified, so all staff and bot answers stayed, and 37 of 51 answers by other users were drawn with one fixed seed.
- **10:31, before the second search:** the first one had found few answers. Terms were added from the units and error names on the pages, for example 1MB limit, "3 MiB", 10ms CPU, 128MB, "too many subrequests". Pull requests were left out.
- **10:36, before its results were read:** a search for a public support bot (Dosu) was added, because no bot had answered in Cloudflare's repositories.

### GitHub Actions

- **Pages:** limits, billing, caching and hosted runners in GitHub's documentation.
- **Searches:** all questions on Stack Overflow and DevOps Stack Exchange with the tags for GitHub Actions. Issues and discussions in eight repositories, and discussions in GitHub's community, with 40 fixed terms such as "6 hours" job limit, "10 GB" cache limit, "2,000 minutes", "14 GB" disk runner, self-hosted queued "24 hours". Comments of a support bot (Dosu) with nine more terms.
- **Draw:** staff and bot answers that qualify all stay. The comments of other users were put in an order by a fixed seed and read until the set had 60. That took the first 1,035 of 1,990.
- **11:53, before any answer was read:** Stack Overflow stopped answering, because its limit for one address was used up. About 3,500 questions from April 2023 to July 2025 are missing. Who counts as staff was put more exactly.
- **12:15, before any verdict:** none of 298 bot comments stated a limit, so a second search with more bots and other terms was added.
- **12:17, before any answer by other users was read:** the filter left about 3,100 of them, so a second filter asked for a number with a unit, or a word such as "free" or "billed".
- **12:17, after the first five extracts:** comments in threads about something else were passed over by machine. The order stayed.
- **12:25, after the reading:** from place 250 on, the list had shown only sentences with a word for a limit. That had not been planned. All comments up to place 1,049 were searched again, one missed answer was found, and it took the place of the last one.

### GitLab.com

- **Pages:** settings of GitLab.com, rate limits, compute minutes, storage and the limit of free users, and pages split off from these later.
- **Searches:** Stack Exchange with 24 fixed terms such as quota, minutes, repository size limit, artifacts expire, 10 GB, 400 minutes. Issues on gitlab.com with the same terms. Topics of the forum, chosen from its public list by words in their address, because its rules close the search to automated readers.
- **Draw:** all 27 staff answers stayed, and 13 of 32 by other users were drawn with one fixed seed.
- **11:52, before any verdict, after extracts from Stack Exchange had been seen:** two pages were added that had been split off from the chosen ones, on machine sizes and on minutes.
- **12:02, before any verdict:** a change that is announced and not yet in force counts as a plan and is out. Only 730 of 2,411 issues were read. We had sent more requests than GitLab allows, and stopped.

### Supabase

- **Pages:** eight, on billing, compute, database size, edge functions, storage, sign-in limits, realtime and the checklist for production.
- **Searches:** no terms. Every issue and every discussion with a comment in the public repositories of Supabase was fetched, because the search of GitHub knew only 192 of 14,152 discussions. Comments of public bots were searched with 11 terms.
- **Draw:** three lists, for bots, staff and other users, each put in an order by a fixed seed and read from the top: at most 5 bots, then half staff and half others. 290 of 867 staff comments and 840 of 3,121 by others were read.
- **14:26, before any answer by staff or other users was read:** none of 129 bot comments qualified, so a second search with 13 other terms and more bots was added. 14:34: it brought five.
- **14:36, before any verdict:** the reading had looked mainly for figures. Three more searches by machine and a second reading found three answers that had been missed. They took their places in the order, and the last ones went out.
- **About 14:40, while the verdicts were made:** a bot answer counts if it states the fact itself, also if the question had named it. The list did not change.
- **What the bots are:** coding assistants in repositories of other people, and no support bot of Supabase.

### Fly.io

- **Pages:** eight, on prices, plans that are no longer sold, the free plan, waived bills, scaling, machine sizes, volumes and managed Postgres. Until September 2026 the price tables are taken from archived copies of the same page.
- **Searches:** topics of the forum, chosen from its public list by words in their address, such as limit, quota, price, free, trial, volume with size. That gave 1,561 of 15,541. Issues in the GitHub organisation of Fly.io with fixed terms.
- **Draw:** two lists, staff and others, each put in an order by a fixed seed and read from the top until 34 staff answers and 16 others were in. That is the mix of the set on GitLab.com. 81 and 55 posts were read.
- **Before the first answer was read:** an older name of the page on the free plan was added.
- **While reading:** a yes/no counts if a chosen page speaks of the matter. Four posts that had been marked "out" came in after a second look at the wording of the rule. The list was closed before any verdict was read.

## What weakens the count

- **It is no sample of all public answers.** People who search for "limit" find threads about limits. Threads with a vague title are missing.
- **The contradictions are not independent.** By the agent's count 27 of the 43 at Cloudflare are about one thing, the largest size of a Worker, which went to 64 MiB on 4 September 2026. At GitLab.com 10 of 15 are about the size of a repository or of the machines. At Fly.io 12 of 28 are about free amounts, the trial and waived bills.
- **One reader.** For each set one AI agent wrote the rule, chose the answers and gave the verdicts. 97 of the 280 verdicts are borderline by its own mark. No person has checked them.
- **It was not blind.** The agent knew how the pages had changed while it chose. The rule and the seed did the choosing, but whether an answer qualifies is a judgement. While it collected the set on GitHub Actions it also saw a few lines of Putright's code and results by accident, after the rule was written.
- **The page may be wrong.** The verdict says what the page said, and not what the service did.
