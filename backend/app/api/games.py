"""Game Library filtering, pagination, and read-only single-game detail endpoints."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api import get_db_session, get_local_user
from app.models import AnalysisJob, Game, User
from app.schemas import (
    GameAnalysisSummaryRead,
    GameDetail,
    GameListResponse,
    GamePlyRead,
    GameSummary,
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
    time_class: Literal["bullet", "blitz", "rapid", "daily"] | None = Query(default=None),
    color: Literal["white", "black"] | None = Query(default=None),
    result: Literal["win", "loss", "draw"] | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    played_from: datetime | None = Query(default=None),
    played_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_local_user),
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

    if time_class is not None:
        filters.append(Game.time_class == time_class)
    if color is not None:
        filters.append(Game.player_color == color)
    if result is not None:
        filters.append(Game.player_result == result)
    if start_dt is not None:
        filters.append(Game.played_at >= start_dt)
    if end_dt is not None:
        filters.append(Game.played_at <= end_dt)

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

    total = int(db.scalar(select(func.count(Game.id)).where(*filters)) or 0)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size

    games = db.scalars(
        select(Game)
        .options(selectinload(Game.analysis_summary))
        .where(*filters)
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
    user: User = Depends(get_local_user),
) -> GameDetail:
    game = db.scalar(
        select(Game)
        .options(selectinload(Game.plies), selectinload(Game.analysis_summary))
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
        analysis_error=analysis_error,
        analysis_target_depth=analysis_target_depth,
    )
