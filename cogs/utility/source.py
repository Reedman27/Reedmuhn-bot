# SPDX-License-Identifier: GPL-2.0-or-later
"""/source - tells anyone using the bot where its source code lives.

This build of Reedmuhn is licensed under the GNU General Public License v2 or
later. The GPL doesn't require a running bot to advertise its source (that is
the AGPL's network clause, which this build deliberately doesn't have), but
pointing people at the code is friendly and cheap.

If you fork and change it, set SOURCE_CODE_URL in .env to YOUR fork so the
link leads to the code that is actually running.
"""
import os

import discord
from discord import app_commands
from discord.ext import commands

DEFAULT_SOURCE_URL = "https://github.com/Reedman27/Reedmuhn-bot"
LICENSE_NAME = "GNU GPL v2 or later"
LICENSE_URL = "https://www.gnu.org/licenses/old-licenses/gpl-2.0.html"


def source_url() -> str:
    """The URL of the source for the running copy (SOURCE_CODE_URL overrides)."""
    return os.getenv("SOURCE_CODE_URL", "").strip() or DEFAULT_SOURCE_URL


class Source(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="source", description="Get a link to the bot's source code and license")
    async def source(self, interaction: discord.Interaction):
        url = source_url()
        embed = discord.Embed(
            title="Source code",
            description=(
                "Reedmuhn is free software. You can read, run, modify and share it "
                "under the terms of the license below. If you pass on a modified "
                "copy, it has to stay open source under the same license."
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Source", value=url, inline=False)
        embed.add_field(name="License", value=f"[{LICENSE_NAME}]({LICENSE_URL})", inline=False)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Source(bot))
