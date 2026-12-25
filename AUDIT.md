# Reedmuhn Bot - Engineering Audits

The newest audit is first. Every security fix is listed in
[.github/SECURITY.md](.github/SECURITY.md), every user-visible change in
[docs/CHANGELOG.md](docs/CHANGELOG.md).

# Audit of 2026-12-25

Scope: the whole repository, read line by line: bot, 40 cogs, music engine,
dashboard (routes, templates, JavaScript), database layer, container files, CI
and scripts. The fixes were then audited again, and every document checked
against the code.

## The weakest part of each area, and what changed

| Area | Weakest point found | Now |
|---|---|---|
| Moderation | People could clear their own record | Refused, except for the owner and Administrators |
| Anti-Nuke | Bans made through the bot weren't counted | Counted for the person who asked; only the owner can loosen it |
| AutoMod | Editing an old message skipped the filter | Edits are checked even when the message isn't in memory |
| Vote-kick | A few new accounts could kick a regular or staff | A day of membership, staff protected, at least 2 votes |
| Roles | Bot Manager roles could be handed out automatically | Refused everywhere, at set-up and again when given |
| Dashboard | Access could be granted by a copied display name | User ID or exact username |
| Community | Starboard copied hidden messages to a public board | Skipped when more people could read them there |
| Fun | Alt accounts could win giveaways | Optional minimum membership |
| Notifications | YouTube redirects weren't checked | Each one is, and titles can't ping |
| Utility | Tickets, reminders and AI could be flooded | Cooldowns and limits |
| Music | `/music back` never worked; dashboard changes were overwritten | Both fixed |
| Deployment | App code was writable by the app; spare privileges | Read-only code, privileges dropped |
| Backups | Readable by every user on the machine | Readable by you only |
| CI | Pull requests weren't tested | Tested; only `main` publishes |

## Checks

| Check | Result |
|---|---|
| `pytest tests` | 389 passed |
| `pytest webui/tests` | 932 passed |
| Offline boot of the real bot | 40/40 cogs loaded, 39 top-level commands |
| `compileall`, `pyflakes` on the bot, `node --check` | clean |
| `pip-audit` | 1 finding: CVE-2026-137940 in Pillow, no fixed version yet, in a part the bot doesn't use |

**Not tested:** a live Discord server, real Lavalink playback, OAuth against
Discord, and running the containers with the reduced privileges. Try an update
on a test server first, and keep a backup. An audit finds what its author can
think of; it can't prove that nothing is left.

## Known limits

- Database calls run on the bot's main loop. A long write by the dashboard can
  pause the bot for a moment.
- One bot process and one SQLite file: not made for sharding or several copies.
- The Lavalink YouTube plugin has no checksum, only a pinned commit.

---

# Audit of 2026-11-30

> Kept as a record. It describes the code as it was then: counts, test
> results and "remaining issues" are from that day. Fixed since: the checksum for
> `Lavalink.jar`, `!help`, and a bot that hangs without Discord now restarts
> itself.

Scope: the whole repository at commit `ec1b731` (`main`, clean working tree):
bot (`bot.py`, `core/`, 37 cogs), music engine (`voicelink/`), dashboard
(`webui/`), SQLite layer, Redis client, Lavalink image, Dockerfiles, compose
file, CI workflows, tests and docs.

Method: read the core and every high-risk path; AST scans over all cogs and
routes (permission gates, auth checks, unguarded background loops); `ruff`
static analysis; `pip-audit`; an offline boot of the real bot that loads every
cog and validates all slash-command payloads; a live run of the dashboard under
uvicorn requesting every page; the existing test suites; new regression tests
for every fix (each verified to **fail on the old code**).

## 1. Overall health

**Good, with a handful of real deployment and reliability bugs - now fixed.**
The codebase is unusually well-defended for a hobby project: server-side OAuth
sessions, CSRF on every POST, per-request guild permission re-checks, SSRF-safe
RSS fetching, durable scheduled events with retries, and a large test suite
(956 tests before this audit). Most of what was found sits at the edges:
container lifecycle, Podman compatibility, connection cleanup, and one
multi-tenant SSRF hole.

## 2. Architecture (as found)

| Component | Implementation |
|---|---|
| Bot | Python 3.12, discord.py 2.x, slash commands only (36 top-level, 198 total; well under Discord's 100 limit). The only prefix command is discord.py's default `!help`. |
| Cogs | 37 files in 7 folders, auto-discovered (`core/framework.py`), each loads independently; failures are reported, not fatal. |
| Database | One SQLite file (WAL) shared by bot and dashboard; ~100 tables created/migrated additively on start; no foreign keys. Music uses a second connection to the same file. |
| Dashboard | FastAPI + Jinja2, ~190 routes, Discord OAuth2, staff/full access levels. Talks to the bot only through SQLite queue tables (+ Redis wake-ups). |
| Redis | Optional accelerator: cooldowns, rate limits, `webui:wake` pub/sub. In-memory fallback when absent. |
| Music | Vocard-derived `voicelink` engine + Lavalink 4.2 (Java 21) container with the `youtube-source` plugin. Optional (`--profile music`). |
| Deployment | `docker-compose.yml` (bot, webui, redis, optional lavalink), images on Docker Hub, GitHub Actions publishes on push to `main` after tests. |

## 3. Bugs found and fixed

Severity is this project's own judgement.

| # | Sev. | Problem | Impact | Fix | Files |
|---|---|---|---|---|---|
| 1 | **High** | The bot ignored `SIGTERM`. Python's default SIGTERM action skips all cleanup, and as container PID 1 the signal is ignored entirely. | Every `podman stop`/restart/upgrade waited the full timeout then SIGKILLed the bot: no shutdown event, music players left in voice, Redis/HTTP sessions not closed. | SIGTERM/SIGINT handler that calls `bot.close()`; exec-form `CMD`; `stop_grace_period: 30s`. | `bot.py`, `Dockerfile`, `docker-compose.yml` |
| 2 | **High** | Bot and webui ran `chown -R appuser /app/data` on every start - but `data/` also holds `data/redis/` and `data/lavalink-plugins/`, owned by other containers' users. | Re-owned Redis' AOF folder and Lavalink's plugin folder on every start; can break Redis AOF rewrites and Lavalink plugin downloads. | Only `data/` itself, `bot.db*`, `webui_secret_key` and `logs/` are chowned. Dry-run tested. | `Dockerfile`, `webui/Dockerfile` |
| 3 | **High** (Podman) | Short image names (`redis:7-alpine`, `reedman27/reedmuhn-bot:bot`). | Fedora's Podman refuses ambiguous short names without a TTY, so `podman-compose up -d` could fail outright. | All images fully qualified (`docker.io/...`). Works unchanged with Docker. | `docker-compose.yml` |
| 4 | **Medium** | `BOOT_LOG_CHANNEL_ID` and `DISABLED_COGS` were documented in `.env.example` but never passed into the bot container. | Setting them did nothing in a container deployment. | Passed through (plus new `AI_ALLOW_PRIVATE_URLS`). | `docker-compose.yml` |
| 5 | **Medium** | Every failed Lavalink connection attempt created an `aiohttp.ClientSession` and registered a bot listener that were never released. The music supervisor retries forever while Lavalink is down. | Slow memory/file-descriptor leak for as long as Lavalink is unavailable. | Failed nodes release their session/listener; a node whose REST handshake fails is no longer left marked "available" (which also stopped its reconnect loop). | `voicelink/pool.py` |
| 6 | **Medium** | Music cog unload (also runs at shutdown) cleared the node dict without closing websockets/sessions. | Unclosed-session warnings; leaked connection per music reload. | Nodes closed properly. | `cogs/music/music.py` |
| 7 | **Medium** | After one failed Redis call the client stayed in memory-fallback mode indefinitely for cooldowns; the broken connection pool was abandoned unclosed; no connect timeout. | Cooldowns silently reset/stop being shared after a Redis blip; leaked pool. | Throttled automatic reconnect (every 30 s), connect timeout + keepalive, broken client closed, one-line logging during an outage. | `core/redis_client.py` |
| 8 | **Medium** | `giveaway_loop`, `counter_loop` (Extras) and YouTube `check_feeds` did their DB query outside any `try`. An unhandled exception permanently stops a `discord.ext.tasks` loop. | One "database is locked" and giveaways / live counters / YouTube alerts stop until restart, with no visible error to users. | Guarded. (All other 23 loops were already guarded.) | `cogs/fun/extras.py`, `cogs/notifications/youtube.py` |
| 9 | **Medium** | Live counters renamed their channel every minute even when the number was unchanged. Discord allows 2 renames / 10 min / channel. | Constant 429s; real changes delayed; loop stalled waiting on rate limits. | Rename only when the name changes. | `cogs/fun/extras.py` |
| 10 | Low | Scheduler task and ticket delete-timer tasks were fire-and-forget (asyncio keeps only weak references). | Rare: a task could be garbage-collected. (Ticket deletion also has a durable backstop.) | References held; cancelled on shutdown/unload. | `bot.py`, `cogs/utility/tickets.py` |
| 11 | Low | `voicelink.player.add_track` used `return` inside `finally`. | Swallowed *every* exception once a track was queued - including task cancellation; `SyntaxWarning` on Python 3.14+. | Same partial-add behaviour for ordinary errors, cancellation propagates. | `voicelink/player.py` |
| 12 | Low | A-Z Lyrics provider used `bs4` without importing it. | That lyrics provider always failed ("Lyrics lookup failed"). | Imported. | `voicelink/lyrics.py` |
| 13 | Low | Duplicate (shadowed) `send` method in the unused IPC client. | None (dead code). | Removed duplicate. | `voicelink/ipc/client.py` |

## 4. Security issues

| # | Sev. | Issue | Fix |
|---|---|---|---|
| S1 | **Medium** | **SSRF through the AI integration.** Each server's admins set the AI base URL on the dashboard, and anyone can invite the bot. The bot POSTed to whatever URL was configured, so any server admin could make it send requests to `http://redis:6379`, `http://lavalink:2333`, the host's LAN (routers, NAS) or cloud metadata IPs. RSS feeds were already protected; AI was not. | AI requests use the existing `PublicOnlyResolver`; private/loopback/link-local IPs, `localhost`, single-label hosts (compose service names), `.local`/`.lan`, embedded credentials and non-http(s) schemes are rejected; redirects are not followed. Operators who run a LAN model (Ollama) can opt in with `AI_ALLOW_PRIVATE_URLS=1`. 16 tests. |
| S2 | Low | `/automod status` could be run by any member and replied **publicly** with exact spam/mention/caps thresholds - a guide to staying just under them. Every other `/automod` command was staff-only. | Now Manage Server (or Bot Manager) only, reply ephemeral. Dashboard command reference regenerated. |
| S3 | Per advisory | `dnspython==2.6.1` had two newer CVEs. | Removed - nothing imports it. Also removed unused `psutil`, `humanize`, `validators`. `pip-audit`: **0 known vulnerabilities**. |

**Reviewed and found sound** (no change needed): dashboard OAuth flow
(state, server-side tokens, rotation lock, revocation), CSRF (session token +
origin check, body-size limit), every one of ~190 routes performs its auth
check first (AST-verified), staff/full authorization boundaries, per-guild
access re-checked against Discord, cookie flags, security headers/CSP, no
`|safe`/`innerHTML` XSS sinks, all SQL parameterized, no `subprocess`/`eval`
/`pickle`, automod word matching escaped (no ReDoS), RSS SSRF protection,
secret redaction in logs, `.env` excluded from Git and images, Lavalink not
published and password-protected, Redis not published, CI actions SHA-pinned.
Music controls enforce DJ/vote rules; ticket close and temp-voice controls
check ownership.

## 5. Deployment improvements

* Healthchecks on all four services: bot (Discord gateway heartbeat file,
  written only while connected), webui (new unauthenticated `/healthz`,
  returns just `ok`, sets no cookie), redis (`PING`), lavalink (port open).
* `scripts/backup-db.sh` - consistent online SQLite backup + integrity check.
* `.venv/` and `backups/` added to `.gitignore`.
* `python bot.py` outside containers now reads a local `.env`.
* New docs: `INSTALL.md`, `DEPLOYMENT.md` (systemd user service, Tailscale,
  backups/restore, upgrades), `CONFIGURATION.md`; README install section
  corrected (it told users to set a "dashboard password"; login is OAuth).

## 6. Remaining issues (not fixed - judged too invasive or low value)

| Issue | Risk | Recommendation |
|---|---|---|
| All DB access is synchronous on the event loop, with a 30 s busy timeout. | If the dashboard holds a write lock for long, the bot freezes up to 30 s (interactions can expire). Unlikely at hobby scale. | Keep writes short; long-term, move to a thread executor or `aiosqlite`. |
| One shared SQLite connection per process with Python's implicit transactions; a method that raises between `execute` and `commit` leaves its partial write to be committed by the next unrelated call. | Low (needs a mid-method error); could commit half an update. | Refactor write methods to `with conn:` blocks (≈300 methods - deliberately not done blind). |
| `on_ready` resyncs every member of every guild synchronously. | Startup stall on very large servers. | Batch/async if you join big servers. |
| Podman/compose can't restart a container that is *unhealthy* but still running. | A bot stuck without Discord stays stuck. | Check `podman ps`; optionally a timer running `podman healthcheck run mybot \|\| podman restart mybot`. |
| ~~`lavalink/Dockerfile` downloads `Lavalink.jar` without a checksum.~~ | Supply-chain trust in GitHub releases. | **Fixed 2026-12-21:** the build stops unless the jar matches `LAVALINK_SHA256`. Change it together with `LAVALINK_VERSION`. |
| `genius` lyrics provider needs `lyricsgenius` + token (not installed). | Choosing it gives "Lyrics lookup failed". | Documented; use `lrclib`. |
| `!help` default prefix command exists although all commands are slash commands. | Cosmetic. | `help_command=None` if unwanted. |
| Cog hot-reload re-registers WebUI wake handlers (duplicates). | Only on manual reload; extra polling. | Unregister in `cog_unload`. |
| `voicelink/config.py` calls `load_dotenv()` on import; IPC client and `webui/templates/extras.html` are unused. | None at runtime. | Clean up when convenient. |
| ~40 unused imports (ruff F401) in `webui/routes/*` and `webui/main.py`. | Cosmetic. | `ruff check --fix`. |
| Python 3.15 deprecation warnings from discord.py internals. | None on the 3.12 images. | Stay on 3.12 images. |

## 7. Tests

### Results (this machine: Fedora 45, Python 3.15.2, project-local `.venv`)

| Check | Before | After |
|---|---|---|
| Bot tests `pytest tests` | 101 passed | **126 passed** (+25 new) |
| Dashboard tests `pytest webui/tests` | 855 passed | **861 passed** (+6 new) |
| Bot tests in a **clean** venv with trimmed `requirements.txt` | - | 126 passed |
| New tests run against the **old** code | - | 24 of 25 fail (as intended - they detect the bugs) |
| `compileall` with SyntaxWarning as error | 1 warning | clean |
| `node --check` all 15 dashboard JS files | ok | ok |
| `ruff` (real-bug rules: F821, F811, E9, B012, RUF006) | 4 findings in app code | 0 in app code (19 F811 left are a fixture-naming pattern in existing tests) |
| `pip-audit` | 2 CVEs (dnspython) | **0** |
| Offline boot: construct the bot, load every cog | - | **37/37 loaded**, 0 failed, 36 top-level / 198 total commands, all payloads valid, no group over 25 subcommands |
| Live dashboard under uvicorn (dev password mode, temp DB) | - | login, CSRF rejection, all **45 guild pages HTTP 200**, foreign guild redirected, 0 tracebacks |
| `scripts/backup-db.sh` (with a podman test double) | - | 103/103 tables, integrity ok |
| YAML parse: compose, workflows, `application.yml` | - | ok |

### Could NOT be run here (be clear-eyed about this)

| Not tested | Why | How you test it |
|---|---|---|
| Real Discord connection, slash commands in a server, OAuth sign-in with Discord | No bot token / OAuth app in this environment | INSTALL.md step 6 |
| Podman/Docker image builds and `podman-compose up` | Podman is **not installed** on this machine (`podman: command not found`) | DEPLOYMENT.md §2 |
| Healthchecks in a running container | As above | `podman ps` shows `(healthy)` |
| Redis integration against a real server | No Redis installed (fallback path *was* tested: unreachable server → memory mode) | `podman exec mybot-redis redis-cli ping` |
| Lavalink connection, playback, YouTube | No Java/Lavalink; YouTube behaviour changes independently | INSTALL.md step 7 |
| Twitch, AI providers, YouTube RSS live fetches | External accounts/network | Configure and use the feature |
| Voice behaviour, persistent buttons after restart, emergency lockdown on a real server | Need a real server | Test on a throwaway server first |

**No Discord command is claimed to work beyond what the offline boot and unit
tests show.** Commands are registered and validated; behaviour against the
real Discord API is untested in this audit.

## 8. Files changed

Code: `bot.py`, `core/redis_client.py`, `cogs/utility/ai.py`,
`cogs/fun/extras.py`, `cogs/notifications/youtube.py`,
`cogs/utility/tickets.py`, `cogs/moderation/automod.py`,
`cogs/music/music.py`, `voicelink/pool.py`, `voicelink/player.py`,
`voicelink/lyrics.py`, `voicelink/ipc/client.py`, `webui/main.py`,
`webui/help_commands.py` (regenerated).
Deployment: `Dockerfile`, `webui/Dockerfile`, `docker-compose.yml`,
`requirements.txt`, `.env.example`, `.gitignore`, `scripts/backup-db.sh` (new).
Tests: `tests/test_audit_fixes.py` (new), `webui/tests/test_deployment_security.py`,
`webui/tests/test_route_security.py`.
Docs: `README.md`, `INSTALL.md`, `DEPLOYMENT.md`, `CONFIGURATION.md`, `AUDIT.md`
(new), `docs/QUICKSTART.md`, `docs/CHANGELOG.md`, `.github/SECURITY.md`.

Nothing was committed (as instructed). No existing data, `.env` or database
was touched - none existed in this checkout.
