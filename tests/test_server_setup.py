# SPDX-License-Identifier: AGPL-3.0-or-later
"""/setup, /ticket setup, modmail privacy and which commands show in DMs."""
import asyncio
from types import SimpleNamespace
from unittest import mock

import pytest

discord = pytest.importorskip("discord")
from discord import app_commands  # noqa: E402

import bot as bot_module  # noqa: E402
from cogs.moderation.modmail import Modmail  # noqa: E402
from cogs.utility import setup as setup_cog  # noqa: E402
from cogs.utility.tickets import Tickets  # noqa: E402
from core.db import Db  # noqa: E402

GUILD, USER = 10, 20


@pytest.fixture
def db(tmp_path):
    return Db(str(tmp_path / "t.db"))


def _guild(permissions=discord.Permissions.all(), channels=None, roles=None):
    return SimpleNamespace(id=GUILD, name="Srv", me=SimpleNamespace(guild_permissions=permissions, top_role=5),
                           get_channel=(channels or {}).get, get_role=(roles or {}).get)


def test_fresh_server_has_no_problems_but_a_todo_list(db):
    assert setup_cog.problems(db, _guild()) == []
    steps = setup_cog.checklist(db, GUILD)
    assert steps and not any(done for done, _ in steps)


def test_setup_names_what_is_broken(db):
    db.set_ticket_config(GUILD, 111, None)
    db.set_birthday_channel(GUILD, 222)
    text = "\n".join(setup_cog.problems(db, _guild(discord.Permissions(send_messages=True))))
    assert "Ban Members" in text and "ticket category was deleted" in text and "birthday channel was deleted" in text


def test_dashboard_url_falls_back_to_the_login_address():
    assert setup_cog.dashboard_url({"DISCORD_REDIRECT_URI": "https://x.example/auth/discord/callback"}) == "https://x.example"
    assert setup_cog.dashboard_url({"DASHBOARD_URL": "https://y.example/", "DISCORD_REDIRECT_URI": "https://x/"}) == "https://y.example"
    assert setup_cog.dashboard_url({}) is None


def test_commands_named_by_setup_exist():
    import re
    from scripts.gen_help_commands import collect
    known = {name for entries in collect().values() for name, *_ in entries}
    source = open(setup_cog.__file__, encoding="utf-8").read()
    named = set(re.findall(r"`/([a-z]+(?: [a-z]+)*)`", source))
    assert named and named <= known, named - known


def test_only_dm_friendly_commands_are_offered_in_dms():
    async def go():
        client = discord.Client(intents=discord.Intents.none())
        tree = app_commands.CommandTree(client)
        for name in ("ping", "automod"):
            tree.add_command(app_commands.Group(name=name, description="x"))
        bot_module.MyBot._hide_server_commands_in_dms(SimpleNamespace(tree=tree))
        return {c.name: c.to_dict(tree)["dm_permission"] for c in tree.get_commands()}
    assert asyncio.run(go()) == {"ping": True, "automod": False}


# ---- tickets ----

def _tickets(db):
    cog = Tickets.__new__(Tickets)
    cog.bot = SimpleNamespace(db=db, get_cog=lambda n: None)
    return cog


def _interaction(guild):
    interaction = mock.MagicMock(guild=guild)
    interaction.response.defer = mock.AsyncMock()
    interaction.response.send_message = mock.AsyncMock()
    interaction.followup.send = mock.AsyncMock()
    return interaction


def test_ticket_setup_creates_a_private_category(db):
    everyone = mock.MagicMock()
    guild = mock.MagicMock(id=GUILD, default_role=everyone)
    guild.create_category = mock.AsyncMock(return_value=SimpleNamespace(id=333, name="Tickets"))
    asyncio.run(Tickets.ticket_setup.callback(_tickets(db), _interaction(guild), None, None))
    assert guild.create_category.await_args.kwargs["overwrites"][everyone].view_channel is False
    assert db.get_ticket_config(GUILD)["category_id"] == 333


def test_everyone_cannot_be_the_support_role(db):
    role = mock.MagicMock()
    role.is_default.return_value = True
    asyncio.run(Tickets.ticket_setup.callback(_tickets(db), _interaction(mock.MagicMock(id=GUILD)), role, None))
    assert db.get_ticket_config(GUILD)["category_id"] is None


def test_deleting_a_ticket_channel_frees_the_member(db):
    db.create_ticket(GUILD, 444, USER, "help")
    asyncio.run(_tickets(db).on_guild_channel_delete(SimpleNamespace(id=444, guild=SimpleNamespace(id=GUILD))))
    assert db.get_open_ticket_by_opener(GUILD, USER) is None
    assert db.try_create_ticket(GUILD, 445, USER, "again") is not None


# ---- modmail ----

class FakeDm:
    def __init__(self, mid, content):
        self.id, self.content, self.guild, self.attachments = mid, content, None, []
        self.author = SimpleNamespace(id=USER, bot=False, name="ann")
        self.channel = SimpleNamespace(send=mock.AsyncMock())


def test_two_quick_dms_share_one_thread(db):
    cog = Modmail(SimpleNamespace(db=db))
    relayed, opened = [], []

    async def deliver(message, opening):
        opened.append(message.id)
        await asyncio.sleep(0.01)
        return "channel"

    async def relay(channel, message):
        relayed.append(message.id)

    cog._deliver_dm, cog._relay_to_channel = deliver, relay

    async def go():
        await asyncio.gather(cog._handle_dm(FakeDm(1, "hi")), cog._handle_dm(FakeDm(2, "are you there")))
    asyncio.run(go())
    assert opened == [1] and relayed == [2] and not cog._opening


@pytest.mark.parametrize("pick_seen_while_choosing", [True, False])
def test_the_server_pick_is_not_treated_as_a_message(db, pick_seen_while_choosing):
    cog = Modmail(SimpleNamespace(db=db))
    state = {"choosing": pick_seen_while_choosing, "pick": None if pick_seen_while_choosing else 2, "waiting": []}
    cog._opening[USER] = state
    asyncio.run(cog._handle_dm(FakeDm(2, "1")))
    assert state["waiting"] == []


def test_modmail_hides_the_channel_when_the_category_is_public(db):
    cog = Modmail(SimpleNamespace(db=db))
    everyone, me = object(), object()
    guild = SimpleNamespace(id=GUILD, default_role=everyone, me=me, get_role=lambda r: None)
    for public in (True, False):
        category = SimpleNamespace(permissions_for=lambda r: SimpleNamespace(view_channel=public))
        overwrites = cog._private_overwrites(guild, category)
        assert (overwrites is not None) is public
        if public:
            assert overwrites[everyone].view_channel is False and overwrites[me].view_channel is True


def test_long_relays_are_split_with_the_files_on_the_last_part():
    target = SimpleNamespace(send=mock.AsyncMock())
    asyncio.run(Modmail._send_long(target, "a" * 2100, ["file"]))
    first, last = target.send.await_args_list
    assert len(first.args[0]) == 2000 and len(last.args[0]) == 100 and last.kwargs["files"] == ["file"]
