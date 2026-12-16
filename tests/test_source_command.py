# SPDX-License-Identifier: GPL-2.0-or-later
"""/source: the link to the source, the LICENSE text and the SPDX headers."""
from pathlib import Path

from cogs.utility import source

ROOT = Path(__file__).resolve().parents[1]


def test_source_url_defaults_to_upstream(monkeypatch):
    monkeypatch.delenv("SOURCE_CODE_URL", raising=False)
    assert source.source_url() == source.DEFAULT_SOURCE_URL


def test_source_url_can_be_pointed_at_a_fork(monkeypatch):
    monkeypatch.setenv("SOURCE_CODE_URL", "  https://example.org/my-fork  ")
    assert source.source_url() == "https://example.org/my-fork"


def test_blank_source_url_falls_back_to_upstream(monkeypatch):
    monkeypatch.setenv("SOURCE_CODE_URL", "   ")
    assert source.source_url() == source.DEFAULT_SOURCE_URL


def test_license_file_is_the_gpl_v2():
    text = (ROOT / "LICENSE").read_text()
    assert text.startswith("GNU GENERAL PUBLIC LICENSE")
    assert "Version 2, June 1991" in text[:120]
    assert "Remote Network Interaction" not in text  # that is the AGPL, not this build


def test_own_python_files_carry_the_spdx_header():
    """Everything except the MIT-licensed Vocard-derived files is GPL-tagged."""
    mit_derived = {ROOT / "cogs" / "music" / "music.py"}
    missing = []
    for path in ROOT.rglob("*.py"):
        if ".git" in path.parts or "voicelink" in path.parts or path in mit_derived:
            continue
        if "GPL-2.0-or-later" not in path.read_text(encoding="utf-8")[:300]:
            missing.append(str(path.relative_to(ROOT)))
    assert not missing, f"missing SPDX header: {missing}"
