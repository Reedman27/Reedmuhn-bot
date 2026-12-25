# SPDX-License-Identifier: AGPL-3.0-or-later
import asyncio
import logging

import discord
from discord.ext import commands
from discord import app_commands
from core.utils import manager_or_permission, missing_channel_permissions

STAR = "⭐"

logger = logging.getLogger("starboard")

class Starboard(commands.Cog, name="Starboard"):
    def __init__(self, bot):
        self.bot=bot
        # One in-flight update per source message. Two reaction events landing
        # together used to both see "no starboard message yet" and both post,
        # leaving two starboard entries for one message.
        self._locks: dict[tuple[int, int], asyncio.Lock] = {}

    async def cog_load(self):
        cleared = self.bot.db.release_all_starboard_claims()
        if cleared:
            logger.info("starboard: released %d stale post claim(s) from a previous run", cleared)

    def _lock_for(self, guild_id: int, message_id: int) -> asyncio.Lock:
        return self._locks.setdefault((guild_id, message_id), asyncio.Lock())

    starboard = app_commands.Group(name="starboard", description="Starboard configuration", default_permissions=discord.Permissions(manage_guild=True))

    @starboard.command(name="set", description="Configure the starboard channel and reaction threshold")
    @app_commands.describe(channel="Where starred messages are posted", threshold="Stars required (1-50)")
    @manager_or_permission("manage_guild")
    async def setstarboard(self, interaction: discord.Interaction, channel: discord.TextChannel, threshold: app_commands.Range[int,1,50]=5):
        self.bot.db.set_starboard_config(interaction.guild.id, channel.id, threshold, True)
        problem = missing_channel_permissions(channel, interaction.guild.me, "send_messages", "embed_links", "read_message_history")
        await interaction.response.send_message(
            f"⭐ Starboard enabled in {channel.mention} at **{threshold}** stars." + (f"\n⚠️ {problem}" if problem else ""))

    @starboard.command(name="off", description="Disable the starboard")
    @manager_or_permission("manage_guild")
    async def starboardoff(self, interaction):
        ch, threshold, _ = self.bot.db.get_starboard_config(interaction.guild.id)
        self.bot.db.set_starboard_config(interaction.guild.id, ch, threshold, False)
        await interaction.response.send_message("⭐ Starboard is now disabled.")

    @starboard.command(name="status", description="Show the current starboard configuration")
    @manager_or_permission("manage_guild")
    async def starboardstatus(self, interaction):
        ch, threshold, enabled = self.bot.db.get_starboard_config(interaction.guild.id)
        await interaction.response.send_message(f"⭐ **Starboard:** {'on' if enabled else 'off'}\n**Channel:** {f'<#{ch}>' if ch else 'not set'}\n**Threshold:** {threshold}")

    def _would_expose(self, guild, source, target) -> bool:
        """Whether posting to the board would show the message to people who
        can't read it where it was sent: enough stars in a staff channel must
        not copy it to a public board. Checked for the roles ordinary members
        have (@everyone, and the verification and autorole roles)."""
        if getattr(source, "type", None) == discord.ChannelType.private_thread:
            return True
        if source.is_nsfw() and not target.is_nsfw():
            return True
        role_ids = {self.bot.db.get_verification_config(guild.id)["role_id"],
                    self.bot.db.get_guild_config(guild.id)["autorole_id"]}
        roles = [guild.default_role] + [role for role_id in role_ids if role_id and (role := guild.get_role(role_id))]
        return any(target.permissions_for(role).view_channel and not source.permissions_for(role).view_channel
                   for role in roles)

    async def _update(self, payload):
        if payload.guild_id is None or payload.emoji.name != STAR:
            return
        async with self._lock_for(payload.guild_id, payload.message_id):
            try:
                await self._update_locked(payload)
            finally:
                lock = self._locks.get((payload.guild_id, payload.message_id))
                if lock is not None and not lock._waiters:
                    self._locks.pop((payload.guild_id, payload.message_id), None)

    async def _update_locked(self, payload):
        guild=self.bot.get_guild(payload.guild_id)
        if guild is None: return
        channel_id, threshold, enabled=self.bot.db.get_starboard_config(guild.id)
        if not enabled or not channel_id or payload.emoji.name != STAR: return
        if payload.channel_id == channel_id: return
        try:
            source=guild.get_channel_or_thread(payload.channel_id) or await guild.fetch_channel(payload.channel_id)
            message=await source.fetch_message(payload.message_id)
        except (discord.HTTPException, discord.InvalidData): return
        if message.author.bot: return
        reaction=next((r for r in message.reactions if str(r.emoji)==STAR), None)
        count=reaction.count if reaction else 0
        existing=self.bot.db.get_starboard_message(guild.id,message.id)
        target=guild.get_channel(channel_id)
        if target is None: return
        if count < threshold:
            if existing:
                if existing[0] == 0:
                    # An unfulfilled claim from a send that never completed.
                    self.bot.db.release_starboard_claim(guild.id, message.id)
                    return
                try:
                    old=await target.fetch_message(existing[0])
                    await old.delete()
                except discord.NotFound:
                    pass  # already gone - safe to forget
                except (discord.Forbidden, discord.HTTPException) as exc:
                    # Keep the tracking row: dropping it here left an orphaned
                    # starboard post that the bot no longer knew about, so it
                    # could never be edited or removed later.
                    logger.warning(
                        "starboard: couldn't delete post %s in guild %s (%s) - keeping the record for a later attempt",
                        existing[0], guild.id, exc,
                    )
                    return
                self.bot.db.delete_starboard_message(guild.id,message.id)
            return
        if self._would_expose(guild,source,target): return
        embed=discord.Embed(description=message.content[:3900] if message.content else "*(no text)*", color=discord.Color.gold(), timestamp=message.created_at)
        embed.set_author(name=message.author.display_name, icon_url=message.author.display_avatar.url)
        embed.add_field(name="Jump to message", value=f"[Open in Discord]({message.jump_url})", inline=False)
        if message.attachments:
            first=message.attachments[0]
            if first.content_type and first.content_type.startswith("image/"): embed.set_image(url=first.url)
            elif not message.content: embed.description=f"[Attachment]({first.url})"
        content=f"⭐ **{count}** • <#{message.channel.id}>"
        if existing and existing[0]:
            try:
                old=await target.fetch_message(existing[0])
                await old.edit(content=content,embed=embed)
                self.bot.db.upsert_starboard_message(guild.id,message.id,old.id,target.id,count)
            except discord.NotFound:
                # Somebody deleted the starboard post - drop the stale record so
                # the next reaction recreates it instead of failing forever.
                self.bot.db.delete_starboard_message(guild.id,message.id)
            except discord.HTTPException as exc:
                logger.warning("starboard: couldn't edit post %s in guild %s: %s", existing[0], guild.id, exc)
            return
        # Claim the source message in SQLite *before* sending, so a concurrent
        # reaction event can't post a second copy.
        if not self.bot.db.claim_starboard_post(guild.id, message.id, target.id, count):
            return
        try:
            posted=await target.send(content=content,embed=embed,allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as exc:
            self.bot.db.release_starboard_claim(guild.id, message.id)
            logger.warning("starboard: couldn't post message %s in guild %s: %s", message.id, guild.id, exc)
            return
        self.bot.db.upsert_starboard_message(guild.id,message.id,posted.id,target.id,count)

    @commands.Cog.listener()
    async def on_raw_reaction_add(self,payload): await self._update(payload)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self,payload): await self._update(payload)

async def setup(bot): await bot.add_cog(Starboard(bot))
