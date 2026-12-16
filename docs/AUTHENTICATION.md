# Logging in to the Reedmuhn dashboard

This build of the dashboard uses **one shared password**. There is no
"Sign in with Discord", no Discord OAuth application, no redirect URL and no
public domain to set up, so it works on a plain home network. Everything below
describes what the code in `webui/main.py` actually does.

(The Discord-login build, with per-user permissions and a hosted instance, is
the `main` branch. This branch is the simpler one.)

## In short

1. Put a long random `WEBUI_PASSWORD` in your `.env`.
2. Open the dashboard (port 8490), type the password, press **Log in**.
3. Pick a server the bot is in and change its settings. Changes are carried
   out by the Reedmuhn **bot**.

## Who can do what

Whoever knows the password is **one all-access admin**: they can open every
server the bot is in and change anything. There are no per-person accounts, no
Discord permission checks and no "Staff" view in this build. So:

* make the password long and random (`openssl rand -base64 24`),
* don't reuse it anywhere else, and don't share it casually,
* if it leaks, change it in `.env` and recreate the dashboard container - all
  existing sessions end.

A server appears only when the bot is actually in it, and every `/guild/<id>`
page re-checks that, so typing another number into the address bar doesn't get
anywhere.

## The password check

* The password comes from the `WEBUI_PASSWORD` environment variable. The
  dashboard **refuses to start** if it is empty, rather than serving an open or
  unusable dashboard.
* It is compared in constant time (`hmac.compare_digest`).
* **Lockout:** 5 wrong tries from one IP address lock that address out for 5
  minutes. The counter is in memory (a restart clears it) and per IP, so it
  slows guessing down but is not a substitute for keeping the dashboard off the
  open internet.

## Sessions

* Your browser gets one **signed session cookie** (`HttpOnly`, `SameSite=Lax`,
  and `Secure` when `WEBUI_HTTPS_ONLY=1`). It holds a random session ID and an
  anti-forgery token. **It never contains the password.**
* A session lasts **12 hours**, then you log in again. Logging in again
  replaces the old session.
* Every form is protected against cross-site request forgery (a per-session
  token plus an origin check). Behind a TLS-terminating reverse proxy, set
  `WEBUI_PUBLIC_URL` to your public https address so the origin check accepts it.

## Logging out

**Log out** (on the *Dashboard Settings* page) deletes the session from the
server and clears the cookie.

## What is stored

Stored in the instance's SQLite database (on your own machine):

| Data | Kept for | Notes |
|---|---|---|
| Session ID and expiry time | Until logout or 12 h expiry | Internal |
| Login log: time, IP address, success or failure | Newest 500 entries | Shown on *Dashboard Settings -> Dashboard Log* |
| Action log for each dashboard change: time, server, IP address, page path, result | Newest 1000 entries | Shown on the same page |
| The server settings you save | Until changed | |

The password itself is only in your `.env`; it is never written to the
database or the logs.

Separately, the **bot** keeps a cache of the channels, roles and member names
of servers it is in so the dashboard can show names instead of IDs, and logs
moderation and server activity according to each server's own settings.

## Putting it on the internet

Don't, if you can help it: keep it on your LAN or reach it over a VPN such as
Tailscale. If you must, put HTTPS in front of it - see "Remote access" in
[`DEPLOYMENT.md`](../DEPLOYMENT.md).
