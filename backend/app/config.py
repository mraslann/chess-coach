"""12-factor application configuration, Chess.com User-Agent & AI provider resolution."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

USER_AGENT_WARNING_MESSAGE = (
    "Configure CHESSCOM_USER_AGENT with your real contact info in .env "
    "before connecting or syncing Chess.com."
)

COACH_SETUP_HINT = (
    "Configure GEMINI_API_KEY (or LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL for an "
    "OpenAI-compatible provider) in your environment and restart the backend to enable AI coaching."
)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENAI_COMPATIBLE_MODEL = "gpt-4o-mini"

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})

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

ResolvedProviderLabel = Literal["disabled", "gemini", "openai_compatible"]


def is_local_model_server_url(url: str | None) -> bool:
    """Return True only when a configured OpenAI-compatible URL points to a local server."""
    raw = (url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").strip().lower()
    return host in _LOCAL_HOSTS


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
    lichess_api_base_url: str = Field(default="https://lichess.org")
    lichess_min_request_interval_sec: float = Field(default=1.5, ge=0.0)
    lichess_max_retries: int = Field(default=3, ge=0, le=10)
    auto_sync_min_interval_hours: float = Field(default=6.0, ge=0.0, le=168.0)
    weekly_digest_check_interval_sec: float = Field(default=900.0, ge=10.0, le=86400.0)

    # Spec 005: Provider-agnostic 2-adapter AI Coaching configuration (zero-key baseline)
    llm_provider: str = Field(default="auto")
    gemini_api_key: str | None = Field(default=None)
    llm_base_url: str | None = Field(default=None)
    llm_api_key: str | None = Field(default=None)
    llm_model: str | None = Field(default=None)
    openai_api_key: str | None = Field(default=None)
    anthropic_api_key: str | None = Field(default=None)

    coach_review_timeout_sec: float = Field(default=45.0, ge=5.0, le=120.0)
    coach_qa_timeout_sec: float = Field(default=30.0, ge=5.0, le=120.0)
    coach_max_tool_rounds: int = Field(default=6, ge=1, le=6)
    coach_max_tool_calls: int = Field(default=12, ge=1, le=12)
    coach_max_output_tokens: int = Field(default=2048, ge=256, le=8192)

    # Optional 7-piece Lichess Syzygy endgame tablebase (falls back to local Stockfish)
    tablebase_enabled: bool = Field(default=True)
    tablebase_base_url: str = Field(default="https://tablebase.lichess.ovh/standard")
    tablebase_timeout_sec: float = Field(default=2.5, ge=0.2, le=2.5)

    # Spec 010/011: Personal & invite-only multi-user authentication & cloud proxy config
    auth_mode: Literal["local", "password", "multiuser"] = Field(default="local")
    auth_password_hash: str | None = Field(default=None)
    auth_session_secret: str | None = Field(default=None)
    auth_session_ttl_days: int = Field(default=30, ge=1, le=365)
    auth_cookie_name: str = Field(default="chesscoach_session")
    auth_cookie_secure: bool = Field(default=True)
    auth_rate_limit_max_attempts: int = Field(default=5, ge=1, le=100)
    auth_rate_limit_window_sec: int = Field(default=900, ge=60, le=86400)
    auth_trusted_proxies: str = Field(
        default="127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    )
    auth_allowed_origins: str = Field(default="")
    enable_api_docs: bool | None = Field(default=None)

    # Spec 011: Invite-only multi-user admin bootstrap, email delivery, BYOK & member caps
    admin_email: str | None = Field(default=None)
    admin_password_hash: str | None = Field(default=None)
    admin_notify_email: str | None = Field(default=None)
    app_public_url: str = Field(default="http://localhost:5173")

    email_provider: Literal["console", "smtp", "resend"] = Field(default="console")
    email_from: str = Field(default="ChessCoach <no-reply@chesscoach.local>")
    smtp_host: str | None = Field(default=None)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = Field(default=None)
    smtp_password: str | None = Field(default=None)
    smtp_use_tls: bool = Field(default=True)
    resend_api_key: str | None = Field(default=None)

    byok_encryption_key: str | None = Field(default=None)
    invite_token_ttl_days: int = Field(default=7, ge=1, le=30)
    reset_token_ttl_minutes: int = Field(default=60, ge=10, le=1440)

    member_daily_ai_quota: int = Field(default=20, ge=0, le=10000)
    member_max_queued_jobs: int = Field(default=25, ge=1, le=5000)
    member_max_sync_archives: int = Field(default=24, ge=1, le=240)
    member_max_sync_games: int = Field(default=2000, ge=50, le=50000)
    interactive_rate_limit_per_min: int = Field(default=60, ge=5, le=1000)

    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def auth_allowed_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.auth_allowed_origins.split(",") if origin.strip()]

    def api_docs_enabled(self) -> bool:
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return self.auth_mode == "local"

    def is_auth_enforced(self) -> bool:
        return self.auth_mode in ("password", "multiuser")

    def is_byok_enabled(self) -> bool:
        return bool((self.byok_encryption_key or "").strip())

    def effective_admin_notify_email(self) -> str | None:
        raw = (self.admin_notify_email or "").strip() or (self.admin_email or "").strip()
        return raw.lower() if raw else None

    def normalized_public_url(self) -> str:
        return (self.app_public_url or "http://localhost:5173").strip().rstrip("/")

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

        stripped_contact = _URL_RE.sub("", _EMAIL_RE.sub("", ua))
        app_tokens = re.findall(r"[A-Za-z0-9]+", stripped_contact)
        return len(app_tokens) >= 1

    def user_agent_warning(self) -> str | None:
        return None if self.is_user_agent_configured() else USER_AGENT_WARNING_MESSAGE

    def effective_openai_api_key(self) -> str | None:
        key = (self.llm_api_key or "").strip() or (self.openai_api_key or "").strip()
        return key or None

    def effective_openai_base_url(self) -> str | None:
        base = (self.llm_base_url or "").strip()
        if base:
            return base.rstrip("/")
        if self.effective_openai_api_key():
            return "https://api.openai.com/v1"
        return None

    def _is_gemini_ready(self) -> bool:
        return bool((self.gemini_api_key or "").strip())

    def _is_openai_compatible_ready(self) -> bool:
        base = self.effective_openai_base_url()
        if not base:
            return False
        parsed = urlparse(base)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return False
        if self.effective_openai_api_key():
            return True
        return is_local_model_server_url(base)

    def resolved_llm_provider(self) -> ResolvedProviderLabel:
        """Resolve active provider family cleanly without exposing secrets."""
        raw = (self.llm_provider or "auto").strip().lower()
        if raw in {"disabled", "none", "off", "false"}:
            return "disabled"
        if raw == "gemini":
            return "gemini" if self._is_gemini_ready() else "disabled"
        if raw in {"openai_compatible", "openai-compatible", "openai"}:
            return "openai_compatible" if self._is_openai_compatible_ready() else "disabled"
        # auto resolution: prefer explicit OpenAI-compatible base URL, else Gemini, else OpenAI
        if (self.llm_base_url or "").strip() and self._is_openai_compatible_ready():
            return "openai_compatible"
        if self._is_gemini_ready():
            return "gemini"
        if self._is_openai_compatible_ready():
            return "openai_compatible"
        return "disabled"

    def resolved_llm_model(self) -> str | None:
        provider = self.resolved_llm_provider()
        if provider == "disabled":
            return None
        configured = (self.llm_model or "").strip()
        if configured:
            return configured
        if provider == "gemini":
            return DEFAULT_GEMINI_MODEL
        return DEFAULT_OPENAI_COMPATIBLE_MODEL

    def is_ai_configured(self) -> bool:
        """Return True iff a supported AI coaching provider is actively configured."""
        return self.resolved_llm_provider() != "disabled"

    def coach_status_info(self) -> dict[str, object]:
        """Safe non-secret status summary for /api/coach/status and /api/health."""
        provider = self.resolved_llm_provider()
        configured = provider != "disabled"
        return {
            "configured": configured,
            "provider_label": provider,
            "model_name": self.resolved_llm_model() if configured else None,
            "setup_hint": None if configured else COACH_SETUP_HINT,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached application settings instance."""
    return Settings()
