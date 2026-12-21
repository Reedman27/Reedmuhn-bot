# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deleting messages in bulk: the one implementation behind /moderation purge
and the dashboard's purge queue (cogs/dashboard/dashboardmoderation.py).

Two modes:

* **Latest N** (``after`` is None): the newest ``amount`` messages, newest
  first. With ``user_id``, ``amount`` counts *that member's* messages.
* **After a message** (``after`` = a message ID): every message newer than
  that one (the message itself is kept), oldest first, up to ``amount``.

Discord's bulk-delete endpoint only takes messages younger than 14 days; older
ones have to be deleted one by one, which is slow, so they're done last.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field

import discord

MAX_PURGE = 1000
# How many messages to look through when filtering by member. Without a cap a
# purge for a member who rarely posts would read the channel's whole history.
SCAN_LIMIT = 5000
BULK_DELETE_MAX_AGE = datetime.timedelta(days=14)

# https://discord.com/channels/<guild>/<channel>/<message> (also ptb./canary.)
_MESSAGE_LINK_RE = re.compile(
    r"https?://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/channels/(\d+|@me)/(\d+)/(\d+)/?"
)


@dataclass
class PurgeResult:
    deleted: int = 0
    scanned: int = 0
    failed: int = 0
    by_author: dict[int, int] = field(default_factory=dict)
    author_names: dict[int, str] = field(default_factory=dict)
    hit_scan_limit: bool = False
    # Set when Discord had a temporary problem (rate limit or outage) part way
    # through. What was deleted before that is still counted above.
    interrupted: str | None = None

    def breakdown_by_name(self) -> dict[str, int]:
        return {self.author_names[uid]: count for uid, count in self.by_author.items()}

    def breakdown_lines(self, limit: int = 10) -> list[str]:
        ranked = sorted(self.by_author.items(), key=lambda pair: pair[1], reverse=True)
        shown, remainder = ranked[:limit], ranked[limit:]
        lines = [f"• {self.author_names[uid]} — {count}" for uid, count in shown]
        if remainder:
            rest = sum(count for _uid, count in remainder)
            lines.append(f"• …and {len(remainder)} more member{'s' if len(remainder) != 1 else ''} "
                         f"({rest} message{'s' if rest != 1 else ''})")
        return lines


def parse_message_reference(text: str, channel_id: int) -> tuple[int | None, str | None]:
    """A message ID or a Discord message link -> (message_id, error)."""
    text = (text or "").strip().strip("<>")
    if match := _MESSAGE_LINK_RE.fullmatch(text):
        if int(match.group(2)) != channel_id:
            return None, "That message is in a different channel. Run the command in the channel it's in."
        return int(match.group(3)), None
    if text.isdigit() and 15 <= len(text) <= 21:
        return int(text), None
    return None, "That isn't a message ID or message link. Right-click the message > Copy Message Link."


async def purge_messages(channel, amount: int, *, user_id: int | None = None, after: int | None = None,
                         reason: str = "Message purge") -> PurgeResult:
    """Delete up to ``amount`` messages from ``channel``. See the module
    docstring for the two modes. Pinned messages are deleted like any other,
    matching Discord's own bulk delete."""
    amount = max(1, min(int(amount), MAX_PURGE))
    result = PurgeResult()
    scan_limit = SCAN_LIMIT if user_id is not None else amount
    if after is not None:
        history = channel.history(limit=scan_limit, after=discord.Object(id=after), oldest_first=True)
    else:
        history = channel.history(limit=scan_limit)

    targets: list = []
    async for message in history:
        result.scanned += 1
        if user_id is not None and message.author.id != user_id:
            continue
        targets.append(message)
        if len(targets) >= amount:
            break
    else:
        result.hit_scan_limit = user_id is not None and result.scanned >= scan_limit

    now = discord.utils.utcnow()
    recent = [m for m in targets if now - m.created_at < BULK_DELETE_MAX_AGE]
    old = [m for m in targets if now - m.created_at >= BULK_DELETE_MAX_AGE]

    def record(message) -> None:
        result.deleted += 1
        result.by_author[message.author.id] = result.by_author.get(message.author.id, 0) + 1
        result.author_names[message.author.id] = str(message.author)

    try:
        for start in range(0, len(recent), 100):
            chunk = recent[start:start + 100]
            try:
                await channel.delete_messages(chunk, reason=reason)
            except discord.HTTPException as exc:
                if _is_transient(exc):
                    raise
                # e.g. one message vanished meanwhile (404) or one just
                # passed 14 days (400): either fails the whole bulk call.
                await _delete_each(chunk, reason, record, result)
            else:
                for message in chunk:
                    record(message)
        await _delete_each(old, reason, record, result)
    except discord.HTTPException as exc:
        # Stop instead of raising, so the caller can still say how many were
        # deleted before Discord's problem (nothing is retried automatically:
        # repeating a purge could delete messages nobody asked about).
        result.interrupted = f"Discord had a temporary problem ({exc.status}) and the purge stopped early."
    return result


def _is_transient(exc: discord.HTTPException) -> bool:
    return exc.status == 429 or (exc.status or 0) >= 500


async def _delete_each(messages, reason: str, record, result: PurgeResult) -> None:
    for message in messages:
        try:
            await message.delete(reason=reason)
        except discord.NotFound:
            continue  # already gone: nothing to count
        except discord.Forbidden:
            result.failed += 1
            continue
        except discord.HTTPException as exc:
            if _is_transient(exc):
                raise
            result.failed += 1
            continue
        record(message)
