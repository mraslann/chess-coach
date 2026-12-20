"""Static & packaging verification tests for Spec 010 production stack, PWA icons & scripts."""

from __future__ import annotations

import json
import os
import struct
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HAS_REPO_ROOT = (REPO_ROOT / "docker-compose.prod.yml").exists()

pytestmark = pytest.mark.skipif(
    not HAS_REPO_ROOT,
    reason="Repository root files not mounted inside standalone backend container",
)


def _read_png_ihdr(path: Path) -> tuple[int, int, int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a valid PNG"
    assert data[12:16] == b"IHDR"
    width, height, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    return width, height, bit_depth, color_type


def test_prod_compose_enforces_security_and_resource_invariants() -> None:
    text = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")

    # Only web exposes host ports; db/backend/worker remain internal-only
    assert text.count("ports:") == 1
    assert "5432:5432" not in text
    assert "8000:8000" not in text

    # Auth defaults to password, CORS defaults to empty, API docs disabled
    assert "AUTH_MODE: ${AUTH_MODE:-password}" in text
    assert "CORS_ORIGINS: ${CORS_ORIGINS:-}" in text
    assert "ENABLE_API_DOCS: ${ENABLE_API_DOCS:-false}" in text

    # Worker never mounts HTTP auth secrets and uses pure-Python healthcheck (no pgrep)
    worker_block = text.split("  worker:\n", 1)[1].split("  web:\n", 1)[0]
    worker_active_lines = "\n".join(
        line for line in worker_block.splitlines() if not line.lstrip().startswith("#")
    )
    assert "AUTH_PASSWORD_HASH" not in worker_active_lines
    assert "AUTH_SESSION_SECRET" not in worker_active_lines
    assert "BYOK_ENCRYPTION_KEY" not in worker_active_lines
    assert "SMTP_PASSWORD" not in worker_active_lines
    assert "RESEND_API_KEY" not in worker_active_lines
    assert "/proc/1/cmdline" in worker_active_lines
    assert "pgrep" not in worker_active_lines

    # Web depends on healthy backend and uses Caddy loopback admin healthcheck
    web_block = text.split("  web:\n", 1)[1]
    assert "condition: service_healthy" in web_block
    assert "127.0.0.1:2019/config/" in web_block

    # Container privilege hardening on backend, worker, and web
    assert text.count("no-new-privileges:true") >= 3
    assert text.count("cap_drop:") >= 3

    # Log rotation & persistent volumes present
    assert 'max-size: "10m"' in text
    assert 'max-file: "3"' in text
    assert "pgdata:" in text
    assert "caddy_data:" in text


def test_backend_dockerfile_and_entrypoint_isolation() -> None:
    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    active_dockerfile = "\n".join(
        line for line in dockerfile.splitlines() if not line.lstrip().startswith("#")
    )
    assert "USER chesscoach" in active_dockerfile
    assert 'CMD ["/app/entrypoint.sh"]' in active_dockerfile
    assert "ENTRYPOINT" not in active_dockerfile

    entrypoint = (REPO_ROOT / "backend" / "entrypoint.sh").read_text(encoding="utf-8")
    active_entrypoint = "\n".join(
        line for line in entrypoint.splitlines() if not line.lstrip().startswith("#")
    )
    assert 'if [ "$#" -gt 0 ]; then' in active_entrypoint
    assert 'exec "$@"' in active_entrypoint
    assert "--proxy-headers" not in active_entrypoint
    assert "--workers 1" in active_entrypoint


def test_caddyfile_routing_trusted_proxies_and_headers() -> None:
    caddy = (REPO_ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "trusted_proxies static {$CADDY_TRUSTED_PROXIES:127.0.0.1/32}" in caddy
    assert caddy.index("handle /api/*") < caddy.index("try_files {path} /index.html")
    assert "public, max-age=31536000, immutable" in caddy
    assert "no-cache" in caddy
    assert 'X-Content-Type-Options "nosniff"' in caddy
    assert 'X-Frame-Options "DENY"' in caddy
    assert "Strict-Transport-Security" in caddy
    assert "Content-Security-Policy" in caddy
    assert "script-src 'self'" in caddy
    assert "frame-ancestors 'none'" in caddy
    assert "max_size 2MB" in caddy

    offline_html = (REPO_ROOT / "frontend" / "public" / "offline.html").read_text(encoding="utf-8")
    assert "onclick=" not in offline_html


def test_pwa_icons_dimensions_opaque_apple_icon_and_manifest() -> None:
    icons_dir = REPO_ROOT / "frontend" / "public" / "icons"
    expected = {
        "icon-192.png": (192, 192),
        "icon-512.png": (512, 512),
        "icon-maskable-512.png": (512, 512),
        "apple-touch-icon.png": (180, 180),
    }
    for name, (exp_w, exp_h) in expected.items():
        w, h, bit_depth, color_type = _read_png_ihdr(icons_dir / name)
        assert (w, h) == (exp_w, exp_h), f"{name}: got {w}x{h}"
        assert bit_depth == 8
        # color_type 2 = opaque 24-bit RGB (zero alpha channel -> prevents iOS black-fill)
        if name == "apple-touch-icon.png":
            assert color_type == 2

    svg = (icons_dir / "sightline-knight.svg").read_text(encoding="utf-8")
    assert "#C89B54" in svg and "#EFECE6" in svg

    manifest = json.loads(
        (REPO_ROOT / "frontend" / "public" / "manifest.webmanifest").read_text(encoding="utf-8")
    )
    assert manifest["display"] == "standalone"
    assert manifest["background_color"] == "#121110"
    assert manifest["theme_color"] == "#121110"


def test_shell_scripts_executable_and_valid_syntax() -> None:
    for rel, shell in (
        ("scripts/backup-db.sh", "bash"),
        ("scripts/restore-db.sh", "bash"),
        ("backend/entrypoint.sh", "sh"),
    ):
        path = REPO_ROOT / rel
        assert path.exists(), f"Missing script {rel}"
        assert os.access(path, os.X_OK), f"Script is not executable: {rel}"
        proc = subprocess.run([shell, "-n", str(path)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"Syntax error in {rel}: {proc.stderr}"
