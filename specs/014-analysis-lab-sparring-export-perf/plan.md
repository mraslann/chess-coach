# Spec 014 — Analysis Lab, Practice vs. Stockfish, Annotated PGN Export & Performance / Mobile Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a standalone Analysis Lab (`Train → Analysis Lab`), free-play "Practice vs. Stockfish" from any game or Lab position, annotated PGN export, frontend bundle code-splitting, a `?` keyboard shortcut cheat sheet, and mobile touch/safe-area polish.

**Architecture:** Reuses existing server-side Stockfish 17.1 evaluation (`InteractivePositionEvaluator`), extends stateless calibrated sparring (`run_sparring_step`) with a `"free_play"` mode, reuses `CoachingThread` (`scope="study"`, `guide_type="analysis_lab"`) for Lab AI Coach with zero Alembic migrations, adds a `python-chess` annotated PGN serializer, and splits the frontend Vite bundle with `React.lazy` + `manualChunks`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, `python-chess`, Stockfish 17.1, React 18, TypeScript, Vite 6, Tailwind CSS, `chess.js`, `chessground`, `@radix-ui/react-dialog`, Vitest.

**Spec:** `/home/mohamed-raslan/.gemini/antigravity/brain/a1e333bd-3d66-4fbb-9042-1c93de7d0e26/spec-014-analysis-lab-sparring-export-perf-design.md`

## Global Constraints

- **Zero DB migrations:** No Alembic schema changes; all features use existing tables and stateless endpoints.
- **Strict Warm Study Room aesthetic:** `#121110` / `#161513` / `#EFECE6` / `#C89B54`, hairline dividers, tabular numbers, no nested metric cards, no decorative icon badges next to headings.
- **No regressions to drill/quiz sparring:** Default sparring `mode="drill"` preserves exact 8-move bounded behavior and `TrainingAttempt` persistence.
- **Security:** User ownership enforced on `GET /api/games/{game_id}/export-pgn`; `Content-Disposition` filename sanitized to `[A-Za-z0-9._-]` (no CRLF/header injection); `public/sw.js` still never caches `/api/*`.
- **Bundle target:** Initial Vite entry JS chunk drops from `~800 kB` to `<= 280 kB` (minified) with split vendor/route chunks.

## Review Focus

1. **Malformed or non-standard FEN/PGN paste in Analysis Lab** (e.g., partial move text `1. e4 e5 2. Nf3`, `[FEN "..."]` setup game, comments/NAGs, or invalid move string) — valid FEN/PGN loads cleanly; invalid input shows an inline error without crashing or losing the current board.
2. **Annotated PGN export on unanalyzed, custom-FEN, or special-character player-name games** — unanalyzed games export clean PGN without broken `[%eval]`; non-standard starting positions include `[SetUp "1"]` + `[FEN "..."]`; player names with quotes/newlines produce a safe ASCII `.pgn` filename.
3. **Free-play sparring past 8 moves & take-back edge cases** — playing >8 moves never triggers 4-move early conversion cutoff or `moves_uci` validation failure; taking back when the engine moved first or at move 0 restores the exact player turn safely.
4. **Keyboard shortcut `?` interference inside inputs/modals** — pressing `?` while typing in the Lab FEN/PGN box, Coach chat input, or any open dialog does NOT open `ShortcutsModal`.
5. **Lazy-loaded chunks & offline/error boundaries** — switching tabs or opening modals renders cleanly inside `<Suspense>` without layout jump, and `Train` subtab URL state (`?tab=train&trainMode=lab`) survives reloads and back/forward navigation.

---

### Task 1: Backend Annotated PGN Exporter & Export Endpoint

**Files:**
- Create: `backend/app/analytics/pgn_exporter.py`
- Modify: `backend/app/api/games.py`
- Test: `backend/tests/test_pgn_export.py`

**Interfaces:**
- Consumes: `Game`, `GamePly` models in `backend/app/models.py`
- Produces:
  - `export_annotated_pgn(game: Game, *, include_annotations: bool = True) -> str`
  - `build_export_filename(game: Game) -> str`
  - `GET /api/games/{game_id}/export-pgn?include_annotations=true` -> `application/x-chess-pgn; charset=utf-8` with `Content-Disposition: attachment; filename="..."`

- [ ] **Step 1: Write failing tests in `backend/tests/test_pgn_export.py`**
  Cover:
  - `test_export_annotated_pgn_includes_evals_nags_and_best_move`: analyzed game with `blunder`, `mistake`, `inaccuracy`, `great`, and mate score emits `[%eval ...]`, `$4`/`$2`/`$6`/`$1`, `Best was <san>.`, and `[Annotator "ChessCoach (Stockfish)"]`, and parses cleanly back via `chess.pgn.read_game`.
  - `test_export_annotated_pgn_unanalyzed_and_raw_mode`: unanalyzed game or `include_annotations=False` exports valid PGN with no `[%eval]` and no `[Annotator]`.
  - `test_export_annotated_pgn_custom_starting_fen`: game whose first ply starts from non-standard `fen_before` emits `[SetUp "1"]` and `[FEN "..."]`.
  - `test_build_export_filename_sanitizes_unsafe_chars`: quotes, slashes, CRLF, and unicode in usernames produce safe `[a-zA-Z0-9._-]+.pgn` filename.
  - `test_export_pgn_endpoint_ownership_and_headers`: returns `200`, `application/x-chess-pgn`, `Content-Disposition: attachment; filename=...`, and `404` for another user's game.

- [ ] **Step 2: Run test to verify failure**
  Run via Docker test command (`pytest tests/test_pgn_export.py -q`). Expected: `ModuleNotFoundError: No module named 'app.analytics.pgn_exporter'`.

- [ ] **Step 3: Implement `backend/app/analytics/pgn_exporter.py` and `GET /api/games/{game_id}/export-pgn` in `backend/app/api/games.py`**
  - Use `chess.pgn.Game()`, populate standard headers (`Event`, `Site`, `Date`, `White`, `Black`, `WhiteElo`, `BlackElo`, `Result`, `TimeControl`, `ECO`, `Opening`, `Termination`), add `[SetUp "1"]`/`[FEN "..."]` if starting FEN != `chess.STARTING_FEN`.
  - Walk ordered `game.plies` (falling back to parsing `game.pgn` if `plies` is empty); for each ply when `include_annotations=True`, format `[%eval #N]` / `[%eval 0.35]` (White POV), map NAGs (`blunder`→4, `mistake`→2, `inaccuracy`→6, `brilliant`/`great`→1), and append `Best was {ply.best_move_san}.` when classification is `inaccuracy`/`mistake`/`blunder` and `best_move_san != san`.
  - Add route `@router.get("/{game_id}/export-pgn")` in `backend/app/api/games.py` checking `Game.user_id == user.id`.

- [ ] **Step 4: Run tests to verify pass**
  Run `ruff check --no-cache . && pytest tests/test_pgn_export.py -q`. Expected: all pass, 0 ruff errors.

---

### Task 2: Backend Free-Play Sparring Mode & Analysis Lab AI Coach Support

**Files:**
- Modify: `backend/app/schemas.py`
- Modify: `backend/app/training/sparring.py`
- Modify: `backend/app/api/training.py`
- Test: `backend/tests/test_spec014_sparring_and_lab_coach.py`

**Interfaces:**
- Produces:
  - `SparringModeLiteral = Literal["drill", "free_play"]`
  - `SparringStepRequest`: `moves_uci` `max_length=200`, `max_player_moves` `ge=4, le=80`, `mode: SparringModeLiteral = "drill"`
  - `StudyGuideTypeLiteral = Literal["opening", "tactics_checkmates", "middlegame", "endgame", "analysis_lab"]`
  - `run_sparring_step(..., mode: SparringModeLiteral = "drill")`

- [ ] **Step 1: Write failing tests in `backend/tests/test_spec014_sparring_and_lab_coach.py`**
  Cover:
  - `test_free_play_sparring_continues_past_four_and_eight_moves`: with `mode="free_play"`, `max_player_moves=60`, even with `end_wp_player >= 95.0` at move 10, `status == "ongoing"` while `player_move_slipped` + `better_move_san` still report slips accurately.
  - `test_free_play_sparring_terminates_on_checkmate_and_draw`: checkmate produces `status="converted"` (player mates) or `"slipped"` (engine mates); stalemate produces `"held"`.
  - `test_drill_mode_sparring_preserves_early_conversion_behavior`: default `mode="drill"` still converts at move 4 with `>= 95%` win prob.
  - `test_study_coach_accepts_analysis_lab_guide_type`: `GET /api/coach/study/threads?guide_type=analysis_lab&guide_slug=workbench` returns `200` and `AskStudyCoachRequest` validates `guide_type="analysis_lab"`.

- [ ] **Step 2: Run test to verify failure**
  Run `pytest tests/test_spec014_sparring_and_lab_coach.py -q`. Expected: FAIL (validation errors on `mode`, `max_player_moves=60`, and `analysis_lab`).

- [ ] **Step 3: Implement schema, sparring free-play logic, and API wiring**
  - Update `backend/app/schemas.py` (`SparringModeLiteral`, `SparringStepRequest`, `StudyGuideTypeLiteral`).
  - Update `_resolve_sparring_outcome` and `run_sparring_step` in `backend/app/training/sparring.py` to accept `mode: SparringModeLiteral = "drill"`: skip the `>= 4` move early-conversion shortcut in `"free_play"` mode, and return `"ongoing"` until terminal or `player_moves_played >= max_player_moves` (at horizon in `free_play`, return `"held"` with headline `"Session pause · {N} moves played"` so the user can continue or analyze).
  - Pass `mode=payload.mode` in `backend/app/api/training.py`.

- [ ] **Step 4: Run tests to verify pass**
  Run `ruff check --no-cache . && pytest tests/test_spec014_sparring_and_lab_coach.py tests/test_spec008_training_loop.py -q`. Expected: all pass.

---

### Task 3: Frontend API Client, Navigation State, Lab PGN Parser & Free-Play `SparringOverlay`

**Files:**
- Create: `frontend/src/workbench/labPgn.ts`
- Modify: `frontend/src/api/types.ts`
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/utils/navigation.ts`
- Modify: `frontend/src/components/train/SparringOverlay.tsx`
- Test: `frontend/src/__tests__/spec014-lab-and-sparring.test.tsx`

**Interfaces:**
- Produces:
  - `parseLabInput(raw: string): { ok: true; rootFen: string; movesUci: string[]; source: "fen" | "pgn"; label: string } | { ok: false; error: string }`
  - `buildLabPgn(rootFen: string, movesUci: string[]): string`
  - `exportGamePgn(gameId: number, includeAnnotations?: boolean): Promise<{ pgn: string; filename: string }>`
  - `TrainModeTab = "drills" | "lab"` in `frontend/src/utils/navigation.ts` (`AppNavState.trainMode`)
  - `SparringOverlay` props: `mode?: SparringMode`, `allowColorSwitch?: boolean`, `onAnalyzePosition?: (startingFen: string, movesUci: string[]) => void`

- [ ] **Step 1: Write failing tests in `frontend/src/__tests__/spec014-lab-and-sparring.test.tsx`**
  Cover:
  - `parseLabInput` parses standard FEN, custom endgame FEN, full PGN with headers/comments, bare move list (`1. e4 e5 2. Nf3 Nc6`), PGN with `[FEN "..."]`, and returns `{ ok: false, error }` for invalid strings.
  - `buildLabPgn` emits clean move text for standard start and includes `[SetUp "1"]` + `[FEN "..."]` for non-standard start.
  - `parseNavStateFromLocation` / `buildUrlForNavState` round-trip `?tab=train&trainMode=lab`.
  - `SparringOverlay` in `mode="free_play"` renders color toggle (`White`/`Black`), `Take back`, and `Open in Lab` controls without drill-only copy.

- [ ] **Step 2: Run Vitest to verify failure**
  Run frontend tests in Docker (`npx vitest run src/__tests__/spec014-lab-and-sparring.test.tsx`). Expected: FAIL.

- [ ] **Step 3: Implement `labPgn.ts`, API client/types, navigation, and `SparringOverlay` free-play upgrades**
  - Implement `parseLabInput` and `buildLabPgn` using `chess.js`.
  - Add `SparringMode`, `mode` on `SparringStepRequest`, `"analysis_lab"` to `StudyGuideType`, and `exportGamePgn` in `frontend/src/api/client.ts`.
  - Add `trainMode?: TrainModeTab` to `AppNavState` in `frontend/src/utils/navigation.ts`.
  - Enhance `SparringOverlay.tsx` with `mode = "drill"`, `allowColorSwitch`, `activeColor` state, `Take back` (pops back to player's previous turn cleanly even if engine moved first), `Continue playing` when hitting free-play horizon, and `Open in Lab` callback.

- [ ] **Step 4: Run typecheck & tests**
  Run `npx tsc --noEmit && npx vitest run src/__tests__/spec014-lab-and-sparring.test.tsx`. Expected: PASS.

---

### Task 4: `AnalysisLabView`, `TrainView` Subtabs (`Drills | Analysis Lab`) & Coach Lab Integration

**Files:**
- Create: `frontend/src/components/train/AnalysisLabView.tsx`
- Modify: `frontend/src/components/train/TrainView.tsx`
- Modify: `frontend/src/components/coach/FloatingCoachDrawer.tsx`
- Test: `frontend/src/__tests__/spec014-lab-and-sparring.test.tsx` (extend)

**Interfaces:**
- Consumes: `parseLabInput`, `buildLabPgn`, `evaluatePosition`, `variationTree`, `ChessBoard`, `EvalBar`, `EngineLinesStrip`, `VariationScoresheet`, `SparringOverlay`
- Produces:
  - `LabSeedPosition = { rootFen: string; movesUci: string[]; label?: string; nonce: number }`
  - `AnalysisLabView` component with `seed`, `activeBand`, `activeBandLabel`, `engineName`, `onLiveLabContextChange`, `onAskCoachLab`
  - `TrainView` subtabs (`Drills | Analysis Lab`) controlled via `trainMode` & `onSelectTrainMode`

- [ ] **Step 1: Add failing tests for `TrainView` subtabs & `AnalysisLabView` rendering**
  Assert:
  - `TrainView` renders `Drills` and `Analysis Lab` subtabs and displays `AnalysisLabView` when `trainMode="lab"`.
  - `AnalysisLabView` renders FEN/PGN loader input, Load button, Copy FEN, Export PGN, Practice vs. Stockfish, Engine toggle, and transport controls.

- [ ] **Step 2: Implement `AnalysisLabView.tsx`, update `TrainView.tsx` and `FloatingCoachDrawer.tsx`**
  - `AnalysisLabView.tsx`: Warm Study Room editorial layout; uses `variationTree` so users can play moves, branch variations, click engine PV moves to play them on the board, toggle live Stockfish evaluation (debounced `180 ms` + LRU cache), load any FEN/PGN, copy FEN/PGN or download PGN, switch into inline `SparringOverlay` (`mode="free_play"`, `allowColorSwitch`), and feed `LiveStudyCoachContext` (`guideType: "analysis_lab"`, `guideSlug: "workbench"`) to `FloatingCoachDrawer`.
  - `TrainView.tsx`: add clean hairline subtabs (`Drills` | `Analysis Lab`) right under the Train header; lazy-load `AnalysisLabView` via `React.lazy`.
  - `FloatingCoachDrawer.tsx`: add Analysis Lab quick prompts when `liveStudy.guideType === "analysis_lab"`.

- [ ] **Step 3: Run typecheck & tests**
  Run `npx tsc --noEmit && npx vitest run`. Expected: PASS.

---

### Task 5: `BoardStage` Integration ("Practice vs. Stockfish", "Open in Lab", "Export PGN") & Mobile Transport Polish

**Files:**
- Modify: `frontend/src/components/BoardStage.tsx`
- Test: `frontend/src/__tests__/spec014-lab-and-sparring.test.tsx` (extend)

**Interfaces:**
- Consumes: `exportGamePgn`, `SparringOverlay` (`mode="free_play"`), `onOpenInLab?: (rootFen: string, movesUci: string[], label?: string) => void`

- [ ] **Step 1: Update `BoardStage.tsx`**
  - Add header action **Export PGN** (triggers `exportGamePgn(game.id)` and browser blob download with subtle busy/error state).
  - Add compact board-stage actions **Practice vs. Stockfish** (launches `SparringOverlay` in `mode="free_play"`, `allowColorSwitch`, starting from the exact active main-line or variation position!) and **Open in Lab** (calls `onOpenInLab` with current game root FEN + active line moves).
  - Mobile touch polish: give board transport buttons (`|<`, `<`, `>`, `>|`, Flip) `min-h-[40px] min-w-[40px] sm:min-h-0 sm:min-w-0` comfortable tap targets on narrow mobile screens.

- [ ] **Step 2: Run typecheck & tests**
  Run `npx tsc --noEmit && npx vitest run`. Expected: PASS.

---

### Task 6: Bundle Code-Splitting, `?` Keyboard Shortcuts Modal, Mobile Safe-Area Polish & Full Verification

**Files:**
- Create: `frontend/src/components/ShortcutsModal.tsx`
- Modify: `frontend/vite.config.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/TopStudioBar.tsx`
- Modify: `frontend/src/components/coach/FloatingCoachDrawer.tsx`
- Test: `frontend/src/__tests__/spec014-lab-and-sparring.test.tsx` (extend)

**Interfaces:**
- Produces:
  - `ShortcutsModal` (`open`, `onOpenChange`)
  - Vite `manualChunks` (`vendor-react`, `vendor-chess`, `vendor-ui`)
  - Lazy-loaded tab & modal imports in `App.tsx`

- [ ] **Step 1: Create `ShortcutsModal.tsx` and add test coverage**
  Clean Warm Study Room Radix Dialog grouping **Board Navigation**, **Game List**, and **General** shortcuts (`←`/`→`, `Home`/`End`, `[`/`]`, `F`, `↑`/`↓`, `L`, `?`, `Esc`).

- [ ] **Step 2: Configure Vite `manualChunks` and convert `App.tsx` views/modals to `React.lazy` + `<Suspense>`**
  - Update `frontend/vite.config.ts` with `build.rollupOptions.output.manualChunks`.
  - Update `frontend/src/App.tsx` to lazy-load views/modals, wire global `?` shortcut (strictly ignoring inputs/textareas/selects/contentEditable and open dialogs), wire `trainMode` & `labSeed` & `onOpenInLab`, and pass `onOpenShortcuts` to `TopStudioBar`.
  - Add mobile `pb-[env(safe-area-inset-bottom,0px)]` safe-area spacing on `FloatingCoachDrawer` floating launcher and scrollable subtab bars.

- [ ] **Step 3: Full Backend + Frontend Verification & Bundle Audit**
  - Backend: `ruff check --no-cache . && pytest -q -o cache_dir=/tmp/pytest_cache` (0 lint errors, all tests pass).
  - Frontend: `npx tsc --noEmit && npx vitest run && npm run build` — verify initial entry JS chunk is `<= 280 kB` (down from `~800 kB`).
  - Rebuild local Docker stack (`docker compose up -d --build`) and smoke-test live endpoints (`GET /api/games/{id}/export-pgn`, `POST /api/training/sparring/step` with `mode="free_play"`, `GET /api/coach/study/threads?guide_type=analysis_lab&guide_slug=workbench`, and frontend at `http://localhost:4173`).
