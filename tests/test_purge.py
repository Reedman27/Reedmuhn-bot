# SPDX-License-Identifier: AGPL-3.0-or-later
"""core/purge.py: the shared purge behind /moderation purge and the
dashboard queue. Latest-N, after-a-message, member filter, the 14-day bulk
delete limit and message-link parsing."""
from __future__ import annotations

import asyncio
import datetime
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from core import purge  # noqa: E402

NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.timezone.utc)
CHANNEL_ID = 500


class FakeMessage:
    def __init__(self, channel, mid, author, age_days=0):
        self.channel, self.id, self.author = channel, mid, author
        self.created_at = NOW - datetime.timedelta(days=age_days)

    async def delete(self, reason=None):
        if self.id in self.channel.forbidden:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "no")
        self.channel.single_deleted.append(self.id)
        self.channel.messages.remove(self)


class FakeChannel:
    id = CHANNEL_ID

    def __init__(self):
        self.messages: list[FakeMessage] = []  # oldest first
        self.bulk_calls: list[list[int]] = []
        self.single_deleted: list[int] = []
        self.forbidden: set[int] = set()

    def add(self, author, age_days=0):
        message = FakeMessage(self, 1000 + len(self.messages), author, age_days)
        self.messages.append(message)
        return message

    def history(self, limit=100, after=None, oldest_first=None):
        items = list(self.messages)
        if after is not None:
            items = [m for m in items if m.id > after.id]
        else:
            items.reverse()  # newest first, like Discord
        items = items[:limit] if limit is not None else items

        async def gen():
            for item in items:
                yield item
        return gen()

    async def delete_messages(self, messages, reason=None):
        self.bulk_calls.append([m.id for m in messages])
        for message in messages:
            self.messages.remove(message)




def author(uid, name):
    class Author:
        id = uid

        def __str__(self):
            return name
    return Author()


A, B = author(1, "alice"), author(2, "bob")


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr(discord.utils, "utcnow", lambda: NOW)


def run(coro):
    return asyncio.run(coro)


def test_latest_n_deletes_the_newest():
    ch = FakeChannel()
    msgs = [ch.add(A) for _ in range(5)]
    result = run(purge.purge_messages(ch, 3))
    assert result.deleted == 3
    assert [m.id for m in ch.messages] == [msgs[0].id, msgs[1].id]


def test_after_deletes_only_newer_messages_and_keeps_the_anchor():
    ch = FakeChannel()
    msgs = [ch.add(A if i % 2 else B) for i in range(6)]
    anchor = msgs[2]
    result = run(purge.purge_messages(ch, 1000, after=anchor.id))
    assert result.deleted == 3
    assert [m.id for m in ch.messages] == [m.id for m in msgs[:3]]  # anchor and older stay


def test_after_with_amount_and_member_filter():
    ch = FakeChannel()
    anchor = ch.add(A)
    later = [ch.add(A), ch.add(B), ch.add(A), ch.add(A)]
    result = run(purge.purge_messages(ch, 2, user_id=A.id, after=anchor.id))
    # The two OLDEST of alice's messages after the anchor, bob's untouched.
    assert result.deleted == 2 and result.by_author == {A.id: 2}
    assert [m.id for m in ch.messages] == [anchor.id, later[1].id, later[3].id]


def test_member_filter_counts_matches_and_stops_at_the_scan_limit(monkeypatch):
    monkeypatch.setattr(purge, "SCAN_LIMIT", 10)
    ch = FakeChannel()
    ch.add(A)  # 11th from the top: past the scan limit
    for _ in range(10):
        ch.add(B)
    result = run(purge.purge_messages(ch, 5, user_id=A.id))
    assert result.deleted == 0 and result.scanned == 10 and result.hit_scan_limit


def test_old_messages_are_deleted_one_by_one_and_failures_counted():
    ch = FakeChannel()
    old = ch.add(A, age_days=20)
    locked = ch.add(A, age_days=30)
    fresh = [ch.add(B) for _ in range(3)]
    ch.forbidden.add(locked.id)
    result = run(purge.purge_messages(ch, 10))
    assert ch.bulk_calls == [[m.id for m in reversed(fresh)]]
    assert ch.single_deleted == [old.id]
    assert result.deleted == 4 and result.failed == 1


def test_bulk_delete_is_chunked_at_100():
    ch = FakeChannel()
    for _ in range(250):
        ch.add(A)
    result = run(purge.purge_messages(ch, 250))
    assert result.deleted == 250 and [len(c) for c in ch.bulk_calls] == [100, 100, 50]


def test_breakdown_by_name_and_lines():
    ch = FakeChannel()
    for who in (A, A, B):
        ch.add(who)
    result = run(purge.purge_messages(ch, 10))
    assert result.breakdown_by_name() == {"alice": 2, "bob": 1}
    assert result.breakdown_lines()[0] == "• alice — 2"


@pytest.mark.parametrize("text,expected", [
    ("123456789012345678", (123456789012345678, None)),
    (f"https://discord.com/channels/1/{CHANNEL_ID}/123456789012345678", (123456789012345678, None)),
    (f"<https://canary.discord.com/channels/1/{CHANNEL_ID}/123456789012345678>", (123456789012345678, None)),
])
def test_message_references_are_parsed(text, expected):
    assert purge.parse_message_reference(text, CHANNEL_ID) == expected


def test_bad_references_are_explained():
    _id, error = purge.parse_message_reference("https://discord.com/channels/1/999/123456789012345678", CHANNEL_ID)
    assert "different channel" in error
    _id, error = purge.parse_message_reference("hello", CHANNEL_ID)
    assert "isn't a message ID" in error


def test_dashboard_purge_queue_uses_the_shared_helper():
    """The dashboard's queued purge runs core/purge.py too, and records the
    count and per-member breakdown."""
    from cogs.dashboard import dashboardmoderation as dm
    ch = FakeChannel()
    ch.guild = SimpleNamespace(id=1)
    for who in (A, B, A):
        ch.add(who)
    completed = []

    class DB:
        def claim_purge_requests(self, limit):
            return [(7, 1, CHANNEL_ID, A.id, 2, "spam", 0)]

        def complete_purge_request(self, request_id, error=None, deleted_count=None, breakdown=None):
            completed.append((request_id, error, deleted_count, breakdown))

    cog = object.__new__(dm.DashboardModeration)
    cog.bot = SimpleNamespace(db=DB())

    async def channel(_gid, _cid):
        return ch, None
    cog._channel = channel
    run(dm.DashboardModeration.poll_purge_requests.coro(cog))
    assert completed == [(7, None, 2, {"alice": 2})]


class _Interaction:
    def __init__(self, channel):
        self.channel = channel
        self.guild = SimpleNamespace(me=object())
        self.user = SimpleNamespace(mention="<@9>")
        self.sent, self.followups, self.deferred = [], [], False

        async def send_message(text, **kw):
            self.sent.append(text)

        async def defer(**kw):
            self.deferred = True

        async def followup_send(text, **kw):
            self.followups.append(text)

        self.response = SimpleNamespace(send_message=send_message, defer=defer)
        self.followup = SimpleNamespace(send=followup_send)


def _slash_channel(monkeypatch):
    from cogs.moderation import moderation as mod
    ch = FakeChannel()
    ch.mention = "#general"
    ch.permissions_for = lambda me: SimpleNamespace(manage_messages=True, read_message_history=True)

    async def fetch_message(mid):
        for m in ch.messages:
            if m.id == mid:
                m.jump_url = f"https://discord.com/channels/1/{CHANNEL_ID}/{mid}"
                return m
        raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")
    ch.fetch_message = fetch_message
    monkeypatch.setattr(mod, "PURGEABLE_CHANNELS", (FakeChannel,))
    cog = object.__new__(mod.Moderation)
    cog.bot = SimpleNamespace(get_cog=lambda name: None)
    return mod, cog, ch


def test_slash_purge_needs_an_amount_or_a_message(monkeypatch):
    mod, cog, ch = _slash_channel(monkeypatch)
    it = _Interaction(ch)
    run(mod.Moderation.purge.callback(cog, it))
    assert "amount" in it.sent[0] and not it.deferred


def test_slash_purge_after_a_link(monkeypatch):
    mod, cog, ch = _slash_channel(monkeypatch)
    anchor = ch.add(A)
    for _ in range(4):
        ch.add(B)
    it = _Interaction(ch)
    link = f"https://discord.com/channels/1/{CHANNEL_ID}/{anchor.id}"
    run(mod.Moderation.purge.callback(cog, it, None, link))
    assert it.deferred and "Deleted **4** messages" in it.followups[0] and "after [that message]" in it.followups[0]
    assert [m.id for m in ch.messages] == [anchor.id]


def test_slash_purge_unknown_message(monkeypatch):
    mod, cog, ch = _slash_channel(monkeypatch)
    ch.add(A)
    it = _Interaction(ch)
    run(mod.Moderation.purge.callback(cog, it, None, "123456789012345678"))
    assert "couldn't find that message" in it.followups[0] and len(ch.messages) == 1


def test_outage_mid_purge_stops_and_keeps_the_count():
    """A 503 part way through stops the purge (no automatic retry) but the
    messages already deleted are still counted and reported."""
    ch = FakeChannel()
    for _ in range(150):
        ch.add(A)
    calls = {"n": 0}
    real = ch.delete_messages

    async def flaky(messages, reason=None):
        calls["n"] += 1
        if calls["n"] == 2:
            raise discord.HTTPException(SimpleNamespace(status=503, reason="Service Unavailable"), "down")
        await real(messages, reason=reason)

    ch.delete_messages = flaky
    result = run(purge.purge_messages(ch, 150))
    assert result.deleted == 100 and result.interrupted and "503" in result.interrupted
