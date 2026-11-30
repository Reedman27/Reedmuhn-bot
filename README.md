# 🤖 ReedMuhn Bot

**ReedMuhn** is a self-hosted Discord moderation and utility bot built with Python, `discord.py`, SQLite, FastAPI, and Docker.

It combines moderation, automation, server management, and a full web dashboard into one bot.

## ⚠️ Status

This is a self-hosted personal/hobby project that gets iterated on a lot, including with AI assistance. Most of it is tested and works, but treat it as **hit-and-miss**, not a polished commercial product:

- Some features may be half-finished, untested in production, or break on edge cases.
- Configuration through the web dashboard is generally more reliable than raw database edits, but neither is guaranteed bug-free.
- Back up your `data/` folder (the SQLite database) before updating.
- Issues and PRs are welcome, but there's no support SLA - use at your own risk.

## ✨ Features

- 🛡️ Moderation — warnings, kicks, bans, tempbans, timeouts, mutes, purges
- 📋 Numbered moderation cases and member history
- 🚨 AutoMod and raid detection
- 🔒 Emergency lockdown and security tools
- 🎫 Tickets and modmail
- 🚩 Reports
- 🔗 Invite tracking
- 🎭 Reaction roles and verification
- 👋 Welcome messages and autoroles
- 🎂 Birthdays
- 🔢 Counting
- 🔔 Reminders
- 📺 YouTube notifications
- 📡 Twitch and RSS/Atom notifications, live member/online/bot/channel counters
- 🧮 XP levels, economy (coins), and giveaways
- 🎙️ Temporary voice channels (creator permissions, temporary role, logging, one room per person)
- 📊 Server info on the dashboard Overview and `/serverinfo`
- 🎵 Music playback — queues, playlists, lyrics, effects, DJ role, 24/7 mode
- ⭐ Starboard
- 💡 Suggestions
- 🎉 Fun commands
- 📊 Server activity logging
- 🖥️ Full web dashboard
- 🤖 Optional AI integrations
- 💾 Persistent SQLite storage

---

**New here?** Read [docs/QUICKSTART.md](docs/QUICKSTART.md). Cogs are organized in feature folders - see [cogs/README.md](cogs/README.md).

## 🗂️ Repo layout

```
bot.py              entry point for the Discord bot
core/               shared code (fonts in core/assets/): db/ (the one database layer, one file per feature),
                    utils, scheduler, framework (cog loader), automod_checks,
                    redis_client, safe_feed, welcome_card
cogs/               bot features, one folder per area (moderation, community, fun,
                    music, notifications, utility, dashboard) - see cogs/README.md
webui/              FastAPI dashboard: main.py, routes/, templates/, static/, tests/
voicelink/          music engine (ported from Vocard, MIT); langs/ holds its translations
lavalink/           Lavalink image for the music feature
tests/              bot tests + requirements.txt for running them (dashboard tests: webui/tests/)
docs/               QUICKSTART, CHANGELOG, THIRD_PARTY_NOTICES, licenses/, screenshots/
```

## 📚 Documentation

| Document | For |
|---|---|
| [INSTALL.md](INSTALL.md) | Step-by-step install on a fresh Fedora machine with Podman (beginner friendly) |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Running it as a service, HTTPS access, upgrades, backups, production readiness |
| [CONFIGURATION.md](CONFIGURATION.md) | Every `.env` setting, what it does, defaults |
| [AUDIT.md](AUDIT.md) | Latest code audit: findings, fixes, test results, known limitations |
| [docs/QUICKSTART.md](docs/QUICKSTART.md) | First things to configure on the dashboard |

## 🧪 Tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r webui/requirements.txt -r tests/requirements.txt
.venv/bin/python -m pytest tests          # bot
.venv/bin/python -m pytest webui/tests    # dashboard
```

---

# 🐳 Installation (quick version)

Full walkthrough: **[INSTALL.md](INSTALL.md)**. You need a Discord application
(bot token, OAuth2 client ID/secret, a redirect URL, and all three privileged
gateway intents enabled - see INSTALL.md step 3).

### Fedora / Podman

```bash
sudo dnf install -y podman podman-compose git openssl
git clone https://github.com/Reedman27/Reedmuhn-bot.git
cd Reedmuhn-bot
mkdir -p data/redis data/lavalink-plugins
cp .env.example .env && chmod 600 .env
nano .env        # DISCORD_TOKEN, DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET, DISCORD_REDIRECT_URI
podman-compose build
podman-compose up -d
podman logs -f mybot
```

### Docker

The same files work with Docker: `docker compose up -d --build`.

### Pre-built images

`podman-compose pull && podman-compose up -d` (or `docker compose pull && docker compose up -d`)
uses the images published from `main` to Docker Hub instead of building.

Dashboard login is **Discord OAuth2** - there is no dashboard password in
production. In the Developer Portal add the exact `DISCORD_REDIRECT_URI` under
OAuth2 → Redirects. The dashboard requests only `identify` and `guilds` and lists
a server only when (1) the bot is installed there and (2) you own it or have
**Manage Server** / **Administrator** there; this is re-checked against Discord
for every page, so changing the server ID in the URL doesn't bypass it.

For remote access use Tailscale Funnel or another HTTPS reverse proxy, set
`WEBUI_HTTPS_ONLY=1`, and don't publish port 8490 to the internet over plain
HTTP (see [DEPLOYMENT.md](DEPLOYMENT.md#4-remote-access-https)).

---

# 🔄 Updating

```bash
sh scripts/backup-db.sh                 # back up the database first
git pull
podman-compose build && podman-compose up -d
```

With pre-built images: `podman-compose pull && podman-compose up -d`.

### 💾 Your data

ReedMuhn stores persistent data in the `data/` directory - mainly
`data/bot.db`. **Do not delete `data/` when updating.** The schema upgrades
itself on start. Back it up with `scripts/backup-db.sh` (safe while running);
see [DEPLOYMENT.md](DEPLOYMENT.md#6-backups) for nightly backups and restore.

---

# 🌐 Dashboard

Once ReedMuhn is running, open:

```text
http://YOUR-SERVER-IP:8490
```

The dashboard lets you configure most ReedMuhn features without manually entering Discord IDs.

### Dashboard layouts

The original ReedMuhn dashboard remains the default. The Style selector in the
top bar switches between **Original**, **Wii** (a channel menu with a clock bar)
and **PS3** (an XMB-style category row over slow waves). The choice is saved in
the current browser only; it does not change server settings, bot permissions,
routes, or stored data. All styles use the same dashboard pages and backend, and
the Wii and PS3 menus are built from the already permission-filtered sidebar, so
staff users never see pages the original navigation would hide.

### Logging channel names

Automatic private log destinations use the `🔒┊` prefix for every category,
for example `🔒┊report-logs`, `🔒┊member-logs`, and `🔒┊message-logs`.
When automatic setup encounters a channel created by an older release without
the prefix, it reuses that channel and renames it when Discord permits. A
custom channel chosen manually is left as-is.

### Screenshots

Not included yet - drop your own in `docs/screenshots/` (see that folder's
README) and link them here, e.g.:

```markdown
![Dashboard overview](docs/screenshots/overview.png)
![Temporary Voice settings](docs/screenshots/tempvoice.png)
```

---

# 🎵 Music

ReedMuhn includes a dedicated `/music` command group using the Vocard-derived
Voicelink engine and a separate Lavalink audio node. Music data (playlists,
history, per-guild settings) is stored in the existing SQLite database; no
external database service is required.

### Commands

- `/music` — connect, play, search, pause/resume, skip, queue, volume, loop,
  shuffle, seek/rewind/forward, lyrics, filters, and more
- `/music playlist` — create, list, add to, play, and delete saved playlists

### Configuration

Per-server settings (default volume, DJ role, 24/7 mode) are configured from
the **Music** page in the web dashboard, under a guild's sidebar. Bot-wide
defaults are set via optional environment variables in `.env`:

| Variable | Default | Purpose |
|---|---|---|
| `LAVALINK_HOST` | `lavalink` | Hostname of the Lavalink node (the compose service name) |
| `LAVALINK_PORT` | `2333` | Lavalink's REST/WS port |
| `LAVALINK_PASSWORD` | *(none - optional)* | Turns music on. Shared secret with the Lavalink container (start it with `docker compose --profile music up -d`). Blank = the bot runs normally and the music cog shows as off in the boot report. |
| `MUSIC_SEARCH_PLATFORM` | `youtube` | Default source for bare (non-URL) search queries |
| `MUSIC_LYRICS_PLATFORM` | `lrclib` | Lyrics provider |
| `MUSIC_MAX_QUEUE` | `1000` | Max tracks per guild queue |
| `MUSIC_MAX_PLAYLISTS` | `10` | Max saved playlists per user |
| `MUSIC_MAX_TRACKS` | `500` | Max tracks per saved playlist |
| `MUSIC_INACTIVE_CLEANUP` | `600` | Seconds of inactivity before the bot leaves an idle voice channel |

Self-deafen (whether the bot joins voice channels deafened) is **off by
default** and is toggled per-server from the same Music dashboard page, not
from `.env`. A background loop re-applies the saved setting every 30 seconds,
so it self-corrects if something else changes the bot's voice state.

### Troubleshooting: no audio / "Sign in to confirm you're not a bot"

YouTube periodically tightens its bot detection, and Lavalink's
[`youtube-source`](https://github.com/lavalink-devs/youtube-source) plugin
(configured in `lavalink/application.yml`) is what has to keep up. If
`/music play` connects to voice fine but nothing plays, check the Lavalink
container's logs for errors like `AllClientsFailedException`, `Sign in to
confirm you're not a bot`, or `No supported audio streams available`:

```bash
podman logs mybot-lavalink        # or: docker logs mybot-lavalink
```

That's this issue, not a bug in ReedMuhn's own code. Fixes, roughly in order
of effort:

1. **Update the client list.** YouTube breaks individual InnerTube clients
   over time; check the plugin's own
   [client table](https://github.com/lavalink-devs/youtube-source#available-clients)
   for the current recommended set and update `plugins.youtube.clients` in
   `lavalink/application.yml`.
2. **Enable OAuth** — the most reliable fix once client-list updates alone
   stop helping. Under `plugins.youtube` in `lavalink/application.yml`:
   ```yaml
   oauth:
     enabled: true
     # refreshToken: ""   # add this once you have one - see below
   ```
   Redeploy, then watch `podman logs -f mybot-lavalink` for a Google
   device-login URL and a short code (this needs
   `logging.level.dev.lavalink.youtube.http.YoutubeOauth2Handler: INFO`,
   already set in the shipped config). Open that URL, sign in with a **burner
   YouTube account, not your main one** — the plugin's own docs warn this can
   get an account rate-limited or banned — and enter the code. The same log
   stream then prints a `refreshToken`; paste it into the `refreshToken:`
   line above and redeploy once more. Without a saved `refreshToken`, every
   container restart demands the device flow be redone by hand.
3. **poToken** is a lighter, no-login alternative that only helps the
   `WEB`/`WEBEMBEDDED` clients and needs periodic regeneration — see the
   plugin's [poToken docs](https://github.com/lavalink-devs/youtube-source#using-a-potoken)
   if OAuth isn't an option for you.

### Credit

The project gives explicit credit to Vocard Development / ChocoMeow (MIT) and
keeps the original Vocard license. See `docs/THIRD_PARTY_NOTICES.md`.

### Lavalink image

The Lavalink node is published as the `:lavalink` tag in the same repo as
the bot/webui images:

`docker.io/<your-dockerhub-user>/reedmuhn-bot:lavalink`

The GitHub Actions workflow `.github/workflows/lavalink-publish.yml` is intended
for a dedicated `lavalink` branch. Changes under `lavalink/` on that branch
publish only the Lavalink image. The normal `main` workflow publishes the bot
and WebUI images.

`lavalink/application.yml` and `lavalink/Dockerfile` are baked into the image
at build time — there's no config file sitting on the host to hot-edit. Two
ways to change it:

- **Test locally first, without publishing anything.** From your clone, with
  your edit already made to `lavalink/application.yml`:
  ```bash
  podman build -t docker.io/<your-dockerhub-user>/reedmuhn-bot:lavalink ./lavalink
  podman-compose up -d lavalink   # or: docker compose up -d lavalink
  ```
  This only replaces your local image cache — nothing is pushed to Docker Hub
  or Git, so it can't affect anyone else. Just don't re-run your normal
  update script/`compose pull` afterwards, since that will pull the published
  image and overwrite your local one.
- **Publish for real, once you're confident.** Push the change to the
  `lavalink` branch (it doesn't need to be merged into `main`) to trigger the
  workflow above. This rebuilds only the `:lavalink` tag — the `:bot` and
  `:webui` images are untouched — but it's still the one shared `:lavalink`
  tag, so anyone else pulling it will get your change on their next update.

# ⚡ Redis (fast/temporary state)

SQLite (`data/bot.db`) stays the source of truth for anything permanent -
warnings, cases, tickets, economy balances, music settings, etc. A small
Redis instance handles data that's fine to lose: short cooldowns (XP gain,
`/extras work`), rate limits, and WebUI<->bot wake signaling via Redis pub/sub.

Docker Hub installs get this automatically - `docker-compose.yml` already
includes a `redis` service, only reachable from the other containers on the
compose network (never published to the host). There's nothing to configure;
`REDIS_URL` is set for you.

Redis is optional at the code level: if it is unavailable, cooldowns and
rate-limit state fall back to memory (reset on restart) and WebUI actions
remain safe because their SQLite queues are the source of truth. The bot and
dashboard reconnect to Redis automatically when it comes back. When Redis is available, the
WebUI publishes a small `webui:wake` notification after queueing an action, and
the bot immediately wakes the matching worker instead of waiting for its next
poll interval. The normal SQLite polling loop remains in place as the reliable
fallback.

# 🔐 Security

See [`.github/SECURITY.md`](.github/SECURITY.md) for the current security model and the
history of vulnerabilities found and fixed. See
[`docs/CHANGELOG.md`](docs/CHANGELOG.md) for everything else that's changed.

# 🤝 Contributing

Bug reports, suggestions, and pull requests are welcome.

If you find a bug or have an idea, open an issue on GitHub.

# 📜 License

ReedMuhn Bot is licensed under **MIT**.

See [`LICENSE`](LICENSE) for the full license.

---

**ReedMuhn Bot — One bot. One dashboard. Your server. ❤️**
