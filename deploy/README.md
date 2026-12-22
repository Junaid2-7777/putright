# Putting Putright on a server

**Not tried yet.** These steps follow from how the app runs on our own computer. Test them before anyone relies on them.

The app starts a sealed container for every check, so it needs a machine where it can run Docker itself. A small Linux server works. Hosts that only run your container, or only run functions, do not.

**Size.** Two processors, 8 GB of memory and 40 GB of disk. A proof may use up to 1.5 GB while it runs, and each release image takes about 0.5 GB.

1. Install Docker and uv, copy this repository to `/opt/putright`, and create a user called `putright` in the `docker` group. Anyone who can use Docker can control the machine, so give the server no other job.
2. Put the keys in `/opt/putright/.env`, readable only by that user:

   ```
   ADAPTION_API_KEY=...
   PUTRIGHT_DESK_KEY=...      # long and random; without it the desk only opens on the server itself
   ```

3. Run `uv sync --no-dev`, then import the public history as in the main README.
4. Copy `putright.service` to `/etc/systemd/system/`, then `systemctl enable --now putright`.
5. Install Caddy, put your domain in `Caddyfile`, and copy it to `/etc/caddy/`. Caddy gets the certificate by itself.
6. Open `https://your-domain/desk?key=...` once. The key moves into a cookie and leaves the address bar. The server log still holds that one address, so keep the log private.

**What visitors can cost you.** One person may ask 8 questions an hour, and everyone together 60. Set a spending limit at the model provider as well.

**Before you share the link,** open `/desk` in a private window. It must refuse you.
