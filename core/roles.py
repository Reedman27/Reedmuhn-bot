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


def staff_role_ids(db, guild_id: int) -> set[int]:
    """Roles that carry power inside Reedmuhn itself: Bot Manager roles (they
    pass every permission check on the bot's commands) and Anti-Nuke moderator
    roles (their bans aren't counted). Discord shows no permission on them, so
    the permission check alone would let a reaction role hand them out."""
    if db is None:
        return set()
    return set(db.list_bot_manager_roles(guild_id)) | set(db.list_antinuke_mod_roles(guild_id))


STAFF_ROLE_PROBLEM = (
    "@{name} is a Bot Manager or Anti-Nuke moderator role, so it gives power over Reedmuhn. "
    "Give it to people by hand instead."
)


def auto_grant_problem(role, bot_member=None, db=None) -> str | None:
    """Why the bot should not give this role out automatically, or None.
    Pass ``db`` so roles that are powerful only inside Reedmuhn are caught too.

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
    guild_id = getattr(getattr(role, "guild", None), "id", None)
    if db is not None and guild_id is not None and role.id in staff_role_ids(db, guild_id):
        return STAFF_ROLE_PROBLEM.format(name=name)
    return None


def configure_grant_problem(role, actor, bot_member=None, db=None) -> str | None:
    """Like :func:`auto_grant_problem`, plus the check Discord's own UI does
    when someone gives out a role: it must be below their highest role
    (unless they own the server)."""
    problem = auto_grant_problem(role, bot_member, db)
    if problem:
        return problem
    guild = getattr(actor, "guild", None)
    if actor is not None and getattr(guild, "owner_id", None) != actor.id:
        if getattr(role, "position", 0) >= actor.top_role.position:
            return f"@{getattr(role, 'name', 'that role')} is at or above your highest role, so you can't give it out."
    return None


def cached_role_problem(guild_id: int, role_row, staff_roles=()) -> str | None:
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
    if role_id in staff_roles:
        return STAFF_ROLE_PROBLEM.format(name=name)
    return None
