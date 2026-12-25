# SPDX-License-Identifier: AGPL-3.0-or-later
"""Attacks tried in the security audit, kept as tests."""
import asyncio
import json
from types import SimpleNamespace
from unittest import mock

import aiohttp
import pytest
from aiohttp import web

discord = pytest.importorskip("discord")
from cogs.moderation.emergency import Emergency  # noqa: E402
from cogs.moderation.modmail import MAX_RELAY_BYTES, Modmail  # noqa: E402
from cogs.utility import ai  # noqa: E402
from core.db import Db  # noqa: E402
from core.safe_feed import is_public_address, public_connector, validate_feed_url  # noqa: E402

GUILD = 1


@pytest.mark.parametrize("host", [
    "１２７.０.０.１", "①②⑦.0.0.1", "１６９.254.169.254", "127.0.0.1", "[::1]", "[::ffff:127.0.0.1]",
    "[::ffff:a9fe:a9fe]", "[64:ff9b::7f00:1]", "[2002:7f00:1::]", "ｌocalhost", "redis.internal", "224.0.0.1",
])
def test_private_addresses_are_refused_however_they_are_spelled(host):
    with pytest.raises(ValueError):
        ai.validate_ai_url(f"http://{host}/v1", allow_private=False)
    with pytest.raises(ValueError):
        validate_feed_url(f"http://{host}/feed")


def test_public_addresses_still_work():
    assert is_public_address("1.1.1.1") and is_public_address("2606:4700:4700::1111")
    for url in ("https://api.openai.com/v1", "http://1.1.1.1/x", "https://bücher.example/feed"):
        ai.validate_ai_url(url, allow_private=False)
        validate_feed_url(url)


async def _serve(handler):
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, site._server.sockets[0].getsockname()[1]


def test_the_connector_refuses_private_addresses_even_without_validation():
    async def run():
        hits = []

        async def handler(request):
            hits.append(request.path)
            return web.Response(text="internal")

        runner, port = await _serve(handler)
        try:
            async with aiohttp.ClientSession(connector=public_connector()) as session:
                for host in ("127.0.0.1", "１２７.０.０.１", "localhost"):
                    with pytest.raises(aiohttp.ClientConnectionError):
                        await session.get(f"http://{host}:{port}/")
        finally:
            await runner.cleanup()
        assert hits == []

    asyncio.run(run())


def test_an_endless_ai_reply_is_cut_off():
    async def run():
        async def handler(request):
            response = web.StreamResponse()
            await response.prepare(request)
            try:
                for _ in range(100):
                    await response.write(b"x" * 65536)
            except ConnectionError:
                pass
            return response

        runner, port = await _serve(handler)
        try:
            async with aiohttp.ClientSession() as session, session.get(f"http://127.0.0.1:{port}/") as response:
                with pytest.raises(ValueError):
                    await ai._read_limited(response, 200_000)
        finally:
            await runner.cleanup()

    asyncio.run(run())


# ---- emergency actions ----

def _person(member_id, rank, **permissions):
    return SimpleNamespace(
        id=member_id, bot=False, display_name=f"user{member_id}", roles=[], _roles=[], top_role=rank,
        guild_permissions=SimpleNamespace(administrator=False, **permissions), timeout=mock.AsyncMock())


def _run_emergency(tmp_path, requester, action, params, role=None):
    db = Db(str(tmp_path / "t.db"))
    guild = SimpleNamespace(id=GUILD, owner_id=999, me=SimpleNamespace(top_role=100),
                            get_member=lambda i: requester if requester and i == requester.id else None,
                            fetch_member=mock.AsyncMock(side_effect=discord.NotFound(mock.Mock(status=404), "")),
                            get_role=lambda _i: role)
    for person in [requester] + (role.members if role else []):
        if person is not None:
            person.guild = guild
    cog = object.__new__(Emergency)
    cog.bot = SimpleNamespace(db=db, get_guild=lambda _i: guild)
    cog._log = mock.AsyncMock()
    cog._lockdown = mock.AsyncMock(return_value={"locked": 1})
    db.queue_emergency_request(GUILD, action, params)
    asyncio.run(Emergency.poll_emergency_requests.coro(cog))
    status, error, result = db.conn.execute("SELECT status, error, result FROM dashboard_emergency_requests").fetchone()
    return cog, status, error, json.loads(result) if result else None


def test_lockdown_needs_the_discord_permission(tmp_path):
    cog, status, error, _ = _run_emergency(tmp_path, _person(5, 10), "lockdown", {"requested_by": 5})
    assert status == "failed" and "Manage Channels" in error
    cog._lockdown.assert_not_awaited()


def test_lockdown_runs_for_someone_who_may(tmp_path):
    cog, status, *_ = _run_emergency(tmp_path, _person(5, 10, manage_channels=True), "lockdown", {"requested_by": 5})
    assert status == "completed"
    cog._lockdown.assert_awaited_once()


@pytest.mark.parametrize("params", [{}, {"requested_by": None}, {"requested_by": 6}])
def test_lockdown_refused_when_the_requester_is_unknown_or_gone(tmp_path, params):
    cog, status, *_ = _run_emergency(tmp_path, None, "lockdown", params)
    assert status == "failed"
    cog._lockdown.assert_not_awaited()


def test_mass_timeout_skips_people_ranked_above_the_requester(tmp_path):
    below, above = _person(20, 5), _person(21, 50)
    role = SimpleNamespace(name="r", members=[below, above])
    _cog, status, _error, result = _run_emergency(
        tmp_path, _person(5, 10, moderate_members=True), "mass_timeout",
        {"requested_by": 5, "role_id": 3, "duration_seconds": 60}, role)
    assert status == "completed" and (result["timed_out"], result["skipped"]) == (1, 1)
    below.timeout.assert_awaited_once()
    above.timeout.assert_not_awaited()


def test_modmail_does_not_download_huge_files():
    def attachment(size):
        return SimpleNamespace(size=size, to_file=mock.AsyncMock(return_value=size))

    small, huge = attachment(1000), attachment(500 * 1024 * 1024)
    big = [attachment(MAX_RELAY_BYTES // 2) for _ in range(3)]
    message = SimpleNamespace(attachments=[small, huge, *big])
    files, skipped = asyncio.run(Modmail._collect_files(message, 100 * 1024 * 1024))
    assert sum(files) <= MAX_RELAY_BYTES and len(files) == 2 and skipped == 3
    huge.to_file.assert_not_awaited()


def test_the_connector_still_connects_to_allowed_addresses(monkeypatch):
    monkeypatch.setattr("core.safe_feed.is_public_address", lambda _address: True)

    async def run():
        async def handler(_request):
            return web.Response(text="hello")

        runner, port = await _serve(handler)
        try:
            async with aiohttp.ClientSession(connector=public_connector()) as session:
                for host in ("127.0.0.1", "localhost"):
                    async with session.get(f"http://{host}:{port}/") as response:
                        assert await response.text() == "hello"
        finally:
            await runner.cleanup()

    asyncio.run(run())
