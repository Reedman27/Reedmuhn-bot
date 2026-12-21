# SPDX-License-Identifier: AGPL-3.0-or-later
"""Queued dashboard moderation records who asked (requested_by).

The bot uses that ID to re-check the person's Discord permissions and role
position before acting (core/requester.py; tested in tests/test_dashboard_requester.py).
"""
from __future__ import annotations

import conftest  # noqa: F401
from test_oauth_multiguild import GUILD_A, csrf, discord, login  # noqa: F401

MOD_ID = 9002  # "modA": has Manage Server in guild A
TARGET_ID = 777000777


def _wipe(app_module):
    for table in ("dashboard_mod_actions", "dashboard_purge_requests", "warns"):
        app_module.db.conn.execute(f"DELETE FROM {table}")
    app_module.db.conn.commit()


def test_mod_action_and_warning_record_the_signed_in_user(discord, app_module):
    _wipe(app_module)
    app_module.db.upsert_bot_member(GUILD_A, TARGET_ID, "target", "Target", "online")
    client = login(app_module, "modA")
    token = csrf(client)
    resp = client.post(f"/guild/{GUILD_A}/moderation/action",
                       data={"action": "kick", "user_id": str(TARGET_ID), "reason": "spam", "_csrf_token": token})
    assert resp.headers["location"].endswith("action=queued")
    row = app_module.db.conn.execute(
        "SELECT requested_by, source FROM dashboard_mod_actions WHERE user_id=?", (TARGET_ID,)).fetchone()
    assert row == (MOD_ID, "dashboard")

    client.post(f"/guild/{GUILD_A}/moderation/add-warn",
                data={"user_id": str(TARGET_ID), "reason": "rude", "_csrf_token": token})
    moderator = app_module.db.conn.execute(
        "SELECT moderator_id FROM warns WHERE user_id=?", (TARGET_ID,)).fetchone()[0]
    assert moderator == MOD_ID

    # The history table names the requester.
    page = client.get(f"/guild/{GUILD_A}/moderation?tab=actions")
    assert "Requested by" in page.text
    _wipe(app_module)


def test_password_login_is_recorded_as_the_local_operator(authed_client, app_module):
    _wipe(app_module)
    app_module.db.upsert_bot_member(conftest.TEST_GUILD_ID, TARGET_ID, "target", "Target", "online")
    page = authed_client.get("/dashboard-settings")
    token = conftest_csrf(page.text)
    authed_client.post(f"/guild/{conftest.TEST_GUILD_ID}/moderation/action",
                       data={"action": "kick", "user_id": str(TARGET_ID), "_csrf_token": token})
    row = app_module.db.conn.execute(
        "SELECT requested_by FROM dashboard_mod_actions WHERE user_id=?", (TARGET_ID,)).fetchone()
    assert row == (0,)
    _wipe(app_module)


def conftest_csrf(text):
    import re

    return re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', text).group(1)


def test_moderation_queue_dismiss_shows_a_confirmation(authed_client):
    page = authed_client.get(f"/guild/{conftest.TEST_GUILD_ID}/moderationqueue?dismissqueued=5")
    assert "Dismissed. The bot will close it" in page.text
