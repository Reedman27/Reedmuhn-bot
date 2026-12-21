# SPDX-License-Identifier: AGPL-3.0-or-later
"""Quickstart is a live checklist, and Overview says when protection is off."""
from __future__ import annotations

from conftest import TEST_GUILD_ID as G


def test_checklist_reflects_real_settings(authed_client, app_module):
    db = app_module.db
    db.set_automod_enabled(G, False)
    db.set_antinuke_enabled(G, False)
    before = app_module.setup_checklist(G)
    assert not next(s for s in before["steps"] if s["key"] == "automod")["done"]
    assert "AutoMod" in before["protections_off"]
    page = authed_client.get(f"/guild/{G}/quickstart").text
    assert f"Get started: {before['done']} of {before['total']} done" in page
    overview = authed_client.get(f"/guild/{G}").text
    assert "Off right now" in overview and "AutoMod" in overview

    db.set_automod_enabled(G, True)
    after = app_module.setup_checklist(G)
    assert next(s for s in after["steps"] if s["key"] == "automod")["done"]
    assert after["done"] == before["done"] + 1
    db.set_automod_enabled(G, False)


def test_missing_bot_permissions_are_explained(app_module):
    db = app_module.db
    db.conn.execute("UPDATE bot_guilds SET bot_permissions=? WHERE guild_id=?", ((1 << 10) | (1 << 11), G))
    db.conn.commit()
    missing = dict(app_module.setup_checklist(G)["missing_permissions"])
    assert "Add Reactions" in missing and "reaction-role" in missing["Add Reactions"]
    assert "Send Messages" not in missing
    db.conn.execute("UPDATE bot_guilds SET bot_permissions=8 WHERE guild_id=?", (G,))
    db.conn.commit()
    assert app_module.setup_checklist(G)["missing_permissions"] == []
    assert app_module.setup_checklist(G)["steps"][0]["done"]
    # Not reported yet (0) is unknown, not "all good".
    db.conn.execute("UPDATE bot_guilds SET bot_permissions=0 WHERE guild_id=?", (G,))
    db.conn.commit()
    assert not app_module.setup_checklist(G)["steps"][0]["done"]
