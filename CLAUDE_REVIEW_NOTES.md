# Review notes: four-dashboard edition

This working copy starts from the exact source revision recorded in
`SOURCE_REVISION.txt`. Please review the changes before pushing.

## Required behavior

- `Original Reedmuhn` is the default and keeps the production sidebar layout.
- `Wii` and `PS3` are separate choices in the top-bar selector (Adminator was removed at the owner's request). The selected layout persists in browser local storage only.
- All three presentations use the same server-rendered page block, FastAPI routes,
  OAuth/session security, CSRF/origin checks, and server-side Full/Staff filters.
- The Wii and PS3 navigation menus are built from the existing filtered sidebar
  links; do not introduce new backend routes or bypass authorization.
- All automatic log-channel names begin with `🔒┊`, including `report-logs`.
  The bot/WebUI channel-name dictionaries must stay identical.
- Old auto-created bare names are reused and renamed where possible. If Discord
  denies a rename, keep using the existing channel rather than creating a second
  channel. Custom manually-selected destinations are not renamed.
- `/logging setup` and WebUI automatic setup must use the same create/reuse logic.

## Review and test

1. Run `git diff --check`.
2. Run `python -m pytest -q tests`.
3. Run `python -m pytest -q webui/tests`.
4. Run `python -m compileall -q cogs webui`.
5. Run `node --check webui/static/dashboard-layout-init.js` and
   `node --check webui/static/dashboard-layouts.js`.
6. Build both Docker images with the existing Dockerfiles and verify the new
   CSS/JS assets are present in the WebUI image.
7. Test all three styles at desktop and mobile widths, including a Full user and
   a Staff user. Confirm a staff user cannot gain access to restricted pages by
   switching layouts.
8. In a test Discord guild, test automatic logging setup with (a) no existing
   channels, (b) existing prefixed channels, (c) legacy bare-name channels, and
   (d) rename permission denied. Confirm no duplicate channels are created in
   cases (b)-(d).

Do not change the database schema, `.env` secrets, Discord OAuth settings,
existing bot feature routes, or Docker volume layout as part of this dashboard
retrofit. Do not push unless the owner reviews the diff and asks for it.
