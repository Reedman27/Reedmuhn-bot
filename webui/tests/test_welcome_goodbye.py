# SPDX-License-Identifier: AGPL-3.0-or-later
"""Welcome page: off switch keeps the text, goodbye message, preview hooks."""
from __future__ import annotations

import re

from conftest import TEST_GUILD_ID as G

CHANNEL = 780101


def _setup(app_module):
    app_module.db.conn.execute("INSERT OR IGNORE INTO bot_channels (guild_id, channel_id, name, type, position) VALUES (?,?,?,?,?)",
                               (G, CHANNEL, "welcome", "text", 0))
    app_module.db.conn.commit()


def _csrf(client):
    return re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', client.get("/dashboard-settings").text).group(1)


def test_turning_welcome_off_keeps_the_message(authed_client, app_module):
    _setup(app_module)
    tok = _csrf(authed_client)
    authed_client.post(f"/guild/{G}/welcome", data={"channel_id": CHANNEL, "message": "Hi {mention}", "_csrf_token": tok})
    page = authed_client.get(f"/guild/{G}/welcome").text
    assert "Turn off welcomes" in page and 'id="welcome-preview"' in page
    authed_client.post(f"/guild/{G}/welcome/off", data={"_csrf_token": tok})
    cfg = app_module.db.get_guild_config(G)
    assert cfg["welcome_channel_id"] is None and cfg["welcome_message"] == "Hi {mention}"
    assert "Your message is kept" in authed_client.get(f"/guild/{G}/welcome").text


def test_goodbye_save_validate_and_turn_off(authed_client, app_module):
    _setup(app_module)
    tok = _csrf(authed_client)
    bad = authed_client.post(f"/guild/{G}/goodbye", data={"channel_id": 1, "message": "Bye", "_csrf_token": tok})
    assert "error=goodbye_channel" in bad.headers["location"]
    authed_client.post(f"/guild/{G}/goodbye", data={"channel_id": CHANNEL, "message": "Bye {user(proper)}", "_csrf_token": tok})
    cfg = app_module.db.get_guild_config(G)
    assert cfg["goodbye_channel_id"] == CHANNEL and cfg["goodbye_message"] == "Bye {user(proper)}"
    authed_client.post(f"/guild/{G}/goodbye/off", data={"_csrf_token": tok})
    cfg = app_module.db.get_guild_config(G)
    assert cfg["goodbye_channel_id"] is None and cfg["goodbye_message"] == "Bye {user(proper)}"


def test_birthday_self_register_switch(authed_client, app_module):
    import re
    from conftest import TEST_GUILD_ID
    page = authed_client.get(f"/guild/{TEST_GUILD_ID}/birthdays")
    assert page.status_code == 200 and "Let members add their own birthday" in page.text
    token = re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', page.text).group(1)
    resp = authed_client.post(f"/guild/{TEST_GUILD_ID}/birthdays/self-register", data={"_csrf_token": token})
    assert resp.status_code == 303
    assert app_module.db.get_guild_config(TEST_GUILD_ID)["birthday_self_register"] is False
    authed_client.post(f"/guild/{TEST_GUILD_ID}/birthdays/self-register", data={"enabled": "on", "_csrf_token": token})
    assert app_module.db.get_guild_config(TEST_GUILD_ID)["birthday_self_register"] is True
