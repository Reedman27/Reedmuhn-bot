# Deploying Reedmuhn

For a first-time, step-by-step install see `INSTALL.md`. This document is the
operator reference for a self-hosted copy: how the stack fits together,
running it as a service, HTTPS, upgrades, backups, and what is and isn't
production-ready.

Examples use **rootless Podman** (`podman-compose`, `podman ...`), the
maintainer's setup. **Docker works with the same files**: replace
`podman-compose` with `docker compose` and `podman` with `docker`;
Docker-specific differences are noted where they exist. A fuller explanation
of the components is in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## 1. Architecture

```
                 Discord gateway + REST
                          ▲
                          │ (outbound only)
   ┌──────────────────────┴───────┐        ┌───────────────────────┐
   │ mybot  (bot.py, discord.py)  │◀──────▶│ mybot-lavalink :2333  │  music profile only
   │  • 40 feature cogs           │  ws    │  (Java 21, Lavalink 4)│  internal network
   │  • scheduler, queue workers  │        └───────────────────────┘
   └──────┬───────────────▲───────┘
          │ SQLite (WAL)  │ Redis pub/sub "webui:wake" + cooldowns
          ▼               │
   ./data/bot.db   ┌──────┴─────────────┐
          ▲        │ mybot-redis :6379  │  internal network only
          │        └──────▲─────────────┘
   ┌──────┴───────────────┴───────┐
   │ mybot-webui (FastAPI) :8080  │──▶ published as host port 8490
   │  Discord OAuth2 login        │
   └──────────────────────────────┘
```

* **SQLite is the source of truth.** The bot and dashboard share
  `./data/bot.db`. The dashboard has no Discord connection: it writes
  requests into queue tables, the bot executes them.
* **Redis is an accelerator, not a dependency.** It stores cooldowns /
  rate limits and carries a "wake up" signal so dashboard actions run
  instantly instead of on the next 2-second poll. If Redis is down, the bot
  uses in-memory cooldowns (reset on restart) and polling; it reconnects
  automatically (retries every 30 s).
* **Lavalink is optional.** Without `LAVALINK_PASSWORD` the music cog is off.
  The bot reconnects to Lavalink forever with backoff, so start order
  doesn't matter.
* Only the dashboard is published to the host. Redis and Lavalink are on the
  internal compose network only.
* **Containers have few privileges.** No process can gain new ones, the bot
  and dashboard run as an ordinary user, and their code is read-only to that
  user; only `data/` is writable.

## 2. First deployment

```bash
# install podman + podman-compose (or Docker) and git first - see INSTALL.md step 1
git clone https://github.com/Reedman27/Reedmuhn-bot.git ~/Reedmuhn-bot
cd ~/Reedmuhn-bot
mkdir -p data/redis data/lavalink-plugins
cp .env.example .env && chmod 600 .env && nano .env    # see CONFIGURATION.md
```

Without music:

```bash
podman-compose build
podman-compose up -d
```

With music:

```bash
echo "LAVALINK_PASSWORD=$(openssl rand -hex 24)" >> .env   # once
podman unshare chown 322:322 data/lavalink-plugins          # once
podman-compose --profile music build
podman-compose --profile music up -d
```

Verify:

```bash
podman ps --format "table {{.Names}}\t{{.Status}}"
podman healthcheck run mybot-webui && echo webui-healthy
podman exec mybot-redis redis-cli ping
curl -s http://127.0.0.1:8490/healthz; echo
podman logs --tail 50 mybot
```

## 3. Start automatically at boot

**Docker:** `sudo systemctl enable --now docker` is enough - the Docker
service restarts containers that have `restart: unless-stopped`.

**Rootless Podman:** rootless containers stop when you log out and don't come back after a reboot
unless you enable "lingering" and add a small systemd **user** service.

```bash
loginctl enable-linger "$USER"
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/reedmuhn.service <<'EOF'
[Unit]
Description=Reedmuhn Discord bot (podman-compose)
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=%h/Reedmuhn-bot
# Remove "--profile music" on both lines if you don't use music.
ExecStart=/usr/bin/podman-compose --profile music up -d
ExecStop=/usr/bin/podman-compose --profile music stop
TimeoutStartSec=600
TimeoutStopSec=120

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now reedmuhn.service
systemctl --user status reedmuhn.service --no-pager
```

**Quadlets instead of compose** (`~/.config/containers/systemd/*.container`): a
quadlet does not use the compose `restart:` line. Give every `.container` file
these, or a crash or a watchdog exit leaves it stopped:

```ini
[Container]
# Podman 4.7+: kill the container when its healthcheck fails, so Restart= below brings it back.
HealthOnFailure=kill
# Same hardening as docker-compose.yml.
NoNewPrivileges=true

[Service]
Restart=always
RestartSec=10
```

For the bot and dashboard units (not Redis or Lavalink) also drop the
privileges they don't use, under `[Container]`:

```ini
DropCapability=all
AddCapability=CHOWN DAC_OVERRIDE FOWNER SETGID SETUID
```

A quadlet doesn't read `docker-compose.yml`, so settings that compose passes
on have to be written in the unit. For example, `MUSIC_ALLOW_DIRECT_LINKS`
does nothing there; put `Environment=LAVALINK_SERVER_SOURCES_HTTP=true` in the
Lavalink unit instead (see [CONFIGURATION.md](CONFIGURATION.md)).

Then `systemctl --user daemon-reload` and restart the units.

`restart: unless-stopped` in the compose file restarts a crashed container;
the service above brings the stack up after a reboot. Lingering also lets
Podman run the healthchecks (they use systemd user timers).

## 4. Remote access (HTTPS)

Do **not** publish port 8490 to the internet over plain HTTP.

**Tailscale Funnel** (simplest; gives a public HTTPS URL - this is how the
hosted instance is published). Install Tailscale for your distribution from
<https://tailscale.com/download/linux>, then:

```bash
sudo systemctl enable --now tailscaled
sudo tailscale up
sudo tailscale funnel --bg 8490
tailscale funnel status          # shows https://<machine>.<tailnet>.ts.net
```

Then in `.env`:

```dotenv
DISCORD_REDIRECT_URI=https://<machine>.<tailnet>.ts.net/auth/discord/callback
WEBUI_HTTPS_ONLY=1
WEBUI_TRUST_PROXY=1
WEBUI_BIND_ADDRESS=127.0.0.1
```

Add the same redirect URL in the Developer Portal (OAuth2 → Redirects), then
`podman-compose up -d` to apply. Any other HTTPS reverse proxy (Caddy,
nginx) works the same way: proxy to `127.0.0.1:8490`.

## 5. Logs

```bash
podman logs -f mybot             # bot
podman logs -f mybot-webui       # dashboard
podman logs -f mybot-lavalink    # music server (YouTube errors show up here)
podman unshare tail -n 100 data/logs/errors.log   # persistent, rotated, secrets redacted
```

The bot also records audit events (commands, moderation, dashboard actions)
in the database; they're visible on the dashboard.

## 6. Backups

Only `data/bot.db` matters (everything else is recreated). Make a consistent
online copy - the bot can keep running:

```bash
cd ~/Reedmuhn-bot
sh scripts/backup-db.sh                 # writes ./backups/bot-YYYYmmdd-HHMMSS.db
```

Nightly at 04:17 via a user timer:

```bash
cat > ~/.config/systemd/user/reedmuhn-backup.service <<'EOF'
[Unit]
Description=Back up the Reedmuhn database

[Service]
Type=oneshot
WorkingDirectory=%h/Reedmuhn-bot
ExecStart=/bin/sh scripts/backup-db.sh
# keep the newest 14 backups
ExecStartPost=/bin/sh -c 'ls -1t backups/bot-*.db | tail -n +15 | xargs -r rm --'
EOF
cat > ~/.config/systemd/user/reedmuhn-backup.timer <<'EOF'
[Unit]
Description=Nightly Reedmuhn database backup

[Timer]
OnCalendar=*-*-* 04:17:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now reedmuhn-backup.timer
```

With Docker, run the script as `CONTAINER_ENGINE=docker sh scripts/backup-db.sh`
(and use `ExecStart=/usr/bin/env CONTAINER_ENGINE=docker /bin/sh scripts/backup-db.sh`
in the timer, or a cron job).

A backup contains everything the database does, including sign-in tokens,
modmail and AI keys, so the script makes the file readable by you only. Treat
it like a password.

Copy `backups/` off the machine occasionally (USB disk, another host).
Also keep a private copy of your `.env`.

### Restore

```bash
cd ~/Reedmuhn-bot
sh scripts/backup-db.sh || true     # safety copy of the current state (needs the bot to be running)
podman-compose --profile music stop
podman unshare sh -c 'cp backups/bot-YYYYmmdd-HHMMSS.db data/bot.db && rm -f data/bot.db-wal data/bot.db-shm'
podman-compose --profile music up -d
```

## 7. Upgrading

```bash
cd ~/Reedmuhn-bot
sh scripts/backup-db.sh                       # always back up first
git pull
podman-compose --profile music build
podman-compose --profile music up -d          # recreates changed containers
podman logs --tail 50 mybot                   # check "Cogs: ... loaded"
```

The database schema upgrades itself on start (new tables/columns are added;
nothing is dropped). To roll back: `git checkout <previous-commit>`, rebuild,
and restore the backup you took if the new version changed data.

Using published images instead of building: `podman-compose pull && podman-compose up -d`.

## 8. Shutdown behaviour

`podman-compose stop` sends SIGTERM. The bot records a shutdown event,
cancels its background loops (the watchdog stands down during shutdown), disconnects music players, closes Redis and
Lavalink connections and exits (grace period 30 s). The dashboard (uvicorn)
handles SIGTERM itself. SQLite in WAL mode is crash-safe even on a hard kill.

## 9. Production readiness - honest assessment

| Area | Status |
|---|---|
| Container config, restart policy, persistent volume | ✅ Ready |
| Graceful shutdown | ✅ Cleans up on SIGTERM within the 30 s grace period |
| Healthchecks | ✅ All four services (bot = Discord heartbeat, webui = `/healthz`, redis = `PING`, lavalink = port) |
| Podman compatibility | ✅ Fully-qualified image names; SELinux labels (`:z`/`:Z`) present |
| Container privileges | ✅ `no-new-privileges` everywhere; bot and dashboard drop all capabilities except those needed to start as an ordinary user |
| Secrets handling | ✅ `.env` only, never baked into images, redacted from logs |
| Backups | ✅ Script + timer above (manual setup) |
| Dashboard auth | ✅ Discord OAuth, CSRF, per-server permission re-checks |
| Single-host design | ⚠️ One bot process, one SQLite file. Fine for a hobby/community bot on one machine; not designed for sharding or multiple replicas. |
| Unhealthy → restart | ✅ The bot restarts itself: a watchdog exits the process after 15 minutes without Discord (`WATCHDOG_TIMEOUT_SECONDS`), even if it is frozen, and the restart policy starts a new one. Crashed background loops are restarted within 30 s. Quadlets also need `Restart=always` and `HealthOnFailure=kill` (section 3). |
| Live Discord / Lavalink testing | ⚠️ Not performed in the audits (no credentials or Lavalink available). See `AUDIT.md`. |
| Lavalink image download | ✅ The build checks `Lavalink.jar` against a SHA-256 in `lavalink/Dockerfile`. The YouTube plugin, which Lavalink downloads itself at start, is pinned to a commit but has no checksum. |

Verdict: **ready for a self-hosted single-server deployment** once you have
done one live smoke test (log in, run a few commands, one dashboard action,
music if used).
