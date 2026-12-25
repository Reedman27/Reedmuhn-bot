# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small helpers shared across cogs."""
import ast
import operator
import re

from discord import app_commands as _app_commands


class PermissionDenied(_app_commands.CheckFailure):
    """A permission gate said no. ``str(error)`` is a sentence for the user;
    bot.py's error handler shows it instead of "Something went wrong"."""


def manager_or_permission(permission: str):
    """Allow a Discord administrator, a configured Bot Manager role, or the
    command's normal Discord permission. The role is configured per guild in
    the WebUI. This intentionally does not affect AutoMod exemptions.
    """
    from discord import app_commands

    @app_commands.check
    async def predicate(interaction):
        from core.requester import has_bot_permission, permission_label

        member = interaction.user
        if interaction.guild is None or member is None:
            raise PermissionDenied("This command only works in a server.")
        if getattr(member.guild_permissions, "administrator", False):
            return True
        if getattr(member.guild_permissions, permission, False):
            return True
        # Same rule the bot applies to dashboard-queued actions (core/requester.py).
        if has_bot_permission(member, permission, interaction.client.db.list_bot_manager_roles(interaction.guild.id)):
            return True
        raise PermissionDenied(
            f"You need the **{permission_label(permission)}** permission (or one of this server's Bot Manager roles) "
            "to use this command."
        )

    return predicate


def owner_or_administrator():
    """Tighter than manager_or_permission: only the server owner or a
    Discord Administrator - deliberately excludes the configurable Bot
    Manager role tier. Meant for commands whose blast radius is bigger
    than a typical utility/config command (e.g. /say, which lets whoever
    can run it make the bot post arbitrary text in any channel)."""
    from discord import app_commands

    @app_commands.check
    async def predicate(interaction):
        member = interaction.user
        if interaction.guild is None or member is None:
            raise PermissionDenied("This command only works in a server.")
        if interaction.guild.owner_id == member.id:
            return True
        if getattr(member.guild_permissions, "administrator", False):
            return True
        raise PermissionDenied("Only the server owner or someone with **Administrator** can use this command.")

    return predicate



class CommandDisabledError(_app_commands.CheckFailure):
    """Raised when a server administrator disabled an individual command."""


def toggleable(command_name: str | None = None):
    """App-command check for per-guild command toggles. Commands default to enabled."""
    from discord import app_commands

    @app_commands.check
    async def predicate(interaction):
        if interaction.guild is None:
            return True
        name = command_name
        if name is None and interaction.command is not None:
            name = interaction.command.qualified_name
        if name and not interaction.client.db.is_command_enabled(interaction.guild.id, name):
            raise CommandDisabledError(f"/{name} is disabled in this server")
        return True

    return predicate

def can_moderate(actor, target) -> bool:
    """Whether `actor` (a discord.Member) is allowed to take a moderation
    action against `target` (a discord.Member), based on role hierarchy -
    mirroring the check Discord's own client does natively.

    This matters because it's easy to assume the bot's own permission
    checks are enough, but they're not: Discord's REST API only checks the
    BOT's role against the target, not the CALLER's. Without this, a
    moderator with a low role (but the ban_members permission, or a
    configured Bot Manager role) could kick/ban/mute someone with an equal
    or higher role than themselves - including another admin - which
    Discord's own UI would block but the bot's permission decorator alone
    would not.
    """
    if actor.id == target.id:
        return False
    if actor.guild.owner_id == actor.id:
        return True
    return actor.top_role > target.top_role


def own_record_problem(actor, target_id: int) -> str | None:
    """Why ``actor`` may not clear or rewrite this member's moderation record,
    or None. Moderators could otherwise wipe their own warnings and cases, or
    those of someone ranked above them."""
    guild = actor.guild
    if actor.id == guild.owner_id:
        return None
    if actor.id == target_id:
        return None if actor.guild_permissions.administrator else (
            "You can't change your own moderation record. Ask another moderator above you to do it.")
    target = guild.get_member(target_id)
    if target is not None and not can_moderate(actor, target):
        return "You can't change the record of someone with an equal or higher role than you."
    return None


async def on_cooldown(bot, interaction, name: str, seconds: int) -> bool:
    """Claim a per-member cooldown for something that posts, pings or creates
    a channel. If it's still running, tell the member and return True."""
    guild_id = getattr(interaction.guild, "id", 0)
    left = await bot.redis.acquire_cooldown(f"cd:{name}:{guild_id}:{interaction.user.id}", seconds)
    if left <= 0:
        return False
    send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
    await send(f"Slow down a little - try again in {format_duration(int(left))}.", ephemeral=True)
    return True


def removable_roles_for_strip(guild, member, muted_role_id=None) -> list:
    """Roles this member currently holds that a strip-roles mute can safely
    take away and later restore: not @everyone (implicit, can't be
    removed), not managed (booster/integration/bot roles - Discord won't
    let us touch these regardless), not the Muted role itself, and below
    the bot's own top role (anything at or above that the bot couldn't
    remove or re-add either way, so leave it alone rather than fail the
    whole mute over it).
    """
    me = guild.me
    top_position = me.top_role.position if me else None
    return [
        role for role in member.roles
        if role != guild.default_role
        and not role.managed
        and role.id != muted_role_id
        and (top_position is None or role.position < top_position)
    ]


async def restore_stripped_roles(db, guild, member, reason: str) -> None:
    """Adds back whatever roles a strip-roles mute took from this member, if
    any were stored for them. Silently no-ops if nothing was stored, the
    member has left, or every stored role has since been deleted - a
    missing role to restore isn't a failure worth surfacing, unlike failing
    to apply/remove the Muted role itself.
    """
    import discord

    role_ids = db.get_stripped_roles(guild.id, member.id)
    if not role_ids:
        return
    me = guild.me
    top_position = me.top_role.position if me else None
    roles = [guild.get_role(rid) for rid in role_ids]
    # Never hand back a deleted role, a managed/integration role, a role that
    # has since moved above the bot (it couldn't be applied anyway, and doing
    # so would be an unintended privilege grant), or one the member already
    # has - e.g. because sticky roles restored it first on a rejoin.
    roles = [
        r for r in roles
        if r is not None
        and r != guild.default_role
        and not r.managed
        and r not in member.roles
        and (top_position is None or r.position < top_position)
    ]
    # Roles can legitimately disappear while somebody is muted. Treat those
    # as already-restored, but keep any still-existing roles until Discord
    # confirms the add succeeded. This prevents a transient 403/5xx from
    # permanently losing the member's saved roles.
    if not roles:
        db.clear_stripped_roles(guild.id, member.id)
        return
    try:
        await member.add_roles(*roles, reason=reason)
    except (discord.Forbidden, discord.HTTPException):
        return
    db.clear_stripped_roles(guild.id, member.id)


# ---- earned role rewards (level roles, invite milestones) ----
# These are granted once, at the moment they're earned. If Discord refuses the
# grant there is usually no second chance: the member already has the level /
# invite count, so nothing will ever trigger the grant again. Anything that
# fails therefore goes into db.pending_role_rewards and is retried by
# retry_pending_role_rewards() below instead of being logged and forgotten.

ROLE_REWARD_TRANSIENT_DELAY = 60      # 429/5xx - likely to work shortly
ROLE_REWARD_PERMISSION_DELAY = 3600   # hierarchy/permission - needs an admin fix
ROLE_REWARD_MAX_DELAY = 6 * 3600
ROLE_REWARD_MAX_ATTEMPTS = 24         # ~ a day of hourly retries before giving up


def _role_reward_delay(exc, attempts: int) -> int:
    """Backoff for a failed role grant. Permission/hierarchy problems back off
    slowly (they need a human to fix the role order), rate limits and server
    errors retry quickly."""
    import discord

    status = getattr(exc, "status", None)
    base = ROLE_REWARD_TRANSIENT_DELAY
    if isinstance(exc, discord.Forbidden) or status == 403:
        base = ROLE_REWARD_PERMISSION_DELAY
    elif status is not None and 400 <= status < 500 and status != 429:
        base = ROLE_REWARD_PERMISSION_DELAY
    return min(ROLE_REWARD_MAX_DELAY, base * (2 ** min(attempts, 6)))


def reward_role_problem(role, db=None) -> str | None:
    """Why a role must not be handed out as an automatic reward, or None.
    Hierarchy isn't checked: that is fixable, so it goes to the retry queue."""
    from core.roles import auto_grant_problem

    return auto_grant_problem(role, db=db)


async def grant_role_reward(db, member, role, reason: str, kind: str, logger=None) -> bool:
    """Grant one earned reward role. On failure the reward is queued for retry
    (and visible in the dashboard) rather than silently dropped. Returns True
    when the member ends up holding the role."""
    import time as _time

    import discord

    if role in member.roles:
        db.resolve_role_reward_for(member.guild.id, member.id, role.id)
        return True
    if (problem := reward_role_problem(role, db)):
        if logger is not None:
            logger.warning("%s reward: role %s not given in guild %s: %s", kind, role.id, member.guild.id, problem)
        return False
    try:
        await member.add_roles(role, reason=reason)
    except discord.HTTPException as exc:
        if logger is not None:
            logger.warning(
                "%s reward: couldn't grant role %s to %s in guild %s: %s",
                kind, role.id, member.id, member.guild.id, exc,
            )
        db.queue_role_reward(
            member.guild.id, member.id, role.id, kind, reason,
            next_attempt_at=int(_time.time()) + _role_reward_delay(exc, 0),
            error=f"{type(exc).__name__}: {exc}",
        )
        return False
    db.resolve_role_reward_for(member.guild.id, member.id, role.id)
    return True


async def retry_pending_role_rewards(bot, db, logger=None, limit: int = 50) -> None:
    """Re-attempt role rewards Discord previously refused. Safe to call on a
    timer: every step is idempotent, and rewards whose role/member/guild no
    longer exists are dropped instead of retried forever."""
    import time as _time

    import discord

    now = int(_time.time())
    for reward_id, guild_id, user_id, role_id, kind, reason, attempts in db.list_due_role_rewards(now, limit):
        guild = bot.get_guild(guild_id)
        if guild is None:
            continue  # bot may just not be connected to it right now
        role = guild.get_role(role_id)
        if role is None:
            if logger is not None:
                logger.warning("%s reward: role %s no longer exists in guild %s - dropping", kind, role_id, guild_id)
            db.resolve_role_reward(reward_id)
            continue
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.NotFound:
                db.resolve_role_reward(reward_id)  # they left
                continue
            except discord.HTTPException as exc:
                db.defer_role_reward(reward_id, now + _role_reward_delay(exc, attempts), str(exc))
                continue
        if role in member.roles or reward_role_problem(role, db):
            db.resolve_role_reward(reward_id)
            continue
        if attempts >= ROLE_REWARD_MAX_ATTEMPTS:
            if logger is not None:
                logger.error(
                    "%s reward: giving up on role %s for %s in guild %s after %s attempts",
                    kind, role_id, user_id, guild_id, attempts,
                )
            db.resolve_role_reward(reward_id)
            continue
        try:
            await member.add_roles(role, reason=reason or f"Retrying {kind} reward")
        except discord.HTTPException as exc:
            db.defer_role_reward(reward_id, now + _role_reward_delay(exc, attempts), f"{type(exc).__name__}: {exc}")
            continue
        db.resolve_role_reward(reward_id)
        if logger is not None:
            logger.info("%s reward: repaired role %s for %s in guild %s", kind, role_id, user_id, guild_id)


async def retry_pending_role_ops(bot, db, logger=None, limit: int = 50) -> None:
    """Re-attempt reaction-role adds/removes Discord refused.

    Same shape as retry_pending_role_rewards, but direction-aware: a queued
    'add' is satisfied once the member holds the role, a queued 'remove' once
    they don't, so a member who un-reacted before the retry ran doesn't end up
    with a role they no longer asked for.
    """
    import time as _time

    import discord

    now = int(_time.time())
    for op_id, guild_id, user_id, role_id, action, reason, attempts in db.list_due_role_ops(now, limit):
        guild = bot.get_guild(guild_id)
        if guild is None:
            continue
        role = guild.get_role(role_id)
        if role is None:
            db.resolve_role_op(op_id)  # binding's role was deleted
            continue
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.NotFound:
                db.resolve_role_op(op_id)
                continue
            except discord.HTTPException as exc:
                db.defer_role_op(op_id, now + _role_reward_delay(exc, attempts), str(exc))
                continue
        has_role = role in member.roles
        if (action == "add" and has_role) or (action == "remove" and not has_role):
            db.resolve_role_op(op_id)
            continue
        if action == "add" and reward_role_problem(role, db):
            db.resolve_role_op(op_id)  # became too powerful to give out
            continue
        if attempts >= ROLE_REWARD_MAX_ATTEMPTS:
            if logger is not None:
                logger.error(
                    "reaction role: giving up on %s of role %s for %s in guild %s after %s attempts",
                    action, role_id, user_id, guild_id, attempts,
                )
            db.resolve_role_op(op_id)
            continue
        try:
            if action == "add":
                await member.add_roles(role, reason=reason or "Reaction role (retry)")
            else:
                await member.remove_roles(role, reason=reason or "Reaction role removed (retry)")
        except discord.HTTPException as exc:
            db.defer_role_op(op_id, now + _role_reward_delay(exc, attempts), f"{type(exc).__name__}: {exc}")
            continue
        db.resolve_role_op(op_id)
        if logger is not None:
            logger.info("reaction role: repaired %s of role %s for %s in guild %s", action, role_id, user_id, guild_id)


def text_pages(lines: list[str], limit: int = 1900) -> list[str]:
    """Join lines into as few pages as fit under one of Discord's limits
    (2,000 characters per message, 4,096 per embed description)."""
    pages = [""]
    for line in lines:
        if len(line) > limit:
            line = line[:limit - 1] + "…"
        if pages[-1] and len(pages[-1]) + 1 + len(line) > limit:
            pages.append("")
        pages[-1] += ("\n" if pages[-1] else "") + line
    return pages


def fit_lines(lines: list[str], limit: int = 1900, sep: str = "\n") -> str:
    """Join as many lines as fit, then say how many were left out. Without
    this Discord rejects the whole message once a list grows too long."""
    lines = [line if len(line) <= limit // 3 else line[:limit // 3 - 1] + "…" for line in lines]
    text = sep.join(lines)
    if len(text) <= limit:
        return text
    kept, room = [], limit - 24  # room for "…and 1000000 more"
    for line in lines:
        room -= len(line) + len(sep)
        if room < 0:
            break
        kept.append(line)
    return sep.join(kept + [f"…and {len(lines) - len(kept)} more"])


_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


# At most 9 digits, so a silly number can't overflow a database integer.
_DURATION_PART = (
    r"(\d{1,9})\s*(seconds|second|secs|sec|s|minutes|minute|mins|min|m|hours|hour|hrs|hr|h"
    r"|days|day|d|weeks|week|wks|wk|w)"
)
_DURATION_RE = re.compile(rf"{_DURATION_PART}(?:(?:\s*,\s*|\s+and\s+|\s*){_DURATION_PART})*")


def parse_duration(text: str) -> int:
    """Seconds in '10m', '1h30m', '2 days' or '1 hour and 5 minutes'.
    Raises ValueError for anything else, including a number with no unit."""
    text = text.strip().lower()
    if not _DURATION_RE.fullmatch(text):
        raise ValueError(f"invalid duration: {text!r}")
    return sum(int(amount) * _UNITS[unit[0]] for amount, unit in re.findall(_DURATION_PART, text))


def format_duration(seconds: int) -> str:
    """90061 -> '1d 1h 1m 1s'."""
    parts = []
    for unit, size in (("w", 604800), ("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        amount, seconds = divmod(seconds, size)
        if amount:
            parts.append(f"{amount}{unit}")
    return " ".join(parts) or "0s"


def channel_scope_ids(channel) -> set[int]:
    """The channel's ID, plus its parent's for a thread. Picking a channel in
    a setting ("ignore this one") covers the threads inside it."""
    return {channel.id} | ({parent} if (parent := getattr(channel, "parent_id", None)) else set())


def missing_channel_permissions(channel, me, *permissions: str) -> str | None:
    """A sentence naming what the bot lacks in ``channel``, or None if it's
    fine. Setup commands use it so a channel the bot can't post in is
    reported when it's picked, not discovered weeks later."""
    if me is None or channel is None:
        return None
    granted = channel.permissions_for(me)
    missing = [p for p in ("view_channel", *permissions) if not getattr(granted, p, False)]
    if not missing:
        return None
    names = ", ".join(f"**{p.replace('_', ' ').title()}**" for p in missing)
    return f"I'm missing {names} in {channel.mention}. Edit that channel's permissions and allow it for my role."


# Placeholders supported in the welcome message template, along with the
# blurb shown for each on the WebUI. Order matters slightly only in that
# {user} and {mention} are aliases - both listed so people coming from
# other bots' docs (which tend to use {mention}) find a familiar name.
WELCOME_VARIABLES = [
    ("{mention}", "Mentions the member who joined"),
    ("{user}", "Same as {mention} - kept for older configs"),
    ("{user(name)}", "The member's account username, no mention/ping"),
    ("{user(proper)}", "The member's display name (server nickname if set)"),
    ("{user(id)}", "The member's user ID"),
    ("{server}", "The server's name"),
    ("{server(id)}", "The server's ID"),
    ("{server(members)}", "Total member count after the join, e.g. 8,102"),
]


def format_welcome_message(template: str, member) -> str:
    """Expands the variables listed in WELCOME_VARIABLES against a joining
    member. Plain string replacement (no nested/conditional tagscript) -
    good enough for the placeholders on offer and keeps this trivially
    safe against malformed templates typed into the WebUI."""
    guild = member.guild
    member_count = guild.member_count
    replacements = {
        "{mention}": member.mention,
        "{user}": member.mention,
        "{user(name)}": member.name,
        "{user(proper)}": member.display_name,
        "{user(id)}": str(member.id),
        "{server}": guild.name,
        "{server(id)}": str(guild.id),
        "{server(members)}": f"{member_count:,}" if member_count is not None else "?",
    }
    result = template
    for token, value in replacements.items():
        result = result.replace(token, value)
    return result


def tempnick_self_allowed(mode: str, member_role_ids: set, configured_role_ids: set) -> bool:
    """Whether a member is allowed to use /tempnick on themselves, per the
    server's configured rule. Pulled out as a plain function (no discord.py
    objects involved) so it's trivial to unit test the actual logic
    directly, separate from Discord permission checks or API calls.

    mode: "everyone" (default - everyone can), "allowlist" (only members
    with a configured role can), or "denylist" (everyone except members
    with a configured role can).
    """
    if mode == "allowlist":
        return bool(member_role_ids & configured_role_ids)
    if mode == "denylist":
        return not (member_role_ids & configured_role_ids)
    return True  # "everyone"


# ---- safe arithmetic evaluation ----
# Deliberately NOT using eval() on user input - that would let anyone run
# arbitrary Python on your server. Instead we parse to an AST and only
# permit a fixed whitelist of numeric operations, so `/calc __import__('os')`
# or similar is a parse error, not a security incident.

_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_MAX_EXPRESSION_LENGTH = 200  # chars - generous for any real calculator use
_MAX_AST_NODES = 200
_MAX_POWER_EXPONENT = 1000  # fast first-line reject for an absurd single exponent
_MAX_RESULT_BITS = 4096  # ~1233 decimal digits - hard ceiling on any intermediate value


class CalcError(ValueError):
    pass


def _int_bit_length(value) -> int:
    return value.bit_length() if isinstance(value, int) else 0


def safe_eval(expression: str) -> float:
    """Evaluates a basic arithmetic expression (+ - * / // % ** and
    parentheses) and returns the numeric result. Raises CalcError on
    anything outside that whitelist - no names, no calls, no attribute
    access, nothing but numbers and operators reaches this far.

    Bounded on computational cost, not just syntax: a per-node exponent cap
    alone isn't enough - (2**999)**999 passes a same-node check (999 <=
    1000) while still costing real CPU/RAM, because the check never looked
    at how big the LEFT operand already was. So before every Pow or Mult
    actually runs, this checks the operation's PROJECTED result size against
    a hard bit-length ceiling. That closes the nesting bypass regardless of
    how deep the expression is, because every node's own current operands
    are checked at the moment it's evaluated - a huge left-hand value from
    prior nesting gets caught here even though the immediate exponent looks
    small. Expression length and total AST node count are capped up front
    too, so an attacker can't route around this with a wall of text either.
    """
    if len(expression) > _MAX_EXPRESSION_LENGTH:
        raise CalcError(f"expression too long (max {_MAX_EXPRESSION_LENGTH} characters)")

    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise CalcError(f"couldn't parse that: {exc.msg}") from exc

    if len(list(ast.walk(tree))) > _MAX_AST_NODES:
        raise CalcError("expression too complex")

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise CalcError("only numbers are allowed")
            return node.value
        if isinstance(node, ast.BinOp):
            op_func = _ALLOWED_BINOPS.get(type(node.op))
            if op_func is None:
                raise CalcError(f"operator {type(node.op).__name__} isn't allowed")
            left, right = _eval(node.left), _eval(node.right)

            if isinstance(node.op, ast.Pow):
                if abs(right) > _MAX_POWER_EXPONENT:
                    raise CalcError("exponent too large")
                if isinstance(left, int) and isinstance(right, int) and right > 0:
                    if _int_bit_length(left) * right > _MAX_RESULT_BITS:
                        raise CalcError("result would be too large")
            elif isinstance(node.op, ast.Mult):
                if isinstance(left, int) and isinstance(right, int):
                    if _int_bit_length(left) + _int_bit_length(right) > _MAX_RESULT_BITS:
                        raise CalcError("result would be too large")

            try:
                result = op_func(left, right)
            except ZeroDivisionError as exc:
                raise CalcError("division by zero") from exc
            except OverflowError as exc:
                raise CalcError("result too large") from exc

            if _int_bit_length(result) > _MAX_RESULT_BITS:
                # Belt-and-suspenders for any operation not explicitly
                # pre-checked above.
                raise CalcError("result too large")
            return result
        if isinstance(node, ast.UnaryOp):
            op_func = _ALLOWED_UNARYOPS.get(type(node.op))
            if op_func is None:
                raise CalcError(f"operator {type(node.op).__name__} isn't allowed")
            return op_func(_eval(node.operand))
        raise CalcError(f"'{type(node).__name__}' isn't allowed in expressions")

    return _eval(tree)
