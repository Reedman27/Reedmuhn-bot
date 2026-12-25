# SPDX-License-Identifier: AGPL-3.0-or-later
"""Birthday tracking + automatic announcements.

No year is stored, on purpose - we only need month/day to know when to
announce, and it keeps this from ever becoming an age-tracking feature.

The announcement loop ticks hourly and compares against each guild's
current local calendar date in UTC. `last_announced_year` on each row is
what makes this restart-safe: even if the bot was offline exactly at
midnight, the next tick still finds the "unannounced" birthday and posts
it, and won't double-post later the same day.
"""
import calendar
import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

logger = logging.getLogger("birthdays")

CHECK_INTERVAL_MINUTES = 60

MONTH_CHOICES = [
    app_commands.Choice(name=calendar.month_name[m], value=m) for m in range(1, 13)
]


from core.utils import manager_or_permission, missing_channel_permissions

SELF_REGISTER_OFF = "Members can't add their own birthday in this server. Ask a moderator."
MONTH_LOOKUP = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}
MONTH_LOOKUP.update({name.lower(): number for number, name in enumerate(calendar.month_abbr) if name})


def parse_month(text: str) -> int | None:
    """'3', '03', 'March' or 'mar' -> 3. None if it isn't a month."""
    text = text.strip().lower().rstrip(".")
    if text.isdigit():
        number = int(text)
        return number if 1 <= number <= 12 else None
    return MONTH_LOOKUP.get(text)


def check_birthday(month: int, day: int) -> str | None:
    """An error message, or None if month/day is a real date (Feb 29 allowed)."""
    days_in_month = calendar.monthrange(2024, month)[1]  # 2024: leap year, allows Feb 29
    if not 1 <= day <= days_in_month:
        return f"{calendar.month_name[month]} only has {days_in_month} days."
    return None


class BirthdayModal(discord.ui.Modal, title="Add your birthday"):
    month = discord.ui.TextInput(label="Month", placeholder="March or 3", max_length=9)
    day = discord.ui.TextInput(label="Day", placeholder="14", max_length=2)

    def __init__(self, cog: "Birthdays"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        month = parse_month(str(self.month))
        day_text = str(self.day).strip()
        if month is None or not day_text.isdigit():
            await interaction.response.send_message(
                "That isn't a date I understand. Try a month like `March` or `3`, and a day like `14`.", ephemeral=True)
            return
        await self.cog.save_own_birthday(interaction, month, int(day_text))


class BirthdayPanel(discord.ui.View):
    """The sign-up message from /birthday panel. Persistent (custom_ids),
    so the buttons keep working after a restart."""

    def __init__(self, cog: "Birthdays"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Add my birthday", emoji="🎂", style=discord.ButtonStyle.primary, custom_id="birthday:add")
    async def add(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.cog.self_register_allowed(interaction.guild):
            await interaction.response.send_message(SELF_REGISTER_OFF, ephemeral=True)
            return
        await interaction.response.send_modal(BirthdayModal(self.cog))

    @discord.ui.button(label="Remove mine", style=discord.ButtonStyle.secondary, custom_id="birthday:remove")
    async def remove(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.remove_own_birthday(interaction)


class Birthdays(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.check_birthdays.start()

    async def cog_load(self):
        self.bot.add_view(BirthdayPanel(self))

    def self_register_allowed(self, guild: discord.Guild | None) -> bool:
        return guild is not None and self.bot.db.get_guild_config(guild.id)["birthday_self_register"]

    async def save_own_birthday(self, interaction: discord.Interaction, month: int, day: int) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        if not self.self_register_allowed(interaction.guild):
            await interaction.response.send_message(SELF_REGISTER_OFF, ephemeral=True)
            return
        error = check_birthday(month, day)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        self.bot.db.set_birthday(interaction.guild.id, interaction.user.id, month, day)
        await interaction.response.send_message(
            f"Got it - your birthday is set to {calendar.month_name[month]} {day}.", ephemeral=True)

    async def remove_own_birthday(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        if not self.self_register_allowed(interaction.guild):
            await interaction.response.send_message(SELF_REGISTER_OFF, ephemeral=True)
            return
        removed = self.bot.db.remove_birthday(interaction.guild.id, interaction.user.id)
        msg = "Removed your birthday." if removed else "You don't have a birthday saved."
        await interaction.response.send_message(msg, ephemeral=True)

    def cog_unload(self):
        self.check_birthdays.cancel()

    birthday = app_commands.Group(name="birthday", description="Birthday tracking")

    @birthday.command(name="set", description="Set your birthday (no year - just month and day)")
    @app_commands.describe(month="Birth month", day="Day of the month (1-31)")
    @app_commands.choices(month=MONTH_CHOICES)
    async def set_birthday(
        self, interaction: discord.Interaction, month: app_commands.Choice[int], day: int
    ):
        await self.save_own_birthday(interaction, month.value, day)

    @birthday.command(name="remove", description="Remove your saved birthday")
    async def remove_birthday(self, interaction: discord.Interaction):
        await self.remove_own_birthday(interaction)

    @birthday.command(name="view", description="View a birthday")
    @app_commands.describe(user="Whose birthday to check (defaults to you)")
    async def view_birthday(self, interaction: discord.Interaction, user: discord.Member = None):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        target = user or interaction.user
        bday = self.bot.db.get_birthday(interaction.guild.id, target.id)
        if bday is None:
            await interaction.response.send_message(
                f"{target.mention} hasn't set a birthday." if user else "You haven't set a birthday yet.",
                ephemeral=True,
            )
            return

        month, day = bday
        await interaction.response.send_message(f"{target.mention}'s birthday is {calendar.month_name[month]} {day}.",
                                                allowed_mentions=discord.AllowedMentions.none())

    @birthday.command(name="upcoming", description="List the next few upcoming birthdays in this server")
    async def upcoming_birthdays(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        all_bdays = self.bot.db.list_birthdays(interaction.guild.id)
        if not all_bdays:
            await interaction.response.send_message("No birthdays saved yet.")
            return

        today = datetime.date.today()

        def days_until(month: int, day: int) -> int:
            days_in_month = calendar.monthrange(today.year, month)[1]
            day = min(day, days_in_month)
            target = datetime.date(today.year, month, day)
            if target < today:
                days_in_next_month = calendar.monthrange(today.year + 1, month)[1]
                target = datetime.date(today.year + 1, month, min(day, days_in_next_month))
            return (target - today).days

        ranked = sorted(all_bdays, key=lambda row: days_until(row[1], row[2]))[:10]

        lines = []
        for user_id, month, day in ranked:
            member = interaction.guild.get_member(user_id)
            name = member.display_name if member else f"<@{user_id}>"
            lines.append(f"**{calendar.month_name[month]} {day}** - {name}")

        embed = discord.Embed(title="🎂 Upcoming Birthdays", description="\n".join(lines))
        await interaction.response.send_message(embed=embed)

    @birthday.command(name="channel", description="Set the channel where birthday announcements are posted")
    @app_commands.describe(channel="Channel for birthday announcements")
    @manager_or_permission("manage_guild")
    async def set_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return

        self.bot.db.set_birthday_channel(interaction.guild.id, channel.id)
        problem = missing_channel_permissions(channel, interaction.guild.me, "send_messages")
        await interaction.response.send_message(
            f"Birthday announcements will now post in {channel.mention}." + (f"\n⚠️ {problem}" if problem else ""))

    @birthday.command(name="panel", description="Post a message with buttons members can use to add their birthday")
    @app_commands.describe(channel="Where to post it (defaults to this channel)")
    @manager_or_permission("manage_guild")
    async def post_panel(self, interaction: discord.Interaction, channel: discord.TextChannel = None):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        if not self.self_register_allowed(interaction.guild):
            await interaction.response.send_message(
                "Members adding their own birthday is turned off for this server. "
                "Turn it on in the dashboard (Birthdays page) first.", ephemeral=True)
            return
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("Pick a text channel to post in.", ephemeral=True)
            return
        announce_id = self.bot.db.get_guild_config(interaction.guild.id)["birthday_channel_id"]
        where = f" in <#{announce_id}>" if announce_id else ""
        embed = discord.Embed(
            title="🎂 Birthdays",
            description="Add your birthday (just the month and day, no year) and the bot will "
                        f"wish you a happy birthday{where} on the day. You can remove it any time.",
            color=discord.Color.pink(),
        )
        try:
            await target.send(embed=embed, view=BirthdayPanel(self))
        except discord.HTTPException:
            await interaction.response.send_message(
                missing_channel_permissions(target, interaction.guild.me, "send_messages", "embed_links")
                or f"Discord wouldn't let me post in {target.mention}.", ephemeral=True)
            return
        note = "" if announce_id else (
            "\n⚠️ Nothing will be announced yet: pick where with `/birthday channel`.")
        await interaction.response.send_message(
            f"Posted the birthday sign-up in {target.mention}.{note}", ephemeral=True)

    @tasks.loop(minutes=CHECK_INTERVAL_MINUTES)
    async def check_birthdays(self):
        # Everything in here is defensive on purpose: an uncaught exception
        # inside a tasks.Loop body stops the loop for the rest of the process's
        # life, which previously meant one Forbidden on one birthday message
        # killed every future birthday announcement in every guild.
        try:
            await self._announce_due_birthdays()
        except Exception:
            logger.exception("birthday check pass failed")

    async def _announce_due_birthdays(self):
        today = datetime.date.today()
        for guild_id in self.bot.db.all_guild_ids_with_birthdays():
            config = self.bot.db.get_guild_config(guild_id)
            channel_id = config["birthday_channel_id"]
            if channel_id is None:
                continue  # no announcement channel configured - skip silently

            due = self.bot.db.birthdays_today(guild_id, today.month, today.day, today.year)
            if (today.month, today.day) == (2, 28) and not calendar.isleap(today.year):
                # No Feb 29 this year: announce those on the 28th, the same
                # day /birthday upcoming shows them.
                due += self.bot.db.birthdays_today(guild_id, 2, 29, today.year)
            if not due:
                continue

            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue
            channel = guild.get_channel(channel_id)
            if channel is None:
                try:
                    channel = await guild.fetch_channel(channel_id)
                except (discord.HTTPException, discord.InvalidData):
                    continue

            for user_id in due:
                if guild.get_member(user_id) is None:
                    continue  # they left the server
                try:
                    await channel.send(f"🎉 Happy birthday, <@{user_id}>! 🎂")
                except discord.HTTPException as exc:
                    # Not marked announced, so the next hourly tick retries it
                    # (and the rest of today's birthdays still go out now).
                    logger.warning(
                        "birthday announcement failed: guild=%s user=%s channel=%s error=%s",
                        guild_id, user_id, channel_id, exc,
                    )
                    continue
                self.bot.db.mark_birthday_announced(guild_id, user_id, today.year)

    @check_birthdays.before_loop
    async def before_check_birthdays(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(Birthdays(bot))
