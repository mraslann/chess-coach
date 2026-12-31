"""Add persistent repertoire_drill_progress table for Repertoire Trainer spaced repetition.

Revision ID: 0011_repertoire_drill_progress
Revises: 0010_repertoire_autosync_digest
Create Date: 2026-12-31 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_repertoire_drill_progress"
down_revision: str | None = "0010_repertoire_autosync_digest"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repertoire_drill_progress",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("color", sa.String(length=8), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="line"),
        sa.Column("line_key", sa.String(length=255), nullable=False),
        sa.Column("opening_name", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="learning"),
        sa.Column("attempts_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "clean_completions_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("repetitions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("interval_days", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("ease_factor", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_practiced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "line_key",
            name="uq_repertoire_drill_progress_user_line",
        ),
        sa.CheckConstraint(
            "color IN ('white', 'black')",
            name="ck_repertoire_drill_progress_color",
        ),
        sa.CheckConstraint(
            "mode IN ('line', 'leaks')",
            name="ck_repertoire_drill_progress_mode",
        ),
        sa.CheckConstraint(
            "status IN ('learning', 'review', 'mastered')",
            name="ck_repertoire_drill_progress_status",
        ),
        sa.CheckConstraint(
            "attempts_count >= 0",
            name="ck_repertoire_drill_progress_attempts_count",
        ),
        sa.CheckConstraint(
            "clean_completions_count >= 0",
            name="ck_repertoire_drill_progress_clean_count",
        ),
        sa.CheckConstraint(
            "repetitions >= 0",
            name="ck_repertoire_drill_progress_repetitions",
        ),
        sa.CheckConstraint(
            "interval_days >= 0",
            name="ck_repertoire_drill_progress_interval_days",
        ),
    )
    op.create_index(
        "ix_repertoire_drill_progress_user_id",
        "repertoire_drill_progress",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_repertoire_drill_progress_user_color_due",
        "repertoire_drill_progress",
        ["user_id", "color", "due_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_repertoire_drill_progress_user_color_due",
        table_name="repertoire_drill_progress",
    )
    op.drop_index(
        "ix_repertoire_drill_progress_user_id",
        table_name="repertoire_drill_progress",
    )
    op.drop_table("repertoire_drill_progress")
