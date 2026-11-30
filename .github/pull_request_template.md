## What does this change?

<!-- A short description, and the issue it fixes if there is one (e.g. "Fixes #12"). -->

## How was it tested?

- [ ] `python -m pytest tests` passes
- [ ] `python -m pytest webui/tests` passes
- [ ] Tested manually against a Discord test server (describe below), or not applicable

## Checklist

- [ ] No secrets, `.env`, `data/` or database files are included
- [ ] Database changes are additive (existing databases upgrade in place)
- [ ] Docs updated where needed (`CONFIGURATION.md`, `docs/CHANGELOG.md`, ...)
- [ ] If slash commands changed: ran `python scripts/gen_help_commands.py`
