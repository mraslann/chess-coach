"""Canonical user_id-scoped ORM models for Chess Coach Spec 001."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(
        String(120), nullable=False, default=DEFAULT_LOCAL_USER_NAME
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    linked_accounts: Mapped[list[LinkedAccount]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    sync_runs: Mapped[list[SyncRun]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    games: Mapped[list[Game]] = relationship(back_populates="user", cascade="all, delete-orphan")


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
        Index("ix_games_user_time_class", "user_id", "time_class"),
        Index("ix_games_user_player_color", "user_id", "player_color"),
        Index("ix_games_user_player_result", "user_id", "player_result"),
        CheckConstraint("ply_count >= 0", name="ck_games_ply_count"),
        CheckConstraint(
            "white_rating IS NULL OR white_rating >= 0", name="ck_games_white_rating"
        ),
        CheckConstraint(
            "black_rating IS NULL OR black_rating >= 0", name="ck_games_black_rating"
        ),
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


class GamePly(Base):
    __tablename__ = "game_plies"
    __table_args__ = (
        UniqueConstraint("game_id", "ply_number", name="uq_game_plies_game_ply_number"),
        CheckConstraint("ply_number >= 1", name="ck_game_plies_ply_number"),
        CheckConstraint(
            "clock_remaining_sec IS NULL OR clock_remaining_sec >= 0.0",
            name="ck_game_plies_clock_remaining_sec",
        ),
        CheckConstraint(
            "time_spent_sec IS NULL OR time_spent_sec >= 0.0",
            name="ck_game_plies_time_spent_sec",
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

    game: Mapped[Game] = relationship(back_populates="plies")
