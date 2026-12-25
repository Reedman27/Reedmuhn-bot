# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bot fixes from the line-by-line audit."""
import asyncio
import datetime
import time
from types import SimpleNamespace
from unittest import mock

import pytest

discord = pytest.importorskip("discord")
from cogs.community.starboard import Starboard  # noqa: E402
from cogs.dashboard.dashboardmoderation import DashboardModeration  # noqa: E402
from cogs.dashboard.dashboardtalk import DashboardTalk  # noqa: E402
from cogs.fun.extras import Extras  # noqa: E402
from cogs.moderation.antinuke import AntiNuke  # noqa: E402
from cogs.moderation.automod import AutoMod  # noqa: E402
from cogs.moderation.modmail import Modmail  # noqa: E402
from cogs.moderation.votekick import VoteKick  # noqa: E402
from cogs.music import music as music_module  # noqa: E402
from cogs.notifications import youtube  # noqa: E402
from cogs.utility.reminders import MAX_PENDING_PER_MEMBER  # noqa: E402
from cogs.utility.tickets import Tickets  # noqa: E402
from core import scheduler  # noqa: E402
from core.db import Db  # noqa: E402
from core.redis_client import RedisClient  # noqa: E402
from core.roles import auto_grant_problem  # noqa: E402
from core.utils import on_cooldown, own_record_problem  # noqa: E402
from voicelink import player as player_module  # noqa: E402
from voicelink.exceptions import VoicelinkException  # noqa: E402
from voicelink.pool import Node  # noqa: E402
from voicelink.queue import Queue  # noqa: E402
from voicelink.sqlite_db import SQLiteMusicDB  # noqa: E402
from voicelink.utils import format_to_ms  # noqa: E402

GUILD, OWNER, ACTOR, TARGET = 1, 50, 60, 70


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "t.db"))


def _cog(cls, **attrs):
    cog = cls.__new__(cls)
    for name, value in attrs.items():
        setattr(cog, name, value)
    return cog


def _joined(days):
    return datetime.datetime.fromtimestamp(time.time() - days * 86400, datetime.timezone.utc)


# ---- moderation ----

def _nuke_setup(db, mod_role=None):
    db.set_antinuke_enabled(GUILD, True)
    db.set_antinuke_member_action_threshold(GUILD, 3)
    if mod_role:
        db.set_antinuke_mod_roles(GUILD, [mod_role])
    member = SimpleNamespace(id=ACTOR, roles=[SimpleNamespace(id=9)])
    guild = SimpleNamespace(id=GUILD, owner_id=OWNER, get_member={ACTOR: member}.get)
    cog = AntiNuke(SimpleNamespace(db=db, user=None))
    cog._punish = mock.AsyncMock()
    return cog, guild


def _ban(cog, guild, actor, times):
    async def run():
        for _ in range(times):
            await cog.record_staff_action(guild, actor, "ban")
    asyncio.run(run())


def test_mass_banning_through_the_dashboard_trips_anti_nuke(db):
    cog, guild = _nuke_setup(db)
    _ban(cog, guild, ACTOR, 2)
    cog._punish.assert_not_awaited()
    _ban(cog, guild, ACTOR, 1)
    cog._punish.assert_awaited()


def test_owner_and_antinuke_mod_roles_are_still_not_counted(db):
    cog, guild = _nuke_setup(db, mod_role=9)
    _ban(cog, guild, ACTOR, 10)
    _ban(cog, guild, OWNER, 10)
    cog._punish.assert_not_awaited()


def test_a_dashboard_ban_is_reported_to_anti_nuke_only_when_it_worked():
    async def run(error):
        antinuke = SimpleNamespace(record_staff_action=mock.AsyncMock())
        cog = _cog(DashboardModeration, bot=SimpleNamespace(get_cog=lambda name: antinuke))
        await cog._count_for_antinuke(SimpleNamespace(id=GUILD), ACTOR, "ban")
        antinuke.record_staff_action.assert_awaited_once()
        antinuke.record_staff_action.side_effect = RuntimeError("boom")
        await cog._count_for_antinuke(SimpleNamespace(id=GUILD), ACTOR, "ban")  # never raises
    asyncio.run(run(None))


def test_bot_manager_and_antinuke_roles_are_not_given_out(db):
    role = SimpleNamespace(id=9, name="Helpers", managed=False, position=1, permissions=discord.Permissions.none(),
                           guild=SimpleNamespace(id=GUILD), is_default=lambda: False)
    assert auto_grant_problem(role, None, db) is None
    db.add_bot_manager_role(GUILD, 9)
    assert "power over Reedmuhn" in auto_grant_problem(role, None, db)
    db.remove_bot_manager_role(GUILD, 9)
    db.set_antinuke_mod_roles(GUILD, [9])
    assert "power over Reedmuhn" in auto_grant_problem(role, None, db)


def test_nobody_rewrites_their_own_or_a_superiors_record():
    def person(user_id, rank, admin=False):
        return SimpleNamespace(id=user_id, top_role=rank, guild=guild,
                               guild_permissions=SimpleNamespace(administrator=admin))
    guild = SimpleNamespace(owner_id=OWNER, get_member=lambda i: people.get(i))
    people = {}
    people.update({ACTOR: person(ACTOR, 5), TARGET: person(TARGET, 3), 80: person(80, 9)})
    assert own_record_problem(people[ACTOR], ACTOR)
    assert own_record_problem(people[ACTOR], 80)
    assert own_record_problem(people[ACTOR], TARGET) is None
    assert own_record_problem(people[ACTOR], 12345) is None  # left the server
    assert own_record_problem(person(ACTOR, 5, admin=True), ACTOR) is None


def test_votekick_ignores_new_accounts_and_protects_staff(db):
    cog = _cog(VoteKick, bot=SimpleNamespace(db=db))
    now = int(time.time())
    assert cog._joined_early_enough(SimpleNamespace(joined_at=_joined(2)), now)
    assert not cog._joined_early_enough(SimpleNamespace(joined_at=_joined(0.5)), now)
    assert not cog._joined_early_enough(SimpleNamespace(joined_at=None), now)

    def member(**perms):
        return SimpleNamespace(id=TARGET, guild=SimpleNamespace(id=GUILD, owner_id=OWNER), roles=[],
                               guild_permissions=discord.Permissions(**perms))
    assert not cog._is_staff(member(send_messages=True))
    assert cog._is_staff(member(kick_members=True))
    db.set_votekick_config(GUILD, True, 1)
    assert db.get_votekick_config(GUILD)["required_votes"] == 2


def test_editing_an_old_message_is_still_checked():
    cog = _cog(AutoMod, _scan=mock.AsyncMock())

    def edit(age, cached=None):
        cog._scan.reset_mock()
        message = SimpleNamespace(edited_at=discord.utils.utcnow() - datetime.timedelta(seconds=age))
        asyncio.run(cog.on_raw_message_edit(SimpleNamespace(cached_message=cached, guild_id=GUILD, message=message)))
        return cog._scan.await_count
    assert edit(1) == 1
    assert edit(1, cached=object()) == 0  # on_message_edit handles those
    assert edit(3600) == 0  # a link preview on an old edit


def test_blocking_someone_stops_their_open_modmail(db):
    db.create_modmail_thread(GUILD, 40, TARGET)
    db.block_modmail_user(GUILD, TARGET, ACTOR)
    message = SimpleNamespace(author=SimpleNamespace(id=TARGET), channel=SimpleNamespace(send=mock.AsyncMock()))
    cog = _cog(Modmail, bot=SimpleNamespace(db=db, get_guild=lambda g: pytest.fail("must stop earlier")))
    assert asyncio.run(cog._deliver_dm(message, {})) is None
    message.channel.send.assert_awaited_once()


# ---- dashboard ----

def test_talk_refuses_channels_the_sender_cannot_use(db, monkeypatch):
    member = SimpleNamespace(id=ACTOR)
    allowed = {"send_messages": True, "view_channel": True}
    channel = SimpleNamespace(guild=SimpleNamespace(id=GUILD),
                              permissions_for=lambda m: SimpleNamespace(**allowed))
    cog = _cog(DashboardTalk, bot=SimpleNamespace(db=db))
    monkeypatch.setattr("cogs.dashboard.dashboardtalk.check_requester", mock.AsyncMock(return_value=(member, None)))
    assert asyncio.run(cog._requester_problem(channel, ACTOR)) is None
    allowed["view_channel"] = False
    assert "Not sent" in asyncio.run(cog._requester_problem(channel, ACTOR))


# ---- community, fun, utility ----

def test_starboard_does_not_copy_hidden_channels_to_a_public_board(db):
    def channel(visible, nsfw=False, kind=discord.ChannelType.text):
        return SimpleNamespace(type=kind, is_nsfw=lambda: nsfw,
                               permissions_for=lambda role: SimpleNamespace(view_channel=visible))
    guild = SimpleNamespace(id=GUILD, default_role=object(), get_role=lambda r: None)
    cog = _cog(Starboard, bot=SimpleNamespace(db=db))
    public, hidden = channel(True), channel(False)
    assert not cog._would_expose(guild, public, public)
    assert cog._would_expose(guild, hidden, public)
    assert not cog._would_expose(guild, hidden, hidden)
    assert cog._would_expose(guild, channel(True, nsfw=True), public)
    assert cog._would_expose(guild, channel(True, kind=discord.ChannelType.private_thread), public)


def test_giveaway_minimum_membership():
    assert Extras._can_win(SimpleNamespace(joined_at=_joined(0)), 0)
    assert Extras._can_win(SimpleNamespace(joined_at=_joined(8)), 7)
    assert not Extras._can_win(SimpleNamespace(joined_at=_joined(6)), 7)
    assert not Extras._can_win(None, 0)


def _remind(db, member):
    channel = SimpleNamespace(send=mock.AsyncMock())
    channel.guild = SimpleNamespace(
        get_member=lambda i: member,
        fetch_member=mock.AsyncMock(side_effect=discord.NotFound(SimpleNamespace(status=404, reason="x"), "x")))
    person = SimpleNamespace(send=mock.AsyncMock())
    bot = SimpleNamespace(get_channel=lambda c: channel, get_user=lambda u: person)
    asyncio.run(scheduler._handle_reminder(bot, {"user_id": TARGET, "channel_id": 5, "message": "hi"}))
    return channel.send.await_count, person.send.await_count


def test_reminders_of_people_who_left_or_are_timed_out_go_to_their_dms(db):
    assert _remind(db, SimpleNamespace(is_timed_out=lambda: False)) == (1, 0)
    assert _remind(db, SimpleNamespace(is_timed_out=lambda: True)) == (0, 1)
    assert _remind(db, None) == (0, 1)


def test_pending_reminders_are_counted_per_person(db):
    for user in (TARGET, TARGET, ACTOR):
        db.insert_scheduled_event("reminder", GUILD, 9999999999, {"user_id": user, "channel_id": 1, "message": "x"})
    assert db.count_user_reminders(TARGET) == 2 < MAX_PENDING_PER_MEMBER


def test_a_ticket_of_another_server_cannot_be_closed(db):
    ticket_id = db.create_ticket(GUILD, 40, TARGET, "help")
    cog = _cog(Tickets, bot=SimpleNamespace(db=db))
    assert "no longer exists" in asyncio.run(cog._close_ticket(SimpleNamespace(id=999), ticket_id, None, "done"))


def test_cooldown_tells_the_member_and_works_after_a_deferred_reply():
    async def run():
        bot = SimpleNamespace(redis=RedisClient(None))
        response = SimpleNamespace(is_done=lambda: True, send_message=mock.AsyncMock())
        interaction = SimpleNamespace(guild=SimpleNamespace(id=GUILD), user=SimpleNamespace(id=ACTOR),
                                      response=response, followup=SimpleNamespace(send=mock.AsyncMock()))
        assert await on_cooldown(bot, interaction, "x", 60) is False
        assert await on_cooldown(bot, interaction, "x", 60) is True
        assert await on_cooldown(bot, interaction, "y", 60) is False
        interaction.followup.send.assert_awaited_once()
        response.send_message.assert_not_awaited()
    asyncio.run(run())


# ---- YouTube ----

class _Session:
    def __init__(self, pages):
        self.pages, self.opened = pages, []

    def get(self, url, **kwargs):
        assert kwargs["allow_redirects"] is False
        self.opened.append(url)
        status, value = self.pages[url]

        class _Content:
            @staticmethod
            async def iter_chunked(size):
                yield value

        response = mock.MagicMock(status=status, headers={"Location": value}, content=_Content)
        context = mock.MagicMock()
        context.__aenter__ = mock.AsyncMock(return_value=response)
        context.__aexit__ = mock.AsyncMock(return_value=False)
        return context


def test_youtube_redirects_cannot_leave_youtube():
    start = "https://www.youtube.com/@a"
    inside = _Session({start: (302, "/channel/x"), "https://www.youtube.com/channel/x": (200, b"page")})
    assert asyncio.run(youtube._fetch_youtube_page(inside, start)) == "page"
    outside = _Session({start: (302, "http://169.254.169.254/latest")})
    assert asyncio.run(youtube._fetch_youtube_page(outside, start)) is None
    assert outside.opened == [start]
    for bad in ("https://youtube.com.evil.example/", "https://user@youtube.com/", "https://youtube.com:22/", "ftp://youtube.com/"):
        assert not youtube._is_youtube_url(bad)


# ---- music ----

def _queue(position, tracks=5):
    queue = Queue(100, True, lambda key: key)
    queue._queue, queue._position = list(range(1, tracks + 1)), position
    return queue


def _music(queue, playing):
    player = SimpleNamespace(queue=queue, is_playing=playing, stop=mock.AsyncMock(), do_next=mock.AsyncMock())
    cog = _cog(music_module.Music, _require_player=mock.AsyncMock(return_value=player),
               _authorize_player_control=mock.AsyncMock(return_value=True))
    interaction = SimpleNamespace(response=SimpleNamespace(send_message=mock.AsyncMock()))
    return cog, player, interaction


def test_music_back_plays_the_previous_track():
    queue = _queue(3)  # track 3 is playing
    cog, player, interaction = _music(queue, True)
    asyncio.run(music_module.Music.back.callback(cog, interaction, 1))
    player.stop.assert_awaited_once()
    assert queue.get() == 2
    queue = _queue(5)  # everything has been played
    cog, player, interaction = _music(queue, False)
    asyncio.run(music_module.Music.back.callback(cog, interaction, 1))
    player.do_next.assert_awaited_once()
    assert queue.get() == 5


def test_music_connect_uses_the_chosen_channel(monkeypatch):
    seen = {}

    class Channel(SimpleNamespace):
        def permissions_for(self, me):
            seen["channel"] = self.name
            return SimpleNamespace(connect=False, speak=False)

    async def texts(*_):
        return ["no channel", "no permission"]
    monkeypatch.setattr(player_module.LangHandler, "get_lang", texts)
    interaction = SimpleNamespace(guild=SimpleNamespace(id=GUILD, me=None),
                                  user=SimpleNamespace(voice=SimpleNamespace(channel=Channel(name="own"))))
    for chosen, expected in ((Channel(name="picked"), "picked"), (None, "own")):
        with pytest.raises(VoicelinkException):
            asyncio.run(player_module.connect_channel(interaction, chosen))
        assert seen["channel"] == expected


def test_music_errors_do_not_show_internals():
    text = music_module.Music._error_text
    assert text(VoicelinkException("Queue is full")) == "Queue is full"
    assert "10.0.0.5" not in text(OSError("Cannot connect to host 10.0.0.5:2333"))


def test_a_song_title_with_a_colon_is_a_search():
    sent = []

    async def send(method, query, **kw):
        sent.append(query)
        return {"loadType": "empty"}
    node = _cog(Node, send=send)
    for query in ("Re:Zero opening", "ytsearch:hello", "https://youtu.be/x", "local:/etc/passwd"):
        asyncio.run(Node.get_tracks(node, query, requester=None, search_type="ytsearch"))
    assert [q.split("identifier=")[1][:11] for q in sent] == ["ytsearch%3A", "ytsearch%3A", "https%3A//y", "ytsearch%3A"]
    assert "ytsearch%3Aytsearch" not in sent[1]


def test_music_settings_changed_on_the_dashboard_are_not_overwritten(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr(SQLiteMusicDB, "_conn", None)
        monkeypatch.setattr(SQLiteMusicDB, "_settings_buffer", {})
        await SQLiteMusicDB.init(str(tmp_path / "m.db"))
        await SQLiteMusicDB.update_settings(GUILD, {"$set": {"volume": 50}})
        SQLiteMusicDB._conn.execute("UPDATE vocard_settings SET data='{\"_id\": 1, \"volume\": 80}'")
        await SQLiteMusicDB.update_settings(GUILD, {"$set": {"autoplay": True}})
        settings = await SQLiteMusicDB.get_settings(GUILD, force_refresh=True)
        assert settings["volume"] == 80 and settings["autoplay"] is True
        SQLiteMusicDB._conn.close()
    asyncio.run(run())


def test_times_over_a_minute_can_be_given_in_seconds():
    assert format_to_ms("90") == 90_000
    assert format_to_ms("1:20") == 80_000
    assert format_to_ms("nonsense") == 0
