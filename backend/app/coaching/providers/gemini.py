"""Google Gemini adapter using the official `google-genai` Python SDK (FR-001)."""

from __future__ import annotations

import asyncio
from typing import Any

from app.coaching.providers.base import (
    CoachProviderError,
    LLMMessage,
    LLMToolCall,
    LLMToolDefinition,
    LLMTurnResponse,
)


def _classify_gemini_exception(exc: Exception) -> CoachProviderError:
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    msg_lower = str(exc).lower()

    if (
        isinstance(exc, TimeoutError | asyncio.TimeoutError)
        or "timeout" in msg_lower
        or "deadline" in msg_lower
    ):
        return CoachProviderError(
            code="timeout",
            user_message="Gemini didn't respond in time.",
            retryable=True,
            http_status=504,
        )
    if (
        status_code == 429
        or "resource_exhausted" in msg_lower
        or "quota" in msg_lower
        or "rate limit" in msg_lower
        or "429" in msg_lower
    ):
        return CoachProviderError(
            code="rate_limit",
            user_message="Gemini rate limit reached. Wait a moment and retry.",
            retryable=True,
            http_status=429,
        )
    if (
        status_code in {401, 403}
        or "api key" in msg_lower
        or "permission" in msg_lower
        or "unauthenticated" in msg_lower
    ):
        return CoachProviderError(
            code="auth_error",
            user_message="Gemini rejected the API key. Check GEMINI_API_KEY in .env.",
            retryable=False,
            http_status=502,
        )
    if (
        status_code == 404
        or "not_found" in msg_lower
        or "no longer available" in msg_lower
    ):
        return CoachProviderError(
            code="model_not_found",
            user_message=(
                "The configured Gemini model isn't available on this key. "
                "Update LLM_MODEL (e.g. gemini-3-flash-preview) in .env."
            ),
            retryable=False,
            http_status=502,
        )
    if status_code == 503 or "unavailable" in msg_lower or "high demand" in msg_lower:
        return CoachProviderError(
            code="provider_overloaded",
            user_message="Gemini is overloaded right now.",
            retryable=True,
            http_status=503,
        )
    if (
        "connection" in msg_lower
        or "network" in msg_lower
        or "dns" in msg_lower
        or "connect" in msg_lower
    ):
        return CoachProviderError(
            code="network_error",
            user_message="Couldn't reach Gemini. Check your connection.",
            retryable=True,
            http_status=502,
        )
    return CoachProviderError(
        code="provider_error",
        user_message="Gemini returned an error.",
        retryable=True,
        http_status=502,
    )


class GeminiProvider:
    """Thin Google Gemini adapter built on `google.genai` with manual tool calling."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = client

    @property
    def provider_label(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        from google import genai

        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _build_contents(self, messages: list[LLMMessage]) -> list[Any]:
        from google.genai import types

        contents: list[Any] = []
        pending_tool_parts: list[Any] = []

        def flush_tools() -> None:
            nonlocal pending_tool_parts
            if pending_tool_parts:
                contents.append(types.Content(role="user", parts=pending_tool_parts))
                pending_tool_parts = []

        for msg in messages:
            if msg.role == "tool":
                pending_tool_parts.append(
                    types.Part.from_function_response(
                        name=msg.tool_name or "unknown_tool",
                        response=msg.tool_result or {},
                    )
                )
                continue

            flush_tools()

            if msg.role == "assistant":
                if msg.raw_provider_content is not None:
                    contents.append(msg.raw_provider_content)
                    continue
                parts: list[Any] = []
                if msg.content:
                    parts.append(types.Part.from_text(text=msg.content))
                for tc in msg.tool_calls:
                    parts.append(
                        types.Part.from_function_call(
                            name=tc.name,
                            args=tc.arguments,
                        )
                    )
                if parts:
                    contents.append(types.Content(role="model", parts=parts))
            else:
                contents.append(
                    types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=msg.content or "")],
                    )
                )

        flush_tools()
        return contents

    async def generate_turn(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        timeout_sec: float,
        max_output_tokens: int,
    ) -> LLMTurnResponse:
        from google.genai import types

        client = self._get_client()
        declarations = [
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description,
                parameters_json_schema=tool.parameters,
            )
            for tool in tools
        ]
        tool_list = [types.Tool(function_declarations=declarations)] if declarations else None

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=tool_list,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=max_output_tokens,
        )
        contents = self._build_contents(messages)

        response = None
        last_err: CoachProviderError | None = None
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=self._model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=timeout_sec,
                )
                break
            except CoachProviderError as exc:
                last_err = exc
            except Exception as exc:
                last_err = _classify_gemini_exception(exc)

            if attempt == 0 and last_err.code == "provider_overloaded" and timeout_sec >= 5.0:
                await asyncio.sleep(1.2)
                continue
            raise last_err

        assert response is not None

        tool_calls: list[LLMToolCall] = []
        raw_calls = getattr(response, "function_calls", None) or []
        for idx, fc in enumerate(raw_calls):
            fc_name = str(getattr(fc, "name", "") or "").strip()
            fc_id = str(getattr(fc, "id", None) or f"gemini_call_{idx}")
            raw_args = getattr(fc, "args", None)
            if isinstance(raw_args, dict):
                args_dict = dict(raw_args)
                args_err = None
            elif raw_args is None:
                args_dict = {}
                args_err = None
            else:
                args_dict = {}
                args_err = "Tool call arguments must be a JSON object."
            tool_calls.append(
                LLMToolCall(
                    call_id=fc_id,
                    name=fc_name,
                    arguments=args_dict,
                    raw_arguments_error=args_err,
                )
            )

        text_parts: list[str] = []
        raw_content = None
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            raw_content = getattr(candidates[0], "content", None)
            if raw_content is not None:
                for part in getattr(raw_content, "parts", None) or []:
                    part_text = getattr(part, "text", None)
                    if part_text:
                        text_parts.append(str(part_text))

        if not text_parts:
            fallback_text = getattr(response, "text", None)
            if isinstance(fallback_text, str) and fallback_text:
                text_parts.append(fallback_text)

        usage = getattr(response, "usage_metadata", None)
        input_tokens = getattr(usage, "prompt_token_count", None) if usage is not None else None
        output_tokens = (
            getattr(usage, "candidates_token_count", None) if usage is not None else None
        )

        return LLMTurnResponse(
            text="".join(text_parts).strip(),
            tool_calls=tool_calls,
            input_tokens=int(input_tokens) if isinstance(input_tokens, int) else None,
            output_tokens=int(output_tokens) if isinstance(output_tokens, int) else None,
            raw_provider_content=raw_content,
        )
