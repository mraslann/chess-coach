"""Mistake-replay drills, Quiz Me study & Verified Improvement Loop (Spec 008).

Revision ID: 0008_mistake_drills_loop
Revises: 0007_study_guides_tactics
Create Date: 2026-12-15 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_mistake_drills_loop"
down_revision: str | None = "0007_study_guides_tactics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add drills_harvested_version marker on game_analysis_summaries (zero full-archive scan)
    with op.batch_alter_table("game_analysis_summaries") as batch_op:
        batch_op.add_column(
            sa.Column("drills_harvested_version", sa.Integer(), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_drills_harvested_version",
            "drills_harvested_version IS NULL OR drills_harvested_version >= 1",
        )
        batch_op.create_index(
            "ix_game_analysis_summaries_drills_harvested_ver",
            ["drills_harvested_version", "game_id"],
            unique=False,
        )

    # 2. Create training_drills table with strict ON DELETE CASCADE & SM-2 constraints
    op.create_table(
        "training_drills",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("ply_number", sa.Integer(), nullable=False),
        sa.Column("fen_before", sa.String(length=128), nullable=False),
        sa.Column("side_to_move", sa.String(length=8), nullable=False),
        sa.Column("last_move_uci", sa.String(length=16), nullable=True),
        sa.Column("last_move_san", sa.String(length=24), nullable=True),
        sa.Column("played_uci", sa.String(length=16), nullable=False),
        sa.Column("played_san", sa.String(length=24), nullable=False),
        sa.Column("best_move_uci", sa.String(length=16), nullable=False),
        sa.Column("best_move_san", sa.String(length=24), nullable=False),
        sa.Column("best_line_san", sa.JSON(), nullable=True),
        sa.Column("best_line_uci", sa.JSON(), nullable=True),
        sa.Column("top_pvs_json", sa.JSON(), nullable=True),
        sa.Column("refutation_uci", sa.String(length=16), nullable=True),
        sa.Column("eval_cp_before", sa.Integer(), nullable=True),
        sa.Column("eval_mate_before", sa.Integer(), nullable=True),
        sa.Column("win_prob_white_before", sa.Float(), nullable=False),
        sa.Column("win_prob_loss", sa.Float(), nullable=False),
        sa.Column("classification", sa.String(length=24), nullable=False),
        sa.Column("phase", sa.String(length=16), nullable=False),
        sa.Column(
            "is_multi_move",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("category", sa.String(length=24), nullable=False),
        sa.Column("primary_theme", sa.String(length=96), nullable=False),
        sa.Column("secondary_themes", sa.JSON(), nullable=False),
        sa.Column("theme_tags", sa.String(length=512), nullable=False),
        sa.Column("game_played_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opponent_username", sa.String(length=100), nullable=False),
        sa.Column("opening_family_key", sa.String(length=96), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="new",
        ),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ease_factor", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("repetitions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempts_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("clean_solves_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_result", sa.String(length=16), nullable=True),
        sa.Column("last_practiced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id", "ply_number", name="uq_training_drills_game_ply"),
        sa.CheckConstraint("ply_number >= 1", name="ck_training_drills_ply_number"),
        sa.CheckConstraint(
            "side_to_move IN ('white', 'black')",
            name="ck_training_drills_side_to_move",
        ),
        sa.CheckConstraint(
            "win_prob_white_before >= 0.0 AND win_prob_white_before <= 100.0",
            name="ck_training_drills_wp_white_before",
        ),
        sa.CheckConstraint(
            "win_prob_loss >= 0.0 AND win_prob_loss <= 100.0",
            name="ck_training_drills_win_prob_loss",
        ),
        sa.CheckConstraint(
            "classification IN ('blunder', 'mistake', 'missed_opportunity')",
            name="ck_training_drills_classification",
        ),
        sa.CheckConstraint(
            "phase IN ('opening', 'middlegame', 'endgame')",
            name="ck_training_drills_phase",
        ),
        sa.CheckConstraint(
            "category IN ('tactics', 'strategic', 'endgames', 'openings')",
            name="ck_training_drills_category",
        ),
        sa.CheckConstraint(
            "status IN ('new', 'learning', 'review', 'mastered', 'suspended')",
            name="ck_training_drills_status",
        ),
        sa.CheckConstraint("interval_days >= 0", name="ck_training_drills_interval_days"),
        sa.CheckConstraint(
            "ease_factor >= 1.3 AND ease_factor <= 3.0",
            name="ck_training_drills_ease_factor",
        ),
        sa.CheckConstraint("repetitions >= 0", name="ck_training_drills_repetitions"),
        sa.CheckConstraint("attempts_count >= 0", name="ck_training_drills_attempts_count"),
        sa.CheckConstraint(
            "clean_solves_count >= 0", name="ck_training_drills_clean_solves_count"
        ),
        sa.CheckConstraint(
            "last_result IS NULL OR last_result IN "
            "('solved', 'playable', 'hinted', 'failed', 'revealed')",
            name="ck_training_drills_last_result",
        ),
    )
    op.create_index("ix_training_drills_user_id", "training_drills", ["user_id"])
    op.create_index(
        "ix_training_drills_linked_account_id", "training_drills", ["linked_account_id"]
    )
    op.create_index("ix_training_drills_game_id", "training_drills", ["game_id"])
    op.create_index(
        "ix_training_drills_user_status_due",
        "training_drills",
        ["user_id", "status", "due_at"],
    )
    op.create_index(
        "ix_training_drills_user_category_due",
        "training_drills",
        ["user_id", "category", "status", "due_at"],
    )
    op.create_index(
        "ix_training_drills_user_theme_due",
        "training_drills",
        ["user_id", "primary_theme", "status", "due_at"],
    )
    op.create_index(
        "ix_training_drills_user_game_played_at",
        "training_drills",
        ["user_id", sa.text("game_played_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_training_drills_user_fen_best",
        "training_drills",
        ["user_id", "fen_before", "best_move_uci"],
    )

    # 3. Create training_attempts table with snapshotted theme_tags (VARCHAR(512))
    op.create_table(
        "training_attempts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("drill_id", sa.Integer(), nullable=False),
        sa.Column(
            "mode",
            sa.String(length=16),
            nullable=False,
            server_default="drill",
        ),
        sa.Column("primary_theme", sa.String(length=96), nullable=False),
        sa.Column("theme_tags", sa.String(length=512), nullable=False),
        sa.Column("candidate_uci", sa.String(length=16), nullable=True),
        sa.Column("verdict", sa.String(length=24), nullable=False),
        sa.Column("hints_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("win_prob_loss_vs_best", sa.Float(), nullable=True),
        sa.Column("sparring_moves_count", sa.Integer(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["drill_id"], ["training_drills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("mode IN ('drill', 'sparring')", name="ck_training_attempts_mode"),
        sa.CheckConstraint(
            "verdict IN ('solved', 'playable', 'hinted', 'failed', 'revealed', "
            "'sparring_converted', 'sparring_held', 'sparring_slipped')",
            name="ck_training_attempts_verdict",
        ),
        sa.CheckConstraint("hints_used >= 0", name="ck_training_attempts_hints_used"),
        sa.CheckConstraint(
            "win_prob_loss_vs_best IS NULL OR "
            "(win_prob_loss_vs_best >= 0.0 AND win_prob_loss_vs_best <= 100.0)",
            name="ck_training_attempts_wp_loss",
        ),
        sa.CheckConstraint(
            "sparring_moves_count IS NULL OR sparring_moves_count >= 0",
            name="ck_training_attempts_sparring_moves",
        ),
    )
    op.create_index("ix_training_attempts_user_id", "training_attempts", ["user_id"])
    op.create_index(
        "ix_training_attempts_linked_account_id",
        "training_attempts",
        ["linked_account_id"],
    )
    op.create_index("ix_training_attempts_drill_id", "training_attempts", ["drill_id"])
    op.create_index("ix_training_attempts_attempted_at", "training_attempts", ["attempted_at"])
    op.create_index(
        "ix_training_attempts_user_theme_mode_at",
        "training_attempts",
        ["user_id", "mode", "primary_theme", "attempted_at"],
    )
    op.create_index(
        "ix_training_attempts_user_at",
        "training_attempts",
        ["user_id", sa.text("attempted_at DESC")],
    )
    op.create_index(
        "ix_training_attempts_drill_at",
        "training_attempts",
        ["drill_id", sa.text("attempted_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("training_attempts")
    op.drop_table("training_drills")

    with op.batch_alter_table("game_analysis_summaries") as batch_op:
        batch_op.drop_index("ix_game_analysis_summaries_drills_harvested_ver")
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_drills_harvested_version", type_="check"
        )
        batch_op.drop_column("drills_harvested_version")
