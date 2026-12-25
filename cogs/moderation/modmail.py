# SPDX-License-Identifier: AGPL-3.0-or-later
"""Modmail - lets a member DM the bot directly instead of navigating to a
ticket panel inside the server. The bot relays the DM into a private
channel for staff, staff reply in that channel like normal chat, and the
bot relays those replies back to the user as DMs. Closing/blocking is
staff-only.

New channels inherit the configured category's permissions, so a staff-only
category decides who reads modmail. If @everyone can see that category, the
channel is hidden from them anyway (see _private_overwrites).

Since DMs have no guild context, a returning DM either goes to the one
open thread the user already has, or - for a new thread - to whichever
mutual server has modmail enabled. If more than one does, the user is
asked to pick.
"""
import asyncio
import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

from core.utils import fit_lines, manager_or_permission

logger = logging.getLogger("modmail")

MAX_RELAY_BYTES = 25 * 1024 * 1024  # all files of one message together


def _channel_safe_name(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]", "-", name.lower()).strip("-")
    return cleaned or "member"


class Modmail(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # User ID -> state, while that person's thread is being opened.
        self._opening: dict[int, dict] = {}

    # ---- DM side ----

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        if message.guild is None:
            await self._handle_dm(message)
        else:
            await self._handle_guild_reply(message)

    async def _handle_dm(self, message: discord.Message) -> None:
        """Only one DM per person opens a thread at a time. What they send
        while it's being opened waits here and is relayed after, instead of
        opening a second thread or being asked about separately."""
        user_id = message.author.id
        opening = self._opening.get(user_id)
        if opening is not None:
            if not (opening["choosing"] and message.content.strip().isdigit()) and message.id != opening["pick"]:
                opening["waiting"].append(message)
            return

        opening = self._opening[user_id] = {"choosing": False, "pick": None, "waiting": []}
        try:
            channel = await self._deliver_dm(message, opening)
            while channel is not None and opening["waiting"]:
                await self._relay_to_channel(channel, opening["waiting"].pop(0))
        finally:
            self._opening.pop(user_id, None)

    async def _deliver_dm(self, message: discord.Message, opening: dict):
        """Relay a DM, opening a thread if needed. Returns the staff channel,
        or None when it couldn't be delivered (the member has been told)."""
        existing = self.bot.db.get_open_modmail_thread_for_user(message.author.id)
        if existing is not None and self.bot.db.is_modmail_blocked(existing[1], message.author.id):
            # Blocking has to stop a conversation that's already open too.
            await message.channel.send("You're not able to message the staff of that server right now.")
            return None
        if existing is not None:
            _id, guild_id, channel_id, _user_id, _status, _created_at = existing
            guild = self.bot.get_guild(guild_id)
            channel = guild.get_channel(channel_id) if guild else None
            if channel is not None:
                await self._relay_to_channel(channel, message)
                return channel
            # The channel's gone but the DB row never got closed - fall
            # through and let a fresh thread get created instead of
            # dropping the message.
            self.bot.db.close_modmail_thread(_id, None)

        candidates = [
            guild for guild in self.bot.guilds
            if guild.get_member(message.author.id) is not None
            and self.bot.db.get_modmail_config(guild.id)["enabled"]
            and not self.bot.db.is_modmail_blocked(guild.id, message.author.id)
        ]
        if not candidates:
            await message.channel.send("Modmail isn't set up on any server we share, or you're not able to use it there right now.")
            return None

        guild = candidates[0]
        if len(candidates) > 1:
            guild = await self._ask_which_server(message, candidates, opening)
            if guild is None:
                return None

        # With threads open on several servers, the one they picked may
        # already have a channel.
        for row in self.bot.db.list_modmail_threads(guild.id, "open", limit=1000):
            if row[2] == message.author.id:
                channel = guild.get_channel(row[1])
                if channel is not None:
                    await self._relay_to_channel(channel, message)
                    return channel
                self.bot.db.close_modmail_thread(row[0], None)
        return await self._open_thread(guild, message)

    async def _ask_which_server(self, message: discord.Message, candidates: list[discord.Guild], opening: dict) -> discord.Guild | None:
        options = fit_lines([f"{i+1}. {g.name}" for i, g in enumerate(candidates)])
        opening["choosing"] = True
        await message.channel.send(f"You share more than one server with modmail set up - which one is this about? Reply with a number:\n{options}")

        def check(m: discord.Message) -> bool:
            return m.author.id == message.author.id and m.guild is None and m.content.strip().isdigit()

        try:
            reply = await self.bot.wait_for("message", check=check, timeout=60)
        except asyncio.TimeoutError:
            await message.channel.send("Didn't get a pick in time - send your message again when you're ready.")
            return None
        finally:
            opening["choosing"] = False
        opening["pick"] = reply.id

        index = int(reply.content.strip()) - 1
        if not (0 <= index < len(candidates)):
            await message.channel.send("That wasn't one of the numbers listed - send your message again to restart.")
            return None
        return candidates[index]

    def _private_overwrites(self, guild: discord.Guild, category: discord.CategoryChannel) -> dict | None:
        """None (inherit) for a staff-only category. If @everyone can see it,
        what members tell staff would be public, so hide the channel from
        everyone but the bot, Bot Managers and administrators."""
        if not category.permissions_for(guild.default_role).view_channel:
            return None
        allow = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=False), guild.me: allow}
        for role_id in self.bot.db.list_bot_manager_roles(guild.id):
            if (role := guild.get_role(role_id)) is not None:
                overwrites[role] = allow
        return overwrites

    async def _open_thread(self, guild: discord.Guild, message: discord.Message):
        cfg = self.bot.db.get_modmail_config(guild.id)
        category = guild.get_channel(cfg["category_id"]) if cfg["category_id"] else None
        if category is None or not isinstance(category, discord.CategoryChannel):
            await message.channel.send(f"Modmail is enabled on {guild.name} but its category isn't configured right - a staff member needs to check the dashboard.")
            return None

        overwrites = self._private_overwrites(guild, category)
        extra = {"overwrites": overwrites} if overwrites else {}
        try:
            channel = await category.create_text_channel(
                name=f"modmail-{_channel_safe_name(message.author.name)}", **extra,
                reason=f"Modmail opened by {message.author} ({message.author.id})",
            )
        except discord.Forbidden:
            await message.channel.send(f"I don't have permission to open a modmail channel on {guild.name} - a staff member needs to check my permissions.")
            return None
        except discord.HTTPException as exc:
            await message.channel.send(f"Something went wrong opening that on {guild.name}: {exc}")
            return None

        self.bot.db.create_modmail_thread(guild.id, channel.id, message.author.id)

        account_age_days = (discord.utils.utcnow() - message.author.created_at).days
        header = discord.Embed(
            title="New modmail thread",
            description=f"{message.author.mention} ({message.author}) - account created {account_age_days} days ago.",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        if overwrites:
            header.add_field(name="⚠️ Everyone can see this category", inline=False, value=(
                "I hid this channel from members, so only administrators and Bot Manager roles can read it. "
                "Make the category staff-only to choose who else can."))
        header.set_footer(text=f"User ID: {message.author.id} · Reply here to respond · /modmail close when done")
        await channel.send(embed=header)
        await self._relay_to_channel(channel, message)

        await message.channel.send(f"Your message was sent to the staff of **{guild.name}**. They'll reply here.")
        return channel

    async def _relay_to_channel(self, channel: discord.abc.Messageable, message: discord.Message) -> None:
        files, skipped = await self._collect_files(message, channel.guild.filesize_limit)
        content = message.content or ("*(no text - attachment only)*" if files else "*(empty message)*")
        try:
            await self._send_long(channel, f"**{message.author}:** {content}", files)
            if skipped:
                await channel.send(f"⚠️ {skipped} file(s) they sent were too big to pass on.")
                await message.channel.send(f"⚠️ {skipped} file(s) were too big to pass on to staff.")
        except discord.HTTPException:
            logger.warning("modmail: couldn't relay a DM to channel %s", channel.id, exc_info=True)
            await message.channel.send("⚠️ I couldn't pass that on to staff. If it had a large file, try without it.")

    @staticmethod
    async def _collect_files(message: discord.Message, per_file: int) -> tuple[list, int]:
        """(files, how many were left out). Files are held in memory, and anyone
        can DM the bot ten of up to 500 MB each, so sizes are checked first."""
        files, skipped, budget = [], 0, MAX_RELAY_BYTES
        for attachment in message.attachments[:10]:
            if attachment.size > min(per_file, budget):
                skipped += 1
                continue
            budget -= attachment.size
            try:
                files.append(await attachment.to_file())
            except discord.HTTPException:
                skipped += 1
        return files, skipped

    @staticmethod
    async def _send_long(target, text: str, files: list) -> None:
        """Send text plus files. Adding the sender's name can push a message
        over Discord's 2,000 characters, so long ones go out in parts."""
        parts = [text[i:i + 2000] for i in range(0, len(text), 2000)]
        for part in parts[:-1]:
            await target.send(part, allowed_mentions=discord.AllowedMentions.none())
        await target.send(parts[-1], files=files or None, allowed_mentions=discord.AllowedMentions.none())

    # ---- guild side ----

    async def _handle_guild_reply(self, message: discord.Message) -> None:
        if message.content.startswith(("/", "!")):
            return
        thread = self.bot.db.get_modmail_thread_by_channel(message.channel.id)
        if thread is None or thread[4] != "open":
            return

        _id, guild_id, _channel_id, user_id, _status, _created_at = thread
        user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        cfg = self.bot.db.get_modmail_config(guild_id)
        sender_label = "Staff" if cfg["anonymous_staff"] else str(message.author)

        files, skipped = await self._collect_files(message, discord.utils.DEFAULT_FILE_SIZE_LIMIT_BYTES)
        if skipped:
            await message.channel.send(f"⚠️ {skipped} file(s) were too big to pass on.")
            if not files and not message.content:
                return

        try:
            await self._send_long(
                user,
                f"**{sender_label}:** {message.content}" if message.content else f"**{sender_label}** sent an attachment.",
                files)
        except discord.Forbidden:
            await message.channel.send("⚠️ Couldn't deliver that - they likely have DMs closed or have blocked the bot.")
            return
        except discord.HTTPException as exc:
            await message.channel.send(f"⚠️ Couldn't deliver that: {exc}"[:2000])
            return
        try:
            await message.add_reaction("✅")
        except discord.HTTPException:
            pass  # delivered; only the tick is missing

    # ---- staff commands ----

    modmail = app_commands.Group(name="modmail", description="Manage modmail threads", default_permissions=discord.Permissions(manage_guild=True))

    @modmail.command(name="close", description="Close the modmail thread in this channel")
    @app_commands.describe(reason="Optional reason shown to the member")
    @manager_or_permission("manage_guild")
    async def modmail_close(self, interaction: discord.Interaction, reason: app_commands.Range[str, 1, 1000] = None):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        thread = self.bot.db.get_modmail_thread_by_channel(interaction.channel.id)
        if thread is None or thread[4] != "open":
            await interaction.response.send_message("This isn't an open modmail channel.", ephemeral=True)
            return

        thread_id, _guild_id, _channel_id, user_id, _status, _created_at = thread
        await interaction.response.defer()
        self.bot.db.close_modmail_thread(thread_id, interaction.user.id)

        told = False
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        except discord.HTTPException:
            user = None
        if user is not None:
            try:
                closing_note = f" Reason: {reason}" if reason else ""
                await user.send(f"Your modmail thread on **{interaction.guild.name}** was closed.{closing_note} Send another message any time to open a new one.")
                told = True
            except discord.HTTPException:
                pass

        try:
            # Renames are limited to 2 per 10 minutes, and past that the
            # library waits instead of failing.
            await asyncio.wait_for(interaction.channel.edit(name=f"closed-{interaction.channel.name}"[:100]), 8)
        except (discord.HTTPException, asyncio.TimeoutError):
            pass

        await interaction.followup.send("Thread closed." + ("" if told else " I couldn't DM the member to tell them."))

    @modmail.command(name="block", description="Block a member from opening modmail threads")
    @manager_or_permission("manage_guild")
    async def modmail_block(self, interaction: discord.Interaction, user: discord.User, reason: app_commands.Range[str, 1, 1000] = None):
        self.bot.db.block_modmail_user(interaction.guild.id, user.id, interaction.user.id)
        await interaction.response.send_message(f"Blocked {user.mention} from opening modmail here." + (f" Reason: {reason}" if reason else ""),
                                                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True))

    @modmail.command(name="unblock", description="Allow a previously blocked member to use modmail again")
    @manager_or_permission("manage_guild")
    async def modmail_unblock(self, interaction: discord.Interaction, user: discord.User):
        self.bot.db.unblock_modmail_user(interaction.guild.id, user.id)
        await interaction.response.send_message(f"Unblocked {user.mention}.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Modmail(bot))
