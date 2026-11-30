# Installing ReedMuhn Bot on Fedora (beginner guide)

This guide takes a **fresh Fedora Linux 45** machine to a running ReedMuhn
bot with its web dashboard, using **Podman** (Fedora's built-in container
tool - Docker is *not* needed). Every command can be copy-pasted.

If you only want the short version for an experienced admin, read
`DEPLOYMENT.md`. Every setting is explained in `CONFIGURATION.md`.

**What you will end up with** - three small containers (four with music):

| Container | What it does | Required? |
|---|---|---|
| `mybot` | The Discord bot itself | Yes |
| `mybot-webui` | The web dashboard on port 8490 | Yes (compose starts it) |
| `mybot-redis` | Fast temporary memory (cooldowns, instant dashboard→bot signals) | Yes (compose starts it; the bot survives without it) |
| `mybot-lavalink` | Audio server for music | Only if you want music |

Nothing is installed into your system Python; everything the bot needs lives
inside the containers.

---

## Step 1 - Install system packages  *(A. System packages)*

| Package | Why | Required? |
|---|---|---|
| `podman` | Runs the containers | Yes (preinstalled on most Fedora editions) |
| `podman-compose` | Reads `docker-compose.yml` and starts all containers together | Yes |
| `git` | Downloads the bot's source code | Yes |
| `openssl` | Generates random passwords | Recommended |

```bash
sudo dnf install -y podman podman-compose git openssl
```

**Check it worked** (each should print a version number):

```bash
podman --version
podman-compose --version
git --version
```

Make sure your user can run "rootless" containers (Fedora sets this up for
new users; this should print a line with your username):

```bash
grep "^$USER:" /etc/subuid
```

If it prints nothing: `sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 $USER`, then log out and back in.

## Step 2 - Download the bot

```bash
cd ~
git clone https://github.com/Reedman27/Reedmuhn-bot.git
cd Reedmuhn-bot
```

Create the data folders (Podman, unlike Docker, wants them to exist):

```bash
mkdir -p data/redis data/lavalink-plugins
```

## Step 3 - Create the Discord application  *(E. Developer Portal)*

1. Open <https://discord.com/developers/applications> and click **New Application**. Name it (e.g. *ReedMuhn*).
2. **Bot** page (left menu):
   - Click **Reset Token**, copy the token somewhere safe for a minute. This is your `DISCORD_TOKEN`. Treat it like a password.
   - Scroll to **Privileged Gateway Intents** and turn **all three ON**:
     - **Presence Intent** (online counts in analytics)
     - **Server Members Intent** (welcome messages, autoroles, member lists)
     - **Message Content Intent** (automod, custom commands, counting)

     ⚠️ If any of these is off, the bot **will not start** (it stops with `PrivilegedIntentsRequired`).
3. **OAuth2** page:
   - Copy **Client ID** → `DISCORD_CLIENT_ID`.
   - Click **Reset Secret**, copy it → `DISCORD_CLIENT_SECRET`.
   - Under **Redirects**, click **Add Redirect** and enter your dashboard callback URL, then **Save Changes**. For a home network that's:

     ```
     http://YOUR-SERVER-IP:8490/auth/discord/callback
     ```

     (find your IP with `hostname -I | awk '{print $1}'`). If you will use
     Tailscale Funnel or a domain with HTTPS, use that address instead - see
     `DEPLOYMENT.md`. This exact text is your `DISCORD_REDIRECT_URI`.
4. **Invite the bot to your server** - OAuth2 → **URL Generator**:
   - Scopes: tick **`bot`** and **`applications.commands`**.
   - Bot permissions: **Administrator** is simplest. (If you prefer to pick
     individually, the dashboard Overview later tells you which important
     permissions are missing: Manage Roles, Manage Channels, Kick, Ban,
     Moderate Members, Manage Messages, View Audit Log, Move Members; invite
     tracking also needs Manage Server.)
   - Open the generated URL, choose your server, **Authorize**.
5. In your Discord server: **Server Settings → Roles**, drag the bot's role
   **above** the roles it should manage (mute role, reaction roles, level
   roles). Discord never lets a bot manage roles above its own.

## Step 4 - Fill in `.env`  *(D. Environment variables and secrets)*

```bash
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in at least these four lines (no quotes, no spaces around `=`):

```dotenv
DISCORD_TOKEN=paste-your-bot-token
DISCORD_CLIENT_ID=paste-your-client-id
DISCORD_CLIENT_SECRET=paste-your-client-secret
DISCORD_REDIRECT_URI=http://YOUR-SERVER-IP:8490/auth/discord/callback
```

Recommended while setting up (commands appear instantly in your server):

```dotenv
DEV_GUILD_ID=your-server-id
```

(Discord → User Settings → Advanced → **Developer Mode** on, then right-click
your server icon → **Copy Server ID**.)

Save with `Ctrl+O`, `Enter`, then exit with `Ctrl+X`.

**Want music?** Also set a password now:

```bash
echo "LAVALINK_PASSWORD=$(openssl rand -hex 24)" >> .env
```

## Step 5 - Build and start

Build the images from this source code (takes a few minutes the first time):

```bash
podman-compose build
```

Start everything:

```bash
podman-compose up -d
```

With music, use these two commands instead (see also Step 7):

```bash
podman-compose --profile music build
podman-compose --profile music up -d
```

> **Pre-built images:** `podman-compose pull` downloads the published images
> from Docker Hub instead of building. They only contain changes that have
> been pushed to the `main` branch on GitHub. If you build locally, don't run
> `pull` afterwards - it replaces your local build.

## Step 6 - Check that it works

```bash
podman ps
```

You should see `mybot`, `mybot-webui` and `mybot-redis` with status **Up**
(after a minute or two, `(healthy)`).

Watch the bot's log (press `Ctrl+C` to stop watching - the bot keeps running):

```bash
podman logs -f mybot
```

Good signs: `Cogs: 37 loaded`, `Synced ... commands`, `Logged in as ReedMuhn#1234`.
(Without music it says `36 loaded, 1 disabled` - that is normal.)

**Database** *(F. Database initialization)* - created automatically on first
start; there is nothing to run. Check it exists:

```bash
ls -l data/bot.db
```

**Redis** *(H. Redis)* - should answer `PONG`:

```bash
podman exec mybot-redis redis-cli ping
```

**Dashboard** *(I. Dashboard)* - open `http://YOUR-SERVER-IP:8490` in a
browser on the same network, click **Sign in with Discord**, pick your server.
If you can't reach it from another computer, open the firewall port:

```bash
sudo firewall-cmd --add-port=8490/tcp --permanent
sudo firewall-cmd --reload
```

**In Discord** - type `/ping` in your server. The bot should answer.

## Step 7 - Music (optional)  *(G. Lavalink)*

Music needs the Lavalink audio server (Java runs *inside* its container - no
Java on your system needed) and about **1 GB of RAM**.

1. `LAVALINK_PASSWORD` must be set in `.env` (Step 4).
2. Let the Lavalink container write its plugin folder (rootless Podman runs
   it as user 322 inside the container):

   ```bash
   podman unshare chown 322:322 data/lavalink-plugins
   ```

3. Start with the music profile:

   ```bash
   podman-compose --profile music up -d
   ```

4. Check: `podman logs mybot-lavalink` should end with
   `Lavalink is ready to accept connections`, and `podman logs mybot | grep -i lavalink`
   should show `Connected to Lavalink node lavalink:2333`.
5. Join a voice channel and run `/music play never gonna give you up`.

If it connects but plays nothing, YouTube is blocking the server - see
**Troubleshooting: no audio** in `README.md` (OAuth `refreshToken` setup).

## Step 8 - Keep it running after a reboot

Follow **"Start automatically at boot"** in `DEPLOYMENT.md` (about four
commands). Also set up the backup command described there.

## Optional extras  *(J. Optional dependencies)*

| Feature | What you need |
|---|---|
| Twitch live alerts | `TWITCH_CLIENT_ID` / `TWITCH_CLIENT_SECRET` from <https://dev.twitch.tv/console/apps> |
| AI assistant | Any OpenAI-compatible API key, entered on the dashboard's **AI** page. For a local model (Ollama) also set `AI_ALLOW_PRIVATE_URLS=1`. |
| Access from outside your home | Tailscale Funnel or a reverse proxy with HTTPS - see `DEPLOYMENT.md`. |
| Start-up report in Discord | `BOOT_LOG_CHANNEL_ID=channel-id` |

## Something went wrong?

| Symptom | Fix |
|---|---|
| `DISCORD_TOKEN_required_in_.env` | A required line in `.env` is empty. |
| `short-name ... did not resolve` | You're on an old copy of `docker-compose.yml`; `git pull`. |
| Bot log: `PrivilegedIntentsRequired` | Turn on all three intents (Step 3.2). |
| Bot log: `Improper token has been passed` | Wrong `DISCORD_TOKEN` - reset it and paste again. |
| Dashboard: "Discord sign-in failed" | `DISCORD_REDIRECT_URI` doesn't exactly match the Redirect in the Developer Portal, or the client secret is wrong. |
| Login works but you're logged out immediately | `WEBUI_HTTPS_ONLY=1` while using plain `http://` - set it to `0`. |
| Server not listed after login | The bot must be in that server **and** you must own it or have Manage Server / Administrator. |
| Slash commands don't show up | Set `DEV_GUILD_ID` (instant), or wait up to an hour for global sync. Restart Discord. |
| You can't open/edit files in `data/` from your own user | Normal with rootless Podman: files there belong to container users. Read them with `podman unshare cat data/logs/errors.log`, back up with `scripts/backup-db.sh`. Don't `sudo chown` them - the containers fix their own files at start. |
| Music: `Lavalink node unavailable` in bot log | Lavalink still booting (wait 1-2 min) or `LAVALINK_PASSWORD` changed - restart both with the music profile. |
