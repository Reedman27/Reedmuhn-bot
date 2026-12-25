# Reedmuhn Bot

> **If you are reading this on Forgejo, you cannot commit or do anything here, as these repositories are mirrors. Go to [https://github.com/Reedman27/Reedmuhn-bot](https://github.com/Reedman27/Reedmuhn-bot) instead.**

[![Build and publish](https://github.com/Reedman27/Reedmuhn-bot/actions/workflows/docker-publish.yml/badge.svg?branch=main)](https://github.com/Reedman27/Reedmuhn-bot/actions/workflows/docker-publish.yml)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPLv3-blue.svg)](LICENSE)
[![Docker Hub](https://img.shields.io/badge/Docker%20Hub-reedman27%2Freedmuhn--bot-2496ED?logo=docker&logoColor=white)](https://hub.docker.com/r/reedman27/reedmuhn-bot)

**Reedmuhn is a Discord moderation and community bot with a full web
dashboard.** It covers moderation, automation, logging, tickets, community
features and music in one bot. You configure it from your browser instead of
remembering command syntax or copying IDs.

You can **use the hosted instance** run by Reedman27, or **host your own**
copy from the open-source code and container images.

| | |
|---|---|
| **Use it** | [Add Reedmuhn to your server](https://discord.com/oauth2/authorize?client_id=1535064202979311616&permissions=8&integration_type=0&scope=bot+applications.commands), then [open the hosted dashboard](https://serverhat.tail973a97.ts.net) and sign in with Discord. No password needed. |
| **Host it** | Run your own copy with Docker or Podman: [installation guide](INSTALL.md) · [Docker Hub images](https://hub.docker.com/r/reedman27/reedmuhn-bot) |
| **Build on it** | [Architecture](docs/ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md) · [Changelog](docs/CHANGELOG.md) |
| **Simpler setup** | Don't want to create a Discord OAuth app? The [`password-login` edition](https://github.com/Reedman27/Reedmuhn-bot/tree/password-login) protects the dashboard with one shared password instead (GPL v2 or later, lightly maintained). |

---

## Try Reedmuhn — Hosted Instance

Reedmuhn has a live, publicly reachable instance operated by **Reedman27** on
their own server, running the open-source software from this repository.
Getting started takes two steps:

1. **[Add Reedmuhn to your Discord server →](https://discord.com/oauth2/authorize?client_id=1535064202979311616&permissions=8&integration_type=0&scope=bot+applications.commands)**
   You need *Manage Server* permission in that server. Discord shows which
   permissions the bot asks for (Administrator by default, because features
   like lockdown, anti-nuke, logging and temporary voice manage channels and
   roles). You can untick permissions, but the features that need them won't
   work.
2. **[Visit the hosted Reedmuhn instance →](https://serverhat.tail973a97.ts.net)**
   and click *Continue with Discord* to open the dashboard for your server.

![The hosted instance's sign-in page: a single "Continue with Discord" button](docs/screenshots/hosted-sign-in.png)

How the hosted dashboard works:

- **Sign in with Discord.** The dashboard uses Discord OAuth2. Click
  *Continue with Discord*, approve, and you're in. No Reedmuhn account and no
  server password.
- **Only your servers.** After sign-in you see the servers where the
  Reedmuhn bot is installed **and** you are the owner, have *Manage Server* or
  *Administrator*, or were given dashboard access by the owner. You can't
  see or change anyone else's server.
- **Minimal sign-in permissions.** Signing in only asks Discord for your basic
  profile and your server list (`identify`, `guilds`). It cannot read your
  messages or act as you. Changes you make are carried out by the bot.
- **The bot has to be in your server** (step 1). The dashboard only
  manages servers the Reedmuhn bot has joined.
- **Music is working on the hosted instance** (as of December 2026). Join a
  voice channel and use `/music play`. YouTube changes often, so playback can
  break for a while until the YouTube plugin catches up; see
  [docs/MUSIC.md](docs/MUSIC.md) for how it's set up and how to host your own.

Full details on sign-in, sessions, logout and what is stored:
**[docs/AUTHENTICATION.md](docs/AUTHENTICATION.md)**.

The hosted instance is a separate thing from the software. It's one
deployment, run and paid for by Reedman27. It's a personal project with no
uptime guarantee. If you want full control over availability and data, host
your own copy (below). Everyone else in your server uses Reedmuhn through
normal Discord slash commands and doesn't need the dashboard at all.

---

## Features

**Moderation and safety**
- Warnings, timeouts, kicks, bans, tempbans, mutes, purges
- Numbered cases with private staff notes and member history
- AutoMod (spam, mentions, caps, invites, banned words, GIFs) with escalation tiers
- Raid detection, anti-nuke protection (also counts bans made through the bot), emergency lockdown tools
- Verification gate, reports, modmail, vote-kick
- Detailed server activity logging into private log channels

**Community**
- Welcome messages with image cards, autoroles, sticky roles
- Reaction roles, starboard, suggestions, polls, giveaways
- XP levels with role rewards, an economy, counting game, birthdays
- Invite tracking, temporary voice channels, support tickets
- YouTube, Twitch and RSS/Atom notifications, live member counters
- Custom commands, reminders, fun commands

**Music** (optional)
- `/music` with queues, saved playlists, lyrics, audio effects, DJ role and 24/7 mode, powered by Lavalink. See [docs/MUSIC.md](docs/MUSIC.md). Music is **working on the hosted instance** (December 2026).

**AI** (optional)
- Connect any OpenAI-compatible provider per server from the dashboard.

## The dashboard

Most settings live in the web dashboard, with channel, role and member pickers
instead of raw IDs.

![Dashboard overview: server info and setup status](docs/screenshots/dashboard-overview.png)

The dashboard also has an overview with server health and missing bot
permissions, analytics, a moderation queue, case search, configuration
snapshots, emergency controls, a built-in wiki and a command reference.

Server owners can give moderators a **Staff** view, a trimmed menu with
moderation tools but no settings. They can also limit the dashboard to
specific people.

### Three interface styles

Pick a style from the selector in the top bar. The choice is saved in your
browser only. Every style shows the same pages with the same permissions.

| Style | What it looks like |
|---|---|
| **Original** (default) | The standard Reedmuhn dashboard with a grouped sidebar. On a phone the sidebar folds away behind a Menu button. |
| **Wii-inspired** | Channel-menu grid, one group of pages at a time (arrows or dots to switch), bottom bar with a live clock. |
| **PS3-inspired** | Background with slow waves and an XMB-style category row; pick a category to list its pages (Settings is one of them). Also has a clock. Waves stop if your system asks for reduced motion. |

Every style uses the colour theme you pick in Dashboard Settings: **about 40
themes** (Catppuccin, Nord, Dracula, Gruvbox, Solarized, Tokyo Night, OLED and
more) plus a custom theme editor. For the consoles' own colours, pick the
**Wii** (pale grey and blue) or **PS3** (deep blue) theme.
The Wii and PS3 menus are built from the same permission-filtered navigation,
so a style never shows a page you aren't allowed to open. Details:
[docs/DASHBOARD_LAYOUTS.md](docs/DASHBOARD_LAYOUTS.md).

| Analytics | AutoMod settings |
|---|---|
| ![Analytics page with member, message and command counts](docs/screenshots/dashboard-analytics.png) | ![AutoMod settings page](docs/screenshots/dashboard-automod.png) |
| **Wii-inspired style** | **PS3-inspired style** |
| ![The overview page in the Wii-inspired style](docs/screenshots/dashboard-wii.png) | ![The overview page in the PS3-inspired style](docs/screenshots/dashboard-ps3.png) |

<sub>Dashboard screenshots are from a local Reedmuhn instance filled with an
invented demo server ("Reedmuhn Demo"). No real server or user data is
shown. More in [docs/screenshots](docs/screenshots/).</sub>

---

## Self-hosting

Reedmuhn is built to be self-hosted. You need a Linux machine (or VM/VPS),
**Docker** or **Podman** with compose, and a Discord application (bot token
plus OAuth2 credentials). Prefer no OAuth setup? Use the
[`password-login` edition](https://github.com/Reedman27/Reedmuhn-bot/tree/password-login).

```bash
git clone https://github.com/Reedman27/Reedmuhn-bot.git
cd Reedmuhn-bot
mkdir -p data/redis data/lavalink-plugins
cp .env.example .env        # add DISCORD_TOKEN, DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET, DISCORD_REDIRECT_URI
docker compose up -d        # or: podman-compose up -d
```

The dashboard is then on port **8490**. For anything beyond a quick test,
follow the guides:

| Guide | Covers |
|---|---|
| [INSTALL.md](INSTALL.md) | Step-by-step install with Docker or Podman, Discord Developer Portal setup, first checks |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Running as a service, HTTPS access, upgrades, backups and restore |
| [CONFIGURATION.md](CONFIGURATION.md) | Every `.env` setting |
| [docs/QUICKSTART.md](docs/QUICKSTART.md) | What to set up first on the dashboard |
| [docs/MUSIC.md](docs/MUSIC.md) | Enabling music and fixing YouTube playback |

### Container images

Images are published to Docker Hub as
[`reedman27/reedmuhn-bot`](https://hub.docker.com/r/reedman27/reedmuhn-bot):

| Tag | Contents | Published by |
|---|---|---|
| `bot` | The Discord bot | GitHub Actions on every push to `main`, after the test suite passes |
| `webui` | The web dashboard | Same workflow as `bot` |
| `lavalink` | Lavalink 4 audio server with Reedmuhn's config (music only) | Changes under `lavalink/` on `main` (or the `lavalink` branch) |

There is no `latest` tag. Images are `linux/amd64`. On ARM (e.g. a Raspberry
Pi), build locally with `docker compose build` / `podman-compose build`.
Persistent data (the SQLite database, logs, the dashboard's signing key)
lives in the `./data` folder, so updating is pull-and-restart:

```bash
docker compose pull && docker compose up -d      # or: podman-compose pull && podman-compose up -d
```

---

## How it works

```mermaid
flowchart LR
    user(["Browser"]) -- "HTTPS" --> webui["Dashboard<br/>FastAPI"]
    user -- "Sign in with Discord" --> discord["Discord"]
    webui -- "OAuth2: profile + server list" --> discord
    webui <--> db[("SQLite<br/>data/bot.db")]
    bot["Discord bot<br/>discord.py"] <--> db
    bot <-- "Gateway + REST" --> discord
    webui -- "wake-up" --> redis[("Redis")]
    redis --> bot
    bot <-- "music (optional)" --> lavalink["Lavalink"]
```

The bot and the dashboard are separate containers that share one SQLite
database. The dashboard never uses the bot's token. It writes settings and
queued actions to the database, and the bot carries them out on Discord.
Redis speeds up those hand-offs and holds cooldowns but is optional. Lavalink
only runs if you enable music. Full explanation:
**[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

**Tech stack:** Python 3.12, discord.py 2, FastAPI, Jinja2, SQLite (WAL),
Redis 7, Lavalink 4 (Java 21), vanilla JavaScript and CSS (no frontend build
step), Docker/Podman compose, GitHub Actions.

---

## Development & AI Assistance

Reedmuhn Bot was developed with substantial assistance from Anthropic's Claude
AI models, primarily Claude Sonnet 5.5, Claude Opus 5.5 and
Claude Opus 5.6.

These models assisted with software architecture, implementation, debugging,
code reviews, testing, documentation, and ongoing development.

The project is maintained by Reedman27, who directs development, makes project
decisions, reviews changes, and manages the hosted infrastructure.

AI-assisted development is an important part of the project's workflow, with
changes subject to testing and review.

*Reedmuhn is an independent project. It is not affiliated with, sponsored by,
or endorsed by Anthropic or Discord.*

---

## Contributing

Bug reports, ideas and pull requests are welcome. Start with
[CONTRIBUTING.md](CONTRIBUTING.md) for how to run the tests and what a good PR
looks like.

## Bugs and support

- **Found a bug or have an idea?** [Open an issue](https://github.com/Reedman27/Reedmuhn-bot/issues/new/choose).
- **Security problem?** Don't post details publicly. See [SECURITY.md](.github/SECURITY.md).
- Reedmuhn is a personal project maintained in spare time. Help is best-effort
  and there's no support SLA, for the hosted instance or for self-hosted copies.

## Project status

Reedmuhn is actively developed and changes often. The test suite (about 1,300
tests) runs before every image is published, and the latest engineering audit
is in [AUDIT.md](AUDIT.md). It hasn't been through formal production testing
against every Discord edge case. Back up your `data/` folder before updating
a self-hosted copy.

## License and credits

Reedmuhn Bot is free software, released under the
[GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later).
© 2026 Reedman27.

In plain terms: you can use it, host your own, read it, change it and share
it - forks are welcome. What you can't do is take it closed. If you distribute
a modified version, or run one for other people to use over a network (a bot
and its dashboard are exactly that), you must make your modified source
available under the same license. `/source` and the dashboard's *Source code*
link are how a running copy makes that offer; if you fork and change it, point
`SOURCE_CODE_URL` at your own repo (see [CONFIGURATION.md](CONFIGURATION.md)).

Earlier versions of this repository (and images built from them) were released
under the MIT License; copies obtained under those terms stay MIT. New
releases are AGPLv3-or-later. Third-party code bundled here keeps its own
license (see below), which is compatible with the AGPL.

**Trademark.** "Reedmuhn" as the name of this bot and its hosted service is a trademark™ of Reedman27 (unregistered).
The AGPL covers the code, not the name: if you publish or host a modified version, give it a different name. See
[TRADEMARKS.md](TRADEMARKS.md). Reedmuhn Bot is an independent project of Reedman27's and is not part of the
Reedmuhn Foundation organization.

- Music engine derived from [Vocard](https://github.com/ChocoMeow/Vocard) by Vocard Development / ChocoMeow (MIT).
- Audio by [Lavalink](https://github.com/lavalink-devs/Lavalink) (MIT) and its [youtube-source](https://github.com/lavalink-devs/youtube-source) plugin.
- See [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md).
