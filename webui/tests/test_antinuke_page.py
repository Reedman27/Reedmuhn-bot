# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Anti-Nuke page saves every punishment, and only the owner can turn
protection off or change exemptions."""
from __future__ import annotations

import conftest  # noqa: F401
from test_oauth_multiguild import GUILD_A, csrf, discord, login  # noqa: F401


def _save(client, **fields):
    data = {"punishment": "BAN", "threshold": "3", "window_seconds": "10", "member_action_threshold": "10",
            "watch_channel_delete": "on", "_csrf_token": csrf(client), **fields}
    return client.post(f"/guild/{GUILD_A}/antinuke/save", data=data)


def _reset(app_module):
    for table in ("antinuke_config", "antinuke_mod_roles", "antinuke_whitelist"):
        app_module.db.conn.execute(f"DELETE FROM {table}")
    app_module.db.conn.commit()


def test_timeout_and_strip_roles_are_saved_not_reset_to_ban(discord, app_module):
    _reset(app_module)
    owner = login(app_module, "admin")
    for punishment in ("TIMEOUT", "STRIP_ROLES", "KICK"):
        resp = _save(owner, punishment=punishment, enabled="on")
        assert "saved=1" in resp.headers["location"]
        assert app_module.db.get_antinuke_config(GUILD_A)["default_punishment"] == punishment
    bad = _save(owner, punishment="NUKE")
    assert bad.headers["location"].endswith("error=punishment")
    assert app_module.db.get_antinuke_config(GUILD_A)["default_punishment"] == "KICK"


def test_a_manager_cannot_turn_it_off_or_exempt_themselves(discord, app_module):
    _reset(app_module)
    app_module.db.set_antinuke_enabled(GUILD_A, True)
    manager = login(app_module, "modA")
    resp = _save(manager, threshold="5", whitelist_add="9002")  # no "enabled": tries to switch it off
    location = resp.headers["location"]
    assert "note=owner_disable" in location and "note=owner_exempt" in location and "note=owner_loosen" in location
    cfg = app_module.db.get_antinuke_config(GUILD_A)
    assert cfg["enabled"] is True and cfg["threshold"] == 3  # raising it would weaken it
    assert app_module.db.list_antinuke_whitelist(GUILD_A) == []
    page = manager.get(f"/guild/{GUILD_A}/antinuke?saved=1&note=owner_disable")
    assert "only the server owner can turn it off" in page.text


def test_a_manager_can_make_it_stricter(discord, app_module):
    _reset(app_module)
    app_module.db.set_antinuke_enabled(GUILD_A, True)
    _save(login(app_module, "modA"), enabled="on", threshold="2")
    assert app_module.db.get_antinuke_config(GUILD_A)["threshold"] == 2


def test_the_owner_can_turn_it_off_and_manage_exemptions(discord, app_module):
    _reset(app_module)
    app_module.db.set_antinuke_enabled(GUILD_A, True)
    owner = login(app_module, "admin")
    _save(owner, whitelist_add="9002", watch_ban="on")
    cfg = app_module.db.get_antinuke_config(GUILD_A)
    assert cfg["enabled"] is False and cfg["watched_actions"] == ["channel_delete", "ban"]
    assert app_module.db.list_antinuke_whitelist(GUILD_A) == [9002]
