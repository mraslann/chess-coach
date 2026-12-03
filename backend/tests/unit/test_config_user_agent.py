"""Unit tests for 12-factor Settings and CHESSCOM_USER_AGENT validation (T011)."""

from __future__ import annotations

import pytest

from app.config import USER_AGENT_WARNING_MESSAGE, Settings


@pytest.mark.parametrize(
    "bad_ua",
    [
        "",
        "   ",
        "ChessCoach/0.1 (contact: you@example.com)",
        "ChessCoach/0.1 (contact: alice@example.org)",
        "ChessCoach/0.1 (your-email@mydomain.dev)",
        "ChessCoach/0.1 (changeme@mydomain.dev)",
        "ChessCoach/0.1 (placeholder@mydomain.dev)",
        "ChessCoach/0.1",  # missing contact info
        "alice@mydomain.dev",  # missing app identifier
        "https://chesscoach.dev",  # missing app identifier
    ],
)
def test_invalid_or_placeholder_user_agent_rejected(bad_ua: str) -> None:
    settings = Settings(chesscom_user_agent=bad_ua)
    assert settings.is_user_agent_configured() is False
    assert settings.user_agent_warning() == USER_AGENT_WARNING_MESSAGE


@pytest.mark.parametrize(
    "valid_ua",
    [
        "ChessCoach/0.1 (contact: alice@chesscoach.dev)",
        "ChessCoach/0.1 (+https://chesscoach.dev)",
        "MyChessWorkbench/1.0 (mailto:player@fastmail.com)",
    ],
)
def test_valid_user_agent_accepted(valid_ua: str) -> None:
    settings = Settings(chesscom_user_agent=valid_ua)
    assert settings.is_user_agent_configured() is True
    assert settings.user_agent_warning() is None


def test_ai_configured_defaults_false_without_keys() -> None:
    settings = Settings(gemini_api_key=None, openai_api_key=None, anthropic_api_key=None)
    assert settings.is_ai_configured() is False

    settings_with_key = Settings(gemini_api_key="test-key")
    assert settings_with_key.is_ai_configured() is True
