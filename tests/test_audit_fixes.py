# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regression tests for the reliability/security fixes recorded in AUDIT.md.

Everything here runs offline: no Discord, Redis or Lavalink server is needed.
"""
from __future__ import annotations

import asyncio
import os
import signal
import sys
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- Redis ----

@pytest.mark.asyncio
async def test_redis_reconnects_after_an_outage_but_is_throttled():
    from core.redis_client import RedisClient

    client = RedisClient("redis://127.0.0.1:1/0")
    attempts = []

    async def fake_connect():
        attempts.append(1)
        client._last_connect_attempt = asyncio.get_running_loop().time() * 0 + __import__("time").monotonic()

    client.connect = fake_connect
    client._fallback()  # simulate a failed Redis call: now in memory mode
    for _ in range(20):
        await client.set("k", "v", ex=5)
        await client.incr("n")
    assert attempts == [], "must not retry on every call during an outage"

    client._last_connect_attempt -= client.RECONNECT_INTERVAL_SECONDS + 1
    await client.get("k")
    assert attempts == [1], "should retry once the interval has passed"


@pytest.mark.asyncio
async def test_redis_failed_call_releases_the_broken_client():
    from core.redis_client import RedisClient

    closed = asyncio.Event()

    class BrokenRedis:
        async def get(self, key):
            raise ConnectionError("redis went away")

        async def close(self):
            closed.set()

    client = RedisClient("redis://redis:6379/0")
    client._client = BrokenRedis()
    client.enabled = True
    client._last_connect_attempt = __import__("time").monotonic()  # no reconnect now
    assert await client.get("x") is None  # served by the memory fallback
    await asyncio.wait_for(closed.wait(), timeout=1)
    assert client.enabled is False


@pytest.mark.asyncio
async def test_redis_unreachable_server_falls_back_quickly():
    pytest.importorskip("redis")
    from core.redis_client import RedisClient

    client = RedisClient("redis://127.0.0.1:1/0")  # nothing listens on port 1
    await asyncio.wait_for(client.connect(), timeout=10)
    assert client.enabled is False
    assert await client.acquire_cooldown("cd", 30) == 0
    assert await client.acquire_cooldown("cd", 30) > 0


# ------------------------------------------------------------- AI / SSRF ----

@pytest.mark.parametrize("url", [
    "http://127.0.0.1:11434/v1",
    "http://localhost:8080",
    "http://redis:6379",            # compose service names are single-label
    "http://lavalink:2333/v4",
    "http://10.0.0.5/v1",
    "http://192.168.1.10:11434/v1",
    "http://169.254.169.254/latest",
    "http://[::1]/v1",
    "http://[::ffff:127.0.0.1]/v1",
    "http://printer.local/v1",
])
def test_ai_rejects_private_targets_by_default(url):
    pytest.importorskip("discord")
    from cogs.utility.ai import validate_ai_url

    with pytest.raises(ValueError):
        validate_ai_url(url, allow_private=False)


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "gopher://example.com", "ftp://example.com", "notaurl",
    "https://user:pass@api.example.com/v1",
])
def test_ai_rejects_bad_schemes_and_embedded_credentials_always(url):
    pytest.importorskip("discord")
    from cogs.utility.ai import validate_ai_url

    with pytest.raises(ValueError):
        validate_ai_url(url, allow_private=True)


def test_ai_allows_public_hosts_and_operator_opt_in_for_lan():
    pytest.importorskip("discord")
    from cogs.utility.ai import private_ai_urls_allowed, validate_ai_url

    assert validate_ai_url("https://api.openai.com/v1", False) == "https://api.openai.com/v1/chat/completions"
    assert validate_ai_url("https://api.groq.com/openai/v1/chat/completions", False).endswith("/chat/completions")
    assert validate_ai_url("http://192.168.1.10:11434/v1", True) == "http://192.168.1.10:11434/v1/chat/completions"
    with mock.patch.dict(os.environ, {"AI_ALLOW_PRIVATE_URLS": "1"}):
        assert private_ai_urls_allowed() is True
    with mock.patch.dict(os.environ, {"AI_ALLOW_PRIVATE_URLS": ""}):
        assert private_ai_urls_allowed() is False


# -------------------------------------------------------------- Lavalink ----

@pytest.mark.asyncio
async def test_failed_lavalink_node_releases_its_session_and_listener():
    pytest.importorskip("discord")
    from voicelink.pool import Node, NodePool

    listeners = []
    bot = SimpleNamespace(
        user=SimpleNamespace(id=1),
        loop=asyncio.get_running_loop(),
        add_listener=lambda fn, name: listeners.append((fn, name)),
        remove_listener=lambda fn, name: listeners.remove((fn, name)),
    )
    created = []

    async def failing_connect(self):
        created.append(self)
        raise ConnectionError("lavalink is still booting")

    with mock.patch.object(Node, "connect", failing_connect):
        for _ in range(3):
            with pytest.raises(ConnectionError):
                await NodePool.create_node(bot=bot, host="127.0.0.1", port=1, password="x", identifier="T")
    assert len(created) == 3
    assert all(node._session.closed for node in created), "aiohttp session leaked"
    assert listeners == [], "bot listener leaked"
    assert "T" not in NodePool._nodes


# ----------------------------------------------------------------- Music ----

def test_voicelink_player_compiles_without_syntax_warnings():
    source = (ROOT / "voicelink" / "player.py").read_text(encoding="utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        compile(source, "player.py", "exec")


def test_a_zlyrics_html_helper_works():
    pytest.importorskip("bs4")
    from voicelink.lyrics import A_ZLyrics

    find_all = A_ZLyrics().htmlFindAll("<b>Artist</b><div>words</div>")
    assert [el.text for el in find_all("b")] == ["Artist"]


# ---------------------------------------------------------- Live counters ----

@pytest.mark.asyncio
async def test_counter_loop_skips_renames_that_would_not_change_anything():
    discord = pytest.importorskip("discord")
    from cogs.fun.extras import Extras

    unchanged = mock.MagicMock(spec=discord.VoiceChannel)
    unchanged.name = "Members: 5"
    unchanged.edit = mock.AsyncMock()
    changed = mock.MagicMock(spec=discord.VoiceChannel)
    changed.name = "Bots: 1"
    changed.edit = mock.AsyncMock()
    guild = SimpleNamespace(
        member_count=5,
        members=[SimpleNamespace(bot=True), SimpleNamespace(bot=True)],
        get_channel=lambda cid: {1: unchanged, 2: changed}[cid],
    )

    async def ready():
        return None

    fake = SimpleNamespace(
        _counter_renamed={},
        bot=SimpleNamespace(wait_until_ready=ready, get_guild=lambda gid: guild),
        db=SimpleNamespace(conn=SimpleNamespace(execute=lambda *a: SimpleNamespace(
            fetchall=lambda: [(9, 1, "members"), (9, 2, "bots")]))),
    )
    await Extras.counter_loop.coro(fake)
    unchanged.edit.assert_not_awaited()
    changed.edit.assert_awaited_once_with(name="Bots: 2")
    # Renaming again right away would run into Discord's rename limit.
    guild.members.append(SimpleNamespace(bot=True))
    await Extras.counter_loop.coro(fake)
    changed.edit.assert_awaited_once()


@pytest.mark.asyncio
async def test_counter_and_giveaway_loops_survive_database_errors():
    pytest.importorskip("discord")
    from cogs.fun.extras import Extras
    import sqlite3

    def locked(*_a):
        raise sqlite3.OperationalError("database is locked")

    async def ready():
        return None

    fake = SimpleNamespace(
        bot=SimpleNamespace(wait_until_ready=ready),
        db=SimpleNamespace(conn=SimpleNamespace(execute=locked)),
    )
    # Must return normally; an exception here would stop the tasks.Loop forever.
    await Extras.counter_loop.coro(fake)
    await Extras.giveaway_loop.coro(fake)


# -------------------------------------------------------------- Shutdown ----

@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals only")
async def test_sigterm_triggers_a_clean_bot_close():
    pytest.importorskip("discord")
    import bot as botmod

    closed = asyncio.Event()

    class FakeBot:
        def is_closed(self):
            return closed.is_set()

        async def close(self):
            closed.set()

    loop = asyncio.get_running_loop()
    botmod.install_shutdown_signal_handlers(FakeBot())
    try:
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(closed.wait(), timeout=5)
    finally:
        loop.remove_signal_handler(signal.SIGTERM)
        loop.remove_signal_handler(signal.SIGINT)
