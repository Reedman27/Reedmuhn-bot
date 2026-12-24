# SPDX-License-Identifier: AGPL-3.0-or-later
"""Timers and state that used to undo a moderator's later decision."""
import asyncio
import time
from types import SimpleNamespace
from unittest import mock

import pytest

discord = pytest.importorskip("discord")
from cogs.fun.extras import Extras  # noqa: E402
from cogs.moderation.antinuke import AntiNuke  # noqa: E402
from core import scheduler  # noqa: E402
from core.db import Db  # noqa: E402
from core.utils import format_duration, parse_duration  # noqa: E402

GUILD, USER = 10, 20
LATER = int(time.time()) + 600


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "t.db"))


def _pending(db, name):
    return db.conn.execute("SELECT COUNT(*) FROM scheduled_events WHERE event_name=?", (name,)).fetchone()[0]


def test_a_new_tempban_replaces_the_old_timer(db):
    scheduler.schedule_unban(db, GUILD, USER, LATER)
    first = db.get_user_event(GUILD, "unban", USER)
    scheduler.schedule_unban(db, GUILD, USER, LATER + 9999)
    assert _pending(db, "unban") == 1
    assert db.get_user_event(GUILD, "unban", USER)[0] != first[0]


def test_cancelling_only_touches_that_member_and_server(db):
    for guild, user in ((GUILD, USER), (GUILD, 21), (11, USER)):
        scheduler.schedule_unban(db, guild, user, LATER)
    assert db.cancel_user_events(GUILD, "unban", USER) == 1
    assert _pending(db, "unban") == 2


def test_a_second_tempnick_keeps_the_real_original(db):
    scheduler.schedule_nick_revert(db, GUILD, LATER, USER, "Original")
    scheduler.schedule_nick_revert(db, GUILD, LATER, USER, "Silly")
    assert _pending(db, "revert_nick") == 1
    assert "Original" in str(db.get_user_event(GUILD, "revert_nick", USER)[1])


@pytest.mark.parametrize("text,seconds", [
    ("10m", 600), ("1h30m", 5400), ("10 minutes", 600), ("1 day and 2 hours", 93600), ("2d", 172800),
])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["10", "soon", ""])
def test_parse_duration_refuses(text):
    with pytest.raises(ValueError):
        parse_duration(text)


def test_format_duration_keeps_the_remainder():
    assert format_duration(5400) == "1h 30m"


def test_antinuke_strip_is_never_handed_back(db, monkeypatch):
    from cogs.moderation import antinuke
    role = SimpleNamespace(id=5, mention="<@&5>")
    monkeypatch.setattr(antinuke, "can_moderate", lambda *a: True)
    monkeypatch.setattr(antinuke, "removable_roles_for_strip", lambda *a: [role])
    db.save_stripped_roles(GUILD, USER, [5])  # left over from an earlier mute
    cog = AntiNuke.__new__(AntiNuke)
    cog.bot = SimpleNamespace(db=db, get_cog=lambda n: None)
    log = mock.MagicMock(send=mock.AsyncMock())
    guild = SimpleNamespace(id=GUILD, me=object(), get_channel=lambda c: log)
    member = SimpleNamespace(id=USER, mention="<@20>", remove_roles=mock.AsyncMock())
    cfg = {**db.get_antinuke_config(GUILD), "default_punishment": "STRIP_ROLES", "log_channel_id": 1}
    asyncio.run(cog._punish(guild, member, "channel_delete", cfg))
    member.remove_roles.assert_awaited_once()
    assert not db.get_stripped_roles(GUILD, USER)
    assert "<@&5>" in str(log.send.await_args.kwargs["embed"].to_dict())


def _giveaway(db, get_guild):
    db.conn.execute(
        "INSERT INTO extras_giveaways (guild_id, channel_id, message_id, prize, winners, end_at, ended) VALUES (?,?,?,?,?,?,0)",
        (GUILD, 1, 99, "x", 1, int(time.time()) - 5))
    db.conn.commit()
    cog = Extras.__new__(Extras)
    cog.bot = SimpleNamespace(db=db, get_guild=get_guild)
    asyncio.run(cog._end_giveaway(99))
    return db.conn.execute("SELECT ended FROM extras_giveaways WHERE message_id=99").fetchone()[0]


def test_giveaway_in_a_deleted_channel_stops_retrying(db):
    guild = SimpleNamespace(id=GUILD, unavailable=False, get_channel=lambda c: None, get_thread=lambda c: None)
    assert _giveaway(db, lambda g: guild) == 1


def test_giveaway_waits_while_the_server_is_unavailable(db):
    assert _giveaway(db, lambda g: None) == 0


def test_giveaway_waits_out_a_discord_outage(db):
    # During an outage the server is known, but looks like it has no channels.
    guild = SimpleNamespace(id=GUILD, unavailable=True, get_channel=lambda c: None, get_thread=lambda c: None)
    assert _giveaway(db, lambda g: guild) == 0


def test_giveaway_end_refuses_another_servers_giveaway(db):
    _giveaway(db, lambda g: None)
    cog = Extras.__new__(Extras)
    cog.bot, cog._end_giveaway = SimpleNamespace(db=db), mock.AsyncMock()
    interaction = mock.MagicMock(guild_id=777)
    interaction.response.send_message = mock.AsyncMock()
    asyncio.run(Extras.giveaway_end.callback(cog, interaction, "https://discord.com/channels/10/1/99"))
    cog._end_giveaway.assert_not_awaited()


def test_custom_commands_ignore_case(db):
    db.add_custom_command(GUILD, "!rules", "Be nice")
    assert db.lookup_custom_command(GUILD, "!Rules") == "Be nice"
