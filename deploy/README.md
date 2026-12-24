# Putting Putright on the web

The [licence](../LICENSE) lets the judges of Future AGI Hacks run Putright. Anybody else needs permission first.

## The recorded run: one container, no key

```bash
docker build -t putright -f deploy/Dockerfile .
docker run -p 8080:8080 -e FORWARDED_ALLOW_IPS='*' -e PUTRIGHT_PROXIES=1 putright uv run --no-sync putright demo --public --host 0.0.0.0 --port 8080
```

A browser gets its own copy of the run with its first decision and is the operator in it, so visitors can approve and decline without meeting each other. Whoever only reads shares one copy. No model is connected, so visitors cost nothing. 200 copies took 130 MB on our own computer. At most 300 are kept, and at most 60 for one address. When there is no room, the address with the most copies loses its oldest. All of them go when the container stops.

`PUTRIGHT_PROXIES` is the number of proxies between the visitor and the container. It is 1 on most hosts. Each proxy adds the address it saw to the end of `X-Forwarded-For`, and the app counts from there, because a visitor can write anything in front. Set it too high and visitors can invent addresses. The setting is 1 when `FORWARDED_ALLOW_IPS` is `*`. Without either, all visitors count as one.

## Answers from pages: one container

This needs no Docker inside it, so any host that runs a container will do. It used 120 MB of memory when we ran it on our own computer. We have not tried it on a host.

```bash
docker build -t putright -f deploy/Dockerfile .
docker run -p 8080:8080 -v putright:/keep -e ADAPTION_API_KEY=... -e PUTRIGHT_DESK_KEY=... -e FORWARDED_ALLOW_IPS='*' -e PUTRIGHT_PROXIES=1 -e PUTRIGHT_OPTIONS="--look-every 6" putright
```

- `/keep` holds the ledger and the pages. Without a volume, a restart begins again.
- `PUTRIGHT_SERVICE` names a folder of `data/pages`. The default is `docker-hub`.
- `--open-desk` lets anyone look at the desk. Only the key can decide. Use it for made-up answers and public data only.
- `PUTRIGHT_PROXIES` as above. Set wrong, all visitors count as one address and share 8 questions an hour.

## Answers with code: a server of its own

**Not tried yet.** These steps follow from how the app runs on our own computer. Test them before anyone relies on them.

The app starts a sealed container for every check, so it needs a machine where it can run Docker itself. A small Linux server works. Hosts that only run your container, or only run functions, do not.

**Size.** Two processors, 8 GB of memory and 40 GB of disk. A proof may use up to 1.5 GB while it runs, and each release image takes about 0.5 GB.

1. Install Docker and uv, copy this repository to `/opt/putright`, and create a user called `putright` in the `docker` group. Anyone who can use Docker can control the machine, so give the server no other job.
2. Put the keys in `/opt/putright/.env`, readable only by that user:

   ```
   ADAPTION_API_KEY=...
   PUTRIGHT_DESK_KEY=...      # long and random; without it the app makes one and prints the link when it starts
   PUTRIGHT_LABS=3            # sealed containers at once, each with up to 1.5 GB
   ```

   Added packages are kept as images of 1 to 2 GB each. The newest 12 stay (`PUTRIGHT_ADDED_IMAGES`), and nothing is added when less than 5 GB is free.
3. Run `uv sync --no-dev`, then import the public history: `uv run python scripts/import_history.py run-llama/llama_index dosubot llama_index.core 2025-01-01 2026-12-22 answers`. It needs the `gh` command, signed in, and writes `data/answers.jsonl` again.
4. Copy `putright.service` to `/etc/systemd/system/`, then `systemctl enable --now putright`.
5. Install Caddy, put your domain in `Caddyfile`, and copy it to `/etc/caddy/`. Caddy gets the certificate by itself.
6. Open `https://your-domain/desk?key=...` once. The key moves into a cookie and leaves the address bar. The server log still holds that one address, so keep the log private.

**What visitors can cost you.** One address may ask or report 8 times an hour, and everyone together 60 times. Somebody with many addresses can still fill the hour, so set a spending limit at the model provider as well.

**What the server keeps.** Questions, answers and every agent step stay in `.cache/`. If you set Future AGI keys, the same steps go to that service.

**Before you share the link,** open `/desk` in a private window. It must refuse you.
