# Music

Reedmuhn includes a `/music` command group built on the Vocard-derived
`voicelink` engine and a separate **Lavalink** audio server. Music data
(playlists, history, per-server settings) is stored in Reedmuhn's normal SQLite
database; no extra database is needed.

Music is **optional** and off until `LAVALINK_PASSWORD` is set and the Lavalink
container is started with the `music` compose profile - see
[`INSTALL.md`](../INSTALL.md#step-7---music-optional).

## Commands

- `/music` - connect, play, search, pause/resume, skip, queue, volume, loop,
  shuffle, seek/rewind/forward, lyrics, filters, and more
- `/music playlist` - create, list, add to, play, and delete saved playlists

Playback controls follow a DJ policy: the DJ role, configured bot-access users
and people with Manage Server can always use them; other listeners vote
(pause, resume, skip one track, go back one track, shuffle, leave) or are
refused. Lookups (play, search, lyrics, playlists) have a 3 second cooldown per
member, because they all come from the bot's one address.

## Configuration

Per-server settings (default volume, DJ role, 24/7 mode, self-deafen) are on
the **Music** page of the dashboard. Bot-wide defaults are environment
variables in `.env`:

| Variable | Default | Purpose |
|---|---|---|
| `LAVALINK_PASSWORD` | *(blank = music off)* | Shared secret with the Lavalink container. |
| `LAVALINK_HOST` | `lavalink` | Lavalink hostname (the compose service name). |
| `LAVALINK_PORT` | `2333` | Lavalink REST/WebSocket port. |
| `LAVALINK_SECURE` | `0` | `1` for an external node behind TLS. |
| `MUSIC_SEARCH_PLATFORM` | `youtube` | Source for plain-text searches. |
| `MUSIC_LYRICS_PLATFORM` | `lrclib` | Lyrics provider. |
| `MUSIC_MAX_QUEUE` | `1000` | Max tracks per server queue. |
| `MUSIC_MAX_PLAYLISTS` | `10` | Max saved playlists per user. |
| `MUSIC_MAX_TRACKS` | `500` | Max tracks per saved playlist. |
| `MUSIC_INACTIVE_CLEANUP` | `600` | Seconds of inactivity before leaving voice. |
| `MUSIC_ALLOW_DIRECT_LINKS` | `false` | Lets `/music play` open a direct link to any audio file or radio stream. Off by default: any member could use it to make Lavalink open addresses on your private network. YouTube, SoundCloud, Bandcamp, Twitch and Vimeo links work either way. |

Full details: [`CONFIGURATION.md`](../CONFIGURATION.md#4-music--lavalink-optional).

Self-deafen is **off by default** and toggled per server on the Music page. A
background loop re-applies the saved setting every 30 seconds, so it corrects
itself if something else changes the bot's voice state.

With quadlets, direct links need `Environment=LAVALINK_SERVER_SOURCES_HTTP=true`
in the Lavalink unit; `MUSIC_ALLOW_DIRECT_LINKS` is only read by compose.

## Troubleshooting: no audio / "Sign in to confirm you're not a bot"

YouTube periodically tightens its bot detection, and Lavalink's
[`youtube-source`](https://github.com/lavalink-devs/youtube-source) plugin
(configured in `lavalink/application.yml`) has to keep up. If `/music play`
connects to voice but nothing plays, check the Lavalink container's logs for
`AllClientsFailedException`, `Sign in to confirm you're not a bot`, or
`No supported audio streams available`:

```bash
podman logs mybot-lavalink        # or: docker logs mybot-lavalink
```

That's a YouTube/plugin issue rather than a Reedmuhn bug. Fixes, roughly in
order of effort:

1. **Update the client list.** YouTube breaks individual InnerTube clients
   over time; check the plugin's
   [client table](https://github.com/lavalink-devs/youtube-source#available-clients)
   for the current recommended set and update `plugins.youtube.clients` in
   `lavalink/application.yml`.
2. **YouTube sign-in (OAuth)** - the most reliable fix once client-list
   updates stop helping. The shipped `lavalink/application.yml` already has
   `plugins.youtube.oauth.enabled: true` and the `TV` client, which is the
   one that uses the sign-in.
   1. Start (or restart) Lavalink and watch its log:
      `podman logs -f mybot-lavalink`. It prints a Google device-login
      address and a short code.
   2. On any device (a phone is fine), open that address, sign in with a
      **burner Google account, not your main one** (the plugin warns the
      account can be rate-limited or banned), and enter the code.
   3. The same log then prints a `refreshToken`. Store it as a secret, never
      in `application.yml` (this repository is public):
      ```bash
      podman secret create reedmuhn_youtube_refresh_token -   # paste the token, then Ctrl-D
      ```
      Add `Secret=reedmuhn_youtube_refresh_token,type=env,target=PLUGINS_YOUTUBE_OAUTH_REFRESHTOKEN`
      to the Lavalink unit (`~/.config/containers/systemd/mybot-lavalink.container`),
      then `systemctl --user daemon-reload && systemctl --user restart mybot-lavalink`.
      With Compose, put `YOUTUBE_REFRESH_TOKEN=...` in `.env` and uncomment
      the matching line in `docker-compose.yml`.

   Without a saved token, every restart asks for the device sign-in again.
3. **poToken** is a lighter, no-login alternative that only helps the
   `WEB`/`WEBEMBEDDED` clients and needs periodic regeneration - see the
   plugin's [poToken docs](https://github.com/lavalink-devs/youtube-source#using-a-potoken).

## The Lavalink image

The Lavalink node is published as the `lavalink` tag of the same Docker Hub
repository as the bot and dashboard images:
`docker.io/reedman27/reedmuhn-bot:lavalink` (Lavalink 4 on Java 21, with
Reedmuhn's `application.yml` baked in).

`.github/workflows/lavalink-publish.yml` publishes it whenever anything
under `lavalink/` changes on `main` (or on the `lavalink` branch, or when run
by hand). The main workflow publishes `bot` and `webui`.

Because `lavalink/application.yml` is baked into the image, there is no host
config file to hot-edit. Two ways to change it:

- **Test locally, without publishing anything.** With your edit made to
  `lavalink/application.yml`:
  ```bash
  podman-compose --profile music build lavalink    # or: docker compose --profile music build lavalink
  podman-compose --profile music up -d lavalink
  ```
  This only replaces your local image. Don't run `compose pull` afterwards,
  or the published image replaces your local one.
- **Publish (maintainer).** Push the change to `main` (or the `lavalink`
  branch) to rebuild the `:lavalink` tag. Everyone pulling that tag gets the change
  on their next update.

## Redis and music

Music doesn't use Redis. For what Redis does in Reedmuhn (cooldowns, rate
limits, instant dashboard-to-bot wake-ups; optional, with an in-memory
fallback), see [`ARCHITECTURE.md`](ARCHITECTURE.md#redis).

## Credit

The music subsystem is derived from **Vocard** by Vocard Development /
ChocoMeow (MIT); the original license is kept in `voicelink/VOCARD_LICENSE`.
Audio is served by **Lavalink** (MIT). See
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
