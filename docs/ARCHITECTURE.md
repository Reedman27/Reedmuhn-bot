# Architecture

Reedmuhn is two Python applications that share one SQLite database, plus two
supporting services. All four run as containers from `docker-compose.yml`.

```mermaid
flowchart LR
    user(["Dashboard user<br/>(web browser)"])
    members(["Server members<br/>(Discord app)"])

    subgraph discord ["Discord"]
        gateway["Gateway + REST API"]
        oauth["OAuth2 + user API"]
        voice["Voice servers"]
    end

    subgraph stack ["Reedmuhn containers (docker-compose.yml)"]
        webui["<b>webui</b> - mybot-webui<br/>FastAPI + Jinja2 dashboard<br/>port 8080, published as 8490"]
        bot["<b>discord-bot</b> - mybot<br/>discord.py, 40 cogs,<br/>scheduler + queue workers"]
        redis[("<b>redis</b> - mybot-redis<br/>cooldowns, rate limits,<br/>webui:wake pub/sub")]
        lavalink["<b>lavalink</b> - mybot-lavalink<br/>Lavalink 4 / Java 21<br/>(optional, music profile)"]
        db[("./data/bot.db<br/>SQLite, WAL mode")]
    end

    members -- "slash commands, messages" --> gateway
    gateway <-- "WebSocket events + REST calls" --> bot
    user -- "HTTPS (reverse proxy)" --> webui
    user -- "Sign in with Discord" --> oauth
    webui -- "code exchange, /users/@me, /users/@me/guilds" --> oauth
    webui <-- "settings + action queues" --> db
    bot <-- "settings, records, queues" --> db
    webui -- "publish wake-up" --> redis
    redis -- "subscribe" --> bot
    bot <-- "cooldowns" --> redis
    bot <-- "REST + WebSocket (password)" --> lavalink
    lavalink -- "audio" --> voice
```

## How the pieces talk

**The dashboard never talks to the Discord bot API.** It has no bot token. It
reads and writes the shared SQLite database:

1. You change a setting -> the dashboard writes it to SQLite. The bot reads
   settings from the same file when it needs them.
2. You trigger an action (kick, purge, post a message, emergency lockdown,
   ticket close...) -> the dashboard inserts a row into a queue table and
   publishes a small `webui:wake` message on Redis.
3. The bot's worker for that queue wakes up (instantly via Redis, or within
   about 2 seconds by polling if Redis is unavailable), checks that the
   person who asked may still do it in Discord, performs the action, and writes
   the result back.

The only Discord calls the dashboard makes are OAuth2 sign-in calls on behalf
of the signed-in user - see [`AUTHENTICATION.md`](AUTHENTICATION.md).

### Discord bot (`bot.py`, `core/`, `cogs/`)

* discord.py with slash commands only (39 top-level commands, ~200 including
  subcommands). Required gateway intents: members, presences, message
  content, moderation, invites.
* Features are **cogs** in `cogs/<area>/<feature>.py`, discovered
  automatically at start-up. A cog that fails to load is reported and
  skipped; it never stops the others. See [`cogs/README.md`](../cogs/README.md).
* `core/scheduler.py` runs durable timed events (tempban expiry, reminders,
  poll closing...) stored in SQLite, with retries.
* The bot caches each server's channels, roles and member names in SQLite so
  the dashboard can show names instead of IDs.

### Dashboard (`webui/`)

* FastAPI + Jinja2 server-rendered pages, plain JavaScript, no build step.
* Routes in `webui/routes/` mirror the cog folders.
* Discord OAuth2 login, server-side sessions, CSRF protection, per-server
  access levels (Full / Staff).
* Three layout styles (Original, Wii, PS3) and ~40 colour themes, chosen per
  browser - see [`DASHBOARD_LAYOUTS.md`](DASHBOARD_LAYOUTS.md).

### SQLite (`core/db/`)

* One file, `data/bot.db`, in WAL mode so both processes can use it at once.
* One mixin per feature area assembled into a single `Db` class; the same
  code is used by both containers.
* The schema is created and upgraded automatically at start-up (additive:
  new tables/columns, nothing dropped).
* It is the source of truth for everything permanent - back it up
  (`scripts/backup-db.sh`).

### Redis

Optional accelerator, never the source of truth:

* short cooldowns and rate limits (XP gain, economy, tickets, reports,
  suggestions, polls, vote-kicks, music lookups),
* the `webui:wake` pub/sub channel described above.

If Redis is missing or down, cooldowns fall back to process memory (reset on
restart), wake-ups fall back to polling, and both apps reconnect automatically
when it returns. It is reachable only inside the compose network.

### Lavalink (optional)

Music only. The bot sends play/queue commands to Lavalink over REST and a
WebSocket (authenticated with `LAVALINK_PASSWORD`); Lavalink fetches the audio
(YouTube via the `youtube-source` plugin, SoundCloud, Bandcamp, Twitch, Vimeo,
and direct links if you allow them) and streams it to Discord's voice servers. Reachable only inside the
compose network. See [`MUSIC.md`](MUSIC.md).

### Other outbound connections (bot only, when the feature is enabled)

YouTube RSS feeds, RSS/Atom feeds, the Twitch API, lyrics providers, and the
OpenAI-compatible AI provider each server configures. User-supplied feed and
AI URLs are restricted to public internet addresses.

## Repository layout

```
bot.py              bot entry point
core/               shared code: db/ (SQLite layer), scheduler, framework (cog loader),
                    requester (who asked, and may they?), roles (which roles may be
                    given out), redis_client, safe_feed, automod_checks, purge,
                    utils, welcome_card
cogs/               bot features, one folder per area
webui/              dashboard: main.py, routes/, templates/, static/, tests/
voicelink/          music engine (derived from Vocard, MIT; keeps its own notice)
lavalink/           Lavalink image (Dockerfile + application.yml)
tests/              bot tests (dashboard tests are in webui/tests/)
scripts/            backup-db.sh, gen_help_commands.py
docs/               guides, changelog, third-party notices
```

## Containers and data

| Service | Container | Image | Published port | Data |
|---|---|---|---|---|
| `discord-bot` | `mybot` | `docker.io/reedman27/reedmuhn-bot:bot` | none | `./data` (bot.db, logs/) |
| `webui` | `mybot-webui` | `docker.io/reedman27/reedmuhn-bot:webui` | `8490` -> 8080 | `./data` (bot.db, webui_secret_key) |
| `redis` | `mybot-redis` | `docker.io/library/redis:7-alpine` | none | `./data/redis` |
| `lavalink` | `mybot-lavalink` | `docker.io/reedman27/reedmuhn-bot:lavalink` | none | `./data/lavalink-plugins` |
