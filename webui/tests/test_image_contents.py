# SPDX-License-Identifier: AGPL-3.0-or-later
"""The dashboard image only copies some of core/ (webui/Dockerfile). The test
suite runs from the full repo, so a missing file there only showed up in
production as a 500 (core/roles.py and core/requester.py, 2026-12-21).

This rebuilds the image's file layout in a temp folder, hides discord.py
(the image doesn't install it), and imports every core module the dashboard
uses - including imports inside functions, which only fail when the page or
action that needs them runs."""
from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WEBUI = REPO / "webui"


def _core_modules_used_by_dashboard() -> set[str]:
    used = set()
    for path in list(WEBUI.glob("*.py")) + list((WEBUI / "routes").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "core":
                if node.module == "core":
                    used.update(f"core.{alias.name}" for alias in node.names)
                else:
                    used.add(node.module)
            elif isinstance(node, ast.Import):
                used.update(a.name for a in node.names if a.name.startswith("core."))
    return used


def _build_image_tree(dest: Path) -> None:
    """Copy what webui/Dockerfile copies: its `COPY core/...` lines, then webui/."""
    dockerfile = (WEBUI / "Dockerfile").read_text(encoding="utf-8")
    for line in dockerfile.splitlines():
        match = re.match(r"COPY\s+(core/\S.*?)\s+(\./core/\S*)\s*$", line)
        if not match:
            continue
        sources, target = match.group(1).split(), dest / match.group(2)
        for source in sources:
            src = REPO / source
            if src.is_dir():
                shutil.copytree(src, target, dirs_exist_ok=True)
            else:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target / src.name)
    shutil.copytree(WEBUI, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("tests", "__pycache__"))


def test_dashboard_image_has_every_core_module_it_imports(tmp_path):
    image = tmp_path / "app"
    _build_image_tree(image)
    modules = sorted(_core_modules_used_by_dashboard())
    assert "core.roles" in modules and "core.requester" in modules  # the check really looks inside functions
    script = f"""
import sys, importlib, importlib.abc
class NoDiscord(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "discord" or name.startswith("discord."):
            raise ModuleNotFoundError("discord.py is not installed in the dashboard image")
sys.meta_path.insert(0, NoDiscord())
sys.path = [p for p in sys.path if p not in ({str(REPO)!r}, {str(WEBUI)!r}, "")]
sys.path.insert(0, {str(image)!r})
import main  # noqa: F401  (routes included)
for name in {modules!r}:
    importlib.import_module(name)
print("ok")
"""
    env = {k: v for k, v in os.environ.items() if k not in ("REDIS_URL", "PYTHONPATH")}
    env.update(DB_PATH=str(tmp_path / "bot.db"), WEBUI_PASSWORD="image-contents-test")
    result = subprocess.run([sys.executable, "-I", "-c", script], cwd=image, env=env,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0 and result.stdout.strip().endswith("ok"), result.stderr[-2000:]
