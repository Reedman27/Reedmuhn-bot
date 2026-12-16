# Reedmuhn Bot — Password-Login Edition

> **If you are reading this on Forgejo, you cannot commit or do anything here, as these repositories are mirrors. Go to [https://github.com/Reedman27/Reedmuhn-bot](https://github.com/Reedman27/Reedmuhn-bot) instead.**

[![License: GPL v2 or later](https://img.shields.io/badge/license-GPLv2%2B-blue.svg)](LICENSE)
[![Edition](https://img.shields.io/badge/edition-password%20login-informational.svg)](#which-version-is-this)
[![Main branch](https://img.shields.io/badge/see%20also-main%20(Discord%20login)-5865F2.svg)](https://github.com/Reedman27/Reedmuhn-bot/tree/main)

**Reedmuhn is a Discord moderation and community bot with a full web
dashboard.** It covers moderation, automation, logging, tickets, community
features and music in one bot. You configure it from your browser instead of
remembering command syntax or copying IDs.

**This is the password-login edition.** You host your own copy, and the
dashboard is protected by one shared password from your `.env` file. There is
no "Sign in with Discord", no Discord OAuth app to create, no redirect URL and
no public domain to set up, so it runs happily on a home network.

> **Lightly maintained.** This edition is a snapshot of Reedmuhn with the
> Discord-login system taken out, kept for people who want the simple setup. It
> will not be updated much. New features and fixes land on the
> [`main` branch](https://github.com/Reedman27/Reedmuhn-bot/tree/main) first,
> and this edition may fall behind it.

| | |
|---|---|
| **Host it** | Run your own copy with Docker or Podman: [installation guide](INSTALL.md) |
| **Build on it** | [Architecture](docs/ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md) · [Changelog](docs/CHANGELOG.md) |
| **Want Discord login and the hosted dashboard?** | That's the [`main` branch](https://github.com/Reedman27/Reedmuhn-bot/tree/main) (AGPL-licensed). |

---

## Which version is this?

Reedmuhn comes in two editions that share the same bot and the same features.
They differ in how you get into the dashboard, and in their license.

| | **Password login** (this branch) | **Discord login** ([`main`](https://github.com/Reedman27/Reedmuhn-bot/tree/main)) |
|---|---|---|
| **Dashboard login** | One shared password (`WEBUI_PASSWORD`) | "Sign in with Discord" (OAuth2) |
| **Who can open it** | Anyone with the password, for every server the bot is in | Each person, only for servers they own or have Manage Server / Administrator on |
| **Setup** | Bot token + a password | Bot token + a Discord OAuth app, redirect URL and a reachable address |
| **Staff view / per-person access** | No, one all-access admin | Yes (Full and Staff levels, Dashboard Access page) |
| **Hosted instance** | No, self-host only | Yes, run by Reedman27 |
| **Pre-built Docker images** | No, you build from source | Yes, on Docker Hub |
| **Maintenance** | Light, snapshot | Actively developed |
| **License** | **GPL v2 or later** | AGPL v3 or later |

Pick this edition if you run the bot for one server (or a few you control) on
your own machine and want it up in minutes without touching Discord's OAuth
settings. Pick `main` if several different people need their own dashboard
access, or you want to offer the dashboard to other communities.

---

## Features

**Moderation and safety**
- Warnings, timeouts, kicks, bans, tempbans, mutes, purges
- Numbered cases with private staff notes and member history
- AutoMod (spam, mentions, caps, invites, banned words, GIFs) with escalation tiers
- Raid detection, anti-nuke protection, emergency lockdown tools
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
- `/music` with queues, saved playlists, lyrics, audio effects, DJ role and 24/7 mode, powered by Lavalink. See [docs/MUSIC.md](docs/MUSIC.md).

**AI** (optional)
- Connect any OpenAI-compatible provider per server from the dashboard.

## The dashboard

Most settings live in the web dashboard, with channel, role and member pickers
instead of raw IDs. You log in with the one password from your `.env`
(`WEBUI_PASSWORD`), pick a server the bot is in, and you're in.

![Dashboard overview: server info and setup status](docs/screenshots/dashboard-overview.png)

The dashboard also has an overview with server health and missing bot
permissions, analytics, a moderation queue, case search, configuration
snapshots, emergency controls, a built-in wiki and a command reference.

**Keep the password private.** Whoever knows it can manage every server the
bot is in, so make it long and random, and keep the dashboard on your home
network or behind a VPN. If you ever put it on the internet, put HTTPS in front
of it. Details: [docs/AUTHENTICATION.md](docs/AUTHENTICATION.md).

### Three interface styles

Pick a style from the selector in the top bar. The choice is saved in your
browser only. Every style shows the same pages.

| Style | What it looks like |
|---|---|
| **Original** (default) | The standard Reedmuhn dashboard with a grouped sidebar. |
| **Wii-inspired** | Pale channel-menu grid, one group of pages at a time (arrows or dots to switch), bottom bar with a live clock. |
| **PS3-inspired** | Deep blue background with slow waves and an XMB-style category row; pick a category to list its pages. Also has a clock. Waves stop if your system asks for reduced motion. |

All styles combine with **about 40 colour themes** (Catppuccin, Nord, Dracula,
Gruvbox, Solarized, Tokyo Night, OLED and more) plus a custom theme editor.
The Wii and PS3 menus are built from the same navigation as the sidebar, so a
style never shows a page the sidebar doesn't. Details:
[docs/DASHBOARD_LAYOUTS.md](docs/DASHBOARD_LAYOUTS.md).

| Analytics | AutoMod settings |
|---|---|
| ![Analytics page with member, message and command counts](docs/screenshots/dashboard-analytics.png) | ![AutoMod settings page](docs/screenshots/dashboard-automod.png) |
| **Wii-inspired style** | **PS3-inspired style** |
| ![The overview page in the Wii-inspired style](docs/screenshots/dashboard-wii.png) | ![The overview page in the PS3-inspired style](docs/screenshots/dashboard-ps3.png) |

<sub>Dashboard screenshots are from a local Reedmuhn instance filled with an
invented demo server ("Reedmuhn Demo"). No real server or user data is
shown. They were taken on the Discord-login edition, so the sidebar there has a
"Dashboard Access" entry that this edition doesn't. More in
[docs/screenshots](docs/screenshots/).</sub>

---

## Self-hosting

Reedmuhn is built to be self-hosted. You need a Linux machine (or VM/VPS),
**Docker** or **Podman** with compose, and a Discord application for the bot
token. That's all: no OAuth credentials.

```bash
git clone -b password-login https://github.com/Reedman27/Reedmuhn-bot.git
cd Reedmuhn-bot
mkdir -p data/redis data/lavalink-plugins
cp .env.example .env        # add DISCORD_TOKEN and WEBUI_PASSWORD (a long random password you choose)
docker compose up -d --build   # or: podman-compose up -d --build
```

The dashboard is then on port **8490**; log in with your `WEBUI_PASSWORD`. For
anything beyond a quick test, follow the guides:

| Guide | Covers |
|---|---|
| [INSTALL.md](INSTALL.md) | Step-by-step install with Docker or Podman, Discord Developer Portal setup, first checks |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Running as a service, HTTPS access, upgrades, backups and restore |
| [CONFIGURATION.md](CONFIGURATION.md) | Every `.env` setting |
| [docs/QUICKSTART.md](docs/QUICKSTART.md) | What to set up first on the dashboard |
| [docs/MUSIC.md](docs/MUSIC.md) | Enabling music and fixing YouTube playback |

### Building the images

There are **no pre-built images** for this edition. The `:bot` and `:webui`
images on Docker Hub belong to the Discord-login edition on `main` and won't
work with a password login. Compose builds your own from the source you
cloned (`up -d --build`), on any CPU architecture, including ARM boards such as
a Raspberry Pi. Persistent data (the SQLite database, logs, the dashboard's
signing key) lives in the `./data` folder, so updating is pull-rebuild-restart:

```bash
git pull && docker compose up -d --build      # or: git pull && podman-compose up -d --build
```

---

## How it works

```mermaid
flowchart LR
    user(["Browser"]) -- "HTTP(S) + password" --> webui["Dashboard<br/>FastAPI"]
    webui <--> db[("SQLite<br/>data/bot.db")]
    bot["Discord bot<br/>discord.py"] <--> db
    bot <-- "Gateway + REST" --> discord["Discord"]
    webui -- "wake-up" --> redis[("Redis")]
    redis --> bot
    bot <-- "music (optional)" --> lavalink["Lavalink"]
```

The bot and the dashboard are separate containers that share one SQLite
database. The dashboard never talks to Discord at all and never uses the bot's
token. It writes settings and queued actions to the database, and the bot
carries them out on Discord. Redis speeds up those hand-offs and holds
cooldowns but is optional. Lavalink only runs if you enable music. Full
explanation: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

**Tech stack:** Python 3.12, discord.py 2, FastAPI, Jinja2, SQLite (WAL),
Redis 7, Lavalink 4 (Java 21), vanilla JavaScript and CSS (no frontend build
step), Docker/Podman compose, GitHub Actions.

---

## Development & AI Assistance

Reedmuhn Bot was developed with substantial assistance from Anthropic's Claude
AI models, primarily Claude Sonnet 5.5 and Claude Opus 5.5.

These models assisted with software architecture, implementation, debugging,
code reviews, testing, documentation, and ongoing development.

The project is maintained by Reedman27, who directs development, makes project
decisions and reviews changes.

AI-assisted development is an important part of the project's workflow, with
changes subject to testing and review.

*Reedmuhn is an independent project. It is not affiliated with, sponsored by,
or endorsed by Anthropic or Discord.*

---

## Contributing

Bug reports, ideas and pull requests are welcome, though this edition is
lightly maintained, so features are better proposed against `main`. Start with
[CONTRIBUTING.md](CONTRIBUTING.md) for how to run the tests and what a good PR
looks like.

## Bugs and support

- **Found a bug or have an idea?** [Open an issue](https://github.com/Reedman27/Reedmuhn-bot/issues/new/choose).
- **Security problem?** Don't post details publicly. See [SECURITY.md](.github/SECURITY.md).
- Reedmuhn is a personal project maintained in spare time. Help is best-effort
  and there's no support SLA.

## Project status

This edition is a snapshot and is **not actively developed**. Its test suite
(about 1,000 tests) passes, and the latest engineering audit is in
[AUDIT.md](AUDIT.md). It hasn't been through formal production testing
against every Discord edge case. Back up your `data/` folder before updating.

## License and credits

This edition of Reedmuhn Bot is free software, released under the
[GNU General Public License v2.0 or later](LICENSE) (GPL-2.0-or-later).
© 2026 Reedman27.

In plain terms: you can use it, host your own, read it, change it and share it
- forks are welcome. What you can't do is take it closed: if you pass a copy or
a modified version on to other people, it has to stay under the same license,
with its source available.

**This is a different license from `main`.** The Discord-login edition on
`main` is under the stricter
[AGPL v3 or later](https://github.com/Reedman27/Reedmuhn-bot/blob/main/LICENSE),
which also covers modified copies run as a service over a network. This
edition deliberately uses the plain GPL instead: it has no network clause, so
someone who runs a modified copy privately for themselves isn't required to
publish it. "Or later" lets you apply a newer GPL version if you prefer, and
keeps it compatible with the Apache-licensed libraries it depends on.

Earlier versions of this repository (and images built from them) were
released under the MIT License; copies obtained under those terms stay MIT.
Third-party code bundled here keeps its own license (see below), which is
compatible with the GPL.

- Music engine derived from [Vocard](https://github.com/ChocoMeow/Vocard) by Vocard Development / ChocoMeow (MIT).
- Audio by [Lavalink](https://github.com/lavalink-devs/Lavalink) (MIT) and its [youtube-source](https://github.com/lavalink-devs/youtube-source) plugin.
- See [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md).
