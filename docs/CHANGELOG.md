# Changelog

## Unreleased - second line-by-line audit (2026-12-25)

Every file was read again line by line, then the fixes were audited. Nothing
needs to be changed by hand when updating.

Security and privacy
- **Mass bans through the bot now trip Anti-Nuke.** Discord's audit log names
  the bot for bans and kicks made with its commands or the dashboard, so a
  stolen staff account could use them without being counted.
- **While Anti-Nuke is on, only the server owner can loosen it.** Others with
  Full access can only make it stricter; raising the limits was as good as
  switching it off.
- **Bot Manager and Anti-Nuke moderator roles can't be given out
  automatically** by reaction roles, autorole, verification, levels, invites or
  sticky roles. They have no Discord permissions, so the old check missed them.
- **Nobody can clear or rewrite their own warnings and cases**, or decide their
  own AutoMod review, except the owner and Administrators. In Discord that also
  covers people ranked above you.
- **Dashboard Access no longer accepts display names.** Anyone could copy
  someone's. Use the user ID or exact username.
- **Talk needs your own permission** to see and write in the channel, and purge
  needs you to see it. Only people who can edit Dashboard Access can turn on
  the Channel Feed, which includes private channels.
- **The starboard no longer copies messages from hidden channels**, private
  threads or age-restricted channels to a board more people can read.
- YouTube links can't redirect the bot to another site or a private address.
- YouTube, Twitch and RSS titles can't ping anyone; YouTube only pings the role
  you picked.
- Access checks on the dashboard use the page that was really opened, not an
  address built from a header the visitor controls. This wasn't exploitable
  with the installed version of Starlette.
- An empty or cut-off `webui_secret_key` is replaced instead of being used.
- **Containers have fewer privileges**: no process can gain new ones, the bot
  and dashboard drop those they don't use, and can't change their own code.
- Database backups can only be read by you.
- A server can have at most 200 custom commands, 100 rules, 50 snapshots, and
  25 each of YouTube, Twitch and RSS watches. Existing ones are kept.

Moderation
- **Vote-kick is harder to abuse.** Starting and voting need a day in the
  server, staff can't be targets, at least 2 votes are needed, and each member
  can start one every 5 minutes.
- AutoMod also checks edits to messages too old to be in the bot's memory.
- Blocking someone from modmail also stops a conversation that's already open.
- Records show who really resolved a report, set a suggestion's status, made a
  snapshot or used mass timeout, instead of "dashboard".

Music
- **`/music back` works.** It failed every time.
- **`/music connect` joins the channel you pick** instead of the one you're in.
- **Settings changed on the dashboard are no longer undone** when someone uses
  `/music autoplay`.
- Skip and back move on when a track is set to repeat.
- Song names with a colon (`Re:Zero opening`) are searched for.
- `90` is accepted as a time, and means 90 seconds.
- Pause votes show their text, buttons say when something went wrong, and
  errors no longer show internal addresses.
- Lookups have a 3 second cooldown per member.

Other features
- `/extras giveaway` has `min_member_days`: only people who have been in the
  server that long can win.
- Reminders of people who left or are timed out are sent to their DMs instead
  of the channel. Each person can have 25 waiting.
- Short cooldowns on opening tickets (2 minutes), suggestions (1 minute),
  reports and polls (30 seconds), and 30 AI questions per server each minute.
- Temporary voice channel names are checked against AutoMod's word list.
- Approving a suggestion no longer disables the buttons of the others.
- A number that's too large gives a clear error instead of a server error.

For developers
- discord.py 2.5 or newer is required. The images already have it.
- Pull requests are tested by GitHub Actions; nothing is published from them.

## Unreleased - full audit: moderation, setup and everyday bugs (2026-12-24)

New
- **`/setup`** shows missing permissions, settings that can't work, and what to
  turn on next. The bot also says hello with a pointer to it when it joins a
  server. Optional `DASHBOARD_URL` sets the address it shows.
- **`/ticket setup`** turns tickets on from Discord and can create a private
  category. The bot told people to run `/setuptickets`, which didn't exist.
- Durations accept `1h30m`, `10 minutes` and `1 day and 2 hours`.

Security and privacy
- **`/ask` no longer reveals private channels.** With channel indexing on, it
  searched every indexed channel for anyone who asked. It now only uses
  channels that everyone who can see the answer can read. Deleted messages and
  channels leave the index, and edits are followed.
- **A private-network guard could be bypassed.** An AI or RSS address written
  with look-alike digits (`１２７.０.０.１`) reached the bot's own network. The
  address is now checked as it's really used, and again when connecting.
- **Emergency buttons check who clicked**, like other moderation buttons.
  Locking channels needs Manage Channels, revoking invites Manage Server, and
  mass timeout Timeout Members; it skips anyone ranked at or above you.
- **Only people who can edit Dashboard Access can choose Bot Manager roles**
  or bring removed ones back with a snapshot. Anyone with Full access could use
  that to get past the moderation permission checks.
- **Music no longer opens direct links by default.** Any member could make
  Lavalink open private network addresses. Radio streams and `.mp3` links need
  `MUSIC_ALLOW_DIRECT_LINKS=true`; YouTube, SoundCloud and so on don't.
- Huge modmail files or AI replies can't fill the bot's memory any more.
- **"Unban now" on the dashboard checks permissions** like the other
  moderation buttons: whoever clicks it needs Ban Members in Discord.
- **A saved AI key is only sent to the address it was saved for.** Changing the
  API base URL removes it, so it has to be entered again.

Moderation
- **A permanent ban, or a longer tempban, is no longer undone** when an
  earlier tempban on the same person runs out.
- **Leaving and rejoining no longer gets someone out of a timed role mute.**
- **AutoMod checks edited messages**, not just new ones.
- **Someone Anti-Nuke stripped of roles can't get them back** by rejoining or
  when a mute ends. The log lists the roles so staff can restore them.
- AutoMod's DM about a kick or ban is sent before the removal; it usually
  couldn't be delivered after.
- `/moderation kick`, `tempban` and `unmute` use the same checks and logging as
  the rest. You can't unmute yourself or someone ranked above you.
- `tempban`, warnings and cases work for people who have left the server.
- A second temporary nickname no longer loses the original one.
- Restoring a settings snapshot also turns off what was off when it was taken,
  and covers goodbye messages, mute permissions and ticket options.
- Ignored log channels, no-XP channels and invite-exempt channels now cover the
  threads inside them.
- A lockdown interrupted by a restart can be fully unlocked again.
- Unmuting early cancels the timer, so it can't end a later mute.

Tickets, modmail and other features
- **Members whose ticket channel was deleted by hand can open tickets again.**
- **Modmail stays private** even in a category everyone can see. Quick double
  messages no longer open two threads, long messages are delivered whole, and
  choosing between servers works.
- **`/music lyrics` works for full songs**; it failed for nearly all of them.
- `/music playlist add` with a song name adds that song, not every search
  result, and says so when the playlist is full.
- `/extras giveaway-end` only ends giveaways from the same server. It accepted
  any server's message ID. It takes a message link too. People who left can't
  win, and a giveaway whose channel was deleted no longer retries forever.
- Live counters wait at least 6 minutes between renames, so Discord's limit no
  longer holds up every server's counters.
- Polls show their number, which `/poll close` needs.
- Custom commands ignore upper/lower case, and long lists no longer fail.
- A reminder falls back to a DM when its channel is gone.
- The welcome message is still sent when the picture can't be.
- Birthdays aren't announced for people who left.
- `/verification set` says which channels unverified members can still see.
- Commands that pick a channel warn when the bot can't post there.
- Commands that need a server no longer show up in DMs with the bot.

## Unreleased - security: check the Lavalink download (2026-12-21)

- The Lavalink image build now verifies `Lavalink.jar` against a SHA-256 and
  stops if it doesn't match. When you change `LAVALINK_VERSION`, change
  `LAVALINK_SHA256` too.
- The three Dockerfiles use full base image names (`docker.io/library/...`):
  Podman refuses short names when there is no terminal, so scripted builds failed.

## Unreleased - fix: bugs found in the follow-up audits (2026-12-21)

- **Level and invite rewards can't be a role with moderation or admin
  permissions any more**, matching reaction roles, autorole and verification.
  Checked on the dashboard and again each time a role is given.
- **The bot never pings @everyone or a role unless a feature means to.** An
  RSS or Twitch title, a member's name or text in a fun command could.
- **A deleted RSS post or YouTube video no longer re-announces older ones.**
- `/music queue`, `/music search`, warnings, cases, notes, reports, rules,
  banned words, YouTube watches, level roles, logging status and role-change
  logs no longer fail when the list is longer than Discord allows. Rules
  continue in more messages; the others end with "...and N more".
- `/music playlist create` (with a link), `add` and `play` no longer time out on
  slow lookups, and `create` says when a link couldn't be imported.
- XP boost and level roles must be a role that exists in the server.

## Unreleased - fix: reaction-role and birthday bugs (2026-12-21)

- Deleting a reaction-role message (or its channel) now removes its bindings;
  the dashboard and `/reactionrole list` used to keep showing it.
- `/reactionrole list` works past about 15 bindings: it exceeded Discord's
  2,000-character limit and failed. Long lists are split over messages.
- A reaction made while Discord had a temporary problem looking up the member
  is retried instead of lost.
- February 29 birthdays are announced on February 28 in non-leap years; they
  were skipped.
- Saving the same birthday again no longer repeats that day's announcement.

## Unreleased - fix: dashboard 500 errors (2026-12-21)

- The dashboard image was missing `core/roles.py` and `core/requester.py`
  (needed since the 2026-12-21 safety pass), so Welcome & Roles, Reaction
  Roles and every queued moderation action (kick, ban, timeout, purge, ...)
  failed with "Internal Server Error". Both files are now in the image, and a
  new test rebuilds the image's file layout and imports every shared module
  the dashboard uses, so a missing file fails the build instead of production.

## Unreleased - dashboard styles, themes and birthday sign-ups (2026-12-21)

- **Birthday sign-ups.** New switch on the dashboard's Birthdays page: "Let
  members add their own birthday" (on by default, as before). Off stops
  `/birthday set`, `/birthday remove` and the sign-up buttons; saved
  birthdays stay. New `/birthday panel` posts a sign-up message with "Add my
  birthday" (a short month/day form) and "Remove mine" buttons, which keep
  working after restarts. The setting is included in config snapshots.
- **Wii and PS3 styles follow your theme.** They used fixed colours; now they
  use the theme picked in Dashboard Settings, like Original. New "Wii" and
  "PS3" themes bring back the consoles' own colours. The PS3 menu gained a
  Settings category (it had no way to reach Dashboard Settings).
- **Original style fixes:** the top bar stays put while scrolling and the
  sidebar fills the window (it left a gap at the bottom); the server name is
  centred in the top bar; pages no longer jump sideways between short and
  long pages; on phones the menu folds behind a Menu button instead of
  filling the top of every page; switches sit beside their label again (a
  generic checkbox rule was stacking them) and use theme colours.
- **Updates show up straight away:** CSS and JavaScript are now revalidated
  on every load, so a browser can't keep an old stylesheet after an update.
- Page titles all read "Page - Server", and the bot name is spelled
  "Reedmuhn" consistently.

## Unreleased - purge after a message (2026-12-21)

- `/moderation purge` has a new `after` option: paste a message link or ID
  and everything newer than it is deleted (up to 1000; the message itself
  stays). `amount` is now optional when `after` is given.
- The `user` filter accepts people who already left or were banned.
- Works in threads and voice/stage channel chats, not just text channels.
- One shared implementation (core/purge.py) for the slash command and the
  dashboard queue. A member filter now looks through at most 5000 messages
  instead of the whole channel, and a Discord outage part way through stops
  the purge and reports how many were deleted instead of failing silently.

## Unreleased - safety, reliability and usability pass (2026-12-21)

Details and reasoning: the 2026-12-21 audit and implementation notes.

**Code-review fixes (same pass)**
- A scheduled event with broken data no longer stops the scheduler (and
  with it every tempban unban and reminder).
- `/moderation ban`, `unban`, `timeout` and `untimeout` defer their reply
  first, so a slow Discord call can't expire the reply after the action
  already happened.
- Moderation replies that repeat the reason can no longer ping @everyone or
  a role.
- The reaction-role builder accepts number emojis (1️⃣) and still
  shows an error if the saved form draft is too big for the session cookie.
- Dashboard reaction roles now apply Discord's rule to the person who asked:
  they can't hand out a role at or above their own highest role.
- Goodbye messages are skipped for banned members.

**Security**
- Dashboard moderation now checks the *person who asked*: their Discord
  permission and role rank, the same rules as the slash commands. The case
  record names them. Requests queued before this update are refused.
- Anti-Nuke: bans and kicks have their own, higher threshold (10 by default)
  so normal moderation doesn't trip it; moderator roles can be exempted; only
  the owner can turn it off or exempt people; the dashboard no longer resets
  Timeout / Strip roles punishments to Ban.
- Roles with moderation or admin permissions can't be handed out
  automatically (autorole, verification, reaction roles, sticky roles).

**Reliability**
- Dashboard warnings now reach escalation tiers when the warning window is
  "never expires" (it previously counted only the newest warning).
  Existing servers may see a tier fire on the next dashboard warning.
- Reaction-role menus, YouTube watches and giveaway endings show their real
  result (done, partly done with what failed, or why it was refused) instead
  of "queued". Old requests expire after an hour instead of firing late, and
  requests interrupted by a restart are marked failed.
- A banner says when the bot looks offline. Saved settings now confirm with
  "Saved.". Permission refusals in Discord say which permission is needed
  instead of "Something went wrong".

**Dashboard**
- Visual reaction-role builder: pick the channel, emojis and roles, see a
  preview, get per-row errors; existing menus are grouped by message.
- Quickstart is a live checklist, with a full bot-permission check.
- Welcome page: an off switch that keeps your text, a live preview, and a
  new goodbye message.
- Confirmations on hard-to-undo actions, names instead of raw IDs on
  suggestions, readable help text in every theme, and Staff users no longer
  see settings forms they can't use.

**Discord commands**
- New: `/moderation ban`, `unban`, `timeout`, `untimeout` (same code as the
  dashboard; bans, kicks, timeouts and mutes from the dashboard now get case
  numbers too), and `/help`.
- Admin-only groups are hidden from members via `default_permissions`. Server
  admins can change this under Server Settings > Integrations; a Bot Manager
  role without the Discord permission must be added there to see them.
- Removed the `!help` prefix command and 46 configuration commands whose
  settings live on the dashboard (reaction-role menu/remove, AutoMod GIF
  lists, escalation and invite settings, leveling/counter/Twitch/RSS setup,
  logging channels, Muted role settings, sticky-role exclusions, voice hub
  setup, ticket setup, Anti-Nuke tuning, welcome message, counting save
  settings, YouTube remove). Discord command sync can take up to an hour.

## 2026-12-16 - relicensed to AGPLv3-or-later

- **License change:** new releases are under the GNU AGPL v3 or later instead
  of MIT. Forks stay welcome; closed-source forks are not. Earlier MIT-licensed
  copies stay MIT. Bundled Vocard/Sapphire/Lavalink code keeps its MIT notices.
- **New:** `/source` command and a *Source code* link in the dashboard sidebar,
  which offer the running copy's source (AGPLv3 section 13). Forks set
  `SOURCE_CODE_URL` to their own repo.
- Added `# SPDX-License-Identifier: AGPL-3.0-or-later` headers to Reedmuhn's
  own Python files.

## 2026-12-09 - AutoMod banned-word false positives

See `docs/bugs/2026-12-09-automod-alike-words-false-positive.md`.

- **Fixed:** with "alike words" on, the banned-word filter could remove
  innocent messages. It glued the whole message together before searching,
  so a banned word could match across two words ("last night") or inside an
  unrelated word. Matching is now word by word; spaced-out, leetspeak,
  punctuated, stretched and accented evasions are still caught, plus common
  endings (-s, -ing, ...).
- **New:** end a banned word with `*` (`bad*`) to deliberately match every
  word that starts with it. Partial words only count when you ask for it.
- Exact matching now handles fullwidth letters, zero-width characters and
  terms that start with a symbol (`$tuff`).
- Removals now say `exact match` or `alike-words match`; the staff log also
  shows the matched term (spoilered). The term is never sent to the member.

## 2026-11-30 - audit and deployment hardening

See `AUDIT.md` for the full findings. Highlights:

- **Clean shutdown.** `podman stop` / `docker stop` now shut the bot down
  gracefully (SIGTERM handler); before, the bot ignored SIGTERM as PID 1 and
  was killed after the timeout.
- **Container permissions.** The bot and WebUI containers no longer
  `chown -R` the whole `data/` folder on every start (which re-owned
  Redis' and Lavalink's sub-folders).
- **Podman compatibility.** Image names are fully qualified (`docker.io/...`)
  so `podman-compose` works without an interactive terminal.
- **Healthchecks** for every service; new unauthenticated `/healthz` on the
  WebUI (returns only `ok`).
- **Settings that silently did nothing in containers** now work:
  `BOOT_LOG_CHANNEL_ID`, `DISABLED_COGS` (and the new `AI_ALLOW_PRIVATE_URLS`).
- **Redis** reconnects automatically after an outage (throttled) instead of
  staying in memory-fallback mode.
- **Lavalink**: failed connection attempts no longer leak an HTTP session and
  a listener each; node sockets are closed on shutdown.
- **Background loops** (giveaways, live counters, YouTube) can no longer stop
  for good after one database error; live counters only rename a channel
  when the number changed (Discord allows 2 renames per 10 minutes).
- **A-Z Lyrics** provider fixed (missing import).
- **Backups:** `scripts/backup-db.sh` makes a consistent online copy.
- New docs: `INSTALL.md`, `DEPLOYMENT.md`, `CONFIGURATION.md`, `AUDIT.md`.

## 2026-11-28

- **Selectable dashboard styles.** The production Reedmuhn layout stays the
  default. A Wii style (channel menu, bottom bar with a clock) and a PS3 style
  (XMB category row, slow wave background) are per-browser alternatives. They
  share the same templates, routes, authorization checks and backend; the choice
  is not stored in the server database.
- **Consistent private log-channel names.** All automatic logging destinations
  use the `🔒┊` prefix. Automatic setup reuses and renames older unprefixed
  Reedmuhn log channels when Discord permits it, and reuses the existing legacy
  channel rather than creating a duplicate if renaming is denied.
- **Docker publishing is gated by tests.** Bot tests, WebUI tests, Python
  compilation, and dashboard JavaScript syntax checks run before either image
  is built and pushed.

Security fixes have their own history in `.github/SECURITY.md`. This file is
everything else: features, behavior changes, reorganizations.

## 2026-11-21

- **Warnings no longer age out of the escalation count by default.** The
  AutoMod "Warning window" used to default to 3600 seconds, so a member's
  warnings stopped counting toward the escalation tiers after an hour (saved
  warnings were never deleted; they just stopped counting). The window is now
  `0` for new servers, meaning warnings never age out. Enter a number of
  seconds (up to 604800) on the AutoMod page to get the rolling window back.
  **Servers that already have a window saved keep it**; set it to `0` on the
  AutoMod page if you want warnings to count forever. A punishment that
  resolves an escalation cycle still starts the count over.
- **Wiki pages in the dashboard.** A new *Wiki* entry under Overview opens
  short manual pages for each feature: what it does, its slash commands and
  the permission each needs, defaults, and where to configure it. Staff access
  can read them. The command lists are generated from `cogs/` by
  `scripts/gen_help_commands.py` into `webui/help_commands.py`; a test fails if
  they drift, so after adding or renaming a slash command run
  `python scripts/gen_help_commands.py`.

## 2026-11-07

- **Repo tidy-up.** The eight loose modules that sat in the repo root
  (`db.py`, `utils.py`, `scheduler.py`, `framework.py`, `automod_checks.py`,
  `redis_client.py`, `safe_feed.py`, `welcome_card.py`) now live in a `core/`
  package; imports are `from core.x import ...`. `QUICKSTART.md` and
  `THIRD_PARTY_NOTICES.md` moved to `docs/`. Removed `UPGRADING.md` (a one-off
  note for overlaying a zip on an old checkout).
- **`core/db.py` (6,455 lines) split into the `core/db/` package**, one mixin
  per feature area (`moderation.py`, `automod.py`, `community.py`,
  `engagement.py`, `tickets.py`, `tempvoice.py`, `dashboard.py`, ...).
  `from core.db import Db` is unchanged, `Db` still has exactly the same 463
  methods, and every method body is identical.
- No behavior changes; same tests, same results.

## 2026-11-06

- **Repo cleanup:** removed scattered dated audit/change-log files in favor of
  one `.github/SECURITY.md` (vulnerability history) and this `CHANGELOG.md`. Removed
  `third_party/DINGOLINGO-GPL-3.0.txt` and `third_party/RED-DISCORD-BOT-LICENSE.txt`
  and their mentions — neither was a runtime dependency (DingoLingo was a
  design reference only).
- **Lavalink is now optional.** The bundled Lavalink service doesn't start
  with a plain `docker compose up -d` (`profiles: ["music"]` — start it with
  `docker compose --profile music up -d`). With no `LAVALINK_PASSWORD` set,
  the bot starts normally and the music cog shows as **off** (not failed) in
  the boot report; set the password to turn it on.
- **One shared `core/db.py`.** The bot and dashboard used to each carry their own
  copy of the database layer, and they had drifted apart. There is now a
  single `core/db.py` that both import; the dashboard's Dockerfile
  copies it in at build time.
- **`webui/main.py` split into per-section routers** (mirroring `cogs/`), so a
  single ~3,900-line file isn't the only way to find a route.
- **Create-a-VC ("Temporary Voice") creator permissions:** admins pick what a
  room's creator can do inside their own room (rename/edit, manage
  permissions on that room, invites, mute, deafen, move, priority speaker).
  The list is a hard ceiling enforced in the dashboard, the database and the
  bot — Administrator, Manage Server and server-wide Manage Roles can never
  be granted this way. Optional temporary role (deleted with the room),
  optional log channel, one room per person, a per-server cap, a short
  cooldown, expiring invites. New `/voicehub rename`, `/voicehub invite`,
  `/voicehub perms` commands.
- **Server info:** the dashboard Overview and a new `/serverinfo` command show
  member counts (people vs. bots), channels, roles, boosts, owner, server age,
  verification level, and flag any bot permission the server is missing.
- Fixed a crash in the music embed template language when a template had no
  `??` branch.
- Corrected dashboard Permissions page text that claimed Bot Manager roles
  could open the dashboard (they never could).

## 2026-11-02

- **Dashboard rework:** per-user Discord OAuth2 (`identify guilds`) replacing
  shared-password-only access; a server is shown only when the signed-in user
  owns it or has `MANAGE_GUILD`/`ADMINISTRATOR` there and the bot is actually
  installed. 22 new OAuth tests against a fake Discord API.
- **Cog reorganization:** cogs moved into feature folders
  (`moderation/`, `community/`, `utility/`, `fun/`, `music/`, `notifications/`,
  `dashboard/`). Dropping a `.py` file with an `async def setup(bot)` into a
  folder is enough to add a cog — nothing to register by hand. A folder also
  works the same way (add an `__init__.py`).
- **Boot report:** the bot posts an embed on startup listing every cog by
  folder — loaded, failed (with the error), or disabled/off — instead of
  silently swallowing load failures.
- **Dashboard access levels:** Full vs. Staff access per server, with a
  per-viewer-scoped action log.
- **Counting game rewritten:** saves are now server-wide (one shared bank,
  default off) instead of per-member; only plain whole numbers count (math
  expressions no longer do); `/counting calc` and milestone-emoji reactions
  were removed in favor of `/counting save-config`. Existing databases upgrade
  automatically (old columns/tables are left in place, unused, rather than
  dropped).
- **AutoMod invite-link controls:** what used to be a single on/off switch is
  now `strike` / `delete` / `log` action modes, an allowlist (invite code,
  invite link, or server ID), an "allow this server's own invites" toggle, and
  exempt channels — all default to the old all-or-nothing behavior until
  configured.
- Sidebar/navigation cleanup: duplicate nav icons and dead markup removed;
  "Counting Game" and "Music" filed under Fun & Economy; "Live Counters" filed
  under Server Tools; the orphaned, unreachable `templates/extras.html` page
  deleted.
- Dashboard Log page no longer claims a shared password.

## 2026-10-22

- Poll embeds and the dashboard Polls page now show who voted for each option
  (grouped by choice, existing vote data reused — no migration needed).
- Theme picker in the new top-navigation layout now opens downward instead of
  overlapping the controls row.
- RSS/Atom feed URL validation tightened: explicit HTTP/HTTPS ports must match
  their scheme.
- Poll finalization retries editing the Discord message instead of giving up
  when a Discord API call fails mid-close; a "Retry Discord update" action was
  added to the dashboard for polls stuck in that state.
- Giveaway-ending failures now release the atomic "ended" claim and retry,
  instead of leaving a giveaway permanently stuck as ended with no winner
  announced.

## Earlier

Counting game, AutoMod, the OAuth dashboard rework and the CSRF/session
hardening all went through earlier iterations before the dates above; see
`.github/SECURITY.md` for the security-relevant subset of that history. Nothing
earlier than 2026-10-12 is tracked here in detail.
