# Spec 012: Lichess Integration & Manual PGN / OTB Upload — Implementation Plan

**Goal:** Add public-username Lichess sync and manual PGN / OTB upload (as an extra feature for already-connected accounts) side-by-side with Chess.com, with clean source filtering, platform-separated rating trajectories, and multi-source AI Coach support.

**Design Spec:** `/home/mohamed-raslan/.gemini/antigravity/brain/a1e333bd-3d66-4fbb-9042-1c93de7d0e26/spec-012-lichess-and-pgn-upload-design.md` (with user refinement: PGN upload is strictly an extra feature for already-connected accounts, never an onboarding path).

## Tasks
1. **Lichess Adapter & NDJSON Parser:** `base.py` (`sanitize_lichess_web_url`), `lichess.py`, `lichess_parser.py`, `test_lichess_ingestion.py`.
2. **Manual PGN / OTB Parser & Upload/Delete APIs:** `pgn_importer.py`, `POST /api/games/import-pgn` (requires connected Chess.com or Lichess account), `DELETE /api/games/{game_id}` (only `platform == "pgn"`), `test_pgn_upload.py`.
3. **Multi-Account Support & Multi-Source AI Coach:** `accounts.py` (`POST /api/accounts/lichess`, 1 account per platform), `sync_service.py` (platform dispatch + Lichess `since_ms` incremental sync + member game caps), `coaching/service.py` & `coaching/tools.py` (game-owned `linked_account_id`), `test_multi_source_accounts_and_coach.py`.
4. **Source Filtering & Platform-Safe Rating Trajectory:** `games.py`, `overview_service.py`, `habits_service.py`, `overview.py`, `schemas.py` (`platform` filter + `rating_platform` separation), `test_multi_source_overview.py`.
5. **Frontend Lichess, Upload PGN Modal, Scrollable Account Menu & Source Filter:** `safeUrl.ts`, `types.ts`, `client.ts`, `OnboardingView.tsx` (Chess.com | Lichess only), `UploadPgnModal.tsx`, `TopStudioBar.tsx` (scrollable popover + multi-source), `GameRail.tsx`, `BoardStage.tsx`, `OverviewView.tsx`, `App.tsx`.
6. **Frontend Tests & Full End-to-End Verification:** `multiSource.test.tsx`, full backend `ruff` + `pytest`, frontend `tsc` + `vitest` + `vite build`.
