# ruff: noqa: E501
"""Unit tests for 2-adapter LLM providers, bounded loop & pre-delivery verification gate."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import chess
import httpx
import pytest

from app.coaching.orchestrator import run_coaching_loop
from app.coaching.providers.base import CoachProviderError, LLMMessage, LLMToolCall, LLMTurnResponse
from app.coaching.providers.gemini import GeminiProvider
from app.coaching.providers.openai_compatible import OpenAICompatibleProvider
from app.coaching.tools import TOOL_DEFINITIONS, ToolExecutionContext
from app.coaching.verifier import (
    VerificationCounter,
    verify_book_line_attachment,
    verify_move_citation,
    verify_qa_attachments,
    verify_variation_attachment,
)
from app.config import Settings
from app.engine.interactive_evaluator import InteractivePositionEvaluator
from app.schemas import GameDrilldownDescriptor


def test_settings_provider_resolution_and_secret_hygiene():
    s_empty = Settings(
        llm_provider="auto", gemini_api_key="", llm_base_url="", llm_api_key="", openai_api_key=""
    )
    assert s_empty.is_ai_configured() is False
    status_empty = s_empty.coach_status_info()
    assert status_empty["configured"] is False
    assert status_empty["provider_label"] == "disabled"

    s_gem = Settings(
        llm_provider="auto", gemini_api_key="super-secret-gemini-key", llm_model="gemini-2.5-pro"
    )
    assert s_gem.resolved_llm_provider() == "gemini"
    assert s_gem.resolved_llm_model() == "gemini-2.5-pro"
    assert "super-secret-gemini-key" not in str(s_gem.coach_status_info())

    # Remote OpenAI-compatible requires key; local loopback Ollama allows empty key
    s_remote_nokey = Settings(
        llm_provider="openai_compatible",
        llm_base_url="https://api.groq.com/openai/v1",
        llm_api_key="",
    )
    assert s_remote_nokey.is_ai_configured() is False

    s_local = Settings(
        llm_provider="openai_compatible",
        llm_base_url="http://localhost:11434/v1",
        llm_api_key="",
        llm_model="llama3.2",
    )
    assert s_local.resolved_llm_provider() == "openai_compatible"
    assert s_local.resolved_llm_model() == "llama3.2"


@pytest.mark.asyncio
async def test_openai_compatible_provider_tool_call_and_error_modes():
    def handler(req: httpx.Request) -> httpx.Response:
        body = req.content.decode()
        if "rate_limit" in body:
            return httpx.Response(429, json={"error": "rate limit"})
        if "auth_fail" in body:
            return httpx.Response(401, json={"error": "invalid key"})
        if "bad_json" in body:
            return httpx.Response(200, text="not-json")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "evaluate_position",
                                        "arguments": '{"fen": ""}',
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 110, "completion_tokens": 25},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        prov = OpenAICompatibleProvider(
            base_url="https://api.example-llm.test/v1",
            api_key="secret-token-xyz",
            model="test-model",
            http_client=client,
        )
        res = await prov.generate_turn(
            system_prompt="sys",
            messages=[LLMMessage(role="user", content="hello")],
            tools=TOOL_DEFINITIONS,
            timeout_sec=5.0,
            max_output_tokens=200,
        )
        assert len(res.tool_calls) == 1
        assert res.tool_calls[0].name == "evaluate_position"
        assert res.input_tokens == 110

        with pytest.raises(CoachProviderError) as exc_rl:
            await prov.generate_turn(
                system_prompt="sys",
                messages=[LLMMessage(role="user", content="rate_limit")],
                tools=[],
                timeout_sec=5.0,
                max_output_tokens=200,
            )
        assert exc_rl.value.code == "rate_limit"
        assert "secret-token-xyz" not in exc_rl.value.user_message

        with pytest.raises(CoachProviderError) as exc_auth:
            await prov.generate_turn(
                system_prompt="sys",
                messages=[LLMMessage(role="user", content="auth_fail")],
                tools=[],
                timeout_sec=5.0,
                max_output_tokens=200,
            )
        assert exc_auth.value.code == "auth_error"
        assert exc_auth.value.retryable is False

        with pytest.raises(CoachProviderError) as exc_mal:
            await prov.generate_turn(
                system_prompt="sys",
                messages=[LLMMessage(role="user", content="bad_json")],
                tools=[],
                timeout_sec=5.0,
                max_output_tokens=200,
            )
        assert exc_mal.value.code == "malformed_response"


@pytest.mark.asyncio
async def test_gemini_provider_tool_call_and_error_classification():
    class _FakeAioModels:
        def __init__(self, mode: str) -> None:
            self.mode = mode

        async def generate_content(self, *, model: str, contents: Any, config: Any) -> Any:
            if self.mode == "rate_limit":
                err = RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")
                raise err
            if self.mode == "auth":
                err = RuntimeError("401 API key not valid")
                raise err
            return SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="g_1",
                        name="lookup_opening_or_tablebase",
                        args={"opening_query": "london-system"},
                    )
                ],
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[]))],
                text="",
                usage_metadata=SimpleNamespace(prompt_token_count=90, candidates_token_count=18),
            )

    fake_ok = SimpleNamespace(aio=SimpleNamespace(models=_FakeAioModels("ok")))
    prov_ok = GeminiProvider(api_key="secret-gem-key", model="gemini-3.5-flash", client=fake_ok)
    res = await prov_ok.generate_turn(
        system_prompt="sys",
        messages=[LLMMessage(role="user", content="check london")],
        tools=TOOL_DEFINITIONS,
        timeout_sec=5.0,
        max_output_tokens=200,
    )
    assert res.tool_calls[0].name == "lookup_opening_or_tablebase"
    assert res.input_tokens == 90

    fake_rl = SimpleNamespace(aio=SimpleNamespace(models=_FakeAioModels("rate_limit")))
    prov_rl = GeminiProvider(api_key="secret-gem-key", model="gemini-3.5-flash", client=fake_rl)
    with pytest.raises(CoachProviderError) as exc_rl:
        await prov_rl.generate_turn(
            system_prompt="sys",
            messages=[LLMMessage(role="user", content="hi")],
            tools=[],
            timeout_sec=5.0,
            max_output_tokens=200,
        )
    assert exc_rl.value.code == "rate_limit"
    assert "secret-gem-key" not in exc_rl.value.user_message


@pytest.mark.asyncio
async def test_orchestrator_enforces_bounded_rounds_and_recovers_from_unknown_tool():
    class _LoopingProvider:
        provider_label = "openai_compatible"
        model_name = "mock-loop"

        def __init__(self) -> None:
            self.calls = 0

        async def generate_turn(self, **kwargs: Any) -> LLMTurnResponse:
            self.calls += 1
            if self.calls == 1:
                return LLMTurnResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(
                            call_id="c1", name="unknown_evil_tool", arguments={"drop": True}
                        ),
                        LLMToolCall(
                            call_id="c2",
                            name="lookup_opening_or_tablebase",
                            arguments={"opening_query": "slav-defense"},
                        ),
                    ],
                )
            return LLMTurnResponse(
                text='{"answer": "Grounded answer using Slav Defense book line."}',
                tool_calls=[],
                input_tokens=50,
                output_tokens=20,
            )

    settings = Settings(tablebase_enabled=False)
    ev = InteractivePositionEvaluator(settings=settings)
    try:
        ctx = ToolExecutionContext(
            session_factory=None,  # type: ignore[arg-type]
            user_id=1,
            linked_account_id=1,
            settings=settings,
            interactive_evaluator=ev,
        )
        run = await run_coaching_loop(
            provider=_LoopingProvider(),
            tool_ctx=ctx,
            system_prompt="sys",
            initial_messages=[LLMMessage(role="user", content="test")],
            timeout_sec=10.0,
            max_tool_rounds=4,
            max_tool_calls=6,
        )
        assert run.rounds_used == 2
        assert run.tool_calls[0].ok is False
        assert run.tool_calls[1].ok is True
        assert run.parsed_json == {"answer": "Grounded answer using Slav Defense book line."}
    finally:
        ev.close()


def test_pre_delivery_verifier_strips_illegal_lines_out_of_range_plies_and_bad_drilldowns():
    b = chess.Board()
    mv1 = b.parse_san("e4")
    u1 = mv1.uci()
    b.push(mv1)
    f1 = b.fen()
    mv2 = b.parse_san("e5")
    u2 = mv2.uci()
    b.push(mv2)
    f2 = b.fen()
    plies = [
        SimpleNamespace(ply_number=1, side_to_move="white", san="e4", uci=u1, fen=f1),
        SimpleNamespace(ply_number=2, side_to_move="black", san="e5", uci=u2, fen=f2),
    ]

    counter = VerificationCounter()
    # Legal variation from ply 2
    ok_var = verify_variation_attachment(
        raw_item={"anchor_ply": 2, "san_moves": ["Nf3", "Nc6"]},
        initial_fen=None,
        game_plies=plies,
        default_anchor_ply=2,
        default_variation_uci=[],
        counter=counter,
    )
    assert ok_var is not None
    assert ok_var.san_moves == ["Nf3", "Nc6"]

    # Illegal variation (teleporting queen) MUST be stripped
    bad_var = verify_variation_attachment(
        raw_item={"anchor_ply": 2, "san_moves": ["Qxe5"]},
        initial_fen=None,
        game_plies=plies,
        default_anchor_ply=2,
        default_variation_uci=[],
        counter=counter,
    )
    assert bad_var is None

    # Out-of-range ply citation MUST be stripped; valid ply 2 returns '1… e5'
    good_c = verify_move_citation(raw_ply=2, initial_fen=None, game_plies=plies, counter=counter)
    bad_c = verify_move_citation(raw_ply=99, initial_fen=None, game_plies=plies, counter=counter)
    assert good_c is not None and good_c.label == "1… e5"
    assert bad_c is None

    # Book line illegal check
    assert (
        verify_book_line_attachment(raw_item={"san_moves": ["e4", "e5"]}, counter=counter)
        is not None
    )
    assert verify_book_line_attachment(raw_item={"san_moves": ["Ke5"]}, counter=counter) is None

    assert counter.lines_verified == 2
    assert counter.lines_stripped == 2
    assert counter.citations_verified == 1
    assert counter.citations_stripped == 1

    # Drilldown whitelist check
    allowed = [
        GameDrilldownDescriptor(
            label="6 unconverted winning games",
            expected_count=6,
            conversion_bucket="winning_unconverted",
        )
    ]
    att, q_counter = verify_qa_attachments(
        raw_attachments={
            "drilldowns": [
                {"conversion_bucket": "winning_unconverted"},
                {"label": "Fabricated 999 games"},
            ]
        },
        initial_fen=None,
        game_plies=[],
        default_anchor_ply=0,
        default_variation_uci=[],
        allowed_drilldowns=allowed,
    )
    assert len(att.drilldowns) == 1
    assert q_counter.drilldowns_verified == 1
    assert q_counter.drilldowns_stripped == 1
