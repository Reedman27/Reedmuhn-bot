# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard jobs that run through the scheduler report what happened:
done, partly done, failed (with the reason), or retrying. A handler that
can't succeed is not retried, and a posted menu is never posted twice."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from core import scheduler  # noqa: E402
from core.db import Db  # noqa: E402


@pytest.fixture()
def db(tmp_path):
    return Db(str(tmp_path / "bot.db"))


def run_once(db, bot, monkeypatch):
    """Run one pass of scheduler.run_loop."""
    async def no_wait():
        return None

    class OneShotBot(SimpleNamespace):
        def __init__(self, inner):
            super().__init__(**vars(inner))
            self._closed = False

        async def wait_until_ready(self):
            return None

        def is_closed(self):
            done, self._closed = self._closed, True
            return done

    monkeypatch.setattr(scheduler, "_sleep_until_due_or_woken", no_wait)
    asyncio.run(scheduler.run_loop(OneShotBot(bot), db))


def events(db):
    return db.conn.execute("SELECT event_name FROM scheduled_events").fetchall()


def test_refused_job_fails_with_the_reason_and_is_not_retried(db, monkeypatch):
    async def refuse(bot, db_, event_id, name, gid, data):
        raise scheduler.JobRefused("That role no longer exists.")

    monkeypatch.setattr(scheduler, "_process_event", refuse)
    job = db.queue_dashboard_job("add_reaction_role", 1, "reaction_role", "x", {})
    run_once(db, SimpleNamespace(), monkeypatch)
    assert db.get_dashboard_job(1, job)["status"] == "failed"
    assert db.get_dashboard_job(1, job)["detail"] == "That role no longer exists."
    assert events(db) == []


def test_completed_and_partial_outcomes(db, monkeypatch):
    outcomes = iter(["Posted.", ("partial", "🎮 couldn't be added")])

    async def ok(bot, db_, event_id, name, gid, data):
        return next(outcomes)

    monkeypatch.setattr(scheduler, "_process_event", ok)
    a = db.queue_dashboard_job("x", 1, "k", "a", {})
    b = db.queue_dashboard_job("x", 1, "k", "b", {})
    run_once(db, SimpleNamespace(), monkeypatch)
    assert (db.get_dashboard_job(1, a)["status"], db.get_dashboard_job(1, a)["detail"]) == ("completed", "Posted.")
    assert db.get_dashboard_job(1, b)["status"] == "partial"


def test_transient_failure_is_retried_and_shown_as_retrying(db, monkeypatch):
    async def boom(bot, db_, event_id, name, gid, data):
        raise asyncio.TimeoutError()

    monkeypatch.setattr(scheduler, "_process_event", boom)
    job = db.queue_dashboard_job("x", 1, "k", "a", {})
    run_once(db, SimpleNamespace(), monkeypatch)
    assert db.get_dashboard_job(1, job)["status"] == "retrying"
    assert len(events(db)) == 1  # kept for the retry


class FakeMessage:
    def __init__(self, bad_emoji):
        self.bad, self.reacted, self.jump_url, self.id = bad_emoji, [], "https://discord.com/x", 555

    async def add_reaction(self, emoji):
        if emoji == self.bad:
            raise discord.HTTPException(SimpleNamespace(status=400, reason="Bad"), "Unknown Emoji")
        self.reacted.append(emoji)


def test_menu_with_one_bad_emoji_is_posted_once_and_reported_partial(db, monkeypatch):
    sent = []
    role = lambda rid: SimpleNamespace(id=rid, name=f"r{rid}", position=1, managed=False, is_default=lambda: False,
                                       permissions=SimpleNamespace(value=0))
    class FakeText(discord.TextChannel):  # class attributes override the parent's slots
        id, name = 2, "roles"

        def permissions_for(self, member):
            return SimpleNamespace(send_messages=True, embed_links=True, add_reactions=True)

        async def send(self, **kwargs):
            sent.append(kwargs)
            return FakeMessage("🎮")

    channel = object.__new__(FakeText)
    guild = SimpleNamespace(get_channel=lambda cid: channel, get_role=role,
                            me=SimpleNamespace(top_role=SimpleNamespace(position=10)))
    bot = SimpleNamespace(get_guild=lambda gid: guild)
    status, detail = asyncio.run(scheduler._handle_create_reaction_role_menu(
        bot, db, 1, {"channel_id": 2, "items": [{"emoji": "😀", "role_id": 11}, {"emoji": "🎮", "role_id": 12}]}))
    assert status == "partial" and "🎮" in detail and len(sent) == 1
    assert [row[0] for row in db.conn.execute("SELECT role_id FROM reaction_roles")] == [11]


def test_malformed_event_data_does_not_stop_the_loop(db, monkeypatch):
    """A row with broken JSON goes through the failure policy; the events
    after it still run (it used to raise out of run_loop and stop every
    unban and reminder)."""
    seen = []

    async def ok(bot, db_, event_id, name, gid, data):
        seen.append(name)

    monkeypatch.setattr(scheduler, "_process_event", ok)
    db.conn.execute("INSERT INTO scheduled_events (event_name, guild_id, run_at, data) VALUES ('bad', 1, 0, '{nope')")
    db.conn.commit()
    db.insert_scheduled_event("good", 1, 0, {})
    run_once(db, SimpleNamespace(), monkeypatch)
    assert seen == ["good"]


def _rank_guild(requester_top):
    gamer = SimpleNamespace(id=50, name="Senior", position=8, managed=False, is_default=lambda: False,
                            permissions=SimpleNamespace(value=0))
    me = SimpleNamespace(top_role=SimpleNamespace(position=20))
    asker = SimpleNamespace(id=7, display_name="Helper", top_role=SimpleNamespace(position=requester_top),
                            guild_permissions=SimpleNamespace(administrator=False), roles=[], _roles=[])
    guild = SimpleNamespace(id=1, owner_id=999, me=me, get_role=lambda rid: gamer if rid == 50 else None,
                            get_member=lambda uid: asker if uid == 7 else None)
    asker.guild = guild
    return guild


def test_dashboard_user_cannot_hand_out_a_role_above_their_own(db):
    """Discord's rule for giving roles applies to the dashboard user who
    asked, not just the bot."""
    low = _rank_guild(requester_top=3)
    problem = asyncio.run(scheduler._requester_role_problem(db, low, {"requested_by": 7}, low.get_role(50)))
    assert problem and "at or above your highest role" in problem
    high = _rank_guild(requester_top=10)
    assert asyncio.run(scheduler._requester_role_problem(db, high, {"requested_by": 7}, high.get_role(50))) is None
    # The development password login and rows queued before this was recorded.
    assert asyncio.run(scheduler._requester_role_problem(db, low, {"requested_by": 0}, low.get_role(50))) is None
    assert asyncio.run(scheduler._requester_role_problem(db, low, {}, low.get_role(50))) is None
