# GitLab.com settings

- Tier: Free, Premium, Ultimate
- Offering: GitLab.com

These settings are used on GitLab.com, and are available to GitLab.com customers.

See some of these settings on the instance configuration page for GitLab.com.

## Account and limit settings

GitLab.com uses these account limits. If a setting is not listed, the default value is the same as for GitLab Self-Managed instances:

| Setting | GitLab.com default |
| --- | --- |
| Repository size including LFS - Free | 10 GiB |
| Repository size including LFS - Premium and Ultimate | 500 GiB |
| Maximum import size | 5 GiB |
| Maximum export size | 40 GiB |
| Maximum remote file size for imports from external object storages | 10 GiB |
| Maximum download file size when importing from source GitLab instances by direct transfer | 5 GiB |
| Maximum attachment size | 100 MiB |
| Maximum decompressed file size for imported archives | 25 GiB |
| Maximum push size | 5 GiB |

If you are near or over the repository size limit, you can:

- Reduce your repository size with Git.
- Purchase additional storage.

> **Note:** `git push` and GitLab project imports are limited to 5 GiB for each request through Cloudflare. Imports other than a file upload are not affected by this limit. Repository limits apply to both public and private projects.

## Backups

To back up an entire project on GitLab.com, you can export it:

- Through the UI.
- Through the API. You can also use the API to programmatically upload exports to a storage platform, such as Amazon S3.

With exports, be aware of what is and is not included in a project export.

To back up the Git repository of a project or wiki, clone it to another computer. All files uploaded to a wiki after August 22, 2020 are included when you clone a repository.

## CI/CD

GitLab.com uses these GitLab CI/CD settings. Any settings or feature limits not listed here use the defaults listed in the related documentation:

| Setting | GitLab.com | Default (GitLab Self-Managed) |
| --- | --- | --- |
| Artifacts CDN domain name | `cdn.artifacts.gitlab-static.net` |  |
| Artifacts maximum size (compressed) | 1 GB | See Maximum artifacts size. |
| Artifacts expiry time | 30 days unless otherwise specified | See Default artifacts expiration. Artifacts created before June 22, 2020 have no expiry. |
| Security scan finding retention | 30 days | See Security scan retention period. |
| Scheduled Pipeline Cron | `*/5 * * * *` | See Pipeline schedules advanced configuration. |
| Maximum jobs in a single pipeline | `500` for Free tier, `1000` for all trial tiers, `1500` for Premium, and `2000` for Ultimate. | See Maximum number of jobs in a pipeline. |
| Maximum jobs defined in a pipeline configuration | `3000` | See Maximum number of jobs defined in a pipeline configuration. |
| Maximum jobs in active pipelines | `500` for Free tier, `1000` for all trial tiers, `20000` for Premium, and `60000` for Ultimate. | See Number of jobs in active pipelines. |
| Maximum CI/CD subscriptions to a project | `2` | See Number of CI/CD subscriptions to a project. |
| Maximum number of pipeline triggers in a project | `25000` | See Limit the number of pipeline triggers. |
| Maximum pipeline schedules in projects | `10` for Free tier, `50` for all paid tiers | See Number of pipeline schedules. |
| Maximum pipelines for each schedule | `24` for Free tier, `288` for all paid tiers | See Limit the number of pipelines created by a pipeline schedule each day. |
| Maximum number of schedule rules defined for each security policy project | Unlimited for all paid tiers | See Number of schedule rules defined for each security policy project. |
| Pipeline archival | 1 year | Never. Jobs created before June 22, 2020 were archived after September 22, 2020. |
| Maximum test cases for each unit test report | `500000` | Unlimited. |
| Maximum registered runners | Free tier: `50` for each group and `50`for each project; All paid tiers: `1000` for each group and `1000` for each project | See Number of registered runners for each scope. |
| Limit of dotenv variables | Free tier: `50`; Premium tier: `100`; Ultimate tier: `150` | See Limit dotenv variables. |
| Maximum number of CI/CD inputs in a single pipeline | `20` | See Maximum number of CI/CD inputs. |
| Maximum pipeline variables in a pipeline | `1200` | See Limit pipeline variables. |
| Maximum size of a CI/CD variable value | `128 KiB`, or `1 MiB` for file type variables | See Limit CI/CD variable values. |
| Maximum CI/CD variables in a project | `8000` | See Group and project CI/CD variable limits. |
| Maximum CI/CD variables in a group | `1000` | See Group and project CI/CD variable limits. |
| Maximum job variables in a job | `200` | See Limit job variables. |
| Maximum variables in a pipeline schedule | `1200` | See Limit pipeline schedule variables. |
| Maximum downstream pipeline trigger rate (for a given project, user, and commit) | `350` each minute | See Maximum downstream pipeline trigger rate. |
| Maximum pipeline cancellation rate per pipeline (for a given user) | `5` each minute | See Pipeline cancellation rate limits. |
| Maximum pipeline cancellation rate per project (for a given user) | `120` each minute | See Pipeline cancellation rate limits. |
| Maximum pipeline retry rate per pipeline (for a given user) | `5` each minute | See Pipeline retry rate limits. |
| Maximum pipeline retry rate per project (for a given user) | `200` each minute | See Pipeline retry rate limits. |
| Maximum pipeline schedule change rate per user | `300` each minute | See Pipeline schedule management rate limits. |
| Maximum pipeline trigger token change rate per user | `300` each minute | See Pipeline trigger token management rate limits. |
| Maximum merge train removal rate per user | `30` each minute | See Merge train removal rate limits. |
| Maximum job retry rate per job (for a given user) | `3` each minute | See Job retry and manual job run rate limits. |
| Maximum job retry rate per project (for a given user) | `320` each minute | See Job retry and manual job run rate limits. |
| Maximum manual job run rate per job (for a given user) | `3` each minute | See Job retry and manual job run rate limits. |
| Maximum manual job run rate per project (for a given user) | `200` each minute | See Job retry and manual job run rate limits. |
| Maximum pipeline deletion rate per pipeline (for a given user) | `5` each minute | See Pipeline deletion rate limits. |
| Maximum pipeline deletion rate per project (for a given user) | `400` each minute | See Pipeline deletion rate limits. |
| Maximum job erasure rate per job (for a given user) | `5` each minute | See Job erasure rate limits. |
| Maximum job erasure rate per project (for a given user) | `400` each minute | See Job erasure rate limits. |
| Maximum job cancellation rate per job (for a given user) | `5` each minute | See Job cancellation rate limits. |
| Maximum job cancellation rate per project (for a given user) | `150` each minute | See Job cancellation rate limits. |
| Maximum runner job list rate filtered by completed status (for a given user) | `330` each minute | See Runner job list rate limits. |
| Maximum runner job list rate filtered to user projects (for a given user) | `330` each minute | See Runner job list rate limits for user projects. |
| Maximum runner managers listed (for a given user) | `300000` each minute | See Runner manager list rate limits. |
| Maximum number of downstream pipelines in a pipeline's hierarchy tree | `1000` | See Limit pipeline hierarchy size. |
| Maximum number of pipeline creation requests per project, commit, and user (per minute) | `25` | See pipeline creation rate limits. |

## Container registry

| Setting | GitLab.com | GitLab Self-Managed |
| :--- | :--- | --- |
| Domain name | `registry.gitlab.com` |  |
| IP address | `35.227.35.254` |  |
| CDN domain name | `cdn.registry.gitlab-static.net` |  |
| CDN IP address | `34.149.22.116` |  |
| Authorization token duration (minutes) | `15` | See increase container registry token duration. |

To use the GitLab container registry, Docker clients must have access to:

- The registry endpoint and GitLab.com for authorization.
- Google Cloud Storage (see IP ranges that Google makes available to users on the internet) or Google Cloud Content Delivery Network to download images.

GitLab.com is fronted by Cloudflare. For incoming connections to GitLab.com, you must allow CIDR blocks of Cloudflare (IPv4 and IPv6).

## Diff display limits

The settings for the display of diff files cannot be changed on GitLab.com. These limits apply to both the GitLab UI and API endpoints.

| Setting | Definition | GitLab.com |
| --- | --- | --- |
| Maximum diff patch size | The total size of the entire diff. | 200 KB |
| Maximum diff files | The total number of files changed in a diff. | 3,000 |
| Maximum diff lines | The total number of lines changed in a diff. | 100,000 |

Diff limits can be changed in GitLab Self-Managed.

## Email

Email configuration settings, IP addresses, and aliases.

### Confirmation settings

GitLab.com uses these email confirmation settings:

- `email_confirmation_setting` is set to **Hard**.
- `unconfirmed_users_delete_after_days` is set to three days.

### IP addresses

GitLab.com uses Mailgun to send emails from the `mg.gitlab.com` domain, and has its own dedicated IP addresses:

- `23.253.183.236`
- `69.72.35.190`
- `69.72.44.107`
- `159.135.226.146`
- `161.38.202.219`
- `192.237.158.143`
- `192.237.159.239`
- `198.61.254.136`
- `198.61.254.160`
- `209.61.151.122`

The IP addresses for `mg.gitlab.com` are subject to change at any time.

### Service Desk alias

GitLab.com has a mailbox configured for Service Desk with the email address: `contact-project+%{key}@incoming.gitlab.com`. To use this mailbox, configure the custom suffix in project settings.

## Gitaly RPC concurrency limits on GitLab.com

Per-repository Gitaly RPC concurrency and queuing limits are configured for different types of Git operations, like `git clone`. When these limits are exceeded, a `fatal: remote error: GitLab is currently unable to handle this request due to load` message is returned to the client.

A fetch or clone operation is concurrent when the operation starts before a previous operation finishes.

| Operation | GitLab.com limit |
| :--- | :--- |
| HTTP fetches and clones | 60 concurrent operations |
| SSH fetches and clones | 30 concurrent operations |

For administrator documentation, see limit RPC concurrency.

## GitLab Pages

Some settings for GitLab Pages differ from the defaults for GitLab Self-Managed:

| Setting | GitLab.com |
| --- | --- |
| Domain name | `gitlab.io` |
| IP address | `35.185.44.232` |
| Support for custom domains | Yes |
| Support for TLS certificates | Yes |
| Maximum site size | 1 GB |
| Number of custom domains for each GitLab Pages website | 150 |

The maximum size of your Pages site depends on the maximum artifact size, which is part of the GitLab CI/CD settings.

Rate limits also exist for GitLab Pages.

## GitLab.com at scale

In addition to the GitLab Enterprise Edition Linux package install, GitLab.com uses the following applications and settings to achieve scale. All settings are publicly available, as Kubernetes configuration or Chef cookbooks.

### Consul

Service discovery:

- `gitlab-cookbooks` / `gitlab_consul` · GitLab

### Fluentd

We use Fluentd to unify our GitLab logs:

- `gitlab-cookbooks` / `gitlab_fluentd` · GitLab

### Grafana

For the visualization of monitoring data:

- `gitlab-cookbooks` / `gitlab-grafana` · GitLab

### HAProxy

High Performance TCP/HTTP Load Balancer:

- `gitlab-cookbooks` / `gitlab-haproxy` · GitLab

### Prometheus

Prometheus completes our monitoring stack:

- `gitlab-cookbooks` / `gitlab-prometheus` · GitLab

### Sentry

Open source error tracking:

- `gitlab-cookbooks` / `gitlab-sentry` · GitLab

## GitLab-hosted runners

Use GitLab-hosted runners to run your CI/CD jobs on GitLab.com and GitLab Dedicated to seamlessly build, test, and deploy your application on different environments.

For more information, see GitLab-hosted runners.

## Hostname list

Add these hostnames when you configure allow-lists in local HTTP(S) proxies, or other web-blocking software that governs end-user computers. Pages on GitLab.com load content from these hostnames:

- `gitlab.com`
- `*.gitlab.com`
- `*.gitlab-static.net`
- `*.gitlab.io`
- `*.gitlab.net`

Documentation and GitLab company pages served over `docs.gitlab.com` and `about.gitlab.com` also load certain page content directly from common public CDN hostnames.

### Container registry hostname list

Add these additional hostnames to your allow-lists if you pull images from `registry.gitlab.com`:

- `*.storage.googleapis.com`
- `*.cdn.registry.gitlab-static.net`

## Imports

GitLab.com uses settings to limit importing data into GitLab.

### Default import sources

The import sources (migration tools) that are available to you by default depend on which GitLab you use:

- GitLab.com: All available import sources are enabled by default.
- GitLab Self-Managed: No import sources are enabled by default, and must be enabled.

### Import placeholder user limits

Imports into GitLab.com limit the number of placeholder users for each top-level namespace. The limits differ depending on your plan and seat count. For more information, see the table of placeholder user limits for GitLab.com.

## IP range

GitLab.com uses the IP ranges `34.74.90.64/28` and `34.74.226.0/24` for traffic from its Web/API fleet. This whole range is solely allocated to GitLab. Connections from webhooks or repository mirroring come from these IP addresses. You should allow these connections.

- Incoming connections - GitLab.com is fronted by Cloudflare. For incoming connections to GitLab.com, allow CIDR blocks of Cloudflare (IPv4 and IPv6).

- Outgoing connections from CI/CD runners - We don't provide static IP addresses for outgoing connections from CI/CD runners. However, these guidelines can help:
  - Linux GPU-enabled and Linux Arm64 runners are deployed into Google Cloud, in `us-central1`.
  - Other GitLab.com instance runners are deployed into Google Cloud in `us-east1`, `us-east4`, and `us-east5`.
  - macOS runners are hosted on AWS in the `us-east-1` region, with runner managers hosted on Google Cloud.

To configure an IP-based firewall, you must allow both AWS IP address ranges and Google Cloud IP address ranges.

## Maximum number of reviewers and assignees

Merge requests enforce these maximums:

- Maximum assignees: 200
- Maximum reviewers: 200

## Merge request limits

**History**

- Introduced in GitLab 17.10 with a feature flag named `merge_requests_diffs_limit`. Disabled by default.
- Enabled on GitLab.com in GitLab 17.10.
- Generally available in GitLab 19.0. Feature flag `merge_requests_diffs_limit` removed.

GitLab limits each merge request to 1000 diff versions. Merge requests that reach this limit cannot be updated further. Instead, close the affected merge request and create a new merge request.

### Diff commits limit

**History**

- Introduced in GitLab 17.11 with a feature flag named `merge_requests_diff_commits_limit`. Disabled by default.
- Generally available in GitLab 19.0. Feature flag `merge_requests_diff_commits_limit` removed.

GitLab limits each merge request to 1,000,000 (one million) diff commits. Merge requests that reach this limit cannot be updated further. Instead, close the affected merge request and create a new merge request.

## Password requirements

GitLab.com sets these requirements for passwords on new accounts and password changes:

- Minimum character length 8 characters.
- Maximum character length 128 characters.
- All characters are accepted. For example, `~`, `!`, `@`, `#`, `$`, `%`, `^`, `&`, `*`, `()`, `[]`, `_`, `+`, `=`, and `-`.

## Group creation

**History**

- Introduced in GitLab 18.0
- Introduced the GitLab SAAS administrator exception in GitLab 18.5

On GitLab.com, top-level group creation is only allowed through the UI. Only administrators can use the API to create top-level groups.

## Project and group deletion

Settings related to the deletion of projects and groups.

### Delayed group deletion

**History**

- Moved from GitLab Premium to GitLab Free in GitLab 18.0.
- Deletion period changed from seven days to 30 days in GitLab 18.0.2.

Groups are permanently deleted after a 30-day delay.

See how to view and restore groups marked for deletion.

### Delayed project deletion

**History**

- Moved from GitLab Premium to GitLab Free in 18.0.
- Increased deletion period from seven-days to 30 days in 18.0.2.

Projects are permanently deleted after a 30-day delay.

See how to view and restore projects marked for deletion.

### Dormant project deletion

Dormant project deletion is disabled on GitLab.com.

## Package registry limits

The maximum file size for a package uploaded to the GitLab package registry varies by format:

| Package type | GitLab.com |
| --- | --- |
| Conan | 5 GB |
| Generic | 5 GB |
| Helm | 5 MB |
| Machine learning model | 10 GB (uploads are capped at 5 GB) |
| Maven | 5 GB |
| npm | 5 GB |
| NuGet | 5 GB |
| PyPI | 5 GB |
| Terraform | 1 GB |

## Puma

GitLab.com uses the default of 60 seconds for Puma request timeouts.

## Rate limits on GitLab.com

Rate limits on GitLab.com vary by subscription plan and apply both per user and per top-level group. Each plan has an hourly limit that governs your usage and a per-minute burst limit, and the hourly limit takes precedence. Authenticated requests receive your plan's full allowance.

For each plan's limits, when they take effect, and how to handle a `429 Too Many Requests` response, see GitLab.com rate limits.

## Sidekiq

GitLab.com runs Sidekiq as an external process for Ruby job scheduling.

The current settings are in the GitLab.com Kubernetes pod configuration.

## SSH keys and authentication

Settings related to authentication with SSH. For information about maximum connections, see SSH maximum number of connections.

### Alternative SSH port

GitLab.com can be reached by using a different SSH port for `git+ssh`.

| Setting | Value |
| --- | --- |
| `Hostname` | `altssh.gitlab.com` |
| `Port` | `443` |

An example `~/.ssh/config` is the following:

```plaintext
Host gitlab.com
  Hostname altssh.gitlab.com
  User git
  Port 443
  PreferredAuthentications publickey
  IdentityFile ~/.ssh/gitlab
```

### SSH host keys fingerprints

Go to the current instance configuration to see the SSH host key fingerprints on GitLab.com.

1. Sign in to GitLab.
1. In the left sidebar, select **Help** > **Help**.
1. On the Help page, select **Check the current instance configuration**.

In the instance configuration, you see the **SSH host key fingerprints**:

| Algorithm | MD5 (deprecated) | SHA256 |
| --- | --- | --- |
| ECDSA | `f1:d0:fb:46:73:7a:70:92:5a:ab:5d:ef:43:e2:1c:35` | `SHA256:HbW3g8zUjNSksFbqTiUWPWg2Bq1x8xdGUrliXFzSnUw` |
| ED25519 | `2e:65:6a:c8:cf:bf:b2:8b:9a:bd:6d:9f:11:5c:12:16` | `SHA256:eUXGGm1YGsMAS7vkcx6JOJdOGHPem5gQp4taiCfCLB8` |
| MLDSA44_ED25519 | `ab:14:f5:7c:6a:b3:b0:ee:02:d0:65:17:9f:82:c7:b6` | `SHA256:GPQejtZppT30ZIAkUg/zDhPJ8CDF7Zrn7bBE0EJO+co` |
| RSA | `b6:03:0e:39:97:9e:d0:e7:24:ce:a3:77:3e:01:42:09` | `SHA256:ROQFvPThGrW4RuWLoL9tq9I9zJ42fK4XywyRtbOz/EQ` |

The first time you connect to a GitLab.com repository, one of these keys is displayed in the output.

### SSH key restrictions

GitLab.com uses the default SSH key restrictions.

### SSH `known_hosts` entries

To skip manual fingerprint confirmation in SSH, add the following to `.ssh/known_hosts`:

```plaintext
gitlab.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAfuCHKVTjquxvt6CM6tdG4SLp1Btn/nOeHHE5UOzRdf
gitlab.com ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQCsj2bNKTBSpIYDEGk9KxsGh3mySTRgMtXL583qmBpzeQ+jqCMRgBqB98u3z++J1sKlXHWfM9dyhSevkMwSbhoR8XIq/U0tCNyokEi/ueaBMCvbcTHhO7FcwzY92WK4Yt0aGROY5qX2UKSeOvuP4D6TPqKF1onrSzH9bx9XUf2lEdWT/ia1NEKjunUqu1xOB/StKDHMoX4/OKyIzuS0q/T1zOATthvasJFoPrAjkohTyaDUz2LN5JoH839hViyEG82yB+MjcFV5MU3N1l1QL3cVUCh93xSaua1N85qivl+siMkPGbO5xR/En4iEY6K2XPASUEMaieWVNTRCtJ4S8H+9
gitlab.com ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBFSMqzJeV9rUzU4kWitGjeR4PWSa29SPqJ1fVkhtj3Hw9xjLVXVYrU9QlYWrOLXBpQ6KWjbjTDTdDkoohFzgbEY=
gitlab.com ssh-mldsa44-ed25519 AAAAE3NzaC1tbGRzYTQ0LWVkMjU1MTkAAAVA0Uz39fSn2FbwvYI1Le2MiR8Xh7UrNeYM9n4jxTKNhkSqi3UwE1WqE45/Qbj2C8jvfi78FaveeBiz47OTBulQFW6e4AmDvsVfH7fRDjrY5Lcyrz8NgpEYcQncofqsA+ugWwtZ+zZQ/fdr9jxCkhQ3BLjGYFnKJofMOIeQRyQet/x4lwme1Q20AwqcDX/dMFE2bglT68M/86W06ShiQTSFYQV2FlgFdIUJDT4d+tFWVAAm6ywf+cZXHVwqdAqZeAGDLIuvpiqRmx5gb2KJlUwPe4XSGxe/tGIYcuCzRhONY2AX/VNKKHxDltf1p5myKenVRgJrIi3PpwXe12jlmDNDVSI3SCyhf55wTXhYBD/OZsxLDevIsffXcejwVud97h6JyH10NveKQjVa2aewkj01H7OgGx573EKpXe9CnImVZX3KZGYF5X5kcewgr868xjgZ68XdjrPMZvFmKjydQ8jBWz0lv22CD1Mq9UANNrDNRbbTC2UpngOVkGR3Ww+8Kqoa9QxTvuer0pOhBy29O20bEUlNY0z8ili38kgZfLdQA2P8RauifITDULMCF3Sm/70O7HKgz4gGNJxDmps3QVbXEfxjuemPVgCoGrce2ERX8nR1FaULpKAHhTDaB0e8eDWaCi4vcZQXo9RbieGBbwoFaYFbyfeVfvyFyg6hO/bHiyBpOdX7ndEtoLsY5I+lLqGaPFpOfh+8b0OFjRj+O7+jUW0NZXcvAYHZ51dRGImq/e1UK+o4UUrRkjDVE/+6QQuSP4qn07bOY0EHXzFufRwrKPq14ViCwfGbUO1tX+UVEeuvfz1IrcEzaFrNFcUT+CxXwPF/In85eRBoMR6tzvbjDsyZ9fyGNkrjMw92VcOHzBGgUKaMc1tRJZeWZGlwgMjhBKx1sf09Q/99LuqYeHwanRI+8PvjOaeE+gIRaIY9kRBeWbdGgYCj/jjmsjiXtxsEkZGWWiUnUGRMUU2UNIL2DvQ3ZcrM6/hB+QhOmotCM5Rmn2+U5sbvudvpTurpWGWOL7zoDOO5nJYQxEOCNrfPPCrcfdXKJyYhAZ90ibZBZ2DtNqlF56qWlUdQTJX0N6KUt+rWrmw6hVchVhwyjRf2LhYjrLfJvRvHow6jmmJ/5i8u2WcHWR9L30i0KqphNmNoxvB5u8GseTCdyVvHoYSsIzSH50d8pCAvP/GIQr6oAAfAGe3AAlJfwvAPyhKCEiy12ezOElj4i4UPTV7QBe2Jt6G0cYtdrfyPZYfuaoGh1+NCLBq5CaFoOWZxEc3NnX0gj7T040Ai+HMap4Jduure2r4+lSKY/hwe/EqcK7sErtzMvV2SsuE83pc+MEOtvMffN1DQrqLtiRd1tuwYAR5mhn6Gdylr+dNNlNuGzMX7+9salZ4nteChaHawBusSJBYSvQY5VdwxkeKz4QHOxnnv8scgmoqDsVkBKFvRPbLxklqqeN6BLcI4IFWJhX8HWb7VDyWFBxSxoPktyoD6FBrWwGO0d5zuZXieJm9/11ifVONA/PXKxWuPE833hG4wP7YrnXd0MptzEuA2lDDrufDpt9ZkfJBmht94jKAYiFMhT+qMn9lJnhj/7h8rb9Gx5FCsGRg9H2yblaffyVQHUT1zYJm4Nl+Krj8ovZ7oG+bQ0iXcTRmvxJwI6dZ2hLgf7WgdtH6P/MCFodOMFh6e695QB5g3S3frm5sAGPSg9fj7mtIEunrqPRul1RUMi1E89MdUroq1kD8GprQsvrBtOOmK3wsTvx5Iz8V+U6Ht+5wIPeXydfGEoDdREsso80yHCF9o
```

## Visibility settings

Projects, groups, and snippets have the Internal visibility setting disabled on GitLab.com.

## Webhooks

The following limits apply for webhooks.

### Rate limits

The number of times each minute that webhooks in a top-level namespace can be called. All project and group webhooks in the namespace share this limit. The limit varies depending on your plan and the number of seats in your subscription.

| Plan | Default for GitLab.com |
| --- | --- |
| GitLab Free | `500` |
| GitLab Premium, `99` seats or fewer | `1,600` |
| GitLab Premium, `100-399` seats | `2,800` |
| GitLab Premium, `400` seats or more | `4,000` |
| GitLab Ultimate and open source, `999` seats or fewer | `6,000` |
| GitLab Ultimate and open source, `1,000-4,999` seats | `9,000` |
| GitLab Ultimate and open source, `5,000` seats or more | `13,000` |

When the rate limit is reached, all webhooks in the namespace are temporarily disabled and automatically re-enabled in the next minute.

When rate limited, a badge appears next to the webhook in the webhook list. On the webhook edit page, a message states how many times per minute the namespace limit was exceeded and when webhooks are re-enabled.

System hooks managed by organization administrators can be called `500` times each minute for each organization. All system hooks in the organization share this limit. When the limit is reached, the organization's system hooks are temporarily disabled and automatically re-enabled in the next minute.

### Security policy limits

The maximum number of policies that you can add to a security policy project. These limits apply to each policy type individually. For example, you can have five merge request approval policies and five scan execution policies in the same security policy project.

| Policy type | Default limit |
| --- | --- |
| Merge request approval policies | Five policies per security policy project |
| Scan execution policies | Five policies per security policy project |
| Pipeline execution policies | Five policies per security policy project |
| Vulnerability management policies | Five policies per security policy project |

### Other limits

| Setting | Default for GitLab.com |
| :--- | :--- |
| Number of webhooks | 100 for each project, 50 for each group (subgroup webhooks are not counted towards parent group limits) |
| Maximum payload size | 25 MB |
| Timeout | 10 seconds |
| Parallel Pages deployments | 100 extra deployments (Premium tier), 500 extra deployments (Ultimate tier) |

For GitLab Self-Managed instance limits, see:

- Webhook rate limit.
- Number of webhooks.
- Webhook timeout.
- Parallel Pages deployments.
