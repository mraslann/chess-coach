"""Initial foundation schema for Spec 001.

Revision ID: 0001_initial_foundation
Revises:
Create Date: 2026-12-02 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_users_slug"),
    )

    op.create_table(
        "linked_accounts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("normalized_username", sa.String(length=100), nullable=False),
        sa.Column("display_username", sa.String(length=100), nullable=False),
        sa.Column("platform_profile_url", sa.String(length=500), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "platform",
            "normalized_username",
            name="uq_linked_accounts_user_platform_username",
        ),
    )
    op.create_index("ix_linked_accounts_user_id", "linked_accounts", ["user_id"])

    op.create_table(
        "archive_sync_states",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("archive_url", sa.String(length=500), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("etag", sa.String(length=255), nullable=True),
        sa.Column("last_modified", sa.String(length=255), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("games_count", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("year >= 1990 AND year <= 2100", name="ck_archive_sync_states_year"),
        sa.CheckConstraint("month >= 1 AND month <= 12", name="ck_archive_sync_states_month"),
        sa.CheckConstraint("games_count >= 0", name="ck_archive_sync_states_games_count"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "linked_account_id",
            "archive_url",
            name="uq_archive_sync_states_account_url",
        ),
    )
    op.create_index(
        "ix_archive_sync_states_linked_account_id",
        "archive_sync_states",
        ["linked_account_id"],
    )
    op.create_index(
        "ix_archive_sync_states_account_year_month",
        "archive_sync_states",
        ["linked_account_id", "year", "month"],
    )

    op.create_table(
        "sync_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="incremental"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archives_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("archives_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("archives_unchanged", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("games_imported", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("games_skipped_duplicate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("games_skipped_variant", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("games_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.CheckConstraint("archives_total >= 0", name="ck_sync_runs_archives_total"),
        sa.CheckConstraint("archives_processed >= 0", name="ck_sync_runs_archives_processed"),
        sa.CheckConstraint("archives_unchanged >= 0", name="ck_sync_runs_archives_unchanged"),
        sa.CheckConstraint("games_imported >= 0", name="ck_sync_runs_games_imported"),
        sa.CheckConstraint(
            "games_skipped_duplicate >= 0", name="ck_sync_runs_games_skipped_duplicate"
        ),
        sa.CheckConstraint("games_skipped_variant >= 0", name="ck_sync_runs_games_skipped_variant"),
        sa.CheckConstraint("games_failed >= 0", name="ck_sync_runs_games_failed"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sync_runs_user_id", "sync_runs", ["user_id"])
    op.create_index("ix_sync_runs_linked_account_id", "sync_runs", ["linked_account_id"])
    op.create_index(
        "uq_sync_runs_one_active_per_account",
        "sync_runs",
        ["linked_account_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )

    op.create_table(
        "games",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("external_game_id", sa.String(length=255), nullable=False),
        sa.Column("external_url", sa.String(length=500), nullable=False),
        sa.Column("played_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("time_class", sa.String(length=16), nullable=False),
        sa.Column("time_control", sa.String(length=64), nullable=False),
        sa.Column("rated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("rules", sa.String(length=32), nullable=False, server_default="chess"),
        sa.Column("initial_fen", sa.String(length=128), nullable=True),
        sa.Column("player_color", sa.String(length=8), nullable=False),
        sa.Column("white_username", sa.String(length=100), nullable=False),
        sa.Column("white_rating", sa.Integer(), nullable=True),
        sa.Column("black_username", sa.String(length=100), nullable=False),
        sa.Column("black_rating", sa.Integer(), nullable=True),
        sa.Column("player_result", sa.String(length=8), nullable=False),
        sa.Column("termination", sa.String(length=32), nullable=False),
        sa.Column("eco_code", sa.String(length=16), nullable=True),
        sa.Column("opening_name", sa.String(length=255), nullable=True),
        sa.Column("ply_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pgn", sa.Text(), nullable=False),
        sa.Column(
            "analysis_status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("ply_count >= 0", name="ck_games_ply_count"),
        sa.CheckConstraint(
            "white_rating IS NULL OR white_rating >= 0", name="ck_games_white_rating"
        ),
        sa.CheckConstraint(
            "black_rating IS NULL OR black_rating >= 0", name="ck_games_black_rating"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "platform",
            "external_game_id",
            name="uq_games_user_platform_external_id",
        ),
    )
    op.create_index("ix_games_linked_account_id", "games", ["linked_account_id"])
    op.create_index("ix_games_played_at", "games", ["played_at"])
    op.create_index("ix_games_eco_code", "games", ["eco_code"])
    op.create_index(
        "ix_games_user_played_at_id_desc",
        "games",
        ["user_id", sa.text("played_at DESC"), sa.text("id DESC")],
    )
    op.create_index("ix_games_user_time_class", "games", ["user_id", "time_class"])
    op.create_index("ix_games_user_player_color", "games", ["user_id", "player_color"])
    op.create_index("ix_games_user_player_result", "games", ["user_id", "player_result"])

    op.create_table(
        "game_plies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("ply_number", sa.Integer(), nullable=False),
        sa.Column("side_to_move", sa.String(length=8), nullable=False),
        sa.Column("san", sa.String(length=24), nullable=False),
        sa.Column("uci", sa.String(length=16), nullable=False),
        sa.Column("fen", sa.String(length=128), nullable=False),
        sa.Column("clock_remaining_sec", sa.Float(), nullable=True),
        sa.Column("time_spent_sec", sa.Float(), nullable=True),
        sa.CheckConstraint("ply_number >= 1", name="ck_game_plies_ply_number"),
        sa.CheckConstraint(
            "clock_remaining_sec IS NULL OR clock_remaining_sec >= 0.0",
            name="ck_game_plies_clock_remaining_sec",
        ),
        sa.CheckConstraint(
            "time_spent_sec IS NULL OR time_spent_sec >= 0.0",
            name="ck_game_plies_time_spent_sec",
        ),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id", "ply_number", name="uq_game_plies_game_ply_number"),
    )
    op.create_index("ix_game_plies_game_id", "game_plies", ["game_id"])


def downgrade() -> None:
    op.drop_table("game_plies")
    op.drop_table("games")
    op.drop_index("uq_sync_runs_one_active_per_account", table_name="sync_runs")
    op.drop_table("sync_runs")
    op.drop_table("archive_sync_states")
    op.drop_table("linked_accounts")
    op.drop_table("users")
