# SPDX-License-Identifier: AGPL-3.0-or-later
import logging

import discord
from discord import app_commands
from discord.ext import commands

from core.roles import auto_grant_problem
from core.utils import manager_or_permission

logger = logging.getLogger("stickyroles")


class StickyRoles(commands.Cog):
    """Persist selected member roles across leaves/rejoins.

    Only roles the bot can currently manage are saved/restored. Administrators
    can explicitly exclude roles (for example Staff/Admin roles) so they are
    never restored by this feature.
    """

    sticky = app_commands.Group(
        name="stickyroles",
        description="Configure roles that persist when members leave and rejoin.", default_permissions=discord.Permissions(manage_guild=True)
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @sticky.command(name="enable", description="Enable sticky roles for this server")
    @manager_or_permission("manage_guild")
    async def enable(self, interaction: discord.Interaction):
        self.bot.db.set_sticky_roles_enabled(interaction.guild.id, True)
        await interaction.response.send_message(
            "Sticky roles are now **enabled**. Members' manageable roles will be "
            "saved when they leave and restored when they rejoin."
        )

    @sticky.command(name="disable", description="Disable sticky roles for this server")
    @manager_or_permission("manage_guild")
    async def disable(self, interaction: discord.Interaction):
        self.bot.db.set_sticky_roles_enabled(interaction.guild.id, False)
        await interaction.response.send_message("Sticky roles are now **disabled**.")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        cfg = self.bot.db.get_guild_config(member.guild.id)
        if not cfg["sticky_roles_enabled"]:
            return

        excluded = set(self.bot.db.list_sticky_role_exclusions(member.guild.id))
        bot_member = member.guild.me
        if bot_member is None:
            return

        # Never persist @everyone, managed integration/bot roles, excluded
        # roles, or roles above/equal to the bot's highest role.
        role_ids = [
            role.id
            for role in member.roles
            if role.id != member.guild.id
            and not role.managed
            and role.id not in excluded
            and role < bot_member.top_role
        ]
        self.bot.db.set_sticky_roles(member.guild.id, member.id, role_ids)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        cfg = self.bot.db.get_guild_config(member.guild.id)
        if not cfg["sticky_roles_enabled"]:
            return

        saved = self.bot.db.get_sticky_roles(member.guild.id, member.id)
        if not saved:
            return

        excluded = set(self.bot.db.list_sticky_role_exclusions(member.guild.id))
        bot_member = member.guild.me
        if bot_member is None:
            return

        roles = []
        for role_id in saved:
            if role_id in excluded:
                continue
            role = member.guild.get_role(role_id)
            # auto_grant_problem also skips roles with moderation/admin
            # permissions: otherwise a kicked compromised staff account (or
            # one Anti-Nuke removed) gets its powers back just by rejoining.
            if role is not None and role not in member.roles and auto_grant_problem(role, bot_member, self.bot.db) is None:
                roles.append(role)

        if roles:
            try:
                await member.add_roles(*roles, reason="Sticky roles restore")
            except (discord.Forbidden, discord.HTTPException):
                logger.exception("failed to restore sticky roles for member %s", member.id)


async def setup(bot: commands.Bot):
    await bot.add_cog(StickyRoles(bot))
