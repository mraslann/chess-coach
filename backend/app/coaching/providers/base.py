"""Thin provider-agnostic LLM protocol & typed error taxonomy (FR-001/FR-003)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

ProviderErrorCode = Literal[
    "not_configured",
    "rate_limit",
    "auth_error",
    "model_not_found",
    "provider_overloaded",
    "timeout",
    "network_error",
    "malformed_response",
    "provider_error",
]


class CoachProviderError(RuntimeError):
    """Sanitized, non-secret provider error for calm UI feedback & retry handling."""

    def __init__(
        self,
        *,
        code: ProviderErrorCode,
        user_message: str,
        retryable: bool = True,
        http_status: int = 502,
    ) -> None:
        super().__init__(user_message)
        self.code: ProviderErrorCode = code
        self.user_message = user_message
        self.retryable = retryable
        self.http_status = http_status


@dataclass(frozen=True)
class LLMToolDefinition:
    """Provider-independent JSON-Schema tool declaration."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class LLMToolCall:
    """Normalized tool call emitted by an LLM turn."""

    call_id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments_error: str | None = None


@dataclass(frozen=True)
class LLMMessage:
    """Normalized message exchanged across bounded tool-calling rounds."""

    role: Literal["user", "assistant", "tool"]
    content: str | None = None
    tool_calls: tuple[LLMToolCall, ...] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_result: dict[str, Any] | None = None
    # Optional provider-specific parts preserved across rounds (e.g. thought signatures)
    raw_provider_content: Any = None


@dataclass(frozen=True)
class LLMTurnResponse:
    """Normalized result from one LLM generation round."""

    text: str
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    raw_provider_content: Any = None


class CoachLLMProvider(Protocol):
    """Thin provider-agnostic interface implemented by Gemini & OpenAI-compatible adapters."""

    @property
    def provider_label(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def generate_turn(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        timeout_sec: float,
        max_output_tokens: int,
    ) -> LLMTurnResponse: ...
