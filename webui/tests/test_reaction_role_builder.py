# SPDX-License-Identifier: AGPL-3.0-or-later
"""The visual reaction-role builder: rows of emoji + role picker instead of
emoji=role_id text, with clear per-row errors and the draft kept on error."""
from __future__ import annotations

import json
import re

from conftest import TEST_GUILD_ID as G

GAMER, ARTIST, CHANNEL = 770001, 770002, 770101


def _setup(app_module):
    db = app_module.db
    db.upsert_bot_role(G, GAMER, "Gamer", 3, 0x400, False)
    db.upsert_bot_role(G, ARTIST, "Artist", 2, 0x400, False)
    db.conn.execute("INSERT OR IGNORE INTO bot_channels (guild_id, channel_id, name, type, position) VALUES (?,?,?,?,?)",
                    (G, CHANNEL, "roles", "text", 0))
    db.conn.commit()


def _csrf(client):
    return re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', client.get("/dashboard-settings").text).group(1)


def _post(client, **rows):
    data = {"channel_id": str(CHANNEL), "title": "Pick your roles", "description": "Hi", "_csrf_token": _csrf(client)}
    data.update(rows)
    return client.post(f"/guild/{G}/reactionroles/menu", data=data)


def test_builder_page_has_pickers_not_a_pairs_textarea(authed_client, app_module):
    _setup(app_module)
    page = authed_client.get(f"/guild/{G}/reactionroles").text
    assert 'name="pairs"' not in page and 'name="emoji_1"' in page and 'name="role_10"' in page
    assert "@Gamer" in page and "Preview" in page


def test_valid_menu_queues_a_job_with_structured_items(authed_client, app_module):
    _setup(app_module)
    resp = _post(authed_client, emoji_1="🎮", role_1=str(GAMER), emoji_2="🎨", role_2=str(ARTIST))
    job_id = int(resp.headers["location"].rsplit("job=", 1)[1])
    job = app_module.db.get_dashboard_job(G, job_id)
    assert job["kind"] == "reaction_role_menu" and "2 roles" in job["summary"]
    data = json.loads(app_module.db.conn.execute(
        "SELECT data FROM scheduled_events WHERE event_name='create_reaction_role_menu' ORDER BY id DESC").fetchone()[0])
    assert data["items"] == [{"emoji": "🎮", "role_id": GAMER}, {"emoji": "🎨", "role_id": ARTIST}]
    assert data["job_id"] == job_id and "pairs" not in data


def test_errors_name_the_row_and_keep_the_draft(authed_client, app_module):
    _setup(app_module)
    cases = {
        "is used twice": dict(emoji_1="🎮", role_1=str(GAMER), emoji_2="🎮", role_2=str(ARTIST)),
        "needs both an emoji and a role": dict(emoji_1="🎮"),
        "is already in the menu": dict(emoji_1="🎮", role_1=str(GAMER), emoji_2="🎨", role_2=str(GAMER)),
        "doesn&#39;t look like an emoji": dict(emoji_1="gamer", role_1=str(GAMER)),
        "Add at least one": {},
    }
    for message, rows in cases.items():
        resp = _post(authed_client, **rows)
        assert resp.headers["location"].endswith("#builder"), message
        page = authed_client.get(f"/guild/{G}/reactionroles").text
        assert message in page, message
    # The draft survives: the typed title comes back in the form.
    _post(authed_client, emoji_1="🎮")
    assert 'value="Pick your roles"' in authed_client.get(f"/guild/{G}/reactionroles").text


def test_custom_server_emoji_is_accepted(authed_client, app_module):
    _setup(app_module)
    resp = _post(authed_client, emoji_1="<:pog:123456789012345678>", role_1=str(GAMER))
    assert "job=" in resp.headers["location"]


def test_keycap_number_emojis_are_accepted(authed_client, app_module):
    """1️⃣ starts with a plain digit, which a naive "no letters or digits"
    emoji check would reject; number menus are common."""
    _setup(app_module)
    resp = _post(authed_client, emoji_1="1️⃣", role_1=str(GAMER), emoji_2="#️⃣", role_2=str(ARTIST))
    assert "job=" in resp.headers["location"]
    from routes.community import _looks_like_emoji
    assert not _looks_like_emoji("1") and not _looks_like_emoji("12⃣")


def test_error_redirect_works_even_if_the_draft_is_lost(authed_client, app_module):
    """The draft lives in the ~4 KB session cookie. The redirect carries
    ?error=menu too, so the page always says something went wrong."""
    _setup(app_module)
    resp = _post(authed_client, emoji_1="🎮", description="ж" * 4000)
    assert "error=menu" in resp.headers["location"]
    draft_cookie = resp.cookies.get("reedmuhn_session")
    assert draft_cookie and len(draft_cookie) < 3800
