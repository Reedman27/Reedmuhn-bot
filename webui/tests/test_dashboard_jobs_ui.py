# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard requests that go through the scheduler get a dashboard_jobs row,
and the page shows its real outcome instead of "queued, should work soon"."""
from __future__ import annotations

import re

from conftest import TEST_GUILD_ID as G

CHANNEL = 990101


def _csrf(client):
    return re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', client.get("/dashboard-settings").text).group(1)


def test_youtube_add_creates_a_job_and_the_page_shows_its_outcome(authed_client, app_module):
    db = app_module.db
    db.conn.execute("INSERT OR IGNORE INTO bot_channels (guild_id, channel_id, name, type, position) VALUES (?,?,?,?,?)",
                    (G, CHANNEL, "videos", "text", 0))
    db.conn.commit()
    resp = authed_client.post(f"/guild/{G}/youtube/add", data={
        "channel": "@somecreator", "announce_channel_id": str(CHANNEL), "_csrf_token": _csrf(authed_client)})
    job_id = int(resp.headers["location"].rsplit("job=", 1)[1])
    job = db.get_dashboard_job(G, job_id)
    assert job["status"] == "queued" and job["kind"] == "youtube_watch"
    event = db.conn.execute("SELECT data FROM scheduled_events WHERE event_name='add_youtube_watch' ORDER BY id DESC").fetchone()
    assert f'"job_id": {job_id}' in event[0]

    page = authed_client.get(resp.headers["location"])
    assert "Waiting for the bot" in page.text and "Sent to the bot" in page.text

    db.set_dashboard_job_status(job_id, "failed", "Couldn't find a YouTube channel for '@somecreator'.")
    page = authed_client.get(f"/guild/{G}/youtube")
    assert "Failed" in page.text and "Couldn&#39;t find a YouTube channel" in page.text


def test_unread_request_tables_now_show_their_last_result(authed_client, app_module):
    db = app_module.db
    db.conn.execute("INSERT INTO dashboard_verify_post_requests (guild_id, status, created_at, error) VALUES (?,?,?,?)",
                    (G, "failed", 1_700_000_000, "Missing Access"))
    db.conn.commit()
    page = authed_client.get(f"/guild/{G}/verification")
    assert "Last request" in page.text and "Missing Access" in page.text
