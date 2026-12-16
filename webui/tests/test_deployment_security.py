# SPDX-License-Identifier: AGPL-3.0-or-later
"""Source-level guardrails for deployment secrets and CI supply-chain pins."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_compose_requires_exposed_service_secrets():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    # No well-known default passwords: every secret must be set explicitly.
    for secret in ("DISCORD_TOKEN", "DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "DISCORD_REDIRECT_URI"):
        assert f"${{{secret}:?{secret}_required_in_.env}}" in compose
    assert "youshallnotpass" not in compose


def test_lavalink_is_optional():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "LAVALINK_PASSWORD:?" not in compose  # the bot must start without music
    bot_block = compose[compose.index("discord-bot:"):compose.index("  redis:")]
    assert "lavalink" not in bot_block.split("depends_on:")[-1]
    lavalink_block = compose[compose.index("  lavalink:"):compose.index("  webui:")]
    assert 'profiles: ["music"]' in lavalink_block
    entrypoint = (ROOT / "lavalink" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "-z \"$LAVALINK_SERVER_PASSWORD\"" in entrypoint and "exit 1" in entrypoint


def test_lavalink_is_not_published_to_the_host():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    block = compose[compose.index("mybot-lavalink"):compose.index("  webui:")]
    assert "expose:" in block
    assert "ports:" not in block


def test_github_actions_are_sha_pinned_with_minimal_contents_permission():
    workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    assert workflows
    pin = re.compile(r"uses:\s+[^\s]+@([0-9a-f]{40})(?:\s|$)")
    for workflow_path in workflows:
        source = workflow_path.read_text(encoding="utf-8")
        uses_lines = [line for line in source.splitlines() if re.match(r"\s*uses:\s", line)]
        assert uses_lines, f"No actions found in {workflow_path.name}"
        for line in uses_lines:
            assert pin.search(line), f"Action is not pinned to a full commit SHA: {workflow_path.name}: {line}"
        assert re.search(r"(?m)^permissions:\s*\n\s+contents:\s+read\s*$", source), (
            f"Missing least-privilege workflow permissions: {workflow_path.name}"
        )


def test_compose_images_are_fully_qualified_for_podman():
    """Podman refuses ambiguous short names (e.g. "redis:7-alpine") without a
    TTY, which broke `podman-compose up -d` on Fedora."""
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    images = re.findall(r"(?m)^\s+image:\s*(\S+)", compose)
    assert images
    for image in images:
        assert "docker.io/" in image, f"image is not fully qualified: {image}"


def test_compose_passes_documented_bot_settings_through():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    bot_block = compose[compose.index("discord-bot:"):compose.index("  redis:")]
    for name in ("BOOT_LOG_CHANNEL_ID", "DISABLED_COGS", "AI_ALLOW_PRIVATE_URLS"):
        assert f"- {name}=" in bot_block, f"{name} is documented in .env.example but not passed to the bot"


def _compose_service_blocks() -> dict[str, str]:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    services = compose[compose.index("\nservices:\n"):]
    parts = re.split(r"(?m)^  ([a-z][a-z0-9_-]*):\s*$", services)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def test_compose_services_have_healthchecks():
    blocks = _compose_service_blocks()
    assert set(blocks) == {"discord-bot", "redis", "lavalink", "webui"}
    for name, block in blocks.items():
        assert "\n    healthcheck:\n" in block, f"{name} has no healthcheck"


def test_containers_only_chown_their_own_files_in_data():
    """./data also holds redis/ and lavalink-plugins/, owned by other
    containers. A recursive chown of /app/data re-owned them on every start."""
    for dockerfile in (ROOT / "Dockerfile", ROOT / "webui" / "Dockerfile"):
        source = dockerfile.read_text(encoding="utf-8")
        cmd = [line for line in source.splitlines() if line.startswith("CMD")]
        assert cmd, dockerfile
        assert "chown -R appuser:appuser /app/data " not in cmd[0] + " "
        assert "chown -R appuser:appuser /app/data &&" not in cmd[0]
        assert cmd[0].startswith('CMD ["'), "use exec form so signals reach the app"


def test_unused_vulnerable_dependencies_stay_removed():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    for name in ("dnspython", "psutil", "humanize", "validators"):
        assert not re.search(rf"(?m)^{name}\b", requirements), name
