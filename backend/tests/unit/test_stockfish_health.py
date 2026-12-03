"""Unit tests for native Stockfish UCI health probe (T012)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from app.engine.health import check_stockfish_health, resolve_stockfish_path


def test_stockfish_health_succeeds_with_uci_name_and_closes_engine(tmp_path: Path) -> None:
    fake_bin = tmp_path / "stockfish"
    fake_bin.write_text("#!/bin/sh\n")
    fake_bin.chmod(0o755)

    mock_engine = MagicMock()
    mock_engine.id = {"name": "Stockfish 16.1"}

    with patch("app.engine.health.chess.engine.SimpleEngine.popen_uci", return_value=mock_engine):
        result = check_stockfish_health(str(fake_bin))

    assert result.ok is True
    assert result.name == "Stockfish 16.1"
    assert result.path == str(fake_bin)
    assert result.error is None
    mock_engine.quit.assert_called_once()


def test_stockfish_health_fails_when_binary_missing(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist-stockfish"
    with (
        patch("app.engine.health.shutil.which", return_value=None),
        patch("app.engine.health.Path.is_file", return_value=False),
    ):
        assert resolve_stockfish_path(str(missing)) is None
        result = check_stockfish_health(str(missing))

    assert result.ok is False
    assert result.name is None
    assert result.error is not None
    assert "not found" in result.error.lower()


def test_stockfish_health_handles_uci_handshake_error(tmp_path: Path) -> None:
    fake_bin = tmp_path / "broken_stockfish"
    fake_bin.write_text("#!/bin/sh\n")
    fake_bin.chmod(0o755)

    with patch(
        "app.engine.health.chess.engine.SimpleEngine.popen_uci",
        side_effect=RuntimeError("UCI timeout"),
    ):
        result = check_stockfish_health(str(fake_bin))

    assert result.ok is False
    assert result.name is None
    assert result.path == str(fake_bin)
    assert result.error is not None
    assert "UCI timeout" in result.error
