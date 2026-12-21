# SPDX-License-Identifier: AGPL-3.0-or-later
"""Phase E polish: readable help text in every theme, confirmations on
hard-to-undo actions, and labels instead of raw IDs."""
from __future__ import annotations

import pathlib
import re

from conftest import TEST_GUILD_ID as G

STATIC = pathlib.Path(__file__).resolve().parent.parent / "static"
TEMPLATES = STATIC.parent / "templates"


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_help_text_meets_wcag_aa_in_every_theme():
    css = (STATIC / "style.css").read_text()
    checked = 0
    for m in re.finditer(r'\[data-theme="([\w-]+)"\][^{]*\{([^}]*)\}', css):
        colours = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{3,6})", m.group(2)))
        if not {"muted", "bg", "card"} <= colours.keys():
            continue
        checked += 1
        for surface in ("bg", "card"):
            ratio = _contrast(colours["muted"], colours[surface])
            assert ratio >= 4.5, f"{m.group(1)}: muted text on {surface} is {ratio:.2f}:1"
    assert checked >= 40


def test_hard_to_undo_actions_ask_first():
    expected = {
        "access.html": "/access/remove",
        "moderation.html": "/moderation/clear-warns",
        "commands.html": "/custom-commands/delete",
        "extras.html": "/extras/giveaway/end",
        "tickets.html": "/tickets/close",
    }
    for name, action in expected.items():
        text = (TEMPLATES / name).read_text()
        forms = re.findall(r"<form\b[^>]*%s\"[^>]*>" % re.escape(action), text)
        assert forms and all("data-confirm=" in f for f in forms), name
    presets = re.findall(r"<form\b[^>]*muted-role-preset\"[^>]*>", (TEMPLATES / "moderation.html").read_text())
    assert len(presets) == 3 and all("data-confirm=" in f for f in presets)


def test_suggestions_show_names_and_plain_statuses(authed_client, app_module):
    db = app_module.db
    db.conn.execute("INSERT OR IGNORE INTO bot_members (guild_id, user_id, name, display_name) VALUES (?,?,?,?)",
                    (G, 990011, "sam", "Sam"))
    db.conn.execute(
        "INSERT INTO suggestions (guild_id, message_id, author_id, content, status, created_at, updated_at) "
        "VALUES (?,?,?,?,?,strftime('%s','now'),strftime('%s','now'))",
        (G, 1, 990011, "More emoji", "pending"))
    db.conn.commit()
    page = authed_client.get(f"/guild/{G}/suggestions").text
    assert "Waiting for review" in page and "by 990011" not in page and "Sam" in page


def test_staff_do_not_see_settings_forms_they_cannot_submit(authed_client, app_module, monkeypatch):
    full = authed_client.get(f"/guild/{G}/tickets").text
    assert "/tickets/config" in full
    original = app_module.require_auth

    async def as_staff(request):
        result = await original(request)
        request.state.guild_level = "staff"
        return result

    monkeypatch.setattr(app_module, "require_auth", as_staff)
    import routes.utility as utility_routes
    monkeypatch.setattr(utility_routes, "require_auth", as_staff, raising=False)
    page = authed_client.get(f"/guild/{G}/tickets").text
    assert "/tickets/config" not in page and "/tickets/panel" not in page
    assert "<h2>Tickets</h2>" in page  # the ticket list itself is still there
