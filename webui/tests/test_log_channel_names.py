# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bot worker and WebUI must agree on all private auto-log channel names."""
import discord
import main
import pytest

from cogs.moderation.logging_cog import CATEGORY_LOG_CHANNEL_NAMES, LoggingCog


def test_webui_and_bot_auto_log_channel_names_match():
    assert main.LOG_CATEGORY_CHANNEL_NAMES == CATEGORY_LOG_CHANNEL_NAMES


def test_every_automatic_log_channel_uses_the_lock_divider_prefix():
    expected = {"messages", "members", "moderation", "server", "voice", "automod", "tickets", "reports"}
    assert set(CATEGORY_LOG_CHANNEL_NAMES) == expected
    assert all(name.startswith("🔒┊") for name in CATEGORY_LOG_CHANNEL_NAMES.values())
    assert len(set(CATEGORY_LOG_CHANNEL_NAMES.values())) == len(CATEGORY_LOG_CHANNEL_NAMES)


def test_report_log_channel_has_the_exact_requested_name():
    assert CATEGORY_LOG_CHANNEL_NAMES["reports"] == "🔒┊report-logs"


class RenameDenied(Exception):
    pass


class FakeTextChannel:
    def __init__(self, name: str, fail_rename: bool = False):
        self.name = name
        self.fail_rename = fail_rename
        self.edits = []

    async def edit(self, **kwargs):
        self.edits.append(kwargs)
        if self.fail_rename:
            raise RenameDenied("rename denied")
        self.name = kwargs["name"]
        return self


class FakeGuild:
    def __init__(self, channels):
        self.channels = channels
        self.default_role = object()
        self.me = None
        self.created = []

    async def create_text_channel(self, name, **kwargs):
        channel = FakeTextChannel(name)
        self.created.append((name, kwargs))
        self.channels.append(channel)
        return channel


class FakeLoggingCog:
    _normalize_legacy_log_channel = LoggingCog._normalize_legacy_log_channel
    get_or_create_log_channel = LoggingCog.get_or_create_log_channel


@pytest.mark.asyncio
async def test_legacy_channel_is_renamed_and_reused(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeTextChannel)
    legacy = FakeTextChannel("report-logs")
    guild = FakeGuild([legacy])

    result = await FakeLoggingCog().get_or_create_log_channel(guild, "reports")

    assert result is legacy
    assert legacy.name == "🔒┊report-logs"
    assert legacy.edits == [{
        "name": "🔒┊report-logs",
        "reason": "Standardize private Reedmuhn log channel name",
    }]


@pytest.mark.asyncio
async def test_legacy_channel_is_reused_if_rename_is_denied(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeTextChannel)
    monkeypatch.setattr(discord, "HTTPException", RenameDenied)
    legacy = FakeTextChannel("report-logs", fail_rename=True)
    guild = FakeGuild([legacy])

    result = await FakeLoggingCog().get_or_create_log_channel(guild, "reports")

    assert result is legacy
    assert legacy.name == "report-logs"
    assert len(guild.channels) == 1


@pytest.mark.asyncio
async def test_already_prefixed_channel_is_reused_without_renaming(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeTextChannel)
    channel = FakeTextChannel("🔒┊report-logs")
    guild = FakeGuild([channel])

    result = await FakeLoggingCog().get_or_create_log_channel(guild, "reports")

    assert result is channel
    assert channel.edits == []


@pytest.mark.asyncio
async def test_prefixed_channel_wins_when_legacy_duplicate_exists(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeTextChannel)
    legacy = FakeTextChannel("report-logs")
    current = FakeTextChannel("🔒┊report-logs")
    guild = FakeGuild([legacy, current])

    result = await FakeLoggingCog().get_or_create_log_channel(guild, "reports")

    assert result is current
    assert legacy.edits == []


@pytest.mark.asyncio
async def test_new_automatic_channel_is_created_with_the_standard_prefix(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeTextChannel)
    guild = FakeGuild([])

    result = await FakeLoggingCog().get_or_create_log_channel(guild, "reports")

    assert result.name == "🔒┊report-logs"
    assert guild.created[0][0] == "🔒┊report-logs"
