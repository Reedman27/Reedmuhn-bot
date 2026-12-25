# SPDX-License-Identifier: AGPL-3.0-or-later
"""Background scheduler. One table, one loop, dispatched by event_name - the
same design yagpdb uses for its ScheduledEvents. Adding a new kind of
scheduled thing later means adding one branch in _process_event, not a new
table and a new loop.
"""
import asyncio
import json
import logging
import time

import aiohttp
import discord

from core.requester import check_requester
from core.roles import auto_grant_problem, configure_grant_problem

from cogs.community.reactionroles import parse_menu_pairs, resolve_emoji_key
from cogs.notifications.youtube import resolve_youtube_channel
from core.safe_feed import public_connector
from core.utils import restore_stripped_roles

logger = logging.getLogger("scheduler")

CHECK_INTERVAL_SECONDS = 30

# Retry policy for scheduled events whose handler raised. A scheduled
# moderation action (unban, unmute, tempnick revert) is supposed to survive
# restarts and eventually execute, so a failure reschedules the event instead
# of deleting it - see _handle_event_failure.
RETRY_BASE_DELAY = 60          # transient failures: network, 429, Discord 5xx
PERMANENT_RETRY_DELAY = 600    # permission/config failures: needs a human
MAX_RETRY_DELAY = 3600
MAX_RETRY_ATTEMPTS = 10        # transient budget (~hours with backoff)
MAX_PERMANENT_ATTEMPTS = 5     # permanent budget, then give up loudly
# At most one of these per member; a new one replaces the old.
REPLACEABLE_EVENTS = {"unban", "revert_nick", "unmute_role"}


def schedule_unban(db, guild_id: int, user_id: int, run_at: int) -> None:
    # One timer per person: an older one would end a longer tempban early.
    db.cancel_user_events(guild_id, "unban", user_id)
    db.insert_scheduled_event("unban", guild_id, run_at, {"user_id": user_id})


def schedule_reminder(db, guild_id: int, run_at: int, user_id: int, channel_id: int, message: str) -> None:
    db.insert_scheduled_event(
        "reminder", guild_id, run_at,
        {"user_id": user_id, "channel_id": channel_id, "message": message},
    )


def schedule_nick_revert(db, guild_id: int, run_at: int, user_id: int, original_nick) -> None:
    """original_nick is the member's nickname *before* the tempnick change -
    None means they had no nickname override (were showing their username).
    """
    pending = db.get_user_event(guild_id, "revert_nick", user_id)
    if pending is not None:
        # Changing a temporary nickname again: the nickname to go back to is
        # the one from before the first change, not the temporary one.
        original_nick = pending[1].get("original_nick")
        db.cancel_user_events(guild_id, "revert_nick", user_id)
    db.insert_scheduled_event("revert_nick", guild_id, run_at, {"user_id": user_id, "original_nick": original_nick})


def schedule_role_unmute(db, guild_id: int, run_at: int, user_id: int, role_id: int) -> None:
    # Replacing an existing expiry prevents a second mute from being undone
    # by the first mute's older timer.
    db.replace_role_unmute_event(guild_id, user_id, role_id, run_at)


def schedule_poll_close(db, guild_id: int, run_at: int, poll_id: int) -> None:
    db.insert_scheduled_event("close_poll", guild_id, run_at, {"poll_id": poll_id})


class JobRefused(Exception):
    """Raise from a handler when the work can't succeed as asked (a deleted
    role, a role that's too powerful, an unknown emoji...). The event is
    dropped without retrying, and the message is shown on the dashboard.
    Ordinary exceptions still go through the retry policy below."""


_wake_event: asyncio.Event | None = None


def wake() -> None:
    """Run due events now instead of waiting for the next 30-second tick.
    Called when the dashboard publishes the 'scheduler' wake topic."""
    if _wake_event is not None:
        _wake_event.set()


async def _sleep_until_due_or_woken() -> None:
    global _wake_event
    if _wake_event is None:
        _wake_event = asyncio.Event()
    try:
        await asyncio.wait_for(_wake_event.wait(), timeout=CHECK_INTERVAL_SECONDS)
    except asyncio.TimeoutError:
        pass
    _wake_event.clear()


def _job_status(db, data: dict, status: str, detail: str | None = None) -> None:
    """Update the dashboard_jobs row linked to this event, if there is one."""
    job_id = data.get("job_id") if isinstance(data, dict) else None
    if not job_id:
        return
    try:
        db.set_dashboard_job_status(int(job_id), status, detail)
    except Exception:
        logger.exception("failed to update dashboard job %s", job_id)


async def run_loop(bot: discord.Client, db) -> None:
    await bot.wait_until_ready()
    while not bot.is_closed():
        await _sleep_until_due_or_woken()

        try:
            due = db.due_events(int(time.time()))
        except Exception:
            logger.exception("failed to fetch due scheduled events")
            continue

        for event_id, event_name, guild_id, data_json, attempts in due:
            data = {}
            try:
                # Parsed inside the try: a malformed row goes through the
                # normal failure policy instead of killing the whole loop.
                data = json.loads(data_json)
                outcome = await _process_event(bot, db, event_id, event_name, guild_id, data)
            except JobRefused as exc:
                logger.warning("scheduled event %s (%s) refused for guild %s: %s", event_id, event_name, guild_id, exc)
                _job_status(db, data, "failed", str(exc))
                try:
                    db.delete_scheduled_event(event_id)
                except Exception:
                    logger.exception("failed to delete refused scheduled event %s", event_id)
                continue
            except Exception as exc:
                logger.exception("scheduled event %s (%s) failed", event_id, event_name)
                gave_up = _handle_event_failure(db, event_id, event_name, guild_id, attempts, exc)
                _job_status(db, data, "failed" if gave_up else "retrying", f"{type(exc).__name__}: {exc}")
                continue
            # A handler may return ("partial", "what went wrong") or a detail string.
            if isinstance(outcome, tuple):
                _job_status(db, data, outcome[0], outcome[1])
            else:
                _job_status(db, data, "completed", outcome)
            # Success - and only success - removes the event.
            try:
                db.delete_scheduled_event(event_id)
            except Exception:
                logger.exception("failed to delete completed scheduled event %s", event_id)


def _is_transient(exc: Exception) -> bool:
    """Network blips, rate limits and Discord 5xx are worth retrying.
    Everything else (missing permissions, deleted channel/role, bad config)
    won't get better on its own."""
    if isinstance(exc, aiohttp.ClientError) or isinstance(exc, asyncio.TimeoutError):
        return True
    if isinstance(exc, discord.HTTPException):
        status = getattr(exc, "status", None)
        return status == 429 or (status is not None and status >= 500)
    return False


def _handle_event_failure(db, event_id: int, event_name: str, guild_id: int, attempts: int, exc: Exception) -> bool:
    """Decide what happens to a scheduled event whose handler raised.

    TRANSIENT  -> keep the row, retry with a growing backoff.
    PERMANENT  -> keep retrying a few times anyway (a 403 is often a role
                  hierarchy an admin is about to fix), then give up loudly.
    Nothing is deleted just because the handler raised - the old
    delete-in-a-finally-block meant a temporary Discord error could silently
    lose a scheduled unban/unmute/tempnick revert forever.
    """
    transient = _is_transient(exc)
    budget = MAX_RETRY_ATTEMPTS if transient else MAX_PERMANENT_ATTEMPTS
    detail = f"{type(exc).__name__}: {exc}"
    if attempts + 1 >= budget:
        logger.error(
            "giving up on scheduled event %s (%s) for guild %s after %s attempts: %s",
            event_id, event_name, guild_id, attempts + 1, detail,
        )
        try:
            db.record_bot_event(
                "scheduler.event_failed", guild_id, None, None,
                f"event={event_name};attempts={attempts + 1};error={detail}", status="failure",
            )
        except Exception:
            logger.exception("failed to record scheduler failure for event %s", event_id)
        try:
            db.delete_scheduled_event(event_id)
        except Exception:
            logger.exception("failed to delete exhausted scheduled event %s", event_id)
        return True
    delay = min(MAX_RETRY_DELAY, (RETRY_BASE_DELAY if transient else PERMANENT_RETRY_DELAY) * (2 ** min(attempts, 6)))
    try:
        db.reschedule_scheduled_event(event_id, int(time.time()) + delay, detail)
    except Exception:
        logger.exception("failed to reschedule scheduled event %s", event_id)
    else:
        logger.warning(
            "scheduled event %s (%s) failed (%s attempt %s) - retrying in %ss: %s",
            event_id, event_name, "transient" if transient else "permanent", attempts + 1, delay, detail,
        )
    return False


async def _process_event(bot: discord.Client, db, event_id: int, event_name: str, guild_id: int, data: dict):
    """Run one event. Returns None, a detail string, or (status, detail)."""
    if event_name in REPLACEABLE_EVENTS and db.get_scheduled_event(event_id, guild_id, event_name) is None:
        # Cancelled or replaced (a permanent ban, a longer mute) after this
        # batch of due events was read. Acting on it would undo the new one.
        return
    if event_name == "unban":
        await _handle_unban(bot, guild_id, data)
    elif event_name == "reminder":
        await _handle_reminder(bot, data)
    elif event_name == "revert_nick":
        await _handle_revert_nick(bot, guild_id, data)
    elif event_name == "unmute_role":
        await _handle_unmute_role(bot, db, guild_id, data)
    elif event_name == "add_reaction_role":
        return await _handle_add_reaction_role(bot, db, guild_id, data)
    elif event_name == "create_reaction_role_menu":
        return await _handle_create_reaction_role_menu(bot, db, guild_id, data)
    elif event_name == "add_youtube_watch":
        return await _handle_add_youtube_watch(bot, db, guild_id, data)
    elif event_name == "close_poll":
        await _handle_close_poll(bot, db, guild_id, data)
    elif event_name == "end_giveaway":
        return await _handle_end_giveaway(bot, data)
    elif event_name == "sync_level_rewards":
        await _handle_sync_level_rewards(bot, guild_id, data)
    elif event_name == "ticket_channel_delete":
        await _handle_ticket_channel_delete(bot, guild_id, data)
    elif event_name == "ticket_channel_lock":
        await _handle_ticket_channel_lock(bot, guild_id, data)
    else:
        logger.warning("unknown scheduled event kind: %s", event_name)


async def _handle_unban(bot: discord.Client, guild_id: int, data: dict) -> None:
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    try:
        await guild.unban(discord.Object(id=data["user_id"]), reason="Temporary ban expired")
    except discord.NotFound:
        pass  # somebody already unbanned them


async def _handle_reminder(bot: discord.Client, data: dict) -> None:
    user = discord.Object(id=int(data["user_id"]))
    text = f"<@{user.id}> reminder: {data['message']}"[:2000]
    try:
        channel = bot.get_channel(data["channel_id"]) or await bot.fetch_channel(data["channel_id"])
        guild = getattr(channel, "guild", None)
        if guild is not None and not await _may_still_post(guild, user.id):
            await _dm_reminder(bot, user.id, text)
            return
        await channel.send(text, allowed_mentions=discord.AllowedMentions(users=[user]))
    except (discord.NotFound, discord.Forbidden):
        # The channel was deleted or the bot can't post there any more, so
        # send it privately instead of losing it.
        await _dm_reminder(bot, user.id, text)


async def _may_still_post(guild, user_id: int) -> bool:
    """Someone who was banned, left or is timed out mustn't keep posting in
    the server through reminders they set earlier."""
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            return False
    return not member.is_timed_out()


async def _dm_reminder(bot: discord.Client, user_id: int, text: str) -> None:
    person = bot.get_user(user_id) or await bot.fetch_user(user_id)
    try:
        await person.send(text)
    except discord.Forbidden:
        raise JobRefused("Couldn't deliver the reminder: no access to the channel, and their DMs are closed.")


async def _handle_revert_nick(bot: discord.Client, guild_id: int, data: dict) -> None:
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    try:
        member = guild.get_member(data["user_id"]) or await guild.fetch_member(data["user_id"])
    except discord.NotFound:
        return  # they left the server - nothing to revert
    await member.edit(nick=data["original_nick"], reason="Tempnick expired - reverting nickname")


async def _handle_unmute_role(bot: discord.Client, db, guild_id: int, data: dict) -> None:
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    try:
        member = guild.get_member(data["user_id"]) or await guild.fetch_member(data["user_id"])
    except discord.NotFound:
        return  # they left - nothing to unmute
    role = guild.get_role(data["role_id"])
    if role is not None and role in member.roles:
        # Deliberately not caught here: letting the error reach the scheduler
        # is what keeps the event alive for a retry. Swallowing a Forbidden
        # (or a 429) meant the event was then deleted and the member stayed
        # muted forever with only a log line to show for it.
        await member.remove_roles(role, reason="Mute duration expired")
    await restore_stripped_roles(db, guild, member, reason="Mute duration expired")


async def _requester_role_problem(db, guild, data: dict, role) -> str | None:
    """Discord's own rule for giving out roles, applied to the dashboard user
    who asked: the role must be below their highest role (unless they own the
    server). Rows queued before requested_by was recorded skip this check;
    the role-safety checks (auto_grant_problem) still apply to them."""
    if "requested_by" not in data:
        return None
    requester, error = await check_requester(db, guild, data["requested_by"], None)
    if error:
        return error
    if requester is None:  # the development password login
        return None
    return configure_grant_problem(role, requester, guild.me, db)


async def _fetch_guild_channel(guild, channel_id: int):
    """Look a channel up in this server only. bot.fetch_channel would also find
    one that belongs to another server the bot is in."""
    try:
        return await guild.fetch_channel(channel_id)
    except (discord.NotFound, discord.InvalidData):
        raise JobRefused("That channel no longer exists in this server.")


async def _handle_add_reaction_role(bot: discord.Client, db, guild_id: int, data: dict):
    """Fulfills a reaction-role binding queued from the web dashboard. The
    dashboard has no Discord connection of its own (it only shares bot.db
    over a mounted volume), so it can't place the actual reaction on the
    message itself - it queues the request here instead, and the bot (which
    does have a live connection) does the real work on its next scheduler
    tick. Same reasoning, same mechanism as tempban/reminder/tempnick, just
    with a near-immediate run_at instead of a future one.
    """
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)

    role = guild.get_role(data["role_id"])
    if role is None:
        raise JobRefused("That role no longer exists.")
    if (problem := auto_grant_problem(role, guild.me, db) or await _requester_role_problem(db, guild, data, role)):
        raise JobRefused(problem)

    channel = guild.get_channel(data["channel_id"]) or await _fetch_guild_channel(guild, data["channel_id"])
    try:
        message = await channel.fetch_message(data["message_id"])
    except discord.NotFound:
        raise JobRefused("Couldn't find that message. It may have been deleted, or it's in another channel.")
    except discord.Forbidden:
        raise JobRefused(f"Reedmuhn can't read #{getattr(channel, 'name', 'that channel')}. Check its View Channel and Read Message History permissions.")

    emoji_key = resolve_emoji_key(data["emoji"])
    if emoji_key is None:
        raise JobRefused(f"{data['emoji']!r} isn't an emoji Reedmuhn can use.")

    try:
        await message.add_reaction(emoji_key)
    except discord.Forbidden:
        raise JobRefused("Reedmuhn isn't allowed to add reactions in that channel (Add Reactions permission).")
    except discord.HTTPException as exc:
        if exc.status is not None and (exc.status == 429 or exc.status >= 500):
            raise  # transient: retried by the scheduler
        raise JobRefused(f"Discord refused that emoji: it may be from a server Reedmuhn isn't in. ({exc.text or exc})")

    db.add_reaction_role(guild_id, message.id, channel.id, emoji_key, role.id)
    return f"Reacting with {emoji_key} on that message now gives @{role.name}."


async def _handle_create_reaction_role_menu(bot: discord.Client, db, guild_id: int, data: dict):
    """Posts a reaction-role menu built on the dashboard.

    Everything that can be checked is checked *before* posting. Once the
    message exists, nothing raises any more: a failure there used to make the
    scheduler retry the whole event and post the menu a second time. Instead,
    each emoji that can't be added is reported, and the job is marked
    "partial".
    """
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    channel = guild.get_channel(data["channel_id"]) or await _fetch_guild_channel(guild, data["channel_id"])
    if not isinstance(channel, discord.TextChannel):
        raise JobRefused("That channel isn't a text channel any more.")
    if "items" in data:
        parsed = [(resolve_emoji_key(i["emoji"]) or i["emoji"], int(i["role_id"])) for i in data["items"]]
    else:  # requests queued before the visual builder used a pairs string
        try:
            parsed = parse_menu_pairs(data["pairs"])
        except ValueError as exc:
            raise JobRefused(str(exc))
    if not parsed:
        raise JobRefused("The menu has no roles.")
    valid = []
    for emoji_key, role_id in parsed:
        role = guild.get_role(role_id)
        problem = ("a role in the menu no longer exists" if role is None
                   else auto_grant_problem(role, guild.me, db) or await _requester_role_problem(db, guild, data, role))
        if problem:
            raise JobRefused(f"Nothing was posted: {problem}")
        valid.append((emoji_key, role))
    perms = channel.permissions_for(guild.me) if guild.me is not None else None
    if perms is not None and not (perms.send_messages and perms.embed_links and perms.add_reactions):
        raise JobRefused(
            f"Reedmuhn needs Send Messages, Embed Links and Add Reactions in #{channel.name}. Nothing was posted."
        )
    embed = discord.Embed(
        title=(data.get("title") or "Reaction Roles")[:256],
        description=(data.get("description") or "React below to add/remove a role.")[:4096],
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Roles", value="\n".join(f"{emoji}  <@&{role.id}>" for emoji, role in valid), inline=False)
    message = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    failed = []
    for emoji_key, role in valid:
        try:
            await message.add_reaction(emoji_key)
        except discord.HTTPException as exc:
            failed.append(f"{emoji_key} (@{role.name}): {exc.text or exc}")
            continue
        db.add_reaction_role(guild_id, message.id, channel.id, emoji_key, role.id)
    link = message.jump_url
    if failed:
        return ("partial", f"Posted in #{channel.name} ({link}), but these emojis couldn't be added, so they "
                           f"don't work: {'; '.join(failed)}")
    return f"Posted in #{channel.name} with {len(valid)} role(s): {link}"


async def _handle_add_youtube_watch(bot: discord.Client, db, guild_id: int, data: dict) -> None:
    """Fulfills a "watch this channel" request queued from the web
    dashboard. Resolving a pasted URL/handle/ID into the real YouTube
    channel ID (and its display name) requires an HTTP fetch, and the
    dashboard process doesn't keep a client session around for that - it
    queues the raw input here, and the bot (which already polls YouTube on
    a timer, so already owns a session for this) resolves and stores it on
    its next scheduler tick.
    """
    cog = bot.get_cog("YouTube")
    if cog is None:
        raise JobRefused("YouTube notifications aren't loaded on the bot right now.")
    if cog.session is None:
        cog.session = aiohttp.ClientSession(connector=public_connector())

    resolved = await resolve_youtube_channel(cog.session, data["channel"])
    if resolved is None:
        raise JobRefused(f"Couldn't find a YouTube channel for {data['channel']!r}. Try the channel's URL or @handle.")
    channel_id, channel_name = resolved

    if db.guild_limit_reached("youtube_watches", guild_id, yt_channel_id=channel_id):
        raise JobRefused("This server is already watching the maximum number of YouTube channels.")
    db.add_youtube_watch(guild_id, channel_id, data["announce_channel_id"])
    if channel_name:
        db.set_youtube_channel_name(guild_id, channel_id, channel_name)
    return f"Now watching {channel_name or channel_id}."


async def _handle_close_poll(bot: discord.Client, db, guild_id: int, data: dict) -> None:
    """Auto-closes a poll that was started with a duration. Delegates to
    the Polls cog so the message-editing logic (and its error handling)
    lives in exactly one place."""
    cog = bot.get_cog("Polls")
    if cog is None:
        logger.warning("scheduled poll close: Polls cog isn't loaded")
        return
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    error = await cog._close_poll(guild, data["poll_id"], propagate_http_errors=True)
    if error:
        # Preserve the durable scheduled event rather than silently deleting
        # it when the poll's Discord message could not be finalized.
        raise RuntimeError(error)


async def _handle_ticket_channel_delete(bot: discord.Client, guild_id: int, data: dict) -> None:
    """Durable half of ticket delete-on-close.

    The cog deletes the channel itself after its countdown; this event is the
    backstop for the cases that used to lose the deletion entirely - the bot
    restarting mid-countdown, or Discord refusing the delete. Anything that
    isn't already gone and isn't deletable raises, so the scheduler retries.
    """
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    channel = guild.get_channel(data["channel_id"])
    if channel is None:
        try:
            channel = await guild.fetch_channel(data["channel_id"])
        except discord.NotFound:
            return  # already deleted - nothing to do
    try:
        await channel.delete(reason=f"Ticket #{data.get('ticket_id')} closed (auto-delete)")
    except discord.NotFound:
        return


async def _handle_ticket_channel_lock(bot: discord.Client, guild_id: int, data: dict) -> None:
    """Retries locking/renaming a closed ticket channel. Without this, a
    Discord failure at close time left the database saying closed while the
    channel stayed fully usable."""
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    channel = guild.get_channel(data["channel_id"])
    if channel is None:
        return  # channel is gone; nothing left to lock
    opener_id = data.get("opener_id")
    if opener_id:
        opener = guild.get_member(int(opener_id))
        if opener is not None:
            await channel.set_permissions(opener, view_channel=True, send_messages=False, reason="Ticket closed")
    if not channel.name.startswith("closed-"):
        await channel.edit(name=f"closed-{channel.name}"[:100], reason="Ticket closed")


async def _handle_sync_level_rewards(bot: discord.Client, guild_id: int, data: dict) -> None:
    """Applies level-role rewards after the WebUI changed someone's XP.

    The dashboard process has no Discord connection, so it can only write the
    new XP/level to SQLite and queue this. Without it, an admin setting a
    member from level 4 to level 10 left the database saying level 10 while
    the member never received the level 5-10 reward roles - normal message XP
    applied them, the dashboard path didn't. Both now end up in the same
    Extras cog code path.
    """
    cog = bot.get_cog("Extras")
    if cog is None:
        logger.warning("level reward sync: Extras cog isn't loaded")
        return
    guild = bot.get_guild(guild_id) or await bot.fetch_guild(guild_id)
    user_id = int(data["user_id"])
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            return  # they left the server
    await cog.sync_level_state(member)


async def _handle_end_giveaway(bot: discord.Client, data: dict) -> None:
    """Ends a giveaway queued from the WebUI (the "End now" button on the
    Extras page). Delegates to the Extras cog so the winner-picking logic
    (and its error handling) lives in exactly one place."""
    cog = bot.get_cog("Extras")
    if cog is None:
        raise JobRefused("Giveaways aren't loaded on the bot right now.")
    if not await cog._end_giveaway(data["message_id"]):
        raise JobRefused("Nothing to end: it already ended, or its message or channel was deleted.")
    return "Giveaway ended and winners announced."
