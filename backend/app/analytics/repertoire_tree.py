"""Personal transposition-aware Opening Repertoire Tree & Recurring Deviation Finder (Spec 013).

Uses a slice-versioned in-memory LRU index (`_SLICE_INDEX_CACHE`) keyed by
`(user_id, color, platform, time_class, rated, recency, total_games, max_game_id, analyzed_games)`
so stepping move-by-move through the opening tree is an O(1) sub-millisecond lookup after the
initial slice scan, and automatically invalidating whenever games are synced, deleted, or
analyzed.
"""

from __future__ import annotations

import hashlib
import threading
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

import chess
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.analytics.partitioning import ensure_utc
from app.models import Game, GamePly, RepertoireDrillProgress, utc_now
from app.schemas import (
    PlatformFilter,
    RatedScope,
    RepertoireDrillCompleteResponse,
    RepertoireDrillLine,
    RepertoireDrillModeLiteral,
    RepertoireDrillProgressStatusLiteral,
    RepertoireDrillResponse,
    RepertoireDrillSavedSummary,
    RepertoireDrillStep,
    RepertoireHistoryStep,
    RepertoireLeakItem,
    RepertoireMoveStat,
    RepertoirePositionRead,
    RepertoireRecencyFilter,
    RepertoireSampleGame,
    RepertoireTreeResponse,
    TimeClassFilter,
)
from app.training.explainer import explain_correct_move
from app.training.scheduler import compute_sm2_update

MAX_REPERTOIRE_PLY = 24  # 12 full moves per side
LEAK_SCAN_MAX_PLY = 20  # 10 full moves per side
LEAK_MIN_GAMES = 3
LEAK_MIN_ANALYZED_GAMES = 2
LEAK_MIN_AVG_WP_LOSS = 8.0
LEAK_MIN_MISTAKE_RATE_PCT = 50.0
MAX_SAMPLE_GAMES = 8
MAX_RECURRING_LEAKS = 5
_MAX_CACHED_SLICES = 16

MISTAKE_CLASSIFICATIONS = frozenset(
    {"inaccuracy", "mistake", "blunder", "missed_opportunity"}
)


def normalize_fen_key(fen: str) -> str:
    """Return transposition-invariant 4-field FEN key (board, turn, castling, ep)."""
    parts = fen.strip().split()
    return " ".join(parts[:4]) if len(parts) >= 4 else fen.strip()


START_FEN_KEY = normalize_fen_key(chess.STARTING_FEN)


class InvalidRepertoirePathError(ValueError):
    """Raised when a caller passes an illegal or over-long UCI move sequence."""


def _eval_to_player_cp(
    *,
    eval_cp: int | None,
    eval_mate: int | None,
    player_color: Literal["white", "black"],
) -> float | None:
    """Convert White-POV cp/mate into capped player-POV centipawns."""
    raw: float | None = None
    if eval_mate is not None:
        raw = 1000.0 if eval_mate > 0 else -1000.0
    elif eval_cp is not None:
        raw = float(max(-1000, min(1000, eval_cp)))
    if raw is None:
        return None
    return raw if player_color == "white" else -raw


@dataclass
class _MoveAgg:
    uci: str
    san: str
    games: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    analyzed_games: int = 0
    eval_cp_sum: float = 0.0
    eval_cp_count: int = 0
    wp_loss_sum: float = 0.0
    wp_loss_count: int = 0
    mistake_count: int = 0
    best_move_counter: Counter[str] = field(default_factory=Counter)


_SampleGameTuple = tuple[
    int,
    str,
    datetime,
    str,
    str,
    int | None,
    Literal["win", "loss", "draw"],
    str | None,
    int,
]


@dataclass
class _PosAgg:
    games: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    opening_counter: Counter[tuple[str | None, str | None]] = field(default_factory=Counter)
    moves: dict[str, _MoveAgg] = field(default_factory=dict)
    sample_games: list[_SampleGameTuple] = field(default_factory=list)


@dataclass
class _LeakAgg:
    fen_key: str
    played_uci: str
    played_san: str
    ply_number: int
    path_uci: list[str]
    path_san: list[str]
    games: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    analyzed_games: int = 0
    wp_loss_sum: float = 0.0
    mistake_count: int = 0
    best_move_counter: Counter[str] = field(default_factory=Counter)
    opening_counter: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class _RepertoireSliceIndex:
    total_matching_games: int
    positions: dict[str, _PosAgg]
    recurring_leaks: list[RepertoireLeakItem]


_CACHE_LOCK = threading.Lock()
_SLICE_INDEX_CACHE: OrderedDict[tuple[object, ...], _RepertoireSliceIndex] = OrderedDict()


def clear_repertoire_cache() -> None:
    """Clear the in-memory repertoire slice cache (helpful for tests)."""
    with _CACHE_LOCK:
        _SLICE_INDEX_CACHE.clear()


def parse_repertoire_path(
    moves_uci: list[str],
) -> tuple[chess.Board, list[RepertoireHistoryStep]]:
    """Validate and apply 0..MAX_REPERTOIRE_PLY UCI moves from the standard starting position."""
    if len(moves_uci) > MAX_REPERTOIRE_PLY:
        raise InvalidRepertoirePathError(
            f"Opening tree depth is capped at {MAX_REPERTOIRE_PLY} half-moves."
        )
    board = chess.Board()
    history: list[RepertoireHistoryStep] = []
    for idx, raw_uci in enumerate(moves_uci, start=1):
        cleaned = raw_uci.strip().lower()
        if not cleaned:
            continue
        try:
            move = chess.Move.from_uci(cleaned)
        except ValueError as exc:
            raise InvalidRepertoirePathError(f"Invalid move format '{cleaned}'.") from exc
        if move not in board.legal_moves:
            raise InvalidRepertoirePathError(f"Illegal move '{cleaned}' at ply {idx}.")
        san = board.san(move)
        board.push(move)
        history.append(RepertoireHistoryStep(ply=idx, san=san, uci=cleaned))
    return board, history


def _build_slice_index(
    db: Session,
    *,
    color: Literal["white", "black"],
    slice_filters: list[object],
) -> _RepertoireSliceIndex:
    games_rows = db.execute(
        select(
            Game.id,
            Game.platform,
            Game.played_at,
            Game.time_class,
            Game.player_result,
            Game.white_username,
            Game.black_username,
            Game.white_rating,
            Game.black_rating,
            Game.eco_code,
            Game.opening_name,
        )
        .where(*slice_filters)  # type: ignore[arg-type]
        .order_by(Game.played_at.desc(), Game.id.desc())
    ).all()

    total_matching_games = len(games_rows)
    if total_matching_games == 0:
        return _RepertoireSliceIndex(
            total_matching_games=0,
            positions={},
            recurring_leaks=[],
        )

    plies_stmt = (
        select(
            GamePly.game_id,
            GamePly.ply_number,
            GamePly.side_to_move,
            GamePly.san,
            GamePly.uci,
            GamePly.fen,
            GamePly.eval_cp,
            GamePly.eval_mate,
            GamePly.win_prob_loss,
            GamePly.classification,
            GamePly.best_move_san,
        )
        .select_from(GamePly)
        .join(Game, GamePly.game_id == Game.id)
        .where(*slice_filters, GamePly.ply_number <= MAX_REPERTOIRE_PLY)  # type: ignore[arg-type]
        .order_by(GamePly.game_id.asc(), GamePly.ply_number.asc())
    )
    ply_rows = db.execute(plies_stmt).all()

    plies_by_game: dict[int, list[tuple[object, ...]]] = defaultdict(list)
    for pr in ply_rows:
        plies_by_game[int(pr[0])].append(tuple(pr))

    positions: dict[str, _PosAgg] = {}
    leak_aggs: dict[tuple[str, str], _LeakAgg] = {}

    for g in games_rows:
        gid = int(g[0])
        g_plies = plies_by_game.get(gid, [])
        res = str(g[4])
        is_win = res == "win"
        is_loss = res == "loss"
        opp_name = str(g[6]) if color == "white" else str(g[5])
        opp_rating = g[8] if color == "white" else g[7]
        opp_rating_int = int(opp_rating) if opp_rating is not None else None
        g_played_at = ensure_utc(g[2])
        g_platform = str(g[1])
        g_time_class = str(g[3])
        g_opening_name = str(g[10]) if g[10] else None
        g_eco = str(g[9]) if g[9] else None
        g_result_lit: Literal["win", "loss", "draw"] = (
            "win" if is_win else ("loss" if is_loss else "draw")
        )

        prev_key = START_FEN_KEY
        seen_in_game: set[str] = set()
        path_uci: list[str] = []
        path_san: list[str] = []

        for p in g_plies:
            ply_num = int(p[1])  # type: ignore[arg-type]
            p_side = str(p[2])
            p_san = str(p[3])
            p_uci = str(p[4])
            p_fen_raw = str(p[5])
            fen_parts = p_fen_raw.split(" ", 4)
            p_fen_key = (
                f"{fen_parts[0]} {fen_parts[1]} {fen_parts[2]} {fen_parts[3]}"
                if len(fen_parts) >= 4
                else normalize_fen_key(p_fen_raw)
            )
            eval_cp = p[6]
            eval_mate = p[7]
            wp_loss = p[8]
            cls = p[9]
            best_san = p[10]

            # Record position & move transition from prev_key -> p_uci (dedup repetitions per game)
            if prev_key not in seen_in_game:
                seen_in_game.add(prev_key)
                pos_agg = positions.get(prev_key)
                if pos_agg is None:
                    pos_agg = _PosAgg()
                    positions[prev_key] = pos_agg
                pos_agg.games += 1
                if is_win:
                    pos_agg.wins += 1
                elif is_loss:
                    pos_agg.losses += 1
                else:
                    pos_agg.draws += 1
                if g_opening_name or g_eco:
                    pos_agg.opening_counter[(g_opening_name, g_eco)] += 1
                if len(pos_agg.sample_games) < MAX_SAMPLE_GAMES:
                    pos_agg.sample_games.append(
                        (
                            gid,
                            g_platform,
                            g_played_at,
                            g_time_class,
                            opp_name,
                            opp_rating_int,
                            g_result_lit,
                            g_opening_name,
                            ply_num - 1,
                        )
                    )

                m_agg = pos_agg.moves.get(p_uci)
                if m_agg is None:
                    m_agg = _MoveAgg(uci=p_uci, san=p_san)
                    pos_agg.moves[p_uci] = m_agg
                m_agg.games += 1
                if is_win:
                    m_agg.wins += 1
                elif is_loss:
                    m_agg.losses += 1
                else:
                    m_agg.draws += 1

                ev_cp = _eval_to_player_cp(
                    eval_cp=eval_cp,  # type: ignore[arg-type]
                    eval_mate=eval_mate,  # type: ignore[arg-type]
                    player_color=color,
                )
                if ev_cp is not None:
                    m_agg.eval_cp_sum += ev_cp
                    m_agg.eval_cp_count += 1
                if wp_loss is not None:
                    m_agg.analyzed_games += 1
                    m_agg.wp_loss_sum += float(wp_loss)  # type: ignore[arg-type]
                    m_agg.wp_loss_count += 1
                    if cls in MISTAKE_CLASSIFICATIONS:
                        m_agg.mistake_count += 1
                    if best_san and str(best_san) != p_san:
                        m_agg.best_move_counter[str(best_san)] += 1

            # Accumulate recurring leak stats on player's own opening moves
            if ply_num <= LEAK_SCAN_MAX_PLY and p_side == color:
                leak_key = (prev_key, p_uci)
                l_agg = leak_aggs.get(leak_key)
                if l_agg is None:
                    l_agg = _LeakAgg(
                        fen_key=prev_key,
                        played_uci=p_uci,
                        played_san=p_san,
                        ply_number=ply_num,
                        path_uci=list(path_uci),
                        path_san=list(path_san),
                    )
                    leak_aggs[leak_key] = l_agg
                l_agg.games += 1
                if is_win:
                    l_agg.wins += 1
                elif is_loss:
                    l_agg.losses += 1
                else:
                    l_agg.draws += 1
                if g_opening_name:
                    l_agg.opening_counter[g_opening_name] += 1
                if wp_loss is not None:
                    l_agg.analyzed_games += 1
                    l_agg.wp_loss_sum += float(wp_loss)  # type: ignore[arg-type]
                    if cls in MISTAKE_CLASSIFICATIONS:
                        l_agg.mistake_count += 1
                    if best_san and str(best_san) != p_san:
                        l_agg.best_move_counter[str(best_san)] += 1

            path_uci.append(p_uci)
            path_san.append(p_san)
            prev_key = p_fen_key

        # Record terminal position after last scanned ply (if unseen in this game)
        if prev_key not in seen_in_game:
            pos_agg = positions.get(prev_key)
            if pos_agg is None:
                pos_agg = _PosAgg()
                positions[prev_key] = pos_agg
            pos_agg.games += 1
            if is_win:
                pos_agg.wins += 1
            elif is_loss:
                pos_agg.losses += 1
            else:
                pos_agg.draws += 1
            if g_opening_name or g_eco:
                pos_agg.opening_counter[(g_opening_name, g_eco)] += 1
            if len(pos_agg.sample_games) < MAX_SAMPLE_GAMES:
                pos_agg.sample_games.append(
                    (
                        gid,
                        g_platform,
                        g_played_at,
                        g_time_class,
                        opp_name,
                        opp_rating_int,
                        g_result_lit,
                        g_opening_name,
                        len(g_plies),
                    )
                )

    # Pre-rank top recurring leaks once per slice
    leak_candidates: list[tuple[float, RepertoireLeakItem]] = []
    for agg in leak_aggs.values():
        if agg.games < LEAK_MIN_GAMES or agg.analyzed_games < LEAK_MIN_ANALYZED_GAMES:
            continue
        avg_loss = agg.wp_loss_sum / agg.analyzed_games
        mistake_rate = (agg.mistake_count / agg.analyzed_games) * 100.0
        if avg_loss < LEAK_MIN_AVG_WP_LOSS and mistake_rate < LEAK_MIN_MISTAKE_RATE_PCT:
            continue
        recommended = (
            agg.best_move_counter.most_common(1)[0][0] if agg.best_move_counter else None
        )
        score = round(((agg.wins + 0.5 * agg.draws) / agg.games) * 100.0, 1)
        opening_name = (
            agg.opening_counter.most_common(1)[0][0] if agg.opening_counter else None
        )
        severity = agg.games * max(avg_loss, 1.0)
        leak_candidates.append(
            (
                severity,
                RepertoireLeakItem(
                    path_uci=agg.path_uci,
                    path_san=agg.path_san,
                    ply_number=agg.ply_number,
                    played_san=agg.played_san,
                    played_uci=agg.played_uci,
                    recommended_san=recommended,
                    games=agg.games,
                    analyzed_games=agg.analyzed_games,
                    avg_win_prob_loss=round(avg_loss, 1),
                    mistake_rate_pct=round(mistake_rate, 1),
                    score_pct=score,
                    opening_name=opening_name,
                ),
            )
        )

    leak_candidates.sort(key=lambda item: (-item[0], item[1].ply_number, item[1].played_uci))
    recurring_leaks = [item for _, item in leak_candidates[:MAX_RECURRING_LEAKS]]

    return _RepertoireSliceIndex(
        total_matching_games=total_matching_games,
        positions=positions,
        recurring_leaks=recurring_leaks,
    )


def get_repertoire_tree(
    db: Session,
    *,
    user_id: int,
    color: Literal["white", "black"] = "white",
    moves_uci: list[str] | None = None,
    platform: PlatformFilter = "all",
    time_class: TimeClassFilter = "all",
    rated: RatedScope = "rated_only",
    recency: RepertoireRecencyFilter = "all",
    now: datetime | None = None,
) -> RepertoireTreeResponse:
    """Compute transposition-aware personal opening tree and recurring opening leaks."""
    board, history = parse_repertoire_path(moves_uci or [])
    target_fen = board.fen()
    target_key = normalize_fen_key(target_fen)
    target_turn: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"
    is_player_turn = target_turn == color

    current_time = now or utc_now()
    slice_filters: list[object] = [
        Game.user_id == user_id,
        Game.player_color == color,
        Game.initial_fen.is_(None),
    ]
    if platform != "all":
        slice_filters.append(Game.platform == platform)
    if time_class != "all":
        slice_filters.append(Game.time_class == time_class)
    if rated == "rated_only":
        slice_filters.append(Game.rated.is_(True))
    if recency == "last_30_days":
        slice_filters.append(Game.played_at >= current_time - timedelta(days=30))
    elif recency == "last_90_days":
        slice_filters.append(Game.played_at >= current_time - timedelta(days=90))

    # Fast 1-row fingerprint to validate/reuse cached opening tree index in O(1)
    fp = db.execute(
        select(
            func.count(Game.id).label("cnt"),
            func.max(Game.id).label("max_id"),
            func.sum(case((Game.analysis_status == "analyzed", 1), else_=0)).label("an_cnt"),
        ).where(*slice_filters)  # type: ignore[arg-type]
    ).one()

    total_cnt = int(fp.cnt or 0)
    if total_cnt == 0:
        return RepertoireTreeResponse(
            color=color,
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency=recency,
            total_matching_games=0,
            position=RepertoirePositionRead(
                fen=target_fen,
                turn=target_turn,
                is_player_turn=is_player_turn,
                ply=len(history),
                move_history=history,
            ),
        )

    bind = db.get_bind()
    db_url_key = str(getattr(bind, "url", ""))
    cache_key = (
        db_url_key,
        user_id,
        color,
        platform,
        time_class,
        rated,
        recency,
        total_cnt,
        int(fp.max_id or 0),
        int(fp.an_cnt or 0),
    )

    slice_index: _RepertoireSliceIndex | None = None
    with _CACHE_LOCK:
        cached = _SLICE_INDEX_CACHE.get(cache_key)
        if cached is not None:
            _SLICE_INDEX_CACHE.move_to_end(cache_key)
            slice_index = cached

    if slice_index is None:
        slice_index = _build_slice_index(db, color=color, slice_filters=slice_filters)
        with _CACHE_LOCK:
            _SLICE_INDEX_CACHE[cache_key] = slice_index
            _SLICE_INDEX_CACHE.move_to_end(cache_key)
            while len(_SLICE_INDEX_CACHE) > _MAX_CACHED_SLICES:
                _SLICE_INDEX_CACHE.popitem(last=False)

    pos_agg = slice_index.positions.get(target_key)
    if pos_agg is None:
        return RepertoireTreeResponse(
            color=color,
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency=recency,
            total_matching_games=slice_index.total_matching_games,
            position=RepertoirePositionRead(
                fen=target_fen,
                turn=target_turn,
                is_player_turn=is_player_turn,
                ply=len(history),
                move_history=history,
            ),
            moves=[],
            recurring_leaks=slice_index.recurring_leaks,
            sample_games=[],
        )

    top_opening_name: str | None = None
    top_eco_code: str | None = None
    if history and pos_agg.opening_counter:
        top_opening_name, top_eco_code = pos_agg.opening_counter.most_common(1)[0][0]

    pos_score_pct = (
        round(((pos_agg.wins + 0.5 * pos_agg.draws) / pos_agg.games) * 100.0, 1)
        if pos_agg.games > 0
        else None
    )

    total_move_plays = sum(m.games for m in pos_agg.moves.values())
    moves_out: list[RepertoireMoveStat] = []
    for m_agg in sorted(pos_agg.moves.values(), key=lambda m: (-m.games, m.uci)):
        score = round(((m_agg.wins + 0.5 * m_agg.draws) / m_agg.games) * 100.0, 1)
        share = round((m_agg.games / total_move_plays) * 100.0, 1) if total_move_plays > 0 else 0.0
        avg_cp = (
            round(m_agg.eval_cp_sum / m_agg.eval_cp_count, 1)
            if m_agg.eval_cp_count > 0
            else None
        )
        avg_wp_loss = (
            round(m_agg.wp_loss_sum / m_agg.wp_loss_count, 1)
            if m_agg.wp_loss_count > 0
            else None
        )
        mistake_rate = (
            round((m_agg.mistake_count / m_agg.analyzed_games) * 100.0, 1)
            if m_agg.analyzed_games > 0
            else None
        )
        best_alt = (
            m_agg.best_move_counter.most_common(1)[0][0]
            if m_agg.best_move_counter
            else None
        )
        is_leak = bool(
            is_player_turn
            and m_agg.games >= LEAK_MIN_GAMES
            and m_agg.analyzed_games >= LEAK_MIN_ANALYZED_GAMES
            and (
                (avg_wp_loss is not None and avg_wp_loss >= LEAK_MIN_AVG_WP_LOSS)
                or (mistake_rate is not None and mistake_rate >= LEAK_MIN_MISTAKE_RATE_PCT)
            )
        )
        moves_out.append(
            RepertoireMoveStat(
                san=m_agg.san,
                uci=m_agg.uci,
                games=m_agg.games,
                share_pct=share,
                wins=m_agg.wins,
                draws=m_agg.draws,
                losses=m_agg.losses,
                score_pct=score,
                analyzed_games=m_agg.analyzed_games,
                avg_eval_cp_player=avg_cp,
                avg_win_prob_loss=avg_wp_loss,
                mistake_rate_pct=mistake_rate,
                best_move_san=best_alt,
                is_leak=is_leak,
            )
        )

    return RepertoireTreeResponse(
        color=color,
        platform=platform,
        time_class=time_class,
        rated=rated,
        recency=recency,
        total_matching_games=slice_index.total_matching_games,
        position=RepertoirePositionRead(
            fen=target_fen,
            turn=target_turn,
            is_player_turn=is_player_turn,
            ply=len(history),
            move_history=history,
            opening_name=top_opening_name,
            eco_code=top_eco_code,
            games_reaching_position=pos_agg.games,
            wins=pos_agg.wins,
            draws=pos_agg.draws,
            losses=pos_agg.losses,
            score_pct=pos_score_pct,
        ),
        moves=moves_out,
        recurring_leaks=slice_index.recurring_leaks,
        sample_games=[
            RepertoireSampleGame(
                game_id=sg[0],
                platform=sg[1],
                played_at=sg[2],
                time_class=sg[3],
                opponent_username=sg[4],
                opponent_rating=sg[5],
                player_result=sg[6],
                opening_name=sg[7],
                ply_at_position=sg[8],
            )
            for sg in pos_agg.sample_games
        ],
    )


def _get_or_build_slice_index(
    db: Session,
    *,
    user_id: int,
    color: Literal["white", "black"],
    platform: PlatformFilter = "all",
    time_class: TimeClassFilter = "all",
    rated: RatedScope = "rated_only",
    recency: RepertoireRecencyFilter = "all",
    now: datetime | None = None,
) -> _RepertoireSliceIndex | None:
    current_time = now or utc_now()
    slice_filters: list[object] = [
        Game.user_id == user_id,
        Game.player_color == color,
        Game.initial_fen.is_(None),
    ]
    if platform != "all":
        slice_filters.append(Game.platform == platform)
    if time_class != "all":
        slice_filters.append(Game.time_class == time_class)
    if rated == "rated_only":
        slice_filters.append(Game.rated.is_(True))
    if recency == "last_30_days":
        slice_filters.append(Game.played_at >= current_time - timedelta(days=30))
    elif recency == "last_90_days":
        slice_filters.append(Game.played_at >= current_time - timedelta(days=90))

    fp = db.execute(
        select(
            func.count(Game.id).label("cnt"),
            func.max(Game.id).label("max_id"),
            func.sum(case((Game.analysis_status == "analyzed", 1), else_=0)).label("an_cnt"),
        ).where(*slice_filters)  # type: ignore[arg-type]
    ).one()

    total_cnt = int(fp.cnt or 0)
    if total_cnt == 0:
        return None

    bind = db.get_bind()
    db_url_key = str(getattr(bind, "url", ""))
    cache_key = (
        db_url_key,
        user_id,
        color,
        platform,
        time_class,
        rated,
        recency,
        total_cnt,
        int(fp.max_id or 0),
        int(fp.an_cnt or 0),
    )

    with _CACHE_LOCK:
        cached = _SLICE_INDEX_CACHE.get(cache_key)
        if cached is not None:
            _SLICE_INDEX_CACHE.move_to_end(cache_key)
            return cached

    slice_index = _build_slice_index(db, color=color, slice_filters=slice_filters)
    with _CACHE_LOCK:
        _SLICE_INDEX_CACHE[cache_key] = slice_index
        _SLICE_INDEX_CACHE.move_to_end(cache_key)
        while len(_SLICE_INDEX_CACHE) > _MAX_CACHED_SLICES:
            _SLICE_INDEX_CACHE.popitem(last=False)
    return slice_index


def _move_is_leak(m_agg: _MoveAgg) -> bool:
    avg_wp_loss = (
        round(m_agg.wp_loss_sum / m_agg.wp_loss_count, 1)
        if m_agg.wp_loss_count > 0
        else None
    )
    mistake_rate = (
        round((m_agg.mistake_count / m_agg.analyzed_games) * 100.0, 1)
        if m_agg.analyzed_games > 0
        else None
    )
    return bool(
        m_agg.games >= LEAK_MIN_GAMES
        and m_agg.analyzed_games >= LEAK_MIN_ANALYZED_GAMES
        and (
            (avg_wp_loss is not None and avg_wp_loss >= LEAK_MIN_AVG_WP_LOSS)
            or (mistake_rate is not None and mistake_rate >= LEAK_MIN_MISTAKE_RATE_PCT)
        )
    )


def _san_to_uci(board: chess.Board, san: str | None) -> tuple[str, str] | None:
    if not san:
        return None
    try:
        move = board.parse_san(san.strip())
        return move.uci(), board.san(move)
    except ValueError:
        return None


def _pick_player_drill_step(
    board: chess.Board,
    pos_agg: _PosAgg,
    ply: int,
) -> RepertoireDrillStep | None:
    """Build a player decision checkpoint from archived moves & Stockfish recommendations."""
    if not pos_agg.moves:
        return None

    sorted_moves = sorted(pos_agg.moves.values(), key=lambda m: (-m.games, m.uci))
    healthy_moves: list[_MoveAgg] = []
    leak_moves: list[_MoveAgg] = []
    for m_agg in sorted_moves:
        if _move_is_leak(m_agg):
            leak_moves.append(m_agg)
        else:
            healthy_moves.append(m_agg)

    primary_leak = leak_moves[0] if leak_moves else None
    avoid_uci: str | None = None
    avoid_san: str | None = None
    avoid_games: int | None = None
    avoid_avg_wp_loss: float | None = None
    recommended_pair: tuple[str, str] | None = None

    if primary_leak is not None:
        avoid_uci = primary_leak.uci
        avoid_san = primary_leak.san
        avoid_games = primary_leak.games
        if primary_leak.wp_loss_count > 0:
            avoid_avg_wp_loss = round(
                primary_leak.wp_loss_sum / primary_leak.wp_loss_count, 1
            )
        top_rec_san = (
            primary_leak.best_move_counter.most_common(1)[0][0]
            if primary_leak.best_move_counter
            else None
        )
        recommended_pair = _san_to_uci(board, top_rec_san)

    # Collect acceptable healthy moves (and Stockfish recommendation if valid)
    acceptable_pairs: list[tuple[str, str]] = []
    seen_ucis: set[str] = set()

    if recommended_pair is not None and recommended_pair[0] != avoid_uci:
        acceptable_pairs.append(recommended_pair)
        seen_ucis.add(recommended_pair[0])

    # Sort healthy moves by score & game weight
    def _healthy_rank(m: _MoveAgg) -> tuple[float, int]:
        score = (m.wins + 0.5 * m.draws) / max(1, m.games)
        avg_wp = (m.wp_loss_sum / m.wp_loss_count) if m.wp_loss_count > 0 else 4.0
        return (avg_wp - score * 4.0, -m.games)

    for m_agg in sorted(healthy_moves, key=_healthy_rank):
        if m_agg.uci in seen_ucis:
            continue
        try:
            mv = chess.Move.from_uci(m_agg.uci)
            if mv in board.legal_moves:
                acceptable_pairs.append((m_agg.uci, board.san(mv)))
                seen_ucis.add(m_agg.uci)
        except ValueError:
            continue

    # Also include engine's top recommended move from the most-played healthy move
    if healthy_moves and healthy_moves[0].best_move_counter:
        rec = _san_to_uci(board, healthy_moves[0].best_move_counter.most_common(1)[0][0])
        if rec is not None and rec[0] not in seen_ucis and rec[0] != avoid_uci:
            acceptable_pairs.append(rec)
            seen_ucis.add(rec[0])

    if not acceptable_pairs:
        return None

    target_uci, target_san = acceptable_pairs[0]
    note: str | None = None
    try:
        target_mv = chess.Move.from_uci(target_uci)
        if target_mv in board.legal_moves:
            note = explain_correct_move(
                board_before=board,
                winning_move=target_mv,
                best_line_san=[target_san],
                eval_mate_before=None,
                played_game_uci=avoid_uci,
                played_game_san=avoid_san,
                game_refutation_uci=None,
                fallback_caption="",
            )
    except ValueError:
        note = None
    if not note:
        played = pos_agg.moves.get(target_uci)
        if played is not None:
            score_pct = round(((played.wins + 0.5 * played.draws) / played.games) * 100.0)
            note = f"Your repertoire move ({played.games} games, {score_pct}% score)."

    return RepertoireDrillStep(
        ply=ply,
        fen_before=board.fen(),
        actor="player",
        move_uci=target_uci,
        move_san=target_san,
        acceptable_ucis=[u for u, _ in acceptable_pairs],
        acceptable_sans=[s for _, s in acceptable_pairs],
        avoid_uci=avoid_uci,
        avoid_san=avoid_san,
        avoid_games=avoid_games,
        avoid_avg_wp_loss=avoid_avg_wp_loss,
        games_count=pos_agg.games,
        note=note,
    )


def _make_repertoire_line_key(
    *,
    mode: RepertoireDrillModeLiteral,
    color: Literal["white", "black"],
    prefix_uci: list[str],
    tail_tokens: list[str],
) -> str:
    raw = f"{mode}:{color}:{','.join(prefix_uci)}|{','.join(tail_tokens)}"
    if len(raw) <= 240:
        return raw
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    return f"{mode}:{color}:h:{digest}"


def _load_repertoire_progress_map(
    db: Session,
    *,
    user_id: int,
    color: Literal["white", "black"],
    now_utc: datetime,
) -> tuple[dict[str, RepertoireDrillProgress], RepertoireDrillSavedSummary]:
    rows = list(
        db.scalars(
            select(RepertoireDrillProgress).where(
                RepertoireDrillProgress.user_id == user_id,
                RepertoireDrillProgress.color == color,
            )
        ).all()
    )
    by_key = {row.line_key: row for row in rows}
    practiced = len(rows)
    mastered = sum(1 for r in rows if r.status == "mastered")
    due = sum(1 for r in rows if ensure_utc(r.due_at) <= now_utc)
    return by_key, RepertoireDrillSavedSummary(
        practiced_lines=practiced,
        mastered_lines=mastered,
        due_lines=due,
    )


def _apply_progress_to_line(
    line: RepertoireDrillLine,
    prog: RepertoireDrillProgress | None,
) -> RepertoireDrillLine:
    if prog is None:
        return line
    status_val: RepertoireDrillProgressStatusLiteral = (
        prog.status if prog.status in ("learning", "review", "mastered") else "learning"
    )  # type: ignore[assignment]
    return line.model_copy(
        update={
            "progress_status": status_val,
            "attempts_count": int(prog.attempts_count or 0),
            "clean_completions_count": int(prog.clean_completions_count or 0),
            "due_at": ensure_utc(prog.due_at),
            "last_practiced_at": (
                ensure_utc(prog.last_practiced_at) if prog.last_practiced_at else None
            ),
        }
    )


def _repertoire_line_sort_key(
    line: RepertoireDrillLine,
    *,
    now_utc: datetime,
    original_index: int,
) -> tuple[int, int, float, int]:
    """Keep due reviews and fresh lines ahead of already-completed-not-due lines."""
    if line.progress_status == "new":
        # Fresh unpracticed lines first (leaks before non-leaks)
        return (0, 0 if line.is_leak_drill else 1, 0.0, original_index)
    due_ts = ensure_utc(line.due_at).timestamp() if line.due_at else 0.0
    if due_ts <= now_utc.timestamp():
        # Due for review right alongside fresh lines (prioritized)
        return (0, 0 if line.is_leak_drill else 1, due_ts, original_index)
    # Recently solved & not yet due -> push to back so fresh lines surface on reload
    return (1, 0 if line.is_leak_drill else 1, due_ts, original_index)


def record_repertoire_drill_completion(
    db: Session,
    *,
    user_id: int,
    color: Literal["white", "black"],
    mode: RepertoireDrillModeLiteral,
    line_key: str,
    opening_name: str | None = None,
    clean: bool = True,
    now: datetime | None = None,
) -> RepertoireDrillCompleteResponse:
    """Persist spaced-repetition progress for a completed Repertoire Trainer line or leak."""
    now_utc = ensure_utc(now or utc_now())
    cleaned_key = line_key.strip()
    row = db.scalar(
        select(RepertoireDrillProgress).where(
            RepertoireDrillProgress.user_id == user_id,
            RepertoireDrillProgress.line_key == cleaned_key,
        )
    )
    if row is None:
        row = RepertoireDrillProgress(
            user_id=user_id,
            color=color,
            mode=mode,
            line_key=cleaned_key,
            opening_name=(opening_name or "").strip()[:255] or None,
            status="learning",
            attempts_count=0,
            clean_completions_count=0,
            repetitions=0,
            interval_days=0,
            ease_factor=2.5,
            due_at=now_utc,
            last_practiced_at=now_utc,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(row)

    upd = compute_sm2_update(
        current_interval_days=int(row.interval_days or 0),
        current_ease_factor=float(row.ease_factor or 2.5),
        current_repetitions=int(row.repetitions or 0),
        outcome="solved" if clean else "failed",
        now=now_utc,
    )
    next_status: Literal["learning", "review", "mastered"] = (
        upd.status if upd.status in ("learning", "review", "mastered") else "learning"
    )  # type: ignore[assignment]

    row.color = color
    row.mode = mode
    if opening_name:
        row.opening_name = opening_name.strip()[:255] or row.opening_name
    row.status = next_status
    row.interval_days = upd.interval_days
    row.ease_factor = upd.ease_factor
    row.repetitions = upd.repetitions
    row.due_at = upd.due_at
    row.last_practiced_at = now_utc
    row.attempts_count = int(row.attempts_count or 0) + 1
    if clean:
        row.clean_completions_count = int(row.clean_completions_count or 0) + 1
    row.updated_at = now_utc

    db.commit()
    db.refresh(row)

    _, saved_summary = _load_repertoire_progress_map(
        db,
        user_id=user_id,
        color=color,
        now_utc=now_utc,
    )
    return RepertoireDrillCompleteResponse(
        line_key=row.line_key,
        status=next_status,
        attempts_count=int(row.attempts_count),
        clean_completions_count=int(row.clean_completions_count),
        repetitions=int(row.repetitions),
        interval_days=int(row.interval_days),
        due_at=ensure_utc(row.due_at),
        last_practiced_at=ensure_utc(row.last_practiced_at or now_utc),
        saved_summary=saved_summary,
    )


def build_repertoire_drill(
    db: Session,
    *,
    user_id: int,
    color: Literal["white", "black"],
    moves_uci: list[str] | None = None,
    mode: RepertoireDrillModeLiteral = "line",
    max_lines: int = 6,
    platform: PlatformFilter = "all",
    time_class: TimeClassFilter = "all",
    rated: RatedScope = "rated_only",
    recency: RepertoireRecencyFilter = "all",
    now: datetime | None = None,
) -> RepertoireDrillResponse:
    """Build curated active repertoire drill lines from the user's cached opening tree."""
    clamped_max = max(1, min(12, max_lines))
    now_utc = ensure_utc(now or utc_now())
    prefix_board, prefix_history = parse_repertoire_path(moves_uci or [])
    prefix_uci = [step.uci for step in prefix_history]
    prefix_san = [step.san for step in prefix_history]
    progress_by_key, saved_summary = _load_repertoire_progress_map(
        db,
        user_id=user_id,
        color=color,
        now_utc=now_utc,
    )

    slice_index = _get_or_build_slice_index(
        db,
        user_id=user_id,
        color=color,
        platform=platform,
        time_class=time_class,
        rated=rated,
        recency=recency,
        now=now_utc,
    )
    if slice_index is None:
        return RepertoireDrillResponse(
            color=color,
            mode=mode,
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency=recency,
            total_matching_games=0,
            saved_summary=saved_summary,
            lines=[],
        )

    lines_out: list[RepertoireDrillLine] = []

    if mode == "leaks":
        for idx, leak in enumerate(slice_index.recurring_leaks):
            if prefix_uci and leak.path_uci[: len(prefix_uci)] != prefix_uci:
                continue
            try:
                leak_board, leak_hist = parse_repertoire_path(leak.path_uci)
            except InvalidRepertoirePathError:
                continue
            target_pair = _san_to_uci(leak_board, leak.recommended_san)
            pos_agg = slice_index.positions.get(normalize_fen_key(leak_board.fen()))
            acceptable_pairs: list[tuple[str, str]] = []
            seen: set[str] = set()
            if target_pair is not None and target_pair[0] != leak.played_uci:
                acceptable_pairs.append(target_pair)
                seen.add(target_pair[0])
            if pos_agg is not None:
                for m_agg in sorted(pos_agg.moves.values(), key=lambda m: (-m.games, m.uci)):
                    if m_agg.uci == leak.played_uci or m_agg.uci in seen or _move_is_leak(m_agg):
                        continue
                    try:
                        mv = chess.Move.from_uci(m_agg.uci)
                        if mv in leak_board.legal_moves:
                            acceptable_pairs.append((m_agg.uci, leak_board.san(mv)))
                            seen.add(m_agg.uci)
                    except ValueError:
                        continue
            if not acceptable_pairs:
                continue

            # Start 1 opponent ply earlier so the opponent visibly plays their setup move!
            setup_len = max(0, len(leak.path_uci) - 1)
            setup_board, setup_hist = parse_repertoire_path(leak.path_uci[:setup_len])
            steps: list[RepertoireDrillStep] = []
            if setup_len < len(leak.path_uci):
                opp_uci = leak.path_uci[setup_len]
                opp_san = leak.path_san[setup_len]
                steps.append(
                    RepertoireDrillStep(
                        ply=setup_len + 1,
                        fen_before=setup_board.fen(),
                        actor="opponent",
                        move_uci=opp_uci,
                        move_san=opp_san,
                        games_count=leak.games,
                        note=f"Opponent plays {opp_san}",
                    )
                )
            target_move_uci, target_move_san = acceptable_pairs[0]
            leak_reason: str | None = None
            try:
                target_mv = chess.Move.from_uci(target_move_uci)
                if target_mv in leak_board.legal_moves:
                    leak_reason = explain_correct_move(
                        board_before=leak_board,
                        winning_move=target_mv,
                        best_line_san=[target_move_san],
                        eval_mate_before=None,
                        played_game_uci=leak.played_uci,
                        played_game_san=leak.played_san,
                        game_refutation_uci=None,
                        fallback_caption="",
                    )
            except ValueError:
                leak_reason = None

            steps.append(
                RepertoireDrillStep(
                    ply=len(leak.path_uci) + 1,
                    fen_before=leak_board.fen(),
                    actor="player",
                    move_uci=target_move_uci,
                    move_san=target_move_san,
                    acceptable_ucis=[u for u, _ in acceptable_pairs],
                    acceptable_sans=[s for _, s in acceptable_pairs],
                    avoid_uci=leak.played_uci,
                    avoid_san=leak.played_san,
                    avoid_games=leak.games,
                    avoid_avg_wp_loss=leak.avg_win_prob_loss,
                    games_count=leak.games,
                    note=leak_reason
                    or f"{target_move_san} is a stronger continuation than {leak.played_san}.",
                )
            )
            title = (
                f"Fix leak · avoid {leak.played_san}"
                if not leak.opening_name
                else f"{leak.opening_name} · avoid {leak.played_san}"
            )
            line_key = _make_repertoire_line_key(
                mode="leaks",
                color=color,
                prefix_uci=list(leak.path_uci),
                tail_tokens=[leak.played_uci],
            )
            raw_line = RepertoireDrillLine(
                id=f"leak-{idx}-{leak.played_uci}-{len(leak_hist)}",
                line_key=line_key,
                title=title,
                opening_name=leak.opening_name,
                eco_code=None,
                is_leak_drill=True,
                setup_moves_uci=[s.uci for s in setup_hist],
                setup_moves_san=[s.san for s in setup_hist],
                steps=steps,
            )
            lines_out.append(_apply_progress_to_line(raw_line, progress_by_key.get(line_key)))

        indexed_leaks = list(enumerate(lines_out))
        indexed_leaks.sort(
            key=lambda pair: _repertoire_line_sort_key(
                pair[1], now_utc=now_utc, original_index=pair[0]
            )
        )
        lines_out = [ln for _, ln in indexed_leaks[:clamped_max]]
        return RepertoireDrillResponse(
            color=color,
            mode="leaks",
            platform=platform,
            time_class=time_class,
            rated=rated,
            recency=recency,
            total_matching_games=slice_index.total_matching_games,
            saved_summary=saved_summary,
            lines=lines_out,
        )

    # mode == "line": expand realistic opponent branches starting at prefix_board
    max_player_turns = 3
    candidate_cap = max(clamped_max * 2, 12)
    seen_signatures: set[tuple[str, ...]] = set()

    def _expand(
        board: chess.Board,
        steps_so_far: list[RepertoireDrillStep],
        player_turns_done: int,
        branch_budget: int,
    ) -> None:
        if len(lines_out) >= candidate_cap:
            return
        cur_ply = len(prefix_uci) + len(steps_so_far) + 1
        if player_turns_done >= max_player_turns or cur_ply > MAX_REPERTOIRE_PLY:
            _finalize_line(board, steps_so_far)
            return

        pos_agg = slice_index.positions.get(normalize_fen_key(board.fen()))
        if pos_agg is None or not pos_agg.moves:
            _finalize_line(board, steps_so_far)
            return

        turn_color: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"
        is_player_turn = turn_color == color

        if is_player_turn:
            p_step = _pick_player_drill_step(board, pos_agg, cur_ply)
            if p_step is None:
                _finalize_line(board, steps_so_far)
                return
            next_board = board.copy(stack=False)
            try:
                next_board.push(chess.Move.from_uci(p_step.move_uci))
            except ValueError:
                _finalize_line(board, steps_so_far)
                return
            _expand(
                next_board,
                steps_so_far + [p_step],
                player_turns_done + 1,
                branch_budget,
            )
            return

        # Opponent turn: branch across top frequent opponent replies
        opp_moves = sorted(pos_agg.moves.values(), key=lambda m: (-m.games, m.uci))
        total_opp = max(1, sum(m.games for m in opp_moves))
        fanout = min(branch_budget, len(opp_moves))
        expanded_any = False
        for opp_agg in opp_moves[:fanout]:
            if len(lines_out) >= candidate_cap:
                break
            try:
                mv = chess.Move.from_uci(opp_agg.uci)
                if mv not in board.legal_moves:
                    continue
                san = board.san(mv)
            except ValueError:
                continue
            share_pct = round((opp_agg.games / total_opp) * 100.0)
            opp_step = RepertoireDrillStep(
                ply=cur_ply,
                fen_before=board.fen(),
                actor="opponent",
                move_uci=opp_agg.uci,
                move_san=san,
                games_count=opp_agg.games,
                note=f"Opponent plays {san} ({opp_agg.games} games, {share_pct}%)",
            )
            next_board = board.copy(stack=False)
            next_board.push(mv)
            expanded_any = True
            # Keep deeper branching tighter so we get distinct lines without explosion
            _expand(
                next_board,
                steps_so_far + [opp_step],
                player_turns_done,
                max(1, branch_budget - 1),
            )
        if not expanded_any:
            _finalize_line(board, steps_so_far)

    def _finalize_line(
        end_board: chess.Board,
        steps_so_far: list[RepertoireDrillStep],
    ) -> None:
        if len(lines_out) >= candidate_cap:
            return
        # Trim trailing opponent moves so every line ends on a player checkpoint
        trimmed = list(steps_so_far)
        while trimmed and trimmed[-1].actor == "opponent":
            trimmed.pop()
        if not any(s.actor == "player" for s in trimmed):
            return
        sig = tuple(s.move_uci for s in trimmed)
        if sig in seen_signatures:
            return
        seen_signatures.add(sig)

        pos_agg = slice_index.positions.get(normalize_fen_key(end_board.fen()))
        opening_name: str | None = None
        eco_code: str | None = None
        if pos_agg is not None and pos_agg.opening_counter:
            opening_name, eco_code = pos_agg.opening_counter.most_common(1)[0][0]
        elif prefix_history:
            p_agg = slice_index.positions.get(normalize_fen_key(prefix_board.fen()))
            if p_agg is not None and p_agg.opening_counter:
                opening_name, eco_code = p_agg.opening_counter.most_common(1)[0][0]

        has_leak = any(s.avoid_uci is not None for s in trimmed)
        first_opp = next((s for s in trimmed if s.actor == "opponent"), None)
        first_player = next((s for s in trimmed if s.actor == "player"), None)
        if first_opp is not None:
            move_tag = f"vs. {first_opp.move_san}"
        elif first_player is not None:
            move_tag = f"Move {(first_player.ply + 1) // 2}"
        else:
            move_tag = "Line"
        title = f"{opening_name} · {move_tag}" if opening_name else f"Repertoire line · {move_tag}"

        line_key = _make_repertoire_line_key(
            mode="line",
            color=color,
            prefix_uci=list(prefix_uci),
            tail_tokens=list(sig),
        )
        raw_line = RepertoireDrillLine(
            id=f"line-{len(lines_out) + 1}-{'-'.join(sig[:3])}",
            line_key=line_key,
            title=title,
            opening_name=opening_name,
            eco_code=eco_code,
            is_leak_drill=has_leak,
            setup_moves_uci=list(prefix_uci),
            setup_moves_san=list(prefix_san),
            steps=trimmed,
        )
        lines_out.append(_apply_progress_to_line(raw_line, progress_by_key.get(line_key)))

    _expand(prefix_board.copy(stack=False), [], 0, 3)

    # Prioritize fresh/due lines (leaks first) ahead of recently completed lines
    indexed_lines = list(enumerate(lines_out))
    indexed_lines.sort(
        key=lambda pair: _repertoire_line_sort_key(
            pair[1], now_utc=now_utc, original_index=pair[0]
        )
    )
    lines_out = [ln for _, ln in indexed_lines[:clamped_max]]

    return RepertoireDrillResponse(
        color=color,
        mode="line",
        platform=platform,
        time_class=time_class,
        rated=rated,
        recency=recency,
        total_matching_games=slice_index.total_matching_games,
        saved_summary=saved_summary,
        lines=lines_out,
    )
