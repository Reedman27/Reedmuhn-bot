# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeping the bot running: dead background loops are revived, and the watchdog
exits a process that has lost Discord for too long so the restart policy can
start a fresh one."""
import asyncio
import os
import threading
import time
from pathlib import Path

from discord.ext import commands, tasks

ROOT = Path(__file__).resolve().parents[1]


def _import_bot(tmp_path, monkeypatch):
    os.environ["DB_PATH"] = str(tmp_path / "bot.db")
    monkeypatch.chdir(ROOT)
    import bot
    return bot


class FlakyCog(commands.Cog):
    def __init__(self):
        self.runs = 0
        self.fail_next = True

    @tasks.loop(seconds=0.01)
    async def worker(self):
        self.runs += 1
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("database is locked")

    @tasks.loop(seconds=0.01)
    async def stopped_on_purpose(self):
        pass


def test_failed_loop_is_restarted_and_stopped_loop_is_not(tmp_path, monkeypatch):
    bot = _import_bot(tmp_path, monkeypatch)

    async def run():
        b = bot.MyBot()
        async with b:
            cog = FlakyCog()
            await b.add_cog(cog)
            cog.worker.start()
            cog.stopped_on_purpose.start()
            cog.stopped_on_purpose.cancel()
            for _ in range(100):
                if cog.worker.failed():
                    break
                await asyncio.sleep(0.01)
            assert cog.worker.failed() and not cog.worker.is_running()

            revived = b.revive_failed_loops()
            assert revived == ["FlakyCog.worker"]
            await asyncio.sleep(0.1)
            assert cog.worker.is_running() and cog.runs > 1
            assert not cog.stopped_on_purpose.is_running()
            assert b.revive_failed_loops() == []  # healthy now: nothing to do
            cog.worker.cancel()
            return b.loop_restarts

    assert asyncio.run(run()) == {"FlakyCog.worker": 1}


class FakeBot:
    def __init__(self, last_healthy, shutting_down=False):
        self.last_healthy = last_healthy
        self.shutting_down = shutting_down


def test_watchdog_decision(tmp_path, monkeypatch):
    bot = _import_bot(tmp_path, monkeypatch)
    now = 10_000.0
    assert bot.watchdog_should_exit(FakeBot(now - 901), 900, now)
    assert not bot.watchdog_should_exit(FakeBot(now - 899), 900, now)
    assert not bot.watchdog_should_exit(FakeBot(now - 5000, shutting_down=True), 900, now)
    assert not bot.watchdog_should_exit(FakeBot(now - 5000), 0, now)  # disabled


def test_watchdog_timeout_env(tmp_path, monkeypatch):
    bot = _import_bot(tmp_path, monkeypatch)
    monkeypatch.delenv("WATCHDOG_TIMEOUT_SECONDS", raising=False)
    assert bot.watchdog_timeout_from_env() == 900
    for raw, want in (("0", 0), ("-1", 0), ("60", 180), ("1200", 1200), ("soon", 900)):
        monkeypatch.setenv("WATCHDOG_TIMEOUT_SECONDS", raw)
        assert bot.watchdog_timeout_from_env() == want


def test_watchdog_thread_exits_when_stale_even_if_event_loop_is_blocked(tmp_path, monkeypatch):
    bot = _import_bot(tmp_path, monkeypatch)
    exited = threading.Event()
    codes = []

    def fake_exit(code):
        codes.append(code)
        exited.set()

    stale = FakeBot(time.monotonic() - 10_000)
    bot.start_watchdog(stale, 200, check_every=0.01, exit_fn=fake_exit)
    time.sleep(0.2)  # the "event loop" (this thread) is busy; the watchdog must still act
    assert exited.wait(2) and codes == [1]

    assert bot.start_watchdog(stale, 0, exit_fn=fake_exit) is None  # disabled: no thread
