# Implementation Plan: Provider-Agnostic AI Coach & Model Evaluation Harness

**Branch**: `005-ai-coach-and-eval` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/005-ai-coach-and-eval/spec.md`

## Summary

Build Spec 005 inside the existing ChessCoach modular monolith (`FastAPI` + `SQLAlchemy`/PostgreSQL 16 + native Stockfish 17.1 + `Vite`/`React`/`TypeScript`/`Tailwind`/`chessground`) delivering:
1. A thin provider-agnostic 2-adapter AI coaching layer (`GeminiProvider` via official `google-genai` SDK + `OpenAICompatibleProvider` via `httpx`) with a 100% zero-key graceful baseline and resilient error/rate-limit handling.
2. Five deterministic read-only chess tools (`evaluate_position`, `analyze_candidate_line`, `get_game_context`, `query_player_patterns`, `lookup_opening_or_tablebase`) running inside a single bounded tool-calling loop (`<= 6` rounds / `<= 12` tool calls) with pre-delivery legality/index/drill-down verification, prompt-injection isolation, and persistent audit trails.
3. Reversible Alembic migration `0004_ai_coach_persistence.py` adding `user_id` + `linked_account_id` (`ON DELETE CASCADE`) persisted tables (`game_coaching_reviews`, `overview_coach_briefs`, `coaching_threads`, `coaching_messages`) with pre-persist concurrent-unlink safety checks.
4. Balanced Game-by-Game Coaching Review + persistent interactive Move/Variation Q&A inside the desktop & mobile-first (`375px`+) `Moves | Coach` study panel, plus slice-scoped Overview Coach Brief (Balanced Phase Priority + strictly disjoint 4-Mode Repertoire Recommendations + verified drill-downs + restrained interactive CC0 Opening Book Preview modal reusing isolated `<ChessBoard />`).
5. A repeatable 28-scenario ~1500 coaching evaluation harness (`python -m app.coaching.evals.runner`) enforcing all 4 automated hard pass/fail gates on **raw pre-strip output** and exporting reproducible JSON + Markdown reports.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5 / React 18 (frontend)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Pydantic v2, `python-chess`, native Stockfish 17.1 UCI binary, `httpx`, `google-genai` (official Google GenAI Python SDK).
- Frontend: Vite, React, TypeScript, Tailwind CSS, Radix UI primitives (`@radix-ui/react-dialog` / existing patterns), Lichess `chessground` (isolated strictly inside `ChessBoard.tsx` per `ADR-006`), `chess.js`, `@fontsource/figtree`.

**Storage**: PostgreSQL 16 (production/Docker) and SQLite (fast unit tests), migrated via Alembic (`0004_ai_coach_persistence.py`), plus bundled offline CC0 JSON opening catalog (`backend/app/coaching/data/cc0_openings.json`).

**Testing**: `pytest` + `pytest-asyncio` + `ruff` (backend), `vitest` + `tsc --noEmit` + `vite build` (frontend), live Postgres 16 Alembic upgrade/downgrade/cascade test, and Playwright E2E + visual inspection against isolated `chesscoach-spec005` stack (`5438`/`8014`/`4178`) in both zero-key and deterministic mock-provider modes.

**Target Platform**: Local-first Docker Compose (`12-factor`, cloud-portable per `ADR-008`), responsive web (`1280×800` desktop, `768×1024` tablet, `375×812` mobile).

**Project Type**: Full-stack modular monolith web application (`backend/` + `frontend/`).

**Performance Goals**:
- Offline CC0 opening catalog lookup `< 50 ms`
- `get_game_context` & `query_player_patterns` `< 500 ms`
- Local Stockfish `evaluate_position` / `analyze_candidate_line` `< 1.5 s` target (`<= 8s` watchdog)
- Optional online Syzygy tablebase lookup `<= 2.5 s` with automatic local Stockfish fallback
- Bounded AI turn timeouts: `<= 45 s` review/brief, `<= 30 s` Q&A
- UI click-to-jump / variation preview `< 150 ms`

**Constraints**: Zero LLM keys required for Specs 001–004; strictly post-game only; zero vibe-code UI tells; zero secret leakage; zero concurrent-unlink orphans; `0` modifications to root checkout or live `chesscoach-*` stack.

**Scale/Scope**: Single personal ~1500 Chess.com account (5,000+ games) in v1, strictly `user_id` + `linked_account_id` scoped for multi-user readiness.

## Constitution Check

*Pre-Phase 0 and Post-Phase 1 Gate Verification:*

- **I. Deterministic Engine Truth Before AI Interpretation**: PASS — All 5 coaching tools compute legality, Stockfish evaluations, monotonic endgame types, sharpness gaps, clock diagnostics, Overview aggregates, CC0 opening lines, and 7-piece tablebase/Stockfish truth deterministically. Pre-delivery verifier strips any unverified/illegal attachment; Eval Harness Gate 1 inspects raw pre-strip output.
- **II. Statistical Honesty & Evidence-Backed Coaching**: PASS — `query_player_patterns` exposes exact `n` and Spec 003 confidence levels, excludes `unclassified`, enforces strictly disjoint 4-mode buckets (`Revise & Counter` → `Double Down` → `Hidden Gems [3..9]` + `New Openings to Try`), preserves generation-time snapshot drill-downs, and tests Low-Sample Honesty Traps at `100%`.
- **III. Provider-Independent AI & Zero-Key Graceful Baseline**: PASS — Thin 2-adapter `CoachLLMProvider` (`GeminiProvider` + `OpenAICompatibleProvider`); 100% of Specs 001–004 function identically with zero keys configured while Coach views render calm setup prompts.
- **IV. Simplicity First & Modular Monolith Discipline**: PASS — Single constrained tool-calling loop inside `backend/app/coaching/` (zero multi-agent frameworks, zero LangChain/LiteLLM bloat, zero Bedrock/Ergo overhead in v1, zero new infra containers).
- **V. Design & Craft as a First-Class Engineering Requirement**: PASS — Matches approved `spec-005-coach-preview.html` and `docs/BRAND.md` Warm Study Room tokens (`#121110`, `#161513`, `#272420`, `#EFECE6`, `#C89B54`, `Figtree` + `tabular-nums`, zero vibe-code tells, isolated `<ChessBoard />`).
- **VI. Test-First Verification & Evidence Before Completion**: PASS — Comprehensive unit/integration tests for every deterministic module, adapter, verifier, unlink guard, and 28-scenario eval harness + Playwright E2E & visual verification across 7 screenshots.
- **VII. Platform Compliance & IP Hygiene**: PASS — Post-game only, compliant `User-Agent` and strict `<= 2.5s` timeout on optional Lichess Syzygy lookup, CC0 Lichess opening catalog, zero Chess.com trademarks or assets.

## Project Structure

### Documentation (this feature)

```text
specs/005-ai-coach-and-eval/
├── spec.md
├── checklists/requirements.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── coach-api.md
└── tasks.md
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/
│   └── 0004_ai_coach_persistence.py
├── app/
│   ├── config.py                     # Optional LLM_* / GEMINI_API_KEY / TABLEBASE_* settings
│   ├── models.py                     # GameCoachingReview, OverviewCoachBrief, CoachingThread, CoachingMessage
│   ├── schemas.py                    # Coach API request/response schemas + HealthResponse ai_provider/ai_model
│   ├── main.py                       # Wire coach router & optional coach_provider_factory DI for tests
│   ├── api/
│   │   ├── health.py                 # Safe non-secret ai_configured / ai_provider / ai_model
│   │   └── coach.py                  # /api/coach/* endpoints + concurrent-unlink pre-persist checks
│   └── coaching/
│       ├── __init__.py
│       ├── data/
│       │   └── cc0_openings.json     # Bundled offline CC0 ECO opening & counter-line catalog
│       ├── endgame.py                # 6-category endgame classifier + monotonic game endgame classification
│       ├── clock_diagnostics.py      # Game-avg think, long-think, sharpness gap, 5 think-quality tags
│       ├── repertoire_modes.py       # Disjoint 4-mode opening buckets + played/faced/mutual + style profile
│       ├── opening_book.py           # Offline CC0 opening lookup (< 50ms) + starter/counter SAN lines
│       ├── tablebase.py              # Optional <=7-piece Syzygy lookup (<=2.5s) + local Stockfish fallback
│       ├── tools.py                  # Read-only 5-tool registry + ownership-scoped execution + schemas
│       ├── verifier.py               # Pre-delivery SAN legality, ply index & drill-down verification gate
│       ├── prompts.py                # Rating-calibrated (~1500) prompts + untrusted-data framing
│       ├── orchestrator.py           # Single bounded tool-calling loop (<=6 rounds / <=12 calls) + parsing
│       ├── service.py                # Persistence, slice key, staleness, concurrent-unlink guards
│       ├── providers/
│       │   ├── __init__.py
│       │   ├── base.py               # CoachLLMProvider protocol, message/tool types, CoachProviderError
│       │   ├── gemini.py             # Official google-genai SDK adapter
│       │   └── openai_compatible.py  # httpx OpenAI /chat/completions + tool-calling adapter
│       └── evals/
│           ├── __init__.py
│           ├── scenarios.py          # 28 curated ~1500 scenarios (>=3 per 7 required categories)
│           ├── gates.py              # 4 raw pre-strip automated hard pass/fail gates + rubric scorer
│           └── runner.py             # Offline/live CLI runner + JSON/Markdown report exporter
└── tests/
    ├── test_coaching_domain.py       # Endgame, clock diagnostics, repertoire modes, opening book, tablebase
    ├── test_coaching_providers.py    # Gemini + OpenAI-compatible adapters, error modes, bounded loop, verifier
    ├── test_coaching_api.py          # /api/coach/* endpoints, zero-key, persistence, unlink cascade, concurrency
    └── test_coaching_evals.py        # 28-scenario offline harness + hard-gate fault injection + JSON/MD export

frontend/
└── src/
    ├── api/
    │   ├── types.ts                  # Spec 005 Coach TypeScript contracts
    │   └── client.ts                 # /api/coach/* typed API client functions
    ├── components/
    │   ├── BoardStage.tsx            # Quiet Moves | Coach tablist, mobile scroll-into-view, replay hooks
    │   ├── coach/
    │   │   ├── CoachSetupPrompt.tsx  # Calm Warm Study Room zero-key setup state
    │   │   ├── GameCoachPanel.tsx    # Review + Ask coach sub-tabs, thread history, variation replay
    │   │   ├── OverviewCoachBrief.tsx # Slice-scoped Brief, 4-mode Repertoire, follow-up Q&A
    │   │   └── OpeningBookPreviewModal.tsx # Restrained interactive CC0 book preview reusing <ChessBoard />
    │   └── overview/
    │       └── OverviewView.tsx      # Integrate OverviewCoachBrief + OpeningBookPreviewModal
    ├── workbench/
    │   └── variationTree.ts          # Helper to reconstruct persisted variation anchor path on reload
    └── tests/
        └── coach.test.tsx            # Unit/component tests for zero-key, variation replay, keyboard/tablist isolation
```

**Structure Decision**: Extends the existing modular monolith (`backend/app/coaching/` + `backend/app/api/coach.py` + `frontend/src/components/coach/`) with zero extra services, preserving `chessground` isolation (`ADR-006`) and `user_id` + `linked_account_id` multi-user boundaries (`ADR-001`, `NFR-003`).

## Complexity Tracking

No Constitution violations — zero complexity exceptions required.
