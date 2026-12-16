# Contributing to Reedmuhn

Thanks for your interest! Bug reports, ideas, documentation fixes and code are
all welcome. Reedmuhn is maintained by Reedman27 in spare time, so replies may
take a while.

## Reporting bugs and asking for features

Use [GitHub Issues](https://github.com/Reedman27/Reedmuhn-bot/issues/new/choose)
and pick the matching template. Helpful bug reports say:

- which commit or image you run (this is the password-login build; the Discord-login
  build is on `main`),
- what you did, what you expected, and what happened,
- relevant log lines (`docker logs mybot` / `podman logs mybot`).

**Never paste** your bot token, dashboard password, `.env` file,
`webui_secret_key`, Lavalink password or refresh token, or your database.
Redact IDs and names you don't want public.

Security vulnerabilities go through [SECURITY.md](.github/SECURITY.md), not a
public issue.

## Setting up a development copy

You need Python 3.12 (the version the images use; newer versions work for the
tests) and git.

```bash
git clone -b password-login https://github.com/Reedman27/Reedmuhn-bot.git
cd Reedmuhn-bot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r webui/requirements.txt -r tests/requirements.txt
```

Run the two test suites **separately** (they share some file names):

```bash
.venv/bin/python -m pytest tests          # bot
.venv/bin/python -m pytest webui/tests    # dashboard
```

The tests need no Discord account, Redis or Lavalink. CI runs the same suites
plus a compile check and `node --check` on the dashboard JavaScript, and only
publishes images when all of it passes.

To run the real thing locally, use the compose setup from
[INSTALL.md](INSTALL.md) with a separate test bot application and a test
Discord server.

## Where things live

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[cogs/README.md](cogs/README.md). In short:

- **A new bot feature** goes in its own file under `cogs/<area>/` with an
  `async def setup(bot)`. It's picked up automatically. Add a `Feature(...)`
  line in `bot.py` so the boot report can describe it.
- **Database access** goes through `core/db/` (one mixin per area). Schema
  changes must be **additive** (new tables/columns with defaults) so existing
  databases upgrade in place.
- **Dashboard pages** are routes in `webui/routes/` plus a template in
  `webui/templates/`. Every guild route must start with
  `if (r := await require_auth(request)): return r`. A test enforces this.
  The dashboard has no Discord connection: queue work for the bot in SQLite.
- **Slash commands**: Discord allows 100 top-level commands; group related
  commands in an `app_commands.Group`. After changing commands, run
  `python scripts/gen_help_commands.py` to refresh the dashboard's command
  reference (a test checks it's in sync).

## Pull requests

- Keep each PR focused on one change and describe what and why.
- Add or update tests for behaviour changes; both suites must pass.
- Don't commit secrets, `.env`, `data/`, databases or virtualenvs.
- Update the relevant docs (`CONFIGURATION.md` for new settings,
  `docs/CHANGELOG.md` for user-visible changes).
- AI-assisted contributions are welcome. You are responsible for reviewing and
  testing what you submit, the same as any other code.

By contributing you agree that your contribution is licensed under the
project's [GNU GPL v2 or later](LICENSE). New Python files should start with
`# SPDX-License-Identifier: GPL-2.0-or-later`.
