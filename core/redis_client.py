# SPDX-License-Identifier: AGPL-3.0-or-later
"""Thin async Redis wrapper for ReedMuhn's fast/temporary state layer.

SQLite (core/db.py / voicelink/sqlite_db.py) stays the source of truth for
anything permanent - warnings, cases, tickets, economy balances, music
settings, etc. Redis is only for data that's fine to lose: cooldowns,
rate limits, spam/automod counters, and short-lived cross-process
signaling between the bot and the WebUI.

Redis is optional. If REDIS_URL isn't set, or the server is unreachable,
every method here degrades to a local in-memory fallback (a plain dict
with manual TTL bookkeeping) so a missing/misbehaving Redis instance
never takes the bot down - it just loses the "survives a restart" and
"shared across processes" benefits until Redis is back.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import AsyncIterator, Optional

logger = logging.getLogger("redis_client")

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover - exercised only if the dependency is missing
    aioredis = None


# Strong references for fire-and-forget cleanup tasks (asyncio keeps only weak ones).
_background_tasks: set = set()


class _MemoryFallback:
    """Dict-backed stand-in used when Redis is disabled or unreachable.

    Implements the same surface as RedisClient's real-Redis path, but
    entirely in-process. Pub/sub (`publish`/`listen`) is intentionally a
    no-op here: there is no cross-process signaling without a real Redis
    server, so callers relying on wake signals should keep working off
    their normal polling loop in that case.
    """

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, Optional[float]]] = {}

    def _purge_expired(self, key: str) -> None:
        entry = self._store.get(key)
        if entry is not None and entry[1] is not None and entry[1] <= time.monotonic():
            self._store.pop(key, None)

    async def get(self, key: str) -> Optional[str]:
        self._purge_expired(key)
        entry = self._store.get(key)
        return entry[0] if entry is not None else None

    async def set(self, key: str, value: str, ex: Optional[int] = None, nx: bool = False) -> bool:
        """Returns True when the value was stored. With nx=True the write only
        happens if the key doesn't already exist - the whole check-and-set runs
        without an await in between, so on the single-threaded event loop it is
        as atomic as Redis' own SET NX."""
        self._purge_expired(key)
        if nx and key in self._store:
            return False
        expires_at = time.monotonic() + ex if ex is not None else None
        self._store[key] = (str(value), expires_at)
        return True

    async def incr(self, key: str) -> int:
        self._purge_expired(key)
        entry = self._store.get(key)
        current = int(entry[0]) if entry is not None else 0
        current += 1
        expires_at = entry[1] if entry is not None else None
        self._store[key] = (str(current), expires_at)
        return current

    async def expire(self, key: str, seconds: int) -> None:
        entry = self._store.get(key)
        if entry is not None:
            self._store[key] = (entry[0], time.monotonic() + seconds)

    async def ttl(self, key: str) -> int:
        self._purge_expired(key)
        entry = self._store.get(key)
        if entry is None:
            return -2
        if entry[1] is None:
            return -1
        return max(0, int(entry[1] - time.monotonic()))

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)

    async def publish(self, channel: str, message: str) -> None:
        # No cross-process pub/sub without a real Redis server. Callers
        # (webui wake, bot wake loop) should fall back to their own
        # polling in this case - see docstring above.
        return

    async def publish_json(self, channel: str, payload: dict) -> None:
        return

    async def listen(self, channel: str) -> AsyncIterator[dict]:
        return
        yield  # pragma: no cover - makes this an async generator; unreachable

    async def close(self) -> None:
        return


class RedisClient:
    """Public async Redis wrapper. Connects lazily via `connect()` and
    degrades to `_MemoryFallback` if REDIS_URL is unset, the redis
    package isn't installed, the initial connection fails, or any
    later call raises."""

    # After a failure, wait this long before the next automatic reconnect
    # attempt, so a Redis outage costs one log line per interval rather than
    # one per cooldown check.
    RECONNECT_INTERVAL_SECONDS = 30

    def __init__(self, url: Optional[str]) -> None:
        self.url = url
        self.enabled = False
        self._client: object = _MemoryFallback()
        self._last_connect_attempt = 0.0
        self._warned_unavailable = False

    async def connect(self) -> None:
        if not self.url or aioredis is None:
            self.enabled = False
            self._client = _MemoryFallback()
            return
        self._last_connect_attempt = time.monotonic()
        client = None
        try:
            client = aioredis.from_url(
                self.url,
                decode_responses=True,
                # Fail fast instead of hanging a command for the OS TCP timeout
                # when the Redis container is down. No read timeout: pub/sub
                # listen() legitimately blocks for long periods.
                socket_connect_timeout=5,
                socket_keepalive=True,
            )
            await client.ping()
        except Exception as exc:
            if client is not None:
                try:
                    await client.close()
                except Exception:
                    pass
            # Full traceback only the first time; later retries during the
            # same outage log a single line.
            if not self._warned_unavailable:
                logger.exception("Redis connection failed; falling back to memory")
                self._warned_unavailable = True
            else:
                logger.warning("Redis still unavailable (%s); using memory fallback", type(exc).__name__)
            self._client = _MemoryFallback()
            self.enabled = False
            return
        if self._warned_unavailable:
            logger.info("Redis connection restored")
        self._warned_unavailable = False
        self._client = client
        self.enabled = True

    async def _maybe_reconnect(self) -> None:
        """Reconnect lazily after an outage, at most once per interval."""
        if self.enabled or not self.url or aioredis is None:
            return
        if time.monotonic() - self._last_connect_attempt < self.RECONNECT_INTERVAL_SECONDS:
            return
        await self.connect()

    def _fallback(self) -> _MemoryFallback:
        if not isinstance(self._client, _MemoryFallback):
            broken = self._client
            self._client = _MemoryFallback()
            # Release the broken client's connection pool instead of leaking it.
            close = getattr(broken, "close", None)
            if close is not None:
                try:
                    task = asyncio.get_running_loop().create_task(close())
                    _background_tasks.add(task)
                    task.add_done_callback(_background_tasks.discard)
                except Exception:
                    pass
        self.enabled = False
        # Count the failure as an attempt so reconnects are throttled.
        self._last_connect_attempt = time.monotonic()
        return self._client

    async def get(self, key: str) -> Optional[str]:
        await self._maybe_reconnect()
        try:
            return await self._client.get(key)
        except Exception:
            logger.exception("Redis GET failed; falling back to memory")
            return await self._fallback().get(key)

    async def set(self, key: str, value: str, ex: Optional[int] = None, nx: bool = False) -> bool:
        """Returns True when the value was stored. With nx=True a False return
        means the key already existed (real Redis answers SET NX with None)."""
        await self._maybe_reconnect()
        try:
            result = await self._client.set(key, value, ex=ex, nx=nx)
        except Exception:
            logger.exception("Redis SET failed; falling back to memory")
            result = await self._fallback().set(key, value, ex=ex, nx=nx)
        return bool(result) if nx else True

    async def incr(self, key: str) -> int:
        await self._maybe_reconnect()
        try:
            return await self._client.incr(key)
        except Exception:
            logger.exception("Redis INCR failed; falling back to memory")
            return await self._fallback().incr(key)

    async def expire(self, key: str, seconds: int) -> None:
        try:
            await self._client.expire(key, seconds)
        except Exception:
            logger.exception("Redis EXPIRE failed; falling back to memory")
            await self._fallback().expire(key, seconds)

    async def ttl(self, key: str) -> int:
        try:
            return await self._client.ttl(key)
        except Exception:
            logger.exception("Redis TTL failed; falling back to memory")
            return await self._fallback().ttl(key)

    async def delete(self, key: str) -> None:
        try:
            await self._client.delete(key)
        except Exception:
            logger.exception("Redis DELETE failed; falling back to memory")
            await self._fallback().delete(key)

    async def publish(self, channel: str, message: str) -> None:
        if not self.enabled:
            return
        try:
            await self._client.publish(channel, message)
        except Exception:
            logger.exception("Redis PUBLISH failed; disabling Redis until reconnect")
            self._fallback()

    async def publish_json(self, channel: str, payload: dict) -> None:
        if not self.enabled:
            return
        await self.publish(channel, json.dumps(payload, separators=(",", ":")))

    async def listen(self, channel: str) -> AsyncIterator[dict]:
        if not self.enabled or self._client is None:
            return
        pubsub = self._client.pubsub()
        await pubsub.subscribe(channel)
        try:
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                raw = message.get("data")
                try:
                    payload = json.loads(raw)
                except (TypeError, ValueError):
                    logger.warning("Ignoring malformed Redis JSON message on %s", channel)
                    continue
                if isinstance(payload, dict):
                    yield payload
        finally:
            try:
                await pubsub.unsubscribe(channel)
            finally:
                await pubsub.close()

    async def close(self) -> None:
        if self.enabled and self._client is not None:
            try:
                await self._client.close()
            except Exception:
                logger.exception("Error while closing Redis client")
        self._client = _MemoryFallback()
        self.enabled = False

    async def seconds_remaining(self, key: str) -> int:
        """Convenience for cooldown checks: 0 if the key doesn't exist or
        has expired, otherwise the whole seconds left on its TTL."""
        ttl = await self.ttl(key)
        return max(0, ttl)

    async def start_cooldown(self, key: str, seconds: int) -> None:
        """Set a cooldown marker that expires on its own after `seconds`.

        Unconditional - use `acquire_cooldown` when the caller is gating a
        reward on the cooldown, since a separate check-then-set can let two
        near-simultaneous events both pass the check."""
        await self.set(key, "1", ex=seconds)

    async def acquire_cooldown(self, key: str, seconds: int) -> int:
        """Atomically claim a cooldown slot (SET key 1 NX EX seconds).

        Returns 0 when the caller won the slot and may proceed, otherwise the
        seconds left on the existing cooldown. This is a single round trip, so
        unlike seconds_remaining() + start_cooldown() two concurrent callers
        can never both be told the cooldown is clear."""
        if await self.set(key, "1", ex=seconds, nx=True):
            return 0
        remaining = await self.seconds_remaining(key)
        # The key can expire between the SET NX and the TTL read. Report a
        # second rather than 0 so the caller still treats this as "on
        # cooldown" - granting the reward here is the failure we're avoiding.
        return remaining if remaining > 0 else 1
