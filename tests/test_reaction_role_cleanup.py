# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reaction-role bindings of deleted messages, long lists and failed member
lookups, plus the birthday announcement edge cases."""
from __future__ import annotations

import asyncio
import datetime
from types import SimpleNamespace

import discord
import pytest

from cogs.community import birthdays as bd
from cogs.community import reactionroles as rr
from core.db import Db

GUILD, CHANNEL, USER, ROLE = 1472258904388931732, 1472297558192820397, 101, 1516564653134839919
MENU, OTHER = 1584673496267620544, 1584673496267620545


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "bot.db"))


def _cog(db, **bot):
    cog = rr.ReactionRoles.__new__(rr.ReactionRoles)
    cog.bot = SimpleNamespace(db=db, user=SimpleNamespace(id=9), **bot)
    return cog


def _menus(db):
    return {row[0] for row in db.list_reaction_roles(GUILD)}


def _bind_two(db):
    db.add_reaction_role(GUILD, MENU, CHANNEL, "🎮", ROLE)
    db.add_reaction_role(GUILD, OTHER, CHANNEL + 1, "🎮", ROLE)


def test_deleted_message_loses_only_its_own_bindings(db):
    _bind_two(db)
    asyncio.run(_cog(db).on_raw_message_delete(SimpleNamespace(guild_id=GUILD, message_id=MENU)))
    assert _menus(db) == {OTHER}


def test_bulk_delete_and_channel_delete_clean_up(db):
    _bind_two(db)
    asyncio.run(_cog(db).on_raw_bulk_message_delete(SimpleNamespace(guild_id=GUILD, message_ids={5, MENU})))
    assert _menus(db) == {OTHER}
    asyncio.run(_cog(db).on_guild_channel_delete(SimpleNamespace(id=CHANNEL + 1, guild=SimpleNamespace(id=GUILD))))
    assert _menus(db) == set()


def test_long_list_is_split_under_discords_limit(db):
    for n in range(40):
        db.add_reaction_role(GUILD, MENU, CHANNEL, f"<:emoji_{n}:{ROLE}>", ROLE + n)
    sent = []

    async def send(text, **kw):
        assert kw["ephemeral"]
        sent.append(text)

    interaction = SimpleNamespace(guild=SimpleNamespace(id=GUILD), response=SimpleNamespace(send_message=send),
                                  followup=SimpleNamespace(send=send))
    asyncio.run(rr.ReactionRoles.listreactionroles.callback(_cog(db), interaction))
    assert len(sent) > 1 and all(len(text) <= 2000 for text in sent)
    assert len("\n".join(sent).splitlines()) == 40


def test_failed_member_lookup_is_queued_for_retry(db):
    db.add_reaction_role(GUILD, MENU, CHANNEL, "🎮", ROLE)

    async def fetch_member(_uid):
        raise discord.HTTPException(SimpleNamespace(status=503, reason="down"), "down")

    guild = SimpleNamespace(id=GUILD, get_role=lambda r: SimpleNamespace(id=r), get_member=lambda u: None,
                            fetch_member=fetch_member)
    payload = SimpleNamespace(guild_id=GUILD, message_id=MENU, user_id=USER, emoji="🎮", member=None)
    asyncio.run(_cog(db, get_guild=lambda g: guild)._handle_reaction_change(payload, giving=False))
    [op] = db.list_due_role_ops(2**40, 10)
    assert op[1:5] == (GUILD, USER, ROLE, "remove")


@pytest.mark.parametrize("today,expected", [((2027, 2, 28), 1), ((2028, 2, 28), 0), ((2028, 2, 29), 1)])
def test_feb_29_is_announced_once_every_year(db, monkeypatch, today, expected):
    class _Date(datetime.date):
        @classmethod
        def today(cls):
            return cls(*today)

    monkeypatch.setattr(bd, "datetime", SimpleNamespace(date=_Date))
    db.set_birthday(GUILD, USER, 2, 29)
    db.set_birthday_channel(GUILD, CHANNEL)
    sent = []

    async def send(text):
        sent.append(text)

    channel = SimpleNamespace(send=send)
    guild = SimpleNamespace(get_channel=lambda c: channel, get_member=lambda u: object())
    cog = bd.Birthdays.__new__(bd.Birthdays)
    cog.bot = SimpleNamespace(db=db, get_guild=lambda g: guild)
    asyncio.run(cog._announce_due_birthdays())
    asyncio.run(cog._announce_due_birthdays())
    assert len(sent) == expected


def test_saving_the_same_birthday_does_not_repeat_the_announcement(db):
    db.set_birthday(GUILD, USER, 3, 14)
    db.mark_birthday_announced(GUILD, USER, 2027)
    db.set_birthday(GUILD, USER, 3, 14)
    assert db.birthdays_today(GUILD, 3, 14, 2027) == []
    db.set_birthday(GUILD, USER, 3, 15)  # a real change is still announced
    assert db.birthdays_today(GUILD, 3, 15, 2027) == [USER]
