# SPDX-License-Identifier: AGPL-3.0-or-later
"""/source - tells anyone using the bot where its source code lives.

Reedmuhn is licensed under the GNU Affero General Public License v3. Section
13 of that license says: if you run a *modified* copy of the program and let
other people interact with it over a network, you must offer those users the
source code of your modified version. A Discord bot is used entirely over a
network, so this command is how a running instance makes that offer.

If you fork Reedmuhn and change it, point SOURCE_CODE_URL at YOUR fork (set it
in .env) - that is what keeps your copy within the license. Leaving it
pointing at the upstream repo would not be an offer of *your* source.
"""
import os

import discord
from discord import app_commands
from discord.ext import commands

DEFAULT_SOURCE_URL = "https://github.com/Reedman27/Reedmuhn-bot"
LICENSE_NAME = "GNU AGPL v3 or later"
LICENSE_URL = "https://www.gnu.org/licenses/agpl-3.0.html"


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
                "under the terms of the license below. Modified versions that are "
                "offered to others over a network must share their source too."
            ),
            color=discord.Color.blurple(),
        )
        embed.add_field(name="Source", value=url, inline=False)
        embed.add_field(name="License", value=f"[{LICENSE_NAME}]({LICENSE_URL})", inline=False)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Source(bot))
