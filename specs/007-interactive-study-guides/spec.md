# Feature Specification: Interactive Phase Study Guides & Rating-Adaptive Coaching

**Feature Branch**: `007-interactive-study-guides`

**Created**: 2026-12-10

**Status**: Draft (Gate 1 Review)

**Input**: Build a cohesive, calm, board-first **Interactive Phase Study Guides & Rating-Adaptive Coaching** system covering all three phases of chess (Openings, Checkmates/Tactics & Middlegames, and Endgames), automatically calibrated from Beginner (400 Elo) to Advanced (2000+) with an optional manual level override, deterministic tactical/checkmate pattern tagging across existing games without Stockfish re-runs, free-move "what-if" board exploration backed by local Stockfish, and 1-click AI Coach handoff.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Rating-Adaptive Coaching Level & Personalized Study Hub (Priority: P1)

A player at any rating — from a 400 Elo beginner learning checkmates and piece safety to an 1800+ advanced player sharpening prophylaxis and endgame technique — opens ChessCoach and immediately sees study recommendations and AI coaching calibrated to their actual level. The system automatically determines their rating band from their recent rated live games, surfaces a quiet **Study** workspace tab alongside **Overview** and **Games**, and lets them switch their coaching level manually at any time (in the Account popover or inside the Study header) to explore beginner fundamentals or test higher-level concepts without altering their game history.

**Why this priority**: Rating calibration underpins every study recommendation, opening focus note, and AI coaching response across the entire application. Without it, a 600 Elo beginner gets club-level pawn-structure jargon while a 1900 player gets overly basic advice.

**Independent Test**: Link or seed accounts across all four rating bands (`< 900`, `900–1399`, `1400–1799`, `1800+`) plus an unrated account; verify automatic band detection, persisted manual override across page reloads, study guide prioritization order changes per band, and AI Coach prompts reflecting the active band's coaching priorities (while all Study Guides remain 100% functional with zero AI keys configured).

**Acceptance Scenarios**:

1. **Given** a player whose recent rated live games have a median rating of `680` in their primary live pool, **When** they open the **Study** tab or Account popover, **Then** their coaching level defaults to `Auto · Beginner (<900)`, prioritizing Basic Checkmates, Checks-Captures-Threats, hanging-piece awareness, and opening fundamentals.
2. **Given** a player whose recent rated live games have a median rating of `1512` Rapid, **When** they open the Account popover or **Study** header and manually select `Beginner`, **Then** the preference persists across reloads, Study Guides re-prioritize and display Beginner-tailored focus guidance, and subsequent AI Coach reviews and Q&A adapt their priorities and plain-language rubric to Beginner — while switching back to `Auto` immediately restores `Club (1400–1799)`.
3. **Given** an unrated or newly linked account with zero rated games, **When** they open the **Study** tab, **Then** the system gracefully falls back to the welcoming default band (`Improver`, labeled `Auto · Default (unrated)`) with zero errors and an immediately accessible manual level selector.
4. **Given** no LLM API key is configured, **When** a player switches coaching levels and browses the **Study** hub, **Then** rating calibration, guide prioritization, level-tailored focus notes, interactive boards, and local Stockfish evaluation all work completely with zero errors.

---

### User Story 2 - Interactive Multi-Response Opening Study Guides Everywhere (Priority: P1)

A player wants to understand *why* their openings are played — not just memorize one static move order — and know how to respond when opponents play different replies. From **Overview → Openings**, the **Games** board header, **Overview → Coach** repertoire cards, or the **Study** tab, they click `Guide` on any opening they play and get a calm, interactive study view showing the opening's goal, target pawn structure, ideal piece squares, level-tailored focus, common pitfall, and **3–4 realistic opponent responses** they can step through on a live board. Even if they play a rare opening outside the 34 curated guides, clicking `Guide` never dead-ends in a 404 or broken button — it synthesizes an honest family-level guide with playable lines from their own archive and a 1-click AI Coach handoff.

**Why this priority**: Players encounter openings in every single game and immediately ask *"what if my opponent doesn't play the main line?"*. Making interactive, multi-response guides reachable directly from Openings, Games, Coach, and Study turns passive opening tables into active understanding.

**Independent Test**: Open a curated opening guide (e.g., London System or Sicilian Defense) from `Overview → Openings`, `Games`, `Overview → Coach`, and `Study`; switch across all 3–4 opponent response tabs, step through every move with clicks and keyboard arrows, verify player-archive stats & `"Review my N games"` drill-down, and open a non-curated played opening (e.g., Bird's Opening or Torre Attack) to confirm graceful fallback with zero errors.

**Acceptance Scenarios**:

1. **Given** a player viewing **Overview → Openings**, **When** they click `Guide` on any opening row (e.g., `London System` as White), **Then** the contextual interactive Opening Study Guide modal opens directly to that opening oriented for White without losing their scroll position, displaying Goal, Target Pawn Structure, Ideal Piece Squares, Rating-Band Focus, Watch Out For, and 3–4 clickable Opponent Response tabs.
2. **Given** a player reviewing a game in **Games**, **When** they click `Opening guide` beside the opening title in the stage header, **Then** the interactive Opening Study Guide opens for that game's opening family oriented to the player's color; closing it returns cleanly to the exact move ply they were inspecting.
3. **Given** a player who played a rare opening family not in the 34 curated entries (e.g., Bird's Opening), **When** they click `Guide`, **Then** the guide opens cleanly with an honest non-curated note, level-appropriate opening fundamentals, a playable representative line from their recent games (when available) so they can explore on the board immediately, and a 1-click `"Ask coach about this opening"` handoff.
4. **Given** a player browsing **Study → Openings**, **When** they filter by side (`All`, `White`, `Black`) or search by opening name/ECO code, **Then** they see both `"Your played openings"` (with exact game count and score %) and the full 34-opening curated library, and can open any guide inline.

---

### User Story 3 - Tactical & Checkmate Pattern Breakdown in Habits (Zero-Stockfish Backfill) (Priority: P2)

A player wants to know *what kinds* of 1-move tactical blunders are costing them games — are they missing or allowing checkmates in 1–2, getting caught by back-rank mates, leaving pieces undefended, or walking into forks and double attacks? On **Overview → Habits**, beneath their tactical vs. positional split, they see exact counts for each concrete tactical/checkmate pattern mined deterministically from their already-analyzed games (with zero Stockfish re-runs), complete with 1-click `"Review N games"` drill-downs landing on the exact mistake move and 1-click `"Study guide"` links opening the matching interactive guide.

**Why this priority**: Separating *"one-move tactical oversights"* into concrete checkmate, back-rank, hanging-piece, and fork patterns bridges the gap between beginner/improver diagnosis and targeted study — and requires zero expensive engine re-analysis.

**Independent Test**: Run the zero-Stockfish backfill over already-analyzed games containing known mate-in-1/2 oversights, back-rank mate blunders, hung pieces, forks/double attacks, and normal equal trades (false-positive guard); verify bit-for-bit parity with live analysis, exact counts in `GET /api/overview/habits`, 100% count parity on `GET /api/games?tactical_motif=...` drill-downs, move-level landing in **Games**, and direct `"Study guide"` links in `HabitsView`.

**Acceptance Scenarios**:

1. **Given** analyzed games containing missed/allowed checkmates in 1–2, back-rank mate weaknesses, undefended pieces lost for free, and 1-move forks/double attacks, **When** the player opens **Overview → Habits**, **Then** the Tactical & Checkmate Breakdown displays each observed pattern with exact distinct game count, occurrence count, plain-language coaching cue, `"Review N games"` drill-down, and `"Study guide"` button.
2. **Given** a normal equal trade (e.g., `B×N` immediately recaptured by `P×B`, net material change `0`) or a non-back-rank check where the king has open escape squares, **When** patterns are classified during live analysis or backfill, **Then** neither `hung_piece` nor `back_rank_weakness` is falsely triggered.
3. **Given** the player clicks `"Review N games"` on a tactical pattern (e.g., `Back-rank weakness`), **When** **Games** opens with that drill-down active, **Then** the game count matches `N` with 100% parity and selecting a game jumps directly to the highest win-chance-loss move that triggered that exact tactical pattern.
4. **Given** the player clicks `"Study guide"` on any Tactical Pattern or Recurring Strategic Leak in **Overview → Habits**, **Then** the matching interactive Study Guide opens directly in a modal (e.g., *Back-Rank Mate (Attack & Luft)* or *Bishop Pair in Open Positions*) without losing their Habits filter state.

---

### User Story 4 - Interactive Checkmates, Tactics, Middlegame & Endgame Study Guides (Priority: P2)

A player wants structured, playable study guides for every phase beyond openings — checkmate patterns, tactical motifs, middlegame position evaluation & plans, basic checkmates (K+Q, K+R, ladder), and all five practical endgame types (Rook, Pawn, Minor-piece, Rook + Minor, Queen). Every guide includes structured takeaways (Goal, Checklist/Structure, Pitfall, Level Focus), **2–4 playable board scenarios** (such as *Good Plan* vs. *Common Mistake* or *Lucena Bridge* vs. *Philidor Defense*), and a direct **"Review my N games"** button whenever their analyzed archive has matching mistakes or endgames. Clicking `Study` on any row in **Overview → Habits → Endgame Playbook** launches the live interactive Endgame Study Guide directly to that endgame family while keeping quick inline golden rules scannable.

**Why this priority**: Chess improvement stalls when players only study openings. Turning all middlegame plans, tactical motifs, basic checkmates, and the Spec 006 Endgame Playbook into interactive board-first guides closes the loop across all three phases.

**Independent Test**: Browse all 18 non-opening curated guides (6 Checkmates & Tactics, 6 Middlegame Plans & Position Evaluation, 6 Endgames including Basic Checkmates + 5 practical endgame families); step through every scenario on `<ChessBoard />`, verify every single move in the catalog is legal, verify **"Review my N games"** appears with exact count parity when archive matches exist (and hides cleanly when 0), and verify `Habits → Endgame Playbook` opens the corresponding live interactive Endgame Study Guide while preserving quick inline `Rules`.

**Acceptance Scenarios**:

1. **Given** a player in the **Study** tab, **When** they browse **Checkmates & Tactics** (6 guides), **Middlegame Plans** (6 guides), or **Endgames** (6 guides including Basic Checkmates + Rook, Pawn, Minor-piece, Rook + Minor, Queen), **Then** guides are automatically ordered for their active rating band and real Habits leaks, displaying honest recommendation reasons (e.g., `"Appeared in 5 of your games"` or `"Core foundation for Beginner"`).
2. **Given** a player opens *Rook Endgames* (either from **Study → Endgames** or by clicking `Interactive guide` on the Rook row in **Overview → Habits → Endgame Playbook**), **When** they switch between *Lucena Bridge*, *Philidor 3rd-Rank Defense*, *Rook Behind Passed Pawn*, and *Cutting Off the King*, **Then** the board snaps cleanly to each scenario's starting position and lets them step through every legal move with accompanying explanations.
3. **Given** a player whose analyzed archive contains 4 games with *Gave up bishop pair in open positions*, **When** they open the *Bishop Pair in Open Positions* guide, **Then** a **"Review my 4 games"** action appears and drills directly into those exact 4 games at the offending moves.
4. **Given** a player viewing **Overview → Habits → Endgame Playbook**, **When** they click `Rules` on any endgame row, **Then** the quick inline golden rules & pitfalls still expand cleanly as before, AND clicking `Study` opens the full interactive Endgame Study Guide modal directly to that endgame family.

---

### User Story 5 - Free-Move "What-If" Board Exploration & 1-Click Coach Handoff (Priority: P2)

While studying any Opening, Checkmate/Tactics, Middlegame, or Endgame guide, the player wonders *"what if my opponent plays something else here?"* or *"what if I play this move instead?"*. They drag or click any legal move directly on the study chessboard, immediately see local Stockfish's plain-pawn evaluation and best reply (with an optional brass best-move arrow and 1-click **"Back to guide line"** reset), and can click **"Ask coach about this position"** to open the floating Ask Coach drawer pre-loaded with the exact guide title, phase, displayed FEN, and custom move sequence so the AI Coach answers grounded in local Stockfish and opening/tablebase tools.

**Why this priority**: Curated lines answer the top 3–4 responses, but real games always deviate. Allowing players to test any legal move live against Stockfish and ask the AI Coach about that exact custom position makes every Study Guide feel like sitting across from a real coach.

**Independent Test**: Open any Study Guide (Opening, Tactics, Middlegame, or Endgame), drag a legal deviating move (including a pawn promotion to test the promotion picker), verify live Stockfish evaluation renders in plain pawns with top reply and best-move arrow, click `"Back to guide line"` to reset cleanly, and click `"Ask coach about this position"` to verify the floating drawer opens pre-loaded with the exact study context, calls `POST /api/coach/study/ask`, and returns verified clickable continuation lines (or shows the clean setup prompt when zero LLM keys are configured).

**Acceptance Scenarios**:

1. **Given** a player stepping through any Study Guide scenario or opening response, **When** they drag or click any legal move on the chessboard that deviates from or extends the curated line, **Then** the board smoothly enters custom exploration mode, displays their custom move sequence, requests local Stockfish evaluation, renders a plain-pawn evaluation readout (e.g., `+0.6` or `Mate in 2`) plus the best engine reply, and offers a 1-click `"Back to guide"` reset.
2. **Given** a player exploring a custom pawn promotion move inside a Pawn or Rook Endgame study guide, **When** they move a pawn to the 8th/1st rank, **Then** the inline `Q / R / B / N` promotion picker appears and applies the chosen promotion legally before evaluating.
3. **Given** a player exploring a custom position inside any Study Guide (with AI Coach configured), **When** they click `"Ask coach about this position"`, **Then** the floating Ask Coach drawer opens in Study context showing the guide name and position label, sends the exact root FEN + move history to the dedicated Study Coach endpoint, grounds the answer in local Stockfish/opening/tablebase tools calibrated to the player's active rating band, and lets the player click verified suggested lines to play them directly on the study board.
4. **Given** no LLM API key is configured, **When** a player clicks `"Ask coach about this position"`, **Then** the floating drawer opens cleanly showing the quiet AI Coach setup guidance without disturbing the interactive board or Stockfish evaluation.

---

### Edge Cases

- **Unrated / Brand-New / Daily-Only Accounts**:
  - 0 rated live games but `>= 1` rated Daily game → auto-calibration uses the median of up to 10 most recent rated Daily games (`rating_source = "daily_fallback"`).
  - 0 rated games total (unrated-only or 0 synced games) → auto-calibration falls back cleanly to `Improver` (`detected_rating = None`, `rating_source = "unrated_default"`), never crashes or displays `"NaN"`, and allows immediate manual level selection.
  - Rating band boundary values: `899 -> beginner`, `900 -> improver`, `1399 -> improver`, `1400 -> club`, `1799 -> club`, `1800 -> advanced`.
- **Manual Override Persistence & Unlink Safety**:
  - `coaching_level` lives on user-scoped `analysis_settings`, so it persists cleanly across reloads and across account relinks; invalid values reject with HTTP 422.
- **Rare / Non-Catalog & Unclassified Openings**:
  - Clicking `Guide` on an opening family outside the 34 curated entries (e.g., `torre-attack`, `birds-opening`, `owens-defense`, `unclassified`) NEVER returns 404 or a dead modal; it returns a clean, honest synthesized guide (`is_curated = False`) with level-tailored fundamentals, optional representative playable line from the user's own archive, and `"Ask coach about this opening"` handoff.
  - In `Games` (`BoardStage`), if `opening_name` is missing and `opening_family_key == "unclassified"`, the `Opening guide` button is quietly omitted rather than opening an empty guide.
- **Tactical Pattern False-Positive Traps**:
  - Normal equal piece trades (`B×N` recaptured `P×B`, `net_opp_gain == 0`) and net-positive pawn promotion trades (`opp_see_gain - _move_material_gain(board_prev, played_move) < 2`) MUST NOT trigger `hung_piece`.
  - Checks on ranks 2–7, or rank 1/8 checks where the king has an open escape square on rank 2/7 evaluated on `board_after_reply` (after pushing `opp_reply_1`), MUST NOT trigger `back_rank_weakness`.
  - Positions where the opponent already had forced mate in 1–2 BEFORE the player's move MUST NOT trigger `missed_or_allowed_mate` — including on the final-ply (`k == N`) mate-in-1 fallback (`eval_mate == 0` is also strictly excluded).
  - Back-rank interposition checkmates (`1...Re1+ 2. Bf1 Rxf1#`), recaptures of a blocking piece (`m2.to_square == m1.to_square`), and non-winning double-looks (`SEE < 2`) MUST NOT trigger `fork_or_double_attack`.
  - Final-ply (`k == N`) moves MUST produce bit-for-bit identical `tactical_motif` rows in live analysis and backfill (zero dependency on unpersisted `B_N.top_pvs`).
- **Migration Reversibility & Postgres 16 Compatibility**:
  - Alembic revision ID `0007_study_guides_tactics` is `25` characters (`<= 32` chars for Postgres 16 `alembic_version.version_num VARCHAR(32)`).
  - Multi-step upgrades (`0004 -> 0007` and `0005 -> 0007` on databases containing analyzed games) MUST never violate earlier check constraints because `backfill_patterns.py` skips emitting `pattern_kind = 'tactical_motif'` whenever `target_version < 3`.
  - Downgrading from `0007` → `0006` MUST delete `pattern_kind = 'tactical_motif'` rows and `scope = 'study'` coaching threads and reset `patterns_version = 2` BEFORE restoring the narrower Spec 006 check constraints so downgrade never fails with a constraint violation.
- **Interactive Board & Stockfish Exploration Edge Cases**:
  - Terminal positions reached during free-move exploration (checkmate, stalemate, insufficient material, threefold/fivefold repetition) render instant terminal status (`Checkmate` / `Stalemate` / `Draw`) with zero subprocess hang.
  - Rapid consecutive moves debounce and cancel stale `POST /api/analysis/evaluate-position` requests via `AbortController` so out-of-order evaluations never overwrite the current board.
  - If Stockfish is temporarily busy/unavailable (HTTP 503), the study board stays 100% interactive with a quiet inline retry note.
  - Keyboard shortcuts (`ArrowLeft`, `ArrowRight`, `Home`, `End`, `F`) are ignored whenever focus is inside an input/textarea/select (such as the Study search box or Floating Coach input).
- **Mobile `375px` & URL Deep-Link Safety**:
  - Adding the 3rd Top Studio Bar tab (`Overview | Games | Study`) MUST NOT overflow or wrap on `375px` mobile viewports.
  - Opening `?tab=study&phase=endgame&guide=endgame-rook` directly via URL or browser Back/Forward restores the exact Study phase and guide cleanly; invalid `phase` or unknown `guide` query params fall back gracefully to the Study hub without crashing.
- **Zero-Key Graceful Baseline & Prompt Security**:
  - 100% of Study Guides, rating-band calibration, tactical breakdown, and Stockfish free-move exploration work with zero LLM keys configured.
  - In `POST /api/coach/study/ask`, user questions and custom guide labels remain strictly isolated as untrusted data; `root_fen` and `moves_uci` are validated with `python-chess` before invoking the LLM (returning HTTP 400 on illegal positions/moves), and no DB session is held across LLM network calls.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001 (Deterministic Rating-Band Calibration & Manual Override)**:
  - The system MUST deterministically classify the player's rating into four exact non-overlapping bands:
    - `beginner`: rating `< 900`
    - `improver`: `900 <= rating <= 1399`
    - `club`: `1400 <= rating <= 1799`
    - `advanced`: rating `>= 1800`
  - Auto-calibration MUST filter strictly for non-null, positive (`> 0`) player ratings before taking up to the 30 most recent rated live games (`time_class IN ('rapid', 'blitz', 'bullet')`, `rated = true`), select the primary live pool by highest game count with tie-break `rapid -> blitz -> bullet`, and compute the rounded integer median (`int(round(median(ratings)))`) of up to the 10 most recent rated games in that pool (`rating_source = "live_pool"`).
  - If no rated live games with valid ratings exist, auto-calibration MUST fall back to up to the 10 most recent rated `daily` games with non-null positive ratings (`rating_source = "daily_fallback"`). If no rated games exist at all, it MUST fall back to `detected_band = "improver"`, `detected_rating = None`, `rating_source = "unrated_default"`.
  - The system MUST persist user preference `coaching_level` (`'auto' | 'beginner' | 'improver' | 'club' | 'advanced'`, default `'auto'`) on the user's settings and expose a quiet selector in both the Account popover and the **Study** header.

- **FR-002 (Rating-Adaptive AI Coach Prompt Calibration)**:
  - The AI Coach MUST replace its hardcoded `~1500 Elo` framing with a dynamic rating-band rubric built from the player's active coaching band (`beginner`, `improver`, `club`, or `advanced`) across Game Reviews, Game Q&A, Overview Coach Briefs, Overview Q&A, and Study Q&A:
    - **Beginner (`< 900`)**: checkmate-in-1/2 awareness, hanging pieces & basic trades, king safety & opening development fundamentals, simple plain-English takeaways.
    - **Improver (`900–1399`)**: Checks-Captures-Threats pre-move discipline, forks/pins/skewers, core opening plans & pawn breaks, basic endgame technique & conversion.
    - **Club (`1400–1799`)**: recurring strategic leaks (bishop pair, king shield, trade discipline), pawn structure, 5-factor position evaluation, practical endgame theory (Lucena, Philidor, opposition).
    - **Advanced (`1800+`)**: concrete calculation accuracy, prophylaxis, subtle dynamic/structural imbalances, move-order precision, and technical endgame nuances.
  - All existing non-negotiable coaching rules (tool grounding, evaluation polarity, exact `n` honesty, zero `ply`/`plies`/`cp`/`ACPL`, zero Chess.com trademarks, untrusted-data isolation) MUST remain enforced across every band.

- **FR-003 (Deterministic Tactical & Checkmate Pattern Breakdown, `PATTERNS_VERSION = 3`)**:
  - The deterministic pattern classifier MUST run purely in Python + `python-chess` from persisted ply inputs (zero Stockfish calls, 100% live-vs-backfill parity), align Step 1 (`one_move_tactical_oversight`) to include verified 1-move non-capture double attacks (`_pv_has_double_attack`) for both allowed and missed tactics, and tag `one_move_tactical_oversight` plies with `pattern_kind = 'tactical_motif'` across four strictly guarded motifs:
    1. `missed_or_allowed_mate`: allowed forced mate in 1–2 (including final-ply legal mate-in-1 fallback) when NOT already facing forced mate in 1–2 before the move (`not _opp_mate_in_1_or_2(eval_mate_before, player_color)`), OR missed forced mate in 1–2 on `missed_opportunity` (strictly excluding `eval_mate == 0`).
    2. `back_rank_weakness`: player's king is on its home rank, opponent's immediate reply (`opp_reply_1`) is a Rook or Queen check landing on that home rank, EVERY adjacent escape-rank square is occupied by a friendly piece/pawn or attacked by an opponent piece on the board **after pushing `opp_reply_1`** (`board_after_reply`), AND the reply causes forced mate in 1–2 or wins back-rank material (`net_opp_gain >= 2` or back-rank deflection/capture winning `>= 2`).
    3. `hung_piece`: immediate net material loss via opponent capture subtracting the player's own immediate move material gain including any pawn promotion upgrade (`opp_see_gain - _move_material_gain(board_prev, played_move) >= 2`, or undefended pawn blunder with `v_player_captured == 0`, no promotion, and `win_prob_loss >= 10.0`), OR missed capture of an undefended/higher-value opponent piece (`>= 3` points, SEE gain `>= 2`) on `missed_opportunity`, strictly excluding equal trades and net-positive promotion trades.
    4. `fork_or_double_attack`: allowed or missed 1-move check-fork OR non-capture double attack verified strictly on `pv_san[0..2]` where: (a) `m0` immediately attacks `>= 2` distinct enemy high-value pieces (non-pawn pieces worth `>= 3` or the King) from `m0.to_square`, (b) `m2` originates from `m0.to_square` (`m2.from_square == m0.to_square`) capturing one of those `>= 2` attacked high-value targets, (c) `m2` is NOT checkmate and `m2.to_square != m1.to_square` (excluding back-rank interposition captures like `1...Re1+ 2. Bf1 Rxf1#`), and (d) `_see_gain_for_capture(work_before_m2, m2, pv_san[3:]) >= 2`.
  - Reversible migration `0007_study_guides_tactics` (revision ID `<= 32` chars) MUST update constraints and run the Core-table-isolated zero-Stockfish backfill (`target_version = 3`), while preserving `target_version < 3` compatibility when earlier migrations invoke `backfill_game_patterns_and_endgames`.

- **FR-004 (Habits Tactical Breakdown, Drill-Down Parity & Study Guide Links)**:
  - `Overview → Habits` (`GET /api/overview/habits` and `HabitsView`) MUST expose the concrete Tactical & Checkmate breakdown (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`) with exact `distinct_games`, `occurrences`, `avg_win_prob_loss`, plain-language coaching cue, 100% count-parity `"Review N games"` drill-down (`tactical_motif` filter on `GET /api/games` + move-level deep-link landing), and direct `"Study guide"` link.
  - Recurring Strategic Leaks rows in `HabitsView` MUST also expose a direct `"Study guide"` link alongside `"Review N games"`.
  - `query_player_patterns` and `get_game_context` Coach tools MUST include the tactical pattern breakdown and whitelist `tactical_motif` drill-downs in the Coach verifier.

- **FR-005 (Enriched Multi-Response Opening Study Guides & Graceful Fallback)**:
  - Every one of the 34 curated openings in the bundled CC0 catalog MUST include: `goal`, `pawn_structure`, `piece_squares`, `level_focus` (all 4 bands), `pitfall`, and `3–4` distinct `responses` (`id`, `label`, `opponent_move_hint`, `san_moves`, `plan`, `key_break`), with 100% of `san_moves` validated legal at load time by `python-chess`.
  - Opening Study Guides MUST also surface the player's own archive stats for that opening (games played, score %, recent delta, and `"Review my N games"` drill-down when played).
  - Requesting an opening guide for ANY played opening family not in the 34 curated entries MUST return a graceful synthesized fallback guide (`is_curated = false`) with honest messaging, level-appropriate fundamentals, playable lines extracted from the player's recent games in that family (when available), and 1-click `"Ask coach about this opening"` handoff — never a 404 or dead button.
  - Contextual `Guide` / `Opening guide` triggers MUST be accessible from: (a) every row of `Overview → Openings`, (b) the opening header of `Games`, (c) `Overview → Coach` repertoire recommendations, and (d) the dedicated `Study` tab.

- **FR-006 (Interactive Checkmates, Tactics & Middlegame Study Guides)**:
  - The system MUST ship a bundled offline, 100% `python-chess`-validated study guide catalog containing:
    - **6 Checkmates & Tactics guides**: *Checks, Captures, Threats (Pre-Move Blunder Check)*, *Back-Rank Mate (Attack & Luft)*, *Queen + Helper & Two-Rook Ladder Mates*, *Smothered & Discovered Mates*, *Forks & Double Attacks*, and *Pins, Skewers & Removing the Defender*.
    - **6 Middlegame Plans & Position Evaluation guides**: *How to Evaluate Any Position (5-Factor Checklist)*, *Bishop Pair in Open Positions*, *Castled King Shield & Flank Attacks*, *Trade Discipline (Simplifying Ahead vs. Complicating Behind)*, *Pawn Breaks & Minority Attacks*, and *Weak Squares & Outposts*.
  - Each guide MUST provide structured takeaways (`goal`, `checklist` / `pawn_structure`, `pitfall`, `level_focus`), **2–3 interactive playable board scenarios** (e.g., *Good Plan* vs. *Common Mistake* + defender replies), and a direct **"Review N games: <exact pattern>"** drill-down whenever the player's analyzed archive has matching leaks or tactical patterns. When a guide links to multiple patterns (e.g., *Trade Discipline*, *Back-Rank Mate*, *Checks, Captures, Threats*), the system MUST select the single linked scalar filter with the highest distinct analyzed game count (`rated = all`, `analyzed_only = true`), set `matching_games_count` equal to `drilldown.expected_count`, and label the action honestly with that exact pattern so count parity with `Games` is always 100%.

- **FR-007 (Interactive Endgame Study Guides & Habits Playbook Upgrade)**:
  - The bundled study guide catalog MUST include **6 Endgame guides**:
    1. *Basic Checkmates (King + Queen, King + Rook, Two-Rook Ladder)* (3 playable scenarios)
    2. *Rook Endgames* (4 scenarios: Lucena Bridge, Philidor 3rd-Rank Defense, Rook Behind Passed Pawn, Cutting Off the King)
    3. *Pawn Endgames* (3 scenarios: Opposition & Key Squares, Outside Passed Pawn, Rule of the Square)
    4. *Minor-Piece Endgames* (3 scenarios: Good vs. Bad Bishop, Knight Outpost, Opposite-Colored Bishop Fortress)
    5. *Rook + Minor Endgames* (2 scenarios: Coordinating on a Weakness, Transitioning to Pure Rook Ending)
    6. *Queen Endgames* (2 scenarios: Centralizing & King Shelter vs. Perpetuals, Converting Passed Pawn with Checks)
  - Clicking `Study` on any row in **Overview → Habits → Endgame Playbook** MUST open the live interactive Endgame Study Guide directly to that endgame family, while preserving the quick inline `Rules` toggle for scannable reference.

- **FR-008 (Prioritized "Recommended for You" Study Hub & Archive Personalization)**:
  - The Study hub MUST automatically rank guides and surface a concise **"Recommended for you"** section combining the player's active rating band AND their real analyzed Habits leaks/tactical patterns, displaying honest reasons (citing exact game counts `n` when grounded in archive leaks, or band-fit labels when no leak count applies).

- **FR-009 (Interactive Board Free-Move Exploration & Local Stockfish Grounding)**:
  - Inside every Study Guide (Opening, Checkmates/Tactics, Middlegame, or Endgame), the isolated `<ChessBoard />` adapter MUST support both:
    - Stepping through curated response/scenario tabs via move chips, navigation buttons, and keyboard arrows (`ArrowLeft`/`ArrowRight`/`Home`/`End`, `F` to flip), AND
    - Dragging or clicking any legal move ("Try your own move", including inline pawn promotion selection) to test *"what if my opponent plays something else?"*, backed by the existing local Stockfish endpoint (`POST /api/analysis/evaluate-position`) showing a plain-pawn evaluation readout, top clickable best reply, optional brass best-move arrow, and a 1-click **"Back to guide"** reset.

- **FR-010 (1-Click "Ask Coach About This Position" Study Handoff)**:
  - Every Study Guide MUST provide a 1-click **"Ask coach about this position"** action that opens the floating Ask Coach drawer pre-loaded with the active guide metadata (guide type, slug, title, active scenario/response label, root FEN, move sequence UCI, and displayed FEN).
  - The backend MUST expose a dedicated Study Coach endpoint (`POST /api/coach/study/ask` + `GET /api/coach/study/threads`) that validates the submitted position & moves via `python-chess`, persists isolated `scope = 'study'` threads, runs the existing 5-tool read-only coaching loop calibrated to the player's active rating band, verifies any model-proposed SAN continuations against the exact displayed board, and allows clicking verified variations in the drawer to play them directly on the study board (extending the active scenario when the anchor matches, or snapping cleanly to the variation's `anchor_fen` with a 1-click `"Back to guide"` reset when the user has switched scenarios since asking).
  - Ad-hoc opening book attachments returned inside Coach Q&A replies without a canonical `family_key` continue to preview cleanly via the lightweight book preview modal, while repertoire recommendations and all opening rows with a `family_key` open the full interactive Study Guide modal.

- **FR-011 (Navigation & URL History Integration)**:
  - The Top Studio Bar MUST add a quiet 3rd primary workspace tab: **`Overview | Games | Study`**, leaving `Overview`'s 5 sub-tabs (`Summary | Openings | Performance | Habits | Coach`) unchanged.
  - Browser History URL state MUST sync cleanly (`?tab=study&phase=...&guide=...`, mapping URL `phase=tactics` ↔ API `category=tactics_checkmates`, and resolving `?tab=study&guide=<slug>` cleanly even when `phase` is omitted) so direct URLs, refreshes, and Back/Forward navigation restore the exact Study phase and active guide.
  - Contextual `Guide` triggers from `Overview` and `Games` MUST open a clean Study Guide modal over the current view (with an optional `"Open in Study tab"` link) so the user never loses their place, layered cleanly beneath the Floating Coach drawer (`z-40` vs `z-50`) with layered `Escape` handling.

- **FR-012 (Warm Study Room Brand Hygiene & IP Compliance)**:
  - All new UI surfaces and copy MUST strictly conform to `docs/BRAND.md` and `ADR-010`: Warm Study Room palette (`#121110`, `#161513`, `#1A1916`, `#23201C`, `#EFECE6`, `#8E887E`, `#C89B54`), `Figtree` + `tabular-nums`, zero gradients, zero sparkles, zero monospace, zero `border-l-2`, zero ALL-CAPS eyebrows, zero `ply`/`plies`/`cp`/`ACPL`/`pp`, and zero Chess.com trademarks.

### Non-Functional Requirements

- **NFR-001 (Zero-Key Graceful Baseline)**: 100% of rating-band detection, manual level override, Study hub browsing, all 34 curated opening guides + fallback guides, all 18 tactics/middlegame/endgame guides, Habits tactical breakdown, and local Stockfish free-move exploration MUST work completely with zero LLM API keys configured.
- **NFR-002 (Latency & Scale Safety)**:
  - `GET /api/study/guides` and `GET /api/study/openings/{family_key}` MUST respond in `< 300ms` (budget `< 1.0s`) even on `5,000+` game archives, using indexed aggregate queries with zero `game_plies` scans and zero unbounded `IN (...)` clauses.
  - Opening and Study Guide JSON catalogs MUST be loaded and `python-chess`-validated once in memory (`< 5ms` lookup).
  - Migration `0007_study_guides_tactics` backfill MUST execute `0` Stockfish calls and complete in `< 10s` for `5,000+` analyzed games.
- **NFR-003 (Chess Legality & Engine Determinism)**: Every single curated opening line, opponent response, counter-line, and study guide scenario MUST pass `python-chess` legality validation at catalog load time and in automated tests. Free-move evaluation and Study Coach Q&A MUST ground all tactical/positional claims in deterministic `python-chess` + Stockfish tools.
- **NFR-004 (Concurrent-Unlink & Connection Pool Safety)**: Study Coach endpoints MUST release DB sessions before LLM calls and re-verify account existence before persisting messages (`409` on concurrent unlink), matching Spec 005/006 discipline.
- **NFR-005 (Responsive Ergonomics)**: Desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) viewports MUST render the 3-tab Top Studio Bar, Study hub, interactive study board, and Study Guide modal with zero horizontal overflow or control clipping.

### Key Entities

- **CoachingLevelProfile**: The player's resolved coaching level state combining auto-detected rating band (`beginner | improver | club | advanced`), median rating, primary pool source (`live_pool | daily_fallback | unrated_default`), sample size, persisted preference (`coaching_level: auto | beginner | improver | club | advanced`), active band, and override flag.
- **TacticalMotifPattern**: A deterministic per-ply record (`pattern_kind = 'tactical_motif'`) attached to `one_move_tactical_oversight` errors (`missed_or_allowed_mate`, `back_rank_weakness`, `hung_piece`, `fork_or_double_attack`), persisted in `game_error_patterns` and aggregated into `OverviewHabitsResponse.tactical_breakdown`.
- **OpeningStudyGuide**: An enriched CC0 opening entry (or synthesized non-curated fallback) containing strategic framing (`goal`, `pawn_structure`, `piece_squares`, `level_focus`, `pitfall`), `3–4` playable opponent `responses`, counter-lines, and optional player-archive performance stats + game drill-down.
- **PhaseStudyGuide**: A bundled offline interactive guide across `tactics_checkmates` (6), `middlegame` (6), or `endgame` (6) containing structured takeaways, band-specific guidance, `2–4` playable `StudyScenario` boards, linked archive pattern metadata, and optional `"Review my N games"` drill-down.
- **StudyCoachingThread**: A persisted `scope = 'study'` coaching conversation keyed to a specific study guide (`slice_key = "study:<guide_type>:<slug>"`), storing `anchor_fen`, `anchor_label`, `variation_moves_uci`, and verified board-playable continuation lines.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001 (Full-Spectrum Rating Calibration)**: 100% of test accounts spanning `< 900`, `900–1399`, `1400–1799`, `1800+`, daily-only, and unrated profiles resolve to the exact expected rating band automatically, persist manual overrides across reloads, and inject the matching band's rubric into all AI Coach system prompts.
- **SC-002 (100% Validated Interactive Catalog Coverage)**: All 34 curated openings include `3–4` legal opponent responses plus full strategic framing and all 4 level-focus bands; all 18 Checkmates/Tactics, Middlegame, and Endgame guides include `2–4` legal playable scenarios — with `100%` of moves verified legal and `0` broken/404 opening guide links for any played opening family (including non-catalog openings).
- **SC-003 (Zero-Stockfish Tactical Pattern Accuracy & Parity)**: 100% of automated classifier tests pass across all 4 tactical motifs and all false-positive guard traps (equal trades, open-luft checks, pre-existing mates, non-winning double-looks, final-ply `k == N`), live analysis vs. backfill outputs are bit-for-bit identical, migration executes `0` Stockfish calls, and `GET /api/overview/habits` tactical counts match `GET /api/games?tactical_motif=...` totals with `100%` parity.
- **SC-004 (Interactive Exploration & Coach Grounding)**: Players can drag/click any legal deviating move in any Study Guide (including pawn promotions), receive live plain-pawn Stockfish evaluation in under 2 seconds locally, reset cleanly to the curated line in 1 click, and hand off the exact FEN and custom moves to Ask Coach in 1 click (with 100% of suggested continuation variations verified legal against that exact FEN).
- **SC-005 (Zero-Key Baseline & Responsive Craft)**: All Study Guides, rating calibration, tactical breakdown, and Stockfish exploration pass end-to-end with zero LLM keys configured; desktop (`1280×800`), tablet (`768×1024`), and mobile (`375×812`) visual checks pass with zero horizontal overflow, zero console errors, and zero Warm Study Room brand/jargon violations.

---

## Assumptions

- Existing Spec 002 per-ply evaluations (`eval_cp`, `eval_mate`, `eval_win_prob_white`, `win_prob_loss`, `best_move_uci`, `top_pvs`, `classification`) are sufficient to mine all 4 `tactical_motif` patterns deterministically without re-running Stockfish.
- Existing Spec 004 `POST /api/analysis/evaluate-position` endpoint and `InteractivePositionEvaluator` handle all free-move exploration inside Study Guides without introducing a second Stockfish engine manager or browser WASM.
- Existing Spec 005 5-tool read-only coaching loop (`evaluate_position`, `analyze_candidate_line`, `get_game_context`, `query_player_patterns`, `lookup_opening_or_tablebase`) is sufficient for Study Coach Q&A without adding new LLM tools.
- Spaced-repetition mistake-replay drills ("Quiz me on my mistakes" hiding engine answers) remain a separate subsequent roadmap spec; Spec 007 focuses strictly on interactive board-first Study Guides, rating-adaptive coaching, and tactical pattern diagnosis.
