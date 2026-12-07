"""OpenAI-compatible `/chat/completions` + tool-calling adapter via `httpx` (FR-001).

Covers Groq, OpenRouter, Hugging Face Inference Router, OpenAI, and local Ollama cleanly.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.coaching.providers.base import (
    CoachProviderError,
    LLMMessage,
    LLMToolCall,
    LLMToolDefinition,
    LLMTurnResponse,
)


def _format_openai_messages(
    *,
    system_prompt: str,
    messages: list[LLMMessage],
) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for msg in messages:
        if msg.role == "user":
            payload.append({"role": "user", "content": msg.content or ""})
        elif msg.role == "assistant":
            entry: dict[str, Any] = {
                "role": "assistant",
                "content": msg.content if msg.content is not None else "",
            }
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.call_id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            payload.append(entry)
        elif msg.role == "tool":
            payload.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "tool_call",
                    "name": msg.tool_name or "tool",
                    "content": json.dumps(msg.tool_result or {}),
                }
            )
    return payload


class OpenAICompatibleProvider:
    """Thin OpenAI-compatible chat + tool-calling provider backed by `httpx`."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model: str,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = (api_key or "").strip() or None
        self._model = model
        self._http_client = http_client

    @property
    def provider_label(self) -> str:
        return "openai_compatible"

    @property
    def model_name(self) -> str:
        return self._model

    def _endpoint_url(self) -> str:
        if self._base_url.endswith("/chat/completions"):
            return self._base_url
        return f"{self._base_url}/chat/completions"

    async def generate_turn(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        timeout_sec: float,
        max_output_tokens: int,
    ) -> LLMTurnResponse:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        body: dict[str, Any] = {
            "model": self._model,
            "messages": _format_openai_messages(system_prompt=system_prompt, messages=messages),
            "temperature": 0.2,
            "max_tokens": max_output_tokens,
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]
            body["tool_choice"] = "auto"

        url = self._endpoint_url()
        try:
            if self._http_client is not None:
                resp = await self._http_client.post(
                    url,
                    headers=headers,
                    json=body,
                    timeout=timeout_sec,
                )
            else:
                async with httpx.AsyncClient(timeout=timeout_sec) as client:
                    resp = await client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise CoachProviderError(
                code="timeout",
                user_message=(
                    "The AI coach timed out waiting for the provider. Try again in a moment."
                ),
                retryable=True,
                http_status=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise CoachProviderError(
                code="network_error",
                user_message=(
                    "Could not reach the configured AI provider. Check connectivity and retry."
                ),
                retryable=True,
                http_status=502,
            ) from exc

        if resp.status_code == 429:
            raise CoachProviderError(
                code="rate_limit",
                user_message=(
                    "The AI provider rate limit or quota was reached. Wait a moment and retry."
                ),
                retryable=True,
                http_status=429,
            )
        if resp.status_code in {401, 403}:
            raise CoachProviderError(
                code="auth_error",
                user_message=(
                    "The AI provider rejected the credentials. "
                    "Check LLM_API_KEY and LLM_BASE_URL."
                ),
                retryable=False,
                http_status=502,
            )
        if resp.status_code >= 400:
            raise CoachProviderError(
                code="provider_error",
                user_message=(
                    f"The AI provider returned HTTP {resp.status_code}. Try again in a moment."
                ),
                retryable=True,
                http_status=502,
            )

        try:
            data = resp.json()
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise ValueError("Missing choices in provider response.")
            message = choices[0].get("message")
            if not isinstance(message, dict):
                raise ValueError("Missing assistant message in provider response.")
        except (ValueError, TypeError, KeyError) as exc:
            raise CoachProviderError(
                code="malformed_response",
                user_message="The AI provider returned an unreadable response. Try again.",
                retryable=True,
                http_status=502,
            ) from exc

        raw_content = message.get("content")
        if isinstance(raw_content, list):
            text = "".join(
                str(part.get("text", ""))
                for part in raw_content
                if isinstance(part, dict) and part.get("type") == "text"
            ).strip()
        elif isinstance(raw_content, str):
            text = raw_content.strip()
        else:
            text = ""

        parsed_calls: list[LLMToolCall] = []
        raw_tool_calls = message.get("tool_calls") or []
        if isinstance(raw_tool_calls, list):
            for idx, item in enumerate(raw_tool_calls):
                if not isinstance(item, dict):
                    continue
                fn = item.get("function") or {}
                fn_name = str(fn.get("name") or "").strip()
                call_id = str(item.get("id") or f"openai_call_{idx}")
                raw_args = fn.get("arguments")
                args_dict: dict[str, Any] = {}
                args_err: str | None = None
                if isinstance(raw_args, dict):
                    args_dict = raw_args
                elif isinstance(raw_args, str):
                    try:
                        decoded = json.loads(raw_args) if raw_args.strip() else {}
                        if isinstance(decoded, dict):
                            args_dict = decoded
                        else:
                            args_err = "Tool call arguments JSON must be an object."
                    except ValueError:
                        args_err = "Malformed JSON in tool call arguments."
                elif raw_args is not None:
                    args_err = "Unsupported tool call argument type."

                parsed_calls.append(
                    LLMToolCall(
                        call_id=call_id,
                        name=fn_name,
                        arguments=args_dict,
                        raw_arguments_error=args_err,
                    )
                )

        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        in_tok = usage.get("prompt_tokens")
        out_tok = usage.get("completion_tokens")

        return LLMTurnResponse(
            text=text,
            tool_calls=parsed_calls,
            input_tokens=int(in_tok) if isinstance(in_tok, int) else None,
            output_tokens=int(out_tok) if isinstance(out_tok, int) else None,
        )
