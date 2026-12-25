# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard fixes from the line-by-line audit."""
from __future__ import annotations

from pathlib import Path

import conftest  # noqa: F401
from test_oauth_multiguild import GUILD_A, GUILD_B, csrf, discord, login  # noqa: F401


def test_host_header_cannot_change_which_server_is_checked(discord, app_module):
    """modA has access to server A only. The permission check has to look at
    the path that was routed, not one rebuilt from the Host header."""
    client = login(app_module, "modA")
    assert client.get(f"/guild/{GUILD_A}/rules").status_code == 200
    resp = client.get(f"/guild/{GUILD_B}/rules", headers={"host": f"testserver/guild/{GUILD_A}/rules?"})
    assert resp.status_code != 200
    source = open(app_module.__file__, encoding="utf-8").read()
    assert "request.url.path" not in source


MOD_ID, ADMIN_ID = 9002, 9001
TARGET = 777000777000777000


def _post(app_module, who, path, **data):
    client = login(app_module, who)
    return client.post(f"/guild/{GUILD_A}/{path}", data={**data, "_csrf_token": csrf(client)})


def _warns(app_module, user_id):
    return app_module.db.conn.execute(
        "SELECT COUNT(*) FROM warns WHERE guild_id=? AND user_id=?", (GUILD_A, user_id)).fetchone()[0]


def test_moderators_cannot_clear_their_own_warnings(discord, app_module):
    app_module.db.add_warn(GUILD_A, MOD_ID, 1, "spam", 1)
    warn_id = app_module.db.conn.execute(
        "SELECT id FROM warns WHERE guild_id=? AND user_id=?", (GUILD_A, MOD_ID)).fetchone()[0]
    for path, data in (("clear-warns", {"user_id": MOD_ID}), ("remove-warn", {"warn_id": warn_id, "user_id": MOD_ID})):
        resp = _post(app_module, "modA", f"moderation/{path}", **data)
        assert "error=ownrecord" in resp.headers["location"]
        assert _warns(app_module, MOD_ID) == 1
    app_module.db.add_warn(GUILD_A, TARGET, 1, "spam", 1)
    _post(app_module, "modA", "moderation/clear-warns", user_id=TARGET)
    assert _warns(app_module, TARGET) == 0
    _post(app_module, "admin", "moderation/clear-warns", user_id=MOD_ID)
    assert _warns(app_module, MOD_ID) == 0


def test_only_people_who_grant_access_can_turn_the_channel_feed_on(discord, app_module):
    db = app_module.db
    db.upsert_bot_member(GUILD_A, 9005, "random", "Random Person", "online")
    db.set_dashboard_access(GUILD_A, 9005, "full", ADMIN_ID)
    db.set_feed_enabled(GUILD_A, False)
    assert "error=grant" in _post(app_module, "random", "feed/toggle", enabled="on").headers["location"]
    assert not db.is_feed_enabled(GUILD_A)
    _post(app_module, "admin", "feed/toggle", enabled="on")
    assert db.is_feed_enabled(GUILD_A)
    _post(app_module, "random", "feed/toggle")  # switching it off is always allowed
    assert not db.is_feed_enabled(GUILD_A)
    db.conn.execute("DELETE FROM dashboard_access")
    db.conn.commit()


def test_talk_messages_carry_who_asked_for_them(discord, app_module):
    db = app_module.db
    db.conn.execute("DELETE FROM outbound_messages")
    db.upsert_bot_channel(GUILD_A, 31337, "general", "text", 0)
    _post(app_module, "modA", "talk", channel_id="31337", content="hi")
    assert db.conn.execute("SELECT requested_by FROM outbound_messages").fetchall() == [(MOD_ID,)]


def test_a_server_cannot_fill_the_database(discord, app_module, monkeypatch):
    db = app_module.db
    monkeypatch.setitem(db.GUILD_LIMITS, "custom_commands", 2)
    for trigger in ("!a", "!b"):
        _post(app_module, "modA", "custom-commands/add", trigger=trigger, response="x")
    assert "error=limit" in _post(app_module, "modA", "custom-commands/add", trigger="!c", response="x").headers["location"]
    _post(app_module, "modA", "custom-commands/add", trigger="!a", response="changed")  # editing still works
    assert db.lookup_custom_command(GUILD_A, "!a") == "changed"
    assert db.lookup_custom_command(GUILD_A, "!c") is None
    page = login(app_module, "modA").get(f"/guild/{GUILD_A}/commands?error=limit").text
    assert 'class="error flash"' in page


def test_numbers_too_big_for_the_database_are_bad_input_not_a_crash(discord, app_module):
    resp = _post(app_module, "modA", "moderation/clear-warns", user_id="9" * 30)
    assert resp.status_code == 400


def test_bot_manager_roles_are_never_offered_for_automatic_roles(discord, app_module):
    db = app_module.db
    db.upsert_bot_role(GUILD_A, 555, "Helpers", 1, 0, False)
    assert 555 not in app_module.auto_grant_role_problems(GUILD_A)
    db.add_bot_manager_role(GUILD_A, 555)
    assert "gives power over Reedmuhn" in app_module.auto_grant_role_problems(GUILD_A)[555]
    db.remove_bot_manager_role(GUILD_A, 555)


def test_a_cut_off_session_key_is_replaced(tmp_path, app_module, monkeypatch):
    monkeypatch.setattr(app_module, "DB_PATH", str(tmp_path / "bot.db"))
    path = tmp_path / "webui_secret_key"
    path.write_text("")
    path.chmod(0o644)
    key = app_module.load_or_create_secret_key()
    assert len(key) == 64 and path.read_text() == key and path.stat().st_mode & 0o777 == 0o600
    assert app_module.load_or_create_secret_key() == key


def test_containers_run_without_extra_privileges():
    root = Path(__file__).resolve().parents[2]
    compose = (root / "docker-compose.yml").read_text()
    assert compose.count("- no-new-privileges:true") == compose.count("container_name:") == 4
    assert compose.count("cap_drop: [ALL]") == 2
    for dockerfile in ("Dockerfile", "webui/Dockerfile"):
        text = (root / dockerfile).read_text()
        assert "chown -R appuser:appuser /app\n" not in text and "&& chown appuser:appuser /app/data" in text
