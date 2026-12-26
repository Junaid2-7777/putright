# Putting Putright on the web

The [licence](../LICENSE) lets the organisers, mentors and judges of Future AGI Hacks run Putright. Anybody else needs permission first.

## The recorded run: plain files, no key

```bash
uv run putright demo --to my-site --address https://your-domain
```

This writes a folder of plain files that any web host can serve. `vercel.json` in it holds the clean addresses and the headers for Vercel. No model is connected, and what a visitor decides or writes stays in their own browser. So visitors cost nothing and never meet each other. We run it this way at [putright.vercel.app](https://putright.vercel.app).

A container can serve the same files:

```bash
docker build -t putright -f deploy/Dockerfile .
docker run -p 8080:8080 putright uv run --no-sync putright demo --host 0.0.0.0 --port 8080
```

It writes the files when it starts, so the first page takes a moment. We have not built the image again since `putright demo` changed on 25 December, so try it before you rely on it.

## Answers from pages: one container

This needs no Docker inside it, so any host that runs a container should do. We last built it on 23 December, on our own computer. Its start command has changed since, and we have never run it on a host.

```bash
docker build -t putright -f deploy/Dockerfile .
docker run -p 8080:8080 -v putright:/keep -e ADAPTION_API_KEY=... -e PUTRIGHT_DESK_KEY=... -e FORWARDED_ALLOW_IPS='*' -e PUTRIGHT_PROXIES=1 -e PUTRIGHT_OPTIONS="--look-every 6" putright
```

- `/keep` holds the ledger and the pages. Without a volume, a new container begins again. The traces lie in `/app/.cache`, outside of it, and are gone with the container.
- `PUTRIGHT_SERVICE` names a folder of `data/pages`, or one of your own under `/keep`. The default is `docker-hub`.
- Past answers are loaded at each start if the folder of the service holds `past-answers.csv` or `past-answers.json`. Without either, the desk begins empty. Those that come with `docker-hub` are made up.
- `PUTRIGHT_KEEP_DAYS` deletes closed answers after that many days. Without it they are kept for ever. [`.env.example`](../.env.example) says what it reaches.
- `PUTRIGHT_MOST_REPAIRS` is the number of different answers that the agent corrects for one change before it asks a person whether to go on. Empty means 200.
- **The first look at Docker's live pages waits for a person once,** because its page about plans is much shorter today than in the stored copy of April 2025. The desk says so, and "Use what is there now" accepts the page.
- `PUTRIGHT_COMMIT` names the version in every trace. The image holds no Git history, so without it that field stays empty.
- `--open-desk` lets anyone look at the desk. Only the key can decide. Use it for made-up answers and public data only.
- `PUTRIGHT_PROXIES` is the number of proxies between the visitor and the container. It is 1 on most hosts. Each proxy adds the address it saw to the end of `X-Forwarded-For`, and the app counts from there, because a visitor can write anything in front. Set it too high and visitors can invent addresses. The setting is 1 when `FORWARDED_ALLOW_IPS` is `*`. Without either, all visitors count as one address and share 8 questions an hour.

### A service of your own

1. On your own computer, let Putright read your pages and propose the words of your service. Then read `my-service/service.json` once.

   ```bash
   uv run putright new my-service --name "My service" https://example.com/pricing https://example.com/limits
   ```

2. If you have past answers, put them into the same folder as `past-answers.csv`, with the columns `question`, `answer` and `date`, and `person` and `open` if you know them.
3. Copy the folder into a volume. Each service needs a volume of its own, because the ledger in it belongs to one service.

   ```bash
   docker run --rm -v my-service:/keep -v "$PWD/my-service:/mine:ro" putright cp -r /mine /keep/my-service
   ```

4. Start it as above, with `-v my-service:/keep -e PUTRIGHT_SERVICE=my-service`.

If something is missing, the container stops and says what. We ran its start command on our own computer, without the container, for a service that has past answers and for one that has none. Step 3 has not been tried.

## Answers with code: a server of its own

**Not tried yet.** These steps follow from how the app runs on our own computer. Test them before anyone relies on them.

The app starts a sealed container for every check, so it needs a machine where it can run Docker itself. A small Linux server works. Hosts that only run your container, or only run functions, do not.

**Size.** Two processors, 8 GB of memory and 40 GB of disk. A proof may use up to 1.5 GB while it runs. The release images on our own computer take 0.5 to 0.9 GB each.

1. Install Docker and uv, copy this repository to `/opt/putright`, and create a user called `putright` who owns that folder and is in the `docker` group. `putright.service` expects uv at `/usr/local/bin/uv`. Anyone who can use Docker can control the machine, so give the server no other job.
2. Put the keys in `/opt/putright/.env`, readable only by that user:

   ```
   ADAPTION_API_KEY=...
   PUTRIGHT_DESK_KEY=...      # long and random; without it the app makes one
   PUTRIGHT_LABS=3            # sealed containers at once, each with up to 1.5 GB
   ```

   Packages that a repair needs on top are kept as images of up to 2.3 GB each. The newest 12 stay (`PUTRIGHT_ADDED_IMAGES`), and nothing is added when less than 5 GB is free.
3. Run `uv sync --no-dev`, then import the public history: `uv run python scripts/import_history.py run-llama/llama_index dosubot llama_index.core 2025-01-01 2026-12-22 answers`. It needs the `gh` command, signed in, and writes `data/answers.jsonl` again. The older answers in `year-2024.jsonl` need a call of their own with their dates.
4. Copy `putright.service` to `/etc/systemd/system/`, then `systemctl enable --now putright`.
5. Install Caddy, put your domain in `Caddyfile`, and copy it to `/etc/caddy/`. Caddy gets the certificate by itself.
6. Open `https://your-domain/desk?key=...` once. The key moves into a cookie and leaves the address bar. The app prints this link with the key each time it starts, so the log of the service holds it. Keep that log private.

**What visitors can cost you.** One address may ask or report 8 times an hour, and everyone together 60 times. Somebody with many addresses can still fill the hour, so set a spending limit at the model provider as well.

**Your bot.** The app and `Caddyfile` take up to 6 MB of past answers in one request, and at most 200 answers. Everybody else is held to 100 KB.

**What the server keeps.** Questions, answers and every agent step stay in `.cache/`. If you set Future AGI keys, the same steps go to that service as well. `uv run putright forget PERSON --db .cache/live.db` deletes one person. Stop the service first.

**Before you share the link,** open `/desk` in a private window. It must refuse you.
