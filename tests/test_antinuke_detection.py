# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anti-Nuke counts each action type separately, gives bans/kicks their own
threshold, ignores moderator roles for bans/kicks, and keeps "turn it off"
and exemptions for the server owner."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from cogs.moderation.antinuke import AntiNuke  # noqa: E402
from core.db import Db  # noqa: E402

CFG = {"threshold": 3, "member_action_threshold": 10, "window_seconds": 10}


def cog_with(db=None):
    cog = AntiNuke(SimpleNamespace(db=db, user=None))
    return cog


def test_three_moderator_bans_do_not_trigger_with_default_settings():
    cog = cog_with()
    assert not any(cog.record_hit(1, 2, "ban", CFG, now=100 + i) for i in range(9))
    assert cog.record_hit(1, 2, "ban", CFG, now=109)  # the 10th ban in the window does


def test_three_channel_deletions_still_trigger():
    cog = cog_with()
    assert [cog.record_hit(1, 2, "channel_delete", CFG, now=100 + i) for i in range(3)] == [False, False, True]


def test_action_types_are_counted_separately_and_window_expires():
    cog = cog_with()
    cog.record_hit(1, 2, "channel_delete", CFG, now=100)
    cog.record_hit(1, 2, "role_delete", CFG, now=101)
    assert not cog.record_hit(1, 2, "webhook_create", CFG, now=102)
    cog.record_hit(1, 3, "channel_delete", CFG, now=100)
    cog.record_hit(1, 3, "channel_delete", CFG, now=101)
    assert not cog.record_hit(1, 3, "channel_delete", CFG, now=120)  # first two fell out of the window


def test_old_config_without_member_threshold_falls_back():
    assert AntiNuke.threshold_for("ban", {"threshold": 3}) == 3


def _entry(action, actor_id, guild):
    return SimpleNamespace(guild=guild, action=action, user=SimpleNamespace(id=actor_id), before=None)


def test_moderator_role_bans_are_ignored_but_their_deletions_are_not(tmp_path, monkeypatch):
    db = Db(str(tmp_path / "bot.db"))
    db.set_antinuke_enabled(10, True)
    db.set_antinuke_member_action_threshold(10, 1)
    db.set_antinuke_threshold(10, 1, 10)
    db.set_antinuke_mod_roles(10, [55])
    mod = SimpleNamespace(id=7, roles=[SimpleNamespace(id=55)])
    guild = SimpleNamespace(id=10, owner_id=1, get_member=lambda uid: mod if uid == 7 else None)
    cog = cog_with(db)
    punished = []

    async def fake_punish(g, member, action_key, cfg):
        punished.append(action_key)

    monkeypatch.setattr(cog, "_punish", fake_punish)
    asyncio.run(cog.on_audit_log_entry_create(_entry(discord.AuditLogAction.ban, 7, guild)))
    assert punished == []
    db.set_antinuke_auto_recovery(10, False)
    asyncio.run(cog.on_audit_log_entry_create(_entry(discord.AuditLogAction.channel_delete, 7, guild)))
    assert punished == ["channel_delete"]


class Response:
    def __init__(self):
        self.sent = []

    async def send_message(self, content, ephemeral=False):
        self.sent.append(content)


def test_only_the_owner_can_disable_or_whitelist():
    staff = SimpleNamespace(user=SimpleNamespace(id=5), guild=SimpleNamespace(owner_id=1), response=Response())
    assert asyncio.run(AntiNuke._owner_only(staff, "turn Anti-Nuke off")) is False
    assert "Only the server owner" in staff.response.sent[0]
    owner = SimpleNamespace(user=SimpleNamespace(id=1), guild=SimpleNamespace(owner_id=1), response=Response())
    assert asyncio.run(AntiNuke._owner_only(owner, "turn Anti-Nuke off")) is True


def test_existing_databases_gain_the_new_threshold_with_a_safe_default(tmp_path):
    path = str(tmp_path / "bot.db")
    db = Db(path)
    db.set_antinuke_threshold(10, 4, 20)
    db.conn.close()
    cfg = Db(path).get_antinuke_config(10)
    assert (cfg["threshold"], cfg["window_seconds"], cfg["member_action_threshold"]) == (4, 20, 10)
