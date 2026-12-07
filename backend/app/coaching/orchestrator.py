"""Single constrained tool-calling loop orchestrator (FR-003, Constitution IV)."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from app.coaching.providers.base import (
    CoachLLMProvider,
    CoachProviderError,
    LLMMessage,
    LLMTurnResponse,
)
from app.coaching.tools import TOOL_DEFINITIONS, ToolExecutionContext, execute_coach_tool
from app.schemas import ToolCallAuditItem, ToolCallAuditRead, VerificationAuditSummary

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)


@dataclass
class OrchestratorRunResult:
    """Raw + parsed output from a bounded single-loop coaching turn."""

    raw_text: str
    parsed_json: dict[str, Any] | None
    rounds_used: int
    tool_calls: list[ToolCallAuditItem] = field(default_factory=list)
    tool_outputs: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider_label: str = ""
    model_name: str = ""

    def build_audit(self, verification: VerificationAuditSummary) -> ToolCallAuditRead:
        return ToolCallAuditRead(
            provider_label=self.provider_label,
            model_name=self.model_name,
            rounds_used=self.rounds_used,
            tool_calls=self.tool_calls,
            verification=verification,
            latency_ms=self.latency_ms,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
        )


def parse_structured_json(raw_text: str) -> dict[str, Any] | None:
    """Robustly extract a JSON object from raw model text (supports fenced blocks)."""
    text = (raw_text or "").strip()
    if not text:
        return None

    # Direct parse
    try:
        decoded = json.loads(text)
        if isinstance(decoded, dict):
            return decoded
    except ValueError:
        pass

    # Markdown fenced block
    match = _JSON_FENCE_RE.search(text)
    if match:
        try:
            decoded = json.loads(match.group(1))
            if isinstance(decoded, dict):
                return decoded
        except ValueError:
            pass

    # Balanced brace fallback
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        try:
            decoded = json.loads(text[first_brace : last_brace + 1])
            if isinstance(decoded, dict):
                return decoded
        except ValueError:
            pass
    return None


def _sanitize_args_for_audit(args: dict[str, Any]) -> dict[str, object]:
    """Produce a compact, secret-free summary of tool arguments for persistent audit logs."""
    safe: dict[str, object] = {}
    for k, v in list(args.items())[:8]:
        if isinstance(v, str):
            safe[k] = v[:120]
        elif isinstance(v, list):
            safe[k] = [str(item)[:24] for item in v[:16]]
        elif isinstance(v, int | float | bool) or v is None:
            safe[k] = v
        else:
            safe[k] = str(v)[:120]
    return safe


async def run_coaching_loop(
    *,
    provider: CoachLLMProvider,
    tool_ctx: ToolExecutionContext,
    system_prompt: str,
    initial_messages: list[LLMMessage],
    timeout_sec: float,
    max_tool_rounds: int = 6,
    max_tool_calls: int = 12,
    max_output_tokens: int = 2048,
) -> OrchestratorRunResult:
    """Execute one bounded tool-calling loop with read-only chess tools (<=6 rounds, <=12 calls)."""
    bounded_rounds = max(1, min(6, max_tool_rounds))
    bounded_calls = max(1, min(12, max_tool_calls))

    start_mono = time.monotonic()
    deadline = start_mono + timeout_sec

    messages: list[LLMMessage] = list(initial_messages)
    audit_calls: list[ToolCallAuditItem] = []
    tool_outputs: list[dict[str, Any]] = []
    total_tool_calls = 0
    total_in_tokens = 0
    total_out_tokens = 0
    saw_in_tokens = False
    saw_out_tokens = False
    rounds_used = 0
    last_response: LLMTurnResponse | None = None

    for round_idx in range(1, bounded_rounds + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0.25:
            raise CoachProviderError(
                code="timeout",
                user_message="The AI coach reached its time limit before finishing. Try again.",
                retryable=True,
                http_status=504,
            )

        rounds_used = round_idx
        # On the final round (or once tool budget exhausted), disallow further tool calls
        allow_tools = round_idx < bounded_rounds and total_tool_calls < bounded_calls
        turn = await provider.generate_turn(
            system_prompt=system_prompt,
            messages=messages,
            tools=TOOL_DEFINITIONS if allow_tools else [],
            timeout_sec=min(timeout_sec, max(1.0, remaining)),
            max_output_tokens=max_output_tokens,
        )
        last_response = turn
        if turn.input_tokens is not None:
            total_in_tokens += turn.input_tokens
            saw_in_tokens = True
        if turn.output_tokens is not None:
            total_out_tokens += turn.output_tokens
            saw_out_tokens = True

        if not turn.tool_calls or not allow_tools:
            break

        messages.append(
            LLMMessage(
                role="assistant",
                content=turn.text or None,
                tool_calls=tuple(turn.tool_calls),
                raw_provider_content=turn.raw_provider_content,
            )
        )

        for tc in turn.tool_calls:
            if total_tool_calls >= bounded_calls:
                messages.append(
                    LLMMessage(
                        role="tool",
                        tool_call_id=tc.call_id,
                        tool_name=tc.name or "unknown",
                        tool_result={
                            "ok": False,
                            "error": (
                                "Tool call budget reached for this turn. "
                                "Produce your final grounded JSON answer now."
                            ),
                        },
                    )
                )
                continue

            total_tool_calls += 1
            t0 = time.monotonic()
            if tc.raw_arguments_error:
                out: dict[str, Any] = {
                    "ok": False,
                    "error": tc.raw_arguments_error,
                }
            else:
                out = await execute_coach_tool(
                    tool_ctx,
                    tool_name=tc.name,
                    arguments=tc.arguments,
                )
            dur_ms = int((time.monotonic() - t0) * 1000)

            ok_flag = bool(out.get("ok", True))
            audit_calls.append(
                ToolCallAuditItem(
                    name=tc.name or "unknown",
                    args_summary=_sanitize_args_for_audit(tc.arguments),
                    ok=ok_flag,
                    duration_ms=dur_ms,
                    error=str(out.get("error"))[:240] if not ok_flag and out.get("error") else None,
                )
            )
            tool_outputs.append({"tool": tc.name, "args": tc.arguments, "result": out})
            messages.append(
                LLMMessage(
                    role="tool",
                    tool_call_id=tc.call_id,
                    tool_name=tc.name or "unknown",
                    tool_result=out,
                )
            )

    raw_text = last_response.text if last_response is not None else ""
    elapsed_ms = int((time.monotonic() - start_mono) * 1000)

    return OrchestratorRunResult(
        raw_text=raw_text,
        parsed_json=parse_structured_json(raw_text),
        rounds_used=rounds_used,
        tool_calls=audit_calls,
        tool_outputs=tool_outputs,
        latency_ms=elapsed_ms,
        input_tokens=total_in_tokens if saw_in_tokens else None,
        output_tokens=total_out_tokens if saw_out_tokens else None,
        provider_label=provider.provider_label,
        model_name=provider.model_name,
    )
