# SPDX-License-Identifier: AGPL-3.0-or-later
"""Level and invite rewards can't be a role with moderation permissions."""
from __future__ import annotations

import re

from conftest import TEST_GUILD_ID as G

SAFE, POWERFUL, UNKNOWN = 881001, 881002, 881003


def test_reward_roles_are_checked(authed_client, app_module):
    db = app_module.db
    db.upsert_bot_role(G, SAFE, "regular", 1, 0, False)
    db.upsert_bot_role(G, POWERFUL, "admin", 2, 1 << 3, False)
    tok = re.search(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"', authed_client.get("/dashboard-settings").text).group(1)

    def post(path, **data):
        return str(authed_client.post(f"/guild/{G}/{path}", data={**data, "_csrf_token": tok},
                                      follow_redirects=False).headers["location"])

    for role, error in ((POWERFUL, "roleperm"), (UNKNOWN, "error=")):
        assert error in post("leveling/roles/add", level=3, role_id=role)
        assert error in post("invites/milestones/add", invite_count=3, role_id=role)
    assert "error=role" in post("leveling/boost/add", role_id=UNKNOWN, multiplier=2)
    assert not db.list_extras_level_roles(G) and not db.list_invite_milestones(G)
    for page in ("leveling", "invites"):
        assert "hand it out automatically" in authed_client.get(f"/guild/{G}/{page}?error=roleperm").text

    assert "error" not in post("leveling/roles/add", level=3, role_id=SAFE)
    assert "error" not in post("invites/milestones/add", invite_count=3, role_id=SAFE)
    assert db.list_extras_level_roles(G) and db.list_invite_milestones(G)
