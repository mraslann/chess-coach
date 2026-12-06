# API Contract: On-Demand Local Position Evaluation

**Feature**: `004-interactive-game-workbench`  
**Router**: `backend/app/api/analysis.py`  
**Auth/Scoping**: Local single-user default (`get_local_user`), zero external AI keys required.

---

## `POST /api/analysis/evaluate-position`

Deterministically evaluates a chess position reached by replaying `moves_uci` from `root_fen` (preserving full move stack for threefold-repetition and fifty-move rules) using the local server-side Stockfish UCI engine (`ADR-005`, `ADR-011`).

### Request Body (`application/json`)

```json
{
  "root_fen": null,
  "moves_uci": ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"],
  "depth": 14,
  "multipv": 3
}
```

#### Validation Constraints (HTTP `422 Unprocessable Content` on failure)
- `root_fen`: optional valid chess FEN; when omitted or `null`, defaults to standard starting position. Must be syntactically valid and pass `board.is_valid()` (e.g., exactly one king per side, opponent not already in check).
- `moves_uci`: list of `0..600` UCI move strings (`max_length=600`). Each move must be legal in sequence on the evolving board and may not follow an automatic terminal position.
- `depth`: integer in `[8, 20]`, default `14`.
- `multipv`: integer in `[1, 5]`, default `3` (internally capped to `min(multipv, legal_moves_count)`).

### Success Response (`200 OK`, `application/json`)

#### Standard Non-Terminal Position
```json
{
  "fen": "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
  "side_to_move": "black",
  "eval_cp": 28,
  "eval_mate": null,
  "eval_win_prob_white": 52.57,
  "is_terminal": false,
  "terminal_reason": null,
  "engine_name": "Stockfish 17.1",
  "depth": 14,
  "top_pvs": [
    {
      "rank": 1,
      "move_uci": "a7a6",
      "move_san": "a6",
      "san_line": ["a6", "Ba4", "Nf6", "O-O", "Be7", "Re1", "b5", "Bb3"],
      "eval_cp": 28,
      "eval_mate": null,
      "eval_win_prob_white": 52.57
    }
  ]
}
```

#### Automatic Terminal Position (No UCI Search Invoked)
- Delivered checkmate (White mated Black):
  - `eval_cp: null`, `eval_mate: 0`, `eval_win_prob_white: 100.0`, `is_terminal: true`, `terminal_reason: "checkmate"`, `depth: 0`, `top_pvs: []`
- Delivered checkmate (Black mated White):
  - `eval_cp: null`, `eval_mate: 0`, `eval_win_prob_white: 0.0`, `is_terminal: true`, `terminal_reason: "checkmate"`, `depth: 0`, `top_pvs: []`
- Stalemate / insufficient material / fivefold repetition / 75-move rule:
  - `eval_cp: 0`, `eval_mate: null`, `eval_win_prob_white: 50.0`, `is_terminal: true`, `terminal_reason: "stalemate" | "insufficient_material" | "fivefold_repetition" | "seventyfive_moves"`, `depth: 0`, `top_pvs: []`

### Error Responses
- `422 Unprocessable Content`: Invalid FEN, illegal board state, illegal UCI move in sequence, move list > 600, or out-of-range `depth`/`multipv`. Returns structured JSON `{"detail": "..."}`.
- `503 Service Unavailable`: Local Stockfish engine unavailable, timed out (`<= 5000ms` default / `<= 8000ms` ceiling), or failed mid-search. Subprocess is cleanly terminated and respawned on subsequent requests.
- `499` / clean abort: If the HTTP client disconnects before the interactive lock grants execution, the server skips engine invocation immediately.
