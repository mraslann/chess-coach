"""Game Library filtering, pagination, and read-only single-game detail endpoints."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.analysis.queue import auto_enqueue_imported_games
from app.analytics.overview_service import (
    WINNING_CONVERSION_THRESHOLD,
    WORSE_DEFENSE_THRESHOLD,
)
from app.analytics.pgn_exporter import build_export_filename, export_annotated_pgn
from app.analytics.sessions import (
    fetch_live_session_metadata,
    matching_session_game_ids,
)
from app.analytics.terminations import (
    CATEGORY_TO_CODES,
    KNOWN_DECISIVE_CODES,
    KNOWN_DRAW_CODES,
)
from app.api import get_app_settings, get_current_user, get_db_session
from app.config import Settings
from app.ingestion.pgn_importer import parse_manual_pgn_batch
from app.models import (
    AnalysisJob,
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    GamePly,
    LinkedAccount,
    User,
    utc_now,
)
from app.schemas import (
    ConversionBucket,
    DefenseBucket,
    EndgameConversionBucket,
    ErrorNatureLiteral,
    GameAnalysisSummaryRead,
    GameDetail,
    GameErrorPatternRead,
    GameListResponse,
    GamePhase,
    GamePlyRead,
    GameSummary,
    ImportPgnRequest,
    ImportPgnResponse,
    PlatformFilter,
    ReachableEndgameTypeLiteral,
    SessionBucket,
    StrategicMotifLiteral,
    TacticalMotifLiteral,
    TerminationCategoryLiteral,
    TiltBucket,
)

router = APIRouter(prefix="/api/games", tags=["games"])


def _escape_ilike(value: str) -> str:
    """Escape SQL LIKE/ILIKE wildcards (\\, %, _) so search matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_player_result(raw: str) -> Literal["win", "loss", "draw"]:
    if raw == "win":
        return "win"
    if raw == "loss":
        return "loss"
    return "draw"


def _to_game_summary(game: Game) -> GameSummary:
    if game.player_color == "white":
        opponent_username = game.black_username
        opponent_rating = game.black_rating
        player_rating = game.white_rating
    else:
        opponent_username = game.white_username
        opponent_rating = game.white_rating
        player_rating = game.black_rating

    summary = game.analysis_summary
    return GameSummary(
        id=game.id,
        platform=game.platform,
        external_game_id=game.external_game_id,
        external_url=game.external_url,
        played_at=game.played_at,
        time_class=game.time_class,
        time_control=game.time_control,
        rated=game.rated,
        rules=game.rules,
        initial_fen=game.initial_fen,
        player_color="white" if game.player_color == "white" else "black",
        white_username=game.white_username,
        white_rating=game.white_rating,
        black_username=game.black_username,
        black_rating=game.black_rating,
        opponent_username=opponent_username,
        opponent_rating=opponent_rating,
        player_rating=player_rating,
        player_result=_normalize_player_result(game.player_result),
        termination=game.termination,
        eco_code=game.eco_code,
        opening_name=game.opening_name,
        opening_family_key=game.opening_family_key or "unclassified",
        ply_count=game.ply_count,
        move_count=(game.ply_count + 1) // 2,
        analysis_status=game.analysis_status,
        player_accuracy=summary.player_accuracy if summary is not None else None,
        analysis_depth=summary.analysis_depth if summary is not None else None,
    )


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@router.get("", response_model=GameListResponse)
def list_games(
    platform: PlatformFilter | None = Query(default=None),
    time_class: Literal["bullet", "blitz", "rapid", "daily"] | None = Query(default=None),
    color: Literal["white", "black"] | None = Query(default=None),
    result: Literal["win", "loss", "draw"] | None = Query(default=None),
    rated: bool | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    played_from: datetime | None = Query(default=None),
    played_to: datetime | None = Query(default=None),
    played_before: datetime | None = Query(default=None),
    snapshot_max_played_at: datetime | None = Query(default=None),
    snapshot_max_game_id: int | None = Query(default=None, ge=1),
    window_min_played_at: datetime | None = Query(default=None),
    window_min_game_id: int | None = Query(default=None, ge=1),
    window_before_played_at: datetime | None = Query(default=None),
    window_before_game_id: int | None = Query(default=None, ge=1),
    opening_family: str | None = Query(default=None),
    termination_category: TerminationCategoryLiteral | None = Query(default=None),
    analyzed_only: bool | None = Query(default=None),
    has_player_moves: bool | None = Query(default=None),
    phase_present: GamePhase | None = Query(default=None),
    conversion_bucket: ConversionBucket | None = Query(default=None),
    defense_bucket: DefenseBucket | None = Query(default=None),
    time_trouble_only: bool | None = Query(default=None),
    error_nature: ErrorNatureLiteral | None = Query(default=None),
    strategic_motif: StrategicMotifLiteral | None = Query(default=None),
    tactical_motif: TacticalMotifLiteral | None = Query(default=None),
    endgame_type: ReachableEndgameTypeLiteral | None = Query(default=None),
    endgame_conversion_bucket: EndgameConversionBucket | None = Query(default=None),
    tilt_bucket: TiltBucket | None = Query(default=None),
    session_bucket: SessionBucket | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> GameListResponse:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Start date must be on or before end date.",
        )

    start_dt: datetime | None = None
    if played_from is not None:
        start_dt = _to_utc(played_from)
    elif date_from is not None:
        start_dt = datetime.combine(date_from, time.min, tzinfo=UTC)

    end_dt: datetime | None = None
    if played_to is not None:
        end_dt = _to_utc(played_to)
    elif date_to is not None:
        end_dt = datetime.combine(date_to, time.max, tzinfo=UTC)

    if start_dt is not None and end_dt is not None and start_dt > end_dt:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Start date must be on or before end date.",
        )

    filters = [Game.user_id == user.id]
    needs_summary_join = False

    if platform is not None and platform != "all":
        filters.append(Game.platform == platform)
    if time_class is not None:
        filters.append(Game.time_class == time_class)
    if color is not None:
        filters.append(Game.player_color == color)
    if result is not None:
        filters.append(Game.player_result == result)
    if rated is not None:
        filters.append(Game.rated.is_(rated))
    if start_dt is not None:
        filters.append(Game.played_at >= start_dt)
    if end_dt is not None:
        filters.append(Game.played_at <= end_dt)
    if played_before is not None:
        filters.append(Game.played_at < _to_utc(played_before))

    # Immutable snapshot upper ceiling: (played_at, id) <= (max_ts, max_id)
    if snapshot_max_played_at is not None:
        snap_ts = _to_utc(snapshot_max_played_at)
        if snapshot_max_game_id is not None:
            filters.append(
                and_(
                    Game.played_at <= snap_ts,
                    or_(Game.played_at < snap_ts, Game.id <= snapshot_max_game_id),
                )
            )
        else:
            filters.append(Game.played_at <= snap_ts)

    # Count-window Recent inclusive lower bound: (played_at, id) >= (min_ts, min_id)
    if window_min_played_at is not None:
        min_ts = _to_utc(window_min_played_at)
        if window_min_game_id is not None:
            filters.append(
                and_(
                    Game.played_at >= min_ts,
                    or_(Game.played_at > min_ts, Game.id >= window_min_game_id),
                )
            )
        else:
            filters.append(Game.played_at >= min_ts)

    # Count-window Prior Baseline strict upper bound: (played_at, id) < (before_ts, before_id)
    if window_before_played_at is not None:
        before_ts = _to_utc(window_before_played_at)
        if window_before_game_id is not None:
            filters.append(
                and_(
                    Game.played_at <= before_ts,
                    or_(Game.played_at < before_ts, Game.id < window_before_game_id),
                )
            )
        else:
            filters.append(Game.played_at < before_ts)

    if opening_family is not None:
        cleaned_family = opening_family.strip()
        if cleaned_family:
            filters.append(Game.opening_family_key == cleaned_family)

    if termination_category is not None:
        if termination_category == "other":
            if result == "draw":
                filters.append(Game.termination.notin_(KNOWN_DRAW_CODES))
            elif result in ("win", "loss"):
                filters.append(Game.termination.notin_(KNOWN_DECISIVE_CODES))
            else:
                filters.append(
                    or_(
                        and_(
                            Game.player_result == "draw",
                            Game.termination.notin_(KNOWN_DRAW_CODES),
                        ),
                        and_(
                            Game.player_result != "draw",
                            Game.termination.notin_(KNOWN_DECISIVE_CODES),
                        ),
                    )
                )
        else:
            codes = CATEGORY_TO_CODES[termination_category]
            filters.append(Game.termination.in_(codes))

    require_analyzed = bool(
        analyzed_only
        or has_player_moves
        or phase_present is not None
        or conversion_bucket is not None
        or defense_bucket is not None
        or time_trouble_only
        or error_nature is not None
        or strategic_motif is not None
        or tactical_motif is not None
        or endgame_type is not None
        or endgame_conversion_bucket is not None
    )
    if require_analyzed:
        needs_summary_join = True
        filters.append(Game.analysis_status == "analyzed")
        filters.append(Game.ply_count >= 1)

    if has_player_moves:
        filters.append(GameAnalysisSummary.player_accuracy.is_not(None))

    if phase_present == "opening":
        filters.append(GameAnalysisSummary.opening_accuracy.is_not(None))
    elif phase_present == "middlegame":
        filters.append(GameAnalysisSummary.middlegame_accuracy.is_not(None))
    elif phase_present == "endgame":
        filters.append(GameAnalysisSummary.endgame_accuracy.is_not(None))

    if conversion_bucket is not None:
        filters.append(GameAnalysisSummary.peak_win_prob.is_not(None))
        filters.append(GameAnalysisSummary.peak_win_prob >= WINNING_CONVERSION_THRESHOLD)
        if conversion_bucket == "winning_converted":
            filters.append(Game.player_result == "win")
        elif conversion_bucket == "winning_unconverted":
            filters.append(Game.player_result.in_(("draw", "loss")))

    if defense_bucket is not None:
        filters.append(GameAnalysisSummary.worst_win_prob.is_not(None))
        filters.append(GameAnalysisSummary.worst_win_prob <= WORSE_DEFENSE_THRESHOLD)
        if defense_bucket == "worse_saved":
            filters.append(Game.player_result.in_(("win", "draw")))
        elif defense_bucket == "worse_lost":
            filters.append(Game.player_result == "loss")

    if time_trouble_only:
        filters.append(Game.time_class != "daily")
        filters.append(GameAnalysisSummary.time_trouble_moves_count.is_not(None))
        filters.append(GameAnalysisSummary.time_trouble_moves_count > 0)

    if error_nature is not None:
        filters.append(
            exists(
                select(1).where(
                    GameErrorPattern.game_id == Game.id,
                    GameErrorPattern.pattern_kind == "error_nature",
                    GameErrorPattern.pattern_key == error_nature,
                )
            )
        )

    if strategic_motif is not None:
        filters.append(
            exists(
                select(1).where(
                    GameErrorPattern.game_id == Game.id,
                    GameErrorPattern.pattern_kind == "strategic_motif",
                    GameErrorPattern.pattern_key == strategic_motif,
                )
            )
        )

    if tactical_motif is not None:
        filters.append(
            exists(
                select(1).where(
                    GameErrorPattern.game_id == Game.id,
                    GameErrorPattern.pattern_kind == "tactical_motif",
                    GameErrorPattern.pattern_key == tactical_motif,
                )
            )
        )

    if endgame_type is not None:
        filters.append(GameAnalysisSummary.endgame_entry_type == endgame_type)

    if endgame_conversion_bucket == "winning_unconverted":
        filters.append(GameAnalysisSummary.endgame_peak_wp.is_not(None))
        filters.append(GameAnalysisSummary.endgame_peak_wp >= WINNING_CONVERSION_THRESHOLD)
        filters.append(Game.player_result.in_(("draw", "loss")))

    has_session_filter = tilt_bucket is not None or session_bucket is not None
    if has_session_filter:
        filters.append(Game.time_class != "daily")

    cleaned_search = (search or "").strip()
    if cleaned_search:
        escaped_search = _escape_ilike(cleaned_search)
        pattern = f"%{escaped_search}%"
        filters.append(
            or_(
                Game.opening_name.ilike(pattern, escape="\\"),
                Game.eco_code.ilike(pattern, escape="\\"),
                and_(
                    Game.player_color == "white",
                    Game.black_username.ilike(pattern, escape="\\"),
                ),
                and_(
                    Game.player_color == "black",
                    Game.white_username.ilike(pattern, escape="\\"),
                ),
            )
        )

    if has_session_filter:
        # P0-4: ordered Game.id slice -> O(N) Python set intersection -> <=100 page_ids hydration
        session_meta = fetch_live_session_metadata(
            db,
            user_id=user.id,
            snapshot_max_played_at=snapshot_max_played_at,
            snapshot_max_game_id=snapshot_max_game_id,
        )
        allowed_session_ids = matching_session_game_ids(
            session_meta,
            tilt_bucket=tilt_bucket,
            session_bucket=session_bucket,
        )
        id_stmt = select(Game.id).select_from(Game)
        if needs_summary_join:
            id_stmt = id_stmt.join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        candidate_ids = [
            int(gid)
            for gid in db.scalars(
                id_stmt.where(*filters).order_by(Game.played_at.desc(), Game.id.desc())
            ).all()
        ]
        matched_ids = [gid for gid in candidate_ids if gid in allowed_session_ids]
        total = len(matched_ids)
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        offset = (page - 1) * page_size
        page_ids = matched_ids[offset : offset + page_size]

        if page_ids:
            hydrated = db.scalars(
                select(Game)
                .options(selectinload(Game.analysis_summary))
                .where(Game.id.in_(page_ids))
            ).all()
            by_id = {g.id: g for g in hydrated}
            games = [by_id[gid] for gid in page_ids if gid in by_id]
        else:
            games = []
    else:
        count_stmt = select(func.count(Game.id)).select_from(Game)
        list_stmt = select(Game).options(selectinload(Game.analysis_summary))
        if needs_summary_join:
            count_stmt = count_stmt.join(
                GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id
            )
            list_stmt = list_stmt.join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)

        total = int(db.scalar(count_stmt.where(*filters)) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        offset = (page - 1) * page_size

        games = db.scalars(
            list_stmt.where(*filters)
            .order_by(Game.played_at.desc(), Game.id.desc())
            .offset(offset)
            .limit(page_size)
        ).all()

    return GameListResponse(
        items=[_to_game_summary(g) for g in games],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{game_id}", response_model=GameDetail)
def get_game_detail(
    game_id: int,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> GameDetail:
    game = db.scalar(
        select(Game)
        .options(
            selectinload(Game.plies),
            selectinload(Game.analysis_summary),
            selectinload(Game.error_patterns),
        )
        .where(Game.id == game_id, Game.user_id == user.id)
    )
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Game not found.",
        )

    analysis_error: str | None = None
    analysis_target_depth: int | None = None
    if game.analysis_status == "failed":
        failed_job = db.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.game_id == game.id, AnalysisJob.status == "failed")
            .order_by(AnalysisJob.id.desc())
            .limit(1)
        )
        if failed_job is not None:
            analysis_error = failed_job.error_message
    elif game.analysis_status in ("queued", "running"):
        active_job = db.scalar(
            select(AnalysisJob)
            .where(
                AnalysisJob.game_id == game.id,
                AnalysisJob.status.in_(("queued", "running")),
            )
            .order_by(AnalysisJob.id.desc())
            .limit(1)
        )
        if active_job is not None:
            analysis_target_depth = active_job.target_depth

    summary = _to_game_summary(game)
    ordered_plies = sorted(game.plies, key=lambda p: p.ply_number)
    analysis_summary_read = (
        GameAnalysisSummaryRead.model_validate(game.analysis_summary)
        if game.analysis_summary is not None
        else None
    )
    return GameDetail(
        **summary.model_dump(),
        pgn=game.pgn,
        plies=[GamePlyRead.model_validate(ply) for ply in ordered_plies],
        analysis_summary=analysis_summary_read,
        error_patterns=[GameErrorPatternRead.model_validate(p) for p in game.error_patterns],
        analysis_error=analysis_error,
        analysis_target_depth=analysis_target_depth,
    )


@router.get("/{game_id}/export-pgn")
def export_game_pgn(
    game_id: int,
    include_annotations: bool = Query(default=True),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> Response:
    """Download a game as a standards-compliant annotated (or raw) PGN file."""
    game = db.scalar(
        select(Game)
        .options(selectinload(Game.plies))
        .where(Game.id == game_id, Game.user_id == user.id)
    )
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Game not found.",
        )

    pgn_text = export_annotated_pgn(game, include_annotations=include_annotations)
    filename = build_export_filename(game)
    return Response(
        content=pgn_text,
        media_type="application/x-chess-pgn; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/import-pgn", response_model=ImportPgnResponse)
def import_pgn_games(
    payload: ImportPgnRequest,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> ImportPgnResponse:
    """Import 1..50 manual/OTB PGN games for a user who already has a connected chess account."""
    connected_accounts = db.scalars(
        select(LinkedAccount).where(
            LinkedAccount.user_id == user.id,
            LinkedAccount.platform.in_(("chesscom", "lichess")),
        )
    ).all()
    if not connected_accounts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connect a Chess.com or Lichess account before uploading PGN games.",
        )

    match_names: list[str] = []
    if payload.player_name and payload.player_name.strip():
        match_names.append(payload.player_name.strip())
    for acc in connected_accounts:
        if acc.display_username:
            match_names.append(acc.display_username)
        if acc.normalized_username:
            match_names.append(acc.normalized_username)
    if user.display_name and user.display_name.strip().lower() not in ("local player", "admin"):
        match_names.append(user.display_name.strip())

    batch = parse_manual_pgn_batch(
        payload.pgn,
        player_side_mode=payload.player_side_mode,
        match_names=match_names,
        default_time_class=payload.default_time_class,
        rated=payload.rated,
    )

    if not batch.games and batch.errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=batch.errors[0],
        )

    pgn_account = db.scalar(
        select(LinkedAccount).where(
            LinkedAccount.user_id == user.id,
            LinkedAccount.platform == "pgn",
        )
    )
    if pgn_account is None:
        pgn_account = LinkedAccount(
            user_id=user.id,
            platform="pgn",
            normalized_username="manual-pgn",
            display_username="Uploaded PGNs",
            platform_profile_url=None,
        )
        db.add(pgn_account)
        db.flush()

    max_member_games = (
        settings.member_max_sync_games
        if settings.auth_mode == "multiuser" and user.role != "admin"
        else 0
    )
    current_user_games = (
        int(db.scalar(select(func.count(Game.id)).where(Game.user_id == user.id)) or 0)
        if max_member_games > 0
        else 0
    )

    candidate_ids = [g.external_game_id for g in batch.games]
    existing_ids: set[str] = set()
    if candidate_ids:
        existing_ids = set(
            db.scalars(
                select(Game.external_game_id).where(
                    Game.user_id == user.id,
                    Game.platform == "pgn",
                    Game.external_game_id.in_(candidate_ids),
                )
            ).all()
        )

    imported_ids: list[int] = []
    duplicate_count = 0
    errors = list(batch.errors)
    now = utc_now()

    for parsed in batch.games:
        if parsed.external_game_id in existing_ids:
            duplicate_count += 1
            continue
        if max_member_games > 0 and current_user_games >= max_member_games:
            errors.append(
                f"Member game limit reached ({max_member_games:,} games). "
                "Remaining PGN games were skipped."
            )
            break

        try:
            with db.begin_nested():
                game = Game(
                    user_id=user.id,
                    linked_account_id=pgn_account.id,
                    platform="pgn",
                    external_game_id=parsed.external_game_id,
                    external_url="",
                    played_at=parsed.played_at,
                    time_class=parsed.time_class,
                    time_control=parsed.time_control,
                    rated=parsed.rated,
                    rules=parsed.rules,
                    initial_fen=parsed.initial_fen,
                    player_color=parsed.player_color,
                    white_username=parsed.white_username,
                    white_rating=parsed.white_rating,
                    black_username=parsed.black_username,
                    black_rating=parsed.black_rating,
                    player_result=parsed.player_result,
                    termination=parsed.termination,
                    eco_code=parsed.eco_code,
                    opening_name=parsed.opening_name,
                    opening_family_key=parsed.opening_family_key,
                    pgn=parsed.pgn,
                    ply_count=parsed.ply_count,
                    analysis_status="pending",
                )
                db.add(game)
                db.flush()
                for ply in parsed.plies:
                    db.add(
                        GamePly(
                            game_id=game.id,
                            ply_number=ply.ply_number,
                            side_to_move=ply.side_to_move,
                            san=ply.san,
                            uci=ply.uci,
                            fen=ply.fen,
                            clock_remaining_sec=ply.clock_remaining_sec,
                            time_spent_sec=ply.time_spent_sec,
                        )
                    )
                existing_ids.add(parsed.external_game_id)
                imported_ids.append(game.id)
                current_user_games += 1
        except IntegrityError:
            duplicate_count += 1

    if imported_ids:
        pgn_account.last_synced_at = now
    db.commit()

    enqueued_count = 0
    if imported_ids:
        try:
            enqueued_count = auto_enqueue_imported_games(
                db, user.id, imported_ids, settings=settings
            )
        except Exception:
            db.rollback()

    return ImportPgnResponse(
        imported_count=len(imported_ids),
        duplicate_count=duplicate_count,
        skipped_variant_count=batch.skipped_variants,
        error_count=len(errors),
        errors=errors[:20],
        imported_game_ids=imported_ids,
        enqueued_count=enqueued_count,
    )


@router.delete("/{game_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_uploaded_game(
    game_id: int,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> Response:
    """Delete a single manually uploaded PGN game owned by the current user."""
    game = db.scalar(select(Game).where(Game.id == game_id, Game.user_id == user.id))
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Game not found.",
        )
    if game.platform != "pgn":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Only manually uploaded PGN games can be deleted individually. "
                "Unlink a connected account to remove synced games."
            ),
        )
    db.delete(game)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
