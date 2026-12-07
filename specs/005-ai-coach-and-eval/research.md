# Phase 0 Research & Architectural Decisions: Spec 005

**Feature**: Provider-Agnostic AI Coach & Model Evaluation Harness  
**Date**: 2026-12-07

## 1. Thin 2-Adapter LLM Layer (`ADR-007`, Constitution III & IV)
- **Decision**: Implement a single `CoachLLMProvider` abstract protocol in `backend/app/coaching/providers/base.py` with exactly two concrete adapters:
  1. `GeminiProvider` (`backend/app/coaching/providers/gemini.py`) using the official `google-genai` Python SDK (`google.genai.Client(api_key=...)` + `client.aio.models.generate_content` with `types.AutomaticFunctionCallingConfig(disable=True)`, explicit `types.FunctionDeclaration(..., parameters_json_schema=...)`, `types.Part.from_function_response(...)`, and `types.GenerateContentConfig(system_instruction=..., tools=..., temperature=..., max_output_tokens=...)`). Default model `gemini-2.5-flash`, configurable via `LLM_MODEL`.
  2. `OpenAICompatibleProvider` (`backend/app/coaching/providers/openai_compatible.py`) using `httpx.AsyncClient` against `{LLM_BASE_URL}/chat/completions` with standard OpenAI `tools` (`type="function"`) and `tool_calls` / `role="tool"` message schema. Seamlessly covers Groq, OpenRouter, Hugging Face Inference Router, OpenAI, and local Ollama (allowing empty API key strictly on localhost/127.0.0.1/::1/host.docker.internal loopback servers).
- **Provider Resolution (`Settings`)**:
  - `LLM_PROVIDER`: `"auto"` (default), `"disabled"`, `"gemini"`, or `"openai_compatible"`.
  - When `"auto"`: selects `"gemini"` if `GEMINI_API_KEY` is non-empty; else `"openai_compatible"` if `LLM_BASE_URL` is set and (`LLM_API_KEY` or `OPENAI_API_KEY` is non-empty OR `LLM_BASE_URL` targets a local server); else `"disabled"`.
  - Default model: `gemini-2.5-flash` for Gemini; `gpt-4o-mini` (or explicit `LLM_MODEL` required/configured) for OpenAI-compatible.
- **Error Taxonomy**: Map provider exceptions into a clean typed `CoachProviderError(code, user_message, retryable)` with `code` in `{"not_configured", "rate_limit", "auth_error", "timeout", "network_error", "malformed_response", "provider_error"}` — never leaking API keys, raw headers, or stack traces.
- **Alternatives Considered**: LangChain / LiteLLM / CrewAI / Bedrock SDK. Rejected per Constitution Principle IV (unnecessary heavyweight abstraction and extra dependencies; two thin native adapters give 100% control over tool-calling rounds, raw pre-strip output capture, timeouts, and error classification).

## 2. Single Constrained Tool-Calling Loop & Structured Output Contract
- **Decision**: Implement `CoachOrchestrator` (`backend/app/coaching/orchestrator.py`) running a single bounded loop:
  - Hard bounds: `MAX_TOOL_ROUNDS = 6`, `MAX_TOOL_CALLS = 12`, per-turn timeout `45s` (review/brief) / `30s` (Q&A), bounded output tokens.
  - Read-only tool registry of the exact 5 deterministic tools (`evaluate_position`, `analyze_candidate_line`, `get_game_context`, `query_player_patterns`, `lookup_opening_or_tablebase`), scoped strictly to `(user_id, linked_account_id)` from the request context (never trusting an arbitrary account/user ID from prompt text).
  - Final model answer outputs a concise structured JSON object (parsed robustly even if wrapped in fenced code blocks, with graceful fallback to prose + verified attachments if a model omits JSON wrapping) so reviews, briefs, clickable move links (`ply` + deterministic human label), clickable `SAN` variation previews, and Overview drill-downs are strictly machine-verifiable.
  - Pre-delivery verification gate (`backend/app/coaching/verifier.py`) captures **raw candidate output** (for Evaluation Harness Gate 1) BEFORE deterministically stripping any illegal `SAN` line, out-of-range ply index, or unmatched Overview drill-down descriptor, logging exact `lines_verified`, `lines_stripped`, `citations_verified`, `citations_stripped`, `drilldowns_verified`, `drilldowns_stripped` into `ToolCallAuditRecord`.
- **Prompt Injection Defense**: Wrap untrusted PGN headers, opponent usernames, and user questions in explicit untrusted-data framing in prompts; enforce ownership scoping strictly at the Python tool execution layer (`Game.user_id == ctx.user_id` AND `Game.linked_account_id == ctx.linked_account_id`).

## 3. Bundled Offline CC0 Opening Catalog (`opening_book.py`)
- **Decision**: Bundle a curated, verified offline CC0 opening catalog JSON (`backend/app/coaching/data/cc0_openings.json`) derived from Lichess's CC0 `chess-openings` ECO taxonomy covering all canonical opening families in `backend/app/analytics/openings.py` (55+ canonical families + key sub-variations/counter-lines such as Sicilian Alapin, Caro-Kann Fantasy/Advance, London System, Queen's Gambit Declined/Slav, Italian Giuoco Piano, Scotch, Vienna, French Advance/Exchange, King's Indian, Nimzo-Indian, Scandinavian, Petrov, English, Réti, etc.).
- Every entry stores: `eco`, `name`, `family_key` (aligned 1:1 with `app.analytics.openings.resolve_opening_family`), `initiator` (`"white"`, `"black"`, or `"mutual"`), `style_tags` (`"solid"`, `"tactical"`, `"positional"`, `"low_theory"`, `"endgame_friendly"`, `"aggressive"`), `pgn_moves` (verified legal `SAN` sequence from start), `uci_moves`, `epd` / normalized board FEN (first 4 FEN fields for transposition-aware lookup!), and curated counter-lines/repertoire responses.
- Loaded once in-memory (singleton index by normalized 4-field FEN and by `family_key` / `eco`), guaranteeing `< 5ms` offline lookups (well under the `< 50ms` NFR).

## 4. Optional 7-Piece Syzygy Tablebase with Local Stockfish Fallback (`tablebase.py`)
- **Decision**: For any legal position with `<= 7` pieces (`len(board.piece_map()) <= 7`):
  - If `TABLEBASE_ENABLED=true` (default `true` in runtime, overridable to `false` in offline tests), query `https://tablebase.lichess.ovh/standard?fen=...` via `httpx.AsyncClient` with compliant custom `User-Agent` (`settings.chesscom_user_agent` or `ChessCoach/0.1`), strict `timeout=2.5s` (`min(settings.tablebase_timeout_sec, 2.5)`), and zero retries on `429`/timeout.
  - On disabled, network error, `429`, non-200, or timeout, fall back immediately and deterministically to `InteractivePositionEvaluator` (local Stockfish 17.1) and return `source="local_engine_fallback"` with exact White-POV eval, win probability, and top legal `SAN` moves.
  - Positions with `> 7` pieces immediately return `applicable=False` with zero external HTTP calls.

## 5. Linked-Account Cascade Safety & Concurrent Unlink Guard (`NFR-003`)
- **Decision**: All 4 new tables (`game_coaching_reviews`, `overview_coach_briefs`, `coaching_threads`, `coaching_messages`) include `user_id` (`FK -> users.id ON DELETE CASCADE`) and `linked_account_id` (`FK -> linked_accounts.id ON DELETE CASCADE`), with `game_coaching_reviews` and game-scoped `coaching_threads` also referencing `games.id ON DELETE CASCADE`.
- Because `DELETE /api/accounts/{id}` deletes `LinkedAccount` (not `User`), Postgres/SQLite FK cascades automatically purge 100% of coaching records for that account.
- Before committing any finished LLM generation to DB, a short synchronous transaction re-checks `LinkedAccount` (and `Game` if game-scoped) existence; if deleted while the LLM call was in flight, the write aborts cleanly and returns `409 Conflict` / `404 Not Found` with zero orphaned rows.

## 6. Frontend Integration & Visual Fidelity (`docs/BRAND.md`, Visual Preview)
- **Decision**:
  - **Games (`BoardStage.tsx`)**: Add a quiet `Moves | Coach` tab bar at the top of the right study panel (with `role="tablist"`, `ArrowLeft`/`ArrowRight` isolated from board stepping per `FR-017`), keeping `Review | Ask coach` sub-tabs on the right when `Coach` is active. Widen desktop study panel slightly to `lg:w-[360px] xl:w-[376px]` while preserving the `~480–512px` Hero board above the fold at `1280×800`. On mobile (`< 900px`), tapping any clickable move link or variation preview in `Coach` smoothly scrolls the Hero board container into view (`scrollIntoView({ behavior: ... })`).
  - **Variation Replay After Reload (`FR-011`)**: Persist each Q&A message's `anchor_ply`, `anchor_label`, and `variation_moves_uci` (ordered UCI moves branched from `anchor_ply`). Clicking a verified `SAN` variation preview on a historical variation-anchored turn reconstructs `variation_moves_uci` onto the variation tree starting at `anchor_ply` and then inserts the previewed continuation from that exact leaf!
  - **Overview (`OverviewView.tsx`)**: Place `OverviewCoachBrief` calmly inside Overview (right beneath `KeySignalsSection` / top summary, matching the editorial cadence). Clicking a verified CC0 book starter/counter line opens `OpeningBookPreviewModal` (Radix Dialog or accessible focus-trapped modal reusing `<ChessBoard />` behind `ADR-006`, oriented to recommended side with `Flip` + step controls + `Escape` close).
