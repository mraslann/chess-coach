"""Deterministic python-chess parser for Lichess NDJSON game objects (Spec 012)."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

import chess
import chess.pgn

from app.analytics.openings import resolve_opening_family
from app.ingestion.base import ParsedGame, ParsedPly, sanitize_lichess_web_url
from app.ingestion.pgn_parser import (
    ParseOutcome,
    _compute_time_spent,
    parse_clock_comment,
    parse_increment_seconds,
)

_SPEED_TO_TIME_CLASS: dict[str, str] = {
    "ultrabullet": "bullet",
    "bullet": "bullet",
    "blitz": "blitz",
    "rapid": "rapid",
    "classical": "rapid",
    "correspondence": "daily",
}

_DRAW_STATUSES = frozenset({"draw", "stalemate", "insufficientMaterialClaim"})


def _ms_to_utc(raw_ms: Any) -> datetime | None:
    if isinstance(raw_ms, int | float) and raw_ms > 0:
        return datetime.fromtimestamp(float(raw_ms) / 1000.0, tz=UTC)
    return None


def _parse_int(raw: Any) -> int | None:
    try:
        val = int(raw)
        return val if val >= 0 else None
    except (TypeError, ValueError):
        return None


def _format_lichess_time_control(raw_game: dict[str, Any]) -> str:
    clock = raw_game.get("clock")
    if isinstance(clock, dict):
        initial = _parse_int(clock.get("initial"))
        increment = _parse_int(clock.get("increment"))
        if initial is not None:
            return f"{initial}+{increment or 0}" if increment else str(initial)
    days_per_turn = _parse_int(raw_game.get("daysPerTurn"))
    if days_per_turn is not None and days_per_turn > 0:
        return f"1/{days_per_turn * 86400}"
    return ""


def _resolve_lichess_termination(status_str: str, player_result: str) -> str:
    s = (status_str or "").strip().lower()
    if s == "mate":
        return "win" if player_result == "win" else "checkmated"
    if s == "resign":
        return "win" if player_result == "win" else "resigned"
    if s in ("outoftime", "timeout"):
        return "win" if player_result == "win" else "timeout"
    if s == "stalemate":
        return "stalemate"
    if s in ("draw", "insufficientmaterialclaim"):
        return "agreed"
    if s == "cheat":
        return "win" if player_result == "win" else "lose"
    if s in ("noStart", "nostart", "aborted"):
        return "abandoned"
    return "win" if player_result == "win" else ("agreed" if player_result == "draw" else "lose")


def parse_lichess_game(
    raw_game: dict[str, Any],
    *,
    normalized_username: str,
) -> ParseOutcome:
    """Parse one Lichess NDJSON game record into a canonical `ParsedGame`."""
    variant = str(raw_game.get("variant") or "standard").strip().lower()
    if variant != "standard":
        return ParseOutcome(status="skipped_variant", reason=f"Non-standard variant: {variant}")

    status_str = str(raw_game.get("status") or "").strip().lower()
    if status_str in ("aborted", "nostart", "started", "created"):
        return ParseOutcome(
            status="skipped_variant",
            reason=f"Unfinished/aborted game: {status_str}",
        )

    game_id = str(raw_game.get("id") or "").strip()
    if not game_id:
        return ParseOutcome(status="failed", reason="Missing Lichess game id.")

    players = raw_game.get("players")
    if not isinstance(players, dict):
        return ParseOutcome(status="failed", reason="Missing players object.")

    white_obj = players.get("white") if isinstance(players.get("white"), dict) else {}
    black_obj = players.get("black") if isinstance(players.get("black"), dict) else {}
    white_user = white_obj.get("user") if isinstance(white_obj.get("user"), dict) else {}
    black_user = black_obj.get("user") if isinstance(black_obj.get("user"), dict) else {}

    white_username = str(
        white_user.get("name") or white_user.get("id") or "Anonymous"
    ).strip()[:100]
    black_username = str(
        black_user.get("name") or black_user.get("id") or "Anonymous"
    ).strip()[:100]

    target = normalized_username.strip().lower()
    if white_username.lower() == target or str(white_user.get("id") or "").lower() == target:
        player_color = "white"
    elif black_username.lower() == target or str(black_user.get("id") or "").lower() == target:
        player_color = "black"
    else:
        return ParseOutcome(
            status="failed",
            reason=f"Neither player ({white_username!r}, {black_username!r}) matches {target!r}.",
        )

    winner = str(raw_game.get("winner") or "").strip().lower()
    if winner in ("white", "black"):
        player_result = "win" if winner == player_color else "loss"
    else:
        player_result = "draw"

    termination = _resolve_lichess_termination(status_str, player_result)

    speed = str(raw_game.get("speed") or raw_game.get("perf") or "rapid").strip().lower()
    time_class = _SPEED_TO_TIME_CLASS.get(speed, "rapid")
    time_control = _format_lichess_time_control(raw_game)[:64]
    increment_sec = parse_increment_seconds(time_control)
    rated = bool(raw_game.get("rated", True))

    started_at = _ms_to_utc(raw_game.get("createdAt"))
    played_at = _ms_to_utc(raw_game.get("lastMoveAt")) or started_at
    if played_at is None:
        return ParseOutcome(status="failed", reason="Missing Lichess game timestamp.")

    raw_pgn = raw_game.get("pgn")
    raw_moves = str(raw_game.get("moves") or "").strip()
    initial_fen_raw = str(raw_game.get("initialFen") or "").strip()

    opening_obj = raw_game.get("opening") if isinstance(raw_game.get("opening"), dict) else {}
    eco_code = str(opening_obj.get("eco") or "").strip()[:16] or None
    opening_name = str(opening_obj.get("name") or "").strip()[:255] or None
    opening_family_key, _ = resolve_opening_family(opening_name, eco_code)

    # Prefer full PGN (contains [%clk ...] comments); fall back to `moves` SAN string if omitted
    plies: list[ParsedPly] = []
    clocks_by_ply: dict[int, float | None] = {}
    initial_fen: str | None = None

    if isinstance(raw_pgn, str) and raw_pgn.strip():
        try:
            pgn_game = chess.pgn.read_game(io.StringIO(raw_pgn))
        except Exception as exc:
            return ParseOutcome(status="failed", reason=f"Lichess PGN read error: {exc}")
        if pgn_game is None:
            return ParseOutcome(status="failed", reason="Unparseable Lichess PGN.")

        candidate_fen = (pgn_game.headers.get("FEN") or "").strip() or (
            initial_fen_raw if initial_fen_raw and initial_fen_raw != "startpos" else ""
        )
        if candidate_fen:
            try:
                board = chess.Board(candidate_fen)
            except ValueError as exc:
                return ParseOutcome(status="failed", reason=f"Invalid starting FEN: {exc}")
        else:
            board = pgn_game.board()
        normalized_fen = board.fen()
        initial_fen = None if normalized_fen == chess.STARTING_FEN else normalized_fen

        node: chess.pgn.GameNode = pgn_game
        ply_number = 0
        while node.variations:
            next_node = node.variations[0]
            move = next_node.move
            if move not in board.legal_moves:
                return ParseOutcome(
                    status="failed", reason=f"Illegal move {move.uci()} at ply {ply_number + 1}."
                )
            ply_number += 1
            side = "white" if board.turn == chess.WHITE else "black"
            san = board.san(move)
            uci = move.uci()
            board.push(move)

            clk = parse_clock_comment(next_node.comment)
            if clk is None:
                fallback_clk = next_node.clock()
                if fallback_clk is not None and fallback_clk >= 0.0:
                    clk = round(float(fallback_clk), 3)
            clocks_by_ply[ply_number] = clk
            time_spent = _compute_time_spent(
                time_class=time_class,
                ply_number=ply_number,
                clocks_by_ply=clocks_by_ply,
                clock_remaining=clk,
                increment_sec=increment_sec,
            )
            plies.append(
                ParsedPly(
                    ply_number=ply_number,
                    side_to_move=side,
                    san=san,
                    uci=uci,
                    fen=board.fen(),
                    clock_remaining_sec=clk,
                    time_spent_sec=time_spent,
                )
            )
            node = next_node
        pgn_text = raw_pgn
    else:
        if initial_fen_raw and initial_fen_raw != "startpos":
            try:
                board = chess.Board(initial_fen_raw)
            except ValueError as exc:
                return ParseOutcome(status="failed", reason=f"Invalid starting FEN: {exc}")
        else:
            board = chess.Board()
        normalized_fen = board.fen()
        initial_fen = None if normalized_fen == chess.STARTING_FEN else normalized_fen

        raw_clocks = raw_game.get("clocks") if isinstance(raw_game.get("clocks"), list) else []
        tokens = raw_moves.split() if raw_moves else []
        for idx, san_tok in enumerate(tokens, start=1):
            try:
                move = board.parse_san(san_tok)
            except ValueError:
                return ParseOutcome(
                    status="failed", reason=f"Illegal SAN move {san_tok!r} at ply {idx}."
                )
            side = "white" if board.turn == chess.WHITE else "black"
            san = board.san(move)
            uci = move.uci()
            board.push(move)

            clk: float | None = None
            if idx - 1 < len(raw_clocks) and isinstance(raw_clocks[idx - 1], int | float):
                clk = round(float(raw_clocks[idx - 1]) / 100.0, 3)
            clocks_by_ply[idx] = clk
            time_spent = _compute_time_spent(
                time_class=time_class,
                ply_number=idx,
                clocks_by_ply=clocks_by_ply,
                clock_remaining=clk,
                increment_sec=increment_sec,
            )
            plies.append(
                ParsedPly(
                    ply_number=idx,
                    side_to_move=side,
                    san=san,
                    uci=uci,
                    fen=board.fen(),
                    clock_remaining_sec=clk,
                    time_spent_sec=time_spent,
                )
            )
        # Reconstruct minimal valid PGN text for storage
        exporter = chess.pgn.Game.from_board(board)
        exporter.headers["White"] = white_username
        exporter.headers["Black"] = black_username
        exporter.headers["Site"] = f"https://lichess.org/{game_id}"
        pgn_text = str(exporter)

    external_url = sanitize_lichess_web_url(f"https://lichess.org/{game_id}") or ""
    return ParseOutcome(
        status="ok",
        game=ParsedGame(
            platform="lichess",
            external_game_id=game_id,
            external_url=external_url,
            played_at=played_at,
            started_at=started_at,
            time_class=time_class,
            time_control=time_control,
            rated=rated,
            rules="chess",
            initial_fen=initial_fen,
            player_color=player_color,
            white_username=white_username,
            white_rating=_parse_int(white_obj.get("rating")),
            black_username=black_username,
            black_rating=_parse_int(black_obj.get("rating")),
            player_result=player_result,
            termination=termination,
            eco_code=eco_code,
            opening_name=opening_name,
            opening_family_key=opening_family_key,
            ply_count=len(plies),
            pgn=pgn_text,
            plies=plies,
        ),
    )
