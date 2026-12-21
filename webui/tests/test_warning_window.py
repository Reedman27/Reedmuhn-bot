# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard route for the AutoMod warning window (0 = never expire)."""
from __future__ import annotations

import re

from conftest import TEST_GUILD_ID

TOKEN_RE = re.compile(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"')
BASE = f"/guild/{TEST_GUILD_ID}/automod"


def _save(client, value):
    token = TOKEN_RE.search(client.get(BASE).text).group(1)
    return client.post(BASE + "/escalation", data={"_csrf_token": token, "window_seconds": value})


def test_zero_means_never_expire_and_is_accepted(authed_client, app_module):
    app_module.db.set_automod_violation_window(TEST_GUILD_ID, 3600)
    resp = _save(authed_client, 0)
    assert resp.status_code == 303 and "error" not in resp.headers["location"]
    assert app_module.db.get_automod_config(TEST_GUILD_ID)["violation_window_seconds"] == 0


def test_positive_window_still_saves(authed_client, app_module):
    resp = _save(authed_client, 7200)
    assert resp.status_code == 303 and "error" not in resp.headers["location"]
    assert app_module.db.get_automod_config(TEST_GUILD_ID)["violation_window_seconds"] == 7200


def test_out_of_range_values_are_rejected(authed_client, app_module):
    app_module.db.set_automod_violation_window(TEST_GUILD_ID, 0)
    for bad in (-1, 604801):
        resp = _save(authed_client, bad)
        assert resp.status_code == 303 and "error=invalid" in resp.headers["location"]
    assert app_module.db.get_automod_config(TEST_GUILD_ID)["violation_window_seconds"] == 0


def test_page_explains_zero_and_shows_it_as_the_default(authed_client, app_module):
    app_module.db.set_automod_violation_window(TEST_GUILD_ID, 0)
    page = authed_client.get(BASE).text
    assert "0 = never expire" in page
    assert 'name="window_seconds" min="0"' in page


def test_dashboard_warnings_escalate_with_the_default_never_expire_window(authed_client, app_module):
    """Regression: with window 0 the dashboard counted only warnings created
    'since now', so the third warning never reached a 3-warning tier."""
    db, user = app_module.db, 424242
    db.conn.execute("DELETE FROM warns WHERE user_id=?", (user,))
    db.conn.execute("DELETE FROM dashboard_mod_actions WHERE user_id=?", (user,))
    db.conn.commit()
    db.set_automod_violation_window(TEST_GUILD_ID, 0)
    db.set_automod_escalation_tier(TEST_GUILD_ID, 3, "kick", None)
    db.upsert_bot_member(TEST_GUILD_ID, user, "warned", "Warned", "online")
    token = TOKEN_RE.search(authed_client.get(BASE).text).group(1)
    for n in range(3):
        authed_client.post(f"/guild/{TEST_GUILD_ID}/moderation/add-warn",
                           data={"user_id": str(user), "reason": f"w{n}", "_csrf_token": token})
    rows = db.conn.execute(
        "SELECT action, source FROM dashboard_mod_actions WHERE user_id=?", (user,)).fetchall()
    assert rows == [("kick", "escalation")]
    for tier in db.list_automod_escalation_tiers(TEST_GUILD_ID):
        db.remove_automod_escalation_tier(TEST_GUILD_ID, tier["id"])


def test_automod_errors_are_shown(authed_client):
    page = authed_client.get(BASE + "?error=invalid")
    assert "a number was outside the allowed range" in page.text
