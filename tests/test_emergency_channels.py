# SPDX-License-Identifier: AGPL-3.0-or-later
"""Emergency single-channel lock/unlock and its interaction with lockdown."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from cogs.moderation.emergency import Emergency  # noqa: E402


class FakeDB:
    def __init__(self):
        self.state = None

    def get_lockdown_state(self, guild_id):
        return None if self.state is None else {**self.state, "channel_overwrites": dict(self.state["channel_overwrites"])}

    def set_lockdown_state(self, guild_id, overwrites, started_by):
        self.state = {"channel_overwrites": {str(k): v for k, v in overwrites.items()}, "started_at": 100, "started_by": started_by}

    def update_lockdown_state(self, guild_id, remaining):
        if not remaining:
            self.state = None
        else:
            self.state["channel_overwrites"] = {str(k): v for k, v in remaining.items()}


class FakeChannel:
    def __init__(self, cid, name, send=None, manageable=True):
        self.id, self.name = cid, name
        self.ow = discord.PermissionOverwrite(send_messages=send)
        self.manageable = manageable

    def permissions_for(self, member):
        return SimpleNamespace(manage_permissions=self.manageable)

    def overwrites_for(self, role):
        return discord.PermissionOverwrite(**dict(self.ow))

    async def set_permissions(self, role, overwrite=None, reason=None):
        self.ow = overwrite or discord.PermissionOverwrite()


def make(channels):
    guild = SimpleNamespace(
        id=1, default_role=object(), me=object(), text_channels=channels,
        get_channel=lambda cid: next((c for c in channels if c.id == cid), None),
    )
    cog = object.__new__(Emergency)
    cog.bot = SimpleNamespace(db=FakeDB())
    return cog, guild


@pytest.fixture(autouse=True)
def _fake_channels_are_lockable(monkeypatch):
    monkeypatch.setattr(Emergency, "_lockable", staticmethod(lambda c: isinstance(c, FakeChannel)))


@pytest.mark.asyncio
async def test_lock_then_unlock_one_channel_restores_prior_value():
    a = FakeChannel(10, "general", send=True)
    cog, guild = make([a])
    assert (await cog._lock_channel(guild, 10, 0))["locked"] == 1
    assert a.ow.send_messages is False
    assert cog.bot.db.state["channel_overwrites"] == {"10": True}
    res = await cog._unlock_channel(guild, 10)
    assert res["unlocked"] == 1
    assert a.ow.send_messages is True
    assert cog.bot.db.state is None


@pytest.mark.asyncio
async def test_unlocking_one_channel_mid_lockdown_keeps_the_rest_locked():
    a, b, pre = FakeChannel(10, "a"), FakeChannel(11, "b"), FakeChannel(12, "pre", send=False)
    cog, guild = make([a, b, pre])
    await cog._lockdown(guild, 0)
    await cog._unlock_channel(guild, 10)
    assert a.ow.send_messages is None and b.ow.send_messages is False and pre.ow.send_messages is False
    assert set(cog.bot.db.state["channel_overwrites"]) == {"11"}
    await cog._unlock(guild)
    assert b.ow.send_messages is None and pre.ow.send_messages is False  # pre-locked stays locked


@pytest.mark.asyncio
async def test_lockdown_merges_with_a_single_locked_channel():
    a, b = FakeChannel(10, "a", send=True), FakeChannel(11, "b")
    cog, guild = make([a, b])
    await cog._lock_channel(guild, 10, 0)
    await cog._lockdown(guild, 0)
    assert cog.bot.db.state["channel_overwrites"] == {"10": True, "11": None}
    assert cog.bot.db.state["started_at"] == 100
    await cog._unlock(guild)
    assert a.ow.send_messages is True and b.ow.send_messages is None


@pytest.mark.asyncio
async def test_unlocking_a_hand_locked_channel_clears_the_deny():
    a = FakeChannel(10, "a", send=False)
    cog, guild = make([a])
    res = await cog._unlock_channel(guild, 10)
    assert res["unlocked"] == 1 and a.ow.send_messages is None


@pytest.mark.asyncio
async def test_noop_and_error_cases():
    a = FakeChannel(10, "a", send=False)
    b = FakeChannel(11, "b", manageable=False)
    cog, guild = make([a, b])
    assert "Already locked" in (await cog._lock_channel(guild, 10, 0))["note"]
    assert "error" in await cog._lock_channel(guild, 11, 0)
    assert "error" in await cog._lock_channel(guild, 99, 0)
    open_channel = FakeChannel(12, "c")
    guild.text_channels.append(open_channel)
    assert "Not locked" in (await cog._unlock_channel(guild, 12))["note"]


@pytest.mark.asyncio
async def test_unlocking_a_deleted_tracked_channel_drops_its_record():
    a = FakeChannel(10, "a")
    cog, guild = make([a])
    await cog._lock_channel(guild, 10, 0)
    guild.text_channels.clear()
    assert "error" in await cog._unlock_channel(guild, 10)
    assert cog.bot.db.state is None
