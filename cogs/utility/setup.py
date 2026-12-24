# SPDX-License-Identifier: AGPL-3.0-or-later
"""/setup: a check-up for whoever runs the server, plus a short hello when
the bot joins one. It says what's stopping features from working and what
isn't turned on yet, each with the exact next step.

Nothing here changes a setting. The dashboard's Quickstart page has the same
checklist (webui/main.py: setup_checklist); the two run in separate
containers, so they can't share the code.
"""
from __future__ import annotations

import logging
import os
from urllib.parse import urlsplit

import discord
from discord import app_commands
from discord.ext import commands

from core.utils import fit_lines, manager_or_permission

logger = logging.getLogger("setup")

# Permission -> what stops working without it.
NEEDED_PERMISSIONS = {
    "view_channel": "seeing channels at all",
    "send_messages": "everything the bot posts",
    "embed_links": "logs, menus and most replies",
    "attach_files": "welcome cards",
    "add_reactions": "reaction roles, polls and giveaways",
    "read_message_history": "reaction roles and purges",
    "manage_messages": "purges and AutoMod deleting messages",
    "manage_roles": "autorole, verification, mutes, level roles",
    "manage_channels": "tickets, temporary voice, lockdowns",
    "moderate_members": "timeouts",
    "kick_members": "kicks",
    "ban_members": "bans and tempbans",
    "view_audit_log": "Anti-Nuke and logs",
    "move_members": "temporary voice",
    "manage_guild": "invite tracking",
}


def dashboard_url(environ=os.environ) -> str | None:
    """DASHBOARD_URL, or else the site the dashboard's login returns to."""
    explicit = environ.get("DASHBOARD_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    parts = urlsplit(environ.get("DISCORD_REDIRECT_URI", "").strip())
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else None


def missing_permissions(me: discord.Member) -> list[str]:
    granted = me.guild_permissions
    if granted.administrator:
        return []
    return [f"**{name.replace('_', ' ').title()}** ({use})"
            for name, use in NEEDED_PERMISSIONS.items() if not getattr(granted, name)]


def problems(db, guild: discord.Guild) -> list[str]:
    """Things already set up that can't work the way they are."""
    found = []
    missing = missing_permissions(guild.me)
    if missing:
        found.append("I'm missing permissions: " + ", ".join(missing)
                     + ".\n→ Server Settings > Roles > my role > Permissions.")

    config = db.get_guild_config(guild.id)
    verification = db.get_verification_config(guild.id)
    tickets = db.get_ticket_config(guild.id)

    for label, role_id in (("autorole", config["autorole_id"]),
                           ("verified role", verification["role_id"] if verification["enabled"] else None),
                           ("Muted role", config["muted_role_id"])):
        if not role_id:
            continue
        role = guild.get_role(role_id)
        if role is None:
            found.append(f"The {label} was deleted. Pick a new one.")
        elif role >= guild.me.top_role:
            found.append(f"I can't give out {role.mention} (the {label}) because it's above my own role.\n"
                         "→ Server Settings > Roles, and drag my role above it.")

    for label, channel_id, fix in (
        ("welcome", config["welcome_channel_id"], "the dashboard's Welcome page"),
        ("birthday", config["birthday_channel_id"], "`/birthday channel`"),
        ("verification", verification["channel_id"] if verification["enabled"] else None, "`/verification set`"),
        ("ticket panel", tickets["panel_channel_id"], "`/ticket setpanel`"),
    ):
        if not channel_id:
            continue
        channel = guild.get_channel(channel_id)
        if channel is None:
            found.append(f"The {label} channel was deleted.\n→ Pick a new one with {fix}.")
        elif not (channel.permissions_for(guild.me).view_channel and channel.permissions_for(guild.me).send_messages):
            found.append(f"I can't post in the {label} channel, {channel.mention}.\n"
                         "→ Edit that channel's permissions and allow **View Channel** and **Send Messages** for my role.")

    if tickets["category_id"] and guild.get_channel(tickets["category_id"]) is None:
        found.append("The ticket category was deleted, so nobody can open a ticket.\n→ Run `/ticket setup`.")
    elif tickets["panel_channel_id"] and not tickets["category_id"]:
        found.append("There's a ticket panel, but tickets aren't set up, so its button doesn't work.\n→ Run `/ticket setup`.")
    return found


def checklist(db, guild_id: int) -> list[tuple[bool, str]]:
    """(done, line) for the features most servers want first."""
    config = db.get_guild_config(guild_id)
    greets = bool(config["welcome_channel_id"] and config["welcome_message"]) or bool(config["autorole_id"])
    return [
        (any(db.get_all_log_channels(guild_id).values()),
         "**Logs**: see deleted messages, joins and bans in private channels. `/logging setup`"),
        (bool(db.get_automod_config(guild_id)["enabled"]),
         "**AutoMod**: removes spam and banned words. `/automod toggle`"),
        (bool(db.get_antinuke_config(guild_id)["enabled"]),
         "**Anti-Nuke**: stops a hacked staff account wrecking the server. `/antinuke enable`"),
        (bool(db.get_raid_config(guild_id)["enabled"]),
         "**Raid Detection**: reacts when many accounts join at once. Dashboard > Raid Detection"),
        (greets, "**Welcome**: greet new members or give them a role. `/welcome autorole`, or Dashboard > Welcome"),
        (bool(db.get_ticket_config(guild_id)["category_id"]),
         "**Tickets** (optional): private help channels. `/ticket setup`"),
    ]


def hello_text(guild: discord.Guild, url: str | None) -> str:
    lines = [
        f"👋 Hi, thanks for adding me to **{guild.name}**!",
        "**Admins:** run `/setup` to see what to turn on first and whether I'm missing anything.",
        "**Everyone:** `/help` lists the commands you can use.",
    ]
    if url:
        lines.append(f"Settings are easiest to change on the dashboard: {url}")
    if missing_permissions(guild.me):
        lines.append("⚠️ I don't have all the permissions I need yet. `/setup` shows which.")
    return "\n".join(lines)


def hello_channel(guild: discord.Guild):
    """The system channel if the bot can post there, else the first it can."""
    candidates = ([guild.system_channel] if guild.system_channel else []) + list(guild.text_channels)
    for channel in candidates:
        granted = channel.permissions_for(guild.me)
        if granted.view_channel and granted.send_messages:
            return channel
    return None


class Setup(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup", description="Check what's set up in this server, what's broken, and what to do next")
    @app_commands.default_permissions(manage_guild=True)
    @manager_or_permission("manage_guild")
    async def setup_check(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        broken = problems(self.bot.db, guild)
        steps = checklist(self.bot.db, guild.id)
        embed = discord.Embed(
            title=f"Setup check for {guild.name}"[:256],
            description=fit_lines([f"⚠️ {p}" for p in broken], 3900, "\n\n") if broken
            else "✅ Everything that's set up looks healthy.",
            color=discord.Color.orange() if broken else discord.Color.green(),
        )
        todo = [f"⬜ {line}" for done, line in steps if not done]
        finished = [f"✅ {line.split(':', 1)[0]}" for done, line in steps if done]
        if todo:
            embed.add_field(name="Not turned on yet", value=fit_lines(todo, 1024), inline=False)
        if finished:
            embed.add_field(name="Already on", value=fit_lines(finished, 1024), inline=False)
        if (url := dashboard_url()):
            embed.add_field(name="Dashboard", value=url[:1024], inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        channel = hello_channel(guild) if guild.me is not None else None
        if channel is None:
            return
        try:
            await channel.send(hello_text(guild, dashboard_url()), allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            logger.info("couldn't post the hello message in guild %s", guild.id)


async def setup(bot: commands.Bot):
    await bot.add_cog(Setup(bot))
