"""Deterministic Stockfish analysis pipeline tables and game_plies enrichments (Spec 002).

Revision ID: 0002_stockfish_analysis_pipeline
Revises: 0001_initial_foundation
Create Date: 2026-12-03 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_stockfish_analysis_pipeline"
down_revision: str | None = "0001_initial_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analysis_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "background_paused",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "default_depth_preset",
            sa.String(length=16),
            nullable=False,
            server_default="standard",
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "default_depth_preset IN ('standard', 'deep')",
            name="ck_analysis_settings_default_depth_preset",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_analysis_settings_user_id"),
    )

    op.create_table(
        "analysis_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "depth_preset",
            sa.String(length=16),
            nullable=False,
            server_default="standard",
        ),
        sa.Column("target_depth", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "depth_preset IN ('standard', 'deep')",
            name="ck_analysis_jobs_depth_preset",
        ),
        sa.CheckConstraint("target_depth >= 1", name="ck_analysis_jobs_target_depth"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_analysis_jobs_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_analysis_jobs_attempts"),
        sa.CheckConstraint("max_attempts >= 1", name="ck_analysis_jobs_max_attempts"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_jobs_user_id", "analysis_jobs", ["user_id"])
    op.create_index("ix_analysis_jobs_game_id", "analysis_jobs", ["game_id"])
    op.create_index("ix_analysis_jobs_user_status", "analysis_jobs", ["user_id", "status"])
    op.create_index(
        "ix_analysis_jobs_claim_order",
        "analysis_jobs",
        ["status", sa.text("priority DESC"), "created_at", "id"],
    )
    op.create_index(
        "uq_analysis_jobs_one_active_per_game",
        "analysis_jobs",
        ["game_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )

    op.create_table(
        "game_analysis_summaries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("engine_name", sa.String(length=120), nullable=False),
        sa.Column("analysis_depth", sa.Integer(), nullable=False),
        sa.Column("multipv_count", sa.Integer(), nullable=False),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("initial_eval_cp", sa.Integer(), nullable=True),
        sa.Column("initial_eval_mate", sa.Integer(), nullable=True),
        sa.Column("initial_eval_win_prob_white", sa.Float(), nullable=True),
        sa.Column("player_accuracy", sa.Float(), nullable=True),
        sa.Column("opponent_accuracy", sa.Float(), nullable=True),
        sa.Column("opening_accuracy", sa.Float(), nullable=True),
        sa.Column("middlegame_accuracy", sa.Float(), nullable=True),
        sa.Column("endgame_accuracy", sa.Float(), nullable=True),
        sa.Column("player_acpl", sa.Float(), nullable=True),
        sa.Column("best_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("good_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("inaccuracy_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mistake_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blunder_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("missed_opportunity_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("critical_moments_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("time_trouble_moves_count", sa.Integer(), nullable=True),
        sa.Column("peak_win_prob", sa.Float(), nullable=True),
        sa.Column("worst_win_prob", sa.Float(), nullable=True),
        sa.Column("peak_advantage_cp", sa.Integer(), nullable=True),
        sa.Column("worst_deficit_cp", sa.Integer(), nullable=True),
        sa.CheckConstraint("analysis_depth >= 0", name="ck_game_analysis_summaries_analysis_depth"),
        sa.CheckConstraint("multipv_count >= 1", name="ck_game_analysis_summaries_multipv_count"),
        sa.CheckConstraint(
            "initial_eval_win_prob_white IS NULL OR "
            "(initial_eval_win_prob_white >= 0.0 AND initial_eval_win_prob_white <= 100.0)",
            name="ck_game_analysis_summaries_initial_wp",
        ),
        sa.CheckConstraint(
            "player_accuracy IS NULL OR (player_accuracy >= 0.0 AND player_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_player_accuracy",
        ),
        sa.CheckConstraint(
            "opponent_accuracy IS NULL OR "
            "(opponent_accuracy >= 0.0 AND opponent_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_opponent_accuracy",
        ),
        sa.CheckConstraint(
            "opening_accuracy IS NULL OR (opening_accuracy >= 0.0 AND opening_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_opening_accuracy",
        ),
        sa.CheckConstraint(
            "middlegame_accuracy IS NULL OR "
            "(middlegame_accuracy >= 0.0 AND middlegame_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_middlegame_accuracy",
        ),
        sa.CheckConstraint(
            "endgame_accuracy IS NULL OR (endgame_accuracy >= 0.0 AND endgame_accuracy <= 100.0)",
            name="ck_game_analysis_summaries_endgame_accuracy",
        ),
        sa.CheckConstraint(
            "player_acpl IS NULL OR player_acpl >= 0.0",
            name="ck_game_analysis_summaries_player_acpl",
        ),
        sa.CheckConstraint("best_count >= 0", name="ck_game_analysis_summaries_best_count"),
        sa.CheckConstraint("good_count >= 0", name="ck_game_analysis_summaries_good_count"),
        sa.CheckConstraint(
            "inaccuracy_count >= 0", name="ck_game_analysis_summaries_inaccuracy_count"
        ),
        sa.CheckConstraint("mistake_count >= 0", name="ck_game_analysis_summaries_mistake_count"),
        sa.CheckConstraint("blunder_count >= 0", name="ck_game_analysis_summaries_blunder_count"),
        sa.CheckConstraint(
            "missed_opportunity_count >= 0",
            name="ck_game_analysis_summaries_missed_opportunity_count",
        ),
        sa.CheckConstraint(
            "critical_moments_count >= 0",
            name="ck_game_analysis_summaries_critical_moments_count",
        ),
        sa.CheckConstraint(
            "time_trouble_moves_count IS NULL OR time_trouble_moves_count >= 0",
            name="ck_game_analysis_summaries_time_trouble_moves_count",
        ),
        sa.CheckConstraint(
            "peak_win_prob IS NULL OR (peak_win_prob >= 0.0 AND peak_win_prob <= 100.0)",
            name="ck_game_analysis_summaries_peak_win_prob",
        ),
        sa.CheckConstraint(
            "worst_win_prob IS NULL OR (worst_win_prob >= 0.0 AND worst_win_prob <= 100.0)",
            name="ck_game_analysis_summaries_worst_win_prob",
        ),
        sa.CheckConstraint(
            "peak_advantage_cp IS NULL OR "
            "(peak_advantage_cp >= -1000 AND peak_advantage_cp <= 1000)",
            name="ck_game_analysis_summaries_peak_advantage_cp",
        ),
        sa.CheckConstraint(
            "worst_deficit_cp IS NULL OR (worst_deficit_cp >= -1000 AND worst_deficit_cp <= 1000)",
            name="ck_game_analysis_summaries_worst_deficit_cp",
        ),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("game_id", name="uq_game_analysis_summaries_game_id"),
    )

    op.create_index("ix_games_user_analysis_status", "games", ["user_id", "analysis_status"])

    with op.batch_alter_table("game_plies") as batch_op:
        batch_op.add_column(sa.Column("eval_cp", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("eval_mate", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("eval_win_prob_white", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("win_prob_loss", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("cpl", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("best_move_uci", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("best_move_san", sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column("top_pvs", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("phase", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("classification", sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column("is_critical", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("is_time_trouble", sa.Boolean(), nullable=True))

        batch_op.create_check_constraint(
            "ck_game_plies_eval_win_prob_white",
            "eval_win_prob_white IS NULL OR "
            "(eval_win_prob_white >= 0.0 AND eval_win_prob_white <= 100.0)",
        )
        batch_op.create_check_constraint(
            "ck_game_plies_win_prob_loss",
            "win_prob_loss IS NULL OR (win_prob_loss >= 0.0 AND win_prob_loss <= 100.0)",
        )
        batch_op.create_check_constraint("ck_game_plies_cpl", "cpl IS NULL OR cpl >= 0")
        batch_op.create_check_constraint(
            "ck_game_plies_phase",
            "phase IS NULL OR phase IN ('opening', 'middlegame', 'endgame')",
        )
        batch_op.create_check_constraint(
            "ck_game_plies_classification",
            "classification IS NULL OR classification IN "
            "('best', 'good', 'inaccuracy', 'mistake', 'blunder', 'missed_opportunity')",
        )


def downgrade() -> None:
    with op.batch_alter_table("game_plies") as batch_op:
        batch_op.drop_constraint("ck_game_plies_classification", type_="check")
        batch_op.drop_constraint("ck_game_plies_phase", type_="check")
        batch_op.drop_constraint("ck_game_plies_cpl", type_="check")
        batch_op.drop_constraint("ck_game_plies_win_prob_loss", type_="check")
        batch_op.drop_constraint("ck_game_plies_eval_win_prob_white", type_="check")

        batch_op.drop_column("is_time_trouble")
        batch_op.drop_column("is_critical")
        batch_op.drop_column("classification")
        batch_op.drop_column("phase")
        batch_op.drop_column("top_pvs")
        batch_op.drop_column("best_move_san")
        batch_op.drop_column("best_move_uci")
        batch_op.drop_column("cpl")
        batch_op.drop_column("win_prob_loss")
        batch_op.drop_column("eval_win_prob_white")
        batch_op.drop_column("eval_mate")
        batch_op.drop_column("eval_cp")

    op.drop_index("ix_games_user_analysis_status", table_name="games")
    op.drop_table("game_analysis_summaries")
    op.drop_index("uq_analysis_jobs_one_active_per_game", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_claim_order", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_user_status", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_game_id", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_user_id", table_name="analysis_jobs")
    op.drop_table("analysis_jobs")
    op.drop_table("analysis_settings")
