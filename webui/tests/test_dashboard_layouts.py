# SPDX-License-Identifier: AGPL-3.0-or-later
"""The dashboard styles are client-side presentations over the same routes."""
from pathlib import Path

from jinja2 import Environment


WEBUI = Path(__file__).parents[1]


def test_original_dashboard_is_default_and_all_options_exist():
    init = (WEBUI / "static" / "dashboard-layout-init.js").read_text(encoding="utf-8")
    template = (WEBUI / "templates" / "base.html").read_text(encoding="utf-8")
    script = (WEBUI / "static" / "dashboard-layouts.js").read_text(encoding="utf-8")
    styles = (WEBUI / "static" / "dashboard-layouts.css").read_text(encoding="utf-8")

    assert 'var selected = "original"' in init
    for value, name in (
        ("original", "Original"),
        ("wii", "Wii"),
        ("ps3", "PS3"),
    ):
        assert f'value="{value}"' in template
        assert f'{value}: true' in init
        assert f'dashboardLayout = next' in script
    assert 'data-dashboard-layout="wii"' in styles
    assert 'data-dashboard-layout="ps3"' in styles
    assert 'data-dashboard-layout="original"' not in styles  # Original uses the untouched base stylesheet.


def test_all_layouts_use_one_shared_server_rendered_content_block():
    template = (WEBUI / "templates" / "base.html").read_text(encoding="utf-8")
    assert template.count("{% block content %}") == 1
    assert 'id="sidebar-nav"' in template
    assert 'id="wii-channel-grid"' in template
    assert 'id="ps3-category-bar"' in template
    assert 'id="ps3-options"' in template


def test_layout_assets_are_served_without_auth(anon_client):
    for path in ("/static/dashboard-layout-init.js", "/static/dashboard-layouts.js", "/static/dashboard-layouts.css"):
        response = anon_client.get(path)
        assert response.status_code == 200, path
        assert response.text.strip(), path


def test_navigation_templates_compile_with_original_jinja_filter():
    env = Environment()
    env.filters["nav_visible"] = lambda items, level: items
    env.from_string((WEBUI / "templates" / "base.html").read_text(encoding="utf-8"))
    env.from_string((WEBUI / "templates" / "logging.html").read_text(encoding="utf-8"))


def test_retired_adminator_style_falls_back_to_original():
    init = (WEBUI / "static" / "dashboard-layout-init.js").read_text(encoding="utf-8")
    template = (WEBUI / "templates" / "base.html").read_text(encoding="utf-8")
    assert "adminator" not in init.split("allowed")[1].split("}")[0]
    assert 'value="adminator"' not in template


def test_console_styles_keep_csp_safe_markup():
    template = (WEBUI / "templates" / "base.html").read_text(encoding="utf-8")
    assert "<style" not in template and " style=" not in template and " onclick=" not in template
    assert 'id="wii-bar"' in template and 'id="ps3-clock"' in template
