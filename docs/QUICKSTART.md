# Reedmuhn quickstart

Ten minutes from zero to a protected, logged server.

## 1. Run it
```bash
cp .env.example .env      # fill in DISCORD_TOKEN and WEBUI_PASSWORD (the dashboard password you choose)
mkdir -p data/redis data/lavalink-plugins
podman-compose up -d --build      # Fedora/Podman (or: docker compose up -d --build)
```
Full Fedora walkthrough: [`INSTALL.md`](../INSTALL.md). Music is optional: set `LAVALINK_PASSWORD` in `.env` (any long random string) and run `podman-compose --profile music up -d` to add it. Without it the bot runs normally and the boot report shows music as off.

The dashboard is on port 8490; log in with your `WEBUI_PASSWORD`. Invite the bot with the OAuth2 URL Generator in the Discord Developer Portal (scopes `bot` + `applications.commands`) - that is only how the bot joins your server.

## 2. Watch it boot
Set `BOOT_LOG_CHANNEL_ID` in `.env` to a private channel and restart. The bot posts every cog file it loaded, grouped by folder, with the error if one failed. Skip features you don't want with `DISABLED_COGS=music,fun`.

## 3. Keep the dashboard private
There is one login: the `WEBUI_PASSWORD` from your `.env`. Whoever knows it can manage every server the bot is in, so use a long random one (`openssl rand -base64 24`), don't share it, and don't put the dashboard on the open internet without HTTPS in front of it. Login details: [AUTHENTICATION.md](AUTHENTICATION.md).

## 4. Turn on the essentials
1. **Logging** - auto-create the log channels. They're private and named with a `🔒┊` prefix (`🔒┊message-logs`, `🔒┊member-logs`, ...); unprefixed channels from older versions are reused and renamed when Discord allows it, and channels you picked yourself are left alone.
2. **AutoMod**, **Raid Detection**, **Anti-Nuke** - pick your thresholds.
3. **Welcome & Roles**, **Verification** - greet and gate new members.
4. **Temporary Voice** (optional) - pick hub channels, then choose what each room's creator can do inside their own room, whether they get a temporary role, and where creations are logged. Members can read the setup with `/voicehub perms`.
5. Everything else (tickets, reaction roles, leveling, music...) is optional.

The dashboard **Overview** shows people vs bots, channels, roles, boosts, owner and server age, and warns you if the bot is missing a permission its features need. `/serverinfo` shows the same in Discord.

## 5. Make it yours
Each folder under `cogs/` is one area and each file is one feature, so you can change a feature without touching the others. See `cogs/README.md` for adding, disabling and organizing cogs.
