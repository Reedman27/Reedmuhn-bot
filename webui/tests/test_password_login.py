# SPDX-License-Identifier: GPL-2.0-or-later
"""This build has one login: the shared WEBUI_PASSWORD. No Discord OAuth, no staff
levels, no per-user access page - and nothing left over that could be reached."""
from __future__ import annotations

import re
import subprocess
import sys

import pytest

import conftest  # noqa: F401
from conftest import TEST_GUILD_ID, TEST_PASSWORD, WEBUI_DIR

CSRF_RE = re.compile(r'name="_csrf_token" value="([A-Za-z0-9_-]+)"')


def _token(client):
    return CSRF_RE.search(client.get("/login").text).group(1)


def test_login_page_is_password_only(anon_client):
    page = anon_client.get("/login")
    assert page.status_code == 200
    assert 'name="password"' in page.text
    assert "Continue with Discord" not in page.text and "OAuth" not in page.text


@pytest.mark.parametrize("path", ["/auth/discord", "/auth/discord/callback"])
def test_discord_oauth_routes_do_not_exist(anon_client, path):
    assert anon_client.get(path).status_code == 404


def test_access_page_and_routes_are_gone(authed_client):
    assert authed_client.get(f"/guild/{TEST_GUILD_ID}/access").status_code == 404
    assert authed_client.post(f"/guild/{TEST_GUILD_ID}/access/add", data={}).status_code in (403, 404)


def test_wrong_password_is_rejected_and_right_one_works(anon_client):
    bad = anon_client.post("/login", data={"password": "nope", "_csrf_token": _token(anon_client)})
    assert bad.status_code == 303 and bad.headers["location"] == "/login?error=failed"
    good = anon_client.post("/login", data={"password": TEST_PASSWORD, "_csrf_token": _token(anon_client)})
    assert good.status_code == 303 and good.headers["location"] == "/"


def test_logged_in_admin_sees_every_server_the_bot_is_in(app_module, authed_client):
    app_module.db.upsert_bot_guild(TEST_GUILD_ID + 1, "Second Guild")
    page = authed_client.get("/")
    assert page.status_code == 200
    assert "Test Guild" in page.text and "Second Guild" in page.text
    assert authed_client.get(f"/guild/{TEST_GUILD_ID + 1}").status_code == 200


def test_a_server_the_bot_is_not_in_is_refused(authed_client):
    resp = authed_client.get("/guild/999999999999999999")
    assert resp.status_code == 303 and resp.headers["location"] == "/?error=no_permission"


def test_public_url_origin_is_trusted_for_posts_behind_a_tls_proxy(app_module, monkeypatch):
    class Req:
        base_url = "http://dash.internal:8080/"
    monkeypatch.setattr(app_module, "WEBUI_PUBLIC_URL", "https://dash.example.com")
    allowed = app_module._allowed_origins(Req())
    assert ("https", "dash.example.com") in allowed and ("http", "dash.internal:8080") in allowed
    monkeypatch.setattr(app_module, "WEBUI_PUBLIC_URL", "")
    assert app_module._allowed_origins(Req()) == {("http", "dash.internal:8080")}


def test_dashboard_refuses_to_start_without_a_password(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "DB_PATH": str(tmp_path / "bot.db")}
    out = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(WEBUI_DIR)!r}); import main"],
                         cwd=WEBUI_DIR, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode != 0
    assert "WEBUI_PASSWORD is not configured" in out.stderr
