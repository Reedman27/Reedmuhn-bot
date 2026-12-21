# SPDX-License-Identifier: AGPL-3.0-or-later
"""When Lavalink restarts it sends a websocket CLOSE frame whose data is the
close code (an int). The listener used to call msg.json() on it and log a
traceback; it now treats it as a normal close and reconnects."""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import pytest

aiohttp = pytest.importorskip("aiohttp")
from voicelink.pool import Node  # noqa: E402


def test_close_frame_is_a_clean_disconnect(caplog):
    frames = [SimpleNamespace(type=aiohttp.WSMsgType.CLOSE, data=1000)]

    class FakeWS:
        async def receive(self):
            return frames.pop(0)

    node = object.__new__(Node)
    node._websocket = FakeWS()
    node._identifier = "DEFAULT"
    node._logger = logging.getLogger("music.lavalink")
    node._available = True

    async def stop_reconnect(_delay):
        raise asyncio.CancelledError

    async def run():
        orig = asyncio.sleep
        asyncio.sleep = stop_reconnect
        try:
            await node._listen()
        except asyncio.CancelledError:
            pass
        finally:
            asyncio.sleep = orig

    with caplog.at_level(logging.INFO, logger="music.lavalink"):
        asyncio.run(run())
    assert node._available is False
    assert "Unexpected error" not in caplog.text
    assert "WebSocket closed" in caplog.text
