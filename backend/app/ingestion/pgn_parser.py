"""100% deterministic python-chess parser for Chess.com game objects."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import unquote, urlparse

import chess
import chess.pgn

from app.analytics.openings import resolve_opening_family
from app.ingestion.base import ParsedGame, ParsedPly, sanitize_chesscom_web_url

KNOWN_LOSS_CODES = frozenset({"checkmated", "resigned", "timeout", "abandoned", "lose"})
KNOWN_DRAW_CODES = frozenset(
    {"agreed", "stalemate", "repetition", "insufficient", "50move", "timevsinsufficient"}
)
VALID_TIME_CLASSES = frozenset({"bullet", "blitz", "rapid", "daily"})

_CLK_RE = re.compile(r"\[%clk\s+(?:(\d+):)?(\d{1,2}):(\d{1,2}(?:\.\d+)?)\]")
_ECO_CODE_RE = re.compile(r"^[A-Ea-e]\d{2}$")
_SLUG_MOVE_TOKEN_RE = re.compile(r"^\d+\.+")
_MOVETEXT_MOVE_PREFIX_RE = re.compile(r"^(?:\d+)?\.+")
_NAG_RE = re.compile(r"\$\d+")
_ANNOTATION_RE = re.compile(r"[!?]+")
_BRACE_COMMENT_RE = re.compile(r"\{[^}]*\}")
_LINE_COMMENT_RE = re.compile(r";[^\n]*")
_RAV_RE = re.compile(r"\([^()]*\)")
_SAN_TOKEN_RE = re.compile(
    r"^([NBKRQ]?[a-h]?[1-8]?x?[a-h][1-8](?:=?[NBRQ])?|O-O-O|O-O|0-0-0|0-0)[+#]?$"
)
_RESULT_TOKENS = frozenset({"1-0", "0-1", "1/2-1/2", "*"})
_PGN_HEADER_TAG_RE = re.compile(r'\[([A-Za-z0-9_]+)\s+"([^"]*)"\]')
_MAX_LIVE_GAME_DURATION_SEC = 86400.0  # 24h sanity cap for live games


def extract_pgn_started_at(
    pgn_prefix: str | None,
    played_at: datetime,
    *,
    time_class: str | None = None,
) -> datetime | None:
    """Fast header-prefix regex extraction of UTC start timestamp validated against `played_at`.

    Handles UTC midnight rollover (e.g. game started 23:55 UTC, ended 00:10 UTC next day)
    and rejects implausible durations (< 0s or > 24h for live games).
    """
    if not pgn_prefix or (time_class and time_class.strip().lower() == "daily"):
        return None

    headers: dict[str, str] = {}
    for match in _PGN_HEADER_TAG_RE.finditer(pgn_prefix[:1024]):
        key, val = match.group(1), match.group(2).strip()
        if key not in headers:
            headers[key] = val

    time_val = headers.get("StartTime") or headers.get("UTCTime") or ""
    date_val = headers.get("UTCDate") or headers.get("Date") or headers.get("EndDate") or ""
    if not time_val or "?" in time_val or not date_val or "?" in date_val:
        return None

    try:
        candidate = datetime.strptime(f"{date_val} {time_val}", "%Y.%m.%d %H:%M:%S").replace(
            tzinfo=UTC
        )
    except ValueError:
        return None

    played_utc = (
        played_at.replace(tzinfo=UTC)
        if played_at.tzinfo is None
        else played_at.astimezone(UTC)
    )

    # Midnight rollover: if StartTime on EndDate/UTCDate falls after played_at, try previous UTC day
    if candidate > played_utc:
        rolled = candidate - timedelta(days=1)
        delta_rolled = (played_utc - rolled).total_seconds()
        if 0.0 <= delta_rolled <= _MAX_LIVE_GAME_DURATION_SEC:
            return rolled
        return None

    delta_sec = (played_utc - candidate).total_seconds()
    if 0.0 <= delta_sec <= _MAX_LIVE_GAME_DURATION_SEC:
        return candidate
    return None


def _find_unrecognized_movetext_tokens(raw_pgn: str) -> list[str]:
    """Detect corrupt/unrecognized tokens that python-chess silently skips."""
    lines: list[str] = []
    in_movetext = False
    for line in raw_pgn.splitlines():
        stripped = line.strip()
        if not in_movetext and (
            not stripped or (stripped.startswith("[") and stripped.endswith("]"))
        ):
            continue
        in_movetext = True
        lines.append(line)

    movetext = "\n".join(lines)
    if not movetext.strip():
        return []

    movetext = _BRACE_COMMENT_RE.sub(" ", movetext)
    movetext = _LINE_COMMENT_RE.sub(" ", movetext)
    while "(" in movetext and ")" in movetext:
        collapsed = _RAV_RE.sub(" ", movetext)
        if collapsed == movetext:
            break
        movetext = collapsed

    bad_tokens: list[str] = []
    for tok in movetext.split():
        if tok in _RESULT_TOKENS or tok == "e.p.":
            continue
        if (
            _MOVETEXT_MOVE_PREFIX_RE.fullmatch(tok)
            or _NAG_RE.fullmatch(tok)
            or _ANNOTATION_RE.fullmatch(tok)
        ):
            continue
        candidate = _MOVETEXT_MOVE_PREFIX_RE.sub("", tok).rstrip("!?")
        if not candidate or candidate in _RESULT_TOKENS or _SAN_TOKEN_RE.fullmatch(candidate):
            continue
        bad_tokens.append(tok)
    return bad_tokens


@dataclass(frozen=True)
class ParseOutcome:
    status: Literal["ok", "skipped_variant", "failed"]
    game: ParsedGame | None = None
    reason: str | None = None


def parse_increment_seconds(time_control: str) -> float:
    """Parse increment seconds from '<base>+<increment>' strings; defaults to 0.0."""
    tc = (time_control or "").strip()
    if not tc or "/" in tc or "+" not in tc:
        return 0.0
    _, inc_part = tc.split("+", 1)
    try:
        inc = float(inc_part.strip())
        return inc if inc >= 0.0 else 0.0
    except ValueError:
        return 0.0


def parse_clock_comment(comment: str) -> float | None:
    """Parse [%clk H:MM:SS(.d)] (including >24h daily clocks) to seconds."""
    if not comment:
        return None
    match = _CLK_RE.search(comment)
    if not match:
        return None
    hours_str, minutes_str, seconds_str = match.groups()
    hours = int(hours_str) if hours_str is not None else 0
    minutes = int(minutes_str)
    seconds = float(seconds_str)
    total = hours * 3600.0 + minutes * 60.0 + seconds
    if total < 0.0:
        return None
    return round(total, 3)


def _parse_pgn_utc_timestamp(
    headers: chess.pgn.Headers, date_key: str, time_key: str
) -> datetime | None:
    date_val = (headers.get(date_key) or "").strip()
    time_val = (headers.get(time_key) or "").strip()
    if not date_val or "?" in date_val:
        return None
    if not time_val or "?" in time_val:
        time_val = "00:00:00"
    try:
        dt = datetime.strptime(f"{date_val} {time_val}", "%Y.%m.%d %H:%M:%S")
        return dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _extract_played_at(raw_game: dict[str, Any], headers: chess.pgn.Headers) -> datetime | None:
    end_time = raw_game.get("end_time")
    if isinstance(end_time, (int, float)) and end_time > 0:
        return datetime.fromtimestamp(float(end_time), tz=UTC)

    for date_key, time_key in (
        ("EndDate", "EndTime"),
        ("UTCDate", "UTCTime"),
        ("Date", "StartTime"),
    ):
        dt = _parse_pgn_utc_timestamp(headers, date_key, time_key)
        if dt is not None:
            return dt
    return None


def _extract_opening_from_url(url_or_slug: str | None) -> str | None:
    if not url_or_slug:
        return None
    raw = url_or_slug.strip()
    if not raw:
        return None

    parsed = urlparse(raw)
    path = parsed.path if parsed.scheme else raw
    slug = path.split("/openings/", 1)[1] if "/openings/" in path else path.rsplit("/", 1)[-1]

    slug = unquote(slug).strip("/")
    if not slug or _ECO_CODE_RE.match(slug):
        return None

    tokens = slug.split("-")
    name_tokens: list[str] = []
    for token in tokens:
        if not token:
            continue
        if _SLUG_MOVE_TOKEN_RE.match(token):
            break
        name_tokens.append(token)

    name = " ".join(name_tokens).strip()
    return name or None


def _extract_eco_and_opening(
    raw_game: dict[str, Any], headers: chess.pgn.Headers
) -> tuple[str | None, str | None]:
    eco_code: str | None = None
    header_eco = (headers.get("ECO") or "").strip()
    if header_eco and header_eco != "?":
        eco_code = header_eco.upper()

    raw_eco = (raw_game.get("eco") or "").strip() if isinstance(raw_game.get("eco"), str) else ""
    if not eco_code and _ECO_CODE_RE.match(raw_eco):
        eco_code = raw_eco.upper()

    opening_name: str | None = None
    header_opening = (headers.get("Opening") or "").strip()
    if header_opening and header_opening != "?":
        opening_name = header_opening
    else:
        eco_url = (headers.get("ECOUrl") or "").strip() or raw_eco
        opening_name = _extract_opening_from_url(eco_url)

    if eco_code is not None:
        eco_code = eco_code[:16]
    if opening_name is not None:
        opening_name = opening_name[:255]

    return eco_code, opening_name


def _resolve_result_and_termination(
    *,
    player_color: str,
    player_raw_result: str,
    opponent_raw_result: str,
    pgn_result_header: str,
) -> tuple[str, str]:
    p_code = player_raw_result.strip().lower()
    o_code = opponent_raw_result.strip().lower()
    pgn_res = pgn_result_header.strip()

    if p_code == "win":
        termination = o_code if o_code in KNOWN_LOSS_CODES else "unknown"
        return "win", termination

    if p_code in KNOWN_LOSS_CODES:
        return "loss", p_code

    if p_code in KNOWN_DRAW_CODES:
        return "draw", p_code

    # Unknown or future result code: fall back safely to PGN Result header
    if pgn_res == "1-0":
        player_result = "win" if player_color == "white" else "loss"
    elif pgn_res == "0-1":
        player_result = "win" if player_color == "black" else "loss"
    elif pgn_res == "1/2-1/2":
        player_result = "draw"
    elif o_code == "win":
        player_result = "loss"
    elif o_code in KNOWN_LOSS_CODES:
        player_result = "win"
    else:
        player_result = "draw"

    if player_result == "win" and o_code in KNOWN_LOSS_CODES:
        return "win", o_code
    if player_result == "draw" and o_code in KNOWN_DRAW_CODES:
        return "draw", o_code
    return player_result, "unknown"


def _parse_rating(value: Any) -> int | None:
    if value is None:
        return None
    try:
        rating = int(value)
        return rating if rating >= 0 else None
    except (TypeError, ValueError):
        return None


def _infer_time_class(raw_game: dict[str, Any], time_control: str) -> str:
    tc_class = str(raw_game.get("time_class") or "").strip().lower()
    if tc_class in VALID_TIME_CLASSES:
        return tc_class
    if "/" in time_control:
        return "daily"
    return "rapid"


def _compute_time_spent(
    *,
    time_class: str,
    ply_number: int,
    clocks_by_ply: dict[int, float | None],
    clock_remaining: float | None,
    increment_sec: float,
) -> float | None:
    """Compute elapsed move time per FR-009 (None for daily, plies 1-2, or missing/large delta)."""
    if time_class == "daily" or ply_number <= 2 or clock_remaining is None:
        return None
    prev_clk = clocks_by_ply.get(ply_number - 2)
    if prev_clk is None:
        return None
    raw_delta = round(prev_clk + increment_sec - clock_remaining, 6)
    if raw_delta >= 0.0:
        return round(raw_delta, 3)
    if raw_delta >= -1.0:
        return 0.0
    return None


def parse_chesscom_game(
    raw_game: dict[str, Any],
    *,
    normalized_username: str,
    platform: str = "chesscom",
) -> ParseOutcome:
    """Deterministically parse a single Chess.com PubAPI game dict into canonical ParsedGame."""
    rules = str(raw_game.get("rules") or "chess").strip().lower()
    if rules != "chess":
        return ParseOutcome(status="skipped_variant", reason=f"Non-standard variant: {rules}")

    uuid_val = str(raw_game.get("uuid") or "").strip()
    url_val = str(raw_game.get("url") or "").strip()
    external_game_id = uuid_val or url_val
    if not external_game_id:
        return ParseOutcome(status="failed", reason="Missing uuid and url identifiers.")
    external_url = sanitize_chesscom_web_url(url_val) or ""

    white_info = raw_game.get("white") if isinstance(raw_game.get("white"), dict) else {}
    black_info = raw_game.get("black") if isinstance(raw_game.get("black"), dict) else {}
    white_username = str(white_info.get("username") or "").strip()
    black_username = str(black_info.get("username") or "").strip()

    target = normalized_username.strip().lower()
    if white_username.lower() == target:
        player_color = "white"
        player_side = white_info
        opponent_side = black_info
    elif black_username.lower() == target:
        player_color = "black"
        player_side = black_info
        opponent_side = white_info
    else:
        return ParseOutcome(
            status="failed",
            reason=f"Neither player ({white_username!r}, {black_username!r}) matches {target!r}.",
        )

    raw_pgn = raw_game.get("pgn")
    if not isinstance(raw_pgn, str) or not raw_pgn.strip():
        return ParseOutcome(status="failed", reason="Missing or empty PGN.")

    bad_tokens = _find_unrecognized_movetext_tokens(raw_pgn)
    if bad_tokens:
        return ParseOutcome(
            status="failed",
            reason=f"Malformed PGN movetext token(s): {', '.join(bad_tokens[:3])}",
        )

    # Inspect JSON initial_setup so custom starting FEN works even if PGN omitted [FEN]
    raw_initial_setup = str(raw_game.get("initial_setup") or "").strip()
    pgn_input = raw_pgn
    if raw_initial_setup and "[FEN " not in raw_pgn:
        try:
            setup_board = chess.Board(raw_initial_setup)
        except ValueError as exc:
            return ParseOutcome(status="failed", reason=f"Invalid initial_setup FEN: {exc}")
        if setup_board.fen() != chess.STARTING_FEN:
            stripped_pgn = raw_pgn.lstrip()
            separator = "\n" if stripped_pgn.startswith("[") else "\n\n"
            pgn_input = f'[SetUp "1"]\n[FEN "{setup_board.fen()}"]{separator}{stripped_pgn}'

    try:
        pgn_game = chess.pgn.read_game(io.StringIO(pgn_input))
    except Exception as exc:
        return ParseOutcome(status="failed", reason=f"PGN read error: {exc}")

    if pgn_game is None:
        return ParseOutcome(status="failed", reason="Unparseable PGN.")

    if pgn_game.errors:
        return ParseOutcome(status="failed", reason=f"Malformed PGN: {pgn_game.errors[0]}")

    headers = pgn_game.headers
    if not dict(headers) and not pgn_game.variations:
        return ParseOutcome(status="failed", reason="Malformed PGN with no headers or moves.")

    # Normalize custom starting FEN, preferring the PGN [FEN] that read_game parsed against
    candidate_fen = (headers.get("FEN") or "").strip() or raw_initial_setup
    if candidate_fen:
        try:
            board = chess.Board(candidate_fen)
        except ValueError as exc:
            return ParseOutcome(status="failed", reason=f"Invalid starting FEN: {exc}")
    else:
        board = pgn_game.board()
    normalized_fen = board.fen()
    initial_fen: str | None = None if normalized_fen == chess.STARTING_FEN else normalized_fen

    played_at = _extract_played_at(raw_game, headers)
    if played_at is None:
        return ParseOutcome(status="failed", reason="Missing valid completion timestamp.")

    time_control = str(raw_game.get("time_control") or headers.get("TimeControl") or "").strip()[
        :64
    ]
    time_class = _infer_time_class(raw_game, time_control)
    started_at = extract_pgn_started_at(raw_pgn, played_at, time_class=time_class)
    increment_sec = parse_increment_seconds(time_control)
    rated = bool(raw_game.get("rated", True))

    player_result, termination = _resolve_result_and_termination(
        player_color=player_color,
        player_raw_result=str(player_side.get("result") or ""),
        opponent_raw_result=str(opponent_side.get("result") or ""),
        pgn_result_header=str(headers.get("Result") or ""),
    )

    eco_code, opening_name = _extract_eco_and_opening(raw_game, headers)
    opening_family_key, _ = resolve_opening_family(opening_name, eco_code)

    plies: list[ParsedPly] = []
    clocks_by_ply: dict[int, float | None] = {}
    node: chess.pgn.GameNode = pgn_game
    ply_number = 0

    while node.variations:
        next_node = node.variations[0]
        move = next_node.move
        if move not in board.legal_moves:
            return ParseOutcome(
                status="failed",
                reason=f"Illegal move {move.uci()} at ply {ply_number + 1}.",
            )

        ply_number += 1
        side_to_move = "white" if board.turn == chess.WHITE else "black"
        san = board.san(move)
        uci = move.uci()
        board.push(move)
        fen_after = board.fen()

        clock_remaining = parse_clock_comment(next_node.comment)
        if clock_remaining is None:
            fallback_clk = next_node.clock()
            if fallback_clk is not None and fallback_clk >= 0.0:
                clock_remaining = round(float(fallback_clk), 3)

        clocks_by_ply[ply_number] = clock_remaining
        time_spent = _compute_time_spent(
            time_class=time_class,
            ply_number=ply_number,
            clocks_by_ply=clocks_by_ply,
            clock_remaining=clock_remaining,
            increment_sec=increment_sec,
        )

        plies.append(
            ParsedPly(
                ply_number=ply_number,
                side_to_move=side_to_move,
                san=san,
                uci=uci,
                fen=fen_after,
                clock_remaining_sec=clock_remaining,
                time_spent_sec=time_spent,
            )
        )
        node = next_node

    parsed_game = ParsedGame(
        platform=platform,
        external_game_id=external_game_id,
        external_url=external_url,
        played_at=played_at,
        time_class=time_class,
        time_control=time_control,
        rated=rated,
        rules="chess",
        initial_fen=initial_fen,
        player_color=player_color,
        white_username=white_username[:100],
        white_rating=_parse_rating(white_info.get("rating")),
        black_username=black_username[:100],
        black_rating=_parse_rating(black_info.get("rating")),
        player_result=player_result,
        termination=termination,
        eco_code=eco_code,
        opening_name=opening_name,
        opening_family_key=opening_family_key,
        ply_count=len(plies),
        pgn=raw_pgn,
        plies=plies,
        started_at=started_at,
    )
    return ParseOutcome(status="ok", game=parsed_game)
