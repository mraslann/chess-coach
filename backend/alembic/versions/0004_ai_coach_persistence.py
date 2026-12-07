"""AI Coach persistence tables (Spec 005): reviews, overview briefs, threads & messages.

Revision ID: 0004_ai_coach_persistence
Revises: 0003_player_overview_trends
Create Date: 2026-12-07 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_ai_coach_persistence"
down_revision: str | None = "0003_player_overview_trends"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "game_coaching_reviews",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("analysis_depth_snapshot", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("analysis_analyzed_at_snapshot", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_label", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("review_json", sa.JSON(), nullable=False),
        sa.Column("audit_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "analysis_depth_snapshot >= 0",
            name="ck_game_coaching_reviews_analysis_depth_snapshot",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id", name="uq_game_coaching_reviews_game_id"),
    )
    op.create_index(
        "ix_game_coaching_reviews_user_id",
        "game_coaching_reviews",
        ["user_id"],
    )
    op.create_index(
        "ix_game_coaching_reviews_linked_account_id",
        "game_coaching_reviews",
        ["linked_account_id"],
    )
    op.create_index(
        "ix_game_coaching_reviews_user_account",
        "game_coaching_reviews",
        ["user_id", "linked_account_id"],
    )

    op.create_table(
        "overview_coach_briefs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("slice_key", sa.String(length=128), nullable=False),
        sa.Column("time_class", sa.String(length=16), nullable=False),
        sa.Column("color", sa.String(length=8), nullable=False),
        sa.Column("rated", sa.String(length=16), nullable=False),
        sa.Column("window", sa.String(length=24), nullable=False),
        sa.Column("snapshot_overall_games", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot_analyzed_games", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot_max_played_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snapshot_max_game_id", sa.Integer(), nullable=True),
        sa.Column("provider_label", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("brief_json", sa.JSON(), nullable=False),
        sa.Column("audit_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "time_class IN ('all', 'rapid', 'blitz', 'bullet', 'daily')",
            name="ck_overview_coach_briefs_time_class",
        ),
        sa.CheckConstraint(
            "color IN ('both', 'white', 'black')",
            name="ck_overview_coach_briefs_color",
        ),
        sa.CheckConstraint(
            "rated IN ('rated_only', 'all')",
            name="ck_overview_coach_briefs_rated",
        ),
        sa.CheckConstraint(
            "\"window\" IN ('last_30_games', 'last_50_games', 'last_30_days', 'last_90_days')",
            name="ck_overview_coach_briefs_window",
        ),
        sa.CheckConstraint(
            "snapshot_overall_games >= 0",
            name="ck_overview_coach_briefs_snapshot_overall_games",
        ),
        sa.CheckConstraint(
            "snapshot_analyzed_games >= 0",
            name="ck_overview_coach_briefs_snapshot_analyzed_games",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "linked_account_id",
            "slice_key",
            name="uq_overview_coach_briefs_account_slice",
        ),
    )
    op.create_index(
        "ix_overview_coach_briefs_user_id",
        "overview_coach_briefs",
        ["user_id"],
    )
    op.create_index(
        "ix_overview_coach_briefs_linked_account_id",
        "overview_coach_briefs",
        ["linked_account_id"],
    )
    op.create_index(
        "ix_overview_coach_briefs_user_account",
        "overview_coach_briefs",
        ["user_id", "linked_account_id"],
    )

    op.create_table(
        "coaching_threads",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=True),
        sa.Column("slice_key", sa.String(length=128), nullable=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "scope IN ('game', 'overview')",
            name="ck_coaching_threads_scope",
        ),
        sa.CheckConstraint(
            "(scope = 'game' AND game_id IS NOT NULL AND slice_key IS NULL) "
            "OR (scope = 'overview' AND slice_key IS NOT NULL AND game_id IS NULL)",
            name="ck_coaching_threads_scope_target",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_coaching_threads_user_id", "coaching_threads", ["user_id"])
    op.create_index(
        "ix_coaching_threads_linked_account_id", "coaching_threads", ["linked_account_id"]
    )
    op.create_index("ix_coaching_threads_game_id", "coaching_threads", ["game_id"])
    op.create_index("ix_coaching_threads_slice_key", "coaching_threads", ["slice_key"])
    op.create_index(
        "ix_coaching_threads_account_game",
        "coaching_threads",
        ["linked_account_id", "game_id", sa.text("updated_at DESC")],
    )
    op.create_index(
        "ix_coaching_threads_account_slice",
        "coaching_threads",
        ["linked_account_id", "slice_key", sa.text("updated_at DESC")],
    )

    op.create_table(
        "coaching_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("thread_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("anchor_ply", sa.Integer(), nullable=True),
        sa.Column("anchor_label", sa.String(length=64), nullable=True),
        sa.Column("anchor_fen", sa.String(length=128), nullable=True),
        sa.Column("variation_moves_uci", sa.JSON(), nullable=True),
        sa.Column("attachments_json", sa.JSON(), nullable=True),
        sa.Column("provider_label", sa.String(length=64), nullable=True),
        sa.Column("model_name", sa.String(length=128), nullable=True),
        sa.Column("audit_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_coaching_messages_role",
        ),
        sa.CheckConstraint(
            "anchor_ply IS NULL OR anchor_ply >= 0",
            name="ck_coaching_messages_anchor_ply",
        ),
        sa.ForeignKeyConstraint(["thread_id"], ["coaching_threads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_coaching_messages_thread_id", "coaching_messages", ["thread_id"])
    op.create_index("ix_coaching_messages_user_id", "coaching_messages", ["user_id"])
    op.create_index(
        "ix_coaching_messages_linked_account_id", "coaching_messages", ["linked_account_id"]
    )
    op.create_index(
        "ix_coaching_messages_thread_id_id",
        "coaching_messages",
        ["thread_id", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_coaching_messages_thread_id_id", table_name="coaching_messages")
    op.drop_index("ix_coaching_messages_linked_account_id", table_name="coaching_messages")
    op.drop_index("ix_coaching_messages_user_id", table_name="coaching_messages")
    op.drop_index("ix_coaching_messages_thread_id", table_name="coaching_messages")
    op.drop_table("coaching_messages")

    op.drop_index("ix_coaching_threads_account_slice", table_name="coaching_threads")
    op.drop_index("ix_coaching_threads_account_game", table_name="coaching_threads")
    op.drop_index("ix_coaching_threads_slice_key", table_name="coaching_threads")
    op.drop_index("ix_coaching_threads_game_id", table_name="coaching_threads")
    op.drop_index("ix_coaching_threads_linked_account_id", table_name="coaching_threads")
    op.drop_index("ix_coaching_threads_user_id", table_name="coaching_threads")
    op.drop_table("coaching_threads")

    op.drop_index("ix_overview_coach_briefs_user_account", table_name="overview_coach_briefs")
    op.drop_index("ix_overview_coach_briefs_linked_account_id", table_name="overview_coach_briefs")
    op.drop_index("ix_overview_coach_briefs_user_id", table_name="overview_coach_briefs")
    op.drop_table("overview_coach_briefs")

    op.drop_index("ix_game_coaching_reviews_user_account", table_name="game_coaching_reviews")
    op.drop_index("ix_game_coaching_reviews_linked_account_id", table_name="game_coaching_reviews")
    op.drop_index("ix_game_coaching_reviews_user_id", table_name="game_coaching_reviews")
    op.drop_table("game_coaching_reviews")
