# Quickstart & Verification Playbook: Spec 008 — Mistake-Replay Drills, "Quiz Me" Study & Verified Improvement Loop

**Feature Branch**: `008-mistake-drills-quiz-loop`

---

## 1. Apply Migration & Start Local Stack

```bash
# Inside worktree / backend environment:
cd backend
alembic upgrade head
# Verify revision is 0008_mistake_drills_loop (24 chars <= VARCHAR(32))
alembic current
```

Verify reversibility on live PostgreSQL 16 (Docker Compose `db` service):

```bash
alembic downgrade 0007_study_guides_tactics
alembic upgrade 0008_mistake_drills_loop
```

---

## 2. Backend Automated Verification

```bash
cd backend
# Run full pytest suite (including new Spec 008 harvester, SM-2, fair-tolerance grader,
# thread-safe sparring, real Stockfish 17.1 integration, impact stats & Postgres 16 tests)
pytest -v

# Linters & strict type checks
ruff check app tests
mypy app
```

---

## 3. Frontend Automated Verification

```bash
cd frontend
npm test -- --run
npx tsc --noEmit
npm run lint
npm run build
```

---

## 4. End-to-End & Visual Smoke Checks (Zero-Key Baseline)

Ensure the app works cleanly with **zero LLM API keys configured**:

1. **Games → "Quiz me" Mode**:
   - Open an analyzed game with `>= 2` serious mistakes and click **Quiz me**.
   - Confirm EvalBar, best-move arrow, engine lines, charts, and scoresheet moves at/beyond the active mistake are hidden.
   - Play an alternative strong move (`<= 4%` loss) → confirm **Solved** + visual arrows + plain-English caption.
   - On the next mistake, repeat the game blunder → confirm non-spoiler nudge (`That's the same move you played in the game`), zero leaked answer, then test **Hint** (brass ring on origin square) and **Reveal answer**.
2. **Train Tab (`?tab=train`) & Launchers**:
   - Click **Train** in the 52px Top Studio Bar (`Overview | Games | Study | Train`).
   - Confirm zero batch Stockfish runs during queue load (`< 500ms`), due drills load cleanly, category and theme filter pills work, and 2-move forced drills auto-play the opponent reply smoothly.
   - Click **Open in Games** on a resolved drill → confirm navigation to `?tab=games&game=<id>&ply=<N>` landing on the exact mistake move.
   - Open **Overview → Habits** and click **Practice** on a motif/endgame row → confirm `?tab=train&theme=<key>` opens pre-filtered.
   - Open a **Study** guide and click **Practice from your games** → confirm `?tab=train&theme=<key>` opens pre-filtered.
3. **"Play It Out vs. Engine" Sparring**:
   - On a resolved drill, click **Play it out vs. engine**.
   - Toggle `Match my level` vs. `Full strength`, play 2–8 moves (including a promotion if available), and confirm slip feedback, legal replies, and calm outcome (`Converted`, `Held`, or `Advantage slipped on move X`).
4. **Verified Improvement Loop**:
   - Confirm practiced themes with `< 10` post-drill analyzed games show `Collecting live games (X/10)` with zero fake delta or "Verified improvement" badge.
   - Confirm practiced themes with `>= 10` before and after games show exact percentages, sample counts, and calibrated confidence.
5. **Mobile `375px` & Unlink Cascade**:
   - Verify `375×812` viewport has zero horizontal overflow across all 4 Top Studio Bar tabs (`Overview | Games | Study | Train`) and `Train` board workspace.
   - Verify unlinking the account deletes 100% of `training_drills` and `training_attempts` with zero orphan rows.
