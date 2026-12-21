# SPDX-License-Identifier: AGPL-3.0-or-later
"""Permission denials say what's missing (not "Something went wrong"), and a
cog that already answered an error doesn't get a second reply."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from core import utils  # noqa: E402


class Response:
    def __init__(self):
        self.sent = []

    def is_done(self):
        return False

    async def send_message(self, content, ephemeral=False):
        self.sent.append(content)


def interaction(perms=None, owner_id=1, user_id=2, manager_roles=()):
    member = SimpleNamespace(
        id=user_id, guild_permissions=SimpleNamespace(**{"administrator": False, **(perms or {})}),
        _roles=[], roles=[],
    )
    return SimpleNamespace(
        user=member, guild=SimpleNamespace(id=10, owner_id=owner_id), command=None, created_at=None, id=1,
        client=SimpleNamespace(db=SimpleNamespace(list_bot_manager_roles=lambda gid: list(manager_roles))),
        response=Response(), extras={},
    )


def _predicate(check):
    return check(lambda: None).__discord_app_commands_checks__[0]


def test_manager_or_permission_names_the_missing_permission():
    pred = _predicate(utils.manager_or_permission("ban_members"))
    with pytest.raises(utils.PermissionDenied, match="Ban Members"):
        asyncio.run(pred(interaction()))
    assert asyncio.run(pred(interaction(perms={"ban_members": True}))) is True


def test_owner_or_administrator_explains_itself():
    pred = _predicate(utils.owner_or_administrator())
    with pytest.raises(utils.PermissionDenied, match="Administrator"):
        asyncio.run(pred(interaction()))
    assert asyncio.run(pred(interaction(user_id=1))) is True


def _handle(error, inter):
    import bot

    fake_bot = SimpleNamespace(db=SimpleNamespace(record_bot_event=lambda *a, **k: None))
    asyncio.run(bot.MyBot.on_app_command_error(fake_bot, inter, error))
    return inter.response.sent


def test_handler_shows_the_permission_message():
    sent = _handle(utils.PermissionDenied("You need the **Ban Members** permission."), interaction())
    assert sent == ["You need the **Ban Members** permission."]


def test_cooldown_is_still_reported_as_a_cooldown():
    cooldown = discord.app_commands.CommandOnCooldown(discord.app_commands.Cooldown(1, 5), 2.5)
    assert _handle(cooldown, interaction())[0].startswith("Slow down")


def test_no_second_reply_after_a_cog_handled_the_error():
    inter = interaction()
    inter.extras["error_reply_sent"] = True
    assert _handle(utils.PermissionDenied("x"), inter) == []
