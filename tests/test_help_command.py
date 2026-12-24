# SPDX-License-Identifier: AGPL-3.0-or-later
"""/help lists commands from the tree and hides ones default_permissions hide."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import discord
from discord import app_commands

from cogs.utility.help import Help, _leaves, _visible


def _tree():
    admin = app_commands.Group(name="automod", description="Filters",
                               default_permissions=discord.Permissions(moderate_members=True))

    @admin.command(name="toggle", description="Turn it on or off")
    async def toggle(interaction):  # pragma: no cover - never invoked
        pass

    @app_commands.command(name="ping", description="Latency")
    async def ping(interaction):  # pragma: no cover
        pass

    return [admin, ping]


def test_visibility_follows_default_permissions():
    admin, ping = _tree()
    member = discord.Permissions(send_messages=True)
    mod = discord.Permissions(send_messages=True, moderate_members=True)
    assert not _visible(admin, member) and _visible(admin, mod)
    assert _visible(admin, discord.Permissions(administrator=True))
    assert _visible(ping, member)
    assert list(_leaves(admin)) == [("automod toggle", "Turn it on or off")]


def test_help_hides_admin_groups_from_members():
    cmds = _tree()
    cog = Help.__new__(Help)
    cog.bot = SimpleNamespace(tree=SimpleNamespace(get_commands=lambda type=None: cmds))
    sent = []

    async def send_message(content=None, **kwargs):
        sent.append({"content": content, **kwargs})

    interaction = SimpleNamespace(guild_id=1, permissions=discord.Permissions(send_messages=True),
                                  response=SimpleNamespace(send_message=send_message))
    asyncio.run(Help.help.callback(cog, interaction, None))
    text = str(sent[0]["embed"].to_dict())
    assert "/ping" in text and "/automod" not in text and sent[0]["ephemeral"]

    asyncio.run(Help.help.callback(cog, interaction, "automod"))
    assert "no command group called" in sent[1]["content"] and sent[1]["ephemeral"]
