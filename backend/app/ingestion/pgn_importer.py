"""Deterministic multi-game manual PGN / OTB importer (Spec 012)."""

from __future__ import annotations

import hashlib
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import chess
import chess.pgn

from app.analytics.openings import resolve_opening_family
from app.ingestion.base import ParsedGame, ParsedPly
from app.ingestion.pgn_parser import (
    _compute_time_spent,
    parse_clock_comment,
    parse_increment_seconds,
)
from app.models import utc_now

MAX_PGN_UPLOAD_BYTES = 512 * 1024  # 512 KB
MAX_GAMES_PER_PGN_UPLOAD = 50
MAX_PLIES_PER_UPLOADED_GAME = 500

PlayerSideMode = Literal["auto", "white", "black"]
ManualTimeClass = Literal["bullet", "blitz", "rapid", "daily"]


@dataclass(frozen=True)
class ManualPgnBatchResult:
    games: list[ParsedGame] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    skipped_variants: int = 0


def _parse_elo(raw: str | None) -> int | None:
    cleaned = (raw or "").strip()
    if not cleaned or cleaned in ("?", "-"):
        return None
    try:
        val = int(cleaned)
        return val if 0 <= val <= 4000 else None
    except ValueError:
        return None


def _parse_pgn_date(headers: chess.pgn.Headers, fallback: datetime) -> datetime:
    date_raw = (headers.get("UTCDate") or headers.get("Date") or "").strip()
    time_raw = (headers.get("UTCTime") or headers.get("StartTime") or "").strip()
    if date_raw and "?" not in date_raw:
        if time_raw and "?" not in time_raw:
            for fmt in ("%Y.%m.%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                try:
                    return datetime.strptime(f"{date_raw} {time_raw}", fmt).replace(tzinfo=UTC)
                except ValueError:
                    pass
        for fmt in ("%Y.%m.%d", "%Y-%m-%d"):
            try:
                return datetime.strptime(date_raw, fmt).replace(tzinfo=UTC)
            except ValueError:
                pass
    return fallback


def _infer_manual_time_class(
    time_control: str,
    default_time_class: ManualTimeClass,
) -> ManualTimeClass:
    tc = (time_control or "").strip()
    if not tc or tc in ("-", "?"):
        return default_time_class
    if "/" in tc:
        return "daily"
    base_str = tc.split("+", 1)[0].strip()
    try:
        base_sec = int(float(base_str))
    except ValueError:
        return default_time_class
    inc = parse_increment_seconds(tc)
    estimated = base_sec + 40.0 * inc
    if estimated < 180:
        return "bullet"
    if estimated < 600:
        return "blitz"
    return "rapid"


def _resolve_result_and_termination(
    pgn_result: str,
    raw_termination: str,
    player_color: Literal["white", "black"],
) -> tuple[Literal["win", "loss", "draw"], str]:
    res = (pgn_result or "").strip()
    if res == "1-0":
        player_result: Literal["win", "loss", "draw"] = (
            "win" if player_color == "white" else "loss"
        )
    elif res == "0-1":
        player_result = "win" if player_color == "black" else "loss"
    else:
        player_result = "draw"

    term_lower = (raw_termination or "").strip().lower()
    if player_result == "win":
        return "win", "win"
    if player_result == "draw":
        if "stalemate" in term_lower:
            return "draw", "stalemate"
        if "repetition" in term_lower:
            return "draw", "repetition"
        if "insufficient" in term_lower:
            return "draw", "insufficient"
        if "50" in term_lower:
            return "draw", "50move"
        return "draw", "agreed"

    if "time" in term_lower or "forfeit" in term_lower:
        return "loss", "timeout"
    if "resign" in term_lower:
        return "loss", "resigned"
    if "mate" in term_lower or "checkmate" in term_lower:
        return "loss", "checkmated"
    if "abandon" in term_lower:
        return "loss", "abandoned"
    return "loss", "resigned"


def _resolve_player_color(
    *,
    mode: PlayerSideMode,
    white_name: str,
    black_name: str,
    match_names: Sequence[str],
) -> Literal["white", "black"] | None:
    if mode == "white":
        return "white"
    if mode == "black":
        return "black"

    candidates = [n.strip().lower() for n in match_names if n and n.strip()]
    if not candidates:
        return None
    w_low = white_name.strip().lower()
    b_low = black_name.strip().lower()
    w_hit = any(c == w_low for c in candidates)
    b_hit = any(c == b_low for c in candidates)
    if w_hit and not b_hit:
        return "white"
    if b_hit and not w_hit:
        return "black"
    return None


def parse_manual_pgn_batch(
    raw_pgn: str,
    *,
    player_side_mode: PlayerSideMode = "auto",
    match_names: Sequence[str] = (),
    default_time_class: ManualTimeClass = "rapid",
    rated: bool = False,
    fallback_played_at: datetime | None = None,
) -> ManualPgnBatchResult:
    """Parse 1..50 standard chess games from raw PGN text with OTB-friendly defaults."""
    text = (raw_pgn or "").strip()
    if not text:
        return ManualPgnBatchResult(errors=["Paste or upload at least one PGN game."])
    if len(text.encode("utf-8")) > MAX_PGN_UPLOAD_BYTES:
        return ManualPgnBatchResult(
            errors=["PGN upload exceeds the 512 KB size limit. Split into smaller files."]
        )

    base_ts = fallback_played_at or utc_now()
    stream = io.StringIO(text)
    games: list[ParsedGame] = []
    errors: list[str] = []
    skipped_variants = 0
    seen_fingerprints: set[str] = set()

    game_index = 0
    while True:
        try:
            pgn_game = chess.pgn.read_game(stream)
        except Exception as exc:
            errors.append(f"Game #{game_index + 1}: unable to read PGN ({exc}).")
            break
        if pgn_game is None:
            break

        game_index += 1
        if game_index > MAX_GAMES_PER_PGN_UPLOAD:
            errors.append(
                f"Upload limit reached: at most {MAX_GAMES_PER_PGN_UPLOAD} games per upload."
            )
            break

        headers = pgn_game.headers
        if not dict(headers) and not pgn_game.variations:
            continue

        variant = (headers.get("Variant") or "Standard").strip().lower()
        if variant not in ("", "standard", "chess"):
            skipped_variants += 1
            continue

        if pgn_game.errors:
            errors.append(f"Game #{game_index}: malformed PGN ({pgn_game.errors[0]}).")
            continue

        white_name = (headers.get("White") or "White").strip()[:100] or "White"
        black_name = (headers.get("Black") or "Black").strip()[:100] or "Black"
        player_color = _resolve_player_color(
            mode=player_side_mode,
            white_name=white_name,
            black_name=black_name,
            match_names=match_names,
        )
        if player_color is None:
            errors.append(
                f"Game #{game_index} ({white_name} vs {black_name}): could not auto-detect "
                "which side you played. Choose White or Black, or enter your player name."
            )
            continue

        fen_header = (headers.get("FEN") or "").strip()
        if fen_header:
            try:
                board = chess.Board(fen_header)
            except ValueError as exc:
                errors.append(f"Game #{game_index}: invalid starting FEN ({exc}).")
                continue
        else:
            board = pgn_game.board()
        if not board.is_valid():
            errors.append(f"Game #{game_index}: starting board position is invalid.")
            continue
        normalized_fen = board.fen()
        initial_fen: str | None = None if normalized_fen == chess.STARTING_FEN else normalized_fen

        time_control = (headers.get("TimeControl") or "").strip()[:64]
        if time_control in ("?", "-"):
            time_control = ""
        time_class = _infer_manual_time_class(time_control, default_time_class)
        increment_sec = parse_increment_seconds(time_control)

        plies: list[ParsedPly] = []
        clocks_by_ply: dict[int, float | None] = {}
        node: chess.pgn.GameNode = pgn_game
        ply_number = 0
        move_error: str | None = None
        while node.variations:
            if ply_number >= MAX_PLIES_PER_UPLOADED_GAME:
                move_error = (
                    f"Game #{game_index}: exceeds maximum of {MAX_PLIES_PER_UPLOADED_GAME} moves."
                )
                break
            next_node = node.variations[0]
            move = next_node.move
            if move not in board.legal_moves:
                move_error = (
                    f"Game #{game_index}: illegal move {move.uci()} at move {ply_number + 1}."
                )
                break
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

        if move_error:
            errors.append(move_error)
            continue
        if not plies:
            errors.append(f"Game #{game_index}: contains no chess moves.")
            continue

        played_at = _parse_pgn_date(headers, base_ts)
        pgn_result = (headers.get("Result") or "*").strip()
        if pgn_result == "*" and board.is_checkmate():
            pgn_result = "0-1" if board.turn == chess.WHITE else "1-0"
        player_result, termination = _resolve_result_and_termination(
            pgn_result=pgn_result,
            raw_termination=headers.get("Termination") or "",
            player_color=player_color,
        )

        eco_code = (headers.get("ECO") or "").strip()[:16] or None
        opening_name = (headers.get("Opening") or "").strip()[:255] or None
        opening_family_key, _ = resolve_opening_family(opening_name, eco_code)

        uci_sig = " ".join(p.uci for p in plies)
        fp_src = (
            f"{white_name.lower()}|{black_name.lower()}|{played_at.date().isoformat()}|"
            f"{pgn_result}|{initial_fen or ''}|{uci_sig}"
        )
        fingerprint = f"pgn:{hashlib.sha256(fp_src.encode('utf-8')).hexdigest()[:24]}"
        if fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)

        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
        canonical_pgn = pgn_game.accept(exporter)

        games.append(
            ParsedGame(
                platform="pgn",
                external_game_id=fingerprint,
                external_url="",
                played_at=played_at,
                started_at=None,
                time_class=time_class,
                time_control=time_control,
                rated=rated,
                rules="chess",
                initial_fen=initial_fen,
                player_color=player_color,
                white_username=white_name,
                white_rating=_parse_elo(headers.get("WhiteElo")),
                black_username=black_name,
                black_rating=_parse_elo(headers.get("BlackElo")),
                player_result=player_result,
                termination=termination,
                eco_code=eco_code,
                opening_name=opening_name,
                opening_family_key=opening_family_key,
                ply_count=len(plies),
                pgn=canonical_pgn,
                plies=plies,
            )
        )

    if not games and not errors and skipped_variants == 0:
        errors.append("No valid PGN games were found in the submitted text.")

    return ManualPgnBatchResult(games=games, errors=errors, skipped_variants=skipped_variants)
