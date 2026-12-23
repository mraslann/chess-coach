# Spec 016 — Active Repertoire Trainer, Visual Board Editor & 7-Piece Tablebase Plan

**Goal:** Turn the Opening Repertoire Tree into an active drill trainer ("Drill this line" / "Drill leak"), add a click-to-place Visual Board Setup Editor in `Analyze`, and surface live 7-piece Syzygy Endgame Tablebase verdicts & move tables in `Analyze` and `Games`.

## Tasks
1. **Backend — 7-Piece Tablebase Proxy (`backend/app/engine/tablebase.py` + `GET /api/analysis/tablebase`):**
   - Strict FEN validation & `<= 7` piece count guard (no castling rights).
   - SSRF-locked `https://tablebase.lichess.ovh/standard?fen=...` client with respectful timeout + 512-entry LRU cache.
   - Normalized response: `available`, `category` (`win` / `draw` / `loss` / `cursed-win` / `blessed-loss` / `unknown`), `dtz`, `dtm`, `checkmate`, `stalemate`, `insufficient_material`, and `moves` (`san`, `uci`, `category`, `dtz`, `dtm`, `zeroing`).
2. **Backend — Active Repertoire Drill Builder (`backend/app/analytics/repertoire_tree.py` + `GET /api/overview/repertoire-drill`):**
   - Reuses the slice-versioned in-memory repertoire index (`O(1)` lookup).
   - Accepts `color`, `moves_uci` (optional prefix), `mode` (`"line" | "leaks"`), `max_lines`, plus standard overview filters.
   - Returns curated drill lines: each line has `id`, `opening_name`, `eco_code`, `prefix_uci`, `steps` (auto-played opponent moves + player decision checkpoints with `fen`, `expected_best_uci`, `expected_best_san`, `acceptable_ucis`, `leak_uci`, `leak_san`, `leak_games`, `leak_avg_wp_loss`, `opponent_stats_note`).
3. **Backend Tests (`backend/tests/test_spec016_repertoire_drill_and_tablebase.py`):**
   - Unit + API tests for tablebase proxy (valid <=7 piece FEN, >7 piece rejection, invalid FEN 422, caching, graceful upstream failure).
   - Unit + API tests for `repertoire-drill` (line mode, leaks mode, transposition awareness, empty archive).
4. **Frontend — Active Repertoire Trainer (`RepertoireTreeView.tsx` + `RepertoireDrillPanel.tsx`):**
   - "Drill this line" CTA in Repertoire Tree + one-click "Drill leak" on every Recurring Leak row.
   - Inline interactive drilling right on the Repertoire Tree board: auto-plays opponent replies, grades player move against expected/acceptable moves or falls back to `/api/analysis/evaluate-position`, shows green/amber/red board arrows, streak counter, Hint, Reveal, Next line, and "Open in Analyze".
5. **Frontend — Visual Board Editor (`BoardSetupEditor.tsx`) & Tablebase Panel (`TablebasePanel.tsx`):**
   - Interactive click-to-place & drag/erase board setup inside `Analyze` (`Set up position` mode) with piece palette, Clear/Start/Flip, side to move, castling rights, live legality validation, and live FEN preview.
   - Auto-appearing hairline **7-Piece Tablebase (Syzygy)** panel in `AnalysisLabView.tsx` and `BoardStage.tsx` whenever the current board has `<= 7` pieces, with exact verdict + clickable Winning / Drawing / Losing moves.
6. **Full Verification & Local Smoke Test:**
   - Backend `ruff` + `pytest`, frontend `tsc --noEmit` + `vitest` + `vite build`, rebuild local Docker stack & smoke-test live endpoints.
