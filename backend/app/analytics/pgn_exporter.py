"""Annotated PGN serializer for exporting analyzed and unanalyzed games (Spec 014)."""

from __future__ import annotations

import io
import re
from typing import Final

import chess
import chess.pgn

from app.models import Game, GamePly

_NAG_BY_CLASSIFICATION: Final[dict[str, int]] = {
    "blunder": chess.pgn.NAG_BLUNDER,  # $4 (??)
    "mistake": chess.pgn.NAG_MISTAKE,  # $2 (?)
    "inaccuracy": chess.pgn.NAG_DUBIOUS_MOVE,  # $6 (?!)
    "missed_opportunity": chess.pgn.NAG_MISTAKE,  # $2 (?)
}

_FILENAME_CLEAN_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _sanitize_slug(raw: str | None, fallback: str) -> str:
    if not raw:
        return fallback
    cleaned = _FILENAME_CLEAN_RE.sub("-", raw.strip()).strip("-_")
    return cleaned[:32] if cleaned else fallback


def build_export_filename(game: Game) -> str:
    """Return a strict ASCII header-safe `.pgn` filename for Content-Disposition."""
    white = _sanitize_slug(game.white_username, "white")
    black = _sanitize_slug(game.black_username, "black")
    date_part = game.played_at.strftime("%Y-%m-%d") if game.played_at else "game"
    return f"{white}-vs-{black}-{date_part}.pgn"


def _resolve_pgn_result(game: Game) -> str:
    result = (game.player_result or "").strip().lower()
    if result == "draw":
        return "1/2-1/2"
    if result == "win":
        return "1-0" if game.player_color == "white" else "0-1"
    if result == "loss":
        return "0-1" if game.player_color == "white" else "1-0"
    return "*"


def _format_eval_tag(eval_cp: int | None, eval_mate: int | None) -> str | None:
    if eval_mate is not None:
        if eval_mate == 0:
            return None
        return f"[%eval #{eval_mate}]"
    if eval_cp is not None:
        return f"[%eval {eval_cp / 100.0:.2f}]"
    return None


def _build_ply_comment(ply: GamePly) -> str | None:
    parts: list[str] = []
    eval_tag = _format_eval_tag(ply.eval_cp, ply.eval_mate)
    if eval_tag:
        parts.append(eval_tag)

    cls = (ply.classification or "").strip().lower()
    best_san = (ply.best_move_san or "").strip()
    if (
        cls in ("inaccuracy", "mistake", "blunder", "missed_opportunity")
        and best_san
        and best_san != ply.san
    ):
        if cls == "missed_opportunity":
            parts.append(f"Missed opportunity; best was {best_san}.")
        else:
            parts.append(f"Best was {best_san}.")

    return " ".join(parts) if parts else None


def _platform_site_label(game: Game) -> str:
    if game.external_url and game.external_url.startswith(("https://", "http://")):
        return game.external_url
    if game.platform == "chesscom":
        return "Chess.com"
    if game.platform == "lichess":
        return "Lichess"
    return "Chess Study Room"


def export_annotated_pgn(game: Game, *, include_annotations: bool = True) -> str:
    """Build a clean, standards-compliant PGN string with optional Stockfish annotations."""
    ordered_plies = sorted(game.plies, key=lambda p: p.ply_number)

    # Fallback if plies were somehow unavailable: return raw stored PGN cleanly
    if not ordered_plies:
        raw = (game.pgn or "").strip()
        if raw:
            return raw + "\n"

    pgn_game = chess.pgn.Game()

    # Standard Seven Tag Roster + useful metadata
    event_label = f"{game.time_class.capitalize()} Game" if game.time_class else "Chess Game"
    pgn_game.headers["Event"] = event_label
    pgn_game.headers["Site"] = _platform_site_label(game)
    pgn_game.headers["Date"] = (
        game.played_at.strftime("%Y.%m.%d") if game.played_at else "????.??.??"
    )
    pgn_game.headers["Round"] = "-"
    pgn_game.headers["White"] = game.white_username or "White"
    pgn_game.headers["Black"] = game.black_username or "Black"
    pgn_game.headers["Result"] = _resolve_pgn_result(game)

    if game.white_rating is not None:
        pgn_game.headers["WhiteElo"] = str(game.white_rating)
    if game.black_rating is not None:
        pgn_game.headers["BlackElo"] = str(game.black_rating)
    if game.time_control:
        pgn_game.headers["TimeControl"] = game.time_control
    if game.eco_code:
        pgn_game.headers["ECO"] = game.eco_code
    if game.opening_name:
        pgn_game.headers["Opening"] = game.opening_name
    if game.termination:
        pgn_game.headers["Termination"] = game.termination

    start_fen = (game.initial_fen or "").strip()
    if start_fen and start_fen != chess.STARTING_FEN:
        try:
            board = chess.Board(start_fen)
            pgn_game.setup(board)
        except ValueError:
            board = chess.Board()
    else:
        board = chess.Board()

    has_any_annotation = False
    node: chess.pgn.GameNode = pgn_game

    for ply in ordered_plies:
        try:
            move = chess.Move.from_uci(ply.uci.strip().lower())
            if move not in board.legal_moves:
                move = board.parse_san(ply.san)
        except ValueError:
            try:
                move = board.parse_san(ply.san)
            except ValueError:
                break

        board.push(move)
        node = node.add_variation(move)

        if include_annotations:
            cls = (ply.classification or "").strip().lower()
            nag = _NAG_BY_CLASSIFICATION.get(cls)
            if nag is not None:
                node.nags.add(nag)
                has_any_annotation = True
            comment = _build_ply_comment(ply)
            if comment:
                node.comment = comment
                has_any_annotation = True

    if include_annotations and has_any_annotation:
        pgn_game.headers["Annotator"] = "Chess Study Room (Stockfish)"

    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    rendered = pgn_game.accept(exporter).strip()

    # Validate clean output even for empty move lists
    if not rendered:
        raw = (game.pgn or "").strip()
        if raw:
            buf = io.StringIO(raw)
            parsed = chess.pgn.read_game(buf)
            if parsed is not None:
                return parsed.accept(exporter).strip() + "\n"
    return rendered + "\n"
