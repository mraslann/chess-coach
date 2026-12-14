"""Interactive Study Guides, rating-adaptive coaching level & v3 tactical motifs (Spec 007).

Revision ID: 0007_study_guides_tactics
Revises: 0006_strategic_leak_severity
Create Date: 2026-12-10 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.analysis.backfill_patterns import backfill_game_patterns_and_endgames

revision: str = "0007_study_guides_tactics"
down_revision: str | None = "0006_strategic_leak_severity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_PATTERN_KIND_CHECK = "pattern_kind IN ('error_nature', 'strategic_motif')"
_NEW_PATTERN_KIND_CHECK = "pattern_kind IN ('error_nature', 'strategic_motif', 'tactical_motif')"

_OLD_PATTERN_KIND_KEY_CHECK = (
    "(pattern_kind = 'error_nature' AND pattern_key IN "
    "('one_move_tactical_oversight', 'quiet_positional_leak', 'deeper_calculation_error')) "
    "OR (pattern_kind = 'strategic_motif' AND pattern_key IN "
    "('gave_up_bishop_pair_open', 'weakened_castled_king', 'traded_down_when_behind', "
    "'avoided_simplification_when_ahead', 'bad_endgame_transition', "
    "'delayed_development_or_castling'))"
)
_NEW_PATTERN_KIND_KEY_CHECK = (
    _OLD_PATTERN_KIND_KEY_CHECK
    + " OR (pattern_kind = 'tactical_motif' AND pattern_key IN "
    "('missed_or_allowed_mate', 'back_rank_weakness', 'hung_piece', 'fork_or_double_attack'))"
)

_OLD_THREAD_SCOPE_CHECK = "scope IN ('game', 'overview')"
_NEW_THREAD_SCOPE_CHECK = "scope IN ('game', 'overview', 'study')"

_OLD_THREAD_TARGET_CHECK = (
    "(scope = 'game' AND game_id IS NOT NULL AND slice_key IS NULL) "
    "OR (scope = 'overview' AND slice_key IS NOT NULL AND game_id IS NULL)"
)
_NEW_THREAD_TARGET_CHECK = (
    "(scope = 'game' AND game_id IS NOT NULL AND slice_key IS NULL) "
    "OR (scope IN ('overview', 'study') AND slice_key IS NOT NULL AND game_id IS NULL)"
)


def upgrade() -> None:
    # 1. Add persisted coaching_level preference on analysis_settings
    with op.batch_alter_table("analysis_settings") as batch_op:
        batch_op.add_column(
            sa.Column(
                "coaching_level",
                sa.String(length=16),
                nullable=False,
                server_default="auto",
            )
        )
        batch_op.create_check_constraint(
            "ck_analysis_settings_coaching_level",
            "coaching_level IN ('auto', 'beginner', 'improver', 'club', 'advanced')",
        )

    # 2. Widen game_error_patterns check constraints to allow pattern_kind = 'tactical_motif'
    with op.batch_alter_table("game_error_patterns") as batch_op:
        batch_op.drop_constraint("ck_game_error_patterns_pattern_kind", type_="check")
        batch_op.drop_constraint("ck_game_error_patterns_kind_key", type_="check")
        batch_op.create_check_constraint(
            "ck_game_error_patterns_pattern_kind",
            _NEW_PATTERN_KIND_CHECK,
        )
        batch_op.create_check_constraint(
            "ck_game_error_patterns_kind_key",
            _NEW_PATTERN_KIND_KEY_CHECK,
        )

    # 3. Widen coaching_threads check constraints to allow scope = 'study'
    with op.batch_alter_table("coaching_threads") as batch_op:
        batch_op.drop_constraint("ck_coaching_threads_scope", type_="check")
        batch_op.drop_constraint("ck_coaching_threads_scope_target", type_="check")
        batch_op.create_check_constraint(
            "ck_coaching_threads_scope",
            _NEW_THREAD_SCOPE_CHECK,
        )
        batch_op.create_check_constraint(
            "ck_coaching_threads_scope_target",
            _NEW_THREAD_TARGET_CHECK,
        )

    # 4. Run Core-table-isolated zero-Stockfish v3 backfill across all analyzed games
    conn = op.get_bind()
    backfill_game_patterns_and_endgames(conn, target_version=3)


def downgrade() -> None:
    conn = op.get_bind()

    # 1. Cleanly remove study threads BEFORE restoring narrower coaching_threads check constraints
    threads_tbl = sa.table(
        "coaching_threads",
        sa.column("id", sa.Integer),
        sa.column("scope", sa.String),
    )
    messages_tbl = sa.table(
        "coaching_messages",
        sa.column("thread_id", sa.Integer),
    )
    study_thread_ids = sa.select(threads_tbl.c.id).where(threads_tbl.c.scope == "study")
    conn.execute(messages_tbl.delete().where(messages_tbl.c.thread_id.in_(study_thread_ids)))
    conn.execute(threads_tbl.delete().where(threads_tbl.c.scope == "study"))

    with op.batch_alter_table("coaching_threads") as batch_op:
        batch_op.drop_constraint("ck_coaching_threads_scope_target", type_="check")
        batch_op.drop_constraint("ck_coaching_threads_scope", type_="check")
        batch_op.create_check_constraint(
            "ck_coaching_threads_scope",
            _OLD_THREAD_SCOPE_CHECK,
        )
        batch_op.create_check_constraint(
            "ck_coaching_threads_scope_target",
            _OLD_THREAD_TARGET_CHECK,
        )

    # 2. Remove tactical_motif rows & reset patterns_version BEFORE restoring narrower constraints
    patterns_tbl = sa.table(
        "game_error_patterns",
        sa.column("pattern_kind", sa.String),
    )
    summaries_tbl = sa.table(
        "game_analysis_summaries",
        sa.column("patterns_version", sa.Integer),
    )
    conn.execute(patterns_tbl.delete().where(patterns_tbl.c.pattern_kind == "tactical_motif"))
    conn.execute(
        summaries_tbl.update()
        .where(summaries_tbl.c.patterns_version >= 3)
        .values(patterns_version=2)
    )

    with op.batch_alter_table("game_error_patterns") as batch_op:
        batch_op.drop_constraint("ck_game_error_patterns_kind_key", type_="check")
        batch_op.drop_constraint("ck_game_error_patterns_pattern_kind", type_="check")
        batch_op.create_check_constraint(
            "ck_game_error_patterns_pattern_kind",
            _OLD_PATTERN_KIND_CHECK,
        )
        batch_op.create_check_constraint(
            "ck_game_error_patterns_kind_key",
            _OLD_PATTERN_KIND_KEY_CHECK,
        )

    # 3. Drop coaching_level column & check constraint on analysis_settings
    with op.batch_alter_table("analysis_settings") as batch_op:
        batch_op.drop_constraint("ck_analysis_settings_coaching_level", type_="check")
        batch_op.drop_column("coaching_level")
