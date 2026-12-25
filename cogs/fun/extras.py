# SPDX-License-Identifier: AGPL-3.0-or-later
import asyncio
import logging
import os
import random
import time


import aiohttp
import discord
import feedparser
from discord import app_commands
from discord.ext import commands, tasks

from core import utils
from core.safe_feed import fetch_feed_bytes

logger = logging.getLogger(__name__)

XP_COOLDOWN = 60
XP_PER_MESSAGE = 10
DAILY_AMOUNT = 250
DAILY_STREAK_BONUS = 25       # extra coins per consecutive daily streak day, capped below
DAILY_STREAK_BONUS_CAP = 500  # streak bonus never adds more than this on top of DAILY_AMOUNT
DAILY_STREAK_GRACE = 48 * 3600  # claim again within this long to keep the streak alive
WORK_COOLDOWN = 3600
# Upper bound on how many unseen RSS/Atom entries one poll will announce, so a
# feed that republishes its whole history can't spam a channel. Exceeding it is
# logged rather than silently skipped.
FEED_MAX_BACKLOG = 50
# Discord allows 2 renames per channel per 10 minutes. Going over makes the
# rename wait for minutes, which held up every other server's counters too.
COUNTER_RENAME_INTERVAL = 6 * 60
WORK_MIN, WORK_MAX = 20, 80
WORK_FLAVOR = [
    "🛠️ You fixed some bugs for a local business.",
    "🍔 You flipped burgers all shift.",
    "📦 You delivered packages across town.",
    "🎨 You sold a few doodles at the market.",
    "🐕 You walked every dog on the block.",
    "🧹 You cleaned up after a big event.",
]


class Extras(commands.Cog):
    """XP, economy, giveaways, server counters, and external feed notifications."""

    def __init__(self, bot):
        self.bot = bot
        self._counter_renamed: dict[int, float] = {}
        self.counter_loop.start()
        self.notification_loop.start()
        self.giveaway_loop.start()
        self.role_reward_retry_loop.start()

    def cog_unload(self):
        self.counter_loop.cancel()
        self.notification_loop.cancel()
        self.giveaway_loop.cancel()
        self.role_reward_retry_loop.cancel()

    @property
    def db(self):
        return self.bot.db

    async def _ensure_schema(self):
        # Schema is created by Db._create_tables; kept as a no-op for clarity.
        return

    def _xp_for_level(self, level):
        """Total XP needed to reach `level`. Same curve as Db._extras_xp_for_level
        (see that method's docstring for why) - duplicated here rather than
        imported since the bot process owns this cog and the WebUI process
        owns its own copy of Db; kept in sync by hand."""
        return (5 * level * (2 * level * level + 27 * level + 91)) // 6

    def _level_from_xp(self, xp):
        level = 0
        while self._xp_for_level(level + 1) <= xp:
            level += 1
        return level

    async def _apply_level_role_rewards(self, member: discord.Member, new_level: int):
        """Stacking role rewards: grant every reward role at or below
        new_level that the member doesn't already have.

        A reward is earned exactly once - the member already has the level, so
        nothing will trigger this again if Discord refuses the grant. Failures
        are therefore queued for retry (utils.grant_role_reward) instead of
        being swallowed, and a configured role that no longer exists is logged
        as the configuration problem it is."""
        rewards = self.db.list_extras_level_roles(member.guild.id)
        if not rewards:
            return
        to_add = []
        for level, role_id in rewards:
            if level > new_level:
                continue
            role = member.guild.get_role(role_id)
            if role is None:
                logger.warning(
                    "level reward: role %s configured for level %s no longer exists in guild %s",
                    role_id, level, member.guild.id,
                )
                continue
            if (problem := utils.reward_role_problem(role, self.db)):
                logger.warning("level reward: role %s not given in guild %s: %s", role_id, member.guild.id, problem)
                continue
            if role not in member.roles:
                to_add.append(role)
        if not to_add:
            return
        reason = f"Reached level {new_level}"
        try:
            # Fast path: one API call for the whole set.
            await member.add_roles(*to_add, reason=reason)
        except discord.HTTPException as exc:
            logger.warning(
                "level reward: batch grant of %s role(s) failed for %s in guild %s (%s); retrying individually",
                len(to_add), member.id, member.guild.id, exc,
            )
            for role in to_add:
                await utils.grant_role_reward(self.db, member, role, reason, "level", logger)
            return
        for role in to_add:
            self.db.resolve_role_reward_for(member.guild.id, member.id, role.id)

    async def _announce_level_up(self, member: discord.Member, new_level: int, fallback_channel=None):
        """Post the configured level-up message. Failures are logged with
        enough detail to act on (guild/member/level/channel/error) rather than
        disappearing, but never block XP processing."""
        config = self.db.get_extras_level_config(member.guild.id)
        if not config["enabled"]:
            return
        channel = fallback_channel
        if config["channel_id"]:
            channel = member.guild.get_channel(config["channel_id"]) or fallback_channel
        if channel is None:
            logger.warning(
                "level announcement: no usable channel for member %s level %s in guild %s (configured=%s)",
                member.id, new_level, member.guild.id, config["channel_id"],
            )
            return
        text = (
            config["message"]
            .replace("{user}", member.mention)
            .replace("{level}", str(new_level))
            .replace("{server}", member.guild.name)
        )
        try:
            await channel.send(text, allowed_mentions=discord.AllowedMentions(users=[member]))
        except discord.HTTPException as exc:
            logger.warning(
                "level announcement failed: guild=%s member=%s level=%s channel=%s error=%s",
                member.guild.id, member.id, new_level, getattr(channel, "id", None), exc,
            )

    async def _handle_xp_result(self, member: discord.Member, result: dict, fallback_channel=None):
        """The one place a level change turns into side effects.

        Every XP change - message XP, and WebUI set/add/subtract by way of the
        `sync_level_rewards` scheduled event - ends up here, so crossed level
        rewards and the announcement can't be applied by one path and skipped
        by the other."""
        if result["new_level"] <= result["old_level"]:
            return
        await self._apply_level_role_rewards(member, result["new_level"])
        await self._announce_level_up(member, result["new_level"], fallback_channel)

    async def sync_level_state(self, member: discord.Member, announce: bool = True):
        """Re-apply level side effects for a member's current stored XP.

        Used by the scheduler after the dashboard edits someone's XP: the
        WebUI process has no Discord connection, so it queues the sync and the
        bot performs the crossed-level role grants here."""
        row = self.db.conn.execute(
            "SELECT xp, level FROM extras_xp WHERE guild_id=? AND user_id=?",
            (member.guild.id, member.id),
        ).fetchone()
        level = int(row[1]) if row else 0
        await self._apply_level_role_rewards(member, level)
        return level

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        if not isinstance(message.author, discord.Member):
            return  # they left right after posting
        if any(self.db.is_extras_noxp_channel(message.guild.id, i) for i in utils.channel_scope_ids(message.channel)):
            return
        # Short per-message XP cooldown - fine to lose on a restart, so it
        # lives in Redis (or the in-memory fallback) rather than SQLite.
        # acquire_cooldown claims the slot atomically (SET NX EX): checking
        # the TTL and then setting it separately let two messages sent in the
        # same instant both pass the check and both earn XP.
        cooldown_key = f"cooldown:xp:{message.guild.id}:{message.author.id}"
        if await self.bot.redis.acquire_cooldown(cooldown_key, XP_COOLDOWN) > 0:
            return
        gained = random.randint(XP_PER_MESSAGE, XP_PER_MESSAGE + 5)
        multiplier = 1.0
        member_role_ids = {r.id for r in message.author.roles}
        for role_id, mult in self.db.list_extras_xp_boost_roles(message.guild.id):
            if role_id in member_role_ids:
                multiplier = max(multiplier, mult)
        gained = round(gained * multiplier)
        # Read-modify-write in one transaction so concurrent messages can't
        # clobber each other's XP, and the level is computed from the value
        # that was actually stored.
        result = self.db.add_extras_xp(message.guild.id, message.author.id, gained)
        await self._handle_xp_result(message.author, result, message.channel)


    extras = app_commands.Group(name="extras", description="XP, economy, giveaways, counters, and notifications")

    def _progress_bar(self, current: int, needed: int, length: int = 14) -> str:
        filled = min(length, round((current / needed) * length)) if needed else length
        return "█" * filled + "░" * (length - filled)

    @extras.command(name="rank", description="Show your or another member's XP rank and level")
    @app_commands.describe(member="Member to inspect")
    @utils.toggleable("rank")
    async def rank(self, interaction: discord.Interaction, member: discord.Member | None = None):
        member = member or interaction.user
        row = self.db.conn.execute(
            "SELECT xp,level FROM extras_xp WHERE guild_id=? AND user_id=?",
            (interaction.guild_id, member.id),
        ).fetchone()
        xp, level = (int(row[0]), int(row[1])) if row else (0, 0)
        this_level_xp = self._xp_for_level(level)
        next_level_xp = self._xp_for_level(level + 1)
        into_level = xp - this_level_xp
        needed = next_level_xp - this_level_xp
        rank_pos = self.db.get_extras_rank(interaction.guild_id, member.id)
        rank_str = f"#{rank_pos}" if rank_pos else "unranked"
        embed = discord.Embed(color=member.color if member.color.value else discord.Color.blurple())
        embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        embed.add_field(name="Rank", value=rank_str, inline=True)
        embed.add_field(name="Level", value=str(level), inline=True)
        embed.add_field(name="Total XP", value=f"{xp:,}", inline=True)
        embed.add_field(
            name=f"Progress to level {level + 1}",
            value=f"`{self._progress_bar(into_level, needed)}` {into_level:,}/{needed:,} XP",
            inline=False,
        )
        await interaction.response.send_message(embed=embed)

    @extras.command(name="leaderboard", description="Show the XP leaderboard")
    @utils.toggleable("leaderboard")
    async def leaderboard(self, interaction: discord.Interaction):
        rows = self.db.conn.execute(
            "SELECT user_id,xp,level FROM extras_xp WHERE guild_id=? ORDER BY xp DESC LIMIT 10",
            (interaction.guild_id,),
        ).fetchall()
        if not rows:
            return await interaction.response.send_message("No XP has been earned yet.")
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        lines = [f"**{medals.get(i, f'{i}.')}** <@{uid}> — Level {level} • {xp:,} XP" for i, (uid, xp, level) in enumerate(rows, 1)]
        embed = discord.Embed(title="🏆 XP Leaderboard", description="\n".join(lines), color=discord.Color.gold())
        await interaction.response.send_message(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    def _balance(self, guild_id, user_id):
        row = self.db.conn.execute(
            "SELECT balance,last_daily,daily_streak FROM extras_economy WHERE guild_id=? AND user_id=?",
            (guild_id, user_id),
        ).fetchone()
        return (int(row[0]), row[1], int(row[2])) if row else (0, None, 0)

    @extras.command(name="balance", description="Show an economy balance")
    @utils.toggleable("balance")
    async def balance(self, interaction: discord.Interaction, member: discord.Member | None = None):
        member = member or interaction.user
        bal, _, streak = self._balance(interaction.guild_id, member.id)
        streak_note = f" • 🔥 **{streak}**-day daily streak" if streak > 1 else ""
        await interaction.response.send_message(f"💰 **{member.display_name}** has **{bal:,} coins**{streak_note}.")

    @extras.command(name="daily", description="Claim your daily coins")
    @utils.toggleable("daily")
    async def daily(self, interaction: discord.Interaction):
        gid, uid = interaction.guild_id, interaction.user.id
        now = int(time.time())
        # Cooldown check and payout happen inside one SQLite transaction, so
        # two simultaneous claims can't both read the old timestamp and both
        # pay out. Streak maths lives in db.claim_extras_daily with it.
        result = self.db.claim_extras_daily(
            gid, uid, now, DAILY_AMOUNT, DAILY_STREAK_BONUS, DAILY_STREAK_BONUS_CAP, DAILY_STREAK_GRACE,
        )
        if not result["claimed"]:
            h, rem = divmod(result["remaining"], 3600)
            m = rem // 60
            return await interaction.response.send_message(f"⏳ Your daily is on cooldown for **{h}h {m}m**.")
        bonus, reward, streak, bal = result["bonus"], result["reward"], result["streak"], result["balance"]
        bonus_note = f" (base {DAILY_AMOUNT:,} + 🔥{streak}-day streak bonus {bonus:,})" if bonus else ""
        await interaction.response.send_message(f"🎁 You claimed **{reward:,} coins**{bonus_note}. Balance: **{bal:,}**.")

    @extras.command(name="work", description="Work a shift for a smaller amount of coins (short cooldown)")
    @utils.toggleable("work")
    async def work(self, interaction: discord.Interaction):
        gid, uid = interaction.guild_id, interaction.user.id
        # Longer cooldown than XP, and worth surviving a restart / being
        # shared if the bot ever runs sharded - same Redis-backed pattern.
        cooldown_key = f"cooldown:work:{gid}:{uid}"
        remaining = await self.bot.redis.acquire_cooldown(cooldown_key, WORK_COOLDOWN)
        if remaining > 0:
            m, s = divmod(remaining, 60)
            return await interaction.response.send_message(f"⏳ You're still on the clock. Try again in **{m}m {s}s**.")
        earned = random.randint(WORK_MIN, WORK_MAX)
        bal = self.db.add_extras_balance(gid, uid, earned)
        flavor = random.choice(WORK_FLAVOR)
        await interaction.response.send_message(f"{flavor} You earned **{earned:,} coins**. Balance: **{bal:,}**.")

    @extras.command(name="pay", description="Pay another member")
    @app_commands.describe(member="Recipient", amount="Positive amount of coins")
    @utils.toggleable("pay")
    async def pay(self, interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1, 1000000000]):
        if member.bot or member.id == interaction.user.id:
            return await interaction.response.send_message("You can only pay another human member.", ephemeral=True)
        gid, uid = interaction.guild_id, interaction.user.id
        # The debit is a conditional UPDATE (... AND balance >= amount) inside
        # a transaction, and the recipient is credited only if it matched a
        # row - so two payments racing can't spend the same coins twice.
        if not self.db.transfer_extras_balance(gid, uid, member.id, amount):
            return await interaction.response.send_message("You don't have enough coins.", ephemeral=True)
        await interaction.response.send_message(f"💸 Paid **{amount:,} coins** to {member.mention}.", allowed_mentions=discord.AllowedMentions(users=[member]))

    @extras.command(name="richest", description="Show the richest members")
    @utils.toggleable("richest")
    async def richest(self, interaction: discord.Interaction):
        rows = self.db.conn.execute(
            "SELECT user_id,balance FROM extras_economy WHERE guild_id=? ORDER BY balance DESC LIMIT 10",
            (interaction.guild_id,),
        ).fetchall()
        if not rows:
            return await interaction.response.send_message("No economy balances exist yet.")
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        lines = [f"**{medals.get(i, f'{i}.')}** <@{uid}> — {bal:,} coins" for i, (uid, bal) in enumerate(rows, 1)]
        embed = discord.Embed(title="💰 Richest Members", description="\n".join(lines), color=discord.Color.gold())
        await interaction.response.send_message(embed=embed, allowed_mentions=discord.AllowedMentions.none())

    @extras.command(name="levelrole-list", description="List level role rewards")
    async def levelrole_list(self, interaction: discord.Interaction):
        rows = self.db.list_extras_level_roles(interaction.guild_id)
        if not rows:
            return await interaction.response.send_message("No level role rewards configured.")
        await interaction.response.send_message(
            utils.fit_lines([f"Level **{level}** → <@&{role_id}>" for level, role_id in rows]),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @extras.command(name="giveaway", description="Start a giveaway")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(duration_minutes="How long it runs", winners="Number of winners", prize="Prize text",
                           min_member_days="Only people in the server at least this many days can win (0 = anyone)")
    async def giveaway(self, interaction: discord.Interaction, duration_minutes: app_commands.Range[int, 1, 10080], winners: app_commands.Range[int, 1, 20], prize: app_commands.Range[str, 1, 200],
                       min_member_days: app_commands.Range[int, 0, 365] = 0):
        channel = interaction.channel
        problem = utils.missing_channel_permissions(
            channel, interaction.guild.me, "send_messages", "embed_links", "add_reactions", "read_message_history")
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        end_at = int(time.time()) + duration_minutes * 60
        embed = discord.Embed(title="🎉 Giveaway!", description=f"**{prize}**\nReact with 🎉 to enter.\nEnds <t:{end_at}:R>"
                              + (f"\nOpen to people who've been here at least {min_member_days} day(s)." if min_member_days else ""))
        try:
            msg = await channel.send(embed=embed)
            await msg.add_reaction("🎉")
        except discord.HTTPException as exc:
            return await interaction.followup.send(f"Discord wouldn't let me start the giveaway: {exc}", ephemeral=True)
        self.db.conn.execute(
            "INSERT INTO extras_giveaways(guild_id,channel_id,message_id,prize,winners,end_at,ended,min_member_days) VALUES(?,?,?,?,?,?,0,?)",
            (interaction.guild_id, channel.id, msg.id, prize, winners, end_at, min_member_days),
        )
        self.db.conn.commit()
        await interaction.followup.send(f"Giveaway started: {msg.jump_url}", ephemeral=True)

    @extras.command(name="giveaway-end", description="End a giveaway now")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(message_id="The giveaway message's link or ID")
    async def giveaway_end(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id.strip().rstrip("/").rsplit("/", 1)[-1])
        except ValueError:
            return await interaction.response.send_message(
                "That isn't a message link or ID. Right-click the giveaway and choose Copy Message Link.", ephemeral=True)
        # Only this server's giveaways: IDs are global, so without this anyone
        # with Manage Server somewhere could end another server's.
        if self.db.conn.execute(
            "SELECT 1 FROM extras_giveaways WHERE message_id=? AND guild_id=?", (mid, interaction.guild_id)
        ).fetchone() is None:
            return await interaction.response.send_message("Giveaway not found in this server.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            ok = await self._end_giveaway(mid)
        except Exception:
            logger.exception("Could not finish giveaway %s from slash command", mid)
            await interaction.followup.send(
                "I couldn't announce the winners. The giveaway will remain active and be retried.",
                ephemeral=True,
            )
            return
        await interaction.followup.send("Giveaway ended." if ok else "Giveaway not found or already ended.", ephemeral=True)

    @staticmethod
    def _can_win(member, min_member_days: int) -> bool:
        """min_member_days keeps freshly made alt accounts from winning."""
        if member is None:
            return False
        if not min_member_days:
            return True
        joined = member.joined_at
        return joined is not None and joined.timestamp() <= time.time() - min_member_days * 86400

    async def _end_giveaway(self, message_id):
        # Claim the giveaway atomically before doing any Discord work. The
        # slash command and the minute loop can both reach this function at the
        # same moment; with a plain "read ended, then later write ended=1" both
        # callers passed the check, picked winners independently, and announced
        # twice - sometimes with different winners.
        claimed = self.db.conn.execute(
            "UPDATE extras_giveaways SET ended=1 WHERE message_id=? AND ended=0", (message_id,)
        )
        self.db.conn.commit()
        if claimed.rowcount == 0:
            return False  # already ended, or being ended by the other caller
        row = self.db.conn.execute(
            "SELECT guild_id,channel_id,message_id,prize,winners,min_member_days FROM extras_giveaways WHERE message_id=?",
            (message_id,),
        ).fetchone()
        if not row:
            return False

        def unclaim():
            """Put the giveaway back so a later attempt can end it properly -
            used when Discord wouldn't let us read the entries at all, so no
            winners were drawn and nothing was announced."""
            self.db.conn.execute("UPDATE extras_giveaways SET ended=0 WHERE message_id=?", (message_id,))
            self.db.conn.commit()

        guild = self.bot.get_guild(row[0])
        if guild is None or guild.unavailable:
            unclaim()  # not connected to that server right now, or it's having an outage
            return False
        channel = guild.get_channel(row[1]) or guild.get_thread(row[1])
        if not channel:
            # Deleted, so there's nowhere to announce it. It stays ended;
            # putting it back made the loop retry it every minute forever.
            return False
        try:
            msg = await channel.fetch_message(row[2])
        except discord.NotFound:
            return False  # message deleted - stays ended, nothing to announce
        except Exception:
            # Any retrieval failure other than a missing/deleted message is
            # retryable; don't falsely tell the caller the giveaway ended.
            unclaim()
            raise
        reaction = discord.utils.get(msg.reactions, emoji="🎉")
        users = []
        if reaction:
            try:
                # Someone who has left the server can't claim a prize.
                users = [u async for u in reaction.users()
                         if not u.bot and self._can_win(guild.get_member(u.id), row[5])]
            except Exception:
                unclaim()
                raise
        random.shuffle(users)
        winners = users[:int(row[4])]
        try:
            if winners:
                mentions = " ".join(u.mention for u in winners)
                await channel.send(
                    f"🎉 Giveaway ended! Prize: **{row[3]}**\nWinner(s): {mentions}",
                    allowed_mentions=discord.AllowedMentions(users=winners),
                )
            else:
                await channel.send(f"🎉 Giveaway ended! Prize: **{row[3]}**\nNo valid entries.")
        except Exception:
            # `ended=1` is also the atomic claim that prevents the command and
            # timer from ending the same giveaway simultaneously. If posting
            # the final announcement fails, release that claim so a later
            # timer pass can retry instead of leaving an unannounced giveaway
            # permanently marked as finished.
            unclaim()
            raise
        return True

    @tasks.loop(minutes=1)
    async def giveaway_loop(self):
        await self.bot.wait_until_ready()
        now = int(time.time())
        # Guarded: an unhandled error (e.g. "database is locked") would stop
        # this tasks.Loop for the rest of the process, so no giveaway would
        # ever end again until a restart.
        try:
            rows = self.db.conn.execute("SELECT message_id FROM extras_giveaways WHERE ended=0 AND end_at<=?", (now,)).fetchall()
        except Exception:
            logger.exception("Failed to list due giveaways")
            return
        for (mid,) in rows:
            try:
                await self._end_giveaway(mid)
            except Exception:
                logger.exception("Failed ending giveaway %s", mid)

    @tasks.loop(minutes=5)
    async def role_reward_retry_loop(self):
        """Re-attempts level-role and invite-milestone grants Discord refused.
        Both kinds of reward are earned once, so without this a single 429 or
        a momentarily wrong role hierarchy loses the reward permanently."""
        await self.bot.wait_until_ready()
        try:
            await utils.retry_pending_role_rewards(self.bot, self.db, logger)
        except Exception:
            logger.exception("Pending role reward retry pass failed")

    @tasks.loop(minutes=1)
    async def counter_loop(self):
        await self.bot.wait_until_ready()
        try:
            rows = self.db.conn.execute("SELECT guild_id,channel_id,kind FROM extras_counters").fetchall()
        except Exception:
            logger.exception("Failed to list live counters")
            return
        for gid, cid, kind in rows:
            try:
                guild = self.bot.get_guild(gid)
                channel = guild.get_channel(cid) if guild else None
                if not guild or not isinstance(channel, discord.VoiceChannel):
                    continue
                if kind == "members":
                    count = guild.member_count
                elif kind == "online":
                    count = sum(1 for m in guild.members if m.status != discord.Status.offline)
                elif kind == "bots":
                    count = sum(1 for m in guild.members if m.bot)
                else:
                    count = len(guild.channels)
                new_name = f"{kind.title()}: {count}"
                # Discord allows only 2 channel renames per 10 minutes per
                # channel. Renaming every minute even when the number hadn't
                # changed burned that budget, so real changes got stuck behind
                # rate limits (and the loop stalled waiting them out).
                if channel.name == new_name:
                    continue
                now = time.monotonic()
                if now - self._counter_renamed.get(cid, float("-inf")) < COUNTER_RENAME_INTERVAL:
                    continue
                self._counter_renamed[cid] = now
                await channel.edit(name=new_name)
            except (discord.Forbidden, discord.HTTPException):
                pass
            except Exception:
                logger.exception("Failed updating live counter %s in guild %s", kind, gid)

    @tasks.loop(minutes=5)
    async def notification_loop(self):
        await self.bot.wait_until_ready()
        # Isolated from each other and guarded as a whole: a DB error while
        # reading the subscription list (which sits outside the per-row guards)
        # would otherwise stop this loop for the life of the process, and a
        # Twitch failure shouldn't skip the RSS pass either.
        try:
            await self._poll_twitch()
        except Exception:
            logger.exception("Twitch poll pass failed")
        try:
            await self._poll_feeds()
        except Exception:
            logger.exception("Feed poll pass failed")

    async def _poll_twitch(self):
        client_id = os.getenv("TWITCH_CLIENT_ID")
        secret = os.getenv("TWITCH_CLIENT_SECRET")
        if not client_id or not secret:
            return
        rows = self.db.conn.execute("SELECT guild_id,username,channel_id,last_live FROM extras_twitch").fetchall()
        if not rows:
            return
        try:
            async with aiohttp.ClientSession() as session:
                token_resp = await session.post("https://id.twitch.tv/oauth2/token", params={"client_id": client_id, "client_secret": secret, "grant_type": "client_credentials"}, timeout=10)
                if token_resp.status != 200:
                    return
                token = (await token_resp.json()).get("access_token")
                for gid, username, cid, old_live in rows:
                    # Each subscription is isolated: one bad API response or one
                    # failed Discord send used to abort the whole poll cycle and
                    # delay every other configured channel's notification.
                    try:
                        resp = await session.get("https://api.twitch.tv/helix/streams", params={"user_login": username}, headers={"Client-ID": client_id, "Authorization": f"Bearer {token}"}, timeout=10)
                        if resp.status != 200:
                            continue
                        data = await resp.json()
                        live = bool(data.get("data"))
                        if live and not old_live:
                            d = data["data"][0]
                            guild = self.bot.get_guild(gid); channel = guild.get_channel(cid) if guild else None
                            if channel is None:
                                # Same rule as the RSS poller: an unavailable
                                # channel is a failed delivery, so don't record
                                # the stream as announced - retry next poll.
                                continue
                            await channel.send(f"🟣 **{username}** is live on Twitch: {d.get('title','')}"[:2000],
                                               allowed_mentions=discord.AllowedMentions.none())
                        self.db.conn.execute("UPDATE extras_twitch SET last_live=? WHERE guild_id=? AND username=?", (int(live), gid, username))
                        self.db.conn.commit()
                    except Exception:
                        logger.exception("Twitch polling failed for %s (guild %s)", username, gid)
                        continue
        except Exception:
            logger.exception("Twitch polling failed")
        self.db.conn.commit()

    async def _poll_feeds(self):
        rows = self.db.conn.execute("SELECT guild_id,url,channel_id,last_id FROM extras_feeds").fetchall()
        for gid, url, cid, last_id in rows:
            try:
                body = await fetch_feed_bytes(url)
                parsed = await asyncio.to_thread(feedparser.parse, body)
                entries = list(parsed.entries or [])
                if not entries:
                    continue
                # Stable IDs prevent repeats; initialize silently with the newest entry.
                newest = entries[0]
                newest_id = newest.get("id") or newest.get("guid") or newest.get("link") or newest.get("title","")
                feed_ids = [e.get("id") or e.get("guid") or e.get("link") or e.get("title","") for e in entries]
                if not last_id:
                    self.db.conn.execute("UPDATE extras_feeds SET last_id=? WHERE guild_id=? AND url=?", (newest_id, gid, url))
                    self.db.set_feed_seen(gid, url, feed_ids)
                    continue
                # Walk the whole feed rather than a fixed slice: a burst of
                # posts between polls used to push older unseen entries past
                # the 20-entry window, and the cursor then jumped to the newest
                # one, skipping them permanently.
                new_entries = []
                # Already in the feed last time: not new, even if the entry the
                # cursor points at was deleted (that used to repost them all).
                seen = self.db.get_feed_seen(gid, url)
                for entry in entries[:FEED_MAX_BACKLOG]:
                    eid = entry.get("id") or entry.get("guid") or entry.get("link") or entry.get("title","")
                    if eid == last_id:
                        break
                    if eid not in seen:
                        new_entries.append(entry)
                else:
                    if len(entries) > FEED_MAX_BACKLOG:
                        logger.warning(
                            "feed %s (guild %s) has more than %s unseen entries - announcing the newest %s",
                            url, gid, FEED_MAX_BACKLOG, FEED_MAX_BACKLOG,
                        )
                guild = self.bot.get_guild(gid); channel = guild.get_channel(cid) if guild else None
                if not new_entries:
                    self.db.set_feed_seen(gid, url, feed_ids)
                    continue
                if channel is None:
                    # Guild/channel unavailable (deleted, bot removed, cache not
                    # ready). Treat it as a failed delivery: leave the cursor
                    # alone so the entries are announced once the channel is
                    # back, instead of being marked as sent when nothing was.
                    logger.warning("feed %s: channel %s unavailable in guild %s - will retry next poll", url, cid, gid)
                    continue
                # Oldest first, and the cursor only advances past an entry that
                # was actually delivered, so a failed send is retried next poll
                # instead of being skipped.
                delivered = None
                for entry in reversed(new_entries):
                    title = entry.get("title", "New post")
                    link = entry.get("link", "")
                    try:
                        # Titles come from the feed: cut to fit (Discord would
                        # refuse a long one forever) and never let them ping.
                        text = f"📰 **{str(title)[:300]}**" + (f"\n{link}" if link else "")
                        await channel.send(text[:2000], allowed_mentions=discord.AllowedMentions.none())
                    except discord.HTTPException as exc:
                        logger.warning("feed %s: couldn't post entry in guild %s: %s", url, gid, exc)
                        break
                    delivered = entry
                else:
                    self.db.set_feed_seen(gid, url, feed_ids)
                if delivered is not None:
                    newest_id = delivered.get("id") or delivered.get("guid") or delivered.get("link") or delivered.get("title","")
                    self.db.conn.execute("UPDATE extras_feeds SET last_id=? WHERE guild_id=? AND url=?", (newest_id, gid, url))
                    self.db.conn.commit()
            except Exception:
                logger.exception("Feed polling failed for %s", url)
        self.db.conn.commit()


async def setup(bot):
    await bot.add_cog(Extras(bot))
