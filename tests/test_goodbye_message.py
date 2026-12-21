# SPDX-License-Identifier: AGPL-3.0-or-later
"""The goodbye listener posts the formatted message without pinging anyone."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import discord

from cogs.community.welcome import Welcome


def _not_banned():
    async def fetch_ban(member):
        raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Ban")
    return fetch_ban


class _Channel:
    def __init__(self):
        self.sent = []
        self.id = 5

    async def send(self, text, **kwargs):
        self.sent.append((text, kwargs))


def test_goodbye_posts_without_mentions():
    channel = _Channel()
    guild = SimpleNamespace(id=1, name="Club", member_count=41, get_channel=lambda cid: channel if cid == 5 else None,
                            fetch_ban=_not_banned())
    member = SimpleNamespace(guild=guild, id=9, name="sam", display_name="Sam", mention="<@9>")
    cfg = {"goodbye_channel_id": 5, "goodbye_message": "{user(proper)} left {server}. Now {server(members)}."}
    bot = SimpleNamespace(db=SimpleNamespace(get_guild_config=lambda gid: cfg))
    cog = Welcome.__new__(Welcome)
    cog.bot = bot
    asyncio.run(Welcome.on_member_remove(cog, member))
    text, kwargs = channel.sent[0]
    assert text == "Sam left Club. Now 41."
    assert kwargs["allowed_mentions"].users is False and kwargs["allowed_mentions"].everyone is False

    cfg["goodbye_channel_id"] = None
    asyncio.run(Welcome.on_member_remove(cog, member))
    assert len(channel.sent) == 1


def test_no_goodbye_for_a_banned_member():
    channel = _Channel()

    async def banned(member):
        return SimpleNamespace(user=member, reason="raid")

    guild = SimpleNamespace(id=1, name="Club", member_count=41, get_channel=lambda cid: channel, fetch_ban=banned)
    member = SimpleNamespace(guild=guild, id=9, name="sam", display_name="Sam", mention="<@9>")
    cog = Welcome.__new__(Welcome)
    cog.bot = SimpleNamespace(db=SimpleNamespace(get_guild_config=lambda gid: {
        "goodbye_channel_id": 5, "goodbye_message": "{user(proper)} left."}))
    asyncio.run(Welcome.on_member_remove(cog, member))
    assert channel.sent == []
