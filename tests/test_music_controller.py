# SPDX-License-Identifier: AGPL-3.0-or-later
"""The "now playing" panel needs a button layout. Reedmuhn doesn't ship
Vocard's settings.json, so the layout lives in cogs/music/music.py; without
it every /music play logged "'NoneType' object is not iterable"."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")
from cogs.music.music import DEFAULT_CONTROLLER  # noqa: E402
from voicelink.config import Config  # noqa: E402
from voicelink.views import controller as controller_mod  # noqa: E402


def _player(current=True):
    cycle = SimpleNamespace(peek_next=lambda: SimpleNamespace(name="TRACK"))
    queue = SimpleNamespace(history=lambda: [], _repeat=cycle, count=0, tracks=lambda: [], is_empty=True)
    return SimpleNamespace(
        queue=queue, current=object() if current else None, is_paused=False, volume=100,
        _ph=SimpleNamespace(replace=lambda text, _vars: text), settings={},
    )


def test_every_configured_button_exists():
    for row in DEFAULT_CONTROLLER["buttons"]:
        for name in row:
            assert name in controller_mod.BUTTON_TYPE, name
    # Discord allows 5 rows of at most 5 buttons.
    assert len(DEFAULT_CONTROLLER["buttons"]) <= 5
    assert all(len(row) <= 5 for row in DEFAULT_CONTROLLER["buttons"])


def test_panel_builds_with_the_default_layout(monkeypatch):
    monkeypatch.setattr(Config(), "controller", DEFAULT_CONTROLLER, raising=False)

    async def build():
        return controller_mod.InteractiveController(_player())

    view = asyncio.run(build())
    buttons = [item for item in view.children if isinstance(item, discord.ui.Button)]
    assert len(buttons) >= 10
    # Every button shows something (Discord rejects a button with neither).
    assert all(b.emoji or b.label for b in buttons)
    loop = next(b for b in buttons if isinstance(b, controller_mod.Loop))
    assert str(loop.emoji) == "🔂"  # the "track" state was picked


def test_missing_layout_no_longer_crashes(monkeypatch):
    monkeypatch.setattr(Config(), "controller", {}, raising=False)

    async def build():
        return controller_mod.InteractiveController(_player(current=False))

    assert asyncio.run(build()).children == []
