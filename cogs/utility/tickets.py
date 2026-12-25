# SPDX-License-Identifier: AGPL-3.0-or-later
"""Support tickets. Two ways in: /ticket open, or clicking the button on a
persistent panel message posted in one designated channel (/ticket setpanel)
- the panel is the "ticket tool" replacement: members don't need to know
any slash command, they just go to that one channel and click the button.
Either way opens a private text channel for that member; /ticket close (or
the button on the ticket itself) locks it.

The WebUI mirrors ticket closing and panel posting, but since actually
touching Discord (creating/locking/renaming channels, posting/editing the
panel message) needs a live gateway connection the dashboard process
doesn't have, both queue a request here and this cog's pollers pick them
up (same queue/claim/complete pattern as dashboardmoderation.py).
"""
import asyncio
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.utils import manager_or_permission, on_cooldown

logger = logging.getLogger("tickets")

NOT_SET_UP = "Tickets aren't set up on this server yet. An admin can do it with `/ticket setup`."
OPEN_COOLDOWN_SECONDS = 120
CATEGORY_CHANNEL_LIMIT = 50  # Discord's own


def _channel_safe_name(name: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
    slug = "-".join(filter(None, slug.split("-")))
    return slug or "member"


class TicketCloseView(discord.ui.View):
    """Persistent 'Close Ticket' button posted in every ticket channel.
    Static custom_id - which ticket it belongs to is looked up from the
    channel it's clicked in, not encoded in the button itself."""

    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, custom_id="tickets:close_click", emoji="🔒")
    async def close_click(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = self.bot.get_cog("Tickets")
        if cog is None:
            await interaction.response.send_message("Tickets aren't available right now.", ephemeral=True)
            return
        await cog.handle_close_interaction(interaction, reason="Closed via button")


class TicketSubjectModal(discord.ui.Modal, title="Open a Ticket"):
    """Asks for a one-line subject when someone opens a ticket from the
    panel button - the slash command gets this as a regular parameter, but
    a button click has no room for extra arguments without a modal."""

    subject = discord.ui.TextInput(label="What's this about?", required=False, max_length=200, placeholder="Optional, but helps staff triage faster")

    def __init__(self, bot: commands.Bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        cog = self.bot.get_cog("Tickets")
        if cog is None:
            await interaction.response.send_message("Tickets aren't available right now.", ephemeral=True)
            return
        await cog.open_ticket(interaction, str(self.subject))


class TicketPanelView(discord.ui.View):
    """Persistent 'Open a Ticket' button for the designated panel channel.
    Same static-custom_id approach as TicketCloseView - one view instance
    handles every guild's panel, config is looked up per-interaction."""

    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Open a Ticket", style=discord.ButtonStyle.success, custom_id="tickets:panel_open", emoji="🎫")
    async def open_click(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(TicketSubjectModal(self.bot))


class Tickets(commands.Cog, name="Tickets"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # Strong references to pending delete-after-delay tasks; asyncio only
        # keeps weak ones, so an unreferenced sleeping task can be collected.
        # (A durable scheduled event is the backstop either way.)
        self._delete_tasks: set[asyncio.Task] = set()
        self.poll_ticket_close_requests.start()
        self.poll_ticket_panel_requests.start()
        self.bot.register_webui_wake("ticket_close", self.poll_ticket_close_requests)
        self.bot.register_webui_wake("ticket_panel", self.poll_ticket_panel_requests)

    def cog_unload(self):
        self.poll_ticket_close_requests.cancel()
        self.poll_ticket_panel_requests.cancel()
        for task in tuple(self._delete_tasks):
            task.cancel()

    async def cog_load(self):
        self.bot.add_view(TicketCloseView(self.bot))
        self.bot.add_view(TicketPanelView(self.bot))

    ticket = app_commands.Group(name="ticket", description="Support tickets")

    @ticket.command(name="setup", description="Turn tickets on: choose where they open and who answers them")
    @app_commands.describe(
        support_role="Who can see and answer tickets (otherwise only administrators can)",
        category="Category for the ticket channels (leave empty and I'll make a private one)",
    )
    @manager_or_permission("manage_guild")
    async def ticket_setup(self, interaction: discord.Interaction, support_role: discord.Role | None = None,
                           category: discord.CategoryChannel | None = None):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        if support_role is not None and support_role.is_default():
            await interaction.response.send_message(
                "@everyone can't be the support role: every member could read every ticket.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        cfg = self.bot.db.get_ticket_config(guild.id)
        support_role = support_role or (guild.get_role(cfg["support_role_id"]) if cfg["support_role_id"] else None)
        if category is None and cfg["category_id"]:
            current = guild.get_channel(cfg["category_id"])
            category = current if isinstance(current, discord.CategoryChannel) else None
        if category is None:
            overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=False)}
            if guild.me is not None:
                overwrites[guild.me] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
            if support_role is not None:
                overwrites[support_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
            try:
                category = await guild.create_category("Tickets", overwrites=overwrites,
                                                       reason=f"Ticket setup by {interaction.user}")
            except discord.HTTPException:
                await interaction.followup.send(
                    "I couldn't create a category. Give my role **Manage Channels** and **Manage Roles** "
                    "(Server Settings > Roles), then try again.", ephemeral=True)
                return
        elif guild.me is not None and not category.permissions_for(guild.me).manage_channels:
            await interaction.followup.send(
                f"I need **View Channel** and **Manage Channels** in the {category.name} category first.", ephemeral=True)
            return
        self.bot.db.set_ticket_config(guild.id, category.id, support_role.id if support_role else None)
        who = support_role.mention if support_role else "Administrators only (add a `support_role` to change that)"
        next_step = ("The panel is already up, so members can use it now." if cfg["panel_message_id"] else
                     "**Next:** run `/ticket setpanel` to post the button members click. `/ticket open` works already.")
        await interaction.followup.send(
            f"✅ Tickets are on.\nThey open under **{category.name}**.\nAnswered by: {who}\n{next_step}",
            ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        """Deleting a ticket's channel by hand closes the ticket; the member
        couldn't open another one otherwise."""
        row = self.bot.db.get_ticket_by_channel(channel.id)
        if row is not None and self.bot.db.close_ticket(row[0], 0, "Channel was deleted"):
            await self._log(channel.guild, f"ticket #{row[0]} closed (its channel was deleted)", 0, None)

    @ticket.command(name="setpanel", description="Post (or move/update) the 'Open a Ticket' button in a channel")
    @app_commands.describe(channel="Where to post the panel", title="Embed title", description="Embed body text")
    @manager_or_permission("manage_guild")
    async def setticketpanel(
        self, interaction: discord.Interaction, channel: discord.TextChannel,
        title: app_commands.Range[str, 1, 256] = "Support",
        description: app_commands.Range[str, 1, 4000] = "Click the button below to open a private ticket with the support team.",
    ):
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        old = self.bot.db.get_ticket_config(interaction.guild.id)
        if not old["category_id"]:
            await interaction.response.send_message(
                "Set tickets up first with `/ticket setup`, or the panel's button won't do anything.", ephemeral=True)
            return
        self.bot.db.set_ticket_panel_config(interaction.guild.id, channel.id, title, description)
        await interaction.response.defer(ephemeral=True)
        error = await self._post_or_update_panel(interaction.guild.id)
        if error:
            await interaction.followup.send(f"Saved, but couldn't post the panel: {error}", ephemeral=True)
        else:
            if old["panel_message_id"] and old["panel_channel_id"] not in (None, channel.id):
                old_channel = interaction.guild.get_channel(old["panel_channel_id"])
                if old_channel is not None:
                    try:
                        await old_channel.get_partial_message(old["panel_message_id"]).delete()
                    except discord.HTTPException:
                        pass  # already gone, or not allowed: the old button still works
            await interaction.followup.send(f"Ticket panel is up in {channel.mention}.", ephemeral=True)

    @ticket.command(name="open", description="Open a private support ticket")
    @app_commands.describe(subject="What's this about?")
    async def open_ticket_command(self, interaction: discord.Interaction, subject: app_commands.Range[str, 0, 200] = ""):
        await self.open_ticket(interaction, subject)

    async def open_ticket(self, interaction: discord.Interaction, subject: str) -> None:
        """Shared by /ticket open and the panel button's modal submission."""
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        cfg = self.bot.db.get_ticket_config(interaction.guild.id)
        if not cfg["category_id"]:
            await interaction.response.send_message(NOT_SET_UP, ephemeral=True)
            return
        category = interaction.guild.get_channel(cfg["category_id"])
        if category is None or not isinstance(category, discord.CategoryChannel):
            await interaction.response.send_message("The ticket category was deleted. An admin can fix it with `/ticket setup`.", ephemeral=True)
            return
        support_role = interaction.guild.get_role(cfg["support_role_id"]) if cfg["support_role_id"] else None

        await interaction.response.defer(ephemeral=True)

        existing = self.bot.db.get_open_ticket_by_opener(interaction.guild.id, interaction.user.id)
        if existing is not None:
            existing_id, existing_channel_id = existing
            existing_channel = interaction.guild.get_channel(existing_channel_id)
            if existing_channel is not None:
                await interaction.followup.send(f"You already have an open ticket: {existing_channel.mention}", ephemeral=True)
                return
            # The channel was deleted while the bot was offline. Close the
            # row: the database allows one open ticket per member, so leaving
            # it open would lock them out of tickets for good.
            self.bot.db.close_ticket(existing_id, 0, "Channel was deleted")

        if len(category.channels) >= CATEGORY_CHANNEL_LIMIT:
            await interaction.followup.send(
                f"The ticket category is full (Discord allows {CATEGORY_CHANNEL_LIMIT} channels). "
                "Please ask staff to delete some closed tickets.", ephemeral=True)
            return
        # Every ticket makes a channel and pings the support role.
        if await on_cooldown(self.bot, interaction, "ticket", OPEN_COOLDOWN_SECONDS):
            return

        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }
        me = interaction.guild.me
        if me is not None:
            overwrites[me] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        if support_role is not None:
            overwrites[support_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        # A placeholder name, immediately replaced below once the ticket's
        # real id is known - avoids the collision-prone "scan existing
        # channel names and pick a free suffix" approach, which had a race
        # if two people opened tickets in the same instant. A ticket id is
        # unique by construction (autoincrement), so renaming to include it
        # guarantees a unique channel name with no scanning needed.
        try:
            channel = await category.create_text_channel(
                name=f"ticket-{_channel_safe_name(interaction.user.name)}",
                overwrites=overwrites, reason=f"Ticket opened by {interaction.user}",
            )
        except discord.Forbidden:
            await interaction.followup.send("I don't have permission to create channels in that category.", ephemeral=True)
            return
        except discord.HTTPException as exc:
            await interaction.followup.send(f"Discord rejected that: {exc}", ephemeral=True)
            return

        # The database has the final say on "one open ticket per member": the
        # read-then-insert above can be passed by two clicks in the same
        # instant, and the loser of that race cleans up the channel it just
        # created rather than leaving a second live ticket channel behind.
        ticket_id = self.bot.db.try_create_ticket(interaction.guild.id, channel.id, interaction.user.id, subject)
        if ticket_id is None:
            try:
                await channel.delete(reason="Duplicate ticket open - member already has one")
            except (discord.Forbidden, discord.HTTPException, discord.NotFound):
                logger.warning("ticket: couldn't remove duplicate ticket channel %s", channel.id)
            existing = self.bot.db.get_open_ticket_by_opener(interaction.guild.id, interaction.user.id)
            existing_channel = interaction.guild.get_channel(existing[1]) if existing else None
            await interaction.followup.send(
                f"You already have an open ticket: {existing_channel.mention}" if existing_channel
                else "You already have an open ticket.",
                ephemeral=True,
            )
            return
        try:
            await channel.edit(name=f"ticket-{ticket_id}-{_channel_safe_name(interaction.user.name)}"[:100])
        except (discord.Forbidden, discord.HTTPException):
            pass  # cosmetic only - the ticket is already usable under its placeholder name

        embed = discord.Embed(
            title=f"Ticket #{ticket_id}",
            description=subject or "*(no subject given)*",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Opened by", value=interaction.user.mention, inline=True)
        mention_text = support_role.mention if support_role is not None else ""
        await channel.send(content=f"{interaction.user.mention} {mention_text}".strip(), embed=embed, view=TicketCloseView(self.bot),
                           allowed_mentions=discord.AllowedMentions(
                               everyone=False, users=[interaction.user], roles=[support_role] if support_role else False))
        await interaction.followup.send(f"Opened {channel.mention}.", ephemeral=True)
        await self._log(interaction.guild, f"ticket #{ticket_id} opened", interaction.user.id, channel)

    @ticket.command(name="close", description="Close the ticket in this channel")
    @app_commands.describe(reason="Why this ticket is being closed")
    async def closeticket(self, interaction: discord.Interaction, reason: app_commands.Range[str, 0, 500] = ""):
        await self.handle_close_interaction(interaction, reason=reason or "No reason given")

    async def handle_close_interaction(self, interaction: discord.Interaction, reason: str) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        row = self.bot.db.get_ticket_by_channel(interaction.channel_id)
        if row is None:
            await interaction.response.send_message("This channel isn't an open ticket.", ephemeral=True)
            return
        ticket_id, guild_id, channel_id, opener_id, subject, status = row

        cfg = self.bot.db.get_ticket_config(interaction.guild.id)
        is_opener = interaction.user.id == opener_id
        is_support = cfg["support_role_id"] and any(r.id == cfg["support_role_id"] for r in getattr(interaction.user, "roles", []))
        is_admin = getattr(interaction.user.guild_permissions, "administrator", False) or getattr(interaction.user.guild_permissions, "manage_guild", False)
        if not (is_opener or is_support or is_admin):
            await interaction.response.send_message("Only the person who opened this ticket or a support team member can close it.", ephemeral=True)
            return

        await interaction.response.defer()
        error = await self._close_ticket(interaction.guild, ticket_id, interaction.user.id, reason)
        if error:
            await interaction.followup.send(error)
        else:
            await interaction.followup.send(f"Ticket closed by {interaction.user.mention}. Reason: {reason}")

    async def _close_ticket(self, guild: discord.Guild, ticket_id: int, closed_by: int, reason: str) -> str | None:
        """Locks and renames the ticket channel and marks it closed in the
        db. Returns a message to show the user on failure/no-op, None on
        success. Shared by the in-Discord close path and the WebUI queue
        poller below.

        db.close_ticket() is an atomic UPDATE ... WHERE status='open', so
        if two close attempts land at nearly the same time (double-clicking
        the button, or /closeticket racing the button), only the first one
        actually closes it - the second sees rowcount 0 and stops here
        without touching the Discord channel a second time."""
        row = self.bot.db.get_ticket(ticket_id)
        if row is None:
            return "That ticket no longer exists."
        _id, ticket_guild_id, channel_id, opener_id, subject, status = row
        if ticket_guild_id != guild.id:
            return "That ticket no longer exists."
        if status != "open":
            return None  # already closed elsewhere - not an error, just nothing to do

        closed = self.bot.db.close_ticket(ticket_id, closed_by, reason)
        if not closed:
            return None  # lost the race to another close attempt - the other one will finish the job

        channel = guild.get_channel(channel_id)
        cfg = self.bot.db.get_ticket_config(guild.id)
        if channel is not None and isinstance(channel, discord.TextChannel):
            if cfg["delete_on_close"]:
                delay = cfg["delete_delay_seconds"]
                try:
                    await channel.send(f"🔒 Ticket closed. This channel will be deleted in **{delay}s**.")
                except (discord.Forbidden, discord.HTTPException):
                    pass
                # Scheduled rather than awaited here so the close command/
                # WebUI poll returns immediately instead of blocking on the
                # delay - the actual deletion happens in the background.
                task = asyncio.create_task(self._delete_ticket_channel(channel, delay, ticket_id))
                self._delete_tasks.add(task)
                task.add_done_callback(self._delete_tasks.discard)
            else:
                try:
                    opener = guild.get_member(opener_id)
                    if opener is not None:
                        await channel.set_permissions(opener, view_channel=True, send_messages=False, reason="Ticket closed")
                    if not channel.name.startswith("closed-"):
                        await channel.edit(name=f"closed-{channel.name}"[:100], reason="Ticket closed")
                except (discord.Forbidden, discord.HTTPException) as exc:
                    # The DB says closed but Discord didn't lock the channel, so
                    # it would otherwise stay fully usable. Queue the lock as a
                    # scheduled event: durable across restarts and retried with
                    # the scheduler's backoff rather than logged and forgotten.
                    logger.warning(
                        "ticket %s: couldn't lock/rename channel %s (%s) - queued for retry",
                        ticket_id, channel_id, exc,
                    )
                    self.bot.db.insert_scheduled_event(
                        "ticket_channel_lock", guild.id, int(time.time()) + 30,
                        {"ticket_id": ticket_id, "channel_id": channel_id, "opener_id": opener_id},
                    )

        await self._log(guild, f"ticket #{ticket_id} closed", closed_by, channel, reason=reason)
        return None

    async def _delete_ticket_channel(self, channel: discord.TextChannel, delay: int, ticket_id: int) -> None:
        # A durable backstop is queued up front: if the bot restarts during the
        # delay, or the delete below fails, the scheduler still takes the
        # channel down. Deleting an already-deleted channel is a no-op there.
        self.bot.db.insert_scheduled_event(
            "ticket_channel_delete", channel.guild.id, int(time.time()) + delay + 30,
            {"ticket_id": ticket_id, "channel_id": channel.id},
        )
        await asyncio.sleep(delay)
        try:
            await channel.delete(reason=f"Ticket #{ticket_id} closed (auto-delete)")
        except discord.NotFound:
            pass
        except (discord.Forbidden, discord.HTTPException) as exc:
            logger.warning(
                "ticket %s: couldn't delete channel %s after close (%s) - the scheduled retry will try again",
                ticket_id, channel.id, exc,
            )

    async def _post_or_update_panel(self, guild_id: int) -> str | None:
        """Posts the ticket-panel embed+button, or edits the existing one
        in place if this guild already has one. Returns an error string on
        failure, None on success - mirrors verification.py's
        _post_or_update_message for the same reason (WebUI-triggered posts
        need this on a poll tick since the dashboard has no live connection)."""
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return "The bot is no longer in that server."
        cfg = self.bot.db.get_ticket_config(guild_id)
        if not cfg["panel_channel_id"]:
            return "Set a panel channel first."
        channel = guild.get_channel(cfg["panel_channel_id"])
        if channel is None or not isinstance(channel, discord.TextChannel):
            return "The configured panel channel no longer exists."
        me = guild.me
        if me is not None and not channel.permissions_for(me).send_messages:
            return "The bot can't send messages in that channel."

        embed = discord.Embed(title=cfg["panel_title"], description=cfg["panel_description"], color=discord.Color.blurple())
        view = TicketPanelView(self.bot)

        if cfg["panel_message_id"]:
            try:
                message = await channel.fetch_message(cfg["panel_message_id"])
                await message.edit(embed=embed, view=view)
                return None
            except (discord.NotFound, discord.Forbidden):
                pass  # original message is gone - fall through and post a new one

        try:
            message = await channel.send(embed=embed, view=view)
        except discord.Forbidden:
            return "The bot can't send messages in that channel."
        except discord.HTTPException as exc:
            return f"Discord rejected the message: {exc}"
        self.bot.db.set_ticket_panel_message_id(guild_id, message.id)
        return None

    async def _log(self, guild: discord.Guild, action: str, actor_id: int, channel, reason: str | None = None) -> None:
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None:
            return
        # actor_id 0 is the dashboard sentinel (see poll_ticket_close_requests
        # below) - there's no Discord user to @mention for it, so show the
        # same "Dashboard" label dashboardmoderation.py uses for the same case.
        actor_desc = "Dashboard" if actor_id == 0 else f"<@{actor_id}>"
        desc = f"**{action}** - {actor_desc}"
        if channel is not None:
            desc += f" ({channel.mention})"
        embed = discord.Embed(description=desc, color=discord.Color.orange(), timestamp=discord.utils.utcnow())
        if reason:
            embed.add_field(name="Reason", value=reason, inline=True)
        await logging_cog.log_event(guild, "tickets", embed)

    @tasks.loop(seconds=2)
    async def poll_ticket_close_requests(self):
        try:
            requests = self.bot.db.claim_ticket_close_requests(limit=5)
        except Exception:
            logger.exception("failed to claim WebUI ticket-close requests")
            return
        for request_id, guild_id, ticket_id, reason in requests:
            try:
                guild = self.bot.get_guild(guild_id)
                if guild is None:
                    self.bot.db.complete_ticket_close(request_id, "The bot is no longer in that server.")
                    continue
                # actor_id 0: dashboard-issued, same sentinel used elsewhere
                # in this codebase for actions with no per-admin login to
                # attribute them to (see dashboardmoderation.py's _history).
                error = await self._close_ticket(guild, ticket_id, 0, reason)
                self.bot.db.complete_ticket_close(request_id, error)
            except Exception as exc:
                logger.exception("WebUI ticket-close request %s failed", request_id)
                self.bot.db.complete_ticket_close(request_id, str(exc)[:500])

    @poll_ticket_close_requests.before_loop
    async def before_poll_close(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=2)
    async def poll_ticket_panel_requests(self):
        try:
            requests = self.bot.db.claim_ticket_panel_requests(limit=5)
        except Exception:
            logger.exception("failed to claim WebUI ticket-panel requests")
            return
        for request_id, guild_id in requests:
            try:
                error = await self._post_or_update_panel(guild_id)
                self.bot.db.complete_ticket_panel_post(request_id, error)
            except Exception as exc:
                logger.exception("WebUI ticket-panel request %s failed", request_id)
                self.bot.db.complete_ticket_panel_post(request_id, str(exc)[:500])

    @poll_ticket_panel_requests.before_loop
    async def before_poll_panel(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))
