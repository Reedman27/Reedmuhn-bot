# Reedmuhn configuration reference

All configuration lives in **one file: `.env`**, next to `docker-compose.yml`.
`podman-compose` / `docker compose` read it and pass each value into the right
container. Start from the template:

```bash
cp .env.example .env
chmod 600 .env          # only your user can read it
nano .env               # or any editor
```

> **Never commit `.env` or paste it anywhere.** It is already in `.gitignore`
> and `.dockerignore`. The values below are placeholders, not real secrets.

After changing `.env`, re-create the containers so they see the new values:

```bash
docker compose up -d            # or: podman-compose up -d   (add --profile music if you use music)
```

Legend: **Required** = the stack refuses to start without it.
"Read by" = which container uses it.

---

## 1. Required

| Variable | Read by | What it is | Where to get it |
|---|---|---|---|
| `DISCORD_TOKEN` | bot | The bot's login token. | Developer Portal → your app → **Bot** → *Reset Token*. |
| `DISCORD_CLIENT_ID` | webui | OAuth2 client ID (dashboard sign-in). | Developer Portal → **OAuth2** → *Client ID*. |
| `DISCORD_CLIENT_SECRET` | webui | OAuth2 client secret. | Developer Portal → **OAuth2** → *Reset Secret*. |
| `DISCORD_REDIRECT_URI` | webui | Where Discord sends people back after sign-in. **Must exactly match** a Redirect in the Developer Portal and end in `/auth/discord/callback`. | You choose it. Examples: `http://192.168.1.50:8490/auth/discord/callback` (LAN only) or `https://bot.example.ts.net/auth/discord/callback` (Tailscale Funnel / reverse proxy). |

Compose prints e.g. `DISCORD_TOKEN_required_in_.env` and stops if one is empty.

## 2. Dashboard / network (optional)

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `WEBUI_HTTPS_ONLY` | `0` | webui | `1` marks the login cookie *Secure*. Set to `1` whenever people reach the dashboard over **https** (Tailscale Funnel, Caddy, nginx). Leave `0` for plain `http://` on your LAN, or login will not stick. |
| `WEBUI_TRUST_PROXY` | `0` | webui | `1` = trust `X-Forwarded-For` for client IPs in logs/lockout. Only safe when the dashboard port is **not** reachable directly - pair with `WEBUI_BIND_ADDRESS=127.0.0.1`. |
| `WEBUI_BIND_ADDRESS` | `0.0.0.0` | compose | Host interface that publishes port **8490**. `127.0.0.1` = only this machine (use behind a reverse proxy / SSH tunnel). |
| `WEBUI_PASSWORD` | *(unset)* | webui | **Development only.** A local password login used only when OAuth is *not* configured. Compose deliberately does not pass it to the container. |

## 3. Bot behaviour (optional)

| Variable | Default | Meaning |
|---|---|---|
| `DEV_GUILD_ID` | *(blank)* | A server ID. Slash commands sync **instantly** to that one server instead of globally (global sync can take up to an hour). Good while testing. Note: commands synced globally earlier still exist, so you may briefly see duplicates in that server. |
| `DASHBOARD_URL` | *(from `DISCORD_REDIRECT_URI`)* | The dashboard address the bot shows in `/setup` and in its hello message when it joins a server. |
| `BOOT_LOG_CHANNEL_ID` | *(blank)* | Channel ID where the bot posts a start-up report listing every feature module it loaded or failed to load. Use a private staff channel. |
| `DISABLED_COGS` | *(blank)* | Comma-separated features to skip, by file or `folder.file`, e.g. `music,fun.polls`. |
| `SOURCE_CODE_URL` | *(blank)* | Where `/source` and the dashboard's "Source code" link point. Blank = the upstream repo. **If you fork and modify Reedmuhn and run it for other people, set this to your own fork** - the AGPLv3 (section 13) requires you to offer those users your modified source. |
| `FEED_RETENTION_DAYS` | `0` | Also delete Channel Feed rows older than N days (`0` = only the built-in caps). |
| `LOG_MAX_BYTES` | `10485760` | Size of each rotated log file in `data/logs/` (10 MB). |
| `LOG_BACKUP_COUNT` | `10` | How many rotated log files to keep. |
| `WATCHDOG_TIMEOUT_SECONDS` | `900` | If the bot has not been connected to Discord for this long, it exits with status 1 so the restart policy starts a fresh process (works even if the bot is frozen). `0` turns it off; values under 180 are raised to 180. |
| `AI_ALLOW_PRIVATE_URLS` | `0` | The AI page lets *each server's admins* choose an AI server URL. By default the bot refuses private/LAN/localhost URLs so nobody can make it probe your network. Set `1` **only** if you run a local model (e.g. Ollama on your LAN) and trust the admins of every server the bot is in. |

How to copy an ID: Discord → *User Settings → Advanced → Developer Mode* on,
then right-click a server/channel → *Copy ID*.

## 4. Music / Lavalink (optional)

Music is **off** until `LAVALINK_PASSWORD` is set **and** the Lavalink
container is started with the `music` profile (see `DEPLOYMENT.md`).

| Variable | Default | Meaning |
|---|---|---|
| `LAVALINK_PASSWORD` | *(blank = music off)* | Shared secret between the bot and Lavalink. Generate: `openssl rand -hex 24`. The Lavalink container refuses to start without it. |
| `LAVALINK_HOST` | `lavalink` | Change only for a Lavalink server *outside* this compose file. |
| `LAVALINK_PORT` | `2333` | Same. |
| `LAVALINK_SECURE` | `0` | `1` = connect with `wss://`/`https://` (external node behind TLS). |
| `MUSIC_SEARCH_PLATFORM` | `youtube` | Source for plain-text searches (`youtube`, `youtubemusic`, `soundcloud`). |
| `MUSIC_LYRICS_PLATFORM` | `lrclib` | `lrclib` (recommended), `lyrist`, `musixmatch`, `a_zlyrics`. `genius` is **not** usable: it needs the `lyricsgenius` package and a `GENIUS_TOKEN`, neither of which is set up. |
| `MUSIC_MAX_QUEUE` | `1000` | Max tracks per server queue. |
| `MUSIC_MAX_PLAYLISTS` | `10` | Max saved playlists per user. |
| `MUSIC_MAX_TRACKS` | `500` | Max tracks per saved playlist. |
| `MUSIC_INACTIVE_CLEANUP` | `600` | Seconds an idle player waits before leaving voice. |
| `MUSIC_ALLOW_DIRECT_LINKS` | `false` | Lets `/music play` open a direct link to any audio file or radio stream. Off by default: any member could use it to make Lavalink open addresses on your private network. YouTube, SoundCloud, Bandcamp, Twitch and Vimeo links work either way. Compose passes it to Lavalink as `LAVALINK_SERVER_SOURCES_HTTP`; with quadlets, set that variable on the Lavalink unit yourself. |
| `YOUTUBE_REFRESH_TOKEN` | *(blank)* | Saved YouTube sign-in for Lavalink ([docs/MUSIC.md](docs/MUSIC.md)). Also uncomment the matching line in `docker-compose.yml`. |
| `LAVALINK_IMAGE` | `docker.io/reedman27/reedmuhn-bot:lavalink` | Lavalink image to pull. |

YouTube playback depends on Lavalink's `youtube-source` plugin, configured in
`lavalink/application.yml` (baked into the image). See
[docs/MUSIC.md](docs/MUSIC.md#troubleshooting-no-audio--sign-in-to-confirm-youre-not-a-bot)
for the sign-in (`refreshToken`) setup.

## 5. Integrations (optional)

| Variable | Meaning |
|---|---|
| `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` | Twitch "went live" alerts. Create an app at <https://dev.twitch.tv/console/apps> (OAuth redirect `http://localhost` is fine - it's never used). Leave blank to disable. |

AI provider keys are **not** environment variables: each server sets its own
base URL, model and key on the dashboard's **AI** page (stored in SQLite).

## 6. Images (optional)

| Variable | Default | Meaning |
|---|---|---|
| `DOCKERHUB_USERNAME` | `reedman27` | Pull/tag `docker.io/<name>/reedmuhn-bot:bot` and `:webui`. Change only if you publish your own images. |

## 7. Set automatically by compose - do not put in `.env`

| Variable | Value | Meaning |
|---|---|---|
| `DB_PATH` | `/app/data/bot.db` | SQLite database (host: `./data/bot.db`). |
| `REDIS_URL` | `redis://redis:6379/0` | Internal Redis. |
| `LAVALINK_SERVER_PASSWORD` | = `LAVALINK_PASSWORD` | Passed to the Lavalink container. |
| `LAVALINK_SERVER_SOURCES_HTTP` | = `MUSIC_ALLOW_DIRECT_LINKS` | Passed to the Lavalink container. |
| `HEARTBEAT_FILE` | `/tmp/reedmuhn-heartbeat` | Written by the bot for its healthcheck. |

When running **without containers** (development), set `DB_PATH=data/bot.db`
and optionally `REDIS_URL=redis://127.0.0.1:6379/0` yourself; `python bot.py`
reads `.env` from the current folder automatically.

## 8. Files the stack creates in `data/`

| Path | Created by | Contents | Back up? |
|---|---|---|---|
| `data/bot.db` (+ `-wal`, `-shm`) | bot & webui | **All settings and records** (warnings, cases, tickets, economy, music playlists...). | **Yes - this is the important one.** Use `scripts/backup-db.sh`. |
| `data/webui_secret_key` | webui | Signs login cookies. Created automatically. Losing it just logs everyone out; an empty or cut-off file is replaced. | Optional. Keep private. |
| `data/logs/` | bot | `system.log`, `errors.log` (rotated, secrets redacted). | No. |
| `data/redis/` | redis | Cooldowns / rate limits. Safe to lose. | No. |
| `data/lavalink-plugins/` | lavalink | Downloaded plugin jars. Re-downloaded if missing. | No. |
