# SPDX-License-Identifier: AGPL-3.0-or-later
import json
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import scheduler
from core.utils import format_duration, parse_duration, tempnick_self_allowed, can_moderate, removable_roles_for_strip, restore_stripped_roles


from core.utils import manager_or_permission

logger = logging.getLogger("moderation")

# Replies echo the moderator's reason publicly. Mention the member, but never
# let text in a reason ping @everyone or a role through the bot.
REPLY_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)

class Moderation(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.muted_sync_retry_loop.start()

    def cog_unload(self):
        self.muted_sync_retry_loop.cancel()

    # Moderation commands live under a single /moderation group (with
    # /moderation muterole as a nested subgroup) instead of 11 separate
    # top-level slash commands, to stay well under Discord's 100-top-level
    # command cap.
    moderation = app_commands.Group(name="moderation", description="Moderation: warn, mute, timeout, kick, ban and more")

    @moderation.command(name="purge", description="Delete recent messages, optionally only from one user")
    @app_commands.describe(
        amount="Number of messages to delete (1-1000)",
        user="Only delete messages sent by this member",
        reason="Reason for the cleanup",
    )
    @manager_or_permission("manage_messages")
    async def purge(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000],
        user: discord.Member = None,
        reason: str = "Manual message purge",
    ):
        if interaction.guild is None or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "This command only works in a server text channel.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        deleted = 0
        before = None
        scanned = 0
        fourteen_days = 14 * 86400
        author_counts: dict[int, int] = {}
        author_names: dict[int, str] = {}

        def _record(msg: discord.Message) -> None:
            author_counts[msg.author.id] = author_counts.get(msg.author.id, 0) + 1
            author_names[msg.author.id] = str(msg.author)

        # When a user is supplied, `amount` means matching messages to delete,
        # not messages to scan. This makes /purge behave like Carl's targeted
        # purge rather than requiring moderators to guess how far back to scan.
        while deleted < amount:
            batch_size = min(100, max(100, amount - deleted))
            kwargs = {"limit": batch_size}
            if before is not None:
                kwargs["before"] = before

            messages = [m async for m in interaction.channel.history(**kwargs)]
            if not messages:
                break
            scanned += len(messages)

            targets = messages if user is None else [m for m in messages if m.author.id == user.id]

            recent = [
                m for m in targets[: amount - deleted]
                if (discord.utils.utcnow() - m.created_at).total_seconds() < fourteen_days
            ]
            old = [m for m in targets[: amount - deleted] if m not in recent]

            if recent:
                try:
                    await interaction.channel.delete_messages(recent)
                except (discord.Forbidden, discord.HTTPException):
                    for message in recent:
                        try:
                            await message.delete(reason=reason)
                            deleted += 1
                            _record(message)
                        except (discord.NotFound, discord.Forbidden):
                            pass
                else:
                    deleted += len(recent)
                    for message in recent:
                        _record(message)

            for message in old:
                if deleted >= amount:
                    break
                try:
                    await message.delete(reason=reason)
                    deleted += 1
                    _record(message)
                except (discord.NotFound, discord.Forbidden):
                    pass

            before = messages[-1]
            if len(messages) < batch_size:
                break

        target_text = f" from {user.mention}" if user else ""

        # Carl-style breakdown: who the deleted messages actually belonged
        # to, not just a raw count. Sorted by volume, capped so a purge
        # across a very chatty channel doesn't produce a wall of names.
        breakdown_lines = []
        if author_counts:
            ranked = sorted(author_counts.items(), key=lambda pair: pair[1], reverse=True)
            shown, remainder = ranked[:10], ranked[10:]
            breakdown_lines = [f"• {author_names[uid]} — {count}" for uid, count in shown]
            if remainder:
                remainder_total = sum(count for _uid, count in remainder)
                breakdown_lines.append(f"• …and {len(remainder)} more member{'s' if len(remainder) != 1 else ''} ({remainder_total} message{'s' if remainder_total != 1 else ''})")
        breakdown_text = ("\n" + "\n".join(breakdown_lines)) if breakdown_lines else ""

        await interaction.followup.send(
            f"Deleted **{deleted}** message{'s' if deleted != 1 else ''}{target_text}.{breakdown_text}",
            ephemeral=True,
        )

        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is not None and deleted:
            embed = discord.Embed(
                description=f"**Purge** - deleted {deleted} message(s){target_text}",
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Moderator", value=interaction.user.mention)
            embed.add_field(name="Channel", value=interaction.channel.mention)
            embed.add_field(name="Reason", value=reason)
            if breakdown_lines:
                # Embed fields cap at 1024 chars - fall back to a shorter cut
                # if the breakdown itself is unusually long.
                breakdown_value = "\n".join(breakdown_lines)
                if len(breakdown_value) > 1024:
                    breakdown_value = breakdown_value[:1000] + "\n…"
                embed.add_field(name="Deleted by", value=breakdown_value, inline=False)
            await logging_cog.log_event(interaction.guild, "moderation", embed)

    @moderation.command(name="tempban", description="Temporarily ban a user")
    @app_commands.describe(user="Who to ban", duration="e.g. 10m, 2h, 3d", reason="Reason for the ban")
    @manager_or_permission("ban_members")
    async def tempban(
        self,
        interaction: discord.Interaction,
        user: discord.Member,
        duration: str,
        reason: str = "No reason given",
    ):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        if not can_moderate(interaction.user, user):
            await interaction.response.send_message(
                "You can't moderate someone with an equal or higher role than you.", ephemeral=True
            )
            return

        try:
            seconds = parse_duration(duration)
        except ValueError:
            await interaction.response.send_message(
                "Couldn't parse that duration. Try something like `10m`, `2h`, `3d`.", ephemeral=True
            )
            return

        if seconds < 1 or seconds > 365 * 86400:
            await interaction.response.send_message("Tempban duration must be between 1 second and 365 days.", ephemeral=True)
            return

        # Ban immediately, same as a normal ban.
        try:
            await interaction.guild.ban(user, reason=reason, delete_message_seconds=0)
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't ban that member - check my role is above theirs and I have Ban Members.",
                ephemeral=True,
            )
            return

        # Store the unban time so the background scheduler can unban them
        # later even if the bot restarts before then.
        run_at = int(time.time()) + seconds
        scheduler.schedule_unban(self.bot.db, interaction.guild.id, user.id, run_at)
        case_number = self.bot.db.record_member_history(interaction.guild.id, user.id, "tempban", interaction.user.id, reason, f"duration_seconds={seconds}", is_case=True)

        await interaction.response.send_message(
            f"Banned {user.mention} (Case #{case_number}) for {format_duration(seconds)}. Reason: {reason}",
            allowed_mentions=REPLY_MENTIONS,
        )


    @moderation.command(name="tempnick", description="Temporarily change your nickname (or someone else's, with permission)")
    @app_commands.describe(
        nickname="The temporary nickname",
        duration="e.g. 30m, 1h, 2d (defaults to 30m)",
        user="Change someone else's nickname instead of your own (requires Manage Nicknames)",
    )
    @app_commands.checks.cooldown(3, 30.0)
    async def tempnick(
        self,
        interaction: discord.Interaction,
        nickname: str,
        duration: str = "30m",
        user: discord.Member = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        target = user or interaction.user
        changing_someone_else = target.id != interaction.user.id

        if changing_someone_else:
            if not interaction.user.guild_permissions.manage_nicknames:
                await interaction.response.send_message(
                    "You need the Manage Nicknames permission to change someone else's nickname.",
                    ephemeral=True,
                )
                return
            if not can_moderate(interaction.user, target):
                await interaction.response.send_message(
                    "You can't moderate someone with an equal or higher role than you.", ephemeral=True
                )
                return
        else:
            # Self-service use - governed by this server's configurable
            # tempnick rule (set via the web dashboard), not a Discord
            # permission. Defaults to open to everyone.
            mode = self.bot.db.get_tempnick_mode(interaction.guild.id)
            configured_roles = set(self.bot.db.list_tempnick_roles(interaction.guild.id))
            member_roles = {role.id for role in interaction.user.roles}
            if not tempnick_self_allowed(mode, member_roles, configured_roles):
                await interaction.response.send_message(
                    "You're not allowed to use /tempnick on this server right now.", ephemeral=True
                )
                return

        try:
            seconds = parse_duration(duration)
        except ValueError:
            await interaction.response.send_message(
                "Couldn't parse that duration. Try something like `30m`, `1h`, `2d`.", ephemeral=True
            )
            return

        if seconds < 1 or seconds > 365 * 86400:
            await interaction.response.send_message("Tempnick duration must be between 1 second and 365 days.", ephemeral=True)
            return

        if len(nickname) > 32:
            await interaction.response.send_message("Discord nicknames can be at most 32 characters.", ephemeral=True)
            return

        original_nick = target.nick  # None if they had no nickname override set

        try:
            await target.edit(nick=nickname, reason=f"Tempnick by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't change that nickname - check that my role sits above theirs "
                "and that I have the Manage Nicknames permission.",
                ephemeral=True,
            )
            return

        run_at = int(time.time()) + seconds
        scheduler.schedule_nick_revert(self.bot.db, interaction.guild.id, run_at, target.id, original_nick)

        await interaction.response.send_message(
            f"Changed {target.mention}'s nickname to \"{nickname}\" for {format_duration(seconds)}."
        )

    @moderation.command(name="removetempnick", description="End a member's temporary nickname early and restore their original one")
    @app_commands.describe(user="Whose temp nickname to end early")
    @manager_or_permission("manage_nicknames")
    async def remove_tempnick(self, interaction: discord.Interaction, user: discord.Member):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        event = None
        for event_id, _name, _run_at, data in self.bot.db.list_scheduled_events(interaction.guild.id, "revert_nick"):
            parsed = json.loads(data)
            if parsed["user_id"] == user.id:
                event = (event_id, parsed)
                break

        if event is None:
            await interaction.response.send_message(f"{user.mention} doesn't have a temp nickname pending.", ephemeral=True)
            return

        event_id, parsed = event
        # Try the actual revert BEFORE touching the DB - if this fails, the
        # scheduled event needs to stay in place so the nickname still gets
        # reverted automatically later (e.g. once the role hierarchy is
        # fixed), instead of silently losing the scheduled revert entirely.
        try:
            await user.edit(nick=parsed.get("original_nick"), reason=f"Tempnick ended early by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't change that nickname - check that my role sits above theirs "
                "and that I have the Manage Nicknames permission. The scheduled revert is "
                "still in place and will retry when it's due.",
                ephemeral=True,
            )
            return

        self.bot.db.delete_scheduled_event(event_id, interaction.guild.id)
        await interaction.response.send_message(f"Reverted {user.mention}'s nickname early.")
        await self._log_action(interaction.guild, "Tempnick ended early", user, interaction.user)

    # ---- warns ----

    async def _log_action(self, guild: discord.Guild, action: str, target: discord.Member, moderator: discord.Member, reason: str = None):
        """Sends a moderation-log entry for actions that are purely
        bot/DB-driven (warn, clearwarns, role-based mute/unmute) and so
        never fire a native Discord event the Logging cog's own listeners
        could pick up on their own - unlike a real kick/ban, which already
        gets logged automatically via on_member_remove/on_member_ban."""
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None:
            return
        embed = discord.Embed(
            description=f"**{action}** - {target.mention} ({target})",
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Moderator", value=moderator.mention, inline=True)
        if reason:
            embed.add_field(name="Reason", value=reason, inline=True)
        embed.set_footer(text=f"User ID: {target.id}")
        await logging_cog.log_event(guild, "moderation", embed)

    @moderation.command(name="warn", description="Warn a member")
    @app_commands.describe(user="Who to warn", reason="Why they're being warned", rule="Rule number they broke (see /rule list) - optional")
    @manager_or_permission("moderate_members")
    async def warn(self, interaction: discord.Interaction, user: discord.Member, reason: str, rule: int | None = None):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        if not can_moderate(interaction.user, user):
            await interaction.response.send_message(
                "You can't moderate someone with an equal or higher role than you.", ephemeral=True
            )
            return

        rule_id = None
        if rule is not None:
            found = self.bot.db.get_rule_by_number(interaction.guild.id, rule)
            if found is None:
                await interaction.response.send_message(f"There's no rule #{rule}. Check `/rule list`.", ephemeral=True)
                return
            rule_id = found[0]

        self.bot.db.add_warn(interaction.guild.id, user.id, interaction.user.id, reason, int(time.time()), rule_id=rule_id)
        total = self.bot.db.count_warns(interaction.guild.id, user.id)
        recent_case = self.bot.db.list_cases_for_user(interaction.guild.id, user.id, limit=1)
        case_note = f" (Case #{recent_case[0][0]})" if recent_case else ""

        rule_note = f" (Rule #{rule})" if rule is not None else ""
        await interaction.response.send_message(
            f"Warned {user.mention}{case_note}. Reason: {reason}{rule_note}\nThey now have {total} warning{'s' if total != 1 else ''}.",
            allowed_mentions=REPLY_MENTIONS,
        )
        await self._log_action(interaction.guild, "Warned", user, interaction.user, reason)

        try:
            await user.send(f"You were warned in **{interaction.guild.name}**: {reason}")
        except discord.Forbidden:
            pass  # DMs closed - the mod-facing message above already confirms the warn happened

        automod_cog = self.bot.get_cog("AutoMod")
        if automod_cog is not None:
            await automod_cog.apply_warn_escalation(interaction.guild, user, reason)

    @moderation.command(name="warnings", description="List a member's warnings")
    @app_commands.describe(user="Whose warnings to list")
    @manager_or_permission("moderate_members")
    async def warnings(self, interaction: discord.Interaction, user: discord.Member):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        rows = self.bot.db.list_warns(interaction.guild.id, user.id)
        if not rows:
            await interaction.response.send_message(f"{user.mention} has no warnings.")
            return

        lines = []
        for warn_id, moderator_id, reason, created_at, rule_id, notes in rows:
            when = time.strftime("%Y-%m-%d", time.localtime(created_at))
            line = f"`#{warn_id}` {when} by <@{moderator_id}>: {reason}"
            if rule_id is not None:
                rule_number = self.bot.db.rule_number_for_id(interaction.guild.id, rule_id)
                if rule_number is not None:
                    line += f" (Rule #{rule_number})"
            if notes:
                line += f"\n> {notes}"
            lines.append(line)

        embed = discord.Embed(
            title=f"Warnings for {user.display_name}",
            description="\n".join(lines),
        )
        await interaction.response.send_message(embed=embed)

    @moderation.command(name="clearwarns", description="Clear all warnings for a member")
    @app_commands.describe(user="Whose warnings to clear")
    @manager_or_permission("moderate_members")
    async def clearwarns(self, interaction: discord.Interaction, user: discord.Member):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        removed = self.bot.db.clear_warns(interaction.guild.id, user.id)
        await interaction.response.send_message(f"Cleared {removed} warning{'s' if removed != 1 else ''} for {user.mention}.")
        if removed:
            self.bot.db.record_member_history(interaction.guild.id, user.id, "warnings_cleared", interaction.user.id, None, f"{removed} warning(s) removed")
            await self._log_action(interaction.guild, "Warnings cleared", user, interaction.user, f"{removed} warning(s) removed")

    # ---- mute / unmute ----
    # Role-based mute with a server-configurable role and permission profile.
    # The same configuration is available from the WebUI and Discord.

    muterole = app_commands.Group(name="muterole", description="Configure the server's muted role", parent=moderation)

    async def get_or_create_muted_role(self, guild: discord.Guild) -> discord.Role | None:
        """Return the guild's configured Muted role.

        Channel overwrites are only (re)applied here the first time a role is
        linked - either because it was just created, or because an existing
        "Muted"-named role is being linked for the first time. Once a role is
        already configured, this is a cheap lookup with no channel iteration;
        keeping the policy in sync afterward is the job of the explicit
        /muterole commands, not of every /mute call.
        """
        cfg = self.bot.db.get_guild_config(guild.id)
        role_id = cfg["muted_role_id"]
        if role_id:
            role = guild.get_role(role_id)
            if role is not None:
                return role

        existing = discord.utils.find(lambda r: r.name.lower() == "muted", guild.roles)
        if existing is not None:
            self.bot.db.set_muted_role(guild.id, existing.id)
            await self.apply_muted_role_overwrites(guild, existing)
            return existing

        try:
            role = await guild.create_role(
                name="Muted",
                permissions=discord.Permissions.none(),
                reason="Auto-created by /mute",
            )
        except discord.Forbidden:
            return None

        self.bot.db.set_muted_role(guild.id, role.id)
        await self.apply_muted_role_overwrites(guild, role)
        return role

    async def _apply_muted_policy_to_channel(self, channel, role: discord.Role, cfg: dict, reason: str) -> None:
        """Writes the configured Muted-role denies onto one channel. Only the
        role's own overwrite is touched, so unrelated permissions are left
        exactly as they are."""
        overwrite = channel.overwrites_for(role)
        overwrite.view_channel = False if cfg["muted_deny_view_channel"] else None
        if isinstance(channel, (discord.TextChannel, discord.ForumChannel, discord.CategoryChannel)):
            overwrite.send_messages = False if cfg["muted_deny_send_messages"] else None
            overwrite.add_reactions = False if cfg["muted_deny_reactions"] else None
            overwrite.create_public_threads = False if cfg["muted_deny_threads"] else None
            overwrite.create_private_threads = False if cfg["muted_deny_threads"] else None
        if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            overwrite.connect = False if cfg["muted_deny_connect"] else None
            overwrite.speak = False if cfg["muted_deny_speak"] else None
            overwrite.stream = False if cfg["muted_deny_stream"] else None
        # An overwrite with every field left at None is a no-op -
        # writing it anyway would leave a pointless empty entry for
        # this role in every channel's permission list (visible,
        # confusing clutter in Discord's own UI). Remove it outright
        # instead, same as Emergency lockdown's Unlock does.
        if overwrite.is_empty():
            await channel.set_permissions(role, overwrite=None, reason=reason)
        else:
            await channel.set_permissions(role, overwrite=overwrite, reason=reason)

    async def apply_muted_role_overwrites(self, guild: discord.Guild, role: discord.Role) -> tuple[int, int]:
        cfg = self.bot.db.get_guild_config(guild.id)
        changed = 0
        failed = 0
        for channel in guild.channels:
            try:
                await self._apply_muted_policy_to_channel(channel, role, cfg, "Updated Muted role configuration")
                changed += 1
            except (discord.Forbidden, discord.HTTPException) as exc:
                failed += 1
                # Remember the channels that didn't take, so a rate limit or a
                # momentary permission problem doesn't quietly leave holes in
                # the mute policy until somebody re-runs the command by hand.
                self.bot.db.queue_muted_channel_sync(
                    guild.id, channel.id, role.id, error=f"{type(exc).__name__}: {exc}",
                )
        return changed, failed

    @tasks.loop(minutes=10)
    async def muted_sync_retry_loop(self):
        """Retries Muted-role overwrites that failed during a policy sweep."""
        await self.bot.wait_until_ready()
        # A tasks.Loop dies permanently on an uncaught non-network exception
        # (e.g. a DB error), so the pass is guarded as a whole.
        try:
            await self._run_muted_sync_retry()
        except Exception:
            logger.exception("muted role sync retry pass failed")

    async def _run_muted_sync_retry(self) -> None:
        now = int(time.time())
        for row_id, guild_id, channel_id, role_id, attempts in self.bot.db.list_due_muted_channel_syncs(now):
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue
            role = guild.get_role(role_id)
            channel = guild.get_channel(channel_id)
            if role is None or channel is None:
                self.bot.db.resolve_muted_channel_sync(row_id)
                continue
            if attempts >= 10:
                logger.error(
                    "muted role policy: giving up on channel %s in guild %s after %s attempts",
                    channel_id, guild_id, attempts,
                )
                self.bot.db.resolve_muted_channel_sync(row_id)
                continue
            try:
                await self._apply_muted_policy_to_channel(
                    channel, role, self.bot.db.get_guild_config(guild_id), "Retrying Muted role configuration",
                )
            except (discord.Forbidden, discord.HTTPException) as exc:
                self.bot.db.defer_muted_channel_sync(row_id, now + min(3600, 120 * (2 ** min(attempts, 5))), str(exc))
                continue
            self.bot.db.resolve_muted_channel_sync(row_id)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Reconciles a strip-mute role stash when somebody rejoins.

        If a member left while strip-muted, the scheduled unmute fired against
        a member who wasn't there, so their stashed roles stayed in the
        database indefinitely. On rejoin: if their mute is still pending, leave
        the stash alone (the scheduler will restore it at expiry); if it has
        already expired, give the roles back now. restore_stripped_roles does
        the filtering - deleted roles, managed roles, roles that have moved
        above the bot, and roles sticky-roles already restored are all skipped.
        """
        if not self.bot.db.get_stripped_roles(member.guild.id, member.id):
            return
        if self.bot.db.has_pending_unmute(member.guild.id, member.id):
            return  # still muted - the scheduled unmute owns the restore
        await restore_stripped_roles(
            self.bot.db, member.guild, member, reason="Restoring roles stripped by an expired mute",
        )

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        """Applies the configured Muted-role policy to channels created after
        the policy was set.

        Without this, the sweep only ever covered channels that existed at
        configuration time: any channel made afterwards had no Muted overwrite,
        so a muted member could talk or join there depending on the server's
        normal permissions. Only the Muted role's own overwrite is written,
        and a channel that inherits from a category the policy already covers
        still gets its own explicit deny, which is what makes it robust
        against later category changes.
        """
        guild = channel.guild
        role_id = self.bot.db.get_guild_config(guild.id).get("muted_role_id")
        if not role_id:
            return
        role = guild.get_role(role_id)
        if role is None:
            return
        try:
            await self._apply_muted_policy_to_channel(
                channel, role, self.bot.db.get_guild_config(guild.id), "Applying Muted role policy to new channel",
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            logger.warning(
                "muted role policy: couldn't apply to new channel %s in guild %s (%s) - queued for retry",
                channel.id, guild.id, exc,
            )
            self.bot.db.queue_muted_channel_sync(guild.id, channel.id, role.id, error=str(exc))

    @muterole.command(name="create", description="Create or repair the server's Muted role")
    @manager_or_permission("manage_guild")
    async def muterole_create(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        # Defer up front: get_or_create_muted_role may need to create the role
        # and sweep every channel, which can exceed Discord's 3-second deadline.
        await interaction.response.defer()
        role = await self.get_or_create_muted_role(interaction.guild)
        if role is None:
            await interaction.followup.send("I need Manage Roles to create the Muted role.", ephemeral=True)
            return
        if interaction.guild.me and role.position >= interaction.guild.me.top_role.position:
            await interaction.followup.send("The Muted role is not below my bot role. Move my bot role higher first.", ephemeral=True)
            return
        changed, failed = await self.apply_muted_role_overwrites(interaction.guild, role)
        await interaction.followup.send(
            f"Muted role is {role.mention}. Applied the current mute policy to {changed} channel(s)"
            + (f"; {failed} could not be updated." if failed else ".")
        )

    # Presets bundle the six granular toggles above into the three "shapes"
    # of mute people usually ask for. They just write the same settings the
    # checkboxes would - not a separate mechanism - so the dashboard's
    # Moderation page still shows and can further tweak the result afterward.
    MUTE_PRESETS = {
        "visible_no_talk": dict(  # A: see everything, can join VC, can't talk anywhere
            deny_send_messages=True, deny_reactions=True, deny_threads=True,
            deny_connect=False, deny_speak=True, deny_stream=True, deny_view_channel=False,
        ),
        "visible_no_voice_no_type": dict(  # B: see everything, can't join VC, can't type
            deny_send_messages=True, deny_reactions=True, deny_threads=True,
            deny_connect=True, deny_speak=True, deny_stream=True, deny_view_channel=False,
        ),
        "fully_isolated": dict(  # C: can't see or join anything
            deny_send_messages=True, deny_reactions=True, deny_threads=True,
            deny_connect=True, deny_speak=True, deny_stream=True, deny_view_channel=True,
        ),
    }

    @muterole.command(name="preset", description="Apply one of the common Muted role presets")
    @app_commands.describe(preset="Which preset to apply")
    @app_commands.choices(preset=[
        app_commands.Choice(name="Can see channels + join VC, but can't talk anywhere", value="visible_no_talk"),
        app_commands.Choice(name="Can see channels, can't join VC or type", value="visible_no_voice_no_type"),
        app_commands.Choice(name="Fully isolated - can't see or join anything", value="fully_isolated"),
    ])
    @manager_or_permission("manage_guild")
    async def muterole_preset(self, interaction: discord.Interaction, preset: app_commands.Choice[str]):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        self.bot.db.set_muted_settings(interaction.guild.id, **self.MUTE_PRESETS[preset.value])
        await interaction.response.defer()
        role = await self.get_or_create_muted_role(interaction.guild)
        if role is None:
            await interaction.followup.send("Settings saved, but I couldn't find/create the Muted role. Use `/moderation muterole create` after granting Manage Roles.", ephemeral=True)
            return
        changed, failed = await self.apply_muted_role_overwrites(interaction.guild, role)
        await interaction.followup.send(
            f"Applied \"{preset.name}\" to {changed} channel(s)"
            + (f"; {failed} could not be updated." if failed else ".")
        )

    async def apply_role_mute(self, member: discord.Member, seconds: int, reason: str) -> tuple[bool, str]:
        """Gives `member` the guild's configured (or auto-created) Muted
        role for `seconds`, scheduling the removal. Shared by /mute and by
        AutoMod's escalation tiers so both go through the exact same
        role-lookup, hierarchy check, and scheduling logic.

        If the guild has strip-roles muting turned on, this also strips
        every other removable role from the member (stashing them in the
        db) so a member can't lean on some other role's permission
        overwrites to get around the Muted role - the stash is restored by
        restore_stripped_roles() wherever the mute ends (auto-expiry,
        /unmute, or the WebUI).

        Returns (True, "") on success, or (False, human_readable_reason) on
        failure - the caller decides how to surface that (an interaction
        reply for /mute, a log line for AutoMod).
        """
        guild = member.guild
        role = await self.get_or_create_muted_role(guild)
        if role is None:
            return False, "couldn't find or create the Muted role"
        if guild.me and role.position >= guild.me.top_role.position:
            return False, "the Muted role is at or above my highest role"

        cfg = self.bot.db.get_guild_config(guild.id)
        if cfg["muted_strip_roles"]:
            stripped = removable_roles_for_strip(guild, member, muted_role_id=role.id)
            kept = [r for r in member.roles if r not in stripped and r.id != role.id]
            try:
                await member.edit(roles=kept + [role], reason=reason)
            except discord.Forbidden:
                return False, "missing permission or role hierarchy to strip roles and add the Muted role"
            if stripped:
                self.bot.db.save_stripped_roles(guild.id, member.id, [r.id for r in stripped])
        else:
            try:
                await member.add_roles(role, reason=reason)
            except discord.Forbidden:
                return False, "missing permission or role hierarchy to add the Muted role"

        run_at = int(time.time()) + seconds
        scheduler.schedule_role_unmute(self.bot.db, guild.id, run_at, member.id, role.id)
        return True, ""

    @moderation.command(name="mute", description="Temporarily mute a member with the server's configured Muted role")
    @app_commands.describe(user="Member to mute", duration="How long, e.g. 10m, 1h, 1d", reason="Why the member is being muted")
    @manager_or_permission("moderate_members")
    async def mute(self, interaction: discord.Interaction, user: discord.Member, duration: str, reason: str = "No reason given"):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        if not can_moderate(interaction.user, user):
            await interaction.response.send_message(
                "You can't moderate someone with an equal or higher role than you.", ephemeral=True
            )
            return

        try:
            seconds = parse_duration(duration)
        except ValueError:
            await interaction.response.send_message(
                "Couldn't parse that duration. Try `10m`, `1h`, `1d`, etc.", ephemeral=True
            )
            return

        if seconds < 1 or seconds > 365 * 86400:
            await interaction.response.send_message("Mute duration must be between 1 second and 365 days.", ephemeral=True)
            return

        # Defer before touching the Muted role: on a guild's very first /mute
        # this may create the role and sweep every channel to apply the
        # configured policy, which can exceed Discord's 3-second deadline.
        # On every later /mute the role is already linked and this is a
        # cheap, single lookup - the policy stays in sync via the explicit
        # /muterole commands instead of being reapplied on every mute.
        await interaction.response.defer()

        ok, why = await self.apply_role_mute(user, seconds, reason)
        if not ok:
            await interaction.followup.send(
                f"I couldn't mute that member - {why}.",
                ephemeral=True,
            )
            return

        case_number = self.bot.db.record_member_history(interaction.guild.id, user.id, "mute", interaction.user.id, reason, f"duration_seconds={seconds}", is_case=True)

        cfg = self.bot.db.get_guild_config(interaction.guild.id)
        strip_note = " and stripped their other roles for the duration" if cfg["muted_strip_roles"] else ""
        await interaction.followup.send(
            f"Muted {user.mention} (Case #{case_number}) for {format_duration(seconds)}{strip_note}. Reason: {reason}",
            allowed_mentions=REPLY_MENTIONS,
        )
        await self._log_action(interaction.guild, f"Muted ({format_duration(seconds)})", user, interaction.user, reason)

    @moderation.command(name="unmute", description="Remove a member's Muted role")
    @app_commands.describe(user="Who to unmute")
    @manager_or_permission("moderate_members")
    async def unmute(self, interaction: discord.Interaction, user: discord.Member):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        cfg = self.bot.db.get_guild_config(interaction.guild.id)
        role = interaction.guild.get_role(cfg["muted_role_id"]) if cfg["muted_role_id"] else None

        if role is None or role not in user.roles:
            await interaction.response.send_message(f"{user.mention} doesn't have the Muted role.", ephemeral=True)
            return

        try:
            await user.remove_roles(role, reason=f"Unmuted by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't remove that member's Muted role - check my role is above theirs.", ephemeral=True
            )
            return

        await restore_stripped_roles(self.bot.db, interaction.guild, user, reason=f"Unmuted by {interaction.user}")

        self.bot.db.record_member_history(interaction.guild.id, user.id, "unmute", interaction.user.id, "Manual unmute")
        await interaction.response.send_message(f"Unmuted {user.mention}.")
        await self._log_action(interaction.guild, "Unmuted", user, interaction.user)

    # ---- ban / unban / timeout / untimeout ----
    # These go through the same code as the dashboard's moderation queue
    # (DashboardModeration.run_mod_action), so permission and rank checks,
    # case numbers and log entries are identical wherever the action starts.

    async def _shared_action(self, interaction: discord.Interaction, user_id: int, action: str,
                             duration_seconds: int | None, reason: str) -> tuple[str | None, int | None]:
        runner = self.bot.get_cog("DashboardModeration")
        if runner is None:
            return "Moderation actions aren't available right now (a bot module failed to load). Tell the bot owner.", None
        return await runner.run_mod_action(interaction.guild.id, user_id, action, duration_seconds, reason,
                                           requested_by=interaction.user.id, source="discord")

    async def _run_and_reply(self, interaction: discord.Interaction, user_id: int, action: str,
                             duration_seconds: int | None, reason: str, success) -> None:
        """Defer, run the shared action, then edit the deferred reply.

        The action can take several Discord calls (looking people up, the
        ban itself, the log embed), which can pass Discord's 3-second reply
        deadline. Deferring first means the reply never expires after the
        action already happened. ``success`` builds the message from the
        case number."""
        await interaction.response.defer(thinking=True)
        error, case_number = await self._shared_action(interaction, user_id, action, duration_seconds, reason)
        await interaction.edit_original_response(
            content=error or success(case_number), allowed_mentions=REPLY_MENTIONS)

    @staticmethod
    def _case(case_number: int | None) -> str:
        return f" (Case #{case_number})" if case_number else ""

    @moderation.command(name="ban", description="Ban someone, even if they've already left the server")
    @app_commands.describe(user="Who to ban (pick a member, or paste a user ID)", reason="Reason for the ban")
    @manager_or_permission("ban_members")
    async def ban(self, interaction: discord.Interaction, user: discord.User, reason: str = "No reason given"):
        await self._run_and_reply(interaction, user.id, "ban", None, reason,
                                  lambda case: f"Banned {user.mention}{self._case(case)}. Reason: {reason}")

    @moderation.command(name="unban", description="Lift a ban")
    @app_commands.describe(user="Who to unban (paste their user ID)", reason="Why the ban is being lifted")
    @manager_or_permission("ban_members")
    async def unban(self, interaction: discord.Interaction, user: discord.User, reason: str = "No reason given"):
        await self._run_and_reply(interaction, user.id, "unban", None, reason,
                                  lambda _case: f"Unbanned {user.mention}. Reason: {reason}")

    @moderation.command(name="timeout", description="Time out a member so they can't talk for a while (up to 28 days)")
    @app_commands.describe(user="Who to time out", duration="How long, e.g. 10m, 1h, 1d", reason="Reason for the timeout")
    @manager_or_permission("moderate_members")
    async def timeout(self, interaction: discord.Interaction, user: discord.Member, duration: str,
                      reason: str = "No reason given"):
        try:
            seconds = parse_duration(duration)
        except ValueError:
            await interaction.response.send_message(
                "Couldn't read that duration. Try something like `10m`, `2h` or `3d`.", ephemeral=True)
            return
        await self._run_and_reply(
            interaction, user.id, "timeout", seconds, reason,
            lambda case: f"Timed out {user.mention}{self._case(case)} for {format_duration(seconds)}. Reason: {reason}")

    @moderation.command(name="untimeout", description="End a member's timeout early")
    @app_commands.describe(user="Whose timeout to end", reason="Why it's being ended early")
    @manager_or_permission("moderate_members")
    async def untimeout(self, interaction: discord.Interaction, user: discord.Member, reason: str = "No reason given"):
        if not user.is_timed_out():
            await interaction.response.send_message(f"{user.mention} isn't timed out.", ephemeral=True)
            return
        await self._run_and_reply(interaction, user.id, "untimeout", None, reason,
                                  lambda _case: f"Ended {user.mention}'s timeout. Reason: {reason}")

    # ---- kick ----

    @moderation.command(name="kick", description="Kick a member")
    @app_commands.describe(user="Who to kick", reason="Reason for the kick")
    @manager_or_permission("kick_members")
    async def kick(self, interaction: discord.Interaction, user: discord.Member, reason: str = "No reason given"):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        if not can_moderate(interaction.user, user):
            await interaction.response.send_message(
                "You can't moderate someone with an equal or higher role than you.", ephemeral=True
            )
            return

        try:
            await user.kick(reason=reason)
        except discord.Forbidden:
            await interaction.response.send_message(
                "I can't kick that member - check my role is above theirs.", ephemeral=True
            )
            return

        case_number = self.bot.db.record_member_history(interaction.guild.id, user.id, "kick", interaction.user.id, reason, is_case=True)
        await interaction.response.send_message(f"Kicked {user.mention} (Case #{case_number}). Reason: {reason}",
                                                allowed_mentions=REPLY_MENTIONS)


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
