# SPDX-License-Identifier: AGPL-3.0-or-later
"""/ask must not reveal channels its readers can't open, or deleted messages."""
import asyncio
from types import SimpleNamespace
from unittest import mock

import pytest

discord = pytest.importorskip("discord")
from cogs.utility.ai import AI, answerable_channel_ids  # noqa: E402
from core.db import Db  # noqa: E402

GUILD, PUBLIC, STAFF, TICKET = 1, 10, 11, 12


class Channel:
    parent = None

    def __init__(self, cid, readers, overwrites=None):
        self.id, self.readers, self.overwrites = cid, readers, overwrites or {}

    def permissions_for(self, who):
        ok = who in self.readers
        return SimpleNamespace(view_channel=ok, read_message_history=ok)


def _role():
    return mock.Mock(spec=discord.Role, is_bot_managed=lambda: False)


@pytest.fixture
def world():
    everyone, staff = _role(), _role()
    admin = mock.Mock(spec=discord.Member, bot=False)
    opener = mock.Mock(spec=discord.Member, bot=False)
    channels = {
        PUBLIC: Channel(PUBLIC, {everyone, staff, admin, opener}),
        STAFF: Channel(STAFF, {staff, admin}),
        TICKET: Channel(TICKET, {staff, admin, opener},
                        {opener: discord.PermissionOverwrite(view_channel=True)}),
    }
    guild = SimpleNamespace(roles=[everyone, staff], get_channel_or_thread=channels.get)
    return SimpleNamespace(guild=guild, channels=channels, admin=admin, opener=opener)


def _allowed(world, asker, where):
    return set(answerable_channel_ids(world.guild, asker, world.channels[where], [PUBLIC, STAFF, TICKET, 999]))


def test_a_member_never_gets_a_channel_they_cannot_read(world):
    assert _allowed(world, world.opener, PUBLIC) == {PUBLIC}


def test_staff_asking_in_public_do_not_leak_staff_channels(world):
    assert _allowed(world, world.admin, PUBLIC) == {PUBLIC}
    assert _allowed(world, world.admin, STAFF) == {PUBLIC, STAFF, TICKET}


def test_someone_added_to_one_channel_counts_as_a_reader(world):
    assert _allowed(world, world.admin, TICKET) == {PUBLIC, TICKET}


@pytest.fixture
def db(tmp_path):
    db = Db(str(tmp_path / "t.db"))
    for message_id, channel in ((1, PUBLIC), (2, STAFF), (3, STAFF)):
        db.ai_index_message(GUILD, channel, message_id, 5, "Ann", f"salary note {message_id}", message_id)
    return db


def _found(db, channels, query="salary"):
    return {h["content"] for h in db.ai_search_messages(GUILD, query, channels)}


def test_search_is_limited_to_the_given_channels(db):
    assert _found(db, [PUBLIC]) == {"salary note 1"}
    assert _found(db, [PUBLIC], "") == {"salary note 1"}  # no usable search words
    assert _found(db, []) == set()


def test_the_index_follows_edits_and_deletions(db):
    cog = AI(SimpleNamespace(db=db))
    edit = SimpleNamespace(guild_id=GUILD, message_id=1, data={"content": "salary fixed"}, message=None)
    asyncio.run(cog.on_raw_message_edit(edit))
    asyncio.run(cog.on_raw_message_delete(SimpleNamespace(guild_id=GUILD, message_id=2)))
    assert _found(db, [PUBLIC, STAFF]) == {"salary fixed", "salary note 3"}
    asyncio.run(cog.on_guild_channel_delete(SimpleNamespace(id=STAFF, guild=SimpleNamespace(id=GUILD))))
    assert db.ai_indexed_channels(GUILD) == [PUBLIC]
    # Editing something that was never indexed doesn't add it.
    edit.message_id = 77
    asyncio.run(cog.on_raw_message_edit(edit))
    assert db.ai_indexed_count(GUILD) == 1
