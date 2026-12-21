# SPDX-License-Identifier: AGPL-3.0-or-later
"""Roles handed out automatically (reaction roles, verification, autorole,
sticky roles) must not carry moderation/admin power, and a Manage Roles user
can't wire up a role ranked above their own."""
from __future__ import annotations

from types import SimpleNamespace

from core.roles import (DANGEROUS_PERMISSIONS, auto_grant_problem, cached_role_problem,
                        configure_grant_problem, dangerous_permissions)


def role(name="Gamer", position=5, permissions=0, managed=False, default=False):
    return SimpleNamespace(name=name, position=position, permissions=SimpleNamespace(value=permissions),
                           managed=managed, is_default=lambda: default)


BOT = SimpleNamespace(top_role=SimpleNamespace(position=20))


def test_plain_roles_are_fine():
    assert auto_grant_problem(role(permissions=0x400 | 0x800), BOT) is None  # view channel + send messages


def test_dangerous_permissions_are_refused_by_name():
    problem = auto_grant_problem(role(name="Mods", permissions=DANGEROUS_PERMISSIONS["Ban Members"]), BOT)
    assert problem and "Ban Members" in problem
    assert "Administrator" in auto_grant_problem(role(permissions=0x8), BOT)
    assert dangerous_permissions("not a number") == []


def test_bot_hierarchy_managed_and_everyone():
    assert "at or above Reedmuhn" in auto_grant_problem(role(position=20), BOT)
    assert "managed" in auto_grant_problem(role(managed=True), BOT)
    assert "@everyone" in auto_grant_problem(role(default=True), BOT)


def test_configuring_needs_the_role_below_your_own_unless_owner():
    guild = SimpleNamespace(owner_id=1)
    helper = SimpleNamespace(id=2, guild=guild, top_role=SimpleNamespace(position=5))
    owner = SimpleNamespace(id=1, guild=guild, top_role=SimpleNamespace(position=1))
    assert "your highest role" in configure_grant_problem(role(position=5), helper, BOT)
    assert configure_grant_problem(role(position=4), helper, BOT) is None
    assert configure_grant_problem(role(position=10), owner, BOT) is None


def test_dashboard_cached_rows():
    assert cached_role_problem(1, (1, "everyone", 0, 0, False))
    assert cached_role_problem(1, (5, "Bots", 3, 0, True))
    assert "Manage Roles" in cached_role_problem(1, (6, "Staff", 3, 1 << 28, False))
    assert cached_role_problem(1, (7, "Gamer", 3, 0x400, False)) is None
