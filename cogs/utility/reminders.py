# SPDX-License-Identifier: AGPL-3.0-or-later
import time

import discord
from discord import app_commands
from discord.ext import commands

from core import scheduler
from core.utils import format_duration, parse_duration


MAX_SECONDS = 5 * 365 * 86400
MAX_PENDING_PER_MEMBER = 25


class Reminders(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="remindme", description="Get a reminder later")
    @app_commands.describe(duration="e.g. 10m, 1h30m, 3 days", message="What to remind you about")
    @app_commands.checks.cooldown(3, 10.0)
    async def remindme(self, interaction: discord.Interaction, duration: str, message: app_commands.Range[str, 1, 1500]):
        try:
            seconds = parse_duration(duration)
        except ValueError:
            await interaction.response.send_message(
                "Couldn't read that duration. Try something like `10m`, `1h30m` or `3 days`.", ephemeral=True
            )
            return
        if not 1 <= seconds <= MAX_SECONDS:
            await interaction.response.send_message("Pick a time between 1 second and 5 years from now.", ephemeral=True)
            return

        if self.bot.db.count_user_reminders(interaction.user.id) >= MAX_PENDING_PER_MEMBER:
            await interaction.response.send_message(
                f"You already have {MAX_PENDING_PER_MEMBER} reminders waiting. Try again after one goes off.", ephemeral=True)
            return

        run_at = int(time.time()) + seconds
        scheduler.schedule_reminder(
            self.bot.db,
            interaction.guild_id or 0,
            run_at,
            interaction.user.id,
            interaction.channel_id,
            message,
        )
        await interaction.response.send_message(f"Got it, I'll remind you in {format_duration(seconds)}.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Reminders(bot))
