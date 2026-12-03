"""12-factor application configuration and Chess.com User-Agent validation."""

from __future__ import annotations

import re
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

USER_AGENT_WARNING_MESSAGE = (
    "Configure CHESSCOM_USER_AGENT with your real contact info in .env "
    "before connecting or syncing Chess.com."
)

_PLACEHOLDER_MARKERS = (
    "example.com",
    "example.org",
    "example.net",
    "your-email",
    "youremail",
    "changeme",
    "placeholder",
    "replace-me",
    "replace_me",
    "user@domain",
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"https?://[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class Settings(BaseSettings):
    """Runtime settings loaded strictly from environment variables (12-factor)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="postgresql+psycopg://chesscoach:chesscoach@localhost:5432/chesscoach"
    )
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    stockfish_path: str = Field(default="/usr/games/stockfish")

    chesscom_user_agent: str = Field(default="ChessCoach/0.1 (contact: you@example.com)")
    chesscom_api_base_url: str = Field(default="https://api.chess.com")
    chesscom_min_request_interval_sec: float = Field(default=1.05, ge=0.0)
    chesscom_max_retries: int = Field(default=4, ge=0, le=10)

    # Optional future AI provider keys (never required in Spec 001)
    gemini_api_key: str | None = Field(default=None)
    openai_api_key: str | None = Field(default=None)
    anthropic_api_key: str | None = Field(default=None)

    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def is_user_agent_configured(self) -> bool:
        """Return True only when CHESSCOM_USER_AGENT identifies app + non-placeholder contact."""
        ua = (self.chesscom_user_agent or "").strip()
        if not ua:
            return False

        ua_lower = ua.lower()
        if any(marker in ua_lower for marker in _PLACEHOLDER_MARKERS):
            return False

        has_email = bool(_EMAIL_RE.search(ua))
        has_url = bool(_URL_RE.search(ua))
        if not (has_email or has_url):
            return False

        # Must also include an application identifier, not just a bare email/URL
        stripped_contact = _URL_RE.sub("", _EMAIL_RE.sub("", ua))
        app_tokens = re.findall(r"[A-Za-z0-9]+", stripped_contact)
        return len(app_tokens) >= 1

    def user_agent_warning(self) -> str | None:
        return None if self.is_user_agent_configured() else USER_AGENT_WARNING_MESSAGE

    def is_ai_configured(self) -> bool:
        """Return True if any optional LLM provider key is configured."""
        return any(
            bool((key or "").strip())
            for key in (self.gemini_api_key, self.openai_api_key, self.anthropic_api_key)
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached application settings instance."""
    return Settings()
