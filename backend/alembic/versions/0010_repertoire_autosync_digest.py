"""Add opening-tree index on game_plies and user auto-sync / weekly digest preferences (Spec 013).

Revision ID: 0010_repertoire_autosync_digest
Revises: 0009_invite_only_multiuser
Create Date: 2026-12-22 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_repertoire_autosync_digest"
down_revision: str | None = "0009_invite_only_multiuser"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "auto_sync_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("true"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "weekly_digest_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "weekly_digest_day",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "weekly_digest_last_sent_at",
                sa.DateTime(timezone=True),
                nullable=True,
            )
        )
        batch_op.create_check_constraint(
            "ck_users_weekly_digest_day",
            "weekly_digest_day >= 0 AND weekly_digest_day <= 6",
        )

    op.create_index(
        "ix_game_plies_ply_number_game_id",
        "game_plies",
        ["ply_number", "game_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_game_plies_ply_number_game_id", table_name="game_plies")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_weekly_digest_day", type_="check")
        batch_op.drop_column("weekly_digest_last_sent_at")
        batch_op.drop_column("weekly_digest_day")
        batch_op.drop_column("weekly_digest_enabled")
        batch_op.drop_column("auto_sync_enabled")
