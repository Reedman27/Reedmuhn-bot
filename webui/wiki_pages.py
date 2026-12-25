# SPDX-License-Identifier: AGPL-3.0-or-later
"""Content for the dashboard Wiki pages.

Plain data, rendered by templates/wiki_topic.html with Jinja autoescaping, so
nothing in here is ever treated as HTML. The slash-command lists are not
written here: each topic names command prefixes and the lines come from the
generated help_commands.py, so they follow the code.

Facts stated here (defaults, limits, behaviour) were taken from the cogs and
the database layer; when one of those changes, update the topic too.
"""
from __future__ import annotations

import re

from help_commands import COMMANDS

GROUPS = (
    "Basics",
    "Moderation & Safety",
    "Community",
    "Fun & Economy",
    "Server Tools",
    "Integrations",
)


def sec(title: str, text=(), bullets=()):
    return {"title": title, "text": list(text), "bullets": list(bullets)}


def topic(slug, title, group, summary, *, page=None, page_label=None, commands=(), sections=(), see_also=()):
    return {
        "slug": slug,
        "title": title,
        "group": group,
        "summary": summary,
        "page": page,  # dashboard sidebar slug ("" is the dashboard home)
        "page_label": page_label or title,
        "commands": tuple(commands),  # command-name prefixes, matched against help_commands.COMMANDS
        "sections": list(sections),
        "see_also": tuple(see_also),
    }


TOPICS = [
    # ------------------------------------------------------------------ Basics
    topic(
        "start", "Getting started", "Basics",
        "What ReedMuhn is, where to begin, and how the dashboard and the bot fit together.",
        page="quickstart", page_label="Quickstart",
        commands=("setup",),
        sections=[
            sec(
                "Description",
                [
                    "ReedMuhn is a Discord bot plus this web dashboard, both working on the same SQLite database. "
                    "Most features can be configured from either place; the dashboard is the easier one because it "
                    "lets you pick channels and roles by name instead of pasting IDs.",
                ],
            ),
            sec(
                "First steps",
                bullets=[
                    "Run /setup in Discord: it lists missing permissions, settings that can't work, and what to turn "
                    "on next.",
                    "Logging: let the dashboard auto-create the log channels.",
                    "AutoMod, Raid Detection and Anti-Nuke: pick thresholds. All three are off until you turn them on.",
                    "Welcome & Roles and Verification: greet and gate new members.",
                    "Temporary Voice is optional; everything else (tickets, reaction roles, leveling, music) is too.",
                ],
            ),
            sec(
                "Dashboard or slash command?",
                [
                    "Moderation works from both: use /moderation ban, kick, timeout and so on, or the Moderation "
                    "page's member actions. A few settings (raid thresholds, for example) are only on the dashboard.",
                    "Slash commands are registered globally unless DEV_GUILD_ID is set, and a global sync can take up "
                    "to an hour to show up in Discord.",
                ],
            ),
        ],
        see_also=("dashboard-access", "moderation", "logging"),
    ),
    topic(
        "dashboard-access", "Dashboard Access", "Basics",
        "Who can sign in to this dashboard for your server, and what they can do.",
        page="access",
        sections=[
            sec(
                "Description",
                [
                    "You sign in with Discord. A server appears only if the bot is installed there and you own it or "
                    "have Manage Server or Administrator. Every server page re-checks this, so changing the server ID "
                    "in the URL does not get anyone anywhere.",
                ],
            ),
            sec(
                "Access levels",
                bullets=[
                    "Default: the owner, Administrators and anyone with Manage Server get full access.",
                    "Only the owner and the people listed: choose this and add nobody to be the only person who sees "
                    "everything.",
                    "Full: everything except editing Dashboard Access, choosing Bot Manager roles and turning on the "
                    "Channel Feed.",
                    "Staff: a trimmed menu (Dashboard, Search, Moderation, Moderation Queue, Reports, Tickets, "
                    "Modmail, Suggestions, Staff Activity, Quickstart and Wiki). Staff can act on cases, warnings, "
                    "reports and tickets, but cannot change settings.",
                ],
            ),
            sec(
                "Notes",
                [
                    "A name on the access list wins over Discord permissions for everyone except the server owner, "
                    "so an Administrator can deliberately be kept to the Staff view.",
                    "Discord permissions are re-checked about once a minute (up to five minutes if Discord can't be "
                    "reached), so someone who loses Manage Server loses that route in. A name on the access list "
                    "keeps its level whatever the person's Discord roles are: remove it from the list to revoke it.",
                    "Moderation actions queued from the dashboard are also checked by the bot against the person's "
                    "own Discord permissions and role position, so dashboard access alone isn't enough to ban someone.",
                    "Add people by user ID or exact username. Display names aren't accepted, because anyone can copy one.",
                    "Nobody can clear or rewrite their own warnings and cases, except the owner and Administrators.",
                ],
            ),
        ],
        see_also=("permissions", "start"),
    ),
    topic(
        "permissions", "Permissions", "Basics",
        "Bot Manager roles and who may use temporary nicknames.",
        page="permissions",
        sections=[
            sec(
                "Bot Manager roles",
                [
                    "Most configuration commands accept three kinds of person: an Administrator, someone with the "
                    "command's normal Discord permission (usually Manage Server), or a member holding a Bot Manager "
                    "role. Choose those roles on the Permissions page.",
                    "Bot Manager and Anti-Nuke moderator roles can't be handed out automatically (reaction roles, "
                    "autorole, levels and so on).",
                    "Bot Manager roles do not open the dashboard; use Dashboard Access for that. A few commands "
                    "(the /extras admin commands, for example) check the Discord permission only and ignore Bot "
                    "Manager roles.",
                ],
            ),
            sec(
                "Temporary nicknames",
                [
                    "The tempnick rule is one of: everyone, only members with a listed role (allowlist), or everyone "
                    "except members with a listed role (denylist).",
                ],
            ),
        ],
        see_also=("dashboard-access", "moderation"),
    ),
    # ------------------------------------------------------- Moderation & Safety
    topic(
        "moderation", "Moderation", "Moderation & Safety",
        "Warnings, timeouts, kicks, bans, tempbans, mutes, purges, numbered cases and staff notes.",
        page="moderation",
        commands=("moderation", "case", "notes", "history"),
        sections=[
            sec(
                "Slash commands and the dashboard",
                [
                    "The slash commands cover warn, warnings, clearwarns, mute, unmute, kick, tempban, purge and "
                    "tempnick. The Moderation page can also queue kick, ban, tempban, unban, mute, unmute, timeout and "
                    "untimeout against a member.",
                    "/moderation purge deletes the newest messages (amount), or with after: everything newer than "
                    "one message. Paste the message's link (right-click > Copy Message Link) or its ID; that message "
                    "itself is kept. Add user to only delete one member's messages. Messages older than 14 days are "
                    "deleted one at a time, so a big purge of old messages can take a few minutes.",
                    "The dashboard is a separate process, so these are queued in the database and carried out by the "
                    "bot. Before acting, the bot checks the person who asked: they need the same Discord permission "
                    "as the slash command (or a Bot Manager role), and their highest role must be above the member's. "
                    "If not, the action is marked failed with the reason, and nothing happens in Discord. Temporary "
                    "failures (rate limits, Discord server errors) are retried with a growing delay, up to six "
                    "attempts. Timeouts are capped at Discord's own limit of 28 days.",
                ],
            ),
            sec(
                "Cases and notes",
                [
                    "Every action is a numbered case with a member history. Deleting a case voids it: it stays for "
                    "audit purposes and is left out of active counts. Staff notes are private to staff.",
                ],
            ),
            sec(
                "Muted role",
                [
                    "Choose the Muted role and what it blocks on the Moderation page. In Discord, /moderation muterole "
                    "create makes or repairs the role and /moderation muterole preset applies a common setup. "
                    "Roles stripped for a mute are restored when the mute ends.",
                ],
            ),
        ],
        see_also=("warnings", "automod", "rules", "logging"),
    ),
    topic(
        "warnings", "Warnings and the warning window", "Moderation & Safety",
        "How warnings add up toward automatic punishments, and why they never expire unless you ask.",
        page="automod", page_label="AutoMod (Warning window, Escalation tiers)",
        commands=("moderation warn",),
        sections=[
            sec(
                "Description",
                [
                    "Saved warnings are permanent. Nothing deletes them automatically; only /moderation clearwarns or "
                    "an explicit Remove or Clear in the dashboard does.",
                    "Escalation tiers (for example 3 warnings: mute, 5: kick) count a member's recent manual warnings "
                    "plus AutoMod violations, starting from their last escalation reset.",
                ],
            ),
            sec(
                "Warning window",
                [
                    "The warning window limits how far back that count looks, in seconds. 0, the default, means "
                    "warnings never age out of the count. Set a number (up to 604800, seven days) if you want old "
                    "warnings to stop counting toward escalation.",
                    "Servers that already had a window saved keep their value until you change it on the AutoMod page.",
                ],
            ),
            sec(
                "Resetting the count",
                [
                    "A punishment that resolves the situation (anything except a plain warn) starts a new "
                    "escalation cycle without deleting history. Warn is not offered as a tier punishment because the "
                    "warning that reaches the threshold is already recorded.",
                    "For manual warnings a tier fires only when the count equals the threshold exactly. For AutoMod "
                    "violations, passing the last tier applies the last tier again.",
                ],
            ),
        ],
        see_also=("automod", "moderation"),
    ),
    topic(
        "automod", "AutoMod", "Moderation & Safety",
        "Automated message and spam protection with an escalating punishment ladder.",
        page="automod",
        commands=("automod",),
        sections=[
            sec(
                "Description",
                ["AutoMod is off until you enable it. Values below are the defaults for a new server."],
            ),
            sec(
                "What it can catch",
                bullets=[
                    "Banned words, optionally including look-alike spellings. Matching is whole-word: a banned word "
                    "inside a longer word only counts if you end it with * (for example bad*). Look-alike (fuzzy) "
                    "matches can be held in a review queue for a moderator to confirm or dismiss instead of being "
                    "punished at once.",
                    "Discord invite links, with an action mode (strike, delete or log), an allowlist of invite codes, "
                    "links or server IDs, a switch to allow this server's own invites, and exempt channels.",
                    "GIFs (uploaded, or linked from Tenor and Giphy), with per-GIF allow and block lists.",
                    "Capital letters: 70 percent, with at least 10 capital letters.",
                    "Mention spam: 5 unique mentions in one message.",
                    "Message spam: 5 messages in 5 seconds.",
                    "Duplicate spam: 4 identical messages within 30 seconds.",
                ],
            ),
            sec(
                "Exemptions",
                ["Roles can be exempted from AutoMod. This is separate from Bot Manager roles."],
            ),
        ],
        see_also=("warnings", "moderation"),
    ),
    topic(
        "antinuke", "Anti-Nuke", "Moderation & Safety",
        "Detects bursts of destructive actions by one person and punishes them automatically.",
        page="antinuke",
        commands=("antinuke",),
        sections=[
            sec(
                "Description",
                [
                    "Anti-Nuke reads the audit log and reacts when the same person crosses a threshold within a short "
                    "window. It cannot stop a single action, because Discord only reports it afterwards. Deleting one "
                    "channel looks normal; five in ten seconds looks like a nuke.",
                ],
            ),
            sec(
                "Defaults",
                bullets=[
                    "Off until enabled.",
                    "Each kind of action is counted separately for each person. Three channel or role deletions, "
                    "webhooks or bot adds within 10 seconds trigger it; bans and kicks have their own limit of ten, "
                    "because moderators often remove several raiders at once.",
                    "Watched actions: channel delete, role delete, ban, kick, webhook create, bot added.",
                    "Punishment: ban. The choices are ban, kick, timeout and strip roles.",
                    "Auto-recovery is on: deleted channels and roles are recreated by name and type only, not "
                    "permissions or position.",
                ],
            ),
            sec(
                "Notes",
                [
                    "Moderator roles can be set on the dashboard: their bans and kicks aren't counted, but their "
                    "deletions still are. Members can also be fully exempted.",
                    "Only the server owner can turn Anti-Nuke off or change who it ignores, so a compromised staff "
                    "account can't switch it off first. While it is on, everyone else can only make it stricter.",
                    "Bans and kicks made through Reedmuhn (slash commands, the dashboard) count too, for the person who "
                    "asked for them.",
                    "Incidents are listed and optionally reported to a log channel.",
                    "Counters live in memory, so a bot restart resets everyone's count to zero.",
                ],
            ),
        ],
        see_also=("raid", "emergency"),
    ),
    topic(
        "raid", "Raid Detection", "Moderation & Safety",
        "Watches how fast people join and reacts when it spikes.",
        page="raid",
        commands=("raidmode",),
        sections=[
            sec(
                "Description",
                [
                    "Raid mode starts when the join threshold is crossed within the window, and stays active while "
                    "people keep joining. It is configured on the dashboard; /raidmode status shows what is set and "
                    "whether raid mode is active.",
                ],
            ),
            sec(
                "Defaults",
                bullets=[
                    "Off until enabled.",
                    "Threshold 10 joins within 60 seconds.",
                    "Action: alert only. Other choices are auto-kick new joiners with young accounts, or lock all "
                    "text channels.",
                    "A young account is one created within the last 168 hours (seven days).",
                    "Raid mode ends 300 seconds after the last join.",
                ],
            ),
        ],
        see_also=("antinuke", "emergency", "verification"),
    ),
    topic(
        "emergency", "Emergency tools", "Moderation & Safety",
        "Dashboard-triggered lockdown, single-channel lock/unlock, invite revoke and mass timeout.",
        page="emergency",
        sections=[
            sec(
                "Description",
                [
                    "The Emergency page is for when something is going wrong right now: a raid, a spam wave, a "
                    "compromised account. Every action is queued by the dashboard and carried out by the bot within "
                    "a couple of seconds, so the bot needs the matching Discord permissions. Results show up in "
                    "Recent emergency actions on the same page and in the moderation log channel.",
                    "These are dashboard-only on purpose: there are no slash commands for them. The server-wide "
                    "actions ask you to type a confirmation phrase first.",
                ],
            ),
            sec(
                "Server-wide lockdown",
                [
                    "Lock down server (phrase LOCKDOWN) denies Send Messages for @everyone in every text and "
                    "announcement channel the bot can manage. Before changing a channel the bot remembers what the "
                    "@everyone permission was, so it can be put back exactly.",
                    "Unlock all (phrase UNLOCK) restores every channel the bot locked to its earlier permission. A "
                    "channel that was already locked before the lockdown is left alone by both buttons.",
                ],
                bullets=[
                    "Running the lockdown again while one is active locks channels that are still open and keeps "
                    "the ones already locked.",
                    "If some channels can't be restored, they stay in the record and the result says how many; "
                    "press Unlock all again to retry them.",
                    "Role-specific overwrites (a role allowed to talk in a channel) are not touched, so staff roles "
                    "with their own allow can still speak.",
                ],
            ),
            sec(
                "Single channels",
                [
                    "Lock or unlock one channel without touching the rest. Pick it from the list and press Lock "
                    "channel or Unlock channel; this asks once but does not need a typed phrase.",
                ],
                bullets=[
                    "Every channel the bot has locked is listed with its own Unlock button. Unlocking one "
                    "mid-lockdown reopens only that channel, with its previous permission.",
                    "A channel locked on its own is in the same record as the lockdown, so Unlock all also "
                    "reopens it.",
                    "Unlocking a channel the bot did not lock (for example one locked by hand) removes its "
                    "@everyone Send Messages deny.",
                    "Unlocking a channel that is not locked changes nothing.",
                ],
            ),
            sec(
                "Revoke all invites",
                [
                    "Phrase REVOKE INVITES. Deletes every active invite link. Members already in the server are not "
                    "affected, and new invites can be made afterwards.",
                ],
            ),
            sec(
                "Mass timeout by role",
                [
                    "Phrase MASS TIMEOUT. Times out every current member of a role for 1 minute up to 28 days, with "
                    "an optional reason that is saved to each member's history.",
                ],
                bullets=[
                    "Skipped automatically: the server owner, Administrators, bots, and anyone whose top role is "
                    "at or above the bot's.",
                ],
            ),
            sec(
                "Bot permissions needed",
                bullets=[
                    "Lockdown and channel lock/unlock: Manage Permissions (Manage Roles) in each channel. "
                    "Channels the bot can't manage are counted as failed.",
                    "Revoke all invites: Manage Server.",
                    "Mass timeout: Moderate Members, and a role above the members being timed out.",
                ],
            ),
            sec(
                "During a raid",
                bullets=[
                    "Lock down the server and revoke invites first to stop the flood.",
                    "Unlock single channels (an announcements or staff channel) as you need them.",
                    "Use Mass timeout on an auto-assigned role if the raiders already have it.",
                    "When it's over, press Unlock all.",
                    "If Raid Detection is set to lock all text channels, it uses this same lockdown, so its "
                    "channels appear here and Unlock all reopens them.",
                ],
            ),
        ],
        see_also=("raid", "antinuke", "verification", "logging"),
    ),
    topic(
        "verification", "Verification", "Moderation & Safety",
        "A button new members click to get a role.",
        page="verification",
        commands=("verification",),
        sections=[
            sec(
                "Description",
                [
                    "Post the verification button in a channel; clicking it gives the member the configured role. "
                    "Use /verification off to turn it off.",
                ],
            ),
        ],
        see_also=("welcome", "raid"),
    ),
    topic(
        "reports", "Reports", "Moderation & Safety",
        "Members report other members; staff triage the reports on the dashboard.",
        page="reports",
        commands=("report",),
        sections=[
            sec(
                "Description",
                [
                    "Reports can be set to notify a channel. On the Reports page staff can change a report's status, "
                    "dismiss it or resolve it. The Staff view includes this page.",
                ],
            ),
        ],
        see_also=("moderation",),
    ),
    topic(
        "rules", "Rules", "Moderation & Safety",
        "Numbered server rules that a warning can cite.",
        page="rules",
        commands=("rule",),
        sections=[
            sec(
                "Description",
                ["Deleting a rule shifts the numbers of later rules down by one."],
            ),
        ],
        see_also=("moderation",),
    ),
    topic(
        "votekick", "Vote kick", "Moderation & Safety",
        "Let the community vote to kick a member.",
        page="moderation", page_label="Moderation (Vote kick settings)",
        commands=("votekick",),
        sections=[
            sec(
                "Description",
                [
                    "Off until enabled. A vote needs 5 yes votes by default and runs for 600 seconds by default. "
                    "Votes are buttons on a message and survive a bot restart.",
                    "To start a vote or take part, someone must have been in the server for a day before the vote "
                    "started. Staff can't be vote-kicked, a vote needs at least 2 yes votes, and each member can "
                    "start one every 5 minutes.",
                ],
            ),
        ],
        see_also=("moderation",),
    ),
    topic(
        "logging", "Logging", "Moderation & Safety",
        "Server activity logs split into five categories.",
        page="logging",
        commands=("logging",),
        sections=[
            sec(
                "Description",
                [
                    "Categories are messages, members, moderation, server and voice, each sent to a channel of your "
                    "choice. /logging setup (or the dashboard's auto-create) makes any missing channels and wires "
                    "them up. Individual channels can be ignored for message logs, and /logging import backfills a "
                    "channel with existing history for one category.",
                ],
            ),
        ],
        see_also=("snapshots",),
    ),
    topic(
        "snapshots", "Snapshots", "Moderation & Safety",
        "Save and restore ReedMuhn's own settings for a server.",
        page="snapshots",
        sections=[
            sec(
                "Description",
                [
                    "A snapshot captures ReedMuhn's settings tables for the server. It does not touch real Discord "
                    "role or channel permissions, so restoring one never changes your server's actual permissions.",
                ],
            ),
        ],
        see_also=("logging",),
    ),
    # --------------------------------------------------------------- Community
    topic(
        "welcome", "Welcome & Roles", "Community",
        "Welcome and goodbye messages, optional welcome card images and an automatic role for new members.",
        page="welcome",
        commands=("welcome",),
        sections=[
            sec(
                "Placeholders",
                [
                    "These work in the welcome and goodbye messages. The page shows a live preview as you type.",
                ],
                [
                    "{mention} or {user}: mentions the member",
                    "{user(name)}: username",
                    "{user(proper)}: display name",
                    "{user(id)}: user ID",
                    "{server}: server name",
                    "{server(id)}: server ID",
                    "{server(members)}: member count",
                ],
            ),
            sec(
                "Notes",
                [
                    "Turning off welcomes or goodbyes keeps the message text, so turning them back on is just picking "
                    "a channel. Goodbyes never ping anyone, since the person has already left.",
                    "The welcome message and the autorole are independent: if posting fails the member still gets "
                    "the role. For the autorole to work, the bot's own role must sit above it in the role list.",
                    "Roles with moderation or admin permissions (Ban Members, Manage Roles, Administrator and similar) "
                    "can't be used as the autorole, the verification role or a reaction role, because anyone could "
                    "get them. Give those roles by hand.",
                ],
            ),
        ],
        see_also=("verification", "stickyroles"),
    ),
    topic(
        "reactionroles", "Reaction Roles", "Community",
        "Give or remove roles when members react to a message.",
        page="reactionroles",
        commands=("reactionrole",),
        sections=[
            sec(
                "Description",
                [
                    "Create a menu message, or bind an emoji on an existing message to a role. The dashboard accepts "
                    "a pasted message link, so Developer Mode is not needed.",
                ],
            ),
        ],
        see_also=("stickyroles",),
    ),
    topic(
        "stickyroles", "Sticky Roles", "Community",
        "Give configured roles back to members who leave and rejoin.",
        page="stickyroles",
        commands=("stickyroles",),
        sections=[
            sec(
                "Description",
                ["Specific roles can be excluded so they are never restored.",
                 "Roles with moderation or admin permissions are never restored automatically, so a kicked staff "
                 "account can't get its powers back just by rejoining. Re-grant those by hand."],
            ),
        ],
        see_also=("welcome", "reactionroles"),
    ),
    topic(
        "suggestions", "Suggestions", "Community",
        "Members submit suggestions; staff review them.",
        page="suggestions",
        commands=("suggestion",),
        sections=[
            sec(
                "Description",
                ["Staff set a suggestion's status from the Suggestions page, which the Staff view includes. A member "
                 "can send one a minute."],
            ),
        ],
    ),
    topic(
        "birthdays", "Birthdays", "Community",
        "Birthday storage and announcements.",
        page="birthdays",
        commands=("birthday",),
        sections=[
            sec(
                "Description",
                ["Members set month and day only; there is no year. Announcements go to the channel you choose."],
            ),
            sec(
                "Members adding their own birthday",
                [
                    "Members can add, change or remove their own birthday with /birthday set and /birthday remove. "
                    "A moderator can also post a sign-up message with /birthday panel: it has an Add my birthday "
                    "button (a short form asks for the month and day) and a Remove mine button.",
                    "Don't want that? Turn off 'Let members add their own birthday' on the Birthdays page. Members "
                    "then can't add, change or remove one themselves (the commands and buttons say so), and "
                    "birthdays already saved stay until you remove them on that page.",
                ],
            ),
        ],
    ),
    topic(
        "polls", "Polls", "Community",
        "Button polls with live results.",
        page="polls",
        commands=("poll",),
        sections=[
            sec(
                "Description",
                [
                    "Two to five options. The person who started a poll can close it; so can anyone who can manage "
                    "the server.",
                ],
            ),
        ],
    ),
    topic(
        "starboard", "Starboard", "Community",
        "Highlight messages that get enough star reactions.",
        page="starboard",
        commands=("starboard",),
        sections=[
            sec(
                "What isn't copied",
                [
                    "A message is skipped when the board would show it to people who can't read it where it was sent: "
                    "channels hidden from ordinary members, private threads, and age-restricted channels when the "
                    "board isn't one.",
                ],
            ),
        ],
    ),
    topic(
        "invites", "Invites", "Community",
        "Work out which invite brought each member, with leaderboards and milestone roles.",
        page="invites",
        commands=("invites",),
        sections=[
            sec(
                "Description",
                [
                    "Milestones give a role when someone's invite count reaches a number. /invites sync-milestones "
                    "re-checks and re-applies them for one member.",
                ],
            ),
        ],
    ),
    topic(
        "counting", "Counting game", "Community",
        "Members take turns posting the next whole number.",
        page="counting",
        commands=("counting",),
        sections=[
            sec(
                "Rules",
                bullets=[
                    "Only plain whole numbers count (no maths, no text), up to 18 digits.",
                    "A wrong number, or posting twice in a row, sends the count back to 0.",
                ],
            ),
            sec(
                "Saves",
                [
                    "Optional and off by default. The whole server shares one bank: it earns a save each time the "
                    "count reaches a multiple of the save interval (50 by default). When a mistake happens and a save "
                    "is banked, the save is spent and counting carries on. Turn saves on or tune them on the "
                    "Counting page.",
                ],
            ),
        ],
    ),
    # ----------------------------------------------------------- Fun & Economy
    topic(
        "fun", "Fun commands", "Fun & Economy",
        "Lightweight community commands.",
        page="fun-commands",
        commands=("fun",),
        sections=[
            sec(
                "Description",
                ["Commands can be switched on or off per server from the Fun Commands page."],
            ),
        ],
    ),
    topic(
        "leveling", "Leveling", "Fun & Economy",
        "XP for chatting, level-up announcements and role rewards.",
        page="leveling",
        commands=("extras rank", "extras leaderboard", "extras levelrole-list"),
        sections=[
            sec(
                "Defaults",
                [
                    "A member earns 10 XP per message, at most once every 60 seconds. Level-up messages can use "
                    "{user}, {level} and {server}. Channels can be set to earn no XP, and a role can carry an XP "
                    "multiplier.",
                    "Level-up messages, level rewards, no-XP channels and XP boosts are set on the Leveling page. "
                    "/extras levelrole-list shows the rewards in Discord.",
                ],
            ),
        ],
        see_also=("economy",),
    ),
    topic(
        "economy", "Economy", "Fun & Economy",
        "Coins, daily rewards and a short-cooldown job.",
        page="economy",
        commands=("extras balance", "extras daily", "extras work", "extras pay", "extras richest"),
        sections=[
            sec(
                "Defaults",
                bullets=[
                    "Daily: 250 coins, plus 25 per day of streak, with the streak bonus capped at 500. Claiming again "
                    "within 48 hours keeps the streak alive.",
                    "Work: 20 to 80 coins, once an hour.",
                ],
            ),
        ],
        see_also=("leveling",),
    ),
    topic(
        "giveaways", "Giveaways", "Fun & Economy",
        "Run giveaways that members enter with a reaction.",
        page="giveaways",
        commands=("extras giveaway",),
        sections=[
            sec(
                "Description",
                [
                    "A giveaway runs from 1 minute up to 10080 minutes (seven days) with 1 to 20 winners. Members "
                    "enter by reacting. Use giveaway-end, or the Giveaways page, to end one early.",
                    "min_member_days limits who can win to people who have been in the server that long, which keeps "
                    "new alt accounts out.",
                ],
            ),
        ],
    ),
    topic(
        "music", "Music", "Fun & Economy",
        "Queues, playlists, lyrics, effects, DJ role and 24/7 mode, played through a Lavalink node.",
        page="music",
        commands=("music",),
        sections=[
            sec(
                "Turning it on",
                [
                    "Music is off until LAVALINK_PASSWORD is set in .env. Start the bundled Lavalink with "
                    "'docker compose --profile music up -d'. Without the password the bot runs normally and the boot "
                    "report shows music as off.",
                ],
            ),
            sec(
                "Per-server settings",
                ["The Music page sets the default volume, DJ role, 24/7 mode and whether the bot joins deafened."],
            ),
            sec(
                "Direct links",
                [
                    "Links to audio files and radio streams are off unless the operator allows them "
                    "(MUSIC_ALLOW_DIRECT_LINKS), because they could be used to reach the operator's private network. "
                    "YouTube, SoundCloud and similar links always work.",
                ],
            ),
            sec(
                "No audio?",
                [
                    "If the bot joins voice but nothing plays and the Lavalink log mentions 'Sign in to confirm you're "
                    "not a bot', that is YouTube tightening its bot detection, not a ReedMuhn bug. Updating the "
                    "YouTube client list or enabling the plugin's OAuth option in lavalink/application.yml are the "
                    "usual fixes; see docs/MUSIC.md in the project.",
                ],
            ),
        ],
    ),
    # ------------------------------------------------------------ Server Tools
    topic(
        "customcommands", "Custom commands", "Server Tools",
        "Per-server text commands.",
        page="commands", page_label="Custom Commands",
        commands=("customcommand",),
        sections=[
            sec(
                "Description",
                [
                    "A trigger is whatever text you choose, such as !rules. When a message matches it the bot replies "
                    "with your text. Replies never ping anyone, and each member has a 3 second cooldown between "
                    "triggers. A server can have up to 200.",
                ],
            ),
        ],
    ),
    topic(
        "reminders", "Reminders and scheduled tasks", "Server Tools",
        "/remindme, plus the list of things waiting to happen.",
        page="scheduled", page_label="Scheduled Tasks",
        commands=("remindme",),
        sections=[
            sec(
                "Description",
                [
                    "Durations look like 10m, 2h or 3d. A background loop checks for due events every 30 seconds, "
                    "and unbans, unmutes, nickname reverts, reminders and poll closes all survive a restart. If one "
                    "fails it is retried later instead of being dropped.",
                    "Each person can have 25 reminders waiting. A reminder is sent as a DM if its channel is gone, or if "
                    "the person has left the server or is timed out.",
                    "The Scheduled Tasks page can cancel a reminder or revert a temporary nickname right away.",
                ],
            ),
        ],
    ),
    topic(
        "tickets", "Tickets", "Server Tools",
        "Private support ticket channels.",
        page="tickets",
        commands=("ticket",),
        sections=[
            sec(
                "Setup",
                [
                    "The Tickets page picks the category tickets are created under and the support role that can "
                    "see them, and whether closing a ticket deletes its channel. In Discord, /ticket setup does the "
                    "same and can create a private category for you. Then /ticket setpanel (or the page) posts the "
                    "'Open a Ticket' button. A member can open one ticket every 2 minutes.",
                ],
            ),
        ],
        see_also=("modmail",),
    ),
    topic(
        "modmail", "Modmail", "Server Tools",
        "Members message the bot; staff reply in a private thread channel.",
        page="modmail",
        commands=("modmail",),
        sections=[
            sec(
                "Description",
                ["Close the thread from inside its channel. Staff can block a member, which also stops a conversation "
                 "that is already open."],
            ),
        ],
        see_also=("tickets",),
    ),
    topic(
        "tempvoice", "Temporary Voice", "Server Tools",
        "Joining a hub channel gives a member their own temporary voice channel.",
        page="tempvoice",
        commands=("voicehub",),
        sections=[
            sec(
                "What the creator can do",
                [
                    "You choose which of these a room's creator gets inside their own room. The defaults are Manage "
                    "Channels, Mute, Deafen and Move Members.",
                ],
                [
                    "Rename, resize and edit the channel",
                    "Manage permissions on the channel",
                    "Create invites to the channel",
                    "Mute people in the channel",
                    "Deafen people in the channel",
                    "Move people out of the channel",
                    "Priority speaker",
                ],
            ),
            sec(
                "Hard limits",
                [
                    "That list is a ceiling enforced in the dashboard, the database and the bot. Administrator, "
                    "Manage Server and server-wide Manage Roles can never be handed out this way.",
                    "Other options: an optional temporary role that is deleted with the room, an optional log "
                    "channel, one room per person, a per-server cap and a short cooldown. /voicehub perms shows "
                    "members what the setup allows.",
                ],
            ),
        ],
    ),
    topic(
        "counters", "Live counters", "Server Tools",
        "Voice channels whose names show live server numbers.",
        page="counters",
        commands=(),
        sections=[
            sec(
                "Description",
                ["Counters show things like member, online, bot and channel counts and are refreshed by the bot."],
            ),
        ],
    ),
    topic(
        "info", "Info and utility commands", "Server Tools",
        "Command help, member lookup, server facts, latency, the source code link and posting as the bot.",
        page="", page_label="Dashboard (server info on the Overview)",
        commands=("help", "whois", "serverinfo", "ping", "source", "say"),
        sections=[
            sec(
                "Notes",
                [
                    "/help lists the commands you can use, and /help topic:<group> lists everything in one group. "
                    "It's built from the bot's live commands, so it's never out of date.",
                    "Admin command groups (AutoMod, Anti-Nuke, Logging, Welcome and similar) are hidden from members "
                    "who lack the matching Discord permission. A server admin can change who sees them in Discord's "
                    "Server Settings, Integrations, Reedmuhn. A Bot Manager role without that permission needs to be "
                    "added there to see them; the bot still checks permissions itself either way.",
                    "/serverinfo shows the same facts as the dashboard Overview: people and bots, channels, roles, "
                    "boosts, owner and server age. /say can only be used by the server owner or an Administrator. "
                    "/source links to the bot's source code and license (AGPLv3).",
                ],
            ),
        ],
    ),
    # ------------------------------------------------------------ Integrations
    topic(
        "ai", "AI assistant", "Integrations",
        "Connect any OpenAI-compatible provider and let members ask it questions.",
        page="ai",
        commands=("ask", "ai"),
        sections=[
            sec(
                "Setup",
                [
                    "Set the provider, base URL, model, API key and system prompt on the AI page. Presets are "
                    "OpenAI-compatible, OpenAI, Groq, Ollama and custom; Ollama needs no API key. The key is stored "
                    "in the private database and never echoed back.",
                ],
            ),
            sec(
                "Limits",
                bullets=[
                    "5 questions per member and 30 per server each minute.",
                    "Prompts up to 4000 characters.",
                    "Channel indexing is opt-in. When it is on, relevant indexed messages are sent to your provider "
                    "as context. /ask only uses channels that everyone who can see its answer can read, and deleted messages"
                    " leave the index; /ai clearindex deletes all of it.",
                ],
            ),
        ],
    ),
    topic(
        "youtube", "YouTube notifications", "Integrations",
        "Announce new uploads from YouTube channels.",
        page="youtube",
        commands=("youtube",),
        sections=[
            sec(
                "Description",
                ["Uploads are detected through each channel's RSS feed. Only the role you pick is pinged. A server can "
                 "watch up to 25 channels."],
            ),
        ],
        see_also=("twitch-feeds",),
    ),
    topic(
        "twitch-feeds", "Twitch and RSS feeds", "Integrations",
        "Live notifications for Twitch channels and posts from RSS or Atom feeds.",
        page="twitch", page_label="Twitch (and RSS Feeds)",
        commands=(),
        sections=[
            sec(
                "Twitch",
                ["Needs TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in .env. Leave them blank to disable Twitch. A server can "
                 "follow up to 25 Twitch channels and 25 feeds, and their titles never ping anyone."],
            ),
            sec(
                "RSS and Atom safety",
                [
                    "Feed URLs must be HTTP or HTTPS, may not contain credentials, and may not point at localhost, "
                    "private or link-local addresses or non-standard ports. Redirects are capped at 3, responses at "
                    "2 MiB, and each fetch times out after 10 seconds. One poll announces at most 50 unseen entries.",
                ],
            ),
        ],
        see_also=("youtube",),
    ),
    topic(
        "talk-feed", "Talk and Channel Feed", "Integrations",
        "Send messages through the bot, and watch a channel from the dashboard.",
        page="talk", page_label="Talk (and Channel Feed)",
        sections=[
            sec(
                "Talk",
                ["Relays a message you write in the dashboard through the bot. You need to be able to see the channel and "
                 "send messages there in Discord."],
            ),
            sec(
                "Channel Feed",
                [
                    "Mirrors your server's messages, private channels included, to the dashboard, read-only. Only "
                    "people who can edit Dashboard Access can turn it on. Turning it off deletes the stored "
                    "rows for your server. Stored messages are pruned to a short retention window and a per-channel "
                    "row cap, and the FEED_RETENTION_DAYS setting can expire them sooner.",
                ],
            ),
        ],
    ),
]

BY_SLUG = {t["slug"]: t for t in TOPICS}


def commands_for(prefixes) -> list[tuple[str, str, str]]:
    """Every generated command whose qualified name starts with one of the prefixes."""
    out = []
    seen = set()
    for lines in COMMANDS.values():
        for qualified, description, requirement in lines:
            if qualified in seen:
                continue
            if any(qualified.startswith(p) for p in prefixes):
                seen.add(qualified)
                out.append((qualified, description, requirement))
    return out


def neighbors(slug: str) -> tuple[dict | None, dict | None]:
    """The topics before and after this one in index order."""
    order = [t for _group, topics in grouped_topics() for t in topics]
    for i, t in enumerate(order):
        if t["slug"] == slug:
            return (order[i - 1] if i > 0 else None, order[i + 1] if i + 1 < len(order) else None)
    return (None, None)


def section_anchor(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "section"


def grouped_topics() -> list[tuple[str, list[dict]]]:
    return [(group, [t for t in TOPICS if t["group"] == group]) for group in GROUPS]


def search_topics(query: str) -> list[dict]:
    """Topics whose title, summary, text or command names contain every word of the query."""
    words = [w for w in query.lower().split() if w]
    if not words:
        return []
    hits = []
    for t in TOPICS:
        parts = [t["title"], t["summary"], t["page_label"], t["slug"]]
        for s in t["sections"]:
            parts += [s["title"], *s["text"], *s["bullets"]]
        parts += [c[0] + " " + c[1] for c in commands_for(t["commands"])]
        haystack = " ".join(parts).lower()
        if all(w in haystack for w in words):
            hits.append(t)
    return hits
