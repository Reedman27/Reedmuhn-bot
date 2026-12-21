# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who asked? Checking the person behind a dashboard action.

The dashboard has no Discord connection, so it queues moderation work in
SQLite and the bot carries it out (see docs/ARCHITECTURE.md). Discord's API
only checks the *bot's* permissions and role position, never the person who
asked. Slash commands add that second check themselves (``can_moderate`` and
``manager_or_permission`` in core/utils.py). Queued dashboard actions used to
skip it, so a dashboard user could ban someone ranked above them, or act
with no Discord moderation permission at all.

Every queued moderation request now records ``requested_by`` (the signed-in
user's Discord ID), and the bot calls :func:`check_requester` right before
acting, using the person's *current* roles in the server.

Special values of ``requested_by``:

* ``None``: a row queued before this check existed. It is refused (fail
  closed) and the user is asked to submit it again.
* ``LOCAL_OPERATOR_ID`` (0): the development-only password login, used only
  when Discord OAuth is not configured. That person is the operator of the
  whole instance, so there is no Discord identity to check.
"""
from __future__ import annotations

LOCAL_OPERATOR_ID = 0

# Discord permission each dashboard moderation action needs, matching the
# gates on the equivalent slash commands in cogs/moderation/moderation.py.
MOD_ACTION_PERMISSION = {
    "ban": "ban_members",
    "tempban": "ban_members",
    "unban": "ban_members",
    "kick": "kick_members",
    "timeout": "moderate_members",
    "untimeout": "moderate_members",
    "mute_role": "moderate_members",
    "unmute_role": "moderate_members",
}

PERMISSION_LABELS = {
    "ban_members": "Ban Members",
    "kick_members": "Kick Members",
    "moderate_members": "Timeout Members",
    "manage_messages": "Manage Messages",
    "manage_channels": "Manage Channels",
    "manage_guild": "Manage Server",
    "manage_roles": "Manage Roles",
    "administrator": "Administrator",
}

LEGACY_REQUEST_ERROR = (
    "Not applied: this was queued before Reedmuhn started checking who asked for dashboard actions. "
    "Please submit it again."
)


def permission_label(permission: str) -> str:
    return PERMISSION_LABELS.get(permission, permission.replace("_", " ").title())


def requester_id_from_identity(identity_user_id) -> int | None:
    """Turn the dashboard's ``_current_identity()`` user ID into the value
    stored as ``requested_by``. ``"local"`` is the development password login."""
    if identity_user_id == "local":
        return LOCAL_OPERATOR_ID
    try:
        value = int(identity_user_id)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def has_bot_permission(member, permission: str | None, manager_role_ids) -> bool:
    """The rule slash commands use (``manager_or_permission``): Discord
    Administrator, or the named Discord permission, or one of the server's
    configured Bot Manager roles. ``permission=None`` means "no specific
    permission needed"."""
    perms = getattr(member, "guild_permissions", None)
    if getattr(perms, "administrator", False):
        return True
    if permission is None or getattr(perms, permission, False):
        return True
    configured = set(manager_role_ids or ())
    if not configured:
        return False
    return bool(configured.intersection(getattr(member, "_roles", []) or [])) or any(
        role.id in configured for role in getattr(member, "roles", []) or []
    )


async def resolve_member(guild, user_id: int):
    """The guild member for ``user_id``, or None if they are not in the server."""
    import discord

    member = guild.get_member(user_id)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(user_id)
    except discord.NotFound:
        return None


async def check_requester(db, guild, requested_by, permission: str | None, target=None, verb: str = "do that to"):
    """Return ``(requester_member_or_None, error_or_None)``.

    ``error`` is a sentence for the dashboard user when the action must not
    run. ``target`` is the discord.Member being acted on, if any, for the role
    hierarchy check. Other Discord errors (rate limits, outages) propagate to
    the caller, whose retry logic already handles them.
    """
    from core.utils import can_moderate

    if requested_by is None:
        return None, LEGACY_REQUEST_ERROR
    if int(requested_by) == LOCAL_OPERATOR_ID:
        return None, None
    member = await resolve_member(guild, int(requested_by))
    if member is None:
        return None, "Not applied: the dashboard user who asked for this is no longer a member of this server."
    if member.id == guild.owner_id:
        return member, None
    if not has_bot_permission(member, permission, db.list_bot_manager_roles(guild.id)):
        return member, (
            f"Not applied: {member.display_name} needs the {permission_label(permission)} permission "
            "(or a Bot Manager role) in Discord to do this from the dashboard."
        )
    if target is not None and not can_moderate(member, target):
        if member.id == target.id:
            return member, "Not applied: you can't do this to yourself."
        return member, (
            f"Not applied: {target.display_name}'s highest role is equal to or above "
            f"{member.display_name}'s, so {member.display_name} can't {verb} them."
        )
    return member, None
