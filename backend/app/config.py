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
    stockfish_threads: int = Field(default=2, ge=1, le=32)
    stockfish_hash_mb: int = Field(default=128, ge=16, le=4096)
    stockfish_multipv: int = Field(default=3, ge=1, le=5)
    stockfish_standard_depth: int = Field(default=14, ge=8, le=26)
    stockfish_standard_timeout_ms: int = Field(default=8000, ge=500, le=120000)
    stockfish_deep_depth: int = Field(default=20, ge=8, le=26)
    stockfish_deep_timeout_ms: int = Field(default=20000, ge=1000, le=300000)
    stockfish_interactive_depth: int = Field(default=14, ge=8, le=20)
    stockfish_interactive_timeout_ms: int = Field(default=5000, ge=500, le=8000)
    stockfish_interactive_threads: int = Field(default=1, ge=1, le=4)
    stockfish_interactive_hash_mb: int = Field(default=64, ge=16, le=512)
    analysis_min_depth: int = Field(default=10, ge=8, le=24)
    analysis_max_depth: int = Field(default=24, ge=10, le=26)
    auto_analyze_initial_limit: int = Field(default=20, ge=0, le=500)
    analysis_worker_poll_interval_sec: float = Field(default=1.0, ge=0.1, le=30.0)
    analysis_lease_timeout_sec: int = Field(default=180, ge=10, le=3600)
    analysis_max_attempts: int = Field(default=3, ge=1, le=10)

    chesscom_user_agent: str = Field(default="ChessCoach/0.1 (contact: you@example.com)")
    chesscom_api_base_url: str = Field(default="https://api.chess.com")
    chesscom_min_request_interval_sec: float = Field(default=1.05, ge=0.0)
    chesscom_max_retries: int = Field(default=4, ge=0, le=10)

    # Optional future AI provider keys (never required in Spec 001/002)
    gemini_api_key: str | None = Field(default=None)
    openai_api_key: str | None = Field(default=None)
    anthropic_api_key: str | None = Field(default=None)

    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def depth_for_preset(self, preset: str) -> int:
        return self.stockfish_deep_depth if preset == "deep" else self.stockfish_standard_depth

    def timeout_sec_for_depth(self, target_depth: int) -> float:
        ms = (
            self.stockfish_deep_timeout_ms
            if target_depth >= 18
            else self.stockfish_standard_timeout_ms
        )
        return ms / 1000.0

    def timeout_sec_for_preset(self, preset: str) -> float:
        ms = (
            self.stockfish_deep_timeout_ms
            if preset == "deep"
            else self.stockfish_standard_timeout_ms
        )
        return ms / 1000.0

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
