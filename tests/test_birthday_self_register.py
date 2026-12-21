# SPDX-License-Identifier: AGPL-3.0-or-later
"""Members adding their own birthday: the dashboard switch, /birthday set and
remove, and the sign-up buttons' pop-up form."""
from __future__ import annotations

import asyncio
import sqlite3
from types import SimpleNamespace

import pytest

from cogs.community import birthdays as bd
from core.db import Db

GUILD, USER = 1, 101


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "bot.db"))


class _Interaction:
    def __init__(self):
        self.guild = SimpleNamespace(id=GUILD)
        self.user = SimpleNamespace(id=USER)
        self.sent = []
        self.modal = None

        async def send_message(text, **kw):
            self.sent.append(text)

        async def send_modal(modal):
            self.modal = modal

        self.response = SimpleNamespace(send_message=send_message, send_modal=send_modal)


def _cog(db):
    cog = bd.Birthdays.__new__(bd.Birthdays)
    cog.bot = SimpleNamespace(db=db)
    return cog


def test_self_register_is_on_by_default_and_can_be_turned_off(db):
    assert db.get_guild_config(GUILD)["birthday_self_register"] is True
    db.set_birthday_self_register(GUILD, False)
    assert db.get_guild_config(GUILD)["birthday_self_register"] is False
    db.set_birthday_self_register(GUILD, True)
    assert db.get_guild_config(GUILD)["birthday_self_register"] is True


def test_old_database_gets_the_setting_turned_on(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE guild_config (guild_id INTEGER PRIMARY KEY, welcome_channel_id INTEGER, "
                 "welcome_message TEXT, autorole_id INTEGER, birthday_channel_id INTEGER)")
    conn.execute("INSERT INTO guild_config (guild_id, birthday_channel_id) VALUES (?, 5)", (GUILD,))
    conn.commit()
    conn.close()
    assert Db(str(path)).get_guild_config(GUILD)["birthday_self_register"] is True


def test_set_and_remove_work_when_allowed(db):
    cog, it = _cog(db), _Interaction()
    asyncio.run(cog.save_own_birthday(it, 3, 14))
    assert db.get_birthday(GUILD, USER) == (3, 14) and "March 14" in it.sent[-1]
    asyncio.run(cog.remove_own_birthday(it))
    assert db.get_birthday(GUILD, USER) is None


def test_switched_off_blocks_set_remove_and_the_button(db):
    db.set_birthday(GUILD, USER, 5, 1)
    db.set_birthday_self_register(GUILD, False)
    cog, it = _cog(db), _Interaction()
    asyncio.run(cog.save_own_birthday(it, 3, 14))
    asyncio.run(cog.remove_own_birthday(it))
    assert db.get_birthday(GUILD, USER) == (5, 1)
    assert it.sent == [bd.SELF_REGISTER_OFF, bd.SELF_REGISTER_OFF]
    view = bd.BirthdayPanel.__new__(bd.BirthdayPanel)
    view.cog = cog
    asyncio.run(bd.BirthdayPanel.add(view, it, None))
    assert it.modal is None and it.sent[-1] == bd.SELF_REGISTER_OFF


def test_impossible_dates_are_refused(db):
    cog, it = _cog(db), _Interaction()
    asyncio.run(cog.save_own_birthday(it, 2, 30))
    assert "only has 29 days" in it.sent[-1] and db.get_birthday(GUILD, USER) is None
    asyncio.run(cog.save_own_birthday(it, 2, 29))  # leap-day birthdays are allowed
    assert db.get_birthday(GUILD, USER) == (2, 29)


@pytest.mark.parametrize("text,expected", [
    ("3", 3), ("03", 3), ("March", 3), ("mar", 3), ("Sept", None), ("sep.", 9), ("13", None), ("", None),
])
def test_month_parsing(text, expected):
    assert bd.parse_month(text) == expected


def test_modal_saves_a_typed_date(db):
    cog, it = _cog(db), _Interaction()
    modal = bd.BirthdayModal.__new__(bd.BirthdayModal)
    modal.cog = cog
    modal.month, modal.day = "october", " 9 "
    asyncio.run(bd.BirthdayModal.on_submit(modal, it))
    assert db.get_birthday(GUILD, USER) == (10, 9)
    modal.month, modal.day = "someday", "x"
    asyncio.run(bd.BirthdayModal.on_submit(modal, it))
    assert "isn't a date" in it.sent[-1]


def test_snapshot_round_trips_the_switch(db):
    db.set_birthday_self_register(GUILD, False)
    data = db.capture_config_snapshot_data(GUILD)
    db.set_birthday_self_register(GUILD, True)
    db.restore_config_snapshot_data(GUILD, data)
    assert db.get_guild_config(GUILD)["birthday_self_register"] is False
