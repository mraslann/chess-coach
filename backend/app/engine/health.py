"""Native Stockfish binary discovery and UCI readiness handshake."""

from __future__ import annotations

import contextlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import chess.engine


@dataclass(frozen=True)
class EngineHealthResult:
    ok: bool
    name: str | None = None
    path: str | None = None
    error: str | None = None


def resolve_stockfish_path(configured_path: str | None = None) -> str | None:
    """Resolve Stockfish binary: configured path -> PATH lookup -> /usr/games/stockfish."""
    candidates: list[str] = []
    if configured_path and configured_path.strip():
        candidates.append(configured_path.strip())

    which_path = shutil.which("stockfish")
    if which_path:
        candidates.append(which_path)

    candidates.append("/usr/games/stockfish")

    for candidate in candidates:
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def check_stockfish_health(
    configured_path: str | None = None,
    timeout_sec: float = 5.0,
) -> EngineHealthResult:
    """Verify Stockfish binary launches and responds cleanly to a UCI handshake."""
    resolved_path = resolve_stockfish_path(configured_path)
    if not resolved_path:
        return EngineHealthResult(
            ok=False,
            name=None,
            path=configured_path,
            error="Stockfish binary not found or not executable.",
        )

    engine: chess.engine.SimpleEngine | None = None
    try:
        engine = chess.engine.SimpleEngine.popen_uci(resolved_path, timeout=timeout_sec)
        engine_name = engine.id.get("name") or "Stockfish"
        return EngineHealthResult(ok=True, name=engine_name, path=resolved_path)
    except Exception as exc:
        return EngineHealthResult(
            ok=False,
            name=None,
            path=resolved_path,
            error=f"Stockfish UCI handshake failed: {exc}",
        )
    finally:
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                with contextlib.suppress(Exception):
                    engine.close()
