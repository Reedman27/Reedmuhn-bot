# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dashboard moderation actions check the person who asked, not just the bot.

Discord's API only checks the bot's permissions and role position. These
tests pin the second check (core/requester.py) that the bot now runs on
every queued dashboard ban/kick/timeout/mute/purge before acting.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from cogs.dashboard.dashboardmoderation import DashboardModeration  # noqa: E402
from core.db import Db  # noqa: E402
from core.requester import LEGACY_REQUEST_ERROR, LOCAL_OPERATOR_ID, check_requester  # noqa: E402

OWNER, MOD, HELPER, ADMIN, TARGET, NEWBIE = 1, 2, 3, 4, 5, 6


class Role:
    def __init__(self, rid, position):
        self.id, self.position = rid, position

    def __lt__(self, other):
        return self.position < other.position

    def __gt__(self, other):
        return self.position > other.position

    def __ge__(self, other):
        return self.position >= other.position


ROLES = {"bot": Role(100, 50), "admin": Role(101, 40), "mod": Role(102, 30), "manager": Role(103, 25),
         "member": Role(104, 10), "everyone": Role(1, 0)}


def member(uid, role, **perms):
    r = ROLES[role]
    return SimpleNamespace(
        id=uid, display_name=f"user{uid}", top_role=r, roles=[ROLES["everyone"], r], _roles=[r.id],
        guild_permissions=SimpleNamespace(**{"administrator": False, **perms}),
    )


class FakeGuild:
    def __init__(self):
        self.id, self.owner_id = 10, OWNER
        self.members = {
            OWNER: member(OWNER, "member"),
            MOD: member(MOD, "mod", ban_members=True, kick_members=True, moderate_members=True),
            HELPER: member(HELPER, "manager"),  # no Discord perms, but a Bot Manager role
            ADMIN: member(ADMIN, "admin", administrator=True),
            TARGET: member(TARGET, "member"),
            NEWBIE: member(NEWBIE, "member"),  # no permissions at all
        }
        self.me = member(999, "bot")
        self.banned = []
        for m in self.members.values():
            m.guild = self

    def get_member(self, uid):
        return self.members.get(uid)

    async def fetch_member(self, uid):
        raise discord.NotFound(SimpleNamespace(status=404, reason="nf"), "unknown member")

    async def ban(self, obj, reason=None, delete_message_seconds=0):
        self.banned.append(obj.id)


class FakeDb:
    def list_bot_manager_roles(self, guild_id):
        return [ROLES["manager"].id]


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize("who,permission,target,ok", [
    (OWNER, "ban_members", ADMIN, True),        # owner outranks everyone
    (MOD, "ban_members", TARGET, True),         # permission + higher role
    (MOD, "ban_members", ADMIN, False),         # target ranks above the moderator
    (NEWBIE, "ban_members", TARGET, False),     # no permission
    (HELPER, "ban_members", TARGET, True),      # Bot Manager role counts, like slash commands
    (ADMIN, "kick_members", MOD, True),         # Administrator implies every permission
    (MOD, "ban_members", MOD, False),           # not yourself
    (NEWBIE, None, TARGET, False),              # escalation: no permission needed, but equal rank
])
def test_check_requester(who, permission, target, ok):
    guild = FakeGuild()
    _m, error = run(check_requester(FakeDb(), guild, who, permission, target=guild.members[target]))
    assert (error is None) is ok, error


def test_unknown_requester_fails_closed_and_local_operator_is_allowed():
    guild = FakeGuild()
    assert run(check_requester(FakeDb(), guild, None, "ban_members"))[1] == LEGACY_REQUEST_ERROR
    assert run(check_requester(FakeDb(), guild, LOCAL_OPERATOR_ID, "ban_members"))[1] is None
    gone = run(check_requester(FakeDb(), guild, 4242, "ban_members"))[1]
    assert "no longer a member" in gone


def make_cog(guild):
    cog = object.__new__(DashboardModeration)
    history, logs = [], []
    cog.bot = SimpleNamespace(
        db=SimpleNamespace(
            cancel_user_events=lambda *a: 0,
            list_bot_manager_roles=lambda gid: [ROLES["manager"].id],
            record_member_history=lambda *a, **kw: history.append(a) or 7,
        ),
        get_guild=lambda gid: guild,
        get_cog=lambda name: None,
    )
    cog._history_calls, cog._logs = history, logs
    return cog


def test_dashboard_ban_of_a_higher_ranked_member_is_refused():
    guild = FakeGuild()
    cog = make_cog(guild)
    error = run(cog._apply_mod_action(guild.id, ADMIN, "ban", None, "nope", requested_by=MOD))
    assert error and "can't ban" in error
    assert guild.banned == []


def test_dashboard_ban_by_someone_without_ban_members_is_refused():
    guild = FakeGuild()
    cog = make_cog(guild)
    error = run(cog._apply_mod_action(guild.id, TARGET, "ban", None, "nope", requested_by=NEWBIE))
    assert error and "Ban Members" in error
    assert guild.banned == []


def test_permitted_dashboard_ban_runs_and_records_the_real_moderator():
    guild = FakeGuild()
    cog = make_cog(guild)
    assert run(cog._apply_mod_action(guild.id, TARGET, "ban", None, "spam", requested_by=MOD)) is None
    assert guild.banned == [TARGET]
    (gid, uid, event, actor, reason, _details), = cog._history_calls
    assert (uid, event, actor) == (TARGET, "ban", MOD)


def test_rows_queued_before_the_check_existed_are_not_applied():
    guild = FakeGuild()
    cog = make_cog(guild)
    assert run(cog._apply_mod_action(guild.id, TARGET, "ban", None, "old", requested_by=None)) == LEGACY_REQUEST_ERROR
    assert guild.banned == []


def test_escalation_needs_rank_but_not_ban_permission():
    guild = FakeGuild()
    cog = make_cog(guild)
    # HELPER (Bot Manager, rank 25) warned TARGET (rank 10): the ban tier applies.
    assert run(cog._apply_mod_action(guild.id, TARGET, "ban", None, "Warnings: 3", requested_by=HELPER,
                                     source="escalation")) is None
    # A warning by someone who doesn't outrank the member must not escalate.
    error = run(cog._apply_mod_action(guild.id, ADMIN, "ban", None, "Warnings: 3", requested_by=HELPER,
                                      source="escalation"))
    assert error and "can't ban" in error
    assert guild.banned == [TARGET]


def test_queue_round_trip_keeps_the_requester_and_upgrades_old_databases(tmp_path):
    path = str(tmp_path / "bot.db")
    db = Db(path)
    rid = db.queue_mod_action(10, TARGET, "kick", None, "r", requested_by=MOD)
    db.queue_purge_request(10, 20, None, 5, "r", requested_by=MOD)
    (row,) = db.claim_mod_actions()
    assert row[0] == rid and row[6:] == (MOD, "dashboard")
    (purge,) = db.claim_purge_requests()
    assert purge[6] == MOD
    db.conn.close()
    # Opening the same file again must not fail on the already-added columns.
    again = Db(path)
    assert again.queue_mod_action(10, TARGET, "kick", None, "r") > rid
    (legacy,) = again.claim_mod_actions()
    assert legacy[6] is None


def test_moderation_queue_confirm_by_someone_ranked_below_the_member_is_refused():
    from cogs.moderation.automod import AutoMod

    guild = FakeGuild()
    resolved = []
    cog = object.__new__(AutoMod)
    cog.bot = SimpleNamespace(
        get_guild=lambda gid: guild,
        db=SimpleNamespace(
            cancel_user_events=lambda *a: 0,
            get_automod_review=lambda gid, rid: {"status": "pending", "user_id": ADMIN, "rule_label": "spam"},
            resolve_automod_review=lambda *a: resolved.append(a) or True,
            list_bot_manager_roles=lambda gid: [],
        ),
    )
    run(cog._apply_queue_decision(1, guild.id, 9, "confirm", NEWBIE))
    assert resolved == []  # stays pending; no punishment


def test_shared_entry_point_returns_the_case_number_and_refuses_the_same_way():
    """/moderation ban|unban|timeout|untimeout call run_mod_action: same
    checks as the dashboard queue, plus the case number for the reply."""
    guild = FakeGuild()
    cog = make_cog(guild)
    error, case = run(cog.run_mod_action(guild.id, TARGET, "ban", None, "spam", requested_by=MOD))
    assert error is None and case == 7
    assert cog._history_calls[-1][3] == MOD  # actor is the person who ran the command
    error, case = run(cog.run_mod_action(guild.id, ADMIN, "ban", None, "nope", requested_by=MOD))
    assert error and "can't ban" in error and case is None


def test_slash_commands_route_through_the_shared_action():
    from cogs.moderation.moderation import Moderation
    calls = []

    class Runner:
        async def run_mod_action(self, *args, **kwargs):
            calls.append((args, kwargs))
            return None, 12

    events = []
    cog = object.__new__(Moderation)
    cog.bot = SimpleNamespace(get_cog=lambda name: Runner() if name == "DashboardModeration" else None)
    interaction = SimpleNamespace(
        guild=SimpleNamespace(id=1), user=SimpleNamespace(id=MOD),
        response=SimpleNamespace(defer=lambda **kw: _record(events, ("defer", kw))),
        edit_original_response=lambda **kw: _record(events, ("edit", kw)),
    )
    user = SimpleNamespace(id=TARGET, mention=f"<@{TARGET}>")
    run(Moderation.ban.callback(cog, interaction, user, "@everyone spam"))
    assert calls[0][0][:3] == (1, TARGET, "ban") and calls[0][1]["source"] == "discord"
    assert calls[0][1]["requested_by"] == MOD
    # Deferred before the (possibly slow) action, so the reply can't expire
    # after the ban already happened.
    assert events[0][0] == "defer"
    kind, kw = events[1]
    assert kind == "edit" and "Case #12" in kw["content"]
    # A reason can't make the bot ping @everyone or a role.
    mentions = kw["allowed_mentions"]
    assert mentions.everyone is False and mentions.roles is False


async def _record(sent, item):
    sent.append(item)
