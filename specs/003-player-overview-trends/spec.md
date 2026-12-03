# Feature Specification: Player Overview & Overall vs. Recent Trends

**Feature Branch**: `003-player-overview-trends`

**Created**: 2026-12-03

**Status**: Draft

**Input**: Spec 003 — Player Overview & Overall vs. Recent Trends (The Primary Wedge): dual-layer longitudinal analytics across full imported archives (rating trajectory per time control, overall score & W/D/L distribution, termination profile, opening repertoire performance by color) and engine-backed analyzed games (overall & per-phase accuracy, error profile, winning-position conversion, defensive resilience, and live-clock time-trouble impact); disjoint Recent vs. Prior Baseline comparisons with configurable filters, strict sample-size and confidence guards, deterministic ranked key signals (structured for both the Overview UI and future AI coaching), one-click evidence drill-down into the Board-First Studio with active drill-down banner, honest partial-coverage UX with one-click batch analysis, and restrained editorial Warm Study Room presentation in the two-tab (`Overview` | `Games`) Top Studio Bar.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Immediate Archive-Wide Overview & Disjoint Recent vs. Prior Baseline (Priority: P1)

When a player opens Chess Coach with a linked account and imported games, they land directly on **Overview** — a calm, editorial analytical monograph showing how their recent chess compares against their own prior baseline. Without waiting for Stockfish to analyze thousands of historical games, the Archive-Wide layer renders immediately across every matching imported game. The player can slice their archive by **Time Control** (`All`, `Rapid`, `Blitz`, `Bullet`, `Daily`), **Color** (`Both`, `White`, `Black`), **Rated Scope** (`Rated only` by default so casual or bot games never skew competitive trends, or `All games`), and **Recent Window** (`Last 30 games` by default, `Last 50 games`, `Last 30 days`, or `Last 90 days`). Every comparison partitions matching games into strictly **disjoint** `Recent` and `Prior Baseline` sets (never double-counting recent games inside the baseline) while also reporting overall totals. Immediately visible archive-wide views include overall results and score percentage, a single-pool rating trajectory chart (never mixing Bullet, Blitz, Rapid, and Daily Elo into one meaningless line), a termination profile showing how the player wins, loses, and draws, and an opening repertoire breakdown split by White and Black.

**Why this priority**: Real players often sync 500 to 5,000+ games immediately while only 20–50 games are engine-analyzed on day one. Delivering immediate, honest, archive-wide baseline-vs-recent insight makes Overview genuinely valuable from the very first second.

**Independent Test**: Can be fully tested against a multi-time-control archive fixture (including 0 analyzed games and unrated games) by loading Overview, verifying default slices (`All` time controls, `Both` colors, `Rated only`, `Last 30 games`), confirming disjoint `Recent` vs. `Prior Baseline` counts sum exactly to `Overall`, verifying the rating chart plots a single selectable time control rather than mixing Elo pools, inspecting termination shares and White/Black opening family rows, and toggling each filter to confirm every metric recalculates deterministically.

**Acceptance Scenarios**:

1. **Given** a linked account with imported standard games across multiple time controls and both rated and unrated games, **When** the player opens Chess Coach, **Then** they land on **Overview** with default filters (`All` time controls, `Both` colors, `Rated only`, `Last 30 games`), and all Archive-Wide sections (overall record & score %, single-pool rating trajectory, termination profile, and White/Black opening performance) render immediately even when `0` games have been engine-analyzed.
2. **Given** `N_total = 120` matching rated games and the `Last 30 games` window is active, **When** Overview computes Recent vs. Prior Baseline metrics, **Then** `Recent` contains strictly the `30` newest matching games, `Prior Baseline` contains strictly the `90` earlier matching games with zero overlap, and `Overall` equals their exact union (`120` games).
3. **Given** the player selects a calendar-based window (`Last 30 days` or `Last 90 days`), **When** Overview partitions the archive, **Then** `Recent` contains strictly matching games completed on or after the trailing UTC cutoff timestamp and `Prior Baseline` contains strictly matching games completed strictly before that cutoff timestamp with zero overlap.
4. **Given** `Time Control` is set to `All` and the archive contains games across Blitz, Rapid, and Bullet, **When** the Rating Trajectory section renders, **Then** the chart plots ratings for a single time control (defaulting to the most-played time class in the current slice, with an inline selector to switch among available time classes) and clearly labels the active rating pool so incompatible Elo ratings are never mixed on one series.
5. **Given** matching games include multiple sub-variations of the same opening (whether colon-delimited or space-delimited from opening slugs), **When** the Opening Repertoire table renders split by White and Black, **Then** sub-variations consolidate cleanly into canonical opening families showing exact game counts, W–D–L / overall score %, Recent vs. Prior Baseline score %, and sample-guarded deltas.

---

### User Story 2 - Engine-Backed Quality, Phase, Conversion, Defense & Time-Trouble Trends With Honest Partial-Coverage UX (Priority: P1)

Below (and integrated cleanly with) Archive-Wide trends, the Engine-Backed layer aggregates deterministic move-by-move evaluations across matching analyzed games (`ply_count >= 1`), explicitly surfacing analyzed coverage (`X of Y matching games analyzed`, broken down across Recent and Prior Baseline). Players immediately see how their overall accuracy, capped average centipawn loss (ACPL), phase accuracies (**Opening**, **Middlegame**, **Endgame**), and error profile (**Blunders**, **Mistakes**, **Inaccuracies**, **Missed opportunities** per game and per 100 player moves) are shifting in recent play versus their prior baseline. They also see three high-leverage ~1500 improvement diagnostics: **Winning-Position Conversion** (how often clear winning advantages turn into actual wins vs. slipping to draws or losses), **Defensive Resilience** (how often clearly worse or lost positions are saved for a draw or win), and **Time Management / Time Trouble** (accuracy and blunder/mistake rates on live low-clock moves vs. normal-clock moves, strictly excluding Daily and clockless moves). When analyzed coverage is too low to compare Recent against Prior Baseline (e.g., 4 of 5,405 games analyzed), the Engine-Backed layer never fabricates comparisons; instead, it displays an honest coverage message with a one-click **`Analyze latest 50`** trigger right in place.

**Why this priority**: Accuracy by phase, winning conversion, defensive grit, and time-trouble blunders explain *why* a player is gaining or losing rating points—turning raw win/loss statistics into concrete chess self-knowledge while staying 100% truthful when only part of a large archive is analyzed.

**Independent Test**: Can be fully tested using fixtures covering (a) high engine coverage (`>= 20` analyzed games spanning both Recent and Prior Baseline, including live-clock time-trouble plies, Daily games, unconverted winning games, saved lost games, and 0-move/1-ply games) and (b) low engine coverage (`4` of `500` games analyzed), verifying exact phase accuracies, error rates per game and per 100 moves, conversion/defense ratios, time-trouble vs. normal-time rates excluding Daily/clockless plies, and the low-coverage notice with working **`Analyze latest 50`** action.

**Acceptance Scenarios**:

1. **Given** an archive with `5,000` synced games where only `4` matching games are analyzed, **When** the player views Overview, **Then** Archive-Wide sections render completely while the Engine-Backed section displays exact analyzed coverage (`4 of 5,000`), honestly states that more analyzed games are needed for Recent vs. Prior Baseline engine comparisons, and presents a one-click **`Analyze latest 50`** button that enqueues the batch using the player's saved analysis depth setting.
2. **Given** matching analyzed games exist in both `Recent` and `Prior Baseline` (with `ply_count >= 1`), **When** Overview computes Engine-Backed metrics, **Then** it displays overall accuracy, ACPL, Opening / Middlegame / Endgame accuracies (each with its exact contributing game count), and Blunder / Mistake / Inaccuracy / Missed-opportunity rates both per game and per 100 linked-player moves, comparing Recent vs. Prior Baseline strictly within the same disjoint window boundary used by Archive-Wide metrics.
3. **Given** analyzed games include games where the linked player reached `peak_win_prob >= 85.0` and games where they fell to `worst_win_prob <= 20.0`, **When** Overview computes Conversion and Defensive Resilience, **Then** Winning-Position Conversion reports exact `converted / winning_games` (`%`) plus drawn/lost slips, and Defensive Resilience reports exact `saved / worse_games` (`%`) plus swindled wins and saved draws, comparing Recent vs. Prior Baseline with sample-size guards.
4. **Given** a mix of live clocked games (`bullet`, `blitz`, `rapid`), clockless games, and `daily` games, **When** Overview computes Time Management metrics, **Then** only linked-player plies with a non-null `is_time_trouble` tag are included (strictly excluding Daily and clockless plies), showing exact ply and game counts alongside blunder+mistake rate and accuracy in time trouble versus normal clock, plus time-trouble game frequency across Recent vs. Prior Baseline; when filtering to `Daily`, the section honestly indicates time-trouble analysis is not applicable to Daily games.
5. **Given** background analysis or archive sync completes additional games while the player is viewing Overview, **When** analysis progress advances, **Then** Overview refreshes coverage counts and metrics cleanly without resetting the player's active slice filters.

---

### User Story 3 - Statistical Honesty, Confidence Guards & Deterministic Key Signals (Priority: P1)

To prevent players from overreacting to 2–5 noisy games, every comparison on Overview enforces explicit, deterministic minimum sample-size thresholds, confidence bands (`insufficient`, `low`, `moderate`, `high`), and practical materiality thresholds. Metrics whose Recent or Prior Baseline denominator falls below the minimum sample threshold are marked `insufficient data` and are never styled in improvement green or regression crimson or promoted into Key Signals. For eligible metrics that show a meaningful shift or a statistically reliable chronic pattern, Chess Coach generates a concise, deterministically ranked **Key Signals** digest at the top of Overview—using plain, factual language with exact sample sizes, exact deltas, confidence tags, and zero LLM prose or fabricated claims. These structured deterministic signal records also serve as the canonical analytical payload that the future AI Coach will query directly.

**Why this priority**: Statistical honesty is Constitution Principle II and Chess Coach's core differentiation against noisy chess stat dashboards that shout "Your endgame collapsed!" from 3 games.

**Independent Test**: Can be fully tested via deterministic unit tests and browser verification on (a) a low-N fixture (`5` recent games, `5` baseline games) confirming zero directional Key Signals are emitted and all comparisons render as `insufficient data`, (b) a high-N stable fixture (tiny `< 1%` shifts) confirming noise is suppressed below materiality thresholds, and (c) a fixture with clear high-N shifts (e.g., Endgame accuracy dropping `-6.5%` across `25` vs. `60` games, or unconverted winning games rising) confirming exact ranking, confidence band assignment, plain factual wording, and drill-down linkage.

**Acceptance Scenarios**:

1. **Given** a filtered slice where `n_recent < 10` or `n_baseline < 10` (for general metrics), **When** Overview renders Recent vs. Prior Baseline comparisons, **Then** directional improvement/regression coloring and trend claims are suppressed, the comparison is explicitly labeled as insufficient sample data with exact `n_recent` and `n_baseline` counts, and no Key Signal is emitted for that metric.
2. **Given** multiple eligible metrics exceed both minimum sample-size thresholds and practical materiality thresholds, **When** Overview computes Key Signals, **Then** it returns a deterministic, stably ranked list (at most `6` signals) ordered by confidence tier, normalized effect magnitude, and category impact, where each signal states plain factual numbers, exact window and sample sizes, direction (`improvement`, `regression`, or `persistent_pattern`), and confidence (`low`, `moderate`, or `high`).
3. **Given** a slice with sufficient sample size where recent play closely matches prior baseline across all dimensions (no metric crosses its materiality threshold and no chronic weak pattern qualifies), **When** Overview renders Key Signals, **Then** it honestly displays a calm message noting no statistically significant shifts were detected in the selected window rather than manufacturing filler takeaways.
4. **Given** zero external AI/LLM provider keys are configured, **When** Overview and Key Signals load, **Then** 100% of calculations, visual summaries, and deterministic Key Signals operate completely without degradation or AI error prompts.

---

### User Story 4 - Two-Tab Studio Navigation & One-Click Evidence Drill-Down Into the Board-First Studio (Priority: P1)

Now that Overview is live, the `52px` Top Studio Bar introduces crisp two-tab navigation — **`Overview`** and **`Games`** — directly beside the `ChessCoach` Sightline Knight emblem, preserving the distraction-free Warm Study Room aesthetic with zero permanent left sidebar. The `Games (N)` rail toggle (and `L` Focus Mode keyboard shortcut) appear only in **`Games`** view so Overview keeps a clean, uncluttered header. Every analytical finding on Overview — any **Key Signal**, any **Opening Family** row, any **Winning Conversion** or **Defensive Resilience** bucket (such as unconverted winning games or saved lost games), any **Termination** bucket (such as losses on time), any **Phase** slice (such as games reaching an endgame), and the **Time-Trouble** slice (games with time-trouble moves) — is directly clickable. Clicking it switches immediately to **`Games`** filtered to the **exact supporting games** (inheriting the Overview slice filters and window boundary), displays a clear active drill-down banner at the top of the Game Rail (for example, `"Showing 6 unconverted winning games · Clear"`), and automatically loads the first supporting game onto the Hero Chess Study Stage so the player can step through real moves right away.

**Why this priority**: Aggregated statistics only improve a chess player when they can inspect the actual positions behind the number in one click (Constitution Principle II).

**Independent Test**: Can be fully tested in the browser by clicking through from each drill-down source (a Key Signal, an Opening Family row, Unconverted Winning Games, Saved Defensive Games, Timeout Losses, and Time-Trouble Games), confirming the Top Studio Bar switches to `Games`, confirming the Game Rail total count matches the exact `n` shown on Overview, verifying the active drill-down banner displays the plain-English description with a working `Clear` button, confirming the first matching game loads on the chessboard ready for move-by-move replay, and confirming returning to `Overview` preserves the user's Overview slice filters.

**Acceptance Scenarios**:

1. **Given** a linked account is active, **When** the player looks at the `52px` Top Studio Bar, **Then** crisp **`Overview`** and **`Games`** navigation tabs sit beside the `ChessCoach` mark; the `Games (N)` rail toggle is hidden on `Overview` and visible on `Games`, with zero permanent left sidebar and zero unfinished placeholder items.
2. **Given** the player clicks an evidence entry on Overview (for example, `"6 unconverted winning games"` under `Rapid · Rated only · Last 30 games`), **When** navigation completes, **Then** the workspace switches to **`Games`**, the Game Rail displays strictly those `6` exact supporting games, a clear inline drill-down banner reads `"Showing 6 unconverted winning games"` with a **`Clear`** control, and the first of those `6` games is automatically loaded on the Hero Chess Study Stage.
3. **Given** the player is viewing a drilled-down subset in `Games`, **When** they click **`Clear`** on the drill-down banner, **Then** the drill-down constraint is removed cleanly and the Game Rail restores normal unfiltered browsing.
4. **Given** the player drilled down from Overview with custom Overview slice filters (e.g., `Blitz`, `Black`, `Last 50 games`), **When** they click **`Overview`** in the Top Studio Bar to return, **Then** their Overview slice filters remain intact so they can inspect another finding without reconfiguring filters.

---

### Edge Cases

- **Zero Imported Games (Newly Linked or Empty Archive)**: If an account is linked with `0` imported standard games, Overview renders an honest empty state explaining that no standard games are imported yet (or shows live sync progress while an initial sync is running) with a quick **`Sync games`** action rather than empty charts or `NaN%` values.
- **Zero Rated Games When Default `Rated only` Is Active**: If the archive has unrated games (`total_all > 0`) but `0` rated games matching the slice, Overview clearly states `"No rated games match this filter"` and offers a one-click **`Include unrated games`** button to toggle to `All games`.
- **Archive Smaller Than or Equal to Recent Window (`n_total <= 30` or `<= 50`)**: All matching games fall into `Recent`, `Prior Baseline` has `0` games, Overall and Recent snapshots display exact numbers, and all Recent vs. Prior deltas cleanly render as `insufficient data` without errors.
- **Inactive Player on Calendar Window (`Last 30 days` / `Last 90 days` with `0` Recent Games)**: When no games were played inside the trailing 30/90 UTC days, `Recent` shows `0` games, `Prior Baseline` shows all earlier matching games, deltas mark `insufficient data`, and an inline note suggests switching to `Last 30 games` to compare the player's latest played games regardless of calendar gap.
- **Identical `played_at` Timestamps Across Games**: Partitioning games for count-based windows (`Last 30 games` / `Last 50 games`) MUST break timestamp ties deterministically by `id DESC` so the exact boundary between `Recent` and `Prior Baseline` never shifts between Overview calculation and Game Rail drill-down.
- **Zero-Move (`ply_count == 0`) & Single-Ply (`ply_count == 1`) Analyzed Games**: Zero-move games remain counted in Archive-Wide totals (wins/losses/draws/terminations) but are strictly excluded from Engine-Backed denominators (accuracy, phase accuracy, ACPL, error rates, conversion, defense, time trouble). Single-ply games where the linked player made `0` moves contribute `null` accuracy/ACPL and are safely skipped from mean accuracy/ACPL denominators without division by zero.
- **Games That Never Reach Middlegame or Endgame**: Short tactical games or early resignations have `null` `endgame_accuracy` (and sometimes `null` `middlegame_accuracy`). Each phase accuracy MUST average strictly over analyzed games with a non-null accuracy for that phase and expose its exact per-phase `n` (never treating `null` as `0%`).
- **Time-Trouble Denominator Purity (Daily, Clockless & Zero-Time-Trouble Games)**: Daily games and plies where `is_time_trouble` is `null` MUST be excluded from both time-trouble and normal-time ply counts and rates. If a live game has clocked plies (`time_trouble_moves_count == 0`), it counts toward `clocked_analyzed_games` (denominator for `% of games entering time trouble`) and its plies contribute to normal-clock accuracy/blunder rates.
- **Missing Rating Points on Rating Chart**: Unrated or anomalous games with `player_rating == null` are excluded from the rating trajectory line (never plotted as `0` Elo); if `0` games in the selected time class have a rating, the chart displays an honest empty state.
- **Missing Opening Metadata (`opening_name == null` and/or `eco_code == null`)**: Games with `eco_code` only map to their canonical ECO family; games with neither map cleanly to `"Unclassified Opening"` and remain clickable for drill-down without missing-value matching bugs.
- **Partial / Mixed Engine Depths Across Archive**: An archive may contain games analyzed at different depths (e.g., `Depth 14` and `Depth 20`); all `analysis_status == "analyzed"` games with `ply_count >= 1` are included consistently in Engine-Backed metrics without requiring uniform depth, while reporting total analyzed coverage accurately.
- **Drill-Down Parity Under Concurrent Sync / Analysis**: Clicking a drill-down passes deterministic snapshot filter criteria (including the exact boundary cutoff / game-window bounds of the computed Overview snapshot) so the Game Rail shows the exact supporting games for the clicked metric.
- **Unlinking an Account While on Overview**: Unlinking clears Overview state cleanly and returns immediately to Onboarding without stale metrics or background request errors.
- **Responsive Layout & Narrow Viewports (`375px`–`1440px+`)**: Overview stacks cleanly with zero horizontal overflow at desktop (`1280px+`), tablet (`768px`), and mobile (`375px`), and Top Studio Bar tabs (`Overview` | `Games`) remain crisp and accessible at all widths.

## Requirements *(mandatory)*

### Functional Requirements

#### Slice Controls, Disjoint Partitioning & Dual-Layer Architecture

- **FR-001 (Top-Level Slice Filters)**: The Overview experience MUST support deterministic slicing by four orthogonal controls:
  - **Time Control**: `all` (default) | `rapid` | `blitz` | `bullet` | `daily`
  - **Color**: `both` (default) | `white` | `black`
  - **Rated Scope**: `rated_only` (`rated == true`, default) | `all` (rated + unrated)
  - **Recent Window**: `last_30_games` (default) | `last_50_games` | `last_30_days` | `last_90_days`.
- **FR-002 (Strictly Disjoint Recent vs. Prior Baseline Partitioning)**: Given the set of matching imported games for the active slice filters (`time_class`, `color`, `rated`), ordered deterministically newest-first by `(played_at DESC, id DESC)`:
  - For count-based windows (`last_30_games` with $N=30$, `last_50_games` with $N=50$): `Recent` MUST be the first $\min(N, \text{total})$ matching games, and `Prior Baseline` MUST be all remaining matching games strictly after index $N-1$.
  - For calendar-based windows (`last_30_days` with $D=30$, `last_90_days` with $D=90$): `Recent` MUST be all matching games with `played_at >= cutoff_utc` (where `cutoff_utc = computed_at_utc - D days`), and `Prior Baseline` MUST be all matching games with `played_at < cutoff_utc`.
  - `Recent` and `Prior Baseline` MUST have zero overlapping games, and `Overall` MUST equal `Recent ∪ Prior Baseline`.
  - Both Archive-Wide metrics and Engine-Backed metrics MUST share this exact same partition boundary (`Recent` vs. `Prior Baseline`) so time windows never drift between layers on the same screen.
- **FR-003 (Dual-Layer Coverage & Eligibility)**:
  - **Archive-Wide Layer** MUST compute across 100% of matching imported games immediately with zero dependency on engine analysis status.
  - **Engine-Backed Layer** MUST compute strictly across matching games where `analysis_status == "analyzed"` AND `ply_count >= 1`, and MUST expose explicit coverage metadata: `total_matching_games`, `analyzed_matching_games`, `recent_total_games`, `recent_analyzed_games`, `baseline_total_games`, and `baseline_analyzed_games`.

#### Archive-Wide Trends

- **FR-004 (Overall Record, Score Percentage & Color/Time-Control Breakdown)**:
  - Compute `wins`, `draws`, `losses`, `total`, and `score_pct = ((wins + 0.5 * draws) / total) * 100` for `Overall`, `Recent`, and `Prior Baseline`, along with the Recent vs. Prior delta (`score_pct_recent - score_pct_baseline`) subject to `FR-012` confidence guards.
  - Provide breakdown summaries by color (`White` vs. `Black` when `Color == both`) and by time control (`Rapid`, `Blitz`, `Bullet`, `Daily` present in the archive when `Time Control == all`) with game counts and score percentages.
- **FR-005 (Single-Pool Rating Trajectory)**:
  - Rating trajectory MUST NEVER combine ratings from different time controls into one series.
  - When `Time Control` is a specific class (`rapid`, `blitz`, `bullet`, `daily`), plot that class; when `Time Control == all`, default the rating chart to the time control with the highest game count in the current slice (deterministic tie-break: `rapid` → `blitz` → `bullet` → `daily`) and allow the player to switch among time classes that have rated/rated-number games in the slice.
  - Include only matching games in that single time control with a non-null `player_rating`, ordered chronologically `(played_at ASC, id ASC)`, reporting current/latest rating, period high, period low, recent-window net rating change, and the exact boundary marker aligned with the active slice's `Recent` vs. `Prior Baseline` partition. For large archives (e.g., 500–5,000+ games in one pool), the returned chart series MUST preserve chronological shape, exact start/end/extrema, and the Recent boundary cleanly (via deterministic chronological bucketing when point count exceeds display density) while keeping exact full-archive summary numbers.
- **FR-006 (Termination Profile)**:
  - Map Spec 001's canonical termination codes deterministically into clean analytical categories:
    - Decisive outcomes (`Wins` and `Losses` reported separately so players distinguish winning by timeout from losing on time): `checkmate` (`checkmated`), `resignation` (`resigned`), `timeout` (`timeout`), `abandonment` (`abandoned`), and `other` (`lose`, `unknown`, or any unrecognized code).
    - Draws (`Draws` total plus sub-breakdown): `agreement` (`agreed`), `stalemate` (`stalemate`), `repetition` (`repetition`), `insufficient_material` (`insufficient`, `timevsinsufficient`), `fifty_move` (`50move`), and `other`.
  - Report exact counts and percentage shares (e.g., `% of losses by timeout`, `% of wins by checkmate`, `% of all games drawn`) for `Overall`, `Recent`, and `Prior Baseline`, plus sample-guarded deltas and drill-down descriptors.
- **FR-007 (Opening Repertoire Performance)**:
  - Consolidate games deterministically into canonical **Opening Families** using `opening_name` and `eco_code` so sub-variations of the same opening (both colon-delimited names such as `"Sicilian Defense: Bowdler Attack"` and space-delimited opening URL names such as `"Sicilian Defense Open"`, as well as ECO-only records) group cleanly into one family, with missing metadata mapped to `"Unclassified Opening"`.
  - Split repertoire performance strictly by **White** and **Black** (showing both sides separately when `Color == both`, or the active side when `Color == white` / `black`).
  - For each `(color, opening_family)` with games in the slice, compute `total_games`, `wins`, `draws`, `losses`, `overall_score_pct`, `recent_games`, `recent_score_pct`, `baseline_games`, `baseline_score_pct`, `delta_score_pct` (with sample-size/confidence guard per `FR-012`), representative ECO code/range, and an exact drill-down descriptor. Default display orders by `total_games` descending, prioritizing families with `total_games >= 3` while providing a quiet toggle to inspect any remaining 1–2 game openings (and optional sort by weakest or strongest score among sufficiently sampled families).

#### Engine-Backed Trends

- **FR-008 (Overall Accuracy, Phase Accuracy & Error Profile)**:
  - Across matching analyzed games (`ply_count >= 1`) in `Overall`, `Recent`, and `Prior Baseline`:
    - Compute mean `player_accuracy` (over games where `player_accuracy IS NOT NULL`, reporting exact contributing `n`) and mean `player_acpl` (over games where `player_acpl IS NOT NULL`, reporting exact contributing `n`).
    - Compute per-phase mean accuracies for `opening`, `middlegame`, and `endgame` strictly over games where the respective phase accuracy (`opening_accuracy`, `middlegame_accuracy`, `endgame_accuracy`) is non-null, reporting each phase's exact contributing game count (`n_opening`, `n_middlegame`, `n_endgame`).
    - Compute linked-player classification counts (`blunder_count`, `mistake_count`, `inaccuracy_count`, `missed_opportunity_count`, plus total linked-player plies `total_player_plies = best + good + inaccuracy + mistake + blunder + missed_opportunity`) and report error rates both **per game** (`count / n_games`) and **per 100 player moves** (`(count / total_player_plies) * 100` when `total_player_plies > 0`), comparing `Recent` vs. `Prior Baseline` with sample-size guards.
- **FR-009 (Winning-Position Conversion)**:
  - Define a **winning-position game** as a matching analyzed game (`ply_count >= 1`, `peak_win_prob IS NOT NULL`) where `peak_win_prob >= 85.0`.
  - Partition winning-position games into:
    - **Converted**: `player_result == "win"`
    - **Unconverted (Slipped)**: `player_result IN ("draw", "loss")` (reporting `drawn_count` and `lost_count` explicitly).
  - Compute `conversion_rate_pct = (converted / winning_games) * 100` (or `null` when `winning_games == 0`) for `Overall`, `Recent`, and `Prior Baseline`, with sample-guarded delta and direct drill-down descriptors for both converted and unconverted buckets.
- **FR-010 (Defensive Resilience)**:
  - Define a **worse/lost-position game** as a matching analyzed game (`ply_count >= 1`, `worst_win_prob IS NOT NULL`) where `worst_win_prob <= 20.0`.
  - Partition worse-position games into:
    - **Saved**: `player_result IN ("win", "draw")` (reporting `won_count` [swindles] and `drawn_count` [holds] explicitly)
    - **Lost**: `player_result == "loss"`.
  - Compute `save_rate_pct = (saved / worse_games) * 100` (or `null` when `worse_games == 0`) for `Overall`, `Recent`, and `Prior Baseline`, with sample-guarded delta and direct drill-down descriptors for both saved and lost buckets.
- **FR-011 (Time Management & Time-Trouble Impact)**:
  - Strictly exclude `time_class == "daily"` games and any ply where `is_time_trouble IS NULL` (clockless games/plies).
  - Across eligible matching live analyzed games (`time_class != "daily"` and `time_trouble_moves_count IS NOT NULL`), compute for `Overall`, `Recent`, and `Prior Baseline`:
    - `clocked_analyzed_games`, `games_with_time_trouble` (`time_trouble_moves_count > 0`), and `time_trouble_game_rate_pct = (games_with_time_trouble / clocked_analyzed_games) * 100`.
    - Across linked-player plies (`side_to_move == player_color`, `is_time_trouble IS NOT NULL`), split strictly into `time_trouble == true` vs. `time_trouble == false` and compute:
      - Exact ply counts (`tt_plies`, `normal_plies`) and distinct game counts (`tt_games`, `normal_games`)
      - Blunder+Mistake rate per 100 plies (`classification IN ('blunder', 'mistake')`) and Blunder rate per 100 plies for each group, plus the time-trouble penalty gap (`tt_error_rate - normal_error_rate`)
      - Mean move accuracy (`MoveAccuracy(win_prob_loss)` using Spec 002's exact formula) in time trouble vs. normal clock.
  - When `Time Control == daily`, mark the Time Management section explicitly as `not_applicable` (`"Time-trouble metrics apply to live time controls only"`).

#### Statistical Honesty, Confidence Guards & Deterministic Key Signals

- **FR-012 (Deterministic Sample-Size Thresholds & Confidence Bands)**:
  - Every comparative delta MUST evaluate sample-size eligibility using strict deterministic minimums:
    - **General Archive & Engine Metrics** (overall/color score %, overall accuracy, phase accuracies, ACPL, error rates, termination shares, time-trouble game share): eligible iff `n_recent >= 10` AND `n_baseline >= 10` (using each metric's exact non-null denominator).
    - **Winning Conversion & Defensive Resilience Deltas**: eligible iff `n_recent >= 8` AND `n_baseline >= 8` qualifying winning/worse-position games.
    - **Opening Family Deltas**: eligible iff `n_recent >= 6` AND `n_baseline >= 6` games in that `(color, opening_family)`.
    - **Time-Trouble Ply Impact (Within-Slice Comparison)**: eligible iff `tt_plies >= 30` across `>= 5` distinct games AND `normal_plies >= 30` across `>= 5` distinct games. For Recent vs. Prior Baseline time-trouble ply error-rate delta, each half MUST have `tt_plies >= 20` across `>= 5` distinct games.
  - Every eligible comparison MUST receive one deterministic confidence tier based on `n_eff = min(n_recent, n_baseline)` (or `min(tt_plies, normal_plies)` for within-slice ply comparisons):
    - `insufficient`: below minimum threshold above (MUST NOT claim improvement or regression)
    - `low`: meets minimum threshold and `n_eff < 20` (for opening deltas: `6 <= n_eff < 15`; for ply comparisons: `20 <= n_eff < 50`)
    - `moderate`: `20 <= n_eff < 50` (for opening deltas: `15 <= n_eff < 30`; for ply comparisons: `50 <= n_eff < 150`)
    - `high`: `n_eff >= 50` (for opening deltas: `n_eff >= 30`; for ply comparisons: `n_eff >= 150`).
  - For chronic `persistent_pattern` signals evaluated over `Overall` (e.g., chronic low winning conversion `< 75.0%` or chronic weak opening `< 40.0%` score or severe time-trouble blunder penalty), require `n_overall >= 12` games (for openings: `>= 10` games; for time-trouble ply gap: `>= 30` time-trouble plies across `>= 5` games), with confidence tiers `low` (`min..19`), `moderate` (`20..49`), `high` (`>= 50`).
- **FR-013 (Deterministic Key Signals & Structured Coach-Ready Payload)**:
  - Compute a deterministic, bounded list (up to `6` items) of **Key Signals** from all statistically eligible metrics that also exceed practical materiality thresholds:
    - Overall score % delta: `|delta| >= 5.0` percentage points
    - Overall or phase accuracy delta: `|delta| >= 2.0` percentage points
    - ACPL delta: `|delta| >= 8.0` centipawns
    - Blunders+Mistakes per 100 moves delta: `|delta| >= 1.5` (or blunders per game `|delta| >= 0.25`)
    - Winning-position conversion delta: `|delta| >= 10.0` percentage points (or chronic `persistent_pattern` if overall conversion `< 75.0%` with `n_overall >= 12`)
    - Defensive resilience save-rate delta: `|delta| >= 10.0` percentage points
    - Time-trouble game frequency delta: `|delta| >= 10.0` percentage points, OR within-slice time-trouble blunder+mistake penalty gap `>= 5.0` percentage points (`persistent_pattern`)
    - Loss-by-timeout share delta: `|delta| >= 8.0` percentage points
    - Opening family score % delta: `|delta| >= 12.0` percentage points (or chronic weak opening `< 40.0%` overall score with `n_overall >= 10`).
  - Rank qualifying signals deterministically by confidence tier (`high` > `moderate` > `low`), then normalized effect size (`|delta| / materiality_threshold` descending), with deterministic tie-breaking by canonical `signal_id`, avoiding redundant duplicate signals for the exact same underlying metric.
  - Each Key Signal MUST be emitted as a structured deterministic object containing: `signal_id`, `category`, `direction` (`improvement` | `regression` | `persistent_pattern`), `confidence` (`low` | `moderate` | `high`), plain factual `headline`, concise factual `detail` (including exact values, window, and sample sizes), structured numeric values (`recent_value`, `baseline_value`, `delta`, `sample_recent`, `sample_baseline`), and a canonical `drilldown` descriptor — directly reusable by future AI coaching tools without re-implementing analytics logic.

#### Evidence Drill-Down, Navigation & Brand Craft

- **FR-014 (Exact One-Click Evidence Drill-Down Contract)**:
  - The game-listing capability MUST support filtering by every Overview drill-down predicate deterministically and with exact count parity against Overview:
    - Slice & window scope: `time_class`, `color`, `rated` (`true` | `false` | omitted), and exact window bounds (count-based `recent` / `prior_baseline` snapshot boundary or exact `played_from`/`played_to` UTC bounds)
    - Evidence predicates: `opening_family` (using the exact same canonical family mapping as `FR-007`), `result` (`win` | `loss` | `draw`), `termination_category`, `analyzed_only` (`true` + `ply_count >= 1`), `phase_present` (`opening` | `middlegame` | `endgame`), `conversion_bucket` (`winning_converted` | `winning_unconverted` | `winning_all`), `defense_bucket` (`worse_saved` | `worse_lost` | `worse_all`), and `time_trouble_only` (`true`, matching `time_trouble_moves_count > 0` on live analyzed games).
  - Clicking any Key Signal (drilling into the signal's supporting `Recent` or `Overall` games as appropriate), Opening Family row (supporting games for that `(color, opening_family)`), Conversion/Defense bucket (e.g., unconverted winning games or saved defensive games), Termination row, Phase metric, or Time-Trouble metric (exact `games_with_time_trouble` in the slice) on Overview MUST navigate to **`Games`**, apply the exact drill-down filter, display an unmistakable active drill-down banner in the Game Rail (e.g., `"Showing 6 unconverted winning games · Clear"`), and automatically select the first matching game onto the Hero Chess Study Stage.
  - Clearing the drill-down banner restores standard Game Rail browsing; navigating back to **`Overview`** preserves the player's last Overview slice filters.
- **FR-015 (Two-Tab Top Studio Bar & Editorial Monograph Aesthetic)**:
  - The `52px` Top Studio Bar MUST add two clean primary tabs — **`Overview`** and **`Games`** — beside the `ChessCoach` Sightline Knight mark (`docs/BRAND.md`, `ADR-010`).
  - When a linked account is active, **`Overview`** is the default landing view (while unlinked accounts continue to show Onboarding).
  - The `Games (N)` rail toggle button (and keyboard shortcut `L`) MUST be active only in **`Games`** view; zero permanent left sidebar may exist on either view.
  - All Overview typography, surfaces, charts, tables, and states MUST adhere strictly to `docs/BRAND.md`: Warm Study Room surfaces (`#121110` canvas, `#161513` surfaces, `#272420` 1px architectural hairlines, `#EFECE6` alabaster ink, `#C89B54` brass accent, `#68A27E` muted sage for verified improvement, `#CA6C6C` muted crimson for verified regression), self-hosted `Figtree` with `tabular-nums`, **zero monospace fonts**, **zero generic SaaS KPI card grids**, **zero decorative gradients**, **zero developer jargon**, and **zero Chess.com trademarks or proprietary visual assets**.
- **FR-016 (Honest Low-Coverage UX & Inline Batch Trigger)**:
  - Whenever matching games have partial or insufficient engine coverage to unlock Recent vs. Prior Baseline engine comparisons, the Engine-Backed section MUST render an honest coverage explanation displaying exact analyzed vs. total counts (plus Recent vs. Prior analyzed counts and active queued/running/paused analysis status when relevant) alongside a quiet one-click **`Analyze latest 50`** action (when unanalyzed games remain) and a quiet **`Resume analysis`** control if background analysis is currently paused, all wired directly to the local analysis queue without leaving Overview.
- **FR-017 (Zero-Key Graceful Baseline)**:
  - All Overview analytics, charts, confidence guards, deterministic Key Signals, inline batch analysis triggers, and drill-downs MUST function 100% completely with zero LLM/AI API keys configured.

### Non-Functional Requirements

- **NFR-001 (5,000+ Game Archive Performance)**: Computing a complete Overview response (Archive-Wide + Engine-Backed + Key Signals) and resolving any evidence drill-down query MUST complete in under `1.0 second` on a 5,000-game archive (including 5,000 analyzed games) without reprocessing raw move text on each request.
- **NFR-002 (Strict Statistical Determinism & Reproducibility)**: Every Overview aggregation, opening family grouping, partition split, confidence band assignment, and Key Signal ranking MUST be 100% deterministic pure logic verifiable by automated tests (identical stored game history and reference timestamp always yield identical numbers, ordering, and drill-down game sets).
- **NFR-003 (Responsive Craft, Accessibility & IP Hygiene)**: Overview charts, tables, slice controls, drill-down banners, and Top Studio Bar tabs MUST maintain WCAG AA contrast, full keyboard accessibility, screen-reader labels, zero horizontal overflow across desktop (`1280px+`), tablet (`768px`), and mobile (`375px`), and complete adherence to Chess.com non-affiliation and IP rules (`Constitution Principle VII`).

### Key Entities *(include if feature involves data)*

- **OverviewFilterSlice**: Canonical analytical query input defining `time_class` (`all` | `rapid` | `blitz` | `bullet` | `daily`), `color` (`both` | `white` | `black`), `rated` (`rated_only` | `all`), `window` (`last_30_games` | `last_50_games` | `last_30_days` | `last_90_days`), and optional `rating_time_class` override for the single-pool rating trajectory.
- **WindowPartitionSummary**: Metadata describing the exact disjoint split computed for a slice: `computed_at`, `window`, `cutoff_played_at` / `cutoff_game_id` boundary markers (enabling exact drill-down parity), `overall_games`, `recent_games`, `baseline_games`, and analyzed-game coverage counts for each partition (`overall_analyzed`, `recent_analyzed`, `baseline_analyzed`).
- **MetricComparison**: Reusable statistical comparison structure capturing `overall`, `recent`, `baseline`, `delta`, `sample_overall`, `sample_recent`, `sample_baseline`, `min_sample_required`, `confidence` (`insufficient` | `low` | `moderate` | `high`), and `status` (`ok` | `insufficient_data` | `not_applicable`).
- **OpeningFamilyPerformance**: Per-color opening family record containing `color`, `family_key`, `family_name`, `eco_range`, `total_games`, `wins`, `draws`, `losses`, `overall_score_pct`, `recent_games`, `recent_score_pct`, `baseline_games`, `baseline_score_pct`, `delta_score_pct`, `confidence`, and `drilldown`.
- **KeySignal**: Structured deterministic insight record (shared by Overview UI and future AI Coach tools) containing `signal_id`, `category`, `direction` (`improvement` | `regression` | `persistent_pattern`), `confidence` (`low` | `moderate` | `high`), `headline`, `detail`, numeric evidence (`recent_value`, `baseline_value`, `delta`, `sample_recent`, `sample_baseline`), and `drilldown`.
- **GameDrilldownDescriptor**: Canonical filter contract bridging Overview metrics to the Games view: human-readable `label` (for the Game Rail active banner), `expected_count`, inherited slice parameters (`time_class`, `color`, `rated`, `window_slice` [`overall` | `recent` | `baseline`], snapshot boundary parameters), and evidence predicates (`opening_family`, `result`, `termination_category`, `analyzed_only`, `phase_present`, `conversion_bucket`, `defense_bucket`, `time_trouble_only`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001 (Archive-Scale Responsiveness)**: On a 5,000-game archive, loading Overview or switching any slice filter (`Time Control`, `Color`, `Rated`, `Recent Window`) returns complete Archive-Wide, Engine-Backed, and Key Signals data in under `1.0 second` (95th percentile).
- **SC-002 (Zero-Wait Archive Value)**: A player with `0` engine-analyzed games immediately sees 100% of Archive-Wide insights (overall score, single-pool rating trajectory, termination profile, and White/Black opening performance) plus an honest coverage prompt and working one-click `Analyze latest 50` trigger.
- **SC-003 (100% Disjoint Partition & Drill-Down Count Parity)**: Across all automated test fixtures and slice combinations, `recent_games + baseline_games == overall_games` with `0` overlapping games, and every Overview evidence link drills down to a Game Rail list whose total game count matches the clicked metric's displayed sample size `n` with `100%` exact parity.
- **SC-004 (Zero Low-Sample Misleading Claims)**: Across low-sample fixtures (`n_recent < 10` or `n_baseline < 10` for general metrics, `< 8` for conversion/defense, `< 6` for openings, or `< 30` time-trouble plies across `< 5` games), `0` directional improvement/regression claims or Key Signals are emitted, and `100%` of under-sampled comparisons explicitly display insufficient-data status and exact sample counts.
- **SC-005 (Zero Mixed-Pool Elo & Zero Daily Time-Trouble Leakage)**: Rating trajectory never plots points from more than one time control simultaneously (`0` mixed-pool charts), and Time-Trouble metrics exclude `100%` of Daily and clockless plies.
- **SC-006 (Editorial Craft & Responsive Verification)**: Visual inspection and automated browser verification confirm the two-tab (`Overview` | `Games`) Top Studio Bar, Warm Study Room editorial layout, tabular proportional numerals (zero monospace fonts), zero horizontal overflow at `1280px`, `768px`, and `375px`, zero console errors, and complete functionality with zero AI keys configured.

## Assumptions

- **Calendar Window Anchor**: Calendar-based windows (`Last 30 days`, `Last 90 days`) anchor to the current UTC timestamp (`now_utc - 30d` / `now_utc - 90d`) rather than the player's last game date, so "Last 30 days" always means the true trailing 30 calendar days; players returning after a break can switch to `Last 30 games` or `Last 50 games` with one click.
- **Default Landing Tab**: Once a Chess.com account is linked, **Overview** becomes the default landing tab (consistent with `docs/ROADMAP.md` designating Spec 003 as the primary landing experience), while clicking **Games** (or any drill-down) enters the Board-First Studio directly.
- **Same Partition Boundary Across Both Layers**: Engine-Backed metrics use the exact same `Recent` vs. `Prior Baseline` game partition boundary as Archive-Wide metrics (filtering to `analysis_status == "analyzed"` and `ply_count >= 1` within each half), rather than defining a separate "last 30 analyzed games" window. This keeps dates and game boundaries 100% coherent across the entire page and gives the player a clear reason to click `Analyze latest 50` when only the newest 20 games are analyzed.
- **Winning / Worse Position Thresholds**: Winning-position conversion uses `peak_win_prob >= 85.0` (~`+4.7` pawns or forced mate on Spec 002's win-probability curve) and defensive resilience uses `worst_win_prob <= 20.0` (~`-3.8` pawns or worse), computed directly from Spec 002's persisted game summaries without re-running Stockfish.
- **Opening Family Normalization Scope**: Canonical opening family grouping covers major standard ECO families (Sicilian, French, Caro-Kann, Italian, Ruy Lopez, Scotch, Vienna, Petrov, Scandinavian, London, Queen's Gambit Declined/Accepted, Slav, King's Indian, Queen's Indian, Nimzo-Indian, Grunfeld, English, Reti, Pirc/Modern, etc.) with deterministic fallback to the cleaned base opening name (before `:` or `,`), ECO code, or `"Unclassified Opening"`, ensuring identical grouping between Overview and drill-down.
- **Explicit Out of Scope for Spec 003**:
  - Interactive piece-dragging "what-if" variations, variation trees, per-game evaluation/clock charts, critical-moment stepper, and move-level ply deep-linking inside a game (deferred to **Spec 004**; Spec 003 drills down to the exact filtered set of supporting games in the Board-First Studio).
  - LLM-generated coaching prose, conversational Q&A, trend narratives, and offline model evaluation harness (deferred to **Spec 005**; Spec 003 provides the deterministic structured analytics & `KeySignal` contract that Spec 005's `query_player_patterns` tool will consume).
  - Spaced-repetition mistake drills, Lichess ingestion, multi-user authentication, and cloud deployment packaging (deferred to **Specs 006–008**).
