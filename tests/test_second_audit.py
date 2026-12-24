# SPDX-License-Identifier: AGPL-3.0-or-later
import asyncio
from types import SimpleNamespace
from unittest import mock

import pytest

discord = pytest.importorskip("discord")
from cogs.moderation import automod  # noqa: E402
from cogs.moderation.emergency import Emergency  # noqa: E402
from cogs.moderation.logging_cog import LoggingCog  # noqa: E402
from cogs.utility.customcommands import CustomCommands  # noqa: E402
from core.automod_checks import UserMessageTracker  # noqa: E402
from core.db import Db  # noqa: E402

GUILD = 1


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "t.db"))


def test_restoring_a_snapshot_also_turns_off_what_was_off(db):
    db.set_goodbye(GUILD, 30, "bye {user}")
    snapshot = db.capture_config_snapshot_data(GUILD)
    db.set_welcome(GUILD, 31, "hi")
    db.set_birthday_channel(GUILD, 32)
    db.set_goodbye(GUILD, None, None)
    db.set_muted_strip_roles(GUILD, False)
    db.set_ticket_config(GUILD, 33, None)
    db.set_muted_role(GUILD, 34)

    db.restore_config_snapshot_data(GUILD, snapshot)

    after = db.get_guild_config(GUILD)
    assert after["muted_role_id"] == 34  # kept: someone may be muted with it
    assert {**after, "muted_role_id": None} == snapshot["guild_config"]
    assert db.get_ticket_config(GUILD)["category_id"] is None


def test_snapshot_keeps_tickets_that_have_no_support_role(db):
    db.set_ticket_config(GUILD, 33, None)
    snapshot = db.capture_config_snapshot_data(GUILD)
    db.set_ticket_config(GUILD, 99, 98)
    db.restore_config_snapshot_data(GUILD, snapshot)
    assert db.get_ticket_config(GUILD)["category_id"] == 33


def test_old_snapshot_without_a_setting_leaves_it_alone(db):
    db.set_goodbye(GUILD, 30, "bye")
    snapshot = db.capture_config_snapshot_data(GUILD)
    del snapshot["guild_config"]["goodbye_channel_id"]
    db.set_goodbye(GUILD, 35, "bye")
    db.restore_config_snapshot_data(GUILD, snapshot)
    assert db.get_guild_config(GUILD)["goodbye_channel_id"] == 35


def test_ignored_log_channel_covers_its_threads(db):
    db.conn.execute("INSERT INTO log_ignored_channels (guild_id, channel_id) VALUES (?, ?)", (GUILD, 5))
    threads = {50: SimpleNamespace(id=50, parent_id=5), 60: SimpleNamespace(id=60, parent_id=6)}
    guild = SimpleNamespace(id=GUILD, get_channel_or_thread=threads.get)
    cog = object.__new__(LoggingCog)
    cog.bot = SimpleNamespace(db=db)
    assert cog._ignored(guild, 50) and cog._ignored(guild, 5)
    assert not cog._ignored(guild, 60)


def test_automod_forgets_quiet_people_only():
    cog = object.__new__(automod.AutoMod)
    now = 1_000_000.0
    cog.trackers = {"quiet": UserMessageTracker(), "active": UserMessageTracker()}
    cog.trackers["quiet"].record(now - automod.TRACKER_IDLE_SECONDS - 1, "x")
    cog.trackers["active"].record(now - 5, "x")
    cog._prune_trackers(now)
    assert list(cog.trackers) == ["active"]


def test_lockdown_is_recorded_channel_by_channel(db):
    """A restart partway through must leave Unlock able to undo it."""
    def channel(cid, error=None):
        return SimpleNamespace(
            id=cid, permissions_for=lambda _me: SimpleNamespace(manage_permissions=True),
            overwrites_for=lambda _role: discord.PermissionOverwrite(), set_permissions=mock.AsyncMock(side_effect=error))

    guild = SimpleNamespace(id=GUILD, default_role=object(), me=object(),
                            text_channels=[channel(7), channel(8, asyncio.CancelledError())])
    cog = object.__new__(Emergency)
    cog.bot = SimpleNamespace(db=db)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cog._lockdown(guild, 0))
    assert db.get_lockdown_state(GUILD)["channel_overwrites"] == {"7": None}


def test_custom_command_can_be_removed_in_any_case(db):
    db.add_custom_command(GUILD, "!Rules", "be nice")
    cog = CustomCommands(SimpleNamespace(db=db))
    interaction = SimpleNamespace(guild=SimpleNamespace(id=GUILD), response=mock.AsyncMock())
    asyncio.run(CustomCommands.removecommand.callback(cog, interaction, "!rules"))
    assert db.list_custom_commands(GUILD) == []


def test_picking_a_song_by_name_takes_one_result():
    pytest.importorskip("tldextract")
    music = pytest.importorskip("cogs.music.music")
    assert music.Music._picked_tracks(["best match", "karaoke", "cover"]) == ["best match"]
    assert music.Music._picked_tracks(None) == []
    playlist = object.__new__(music.voicelink.Playlist)
    playlist.tracks = ["a", "b"]
    assert music.Music._picked_tracks(playlist) == ["a", "b"]
