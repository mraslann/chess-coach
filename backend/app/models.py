"""Canonical user_id-scoped ORM models for Chess Coach (Specs 001 & 002)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    desc,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.analytics.openings import UNCLASSIFIED_KEY, resolve_opening_family
from app.db import Base

DEFAULT_LOCAL_USER_SLUG = "local"
DEFAULT_LOCAL_USER_NAME = "Local Player"


def utc_now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC DateTime compatible with both PostgreSQL and SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    @staticmethod
    def _ensure_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        return self._ensure_utc(value)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        return self._ensure_utc(value)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'member')", name="ck_users_role"),
        CheckConstraint("session_version >= 1", name="ck_users_session_version"),
        CheckConstraint(
            "ai_daily_quota_override IS NULL OR ai_daily_quota_override >= 0",
            name="ck_users_ai_daily_quota_override",
        ),
        CheckConstraint(
            "weekly_digest_day >= 0 AND weekly_digest_day <= 6",
            name="ck_users_weekly_digest_day",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(
        String(120), nullable=False, default=DEFAULT_LOCAL_USER_NAME
    )
    email: Mapped[str | None] = mapped_column(String(254), unique=True, nullable=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, default="member", server_default="member"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    session_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    ai_daily_quota_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_sync_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    weekly_digest_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    weekly_digest_day: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    weekly_digest_last_sent_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    linked_accounts: Mapped[list[LinkedAccount]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    sync_runs: Mapped[list[SyncRun]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    games: Mapped[list[Game]] = relationship(back_populates="user", cascade="all, delete-orphan")
    analysis_settings: Mapped[AnalysisSettings | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    analysis_jobs: Mapped[list[AnalysisJob]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    game_coaching_reviews: Mapped[list[GameCoachingReview]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    overview_coach_briefs: Mapped[list[OverviewCoachBrief]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    coaching_threads: Mapped[list[CoachingThread]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    error_patterns: Mapped[list[GameErrorPattern]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    training_drills: Mapped[list[TrainingDrill]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    training_attempts: Mapped[list[TrainingAttempt]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    llm_credential: Mapped[UserLLMCredential | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    ai_usage_days: Mapped[list[AIUsageDaily]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    auth_tokens: Mapped[list[AuthToken]] = relationship(
        back_populates="user",
        foreign_keys="AuthToken.user_id",
        cascade="all, delete-orphan",
    )


class LinkedAccount(Base):
    __tablename__ = "linked_accounts"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "platform",
            "normalized_username",
            name="uq_linked_accounts_user_platform_username",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    normalized_username: Mapped[str] = mapped_column(String(100), nullable=False)
    display_username: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_profile_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="linked_accounts")
    archive_sync_states: Mapped[list[ArchiveSyncState]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    sync_runs: Mapped[list[SyncRun]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    games: Mapped[list[Game]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    game_coaching_reviews: Mapped[list[GameCoachingReview]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    overview_coach_briefs: Mapped[list[OverviewCoachBrief]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    coaching_threads: Mapped[list[CoachingThread]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    coaching_messages: Mapped[list[CoachingMessage]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    error_patterns: Mapped[list[GameErrorPattern]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    training_drills: Mapped[list[TrainingDrill]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )
    training_attempts: Mapped[list[TrainingAttempt]] = relationship(
        back_populates="linked_account", cascade="all, delete-orphan"
    )


class ArchiveSyncState(Base):
    __tablename__ = "archive_sync_states"
    __table_args__ = (
        UniqueConstraint(
            "linked_account_id",
            "archive_url",
            name="uq_archive_sync_states_account_url",
        ),
        Index("ix_archive_sync_states_account_year_month", "linked_account_id", "year", "month"),
        CheckConstraint("year >= 1990 AND year <= 2100", name="ck_archive_sync_states_year"),
        CheckConstraint("month >= 1 AND month <= 12", name="ck_archive_sync_states_month"),
        CheckConstraint("games_count >= 0", name="ck_archive_sync_states_games_count"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    archive_url: Mapped[str] = mapped_column(String(500), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    games_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    linked_account: Mapped[LinkedAccount] = relationship(back_populates="archive_sync_states")


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (
        Index(
            "uq_sync_runs_one_active_per_account",
            "linked_account_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        CheckConstraint("archives_total >= 0", name="ck_sync_runs_archives_total"),
        CheckConstraint("archives_processed >= 0", name="ck_sync_runs_archives_processed"),
        CheckConstraint("archives_unchanged >= 0", name="ck_sync_runs_archives_unchanged"),
        CheckConstraint("games_imported >= 0", name="ck_sync_runs_games_imported"),
        CheckConstraint(
            "games_skipped_duplicate >= 0", name="ck_sync_runs_games_skipped_duplicate"
        ),
        CheckConstraint("games_skipped_variant >= 0", name="ck_sync_runs_games_skipped_variant"),
        CheckConstraint("games_failed >= 0", name="ck_sync_runs_games_failed"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="incremental")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    archives_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    archives_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    archives_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    games_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    games_skipped_duplicate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    games_skipped_variant: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    games_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship(back_populates="sync_runs")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="sync_runs")


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "platform",
            "external_game_id",
            name="uq_games_user_platform_external_id",
        ),
        Index("ix_games_user_played_at_id_desc", "user_id", desc("played_at"), desc("id")),
        Index(
            "ix_games_user_rated_played_at_id_desc",
            "user_id",
            "rated",
            desc("played_at"),
            desc("id"),
        ),
        Index("ix_games_user_time_class", "user_id", "time_class"),
        Index("ix_games_user_player_color", "user_id", "player_color"),
        Index("ix_games_user_player_result", "user_id", "player_result"),
        Index("ix_games_user_analysis_status", "user_id", "analysis_status"),
        Index("ix_games_user_opening_family", "user_id", "opening_family_key"),
        CheckConstraint("ply_count >= 0", name="ck_games_ply_count"),
        CheckConstraint("white_rating IS NULL OR white_rating >= 0", name="ck_games_white_rating"),
        CheckConstraint("black_rating IS NULL OR black_rating >= 0", name="ck_games_black_rating"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    external_game_id: Mapped[str] = mapped_column(String(255), nullable=False)
    external_url: Mapped[str] = mapped_column(String(500), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    played_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    time_class: Mapped[str] = mapped_column(String(16), nullable=False)
    time_control: Mapped[str] = mapped_column(String(64), nullable=False)
    rated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rules: Mapped[str] = mapped_column(String(32), nullable=False, default="chess")
    initial_fen: Mapped[str | None] = mapped_column(String(128), nullable=True)
    player_color: Mapped[str] = mapped_column(String(8), nullable=False)
    white_username: Mapped[str] = mapped_column(String(100), nullable=False)
    white_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    black_username: Mapped[str] = mapped_column(String(100), nullable=False)
    black_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    player_result: Mapped[str] = mapped_column(String(8), nullable=False)
    termination: Mapped[str] = mapped_column(String(32), nullable=False)
    eco_code: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    opening_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    opening_family_key: Mapped[str] = mapped_column(
        String(96),
        nullable=False,
        default=UNCLASSIFIED_KEY,
        server_default=UNCLASSIFIED_KEY,
    )
    ply_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pgn: Mapped[str] = mapped_column(Text, nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="games")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="games")
    plies: Mapped[list[GamePly]] = relationship(
        back_populates="game",
        cascade="all, delete-orphan",
        order_by="GamePly.ply_number",
    )
    analysis_summary: Mapped[GameAnalysisSummary | None] = relationship(
        back_populates="game",
        uselist=False,
        cascade="all, delete-orphan",
    )
    analysis_jobs: Mapped[list[AnalysisJob]] = relationship(
        back_populates="game",
        cascade="all, delete-orphan",
    )
    coaching_review: Mapped[GameCoachingReview | None] = relationship(
        back_populates="game",
        uselist=False,
        cascade="all, delete-orphan",
    )
    coaching_threads: Mapped[list[CoachingThread]] = relationship(
        back_populates="game",
        cascade="all, delete-orphan",
    )
    error_patterns: Mapped[list[GameErrorPattern]] = relationship(
        back_populates="game",
        cascade="all, delete-orphan",
        order_by="(GameErrorPattern.ply_number, GameErrorPattern.id)",
    )
    training_drills: Mapped[list[TrainingDrill]] = relationship(
        back_populates="game",
        cascade="all, delete-orphan",
        order_by="TrainingDrill.ply_number",
    )


class GamePly(Base):
    __tablename__ = "game_plies"
    __table_args__ = (
        UniqueConstraint("game_id", "ply_number", name="uq_game_plies_game_ply_number"),
        Index("ix_game_plies_ply_number_game_id", "ply_number", "game_id"),
        CheckConstraint("ply_number >= 1", name="ck_game_plies_ply_number"),
        CheckConstraint(
            "clock_remaining_sec IS NULL OR clock_remaining_sec >= 0.0",
            name="ck_game_plies_clock_remaining_sec",
        ),
        CheckConstraint(
            "time_spent_sec IS NULL OR time_spent_sec >= 0.0",
            name="ck_game_plies_time_spent_sec",
        ),
        CheckConstraint(
            "eval_win_prob_white IS NULL OR (eval_win_prob_white >= 0.0 "
            "AND eval_win_prob_white <= 100.0)",
            name="ck_game_plies_eval_win_prob_white",
        ),
        CheckConstraint(
            "win_prob_loss IS NULL OR (win_prob_loss >= 0.0 AND win_prob_loss <= 100.0)",
            name="ck_game_plies_win_prob_loss",
        ),
        CheckConstraint("cpl IS NULL OR cpl >= 0", name="ck_game_plies_cpl"),
        CheckConstraint(
            "phase IS NULL OR phase IN ('opening', 'middlegame', 'endgame')",
            name="ck_game_plies_phase",
        ),
        CheckConstraint(
            "classification IS NULL OR classification IN "
            "('best', 'good', 'inaccuracy', 'mistake', 'blunder', 'missed_opportunity')",
            name="ck_game_plies_classification",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ply_number: Mapped[int] = mapped_column(Integer, nullable=False)
    side_to_move: Mapped[str] = mapped_column(String(8), nullable=False)
    san: Mapped[str] = mapped_column(String(24), nullable=False)
    uci: Mapped[str] = mapped_column(String(16), nullable=False)
    fen: Mapped[str] = mapped_column(String(128), nullable=False)
    clock_remaining_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    time_spent_sec: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Spec 002 deterministic analysis columns (all nullable until game is analyzed)
    eval_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eval_mate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eval_win_prob_white: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_prob_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    cpl: Mapped[int | None] = mapped_column(Integer, nullable=True)
    best_move_uci: Mapped[str | None] = mapped_column(String(16), nullable=True)
    best_move_san: Mapped[str | None] = mapped_column(String(24), nullable=True)
    top_pvs: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    phase: Mapped[str | None] = mapped_column(String(16), nullable=True)
    classification: Mapped[str | None] = mapped_column(String(24), nullable=True)
    is_critical: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_time_trouble: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    game: Mapped[Game] = relationship(back_populates="plies")


class AnalysisSettings(Base):
    __tablename__ = "analysis_settings"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_analysis_settings_user_id"),
        CheckConstraint(
            "default_depth >= 8 AND default_depth <= 26",
            name="ck_analysis_settings_default_depth",
        ),
        CheckConstraint(
            "coaching_level IN ('auto', 'beginner', 'improver', 'club', 'advanced')",
            name="ck_analysis_settings_coaching_level",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    background_paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    coaching_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="auto", server_default="auto"
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="analysis_settings")


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    __table_args__ = (
        Index(
            "uq_analysis_jobs_one_active_per_game",
            "game_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_analysis_jobs_claim_order", "status", desc("priority"), "created_at", "id"),
        Index("ix_analysis_jobs_user_status", "user_id", "status"),
        CheckConstraint(
            "depth_preset IN ('standard', 'deep')",
            name="ck_analysis_jobs_depth_preset",
        ),
        CheckConstraint("target_depth >= 1", name="ck_analysis_jobs_target_depth"),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_analysis_jobs_status",
        ),
        CheckConstraint("attempts >= 0", name="ck_analysis_jobs_attempts"),
        CheckConstraint("max_attempts >= 1", name="ck_analysis_jobs_max_attempts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    depth_preset: Mapped[str] = mapped_column(String(16), nullable=False, default="standard")
    target_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="analysis_jobs")
    game: Mapped[Game] = relationship(back_populates="analysis_jobs")


class GameAnalysisSummary(Base):
    __tablename__ = "game_analysis_summaries"
    __table_args__ = (
        UniqueConstraint("game_id", name="uq_game_analysis_summaries_game_id"),
        CheckConstraint("analysis_depth >= 0", name="ck_game_analysis_summaries_analysis_depth"),
        CheckConstraint("multipv_count >= 1", name="ck_game_analysis_summaries_multipv_count"),
        CheckConstraint(
            "initial_eval_win_prob_white IS NULL OR "
            "(initial_eval_win_prob_white >= 0.0 AND initial_eval_win_prob_white <= 100.0)",
            name="ck_game_analysis_summaries_initial_wp",
        ),
        CheckConstraint(
            "player_accuracy IS NULL OR (player_accuracy >= 0.0 AND player_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_player_accuracy",
        ),
        CheckConstraint(
            "opponent_accuracy IS NULL OR "
            "(opponent_accuracy >= 0.0 AND opponent_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_opponent_accuracy",
        ),
        CheckConstraint(
            "opening_accuracy IS NULL OR (opening_accuracy >= 0.0 AND opening_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_opening_accuracy",
        ),
        CheckConstraint(
            "middlegame_accuracy IS NULL OR "
            "(middlegame_accuracy >= 0.0 AND middlegame_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_middlegame_accuracy",
        ),
        CheckConstraint(
            "endgame_accuracy IS NULL OR (endgame_accuracy >= 0.0 AND endgame_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_endgame_accuracy",
        ),
        CheckConstraint(
            "player_acpl IS NULL OR player_acpl >= 0.0",
            name="ck_game_analysis_summaries_player_acpl",
        ),
        CheckConstraint("best_count >= 0", name="ck_game_analysis_summaries_best_count"),
        CheckConstraint("good_count >= 0", name="ck_game_analysis_summaries_good_count"),
        CheckConstraint(
            "inaccuracy_count >= 0", name="ck_game_analysis_summaries_inaccuracy_count"
        ),
        CheckConstraint("mistake_count >= 0", name="ck_game_analysis_summaries_mistake_count"),
        CheckConstraint("blunder_count >= 0", name="ck_game_analysis_summaries_blunder_count"),
        CheckConstraint(
            "missed_opportunity_count >= 0",
            name="ck_game_analysis_summaries_missed_opportunity_count",
        ),
        CheckConstraint(
            "critical_moments_count >= 0",
            name="ck_game_analysis_summaries_critical_moments_count",
        ),
        CheckConstraint(
            "time_trouble_moves_count IS NULL OR time_trouble_moves_count >= 0",
            name="ck_game_analysis_summaries_time_trouble_moves_count",
        ),
        CheckConstraint(
            "tt_blunder_count IS NULL OR tt_blunder_count >= 0",
            name="ck_game_analysis_summaries_tt_blunder_count",
        ),
        CheckConstraint(
            "tt_mistake_count IS NULL OR tt_mistake_count >= 0",
            name="ck_game_analysis_summaries_tt_mistake_count",
        ),
        CheckConstraint(
            "tt_accuracy_sum IS NULL OR tt_accuracy_sum >= 0.0",
            name="ck_game_analysis_summaries_tt_accuracy_sum",
        ),
        CheckConstraint(
            "normal_clock_moves_count IS NULL OR normal_clock_moves_count >= 0",
            name="ck_game_analysis_summaries_normal_clock_moves_count",
        ),
        CheckConstraint(
            "normal_clock_blunder_count IS NULL OR normal_clock_blunder_count >= 0",
            name="ck_game_analysis_summaries_normal_clock_blunder_count",
        ),
        CheckConstraint(
            "normal_clock_mistake_count IS NULL OR normal_clock_mistake_count >= 0",
            name="ck_game_analysis_summaries_normal_clock_mistake_count",
        ),
        CheckConstraint(
            "normal_clock_accuracy_sum IS NULL OR normal_clock_accuracy_sum >= 0.0",
            name="ck_game_analysis_summaries_normal_clock_accuracy_sum",
        ),
        CheckConstraint(
            "peak_win_prob IS NULL OR (peak_win_prob >= 0.0 AND peak_win_prob <= 100.0)",
            name="ck_game_analysis_summaries_peak_win_prob",
        ),
        CheckConstraint(
            "worst_win_prob IS NULL OR (worst_win_prob >= 0.0 AND worst_win_prob <= 100.0)",
            name="ck_game_analysis_summaries_worst_win_prob",
        ),
        CheckConstraint(
            "peak_advantage_cp IS NULL OR "
            "(peak_advantage_cp >= -1000 AND peak_advantage_cp <= 1000)",
            name="ck_game_analysis_summaries_peak_advantage_cp",
        ),
        CheckConstraint(
            "worst_deficit_cp IS NULL OR (worst_deficit_cp >= -1000 AND worst_deficit_cp <= 1000)",
            name="ck_game_analysis_summaries_worst_deficit_cp",
        ),
        # Spec 006 endgame & error-nature rollup constraints + indexes
        CheckConstraint(
            "endgame_entry_type IS NULL OR endgame_entry_type IN "
            "('Non-endgame', 'Pawn', 'Rook', 'Minor-piece', 'Rook+Minor', 'Queen')",
            name="ck_game_analysis_summaries_endgame_entry_type",
        ),
        CheckConstraint(
            "endgame_final_type IS NULL OR endgame_final_type IN "
            "('Non-endgame', 'Pawn', 'Rook', 'Minor-piece', 'Rook+Minor', 'Queen')",
            name="ck_game_analysis_summaries_endgame_final_type",
        ),
        CheckConstraint(
            "endgame_entry_ply IS NULL OR endgame_entry_ply >= 1",
            name="ck_game_analysis_summaries_endgame_entry_ply",
        ),
        CheckConstraint(
            "endgame_peak_wp IS NULL OR (endgame_peak_wp >= 0.0 AND endgame_peak_wp <= 100.0)",
            name="ck_game_analysis_summaries_endgame_peak_wp",
        ),
        CheckConstraint(
            "endgame_worst_wp IS NULL OR (endgame_worst_wp >= 0.0 AND endgame_worst_wp <= 100.0)",
            name="ck_game_analysis_summaries_endgame_worst_wp",
        ),
        CheckConstraint(
            "tactical_oversight_count IS NULL OR tactical_oversight_count >= 0",
            name="ck_game_analysis_summaries_tactical_oversight_count",
        ),
        CheckConstraint(
            "positional_leak_count IS NULL OR positional_leak_count >= 0",
            name="ck_game_analysis_summaries_positional_leak_count",
        ),
        CheckConstraint(
            "calculation_error_count IS NULL OR calculation_error_count >= 0",
            name="ck_game_analysis_summaries_calculation_error_count",
        ),
        CheckConstraint(
            "patterns_version IS NULL OR patterns_version >= 1",
            name="ck_game_analysis_summaries_patterns_version",
        ),
        CheckConstraint(
            "drills_harvested_version IS NULL OR drills_harvested_version >= 1",
            name="ck_game_analysis_summaries_drills_harvested_version",
        ),
        Index(
            "ix_game_analysis_summaries_endgame_entry_type",
            "endgame_entry_type",
            "game_id",
        ),
        Index(
            "ix_game_analysis_summaries_endgame_final_type",
            "endgame_final_type",
            "game_id",
        ),
        Index(
            "ix_game_analysis_summaries_drills_harvested_ver",
            "drills_harvested_version",
            "game_id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False
    )
    engine_name: Mapped[str] = mapped_column(String(120), nullable=False)
    analysis_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    multipv_count: Mapped[int] = mapped_column(Integer, nullable=False)
    analyzed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    initial_eval_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    initial_eval_mate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    initial_eval_win_prob_white: Mapped[float | None] = mapped_column(Float, nullable=True)

    player_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    opponent_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    opening_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    middlegame_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    endgame_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    player_acpl: Mapped[float | None] = mapped_column(Float, nullable=True)

    best_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    good_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inaccuracy_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mistake_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blunder_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missed_opportunity_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    critical_moments_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    time_trouble_moves_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tt_blunder_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tt_mistake_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tt_accuracy_sum: Mapped[float | None] = mapped_column(Float, nullable=True)
    normal_clock_moves_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    normal_clock_blunder_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    normal_clock_mistake_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    normal_clock_accuracy_sum: Mapped[float | None] = mapped_column(Float, nullable=True)

    peak_win_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    worst_win_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    peak_advantage_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    worst_deficit_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Spec 006 deterministic endgame & error-nature rollups
    endgame_entry_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    endgame_final_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    endgame_entry_ply: Mapped[int | None] = mapped_column(Integer, nullable=True)
    endgame_peak_wp: Mapped[float | None] = mapped_column(Float, nullable=True)
    endgame_worst_wp: Mapped[float | None] = mapped_column(Float, nullable=True)
    tactical_oversight_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    positional_leak_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    calculation_error_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    patterns_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    drills_harvested_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    game: Mapped[Game] = relationship(back_populates="analysis_summary")


class GameErrorPattern(Base):
    """Persisted deterministic per-ply error-nature and strategic-motif records (Spec 006)."""

    __tablename__ = "game_error_patterns"
    __table_args__ = (
        UniqueConstraint(
            "game_id",
            "ply_number",
            "pattern_kind",
            "pattern_key",
            name="uq_game_error_patterns_game_ply_kind_key",
        ),
        Index(
            "ix_game_error_patterns_user_kind_key_game",
            "user_id",
            "pattern_kind",
            "pattern_key",
            "game_id",
        ),
        Index(
            "ix_game_error_patterns_user_account_game",
            "user_id",
            "linked_account_id",
            "game_id",
        ),
        CheckConstraint("ply_number >= 1", name="ck_game_error_patterns_ply_number"),
        CheckConstraint(
            "pattern_kind IN ('error_nature', 'strategic_motif', 'tactical_motif')",
            name="ck_game_error_patterns_pattern_kind",
        ),
        CheckConstraint(
            "(pattern_kind = 'error_nature' AND pattern_key IN "
            "('one_move_tactical_oversight', 'quiet_positional_leak', 'deeper_calculation_error')) "
            "OR (pattern_kind = 'strategic_motif' AND pattern_key IN "
            "('gave_up_bishop_pair_open', 'weakened_castled_king', 'traded_down_when_behind', "
            "'avoided_simplification_when_ahead', 'bad_endgame_transition', "
            "'delayed_development_or_castling')) "
            "OR (pattern_kind = 'tactical_motif' AND pattern_key IN "
            "('missed_or_allowed_mate', 'back_rank_weakness', 'hung_piece', "
            "'fork_or_double_attack'))",
            name="ck_game_error_patterns_kind_key",
        ),
        CheckConstraint(
            "phase IN ('opening', 'middlegame', 'endgame')",
            name="ck_game_error_patterns_phase",
        ),
        CheckConstraint(
            "win_prob_loss >= 0.0 AND win_prob_loss <= 100.0",
            name="ck_game_error_patterns_win_prob_loss",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ply_number: Mapped[int] = mapped_column(Integer, nullable=False)
    pattern_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    pattern_key: Mapped[str] = mapped_column(String(48), nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    win_prob_loss: Mapped[float] = mapped_column(Float, nullable=False)
    classification: Mapped[str | None] = mapped_column(String(24), nullable=True)

    user: Mapped[User] = relationship(back_populates="error_patterns")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="error_patterns")
    game: Mapped[Game] = relationship(back_populates="error_patterns")


class GameCoachingReview(Base):
    __tablename__ = "game_coaching_reviews"
    __table_args__ = (
        UniqueConstraint("game_id", name="uq_game_coaching_reviews_game_id"),
        Index(
            "ix_game_coaching_reviews_user_account",
            "user_id",
            "linked_account_id",
        ),
        CheckConstraint(
            "analysis_depth_snapshot >= 0",
            name="ck_game_coaching_reviews_analysis_depth_snapshot",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False
    )
    analysis_depth_snapshot: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysis_analyzed_at_snapshot: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )
    provider_label: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    review_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    audit_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="game_coaching_reviews")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="game_coaching_reviews")
    game: Mapped[Game] = relationship(back_populates="coaching_review")


class OverviewCoachBrief(Base):
    __tablename__ = "overview_coach_briefs"
    __table_args__ = (
        UniqueConstraint(
            "linked_account_id",
            "slice_key",
            name="uq_overview_coach_briefs_account_slice",
        ),
        Index(
            "ix_overview_coach_briefs_user_account",
            "user_id",
            "linked_account_id",
        ),
        CheckConstraint(
            "time_class IN ('all', 'rapid', 'blitz', 'bullet', 'daily')",
            name="ck_overview_coach_briefs_time_class",
        ),
        CheckConstraint(
            "color IN ('both', 'white', 'black')",
            name="ck_overview_coach_briefs_color",
        ),
        CheckConstraint(
            "rated IN ('rated_only', 'all')",
            name="ck_overview_coach_briefs_rated",
        ),
        CheckConstraint(
            "\"window\" IN ('last_30_games', 'last_50_games', 'last_30_days', 'last_90_days')",
            name="ck_overview_coach_briefs_window",
        ),
        CheckConstraint(
            "snapshot_overall_games >= 0",
            name="ck_overview_coach_briefs_snapshot_overall_games",
        ),
        CheckConstraint(
            "snapshot_analyzed_games >= 0",
            name="ck_overview_coach_briefs_snapshot_analyzed_games",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slice_key: Mapped[str] = mapped_column(String(128), nullable=False)
    time_class: Mapped[str] = mapped_column(String(16), nullable=False)
    color: Mapped[str] = mapped_column(String(8), nullable=False)
    rated: Mapped[str] = mapped_column(String(16), nullable=False)
    window: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot_overall_games: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapshot_analyzed_games: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapshot_max_played_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    snapshot_max_game_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider_label: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    brief_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    audit_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="overview_coach_briefs")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="overview_coach_briefs")


class CoachingThread(Base):
    __tablename__ = "coaching_threads"
    __table_args__ = (
        Index(
            "ix_coaching_threads_account_game",
            "linked_account_id",
            "game_id",
            desc("updated_at"),
        ),
        Index(
            "ix_coaching_threads_account_slice",
            "linked_account_id",
            "slice_key",
            desc("updated_at"),
        ),
        CheckConstraint(
            "scope IN ('game', 'overview', 'study')",
            name="ck_coaching_threads_scope",
        ),
        CheckConstraint(
            "(scope = 'game' AND game_id IS NOT NULL AND slice_key IS NULL) "
            "OR (scope IN ('overview', 'study') AND slice_key IS NOT NULL AND game_id IS NULL)",
            name="ck_coaching_threads_scope_target",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    game_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=True, index=True
    )
    slice_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="coaching_threads")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="coaching_threads")
    game: Mapped[Game | None] = relationship(back_populates="coaching_threads")
    messages: Mapped[list[CoachingMessage]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
        order_by="CoachingMessage.id",
    )


class CoachingMessage(Base):
    __tablename__ = "coaching_messages"
    __table_args__ = (
        Index("ix_coaching_messages_thread_id_id", "thread_id", "id"),
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_coaching_messages_role",
        ),
        CheckConstraint(
            "anchor_ply IS NULL OR anchor_ply >= 0",
            name="ck_coaching_messages_anchor_ply",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("coaching_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    anchor_ply: Mapped[int | None] = mapped_column(Integer, nullable=True)
    anchor_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    anchor_fen: Mapped[str | None] = mapped_column(String(128), nullable=True)
    variation_moves_uci: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    attachments_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    provider_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    audit_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    thread: Mapped[CoachingThread] = relationship(back_populates="messages")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="coaching_messages")


class TrainingDrill(Base):
    """Persisted personal spaced-repetition mistake drill card (Spec 008)."""

    __tablename__ = "training_drills"
    __table_args__ = (
        UniqueConstraint("game_id", "ply_number", name="uq_training_drills_game_ply"),
        Index("ix_training_drills_user_status_due", "user_id", "status", "due_at"),
        Index(
            "ix_training_drills_user_category_due",
            "user_id",
            "category",
            "status",
            "due_at",
        ),
        Index(
            "ix_training_drills_user_theme_due",
            "user_id",
            "primary_theme",
            "status",
            "due_at",
        ),
        Index(
            "ix_training_drills_user_game_played_at",
            "user_id",
            desc("game_played_at"),
            desc("id"),
        ),
        Index("ix_training_drills_user_fen_best", "user_id", "fen_before", "best_move_uci"),
        CheckConstraint("ply_number >= 1", name="ck_training_drills_ply_number"),
        CheckConstraint(
            "side_to_move IN ('white', 'black')",
            name="ck_training_drills_side_to_move",
        ),
        CheckConstraint(
            "win_prob_white_before >= 0.0 AND win_prob_white_before <= 100.0",
            name="ck_training_drills_wp_white_before",
        ),
        CheckConstraint(
            "win_prob_loss >= 0.0 AND win_prob_loss <= 100.0",
            name="ck_training_drills_win_prob_loss",
        ),
        CheckConstraint(
            "classification IN ('blunder', 'mistake', 'missed_opportunity')",
            name="ck_training_drills_classification",
        ),
        CheckConstraint(
            "phase IN ('opening', 'middlegame', 'endgame')",
            name="ck_training_drills_phase",
        ),
        CheckConstraint(
            "category IN ('tactics', 'strategic', 'endgames', 'openings')",
            name="ck_training_drills_category",
        ),
        CheckConstraint(
            "status IN ('new', 'learning', 'review', 'mastered', 'suspended')",
            name="ck_training_drills_status",
        ),
        CheckConstraint("interval_days >= 0", name="ck_training_drills_interval_days"),
        CheckConstraint(
            "ease_factor >= 1.3 AND ease_factor <= 3.0",
            name="ck_training_drills_ease_factor",
        ),
        CheckConstraint("repetitions >= 0", name="ck_training_drills_repetitions"),
        CheckConstraint("attempts_count >= 0", name="ck_training_drills_attempts_count"),
        CheckConstraint("clean_solves_count >= 0", name="ck_training_drills_clean_solves_count"),
        CheckConstraint(
            "last_result IS NULL OR last_result IN "
            "('solved', 'playable', 'hinted', 'failed', 'revealed')",
            name="ck_training_drills_last_result",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    game_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ply_number: Mapped[int] = mapped_column(Integer, nullable=False)
    fen_before: Mapped[str] = mapped_column(String(128), nullable=False)
    side_to_move: Mapped[str] = mapped_column(String(8), nullable=False)
    last_move_uci: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_move_san: Mapped[str | None] = mapped_column(String(24), nullable=True)
    played_uci: Mapped[str] = mapped_column(String(16), nullable=False)
    played_san: Mapped[str] = mapped_column(String(24), nullable=False)
    best_move_uci: Mapped[str] = mapped_column(String(16), nullable=False)
    best_move_san: Mapped[str] = mapped_column(String(24), nullable=False)
    best_line_san: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    best_line_uci: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    top_pvs_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    refutation_uci: Mapped[str | None] = mapped_column(String(16), nullable=True)
    eval_cp_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eval_mate_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    win_prob_white_before: Mapped[float] = mapped_column(Float, nullable=False)
    win_prob_loss: Mapped[float] = mapped_column(Float, nullable=False)
    classification: Mapped[str] = mapped_column(String(24), nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    is_multi_move: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    primary_theme: Mapped[str] = mapped_column(String(96), nullable=False)
    secondary_themes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    theme_tags: Mapped[str] = mapped_column(String(512), nullable=False)
    game_played_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    opponent_username: Mapped[str] = mapped_column(String(100), nullable=False)
    opening_family_key: Mapped[str | None] = mapped_column(String(96), nullable=True)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="new", server_default="new"
    )
    due_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    interval_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    ease_factor: Mapped[float] = mapped_column(
        Float, nullable=False, default=2.5, server_default="2.5"
    )
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    attempts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    clean_solves_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_result: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_practiced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="training_drills")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="training_drills")
    game: Mapped[Game] = relationship(back_populates="training_drills")
    attempts: Mapped[list[TrainingAttempt]] = relationship(
        back_populates="drill",
        cascade="all, delete-orphan",
        order_by="TrainingAttempt.attempted_at",
    )


class TrainingAttempt(Base):
    """Immutable append-only attempt & sparring history powering Verified Improvement (Spec 008)."""

    __tablename__ = "training_attempts"
    __table_args__ = (
        Index(
            "ix_training_attempts_user_theme_mode_at",
            "user_id",
            "mode",
            "primary_theme",
            "attempted_at",
        ),
        Index("ix_training_attempts_user_at", "user_id", desc("attempted_at")),
        Index("ix_training_attempts_drill_at", "drill_id", desc("attempted_at")),
        CheckConstraint("mode IN ('drill', 'sparring')", name="ck_training_attempts_mode"),
        CheckConstraint(
            "verdict IN ('solved', 'playable', 'hinted', 'failed', 'revealed', "
            "'sparring_converted', 'sparring_held', 'sparring_slipped')",
            name="ck_training_attempts_verdict",
        ),
        CheckConstraint("hints_used >= 0", name="ck_training_attempts_hints_used"),
        CheckConstraint(
            "win_prob_loss_vs_best IS NULL OR "
            "(win_prob_loss_vs_best >= 0.0 AND win_prob_loss_vs_best <= 100.0)",
            name="ck_training_attempts_wp_loss",
        ),
        CheckConstraint(
            "sparring_moves_count IS NULL OR sparring_moves_count >= 0",
            name="ck_training_attempts_sparring_moves",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("linked_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    drill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("training_drills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="drill", server_default="drill"
    )
    primary_theme: Mapped[str] = mapped_column(String(96), nullable=False)
    theme_tags: Mapped[str] = mapped_column(String(512), nullable=False)
    candidate_uci: Mapped[str | None] = mapped_column(String(16), nullable=True)
    verdict: Mapped[str] = mapped_column(String(24), nullable=False)
    hints_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    win_prob_loss_vs_best: Mapped[float | None] = mapped_column(Float, nullable=True)
    sparring_moves_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, index=True
    )

    user: Mapped[User] = relationship(back_populates="training_attempts")
    linked_account: Mapped[LinkedAccount] = relationship(back_populates="training_attempts")
    drill: Mapped[TrainingDrill] = relationship(back_populates="attempts")


class InviteRequest(Base):
    """Public invite request awaiting admin review (Spec 011)."""

    __tablename__ = "invite_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'declined')",
            name="ck_invite_requests_status",
        ),
        Index("ix_invite_requests_status_created", "status", desc("created_at")),
        Index("ix_invite_requests_email", "email"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    chesscom_username: Mapped[str | None] = mapped_column(String(100), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AuthToken(Base):
    """Hashed single-use invite and password-reset tokens (plaintext NEVER persisted)."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('invite', 'password_reset')",
            name="ck_auth_tokens_purpose",
        ),
        Index("ix_auth_tokens_email_purpose", "email", "purpose"),
        Index("ix_auth_tokens_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    invite_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("invite_requests.id", ondelete="SET NULL"), nullable=True
    )
    prefill_chesscom_username: Mapped[str | None] = mapped_column(String(100), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    user: Mapped[User | None] = relationship(
        back_populates="auth_tokens",
        foreign_keys=[user_id],
    )


class UserLLMCredential(Base):
    """Per-user encrypted Bring-Your-Own-Key (BYOK) LLM provider settings (Spec 011)."""

    __tablename__ = "user_llm_credentials"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('gemini', 'openai_compatible')",
            name="ck_user_llm_credentials_provider",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(16), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="llm_credential")


class AIUsageDaily(Base):
    """Daily UTC request counter for shared-key AI Coach quota enforcement (Spec 011)."""

    __tablename__ = "ai_usage_daily"
    __table_args__ = (
        CheckConstraint("request_count >= 0", name="ck_ai_usage_daily_request_count"),
    )

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)
    request_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="ai_usage_days")


class RepertoireDrillProgress(Base):
    """Per-user spaced-repetition progress for Repertoire Trainer opening lines & leaks."""

    __tablename__ = "repertoire_drill_progress"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "line_key",
            name="uq_repertoire_drill_progress_user_line",
        ),
        CheckConstraint(
            "color IN ('white', 'black')",
            name="ck_repertoire_drill_progress_color",
        ),
        CheckConstraint(
            "mode IN ('line', 'leaks')",
            name="ck_repertoire_drill_progress_mode",
        ),
        CheckConstraint(
            "status IN ('learning', 'review', 'mastered')",
            name="ck_repertoire_drill_progress_status",
        ),
        CheckConstraint(
            "attempts_count >= 0",
            name="ck_repertoire_drill_progress_attempts_count",
        ),
        CheckConstraint(
            "clean_completions_count >= 0",
            name="ck_repertoire_drill_progress_clean_count",
        ),
        CheckConstraint(
            "repetitions >= 0",
            name="ck_repertoire_drill_progress_repetitions",
        ),
        CheckConstraint(
            "interval_days >= 0",
            name="ck_repertoire_drill_progress_interval_days",
        ),
        Index(
            "ix_repertoire_drill_progress_user_color_due",
            "user_id",
            "color",
            "due_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    color: Mapped[str] = mapped_column(String(8), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="line")
    line_key: Mapped[str] = mapped_column(String(255), nullable=False)
    opening_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="learning", server_default="learning"
    )
    attempts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    clean_completions_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    repetitions: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    interval_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    ease_factor: Mapped[float] = mapped_column(
        Float, nullable=False, default=2.5, server_default="2.5"
    )
    due_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now
    )
    last_practiced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )


class DailyPlanCompletion(Base):
    """Per-user local-day completion marker for guided Today plan steps."""

    __tablename__ = "daily_plan_completions"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "local_date",
            "step_key",
            name="uq_daily_plan_completions_user_day_step",
        ),
        CheckConstraint(
            "step_key IN ('review_game', 'study_guide')",
            name="ck_daily_plan_completions_step_key",
        ),
        Index(
            "ix_daily_plan_completions_user_date",
            "user_id",
            "local_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    step_key: Mapped[str] = mapped_column(String(32), nullable=False)
    target_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    completed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


@event.listens_for(Game, "before_insert")
@event.listens_for(Game, "before_update")
def _sync_game_opening_family_key(_mapper: Any, _connection: Any, target: Game) -> None:
    """Keep Game.opening_family_key deterministically synchronized with opening_name & eco_code."""
    family_key, _ = resolve_opening_family(target.opening_name, target.eco_code)
    target.opening_family_key = family_key
