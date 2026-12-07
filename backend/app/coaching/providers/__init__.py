"""Provider-agnostic 2-adapter AI coaching layer (Gemini + OpenAI-compatible)."""

from __future__ import annotations

from app.coaching.providers.base import (
    CoachLLMProvider,
    CoachProviderError,
    LLMMessage,
    LLMToolCall,
    LLMToolDefinition,
    LLMTurnResponse,
)
from app.coaching.providers.gemini import GeminiProvider
from app.coaching.providers.openai_compatible import OpenAICompatibleProvider
from app.config import Settings


def build_coach_provider(settings: Settings) -> CoachLLMProvider:
    """Instantiate the configured provider adapter or raise `not_configured`."""
    provider = settings.resolved_llm_provider()
    model = settings.resolved_llm_model()
    if provider == "disabled" or not model:
        raise CoachProviderError(
            code="not_configured",
            user_message=(
                "AI coaching is not configured. Add a Google Gemini or OpenAI-compatible "
                "provider key in your environment settings to enable coaching."
            ),
            retryable=False,
            http_status=503,
        )
    if provider == "gemini":
        api_key = (settings.gemini_api_key or "").strip()
        return GeminiProvider(api_key=api_key, model=model)
    base_url = settings.effective_openai_base_url()
    assert base_url is not None
    return OpenAICompatibleProvider(
        base_url=base_url,
        api_key=settings.effective_openai_api_key(),
        model=model,
    )


__all__ = [
    "CoachLLMProvider",
    "CoachProviderError",
    "GeminiProvider",
    "LLMMessage",
    "LLMToolCall",
    "LLMToolDefinition",
    "LLMTurnResponse",
    "OpenAICompatibleProvider",
    "build_coach_provider",
]
