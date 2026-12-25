# SPDX-License-Identifier: AGPL-3.0-or-later
"""Emergency page: single-channel lock/unlock routes."""
from __future__ import annotations

import json
import re

import pytest

from conftest import TEST_GUILD_ID

TOKEN_RE = re.compile(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"')
BASE = f"/guild/{TEST_GUILD_ID}/emergency"


@pytest.fixture(autouse=True)
def _clean(app_module):
    db = app_module.db
    db.conn.execute(
        "INSERT OR REPLACE INTO bot_channels (guild_id, channel_id, name, type, position) VALUES (?, 7001, 'general', 'text', 0)",
        (TEST_GUILD_ID,),
    )
    db.conn.commit()
    yield
    db.conn.execute("DELETE FROM dashboard_emergency_requests WHERE guild_id=?", (TEST_GUILD_ID,))
    db.conn.execute("DELETE FROM bot_channels WHERE guild_id=? AND channel_id=7001", (TEST_GUILD_ID,))
    db.conn.commit()
    db.clear_lockdown_state(TEST_GUILD_ID)


def _post(client, path, **data):
    token = TOKEN_RE.search(client.get(BASE).text).group(1)
    return client.post(BASE + path, data={"_csrf_token": token, **data})


def _queued(app_module):
    rows = app_module.db.conn.execute(
        "SELECT action, params FROM dashboard_emergency_requests WHERE guild_id=? ORDER BY id", (TEST_GUILD_ID,)
    ).fetchall()
    return [(a, json.loads(p)) for a, p in rows]


def test_page_lists_text_channels_and_locked_channels(authed_client, app_module):
    app_module.db.set_lockdown_state(TEST_GUILD_ID, {7001: None}, 0)
    html = authed_client.get(BASE).text
    assert "Single channels" in html
    assert '<option value="7001">#general</option>' in html
    assert "🔒 #general" in html
    assert "Unlock all" in html


def test_lock_and_unlock_channel_are_queued(authed_client, app_module):
    r = _post(authed_client, "/lock-channel", channel_id="7001")
    assert r.status_code == 303 and "queued=lock_channel" in r.headers["location"]
    r = _post(authed_client, "/unlock-channel", channel_id="7001")
    assert "queued=unlock_channel" in r.headers["location"]
    assert _queued(app_module) == [
        ("lock_channel", {"channel_id": 7001, "started_by": 0, "requested_by": 0}),
        ("unlock_channel", {"channel_id": 7001, "requested_by": 0}),
    ]


def test_unknown_channel_is_rejected(authed_client, app_module):
    for path in ("/lock-channel", "/unlock-channel"):
        r = _post(authed_client, path, channel_id="999")
        assert "error=channel" in r.headers["location"]
    assert _queued(app_module) == []


def test_deleted_but_tracked_channel_can_still_be_unlocked(authed_client, app_module):
    app_module.db.set_lockdown_state(TEST_GUILD_ID, {8888: True}, 0)
    r = _post(authed_client, "/unlock-channel", channel_id="8888")
    assert "queued=unlock_channel" in r.headers["location"]


def test_channel_routes_require_login(anon_client):
    for path in ("/lock-channel", "/unlock-channel"):
        resp = anon_client.post(BASE + path, data={"channel_id": "7001"})
        assert resp.status_code in (302, 303, 403)
