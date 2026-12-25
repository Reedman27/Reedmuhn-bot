# Signing in to the Reedmuhn dashboard

The Reedmuhn dashboard - both the [hosted instance](https://serverhat.tail973a97.ts.net)
and any self-hosted copy - uses **"Sign in with Discord"** (Discord OAuth2).
There is no Reedmuhn account to create and no dashboard password. Everything
below describes what the code in `webui/main.py` actually does.

## In short

1. Click **Continue with Discord**.
2. Discord asks you to let the app see **your basic profile** and **which servers you're in**. Click **Authorize**.
3. You're back on the dashboard, which lists the servers you're allowed to manage.
4. Pick a server and change its settings. Changes are carried out by the Reedmuhn **bot**, not by your Discord account.

Signing in never lets Reedmuhn read your messages or DMs, post as you, join
servers for you, or change anything on your account.

## What is requested from Discord

| Scope | Discord shows it as (roughly) | Used for |
|---|---|---|
| `identify` | Your username, avatar and banner | Your Discord user ID and display name, to show who's signed in and to attribute dashboard actions. |
| `guilds` | Know what servers you're in | Your server list with your permissions in each, to decide which servers you may manage. |

No other scopes are requested. If you untick either scope, sign-in is refused.
The dashboard's own Discord API calls are limited to: exchanging the login code,
`GET /users/@me`, `GET /users/@me/guilds`, refreshing the login, and revoking it
at logout.

## Which servers you can open

After sign-in the dashboard shows a server only when **both** are true:

1. **The Reedmuhn bot is in that server.** The dashboard can only manage
   servers the bot has joined. If it isn't there yet, someone with Manage
   Server permission has to add it first. For the hosted instance, use
   [Add Reedmuhn to your server](https://discord.com/oauth2/authorize?client_id=1535064202979311616&permissions=8&integration_type=0&scope=bot+applications.commands).
2. **You have access there**, by one of these rules:

| You are... | Access |
|---|---|
| The server owner | **Full**, always, and can edit the Dashboard Access list |
| On the server's **Dashboard Access** list | The level you were given: **Full** or **Staff** (an entry here overrides your Discord permissions) |
| A member with **Administrator** or **Manage Server** | **Full**, and can edit the access list - unless the owner switched the server to *only the owner and listed people* |
| Anyone else | No access; the server isn't listed |

**Staff** access is a reduced view for moderators: Overview, Quickstart,
Search, Moderation, Moderation Queue, Reports, Tickets, Modmail, Suggestions,
Staff Activity and the Wiki, with moderation actions (warnings, cases, mod
actions, reports, tickets) but no settings pages.

**Full** access doesn't cover everything. Some things stay with the people who
can edit the access list: choosing Bot Manager roles and turning on the Channel
Feed. Only the server owner can turn Anti-Nuke off, exempt someone from it, or
make it less strict while it's on. Nobody can clear or rewrite their own
warnings and cases, except the owner and Administrators. Moderation actions,
Talk messages and emergency buttons also need the matching permission in
Discord, whatever your dashboard access.

To add someone to the access list, use their user ID or exact username. Display
names aren't accepted, because anyone can copy one.

Permissions are checked again on **every page and every action**, against your
live Discord server list (cached for 60 seconds). Typing another server's ID
into the address bar doesn't get around it. If you lose Manage Server in
Discord, dashboard access goes within about a minute. If Discord can't be
reached and there's no recent answer, access is denied.

## Sessions

* Your browser gets one **signed session cookie** (`HttpOnly`, `SameSite=Lax`,
  and `Secure` when the instance runs on HTTPS - the hosted instance does). It
  holds a random session ID, your display name, the server you picked and an
  anti-forgery token. **It does not contain your Discord tokens.**
* A session lasts **12 hours**, then you sign in again. Signing in again
  replaces the old session.
* Discord login tokens are refreshed automatically while you use the site.
* Every form on the dashboard is protected against cross-site request forgery
  (a per-session token plus an origin check).

## Signing out

**Log out** (on the *Dashboard Settings* page):

1. deletes the session and its stored Discord tokens from the server,
2. asks Discord to revoke those tokens, and
3. clears the cookie.

You can also remove access from Discord at any time: **User Settings ->
Authorized Apps -> Reedmuhn -> Deauthorize**. The dashboard notices on your
next page view (within about a minute) and signs you out.

## What is stored, and who can see it

Stored in the instance's SQLite database:

| Data | Kept for | Visible to |
|---|---|---|
| Session ID and expiry time | Until logout or 12 h expiry | Nobody (internal) |
| Your Discord user ID, display name, OAuth access + refresh tokens | Deleted at logout or when the session expires | Nobody (used only to call Discord for you) |
| Sign-in log: time, IP address, success/failure, user ID, display name | Newest 500 entries | You see your own sign-ins on *Dashboard Settings -> Dashboard Log* |
| Action log for each dashboard change: time, server, IP address, page path, result, user ID, display name | Newest 1000 entries | People with **Full** access to that server see its entries; other people's IP addresses are shown as "hidden" |
| The server settings you save | Until changed | Others with access to that server |

On the **hosted instance**, this database is on Reedman27's server, and
Reedman27 as the operator can technically access it. On a self-hosted copy it
is on your own machine.

Separately from sign-in, the **bot** keeps a cache of the channels, roles and
member names of servers it is in so the dashboard can show names instead of
IDs, and logs moderation and server activity according to each server's own
settings. That is server data handled by the bot, not data from your OAuth
login.

## For self-hosters

OAuth needs `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET` and
`DISCORD_REDIRECT_URI` (see [`CONFIGURATION.md`](../CONFIGURATION.md)). The
redirect URI must match one registered in the Discord Developer Portal
exactly. A local password login (`WEBUI_PASSWORD`) exists only for development
when OAuth is not configured; the compose setup doesn't use it.
