"""Add severity classification to game_error_patterns and backfill v2 strategic leaks.

Revision ID: 0006_strategic_leak_severity
Revises: 0005_strategic_leaks_tilt
Create Date: 2026-12-08 12:40:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.analysis.backfill_patterns import backfill_game_patterns_and_endgames

revision: str = "0006_strategic_leak_severity"
down_revision: str | None = "0005_strategic_leaks_tilt"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("game_error_patterns") as batch_op:
        batch_op.add_column(sa.Column("classification", sa.String(length=24), nullable=True))

    # Zero-Stockfish upgrade of all previously analyzed games from v1 -> v2
    # (mistakes, blunders, and missed opportunities >= 10% win-chance loss only,
    # plus persisted classification for per-habit severity breakdowns).
    conn = op.get_bind()
    backfill_game_patterns_and_endgames(conn, target_version=2)


def downgrade() -> None:
    conn = op.get_bind()
    summaries_tbl = sa.table(
        "game_analysis_summaries",
        sa.column("patterns_version", sa.Integer),
    )
    conn.execute(
        summaries_tbl.update()
        .where(summaries_tbl.c.patterns_version >= 2)
        .values(patterns_version=1)
    )
    with op.batch_alter_table("game_error_patterns") as batch_op:
        batch_op.drop_column("classification")
