# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bot Managers pass every permission check, so Full access alone (someone the
owner added by name) must not be enough to choose who they are."""
from __future__ import annotations

import pytest

import conftest  # noqa: F401
from test_dashboard_access import RANDOM_ID, clean_access, grant  # noqa: F401
from test_oauth_multiguild import GUILD_A, csrf, discord, login  # noqa: F401

ROLE = 4321


@pytest.fixture()
def db(app_module):
    db = app_module.db
    db.conn.execute("INSERT OR REPLACE INTO bot_roles (guild_id, role_id, name, position) VALUES (?, ?, 'Mods', 1)", (GUILD_A, ROLE))
    db.conn.commit()
    yield db
    db.remove_bot_manager_role(GUILD_A, ROLE)
    db.conn.execute("DELETE FROM bot_roles WHERE role_id=?", (ROLE,))
    db.conn.commit()


def _post(client, path, **data):
    return client.post(f"/guild/{GUILD_A}/{path}", data={**data, "_csrf_token": csrf(client)})


def test_full_access_cannot_choose_bot_managers(discord, app_module, db):  # noqa: F811
    grant(app_module, RANDOM_ID, "full")
    client = login(app_module, "random")
    response = _post(client, "permissions/bot-manager-roles/add", role_id=ROLE)
    assert response.headers["location"].endswith("error=grant")
    assert db.list_bot_manager_roles(GUILD_A) == []
    assert "Only the server owner" in client.get(response.headers["location"]).text

    # Nor through an old snapshot that still has the role in it.
    db.add_bot_manager_role(GUILD_A, ROLE)
    snapshot = db.create_config_snapshot(GUILD_A, "old", db.capture_config_snapshot_data(GUILD_A), 0)
    db.remove_bot_manager_role(GUILD_A, ROLE)
    response = _post(client, "snapshots/restore", snapshot_id=snapshot, confirm_text="RESTORE")
    assert "restored=" in response.headers["location"]
    assert db.list_bot_manager_roles(GUILD_A) == []


def test_owner_can_choose_and_remove_bot_managers(discord, app_module, db):  # noqa: F811
    client = login(app_module, "admin")
    _post(client, "permissions/bot-manager-roles/add", role_id=ROLE)
    assert db.list_bot_manager_roles(GUILD_A) == [ROLE]
    _post(client, "permissions/bot-manager-roles/delete", role_id=ROLE)
    assert db.list_bot_manager_roles(GUILD_A) == []
