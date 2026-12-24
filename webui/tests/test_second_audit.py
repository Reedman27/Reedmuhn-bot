# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import time

import conftest  # noqa: F401
import pytest
from test_oauth_multiguild import GUILD_A, csrf, discord, login  # noqa: F401

MOD_ID, TARGET = 9002, 777000777000777000


@pytest.fixture()
def post(discord, app_module):  # noqa: F811
    client = login(app_module, "modA")
    token = csrf(client)
    return lambda path, **data: client.post(f"/guild/{GUILD_A}/{path}", data={**data, "_csrf_token": token})


def _actions(db):
    return db.conn.execute(
        "SELECT user_id, action, requested_by FROM dashboard_mod_actions WHERE guild_id=?", (GUILD_A,)).fetchall()


def test_unban_now_goes_through_the_permission_check(post, app_module):
    db = app_module.db
    db.conn.execute("DELETE FROM dashboard_mod_actions")
    db.conn.commit()
    run_at = int(time.time()) + 9999
    db.insert_scheduled_event("unban", GUILD_A, run_at, {"user_id": TARGET})
    event_id = db.list_scheduled_events(GUILD_A, "unban")[0][0]
    post("moderation/tempbans/unban", event_id=event_id)
    assert _actions(db) == [(TARGET, "unban", MOD_ID)]
    # Still scheduled for its own time, in case that person may not unban.
    assert db.get_scheduled_event(event_id, GUILD_A, "unban")[2] == run_at


def test_cancel_reminder_cannot_cancel_other_timers(post, app_module):
    db = app_module.db
    db.insert_scheduled_event("unmute_role", GUILD_A, int(time.time()) + 9999, {"user_id": TARGET, "role_id": 1})
    event_id = db.list_scheduled_events(GUILD_A, "unmute_role")[0][0]
    post("scheduled/cancel-reminder", event_id=event_id)
    assert db.get_scheduled_event(event_id, GUILD_A, "unmute_role")


def test_saved_ai_key_is_not_sent_to_a_new_address(post, app_module):
    db = app_module.db
    post("ai/save", base_url="https://api.openai.com/v1", api_key="k1")
    post("ai/save", base_url="https://API.openai.com:443/v1/", api_key="")
    assert db.get_ai_config(GUILD_A)["api_key"] == "k1"
    for address in ("https://evil.example/v1", "http://api.openai.com/v1", "https://api.openai.com:8443/v1"):
        post("ai/save", base_url="https://api.openai.com/v1", api_key="k1")
        response = post("ai/save", base_url=address, api_key="")
        assert response.headers["location"].endswith("key=cleared")
        assert db.get_ai_config(GUILD_A)["api_key"] == ""
    post("ai/save", base_url="https://other.example/v1", api_key="k2")
    assert db.get_ai_config(GUILD_A)["api_key"] == "k2"


def test_xp_and_coins_add_and_subtract(post, app_module):
    db = app_module.db
    for op, amount, expected in (("set", 100, 100), ("add", 50, 150), ("subtract", 30, 120), ("subtract", 999, 0)):
        assert post("leveling/xp/set", user_id=TARGET, amount=amount, op=op).status_code == 303
        assert post("economy/set", user_id=TARGET, amount=amount, op=op).status_code == 303
        assert db.get_extras_xp(GUILD_A, TARGET) == expected
        assert db.get_extras_balance(GUILD_A, TARGET) == expected


def test_bad_input_is_refused_not_a_crash(post, app_module, discord):  # noqa: F811
    for user_id in ("9" * 40, "123"):
        response = post("moderation/action", action="ban", user_id_manual=user_id)
        assert response.headers["location"].endswith("error=action")
    assert post("custom-commands/add", trigger="!x", response="   ").headers["location"].endswith("error=invalid")
    client = login(app_module, "modA")
    assert client.get(f"/guild/{GUILD_A}/snapshots?a=junk&b=current").status_code in (200, 303)
