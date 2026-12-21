# SPDX-License-Identifier: AGPL-3.0-or-later
"""The dashboard refuses roles with moderation/admin permissions for the
autorole, the verification role and reaction roles, and marks them in pickers."""
from __future__ import annotations

from conftest import TEST_GUILD_ID as G

SAFE, STAFF = 880001, 880002


def _csrf(client):
    import re

    return re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', client.get("/dashboard-settings").text).group(1)


def _roles(app_module):
    app_module.db.upsert_bot_role(G, SAFE, "Gamer", 3, 0x400, False)
    app_module.db.upsert_bot_role(G, STAFF, "Staff", 4, 1 << 2, False)  # Ban Members


def test_autorole_refuses_a_ban_members_role(authed_client, app_module):
    _roles(app_module)
    token = _csrf(authed_client)
    bad = authed_client.post(f"/guild/{G}/autorole", data={"role_id": str(STAFF), "_csrf_token": token})
    assert bad.headers["location"].endswith("error=roleperm")
    assert app_module.db.get_guild_config(G)["autorole_id"] != STAFF
    good = authed_client.post(f"/guild/{G}/autorole", data={"role_id": str(SAFE), "_csrf_token": token})
    assert good.headers["location"].endswith("saved=autorole")
    assert app_module.db.get_guild_config(G)["autorole_id"] == SAFE
    page = authed_client.get(f"/guild/{G}/welcome")
    assert "@Staff (too powerful to hand out)" in page.text
    authed_client.post(f"/guild/{G}/autorole", data={"role_id": "", "_csrf_token": token})


def test_reaction_role_menu_refuses_a_dangerous_role(authed_client, app_module):
    _roles(app_module)
    channel = next(iter(app_module.db.list_bot_channels(G, "text")), None)
    if channel is None:
        app_module.db.conn.execute(
            "INSERT OR IGNORE INTO bot_channels (guild_id, channel_id, name, type, position) VALUES (?,?,?,?,?)",
            (G, 990001, "general", "text", 0))
        app_module.db.conn.commit()
        channel = app_module.db.list_bot_channels(G, "text")[0]
    token = _csrf(authed_client)
    resp = authed_client.post(f"/guild/{G}/reactionroles/menu", data={
        "channel_id": str(channel[0]), "emoji_1": "🎮", "role_1": str(STAFF), "_csrf_token": token})
    assert resp.headers["location"].endswith("#builder")
    page = authed_client.get(f"/guild/{G}/reactionroles")
    assert "too powerful to hand out automatically" in page.text and "Nothing was posted" in page.text
