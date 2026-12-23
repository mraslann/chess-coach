"""Personal transposition-aware Opening Repertoire Tree & Recurring Deviation Finder (Spec 013).

Uses a slice-versioned in-memory LRU index (`_SLICE_INDEX_CACHE`) keyed by
`(user_id, color, platform, time_class, rated, recency, total_games, max_game_id, analyzed_games)`
so stepping move-by-move through the opening tree is an O(1) sub-millisecond lookup after the
initial slice scan, and automatically invalidating whenever games are synced, deleted, or
analyzed.
"""

from __future__ import annotations

import threading
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

import chess
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.analytics.partitioning import ensure_utc
from app.models import Game, GamePly, utc_now
from app.schemas import (
    PlatformFilter,
    RatedScope,
    RepertoireHistoryStep,
    RepertoireLeakItem,
    RepertoireMoveStat,
    RepertoirePositionRead,
    RepertoireRecencyFilter,
    RepertoireSampleGame,
    RepertoireTreeResponse,
    TimeClassFilter,
)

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


@dataclass
class _PosAgg:
    games: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    opening_counter: Counter[tuple[str | None, str | None]] = field(default_factory=Counter)
    moves: dict[str, _MoveAgg] = field(default_factory=dict)
    sample_games: list[RepertoireSampleGame] = field(default_factory=list)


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

    plies_by_game: dict[int, list[object]] = defaultdict(list)
    for pr in ply_rows:
        plies_by_game[int(pr.game_id)].append(pr)

    positions: dict[str, _PosAgg] = {}
    leak_aggs: dict[tuple[str, str], _LeakAgg] = {}

    for g in games_rows:
        gid = int(g.id)
        g_plies = plies_by_game.get(gid, [])
        res = str(g.player_result)
        is_win = res == "win"
        is_loss = res == "loss"
        opp_name = str(g.black_username) if color == "white" else str(g.white_username)
        opp_rating = g.black_rating if color == "white" else g.white_rating
        opp_rating_int = int(opp_rating) if opp_rating is not None else None
        g_played_at = ensure_utc(g.played_at)
        g_platform = str(g.platform)
        g_time_class = str(g.time_class)
        g_opening_name = str(g.opening_name) if g.opening_name else None
        g_eco = str(g.eco_code) if g.eco_code else None
        g_result_lit: Literal["win", "loss", "draw"] = (
            "win" if is_win else ("loss" if is_loss else "draw")
        )

        prev_key = START_FEN_KEY
        seen_in_game: set[str] = set()
        path_uci: list[str] = []
        path_san: list[str] = []

        for p in g_plies:
            ply_num = int(p.ply_number)  # type: ignore[attr-defined]
            p_uci = str(p.uci)  # type: ignore[attr-defined]
            p_san = str(p.san)  # type: ignore[attr-defined]
            p_side = str(p.side_to_move)  # type: ignore[attr-defined]
            p_fen_key = normalize_fen_key(str(p.fen))  # type: ignore[attr-defined]
            wp_loss = p.win_prob_loss  # type: ignore[attr-defined]
            cls = p.classification  # type: ignore[attr-defined]
            best_san = p.best_move_san  # type: ignore[attr-defined]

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
                        RepertoireSampleGame(
                            game_id=gid,
                            platform=g_platform,
                            played_at=g_played_at,
                            time_class=g_time_class,
                            opponent_username=opp_name,
                            opponent_rating=opp_rating_int,
                            player_result=g_result_lit,
                            opening_name=g_opening_name,
                            ply_at_position=ply_num - 1,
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
                    eval_cp=p.eval_cp,  # type: ignore[attr-defined]
                    eval_mate=p.eval_mate,  # type: ignore[attr-defined]
                    player_color=color,
                )
                if ev_cp is not None:
                    m_agg.eval_cp_sum += ev_cp
                    m_agg.eval_cp_count += 1
                if wp_loss is not None:
                    m_agg.analyzed_games += 1
                    m_agg.wp_loss_sum += float(wp_loss)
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
                    l_agg.wp_loss_sum += float(wp_loss)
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
                    RepertoireSampleGame(
                        game_id=gid,
                        platform=g_platform,
                        played_at=g_played_at,
                        time_class=g_time_class,
                        opponent_username=opp_name,
                        opponent_rating=opp_rating_int,
                        player_result=g_result_lit,
                        opening_name=g_opening_name,
                        ply_at_position=len(g_plies),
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
        sample_games=pos_agg.sample_games,
    )
