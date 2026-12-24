# SPDX-License-Identifier: AGPL-3.0-or-later
"""/help [topic]: what the bot can do, built from the live command tree so it
can't drift out of date. Commands a server hides from you with
default_permissions are left out of the list (they'd only be refused)."""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

MAX_FIELD = 1024


def _visible(command, permissions: discord.Permissions | None) -> bool:
    """False when the command's default_permissions say this person can't
    use it. Server admins can override these in Integrations settings, and
    the in-command checks still apply, so this only tidies the list."""
    required = getattr(command, "default_permissions", None)
    if required is None or permissions is None:
        return True
    return permissions.administrator or required.is_subset(permissions)


def _leaves(command, prefix: str = ""):
    """(qualified name, description) for every runnable leaf under a group."""
    name = f"{prefix}{command.name}"
    if isinstance(command, app_commands.Group):
        for child in command.commands:
            yield from _leaves(child, name + " ")
    else:
        yield name, command.description or ""


def _chunks(lines: list[str]) -> list[str]:
    chunks, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > MAX_FIELD:
            chunks.append(current)
            current = ""
        current += line + "\n"
    if current:
        chunks.append(current)
    return chunks


class Help(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _top_level(self, permissions: discord.Permissions | None, in_server: bool = True) -> list:
        commands_ = [c for c in self.bot.tree.get_commands(type=discord.AppCommandType.chat_input)
                     if _visible(c, permissions) and (in_server or not getattr(c, "guild_only", False))]
        return sorted(commands_, key=lambda c: c.name)

    async def topic_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.lower()
        return [app_commands.Choice(name=f"/{c.name}", value=c.name)
                for c in self._top_level(interaction.permissions, interaction.guild_id is not None) if current in c.name][:25]

    @app_commands.command(name="help", description="See what the bot can do, or the commands in one group")
    @app_commands.describe(topic="A command group to look inside, e.g. music or moderation")
    @app_commands.autocomplete(topic=topic_autocomplete)
    async def help(self, interaction: discord.Interaction, topic: str | None = None):
        permissions = interaction.permissions
        in_server = interaction.guild_id is not None
        visible = self._top_level(permissions, in_server)
        if topic:
            command = next((c for c in visible if c.name == topic.strip().lstrip("/").lower()), None)
            if command is None:
                await interaction.response.send_message(
                    f"There's no command group called `{topic}` that you can use. Try `/help` on its own.",
                    ephemeral=True)
                return
            embed = discord.Embed(title=f"/{command.name}", description=command.description or None,
                                  color=discord.Color.blurple())
            lines = [f"`/{name}`: {description}" for name, description in _leaves(command)]
            for i, chunk in enumerate(_chunks(lines)):
                embed.add_field(name="Commands" if i == 0 else "​", value=chunk, inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        embed = discord.Embed(
            title="What I can do",
            description=("Type `/` and a name below, or use `/help topic:<name>` to see everything in a group. "
                         "Server settings are easiest to change on the web dashboard."),
            color=discord.Color.blurple(),
        )
        groups = [f"`/{c.name}`: {c.description}" for c in visible if isinstance(c, app_commands.Group)]
        single = [f"`/{c.name}`: {c.description}" for c in visible if not isinstance(c, app_commands.Group)]
        for title, lines in (("Command groups", groups), ("Commands", single)):
            for i, chunk in enumerate(_chunks(lines)):
                embed.add_field(name=title if i == 0 else "​", value=chunk, inline=False)
        if in_server and permissions is not None and (permissions.manage_guild or permissions.administrator):
            embed.add_field(name="New here?", value="Run `/setup` to see what to turn on first and what needs fixing.",
                            inline=False)
        embed.set_footer(text="Only commands you can use here are listed." if in_server
                         else "Most of my commands only work inside a server.")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Help(bot))
