# Implementation Plan: Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Branch**: `008-mistake-drills-quiz-loop` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

---

## Summary

Deliver a cohesive, calm, board-first active training system inside ChessCoach's existing modular monolith (`FastAPI` + `PostgreSQL 16` + `python-chess` + local `Stockfish 17.1` + `Vite/React/TypeScript` + isolated `<ChessBoard />` wrapper):

1. **Pillar 1 — Spoiler-Free "Quiz Me" Mode in `Games`**: Extract chronological high-impact mistakes per analyzed game (`GET /api/games/{game_id}/quiz`), hide all engine spoilers and future moves in `BoardStage.tsx`, and grade attempts via a shared deterministic fair-tolerance grader (`POST /api/games/{game_id}/quiz/grade`) backed by stored MultiPV fast-path + local `InteractivePositionEvaluator` + `step_visualizer` arrows & plain-English captions.
2. **Pillar 2 — Personal Spaced-Repetition Drills (`Train` Tab)**: Add the 4th top-level tab (`Overview | Games | Study | Train`, `?tab=train`) plus 1-click theme launchers from `Overview → Habits` and `Study` guides. Harvest up to 3 high-impact mistakes per analyzed game strictly from persisted `game_plies` / `game_error_patterns` / `game_analysis_summaries` (zero Stockfish re-runs, bounded incremental batching + automatic post-analysis hook), support single-move + forced 2-move tactical sequences, two-step Hint ladder, transparent SM-2 intervals (`1d → 3d → 7d → 14d → 30d`), and `"Open in Games"` exact-ply deep links (`?tab=games&game=<id>&ply=<N>`).
3. **Pillar 3 — Thread-Safe "Play It Out vs. Engine" Sparring**: Stateless bounded sparring (`POST /api/training/sparring/step`, 8–10 moves) using MultiPV candidate selection calibrated to `active_band` (`beginner/improver/club/advanced`) or `full` strength without ever mutating UCI engine options on `InteractivePositionEvaluator`.
4. **Pillar 4 — Verified Improvement Loop & Coach Awareness**: Pair per-theme drill mastery with strictly sample-guarded Before vs. After real Chess.com game outcomes (`GET /api/training/impact`, strict `n_after >= 10` & `n_before >= 10` guard, honest `"Collecting live games (X/10)"` state) and expose a compact `training` summary inside `query_player_patterns`.

---

## Technical Context

- **Language / Runtime**: Python 3.12 (FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, `python-chess`, native Stockfish 17.1) + TypeScript / React 18 / Vite / Tailwind CSS / Radix UI / Lichess `chessground` + `chess.js`.
- **Storage**: PostgreSQL 16 (production/Docker) + SQLite in-memory (fast unit tests); Alembic revision `0008_mistake_drills_loop` (`24` chars `<= 32` chars).
- **New Dependencies**: **ZERO** (zero new pip packages, zero new npm packages, zero new containers).
- **Zero-Key Baseline**: 100% of `Quiz me`, `Train` drills, `Play it out vs. engine` sparring, and `Verified Improvement` run locally with zero LLM keys configured.

---

## Constitution Check

| Principle | Compliance | Implementation Design |
|---|---|---|
| **I. Deterministic Engine Truth** | PASS | Quiz extraction, fair-tolerance grading (MultiPV + local Stockfish), SM-2 scheduling, sparring MultiPV reply selection, visual arrows (`step_visualizer`), and before/after impact metrics are 100% deterministic. |
| **II. Statistical Honesty** | PASS | Strict `n_before >= 10` and `n_after >= 10` gate in `GET /api/training/impact`; suppresses delta and displays `Collecting live games (X/10)` below threshold; distinguishes `Early improvement` (`10–14`) vs. `Verified improvement` (`15+`). |
| **III. Provider-Independent & Zero-Key** | PASS | Full `Train`, `Quiz me`, `Sparring`, and `Impact` require zero LLM keys; `"Ask coach about this position"` reuses existing `POST /api/coach/games/{game_id}/ask` with graceful zero-key prompt. |
| **IV. Simplicity & Modular Monolith** | PASS | Zero new dependencies or services; compact `backend/app/training/` domain package (5 focused modules) + `backend/app/api/training.py`; reuses `<ChessBoard />`, `PromotionPicker`, `InteractivePositionEvaluator`, `step_visualizer`, `FloatingCoachDrawer`. |
| **V. Design & Craft** | PASS | Warm Study Room palette (`#121110`, `#161513`, `#EFECE6`, `#C89B54`, `#68A27E`, `#CA6C6C`), Figtree + `tabular-nums`, zero gradients/sparkles/monospace/ALL-CAPS/`border-l-2`, zero streaks/XP/gamification, 4 tabs cleanly fitting `375px` mobile. |
| **VI. Test-First Verification** | PASS | Dedicated unit + integration + Postgres 16 migration/cascade + real Stockfish 17.1 + Vitest + Playwright desktop/mobile (`375px`) verification. |
| **VII. Platform Compliance & IP Hygiene** | PASS | Zero Chess.com trademarks (`"Game Review"`, `"Brilliant"`), zero copied glyphs/themes, strictly post-game training (zero live-game assistance). |

---

## Project Structure

### Backend (`backend/app/`)

```text
backend/
├── alembic/versions/
│   └── 0008_mistake_drills_loop.py          # Revision 0008 (24 chars), down_revision 0007_study_guides_tactics
├── app/
│   ├── models.py                            # Add TrainingDrill, TrainingAttempt, GameAnalysisSummary.drills_harvested_version + CASCADE relationships
│   ├── schemas.py                           # Add Spec 008 Pydantic request/response schemas
│   ├── main.py                              # Mount training_router
│   ├── analysis/
│   │   └── pipeline.py                      # Hook harvest_drills_for_game() at end of commit_game_analysis()
│   ├── coaching/
│   │   └── tools.py                         # Add compact "training" summary block to tool_query_player_patterns()
│   ├── training/                            # NEW modular domain package (zero circular imports)
│   │   ├── __init__.py
│   │   ├── themes.py                        # Canonical theme catalog, labels, cues, study slugs, multi-theme resolver
│   │   ├── harvester.py                     # Zero-Stockfish drill & quiz extractor + 2-move forced detector + deduplication + bounded batch harvest
│   │   ├── grader.py                        # Fair-tolerance grader (stored MultiPV fast-path + InteractivePositionEvaluator + mate guards + step_visualizer arrows/captions)
│   │   ├── scheduler.py                     # Pure deterministic SM-2 spaced-repetition state transitions & queue ranker
│   │   ├── sparring.py                      # Stateless thread-safe MultiPV band-calibrated sparring step engine
│   │   └── impact.py                        # Verified Improvement Loop before/after live-game impact service + Coach summary helper
│   └── api/
│       └── training.py                      # NEW FastAPI router: /api/games/{id}/quiz*, /api/training/*
└── tests/
    ├── test_training_harvester_scheduler.py # Pure harvesting, dedup, 2-move detection, SM-2 & queue priority tests
    ├── test_training_grader_sparring.py     # Fair-tolerance grading, mate guards, stored-PV fast-path, thread-safe sparring + real Stockfish 17.1 integration
    ├── test_training_impact_api.py          # Verified Improvement Loop sample guards, API contracts, zero-spoiler invariants, Coach tool enrichment
    └── test_migration_0008_postgres.py      # Reversible 0007->0008->0007->0008 & ON DELETE CASCADE unlink verification
```

### Frontend (`frontend/src/`)

```text
frontend/src/
├── api/
│   ├── types.ts                             # Add WorkspaceTab "train" + Spec 008 DTO types
│   └── client.ts                            # Add getGameQuiz, gradeGameQuiz, getTrainingQueue, submitDrillAttempt, dismissDrill, stepSparring, getTrainingImpact
├── utils/
│   └── navigation.ts                        # Extend AppNavState with tab="train", trainCategory, trainTheme, gamePly (?ply=N)
├── components/
│   ├── TopStudioBar.tsx                     # Add 4th tab "Train" + mobile 375px fit tightening
│   ├── BoardStage.tsx                       # Add "Quiz me" toggle, omit EvalBar on unsolved quiz, clear onLiveCoachContextChange(null) while unsolved, ?ply=N exact-ply landing, optional Quiz sparring
│   ├── coach/
│   │   └── FloatingCoachDrawer.tsx          # Extend to accept lightweight drill-anchored game context (game_id, anchor_ply, anchor_label, variation_moves_uci) + programmatic gameOpenRequest when activeTab === "train"
│   ├── overview/
│   │   └── HabitsView.tsx                   # Add quiet "Practice" / "Drill" launcher button on Tactical, Strategic, and Endgame Playbook rows
│   ├── study/
│   │   ├── InteractiveStudyBoard.tsx        # Add "Practice from your games" launcher button when linked theme exists
│   │   └── StudyView.tsx                    # Thread onPracticeTheme callback cleanly
│   └── train/                               # NEW Train tab feature folder
│       ├── TrainView.tsx                    # Main Train workspace: header summary, category/theme filters, active drill board, Impact table below
│       ├── DrillBoardStage.tsx              # Reusable board stage for active drills + 2-move animation + Hint ladder + visual arrows + PromotionPicker
│       ├── SparringOverlay.tsx              # Bounded "Play it out vs. engine" panel (Match my level | Full strength, move log, slip notes, outcome)
│       ├── VerifiedImpactSection.tsx        # Before vs. After live-game Verified Improvement table with strict Collecting (X/10) state
│       └── GameQuizPanel.tsx                # Spoiler-free right-hand panel for Games -> Quiz me mode
└── App.tsx                                  # Wire 4th tab Train, URL deep links, Habits/Study -> Train launchers, Train -> Games (?ply=N) & Ask Coach handoff
```

---

## Phased Rollout Strategy

1. **Phase 1 — Foundation & Schema (`0008_mistake_drills_loop`)**: ORM models (`TrainingDrill`, `TrainingAttempt`, `GameAnalysisSummary.drills_harvested_version`), Pydantic schemas, and reversible Alembic migration `0008`.
2. **Phase 2 — Core Deterministic Domain (`backend/app/training/`)**: Build and unit-test `themes.py`, `harvester.py`, `scheduler.py`, `grader.py`, `sparring.py`, and `impact.py` (TDD-first). Hook `harvest_drills_for_game()` into `pipeline.py` and `training` summary into `coaching/tools.py`.
3. **Phase 3 — REST API & Integration Tests (`backend/app/api/training.py`)**: Expose all 7 endpoints, verify zero-spoiler invariants (both 1st miss AND unaccepted playable), MultiPV fast-path, `step_index = 1` contract, concurrent `SAVEPOINT` harvest idempotency, live Stockfish grading & sparring, 5,000-game performance, and live PostgreSQL 16 migration + cascade unlink.
4. **Phase 4 — Frontend Navigation, "Quiz Me", `FloatingCoachDrawer` & `Train` Workspace**: Extend `types.ts`, `client.ts`, `navigation.ts`, `TopStudioBar.tsx`, and `FloatingCoachDrawer.tsx` (drill-anchored game context + `gameOpenRequest`); implement `GameQuizPanel` inside `BoardStage.tsx` (omitting `<EvalBar />` and clearing `onLiveCoachContextChange(null)` while unsolved); build `TrainView`, `DrillBoardStage`, `SparringOverlay`, and `VerifiedImpactSection`; wire 1-click launchers from `HabitsView`, `StudyView`/`InteractiveStudyBoard`, and `"Open in Games"` / `"Ask coach"`.
5. **Phase 5 — Automated Tests, Polish & Visual QA**: Frontend Vitest suite, `ruff`/`mypy`/`tsc`/`eslint`, code-simplifier pass, and Playwright desktop (`1440px`) + mobile (`375px`) verification.
