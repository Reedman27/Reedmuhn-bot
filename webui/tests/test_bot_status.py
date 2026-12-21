# SPDX-License-Identifier: AGPL-3.0-or-later
"""The dashboard warns when the bot's heartbeat goes stale."""
from __future__ import annotations

import time

from conftest import TEST_GUILD_ID as G


def test_offline_banner_follows_the_heartbeat(authed_client, app_module):
    db = app_module.db
    db.touch_bot_heartbeat(int(time.time()) - 600)
    assert "The bot looks offline" in authed_client.get(f"/guild/{G}/moderation").text
    db.touch_bot_heartbeat()
    assert "The bot looks offline" not in authed_client.get(f"/guild/{G}/moderation").text
    db.conn.execute("DELETE FROM bot_heartbeat")
    db.conn.commit()
    assert app_module.bot_status()["state"] == "unknown"


def test_a_plain_save_now_confirms_itself(authed_client):
    page = authed_client.get(f"/guild/{G}/commands?flash=saved")
    assert "Changes saved." in page.text
    page = authed_client.get(f"/guild/{G}/moderation?flash=invalid")
    assert "That wasn't saved" in page.text
