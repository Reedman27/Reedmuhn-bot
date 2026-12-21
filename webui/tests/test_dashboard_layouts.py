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


def _layout_block(styles: str, layout: str) -> str:
    start = styles.index(f'html[data-dashboard-layout="{layout}"] {{')
    return styles[start:styles.index("}", start)]


def test_console_styles_take_their_colours_from_the_theme():
    """Wii and PS3 must not pin their own palette: whatever theme is chosen
    (Dashboard Settings > Theme) applies to them like the Original style."""
    import re
    styles = (WEBUI / "static" / "dashboard-layouts.css").read_text(encoding="utf-8")
    for layout in ("wii", "ps3"):
        block = _layout_block(styles, layout)
        for var in ("--bg", "--card", "--text", "--muted", "--accent", "--border"):
            assert not re.search(rf"{var}\s*:", block), f"{layout} overrides {var}"
        assert "color-scheme" not in block


def test_console_themes_restore_the_classic_looks():
    css = (WEBUI / "static" / "style.css").read_text(encoding="utf-8")
    theme_js = (WEBUI / "static" / "theme.js").read_text(encoding="utf-8")
    for theme in ("wii", "ps3"):
        assert f'[data-theme="{theme}"]' in css and f'[data-theme-preview="{theme}"]' in css
        assert f'id: "{theme}"' in theme_js


def test_ps3_menu_reaches_dashboard_settings():
    """The PS3 style hides the sidebar, so its menu needs its own way to the
    theme picker (a Settings category built from the sidebar footer)."""
    script = (WEBUI / "static" / "dashboard-layouts.js").read_text(encoding="utf-8")
    assert '.sidebar-footer > a' in script and 'name: "Settings"' in script
    assert "ps3Groups.forEach" in script


def test_phone_menu_button_is_wired():
    template = (WEBUI / "templates" / "base.html").read_text(encoding="utf-8")
    sidebar = (WEBUI / "static" / "sidebar.js").read_text(encoding="utf-8")
    css = (WEBUI / "static" / "style.css").read_text(encoding="utf-8")
    assert 'id="sidebar-toggle"' in template and 'aria-controls="app-sidebar"' in template
    assert "getElementById('sidebar-toggle')" in sidebar
    # Hidden only when JavaScript is running (layout-init.js adds js-nav), so
    # the menu still shows without it.
    assert "html.js-nav .sidebar { display:none; }" in css
    assert "classList.add('js-nav')" in (WEBUI / "static" / "layout-init.js").read_text(encoding="utf-8")


def test_static_files_are_revalidated(anon_client):
    """Browsers must check for a new CSS/JS after an update instead of pairing
    a stale stylesheet with new page HTML."""
    response = anon_client.get("/static/style.css")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers.get("etag")


def test_page_titles_follow_one_pattern():
    import re
    for path in (WEBUI / "templates").glob("*.html"):
        match = re.search(r"{% block title %}(.*?){% endblock %}", path.read_text(encoding="utf-8"))
        if not match:
            continue
        title = match.group(1)
        assert "ReedMuhn" not in title and "{{ guild_id }}" not in title, path.name
        assert " · " not in title, path.name
