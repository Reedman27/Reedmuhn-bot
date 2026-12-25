# SPDX-License-Identifier: AGPL-3.0-or-later
"""Discord length limits, reward-role safety, default pings and feed cursors."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import discord
import pytest

from cogs.fun import extras
from cogs.notifications import youtube as yt
from core import utils
from core.db import Db

G, USER, ROLE = 1, 101, 555
ADMIN = 1 << 3


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "bot.db"))


@pytest.mark.parametrize("limit,sep", [(1900, "\n"), (4000, "\n"), (1024, ", ")])
def test_fit_lines_never_exceeds_the_limit(limit, sep):
    lines = [f"<@&{10**18 + n}> " + "x" * (n % 90) for n in range(400)]
    text = utils.fit_lines(lines, limit, sep)
    assert len(text) <= limit
    shown = text.split(sep)
    assert shown[-1] == f"…and {400 - (len(shown) - 1)} more"
    assert utils.fit_lines(["a", "b"], limit, sep) == f"a{sep}b"
    assert len(utils.fit_lines(["y" * 6000], limit, sep)) <= limit


def test_text_pages_keeps_every_line():
    pages = utils.text_pages([f"rule {n} " + "z" * 200 for n in range(60)], 4000)
    assert all(len(p) <= 4000 for p in pages)
    assert len("\n".join(pages).splitlines()) == 60
    assert len(utils.text_pages(["q" * 9000], 4000)[0]) == 4000


class _Member:
    def __init__(self, role):
        self.id, self.roles, self.added = USER, [], []
        self.guild = SimpleNamespace(id=G, get_role=lambda r: role, get_member=lambda u: self)

    async def add_roles(self, *roles, reason=None):
        self.added += roles


@pytest.mark.parametrize("permissions,given", [(0, 1), (ADMIN, 0)])
def test_rewards_never_hand_out_powerful_roles(db, permissions, given):
    role = SimpleNamespace(id=ROLE, name="r", position=1, managed=False, permissions=SimpleNamespace(value=permissions))
    member = _Member(role)
    assert asyncio.run(utils.grant_role_reward(db, member, role, "x", "invite")) is bool(given)
    assert len(member.added) == given

    member = _Member(role)
    db.set_extras_level_role(G, 5, ROLE)
    asyncio.run(extras.Extras._apply_level_role_rewards(SimpleNamespace(db=db), member, 5))
    assert len(member.added) == given

    # Already waiting in a retry queue when the role became powerful.
    bot = SimpleNamespace(get_guild=lambda g: member.guild)
    for queue, retry in ((lambda: db.queue_role_reward(G, USER, ROLE, "level", "x", next_attempt_at=0, error=""),
                          utils.retry_pending_role_rewards),
                         (lambda: db.queue_role_op(G, USER, ROLE, "add", "x", next_attempt_at=0, error=""),
                          utils.retry_pending_role_ops)):
        member.added.clear()
        queue()
        asyncio.run(retry(bot, db))
        assert len(member.added) == given
    assert not db.list_due_role_rewards(2**40, 5) and not db.list_due_role_ops(2**40, 5)


def test_bot_does_not_ping_everyone_or_roles_by_default(tmp_path, monkeypatch):
    import bot as bot_module

    monkeypatch.setenv("DB_PATH", str(tmp_path / "bot.db"))
    default = bot_module.MyBot().allowed_mentions
    assert default.to_dict()["parse"] == ["users"]
    # Messages that only name users used to leave @everyone allowed.
    merged = default.merge(discord.AllowedMentions(users=[discord.Object(id=USER)]))
    assert "everyone" not in merged.to_dict()["parse"] and "roles" not in merged.to_dict()["parse"]


def _rss(*ids):
    return ("<rss version='2.0'><channel><title>t</title>" + "".join(
        f"<item><guid isPermaLink='false'>{i}</guid><title>post {i}</title></item>" for i in ids) + "</channel></rss>").encode()


def test_deleted_rss_post_does_not_repost_old_ones(db, monkeypatch):
    db.conn.execute("INSERT INTO extras_feeds(guild_id,url,channel_id,last_id) VALUES(?,?,?,'')", (G, "u", 9))
    sent, feed, fail = [], [], []

    async def fetch(_url):
        return _rss(*feed)

    async def send(text, **kw):
        assert kw["allowed_mentions"].everyone is False  # a feed can't ping
        if fail:
            raise discord.HTTPException(SimpleNamespace(status=503, reason="down"), "down")
        sent.append(text)

    monkeypatch.setattr(extras, "fetch_feed_bytes", fetch)
    channel = SimpleNamespace(send=send)
    cog = SimpleNamespace(db=db, bot=SimpleNamespace(get_guild=lambda g: SimpleNamespace(get_channel=lambda c: channel)))

    def poll(*ids):
        sent.clear()
        feed[:] = ids
        asyncio.run(extras.Extras._poll_feeds(cog))
        return list(sent)

    assert poll(3, 2, 1) == []                      # first check: baseline only
    assert poll(2, 1) == []                         # newest deleted: nothing is new
    assert poll(5, 4, 2, 1) == ["📰 **post 4**", "📰 **post 5**"]
    fail.append(1)
    assert poll(6, 5, 4) == []
    fail.clear()
    assert poll(6, 5, 4) == ["📰 **post 6**"]       # failed delivery is retried


def test_deleted_video_does_not_reannounce_old_ones():
    def feed(*ids):
        return ("<feed xmlns='http://www.w3.org/2005/Atom' xmlns:yt='http://www.youtube.com/xml/schemas/2015'>" + "".join(
            f"<entry><id>yt:video:{i}</id><yt:videoId>{i}</yt:videoId><title>{i}</title>"
            f"<link rel='alternate' href='https://www.youtube.com/watch?v={i}'/><author><name>a</name></author></entry>"
            for i in ids) + "</feed>")

    seen = set(yt.feed_video_ids(feed("c", "b", "a")))
    assert seen == {"a", "b", "c"}
    assert yt.extract_new_videos(feed("b", "a"), "c", seen=seen) == []
    assert [v[0] for v in yt.extract_new_videos(feed("d", "b", "a"), "c", seen=seen)] == ["d"]
