# Installing Reedmuhn Bot

This guide takes a Linux machine from nothing to a running Reedmuhn bot with
its web dashboard, using containers. Commands can be copy-pasted.

> **This is the password-login build.** You run your own bot and your own
> dashboard, and the dashboard is protected by one shared password from your
> `.env` file. There is no "Sign in with Discord", no hosted instance and no
> OAuth app to set up. (The Discord-login build with the hosted dashboard lives
> on the [`main` branch](https://github.com/Reedman27/Reedmuhn-bot).)

Operator reference (services, HTTPS, upgrades, backups): `DEPLOYMENT.md`.
Every setting: `CONFIGURATION.md`.

## What you need

| | What | Required? |
|---|---|---|
| A machine | Linux server, VM, VPS or home PC that stays on. 1 GB RAM is enough without music; add ~1 GB for music. | Yes |
| A container engine | **Docker** (with the compose plugin) **or** **Podman** (with `podman-compose`). Both work with the same files. | Yes |
| `git` | To download the code. | Yes |
| A Discord application | Just a bot token (Step 3). Free. | Yes |
| Internet access | Outbound to Discord (and YouTube etc. for music). Nothing needs to be reachable from the internet except, optionally, the dashboard. | Yes |
| Redis | Started for you by compose. | Included |
| Lavalink (Java) | Only for music. Runs in its own container - no Java on your machine. | Optional |

**What you will end up with:**

| Container | What it does | |
|---|---|---|
| `mybot` | The Discord bot | always |
| `mybot-webui` | The web dashboard on port 8490 | always |
| `mybot-redis` | Fast temporary memory (cooldowns, instant dashboard-to-bot signals) | always (the bot survives without it) |
| `mybot-lavalink` | Audio server for music | only with the `music` profile |

**Platforms.** Linux on x86-64 (amd64) is the tested target. This build has
no pre-built images - you build them from the source you clone (Step 5), which
works on any architecture, including ARM64 / Raspberry Pi. Docker Desktop on
Windows or macOS should work with the same compose file but hasn't been tested.

**In this guide, `COMPOSE` means `docker compose` (Docker) or
`podman-compose` (Podman), and `ENGINE` means `docker` or `podman`.** Where
the two differ, both are shown.

---

## Step 1 - Install a container engine and git

Pick **one** engine.

### Option A: Podman

| Distribution | Command |
|---|---|
| Fedora / RHEL / Rocky / Alma | `sudo dnf install -y podman podman-compose git openssl` |
| Debian / Ubuntu | `sudo apt update && sudo apt install -y podman podman-compose git openssl` |
| Arch | `sudo pacman -S --needed podman podman-compose git openssl` |

Rootless Podman needs sub-UIDs for your user (most distributions set this up).
This should print a line with your username:

```bash
grep "^$USER:" /etc/subuid
```

If it prints nothing: `sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 $USER`, then log out and back in.

### Option B: Docker

Install Docker Engine and the compose plugin by following Docker's official
guide for your distribution: <https://docs.docker.com/engine/install/>. Then
install git (`sudo apt install -y git openssl`, `sudo dnf install -y git openssl`, ...)
and let your user run Docker:

```bash
sudo usermod -aG docker $USER      # then log out and back in
```

### Check it worked

```bash
podman --version && podman-compose --version     # Podman
docker --version && docker compose version       # Docker
git --version
```

## Step 2 - Download Reedmuhn

```bash
cd ~
git clone -b password-login https://github.com/Reedman27/Reedmuhn-bot.git
cd Reedmuhn-bot
mkdir -p data/redis data/lavalink-plugins
```

The `data/` folder holds everything that must survive updates (mainly the
SQLite database). Podman needs these folders to exist before starting.

## Step 3 - Create the Discord application

1. Open <https://discord.com/developers/applications> and click **New Application**. Give it a name.
2. **Bot** page:
   - Click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`. Treat it like a password.
   - Under **Privileged Gateway Intents**, turn **all three ON**:
     **Presence Intent**, **Server Members Intent**, **Message Content Intent**.

     If any of these is off, the bot **will not start** (`PrivilegedIntentsRequired`).
3. **Invite the bot** - OAuth2 -> **URL Generator** (this is only how the bot gets into your server; the dashboard doesn't use it):
   - Scopes: **`bot`** and **`applications.commands`**.
   - Bot permissions: **Administrator** is simplest. If you prefer to choose,
     the dashboard Overview later lists important permissions the bot lacks
     (Manage Roles, Manage Channels, Kick, Ban, Moderate Members, Manage
     Messages, View Audit Log, Move Members; invite tracking also needs
     Manage Server).
   - Open the generated URL, pick your server, **Authorize**.
4. In your server: **Server Settings -> Roles**, drag the bot's role **above**
   the roles it should manage (mute role, reaction roles, level rewards).

## Step 4 - Configure `.env`

```bash
cp .env.example .env
chmod 600 .env
nano .env          # or any text editor
```

Fill in at least (no quotes, no spaces around `=`):

```dotenv
DISCORD_TOKEN=paste-your-bot-token
WEBUI_PASSWORD=choose-a-long-random-password
```

`WEBUI_PASSWORD` is what you type on the dashboard login page. Anyone who knows
it can manage every server the bot is in, so make it long and random - this
generates one:

```bash
openssl rand -base64 24
```

Recommended while setting up, so commands appear instantly in your server:

```dotenv
DEV_GUILD_ID=your-server-id
```

(Discord -> User Settings -> Advanced -> **Developer Mode**, then right-click
your server -> **Copy Server ID**.)

For music, add a password now:

```bash
echo "LAVALINK_PASSWORD=$(openssl rand -hex 24)" >> .env
```

## Step 5 - Build the images and start

Build from the source you just cloned (a few minutes the first time):

```bash
COMPOSE up -d --build      # e.g. docker compose up -d --build  /  podman-compose up -d --build
```

With music, add `--profile music` to each command, e.g.
`docker compose --profile music up -d` / `podman-compose --profile music up -d`
(see Step 7 first).

> There are deliberately no pre-built images for this build: the ones on Docker
> Hub under `:bot` and `:webui` belong to the Discord-login build on `main`
> and won't work with a password login. Always use `--build`.

## Step 6 - Check that it works

```bash
ENGINE ps                  # mybot, mybot-webui, mybot-redis "Up" - "(healthy)" after a minute or two
ENGINE logs -f mybot       # Ctrl+C stops watching; the bot keeps running
```

Good signs in the bot log: `Cogs: 37 loaded` (or `36 loaded, 1 disabled`
without music), `Synced ... commands`, `Logged in as ...`.

| Check | Command | Expected |
|---|---|---|
| Database created | `ls -l data/bot.db` | file exists (created automatically on first start) |
| Redis | `ENGINE exec mybot-redis redis-cli ping` | `PONG` |
| Dashboard | `curl -s http://127.0.0.1:8490/healthz` | `ok` |
| Discord | type `/ping` in your server | the bot answers |

Open `http://YOUR-SERVER-IP:8490`, enter your `WEBUI_PASSWORD`, and pick your
server. Can't reach it from another computer? Open port 8490 in the
firewall:

```bash
sudo firewall-cmd --add-port=8490/tcp --permanent && sudo firewall-cmd --reload   # firewalld (Fedora, RHEL)
sudo ufw allow 8490/tcp                                                           # ufw (Ubuntu)
```

Don't expose port 8490 to the internet over plain HTTP. For access from
outside your network, use HTTPS as described in `DEPLOYMENT.md`.

## Step 7 - Music (optional)

Music needs the Lavalink container and about **1 GB of RAM**.

1. `LAVALINK_PASSWORD` must be set in `.env` (Step 4).
2. Lavalink runs as user 322 inside its container and must be able to write
   its plugin folder:

   ```bash
   podman unshare chown 322:322 data/lavalink-plugins     # rootless Podman
   sudo chown 322:322 data/lavalink-plugins               # Docker
   ```

3. Start with the music profile:

   ```bash
   docker compose --profile music up -d      # or: podman-compose --profile music up -d
   ```

4. Check: `ENGINE logs mybot-lavalink` ends with
   `Lavalink is ready to accept connections`, and the bot log shows
   `Connected to Lavalink node lavalink:2333`.
5. Join a voice channel and run `/music play <song name>`.

If it connects but plays nothing, see [docs/MUSIC.md](docs/MUSIC.md#troubleshooting-no-audio--sign-in-to-confirm-youre-not-a-bot).

## Step 8 - Keep it running

`restart: unless-stopped` restarts crashed containers. To start everything
after a **reboot**:

- **Docker:** enable the Docker service once - `sudo systemctl enable --now docker`. Containers with a restart policy come back by themselves.
- **Podman (rootless):** follow "Start automatically at boot" in `DEPLOYMENT.md`.

Then set up backups (`DEPLOYMENT.md`, "Backups").

## Optional extras

| Feature | What you need |
|---|---|
| Twitch live alerts | `TWITCH_CLIENT_ID` / `TWITCH_CLIENT_SECRET` from <https://dev.twitch.tv/console/apps> |
| AI assistant | An OpenAI-compatible API key, entered on the dashboard's **AI** page. For a local model on your network (e.g. Ollama) also set `AI_ALLOW_PRIVATE_URLS=1`. |
| Access from outside your network | An HTTPS reverse proxy or Tailscale Funnel - see `DEPLOYMENT.md`. |
| Start-up report in Discord | `BOOT_LOG_CHANNEL_ID=channel-id` |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `DISCORD_TOKEN_required_in_.env` or `WEBUI_PASSWORD_required_in_.env` | A required line in `.env` is empty. |
| Podman: `short-name ... did not resolve` | Old copy of `docker-compose.yml` - `git pull`. |
| Podman: `statfs ... no such file or directory` | Create the folders from Step 2. |
| `exec format error` | An image built for another CPU architecture - rebuild locally with `--build` (Step 5). |
| Bot log: `PrivilegedIntentsRequired` | Turn on all three intents (Step 3). |
| Bot log: `Improper token has been passed` | Wrong `DISCORD_TOKEN` - reset and paste again. |
| Dashboard: "Incorrect password" | Check `WEBUI_PASSWORD` in `.env` (no quotes) and recreate the dashboard container after changing it. Five wrong tries lock your address out for a few minutes. |
| Logged in but immediately logged out | `WEBUI_HTTPS_ONLY=1` while using plain `http://` - set it to `0`. |
| Your server isn't listed after login | The bot must be in that server. Invite it (Step 3), give it a few seconds to sync, then refresh. |
| Slash commands don't show up | Set `DEV_GUILD_ID` (instant) or wait up to an hour for global sync; restart Discord. |
| Can't open files in `data/` as your user (rootless Podman) | Normal - they belong to container users. Use `podman unshare cat data/logs/errors.log`; back up with `scripts/backup-db.sh`. |
| Music: `Lavalink node unavailable` in the bot log | Lavalink is still starting (wait 1-2 minutes), its plugin folder isn't writable (Step 7.2), or `LAVALINK_PASSWORD` changed - restart with the music profile. |
