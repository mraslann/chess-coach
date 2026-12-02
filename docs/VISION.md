# Chess Coach — Product Vision

## Core Purpose
Chess Coach is a personalized chess improvement workbench that connects to a player's online games and turns raw game history into **honest, evidence-backed insight**—helping the player understand *why* they lose rating points, spot how their recent play is shifting relative to their baseline, and receive concrete, actionable coaching suggestions grounded in chess-engine truth.

## Target Audience
- **v1 (Personal First):** Built first for a single **~1500 Elo Chess.com** player (strong intermediate: past 1-move blunders, actively working on 2–4 move tactical oversights, opening-to-middlegame transitions, endgame conversion, time trouble, and recurring decision habits).
- **Future Extensibility:** Architecture, data model, and ingestion interfaces leave a clean path to support Lichess accounts, multiple players, and broader serious adult improvers (1000–2000 Elo) without rewriting the core.

## Product Wedge & Differentiation
The market already has plenty of single-game review tools (Chess.com, Chessdock, Chessalyz) and raw stat dashboards (Aimchess, ChessMonitor). Chess Coach differentiates on three pillars:

1. **Player Overview + Overall vs. Recent Trends (The Primary Wedge):**
   - Compare *All-Time / Baseline* performance against *Recent Play* (e.g., last 30 games or last 30 days) across openings, colors, time controls, game phases (opening/middlegame/endgame), winning-position conversion, defensive resilience, and clock management.
   - Surface statistically real patterns with explicit sample sizes and confidence indicators—never drawing strong conclusions from 2–3 noisy games.
   - Link every trend directly to the concrete games and positions behind it.
2. **Engine-Grounded, Actionable Coaching Suggestions:**
   - Translate deterministic Stockfish + structural/statistical findings into plain, rating-calibrated coaching advice and interactive Q&A.
   - Every tactical claim or "what if I played X?" follow-up is verified by live engine tools rather than LLM guesswork.
3. **Calm, Serious Craft:**
   - Designed like a focused chess workbook (closer to Lichess/Linear than a gamified Duolingo clone): restrained visual identity, clear hierarchy, high signal-to-noise ratio, and zero vanity metrics.

## Explicit Non-Goals for v1
- **No live-game assistance** or browser overlays (strictly post-game analysis).
- **No generic multi-million puzzle bank** or pre-authored beginner video courses.
- **No social features, leaderboards, streaks, or gamification loops.**
- **No multi-tenant SaaS billing/auth overhead** in v1 (though schema stays `user_id`-scoped).
- **No premature LLM fine-tuning** (evaluate prompting + deterministic tools first).

## Design Principles
- **Restrained visual identity:** Thoughtful typography, warm/neutral surfaces, subtle semantic accents, no gratuitous gradients or decorative dashboard clutter.
- **Board-first clarity when inspecting games:** Smooth `chessground` interaction, clean variation navigation, eval context, and clock visualization without overwhelming the screen.
- **Honest states everywhere:** Explicit loading, sync progress, empty, low-sample-size, and error states treated as core UX.
