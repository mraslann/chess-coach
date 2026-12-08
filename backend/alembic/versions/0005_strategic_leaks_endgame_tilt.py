"""Strategic leaks, endgame playbook persistence & live started_at (Spec 006).

Revision ID: 0005_strategic_leaks_tilt
Revises: 0004_ai_coach_persistence
Create Date: 2026-12-08 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.analysis.backfill_patterns import (
    backfill_game_patterns_and_endgames,
    backfill_started_at,
)

revision: str = "0005_strategic_leaks_tilt"
down_revision: str | None = "0004_ai_coach_persistence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add nullable started_at on games for true inter-game session breaks (P0-3)
    with op.batch_alter_table("games") as batch_op:
        batch_op.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))

    # 2. Extend game_analysis_summaries with endgame & error-nature rollups
    with op.batch_alter_table("game_analysis_summaries") as batch_op:
        batch_op.add_column(sa.Column("endgame_entry_type", sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column("endgame_final_type", sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column("endgame_entry_ply", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("endgame_peak_wp", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("endgame_worst_wp", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("tactical_oversight_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("positional_leak_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("calculation_error_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("patterns_version", sa.Integer(), nullable=True))

        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_endgame_entry_type",
            "endgame_entry_type IS NULL OR endgame_entry_type IN "
            "('Non-endgame', 'Pawn', 'Rook', 'Minor-piece', 'Rook+Minor', 'Queen')",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_endgame_final_type",
            "endgame_final_type IS NULL OR endgame_final_type IN "
            "('Non-endgame', 'Pawn', 'Rook', 'Minor-piece', 'Rook+Minor', 'Queen')",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_endgame_entry_ply",
            "endgame_entry_ply IS NULL OR endgame_entry_ply >= 1",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_endgame_peak_wp",
            "endgame_peak_wp IS NULL OR (endgame_peak_wp >= 0.0 AND endgame_peak_wp <= 100.0)",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_endgame_worst_wp",
            "endgame_worst_wp IS NULL OR (endgame_worst_wp >= 0.0 AND endgame_worst_wp <= 100.0)",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_tactical_oversight_count",
            "tactical_oversight_count IS NULL OR tactical_oversight_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_positional_leak_count",
            "positional_leak_count IS NULL OR positional_leak_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_calculation_error_count",
            "calculation_error_count IS NULL OR calculation_error_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_patterns_version",
            "patterns_version IS NULL OR patterns_version >= 1",
        )

    op.create_index(
        "ix_game_analysis_summaries_endgame_entry_type",
        "game_analysis_summaries",
        ["endgame_entry_type", "game_id"],
    )
    op.create_index(
        "ix_game_analysis_summaries_endgame_final_type",
        "game_analysis_summaries",
        ["endgame_final_type", "game_id"],
    )

    # 3. Create game_error_patterns with user_id + linked_account_id + game_id ON DELETE CASCADE
    op.create_table(
        "game_error_patterns",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("ply_number", sa.Integer(), nullable=False),
        sa.Column("pattern_kind", sa.String(length=24), nullable=False),
        sa.Column("pattern_key", sa.String(length=48), nullable=False),
        sa.Column("phase", sa.String(length=16), nullable=False),
        sa.Column("win_prob_loss", sa.Float(), nullable=False),
        sa.CheckConstraint("ply_number >= 1", name="ck_game_error_patterns_ply_number"),
        sa.CheckConstraint(
            "pattern_kind IN ('error_nature', 'strategic_motif')",
            name="ck_game_error_patterns_pattern_kind",
        ),
        sa.CheckConstraint(
            "(pattern_kind = 'error_nature' AND pattern_key IN "
            "('one_move_tactical_oversight', 'quiet_positional_leak', 'deeper_calculation_error')) "
            "OR (pattern_kind = 'strategic_motif' AND pattern_key IN "
            "('gave_up_bishop_pair_open', 'weakened_castled_king', 'traded_down_when_behind', "
            "'avoided_simplification_when_ahead', 'bad_endgame_transition', "
            "'delayed_development_or_castling'))",
            name="ck_game_error_patterns_kind_key",
        ),
        sa.CheckConstraint(
            "phase IN ('opening', 'middlegame', 'endgame')",
            name="ck_game_error_patterns_phase",
        ),
        sa.CheckConstraint(
            "win_prob_loss >= 0.0 AND win_prob_loss <= 100.0",
            name="ck_game_error_patterns_win_prob_loss",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["linked_account_id"], ["linked_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "game_id",
            "ply_number",
            "pattern_kind",
            "pattern_key",
            name="uq_game_error_patterns_game_ply_kind_key",
        ),
    )
    op.create_index("ix_game_error_patterns_user_id", "game_error_patterns", ["user_id"])
    op.create_index(
        "ix_game_error_patterns_linked_account_id",
        "game_error_patterns",
        ["linked_account_id"],
    )
    op.create_index("ix_game_error_patterns_game_id", "game_error_patterns", ["game_id"])
    op.create_index(
        "ix_game_error_patterns_user_kind_key_game",
        "game_error_patterns",
        ["user_id", "pattern_kind", "pattern_key", "game_id"],
    )
    op.create_index(
        "ix_game_error_patterns_user_account_game",
        "game_error_patterns",
        ["user_id", "linked_account_id", "game_id"],
    )

    # 4. Run Core-table-isolated zero-Stockfish backfills
    conn = op.get_bind()
    backfill_started_at(conn)
    backfill_game_patterns_and_endgames(conn, target_version=1)


def downgrade() -> None:
    op.drop_index("ix_game_error_patterns_user_account_game", table_name="game_error_patterns")
    op.drop_index("ix_game_error_patterns_user_kind_key_game", table_name="game_error_patterns")
    op.drop_index("ix_game_error_patterns_game_id", table_name="game_error_patterns")
    op.drop_index("ix_game_error_patterns_linked_account_id", table_name="game_error_patterns")
    op.drop_index("ix_game_error_patterns_user_id", table_name="game_error_patterns")
    op.drop_table("game_error_patterns")

    op.drop_index(
        "ix_game_analysis_summaries_endgame_final_type",
        table_name="game_analysis_summaries",
    )
    op.drop_index(
        "ix_game_analysis_summaries_endgame_entry_type",
        table_name="game_analysis_summaries",
    )

    with op.batch_alter_table("game_analysis_summaries") as batch_op:
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_patterns_version", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_calculation_error_count", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_positional_leak_count", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_tactical_oversight_count", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_endgame_worst_wp", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_endgame_peak_wp", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_endgame_entry_ply", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_endgame_final_type", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_endgame_entry_type", type_="check"
        )

        batch_op.drop_column("patterns_version")
        batch_op.drop_column("calculation_error_count")
        batch_op.drop_column("positional_leak_count")
        batch_op.drop_column("tactical_oversight_count")
        batch_op.drop_column("endgame_worst_wp")
        batch_op.drop_column("endgame_peak_wp")
        batch_op.drop_column("endgame_entry_ply")
        batch_op.drop_column("endgame_final_type")
        batch_op.drop_column("endgame_entry_type")

    with op.batch_alter_table("games") as batch_op:
        batch_op.drop_column("started_at")
