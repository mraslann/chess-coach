"""Add daily_plan_completions table for guided Today plan step persistence.

Revision ID: 0012_daily_plan_completions
Revises: 0011_repertoire_drill_progress
Create Date: 2027-01-01 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_daily_plan_completions"
down_revision: str | None = "0011_repertoire_drill_progress"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_plan_completions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("local_date", sa.String(length=10), nullable=False),
        sa.Column("step_key", sa.String(length=32), nullable=False),
        sa.Column("target_ref", sa.String(length=128), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "local_date",
            "step_key",
            name="uq_daily_plan_completions_user_day_step",
        ),
        sa.CheckConstraint(
            "step_key IN ('review_game', 'study_guide')",
            name="ck_daily_plan_completions_step_key",
        ),
    )
    op.create_index(
        "ix_daily_plan_completions_user_date",
        "daily_plan_completions",
        ["user_id", "local_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_daily_plan_completions_user_date",
        table_name="daily_plan_completions",
    )
    op.drop_table("daily_plan_completions")
