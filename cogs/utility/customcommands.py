# SPDX-License-Identifier: AGPL-3.0-or-later
import time

import discord
from discord import app_commands
from discord.ext import commands


from core.utils import fit_lines, manager_or_permission

class CustomCommands(commands.Cog):
    TRIGGER_COOLDOWN_SECONDS = 3

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # In-memory per (guild, user) cooldown so someone can't flood a
        # channel by rapidly repeating a trigger message. Not persisted -
        # losing this on restart just means a very brief cold start.
        self._trigger_cooldowns: dict = {}

    customcommand = app_commands.Group(name="customcommand", description="Manage per-server custom text commands")

    @customcommand.command(name="add", description="Add a custom command")
    @app_commands.describe(trigger="e.g. !rules", response="What the bot replies with")
    @manager_or_permission("manage_guild")
    async def addcommand(self, interaction: discord.Interaction, trigger: app_commands.Range[str, 1, 100], response: app_commands.Range[str, 1, 2000]):
        if interaction.guild is None:
            await interaction.response.send_message("Only works in a server.", ephemeral=True)
            return
        trigger = trigger.strip()
        if not trigger:
            await interaction.response.send_message("The trigger can't be only spaces.", ephemeral=True)
            return
        if not response.strip():
            await interaction.response.send_message("The response can't be only spaces.", ephemeral=True)
            return
        if self.bot.db.guild_limit_reached("custom_commands", interaction.guild.id, trigger=trigger):
            await interaction.response.send_message("This server already has the maximum number of custom commands. Remove one first.", ephemeral=True)
            return
        self.bot.db.add_custom_command(interaction.guild.id, trigger, response)
        await interaction.response.send_message(
            f"Added. When someone's whole message is `{trigger}`, I'll reply with:\n{response}"[:2000],
            allowed_mentions=discord.AllowedMentions.none())

    @customcommand.command(name="remove", description="Remove a custom command")
    @app_commands.describe(trigger="The trigger to remove")
    @manager_or_permission("manage_guild")
    async def removecommand(self, interaction: discord.Interaction, trigger: str):
        if interaction.guild is None:
            await interaction.response.send_message("Only works in a server.", ephemeral=True)
            return
        trigger = trigger.strip()
        # Triggers work in any case, so "!rules" also removes a saved "!Rules".
        saved = [t for t, _response in self.bot.db.list_custom_commands(interaction.guild.id)]
        if trigger not in saved:
            trigger = next((t for t in saved if t.lower() == trigger.lower()), trigger)
        removed = self.bot.db.remove_custom_command(interaction.guild.id, trigger)
        msg = f"Removed `{trigger}`" if removed else f"No custom command called `{trigger}`"
        await interaction.response.send_message(msg[:2000], allowed_mentions=discord.AllowedMentions.none())

    @customcommand.command(name="list", description="List this server's custom commands")
    async def listcommands(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("Only works in a server.", ephemeral=True)
            return
        rows = self.bot.db.list_custom_commands(interaction.guild.id)
        if not rows:
            content = "No custom commands set up yet. Add one with `/customcommand add`."
        else:
            content = fit_lines([f"`{trigger}` -> {response}" for trigger, response in rows])
        await interaction.response.send_message(content, allowed_mentions=discord.AllowedMentions.none())

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        response = self.bot.db.lookup_custom_command(message.guild.id, message.content)
        if not response:
            return

        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        if now - self._trigger_cooldowns.get(key, 0) < self.TRIGGER_COOLDOWN_SECONDS:
            return  # cooldown active - ignore silently rather than reply with an error, to avoid adding to the spam
        if len(self._trigger_cooldowns) > 1000:
            self._trigger_cooldowns = {k: t for k, t in self._trigger_cooldowns.items() if now - t < self.TRIGGER_COOLDOWN_SECONDS}
        self._trigger_cooldowns[key] = now

        try:
            await message.channel.send(
                response,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            return  # can't post in this channel
        self.bot.db.record_bot_event(
            "command.completed",
            message.guild.id,
            message.author.id,
            message.id,
            {"command": message.content.split(maxsplit=1)[0], "kind": "custom"},
            source="custom_command",
            status="success",
            correlation_id=f"msg_{message.id}",
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(CustomCommands(bot))
