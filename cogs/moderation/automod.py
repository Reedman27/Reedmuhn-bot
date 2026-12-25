# SPDX-License-Identifier: AGPL-3.0-or-later
"""Automod - message filtering ported from YAGPDB's automod module.
Detection algorithms live in core/automod_checks.py (pure, unit-tested);
this file is just the Discord-facing wiring: per-message checks, deleting
violations, and escalating through a configurable ladder of punishments
(warn, mute role, timeout, kick, ban, temp ban) once someone racks up
enough warnings in a rolling window. The ladder itself - how many warnings
and what happens at each step - is fully configurable per guild from the
dashboard's AutoMod page, not hardcoded here.
"""
import datetime
import logging
import time
from collections import defaultdict

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import scheduler
from core.automod_checks import (
    UserMessageTracker,
    caps_violation,
    contains_banned_word,
    gif_identifiers,
    count_consecutive_duplicates,
    find_invite_codes,
    sliding_window_count,
)
from core.requester import check_requester
from core.utils import format_duration

logger = logging.getLogger("automod")

# Punishments a tier can apply, and how they're described back to the
# member/mod-log. Kept as a plain dict (rather than an enum) since it's
# read/written straight out of SQLite and the WebUI form.
ACTION_LABELS = {
    "warn": "warned",
    "mute_role": "muted",
    "timeout": "timed out",
    "kick": "kicked",
    "ban": "banned",
    "tempban": "temporarily banned",
}
# Actions that take a duration (seconds). Kick/ban/warn are permanent/instant.
TIMED_ACTIONS = {"mute_role", "timeout", "tempban"}
# Actions that resolve the current "cycle" of warnings, so the automod
# violation count resets afterwards. Legacy "warn" tiers are not offered for new
# configuration because the threshold warning is already an actual warning; if an
# old database still contains one, it is treated as a log-only legacy tier.
# these - it's meant as an early, non-restrictive rung on the ladder (e.g.
# 3 warnings -> formal warn, 5 -> mute, 8 -> ban) and shouldn't erase the
# progress that's building toward the harsher tiers above it.
RESOLVING_ACTIONS = {"mute_role", "timeout", "kick", "ban", "tempban"}
# Actions after which the bot can no longer send the member a DM.
REMOVING_ACTIONS = {"kick", "ban", "tempban"}
TRACKER_PRUNE_SECONDS = 600
TRACKER_IDLE_SECONDS = 6 * 3600
# Discord's own hard cap on a single timeout.
MAX_TIMEOUT_SECONDS = 28 * 86400


from core.utils import can_moderate, channel_scope_ids, fit_lines, manager_or_permission

class AutoMod(commands.Cog):
    _trackers_pruned_at = 0.0

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        bot.register_webui_wake("automod", self._poll_queue_decisions)
        # In-memory only, keyed by (guild_id, channel_id, user_id) - see
        # automod_checks.UserMessageTracker for why this isn't persisted.
        self.trackers: dict[tuple[int, int, int], UserMessageTracker] = defaultdict(UserMessageTracker)
        # invite code -> (server id or None, expires_at). Only used when an
        # allowlist of servers (or "allow this server's own invites") is set,
        # so servers without one never trigger an invite lookup.
        self._invite_cache: dict[str, tuple[int | None, float]] = {}
        self._poll_queue_decisions.start()

    def cog_unload(self):
        self._poll_queue_decisions.cancel()

    async def _finalize_queued_violation(self, guild: discord.Guild, member: discord.Member, reason: str) -> None:
        """Runs the same violation-recording + escalation-ladder logic
        _handle_violation applies immediately for a non-queued violation,
        for a queued match a moderator just confirmed. The message itself
        was already deleted when it was queued - this only handles
        counting the violation and applying the ladder, using confirm-time
        as "now" for the counting window."""
        cfg = self.bot.db.get_automod_config(guild.id)
        now = int(time.time())
        self.bot.db.add_automod_violation(guild.id, member.id, reason, now)
        self.bot.db.record_member_history(
            guild.id, member.id, "automod_violation", self.bot.user.id if self.bot.user else None, reason
        )
        recent = self.bot.db.count_recent_automod_violations(guild.id, member.id, self.bot.db.violation_window_start(cfg, now))
        tiers = self.bot.db.list_automod_escalation_tiers(guild.id)
        tier = next((t for t in tiers if t["threshold"] == recent), None)
        if tier is None and tiers and recent > tiers[-1]["threshold"]:
            tier = tiers[-1]
        if tier is not None:
            await self._apply_tier_action(guild, member, tier, reason, source="Automod (reviewed)")

    async def _log_queue_dismissal(self, guild: discord.Guild, review: dict, resolved_by: int) -> None:
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None:
            return
        actor = "Dashboard" if resolved_by == 0 else f"<@{resolved_by}>"
        embed = discord.Embed(
            description=f"**AutoMod: Queued match dismissed** - <@{review['user_id']}> by {actor}",
            color=discord.Color.light_grey(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Reason", value=review["rule_label"], inline=True)
        await logging_cog.log_event(guild, "automod", embed)

    @tasks.loop(seconds=3)
    async def _poll_queue_decisions(self):
        # A tasks.Loop dies for the rest of the process's life on any uncaught
        # exception. Without this guard, one bad row (a member lookup that
        # raises, a Discord error inside _finalize_queued_violation) would
        # have silently stopped every future automod-queue decision from ever
        # being applied.
        try:
            requests = self.bot.db.claim_automod_decisions()
        except Exception:
            logger.exception("failed to claim automod queue decisions")
            return
        for request_id, guild_id, review_id, decision, resolved_by in requests:
            try:
                await self._apply_queue_decision(request_id, guild_id, review_id, decision, resolved_by)
            except Exception:
                logger.exception("failed to apply automod queue decision %s", request_id)

    async def _apply_queue_decision(self, request_id, guild_id, review_id, decision, resolved_by) -> None:
        review = self.bot.db.get_automod_review(guild_id, review_id)
        if review is None or review["status"] != "pending":
            return  # already resolved from Discord's side in the meantime
        if decision == "confirm":
            # Confirming applies the escalation ladder (up to a ban), so the
            # person who clicked must outrank the member, like any other
            # dashboard moderation (core/requester.py). Refused confirmations
            # leave the review pending.
            guild = self.bot.get_guild(guild_id)
            member = guild.get_member(review["user_id"]) if guild is not None else None
            if member is not None:
                _requester, problem = await check_requester(
                    self.bot.db, guild, resolved_by, None, target=member, verb="punish")
                if problem:
                    logger.warning("automod queue confirm %s refused in guild %s: %s", request_id, guild_id, problem)
                    return
        status = "confirmed" if decision == "confirm" else "dismissed"
        applied = self.bot.db.resolve_automod_review(guild_id, review_id, resolved_by, status)
        if not applied:
            return
        guild = self.bot.get_guild(guild_id)
        if decision != "confirm":
            if guild is not None:
                await self._log_queue_dismissal(guild, review, resolved_by)
            return
        if guild is None:
            logger.warning("automod queue confirm for unknown guild %s (request %s)", guild_id, request_id)
            return
        member = guild.get_member(review["user_id"])
        if member is None:
            logger.info("automod queue confirm for guild %s: member %s isn't in the guild anymore", guild_id, review["user_id"])
            return
        await self._finalize_queued_violation(guild, member, review["rule_label"])

    @_poll_queue_decisions.before_loop
    async def _before_poll_queue_decisions(self):
        await self.bot.wait_until_ready()

    # ---- configuration commands ----

    # All automod commands live under a single /automod group (with the
    # four sub-lists below nested one level further, e.g. /automod word
    # add) instead of 14 separate top-level slash commands, to stay well
    # under Discord's 100-top-level-command cap.
    automod = app_commands.Group(name="automod", description="Configure the message-filtering automod system", default_permissions=discord.Permissions(moderate_members=True))

    @automod.command(name="toggle", description="Turn automod on or off")
    @app_commands.describe(enabled="Whether automod should be active")
    @manager_or_permission("manage_guild")
    async def automod_toggle(self, interaction: discord.Interaction, enabled: bool):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        self.bot.db.set_automod_enabled(interaction.guild.id, enabled)
        await interaction.response.send_message(f"Automod is now {'on' if enabled else 'off'}.")

    automodword = app_commands.Group(
        name="word", description="Manage the server's banned-word filter", parent=automod
    )

    @automodword.command(name="add", description="Add a word/phrase to the banned-word filter")
    @app_commands.describe(word="Word or phrase to remove whenever members say it")
    @manager_or_permission("manage_guild")
    async def automodword_add(self, interaction: discord.Interaction, word: str):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        word = word.strip()
        if not word or len(word) > 100:
            await interaction.response.send_message("Enter a word or phrase up to 100 characters.", ephemeral=True)
            return
        cfg = self.bot.db.get_automod_config(interaction.guild.id)
        words = cfg["banned_words"]
        if word.lower() in {w.lower() for w in words}:
            await interaction.response.send_message(f"`{word}` is already banned.", ephemeral=True)
            return
        words.append(word)
        self.bot.db.set_automod_words(interaction.guild.id, words)
        await interaction.response.send_message(
            f"Added `{word}` to the banned-word filter."
            + ("" if cfg["enabled"] else " AutoMod is off right now; turn it on with `/automod toggle`."),
            ephemeral=True,
        )

    @automodword.command(name="remove", description="Remove a word/phrase from the banned-word filter")
    @app_commands.describe(word="Word or phrase to allow again")
    @manager_or_permission("manage_guild")
    async def automodword_remove(self, interaction: discord.Interaction, word: str):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        cfg = self.bot.db.get_automod_config(interaction.guild.id)
        matches = [w for w in cfg["banned_words"] if w.lower() != word.strip().lower()]
        if len(matches) == len(cfg["banned_words"]):
            await interaction.response.send_message(f"`{word}` isn't currently banned.", ephemeral=True)
            return
        self.bot.db.set_automod_words(interaction.guild.id, matches)
        await interaction.response.send_message(f"Removed `{word.strip()}` from the banned-word filter.", ephemeral=True)

    @automodword.command(name="list", description="List the server's banned words")
    @manager_or_permission("manage_guild")
    async def automodword_list(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        words = self.bot.db.get_automod_config(interaction.guild.id)["banned_words"]
        if not words:
            await interaction.response.send_message("No banned words are configured.", ephemeral=True)
            return
        await interaction.response.send_message(
            "Banned words: " + fit_lines([f"`{w}`" for w in words], sep=", "),
            ephemeral=True,
        )

    @automod.command(name="words", description="Set the banned word list (replaces the current list)")
    @app_commands.describe(words="Comma-separated list of words, e.g. word1, word2, word3")
    @manager_or_permission("manage_guild")
    async def automod_words(self, interaction: discord.Interaction, words: str):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        word_list = [w.strip() for w in words.split(",") if w.strip()]
        self.bot.db.set_automod_words(interaction.guild.id, word_list)
        await interaction.response.send_message(f"Banned word list updated ({len(word_list)} words).")

    @automod.command(name="invites", description="Toggle blocking Discord invite links")
    @manager_or_permission("manage_guild")
    async def automod_invites(self, interaction: discord.Interaction, block: bool):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        self.bot.db.set_automod_invites(interaction.guild.id, block)
        await interaction.response.send_message(f"Invite link blocking is now {'on' if block else 'off'}.")

    @automod.command(name="gifs", description="Toggle blocking GIFs (uploaded, or linked from Tenor/Giphy)")
    @manager_or_permission("manage_guild")
    async def automod_gifs(self, interaction: discord.Interaction, block: bool):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        self.bot.db.set_automod_block_gifs(interaction.guild.id, block)
        await interaction.response.send_message(f"GIF blocking is now {'on' if block else 'off'}.")

    @automod.command(name="status", description="Show current automod settings")
    # Staff-only and ephemeral, like every other /automod command: the exact
    # spam/mention/caps thresholds tell a would-be spammer how to stay just
    # under them, so they shouldn't be readable (or posted publicly) by anyone.
    @manager_or_permission("manage_guild")
    async def automod_status(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        cfg = self.bot.db.get_automod_config(interaction.guild.id)
        tiers = self.bot.db.list_automod_escalation_tiers(interaction.guild.id)
        lines = [
            f"Enabled: {'yes' if cfg['enabled'] else 'no'}",
            f"Block invites: {'yes' if cfg['block_invites'] else 'no'}",
            f"Block GIFs: {'yes' if cfg['block_gifs'] else 'no'}",
            f"Banned words: {len(cfg['banned_words'])} configured (alike-words matching: {'on' if cfg['fuzzy_words'] else 'off'})",
            f"Caps: {cfg['caps_percent']}% (min {cfg['caps_min_len']} capital letters)",
            f"Mention spam: {cfg['mention_threshold']} unique mentions per message",
            f"Message spam: {cfg['spam_count']} messages in {cfg['spam_window_seconds']}s",
            f"Duplicate spam: {cfg['duplicate_count']} identical in a row within {cfg['duplicate_window_seconds']}s",
            "Warning window: " + (f"{cfg['violation_window_seconds']}s" if cfg["violation_window_seconds"] > 0 else "never expires"),
        ]
        if tiers:
            lines.append("Escalation tiers:")
            for tier in tiers:
                lines.append(f"  {tier['threshold']} warnings -> {_describe_tier(tier)}")
        else:
            lines.append("Escalation tiers: none configured (add some on the dashboard's AutoMod page)")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @automod.command(name="queue", description="List messages held for review (fuzzy word-filter matches)")
    @manager_or_permission("moderate_members")
    async def automodqueue(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        pending = self.bot.db.list_automod_queue(interaction.guild.id, status="pending", limit=15)
        if not pending:
            await interaction.response.send_message("Nothing pending review.", ephemeral=True)
            return
        lines = []
        for item in pending:
            snippet = item["content_snapshot"][:150]
            lines.append(f"`#{item['id']}` <@{item['user_id']}> in <#{item['channel_id']}>: {snippet}")
        embed = discord.Embed(
            title="AutoMod review queue",
            description=fit_lines(lines, 4000),
            color=discord.Color.orange(),
        )
        embed.set_footer(text="/automod queueconfirm <id> or /automod queuedismiss <id> to resolve one")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @automod.command(name="queueconfirm", description="Confirm a queued match and apply the escalation ladder")
    @app_commands.describe(review_id="The queue entry's number, from /automod queue")
    @manager_or_permission("moderate_members")
    async def automodqueueconfirm(self, interaction: discord.Interaction, review_id: int):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        review = self.bot.db.get_automod_review(interaction.guild.id, review_id)
        if review is None or review["status"] != "pending":
            await interaction.response.send_message(f"No pending review entry #{review_id}.", ephemeral=True)
            return
        member = interaction.guild.get_member(review["user_id"])
        # The ladder can go as far as a ban, so the same rank rule as every
        # other moderation command (and the dashboard's version of this).
        if member is not None and not can_moderate(interaction.user, member):
            await interaction.response.send_message(
                "You can't moderate someone with an equal or higher role than you.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        applied = self.bot.db.resolve_automod_review(interaction.guild.id, review_id, interaction.user.id, "confirmed")
        if not applied:
            await interaction.followup.send("That entry was just resolved by someone else.", ephemeral=True)
            return
        if member is None:
            await interaction.followup.send(
                f"Confirmed #{review_id}, but that member isn't in the server anymore - no action applied.", ephemeral=True
            )
            return
        await self._finalize_queued_violation(interaction.guild, member, review["rule_label"])
        await interaction.followup.send(f"Confirmed #{review_id} - escalation ladder applied if they hit a tier.", ephemeral=True)

    @automod.command(name="queuedismiss", description="Dismiss a queued match with no further action")
    @app_commands.describe(review_id="The queue entry's number, from /automod queue")
    @manager_or_permission("moderate_members")
    async def automodqueuedismiss(self, interaction: discord.Interaction, review_id: int):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        review = self.bot.db.get_automod_review(interaction.guild.id, review_id)
        applied = self.bot.db.resolve_automod_review(interaction.guild.id, review_id, interaction.user.id, "dismissed")
        if not applied:
            await interaction.response.send_message(f"No pending review entry #{review_id}.", ephemeral=True)
            return
        await interaction.response.send_message(f"Dismissed #{review_id}.", ephemeral=True)
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is not None and review is not None:
            embed = discord.Embed(
                description=f"**AutoMod: Queued match dismissed** - <@{review['user_id']}> by {interaction.user.mention}",
                color=discord.Color.light_grey(),
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Reason", value=review["rule_label"], inline=True)
            await logging_cog.log_event(interaction.guild, "automod", embed)

    # ---- detection ----

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        await self._scan(message)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        """Posting something harmless and editing the banned word or invite in
        afterwards must not get past the filter. A link preview loading also
        arrives as an edit, so only changed text counts."""
        if before.content != after.content:
            await self._scan(after, edited=True)

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        """on_message_edit only fires for messages still in the bot's memory,
        so editing an old one used to slip a banned word past the filter."""
        if payload.cached_message is not None or payload.guild_id is None:
            return
        # Pins and link previews arrive as edits too; only a real, recent edit
        # moves the edited time to now.
        edited_at = payload.message.edited_at
        if edited_at is not None and (discord.utils.utcnow() - edited_at).total_seconds() < 60:
            await self._scan(payload.message, edited=True)

    async def _scan(self, message: discord.Message, edited: bool = False) -> None:
        if message.author.bot or message.guild is None:
            return

        cfg = self.bot.db.get_automod_config(message.guild.id)
        if not cfg["enabled"]:
            return

        # AutoMod exemptions are explicit. Having Manage Messages is NOT an
        # automatic bypass; administrators and roles configured in the WebUI
        # are the only exemptions.
        if isinstance(message.author, discord.Member):
            if message.author.guild_permissions.administrator:
                return
            exempt_roles = set(self.bot.db.list_automod_exempt_roles(message.guild.id))
            if exempt_roles.intersection(role.id for role in message.author.roles):
                return

        # Single-message checks (invites, banned words, caps, mentions)
        # don't need history. Spam-rate and duplicate checks do - and need
        # it *before* this message is added to the tracker, or the current
        # message would count as its own history.
        key = (message.guild.id, message.channel.id, message.author.id)
        now = time.time()
        self._prune_trackers(now)
        tracker = self.trackers[key]

        blocked_invites = await self._blocked_invite_codes(message, cfg) if cfg["block_invites"] else []
        invite_mode = cfg["invite_mode"]
        if edited:
            # An edit isn't another message, so it can't be spam or a repeat.
            cfg = {**cfg, "spam_count": 0, "duplicate_count": 0}
        if blocked_invites and invite_mode == "log":
            # Log-only: leave the message up and still run the other rules.
            await self._log_violation(message, "posting a Discord invite link (log only)", queued=False, title="Invite spotted")
            blocked_invites = []
        elif blocked_invites and invite_mode == "delete":
            # Delete-only: message goes, no strike on the escalation ladder.
            if not edited:
                tracker.record(now, message.content)
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            await self._log_violation(message, "posting a Discord invite link (no strike)", queued=False)
            return

        violation = self._check_message(message, cfg, tracker, now, invite_hit=bool(blocked_invites))

        if not edited:
            tracker.record(now, message.content)

        if violation is None:
            return

        reason, queue_for_review, detail = violation
        await self._handle_violation(message, reason, cfg, queue_for_review, detail=detail)

    def _prune_trackers(self, now: float) -> None:
        """Forget people who went quiet. There's one tracker (with message
        text) per person per channel, so on a busy server they only piled up."""
        if now - self._trackers_pruned_at < TRACKER_PRUNE_SECONDS:
            return
        self._trackers_pruned_at = now
        for key, tracker in list(self.trackers.items()):
            if not tracker.timestamps or now - tracker.timestamps[-1] > TRACKER_IDLE_SECONDS:
                del self.trackers[key]

    async def _resolve_invite_guild(self, code: str) -> int | None:
        """Which server an invite code leads to, or None if it can't be
        resolved. Cached so repeated posts of the same code cost nothing."""
        now = time.monotonic()
        hit = self._invite_cache.get(code)
        if hit is not None and hit[1] > now:
            return hit[0]
        guild_id: int | None = None
        try:
            invite = await self.bot.fetch_invite(code, with_counts=False, with_expiration=False)
            guild_id = invite.guild.id if invite.guild is not None else None
        except discord.NotFound:
            guild_id = None  # dead/invalid invite - safe to cache
        except discord.HTTPException:
            return None  # transient failure - don't cache, treat as unknown
        if len(self._invite_cache) >= 1000:
            self._invite_cache.clear()
        self._invite_cache[code] = (guild_id, now + 600)
        return guild_id

    async def _blocked_invite_codes(self, message: discord.Message, cfg: dict) -> list[str]:
        """Invite codes in the message that are NOT allowed. Empty means the
        message is fine (no invites, exempt channel, or everything allowed).
        An invite that can't be resolved is blocked unless its exact code is
        on the allowlist."""
        codes = list(dict.fromkeys(find_invite_codes(message.content)))
        if not codes:
            return []
        db = self.bot.db
        guild = message.guild
        if not channel_scope_ids(message.channel).isdisjoint(db.list_automod_invite_exempt_channels(guild.id)):
            return []
        allow = db.list_automod_invite_allow(guild.id)
        allowed_codes = {value for kind, value in allow if kind == "code"}
        allowed_guilds = {int(value) for kind, value in allow if kind == "guild"}
        vanity = (guild.vanity_url_code or "").lower()
        if cfg["invite_allow_own"]:
            allowed_guilds.add(guild.id)
        blocked = []
        for code in codes:
            if code in allowed_codes:
                continue
            if cfg["invite_allow_own"] and vanity and code.lower() == vanity:
                continue
            if allowed_guilds:
                target = await self._resolve_invite_guild(code)
                if target is not None and target in allowed_guilds:
                    continue
            blocked.append(code)
        return blocked

    def _check_message(self, message: discord.Message, cfg: dict, tracker: UserMessageTracker, now: float, invite_hit: bool | None = None) -> tuple[str, bool, str | None] | None:
        """Returns (reason, queue_for_review, detail) or None if clean.
        detail is staff-only context for the log channel (currently the
        matched banned term and match mode); reason is what the member sees.
        queue_for_review is only ever True for a fuzzy-only banned-word
        match when the guild has opted into queuing those (see
        cfg["queue_fuzzy_matches"]) - every other violation type still
        acts immediately, same as before."""
        content = message.content

        # on_message works out invite_hit asynchronously (allowlist, exempt
        # channels, invite lookups). None = not supplied, fall back to the
        # plain "any invite counts" rule.
        if invite_hit is None:
            invite_hit = bool(cfg["block_invites"] and find_invite_codes(content))
        if invite_hit:
            return ("posting a Discord invite link", False, None)

        gif_identifiers_found = gif_identifiers(
            content,
            attachment_filenames=[a.filename for a in message.attachments],
            attachment_content_types=[a.content_type for a in message.attachments],
        )
        if gif_identifiers_found:
            blocked, allowed = self.bot.db.automod_gif_list_matches(message.guild.id, gif_identifiers_found)
            if blocked:
                return ("posting a GIF on the server's GIF blocklist", False, None)
            if cfg["block_gifs"] and not allowed:
                return ("posting a GIF", False, None)

        banned = contains_banned_word(content, cfg["banned_words"], fuzzy=cfg["fuzzy_words"])
        if banned:
            word, was_fuzzy_only = banned
            queue = was_fuzzy_only and cfg["queue_fuzzy_matches"]
            mode = "alike-words match" if was_fuzzy_only else "exact match"
            # The term itself only goes to the staff log (spoilered), never
            # into the reason that is DM'd to the member.
            return (f"using a banned word ({mode})", queue, f"Banned word, {mode}: ||{word}||")

        if caps_violation(content, cfg["caps_min_len"], cfg["caps_percent"]):
            return ("excessive caps", False, None)

        if len(message.mentions) >= cfg["mention_threshold"] and cfg["mention_threshold"] > 0:
            return ("mentioning too many people at once", False, None)

        if cfg["spam_count"] > 0:
            # +1 to count this message itself alongside its recent history
            recent_count = sliding_window_count(list(tracker.timestamps), now, cfg["spam_window_seconds"]) + 1
            if recent_count >= cfg["spam_count"]:
                return ("sending messages too quickly", False, None)

        if cfg["duplicate_count"] > 0:
            dup_count = count_consecutive_duplicates(
                list(tracker.contents), now, cfg["duplicate_window_seconds"], content
            )
            if dup_count >= cfg["duplicate_count"]:
                return ("repeating the same message", False, None)

        return None

    async def _handle_violation(self, message: discord.Message, reason: str, cfg: dict, queue_for_review: bool = False, detail: str | None = None):
        try:
            await message.delete()
        except discord.HTTPException:
            pass

        if queue_for_review:
            # Hold off on the escalation ladder until a moderator confirms
            # this one - the message is still gone either way (deleted
            # above), only the punishment step waits. content_snapshot
            # preserves what was said since the message itself is gone by
            # the time anyone reviews this.
            self.bot.db.queue_automod_review(
                message.guild.id, message.channel.id, message.author.id, reason, message.content[:1500]
            )
            await self._log_violation(message, reason, queued=True, detail=detail)
            return

        await self._log_violation(message, reason, queued=False, detail=detail)

        now = int(time.time())
        self.bot.db.add_automod_violation(message.guild.id, message.author.id, reason, now)
        self.bot.db.record_member_history(message.guild.id, message.author.id, "automod_violation", self.bot.user.id if self.bot.user else None, reason)

        recent = self.bot.db.count_recent_automod_violations(
            message.guild.id, message.author.id, self.bot.db.violation_window_start(cfg, now)
        )

        tiers = self.bot.db.list_automod_escalation_tiers(message.guild.id)
        tier = next((t for t in tiers if t["threshold"] == recent), None)
        if tier is None and tiers and recent > tiers[-1]["threshold"]:
            # Already past every configured tier (e.g. tiers were edited
            # mid-cycle) - apply the harshest one now rather than never
            # firing again until the window resets.
            tier = tiers[-1]

        if tier is not None and isinstance(message.author, discord.Member):
            await self._apply_escalation_tier(message, tier, reason)
            return

        next_tier = next((t for t in tiers if t["threshold"] > recent), None)
        try:
            if next_tier is not None:
                await message.author.send(
                    f"Your message in **{message.guild.name}** was removed for {reason}. "
                    f"({recent}/{next_tier['threshold']} warnings before you're {ACTION_LABELS[next_tier['action']]})"
                )
            else:
                await message.author.send(
                    f"Your message in **{message.guild.name}** was removed for {reason}. "
                    f"You now have {recent} automod warning(s)."
                )
        except discord.HTTPException:
            pass  # DMs closed - message deletion already happened, nothing more to do

    async def _apply_escalation_tier(self, message: discord.Message, tier: dict, violation_reason: str):
        await self._apply_tier_action(message.guild, message.author, tier, violation_reason, source="Automod")

    async def apply_warn_escalation(self, guild: discord.Guild, member: discord.Member, latest_reason: str) -> str | None:
        """Checks a manually-issued warning (from /warn or the WebUI's "Add
        warning") against the same escalation ladder configured on the
        Automod tab, and applies the matching tier if the member's warning
        count within the configured window lands exactly on one.

        Manual warns and AutoMod violations are stored separately for auditability,
        but the escalation counter combines both tables. The ladder therefore
        sees the same member-level warning history regardless of whether the
        warning came from staff or AutoMod. A resolving punishment advances the
        escalation cycle reset marker without deleting the permanent warning
        history.

        Deliberately only fires on an *exact* threshold match, unlike
        AutoMod's own violation handling - AutoMod clears its violation
        count after a resolving action so "past every tier" is a rare edge
        case (tiers edited mid-cycle). Manual warns are a permanent record
        that's never auto-cleared, so without the exact-match restriction
        every later warning past the last tier would re-trigger the
        harshest punishment forever.
        """
        cfg = self.bot.db.get_automod_config(guild.id)
        recent = self.bot.db.count_recent_escalation_warnings(guild.id, member.id, self.bot.db.violation_window_start(cfg, int(time.time())))
        tiers = self.bot.db.list_automod_escalation_tiers(guild.id)
        tier = next((t for t in tiers if t["threshold"] == recent), None)
        if tier is None:
            return None
        return await self._apply_tier_action(guild, member, tier, latest_reason, source="Warnings")

    async def _apply_tier_action(self, guild: discord.Guild, member: discord.Member, tier: dict, violation_reason: str, source: str) -> str | None:
        action = tier["action"]
        duration = tier["duration_seconds"]
        # Discord refuses audit-log reasons over 512 characters.
        reason = f"{source}: {tier['threshold']} warnings (latest: {violation_reason})"[:500]
        outcome = ACTION_LABELS.get(action, action) + (f" for {format_duration(duration)}" if duration else "")

        # The bot can't message someone who shares no server with it, so a
        # kick or ban is announced to them first (and taken back if it fails).
        notice = await self._notify_tier(guild, member, tier, outcome) if action in REMOVING_ACTIONS else None
        try:
            if action == "warn":
                # A tier action must never create another warning event; doing
                # so double-counts the very threshold that triggered it.
                self.bot.db.record_member_history(guild.id, member.id, "automod_warn_tier", self.bot.user.id if self.bot.user else None, reason)
            elif action == "timeout":
                await member.timeout(discord.utils.utcnow() + datetime.timedelta(seconds=duration), reason=reason)
            elif action == "mute_role":
                moderation_cog = self.bot.get_cog("Moderation")
                if moderation_cog is None:
                    logger.warning("can't apply mute_role tier - Moderation cog isn't loaded")
                    await self._log_tier_failure(guild, member, tier, "Moderation cog isn't loaded")
                    return "Moderation cog isn't loaded"
                ok, why = await moderation_cog.apply_role_mute(member, duration, reason)
                if not ok:
                    logger.warning("automod mute_role tier failed for %s in guild %s: %s", member.id, guild.id, why)
                    await self._log_tier_failure(guild, member, tier, why)
                    return why
            elif action == "kick":
                await member.kick(reason=reason)
            elif action == "ban":
                await guild.ban(member, reason=reason, delete_message_seconds=0)
                self.bot.db.cancel_user_events(guild.id, "unban", member.id)
            elif action == "tempban":
                await guild.ban(member, reason=reason, delete_message_seconds=0)
                scheduler.schedule_unban(self.bot.db, guild.id, member.id, int(time.time()) + duration)
            else:
                logger.warning("unknown automod escalation action %r for guild %s", action, guild.id)
                await self._log_tier_failure(guild, member, tier, f"Unknown escalation action: {action}")
                return f"Unknown escalation action: {action}"
        except discord.Forbidden:
            await self._retract(notice)
            error = f"couldn't {action} the member - missing permission or role hierarchy"
            logger.warning(
                "couldn't %s %s in guild %s - missing permission or role hierarchy",
                action, member.id, guild.id,
            )
            await self._log_tier_failure(guild, member, tier, error)
            return error
        except discord.HTTPException as exc:
            await self._retract(notice)
            error = f"Discord rejected the {action}: {exc}"
            await self._log_tier_failure(guild, member, tier, error)
            return error

        # Every other action either removes the member (kick/ban/tempban)
        # or otherwise restricts them (mute/timeout) - either way that
        # "cycle" of warnings is resolved, so reset the automod count. A
        # "warn" tier is deliberately excluded (see RESOLVING_ACTIONS
        # above) so the member keeps climbing toward whatever tier comes
        # next. This only ever clears AutoMod's own violation count - the
        # `warns` table (manual mod warnings) is a permanent record and is
        # never cleared automatically, from either source.
        if action in RESOLVING_ACTIONS:
            self.bot.db.clear_automod_violations(guild.id, member.id)
            self.bot.db.set_escalation_reset(guild.id, member.id)
        self.bot.db.record_member_history(
            guild.id, member.id, f"automod_{action}", self.bot.user.id if self.bot.user else None,
            reason, f"duration_seconds={duration}" if duration else None,
        )

        if action not in REMOVING_ACTIONS:
            await self._notify_tier(guild, member, tier, outcome)

        await self._log_action(guild, tier, member, violation_reason, source)

    @staticmethod
    async def _notify_tier(guild: discord.Guild, member: discord.Member, tier: dict, outcome: str):
        try:
            return await member.send(
                f"You've been {outcome} in **{guild.name}** after reaching {tier['threshold']} warnings."
            )
        except discord.HTTPException:
            return None  # DMs closed

    @staticmethod
    async def _retract(notice) -> None:
        if notice is not None:
            try:
                await notice.delete()
            except discord.HTTPException:
                pass

    async def _log_tier_failure(self, guild: discord.Guild, member: discord.Member, tier: dict, error: str) -> None:
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None:
            return
        embed = discord.Embed(
            description=f"**AutoMod escalation failed** - {member.mention}",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Tier", value=f"{tier['threshold']} warnings → {ACTION_LABELS.get(tier['action'], tier['action'])}", inline=False)
        embed.add_field(name="Failure", value=error[:1000], inline=False)
        embed.set_footer(text=f"User ID: {member.id}")
        await logging_cog.log_event(guild, "moderation", embed)

    async def _log_violation(self, message: discord.Message, reason: str, queued: bool, title: str | None = None, detail: str | None = None) -> None:
        """Every AutoMod catch, not just the ones that cross an escalation
        threshold - previously only escalations (a small fraction of actual
        catches) showed up in any log channel, so routine filter activity
        was invisible unless someone happened to also cross a punishment
        tier. Separate "automod" category from "moderation" - this is the
        filter doing its job automatically, not a staff-initiated action."""
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None:
            return
        title = title or ("Held for review" if queued else "Message removed")
        embed = discord.Embed(
            description=f"**AutoMod: {title}** - {message.author.mention} ({message.author}) in {message.channel.mention}",
            color=discord.Color.gold() if queued else discord.Color.orange(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Reason", value=reason, inline=True)
        if detail:
            embed.add_field(name="Matched rule", value=detail[:1000], inline=True)
        if message.content:
            embed.add_field(name="Content", value=message.content[:1000], inline=False)
        embed.set_footer(text=f"User ID: {message.author.id}")
        await logging_cog.log_event(message.guild, "automod", embed)

    async def _log_action(self, guild: discord.Guild, tier: dict, member: discord.Member, violation_reason: str, source: str = "Automod"):
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None:
            return
        embed = discord.Embed(
            description=f"**{source}: {_describe_tier(tier)}** - {member.mention} ({member})",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Warnings reached", value=str(tier["threshold"]), inline=True)
        embed.add_field(name="Latest reason", value=violation_reason, inline=True)
        embed.set_footer(text=f"User ID: {member.id}")
        # AutoMod-triggered escalations (including a queued match a
        # moderator later confirmed, source="Automod (reviewed)") are the
        # filter's own pipeline ("automod"); a manual /warn crossing the
        # same ladder is a staff-initiated chain of events ("moderation")
        # even though it runs through this same tier-application code.
        category = "automod" if source.startswith("Automod") else "moderation"
        await logging_cog.log_event(guild, category, embed)


def _describe_tier(tier: dict) -> str:
    label = ACTION_LABELS.get(tier["action"], tier["action"])
    if tier["duration_seconds"]:
        return f"{label} ({format_duration(tier['duration_seconds'])})"
    return label


async def setup(bot: commands.Bot):
    await bot.add_cog(AutoMod(bot))
