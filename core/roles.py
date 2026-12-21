# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which roles is it safe for the bot to hand out automatically?

Reaction roles, the verification button, the autorole and sticky roles all
give roles to people without a human approving each one. The bot is
usually invited with Administrator, so Discord will let it give out almost
any role below its own. These helpers stop those features from handing out
a role that carries moderation or admin power, and stop a Manage Roles user
from wiring up a role ranked above their own (which Discord's own UI would
refuse to let them give out).

This module deliberately doesn't import discord.py: the dashboard process
imports it too, and works with raw permission numbers from the bot_roles
cache.
"""
from __future__ import annotations

# Permission bits (from Discord's API docs) that make a role dangerous to
# give out automatically. Label -> bit.
DANGEROUS_PERMISSIONS = {
    "Administrator": 1 << 3,
    "Manage Server": 1 << 5,
    "Manage Roles": 1 << 28,
    "Manage Channels": 1 << 4,
    "Manage Webhooks": 1 << 29,
    "Ban Members": 1 << 2,
    "Kick Members": 1 << 1,
    "Timeout Members": 1 << 40,
    "Manage Messages": 1 << 13,
    "Mention @everyone": 1 << 17,
}


def dangerous_permissions(permission_value) -> list[str]:
    """Labels of the dangerous permissions in a role's permission number."""
    try:
        value = int(permission_value or 0)
    except (TypeError, ValueError):
        return []
    return [label for label, bit in DANGEROUS_PERMISSIONS.items() if value & bit]


def _role_permission_value(role) -> int:
    perms = getattr(role, "permissions", None)
    return int(getattr(perms, "value", perms) or 0)


def auto_grant_problem(role, bot_member=None) -> str | None:
    """Why the bot should not give this role out automatically, or None.

    Checked when a feature is configured *and* again each time the role is
    given, so a role that later gains a dangerous permission stops being
    handed out.
    """
    name = getattr(role, "name", "that role")
    if getattr(role, "is_default", lambda: False)():
        return "@everyone can't be given out."
    if getattr(role, "managed", False):
        return f"@{name} is managed by an integration or bot, so nobody can give it out."
    if bot_member is not None and getattr(role, "position", 0) >= bot_member.top_role.position:
        return f"@{name} is at or above Reedmuhn's highest role. Move Reedmuhn's role above it in Server Settings > Roles."
    risky = dangerous_permissions(_role_permission_value(role))
    if risky:
        return (
            f"@{name} has {', '.join(risky)}, which is too powerful to hand out automatically. "
            "Give it to people by hand instead."
        )
    return None


def configure_grant_problem(role, actor, bot_member=None) -> str | None:
    """Like :func:`auto_grant_problem`, plus the check Discord's own UI does
    when someone gives out a role: it must be below their highest role
    (unless they own the server)."""
    problem = auto_grant_problem(role, bot_member)
    if problem:
        return problem
    guild = getattr(actor, "guild", None)
    if actor is not None and getattr(guild, "owner_id", None) != actor.id:
        if getattr(role, "position", 0) >= actor.top_role.position:
            return f"@{getattr(role, 'name', 'that role')} is at or above your highest role, so you can't give it out."
    return None


def cached_role_problem(guild_id: int, role_row) -> str | None:
    """Dashboard version of :func:`auto_grant_problem`, for a row from
    ``Db.list_bot_roles_full`` ``(role_id, name, position, permissions, managed)``.
    The bot's own position isn't cached, so that check stays bot-side."""
    role_id, name, _position, permissions, managed = role_row
    if role_id == guild_id:
        return "@everyone can't be given out."
    if managed:
        return f"@{name} is managed by an integration or bot, so nobody can give it out."
    risky = dangerous_permissions(permissions)
    if risky:
        return f"@{name} has {', '.join(risky)}, which is too powerful to hand out automatically."
    return None
