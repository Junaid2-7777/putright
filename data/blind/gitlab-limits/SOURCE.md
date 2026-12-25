# GitLab.com: limits and quotas by plan

- Repository: https://gitlab.com/gitlab-org/gitlab (public), folder `doc/`
- Commit: `00fc7cf5e07b684a22a4829eea3fac440a83ebf3`, committed 2026-12-25 11:14:55 +11:00 (2026-12-25 00:14:55 UTC). It was the newest commit that touches `doc/` on the branch `master` at the time of fetching. The folder is named after its date.
- Fetched on 26 December 2026 as raw files, `https://gitlab.com/gitlab-org/gitlab/-/raw/COMMIT/doc/PATH`

## Licence

The file `LICENSE` of the repository at this commit says, word for word:

> \* All content residing under the "doc/" directory of this repository is licensed under "Creative Commons: CC BY-SA 4.0 license".

Its first line is `Copyright (c) 2011-present GitLab Inc.`

- Address: https://gitlab.com/gitlab-org/gitlab/-/blob/00fc7cf5e07b684a22a4829eea3fac440a83ebf3/LICENSE
- Text of the licence: https://creativecommons.org/licenses/by-sa/4.0/

The licence asks for attribution, a note of the changes (below), and the same licence for changed versions. The five files here are changed versions and stay under CC BY-SA 4.0.

## Files

| File here | Path in the repository | Published address | Last change of the file |
| --- | --- | --- | --- |
| `compute-minutes.md` | `doc/ci/pipelines/compute_minutes.md` | https://docs.gitlab.com/ci/pipelines/compute_minutes/ | 2026-11-04, `6b0db22b4919` |
| `storage-usage-quotas.md` | `doc/user/storage_usage_quotas.md` | https://docs.gitlab.com/user/storage_usage_quotas/ | 2026-12-04, `2d37cfaea207` |
| `gitlab-com-settings.md` | `doc/user/gitlab_com/_index.md` | https://docs.gitlab.com/user/gitlab_com/ | 2026-12-17, `54c3de31ae65` |
| `rate-limits.md` | `doc/user/gitlab_com/rate_limits.md` | https://docs.gitlab.com/user/gitlab_com/rate_limits/ | 2026-12-21, `5110d9405fee` |
| `free-user-limit.md` | `doc/user/free_user_limit.md` | https://docs.gitlab.com/user/free_user_limit/ | 2026-12-04, `2d37cfaea207` |

On 26 December 2026 the Markdown form of the five published pages (`index.md` under each address) was the same as these repository files, line for line, apart from the front matter and the title.

## Changes made

All were made by one script in the same way on all pages. No fact, number or word of the text was changed.

1. The front matter is gone. Its title is now the heading of the page. Its description is not shown on the published page and was left out.
2. The marks around the availability box are gone. Its lines (`Tier`, `Offering`) stand as a list.
3. Boxes for notes, feature flags and disclaimers became quoted blocks that begin with **Note:**, **Feature flag:** or **Disclaimer:**. The site shows an icon there, the word is added.
4. History boxes, which are folded up on the site, stand open under the word **History**.
5. Tabs stand one after the other, each under its title in bold.
6. Icons were left out, with the brackets around them.
7. The tick for yes in the GitLab Pages table became the word `Yes`.
8. Links became their text. The addresses behind them were left out.
9. Line breaks inside a paragraph, a list entry or a note were removed, so each stands on one line as on the site. Code blocks were left alone.
10. Tables: padding removed. Line breaks inside a cell became `; `.
11. Raised numbers are written with `^` (`2^10`).

None of the five files uses an include.

## Known oddities

These are in the original and were left as they are.

- `rate-limits.md` lists hourly and per-minute limits for Premium and Ultimate, but its note says that these limits, and those for a top-level group, are not in effect. The short summary on `gitlab-com-settings.md` doesn't mention that.
- `rate-limits.md` gives two limits for unauthenticated traffic from an IP address: 60 each hour (by plan) and 500 each minute (current table). Both apply, the lower one counts.
- `rate-limits.md` says that rate limiting responses of the Projects, Groups and Users APIs have no informational headers, and also that `Retry-After` can be up to 86,400 seconds for project and group creation.
- `rate-limits.md` limits sign-in attempts to 10 every 5 minutes, and protected paths, which include sign-in, to 10 each minute.
- The limit of 25 pipeline creation requests each minute is "for a project, user, or commit" in `rate-limits.md` and "per project, commit, and user" in `gitlab-com-settings.md`.
- `storage-usage-quotas.md` says a project becomes read-only when it exceeds the limit, but its example has projects read-only at exactly 10 GiB.
- The formula for the remaining excess storage in `storage-usage-quotas.md` doesn't give the 80% of the example below it.
- `storage-usage-quotas.md` describes buying storage under "Tier: Free" and sends Premium and Ultimate customers to their account team or support. `gitlab-com-settings.md` names buying storage for everybody near the limit.
- `free-user-limit.md` says that a personal project can have more than five users, and also that moving it to a group lets you have more than five. Its list of exceptions "in the Free tier" also names "Paid tiers".
- `gitlab-com-settings.md` has a missing space in the original: "`50`for each project".
- Sizes are given in GiB on some lines and in GB on others.
- The pages give no prices in money. They point to the GitLab pricing page.
