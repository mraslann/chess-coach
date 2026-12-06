"""Player Overview opening_family_key, composite indexes & live-clock TT rollups (Spec 003).

Revision ID: 0003_player_overview_trends
Revises: 0002_stockfish_analysis_pipeline
Create Date: 2026-12-06 00:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.analysis.scoring import move_accuracy_from_loss
from app.analytics.openings import UNCLASSIFIED_KEY, resolve_opening_family

revision: str = "0003_player_overview_trends"
down_revision: str | None = "0002_stockfish_analysis_pipeline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BACKFILL_BATCH_SIZE = 1000


def _backfill_opening_family_keys(conn: sa.Connection) -> None:
    """Deterministically populate games.opening_family_key for all existing rows."""
    games_tbl = sa.table(
        "games",
        sa.column("id", sa.Integer),
        sa.column("opening_name", sa.String),
        sa.column("eco_code", sa.String),
        sa.column("opening_family_key", sa.String),
    )

    last_id = 0
    while True:
        rows = conn.execute(
            sa.select(games_tbl.c.id, games_tbl.c.opening_name, games_tbl.c.eco_code)
            .where(games_tbl.c.id > last_id)
            .order_by(games_tbl.c.id.asc())
            .limit(_BACKFILL_BATCH_SIZE)
        ).fetchall()
        if not rows:
            break

        updates: list[dict[str, object]] = []
        for game_id, opening_name, eco_code in rows:
            last_id = game_id
            family_key, _ = resolve_opening_family(opening_name, eco_code)
            if family_key != UNCLASSIFIED_KEY:
                updates.append({"b_id": game_id, "b_key": family_key})

        if updates:
            conn.execute(
                games_tbl.update()
                .where(games_tbl.c.id == sa.bindparam("b_id"))
                .values(opening_family_key=sa.bindparam("b_key")),
                updates,
            )


def _backfill_time_trouble_rollups(conn: sa.Connection) -> None:
    """Deterministically backfill live-clock TT/normal move rollups on game_analysis_summaries."""
    games_tbl = sa.table(
        "games",
        sa.column("id", sa.Integer),
        sa.column("player_color", sa.String),
        sa.column("time_class", sa.String),
        sa.column("ply_count", sa.Integer),
    )
    summaries_tbl = sa.table(
        "game_analysis_summaries",
        sa.column("id", sa.Integer),
        sa.column("game_id", sa.Integer),
        sa.column("time_trouble_moves_count", sa.Integer),
        sa.column("tt_blunder_count", sa.Integer),
        sa.column("tt_mistake_count", sa.Integer),
        sa.column("tt_accuracy_sum", sa.Float),
        sa.column("normal_clock_moves_count", sa.Integer),
        sa.column("normal_clock_blunder_count", sa.Integer),
        sa.column("normal_clock_mistake_count", sa.Integer),
        sa.column("normal_clock_accuracy_sum", sa.Float),
    )
    plies_tbl = sa.table(
        "game_plies",
        sa.column("game_id", sa.Integer),
        sa.column("side_to_move", sa.String),
        sa.column("is_time_trouble", sa.Boolean),
        sa.column("classification", sa.String),
        sa.column("win_prob_loss", sa.Float),
    )

    last_summary_id = 0
    while True:
        summary_rows = conn.execute(
            sa.select(
                summaries_tbl.c.id,
                summaries_tbl.c.game_id,
                games_tbl.c.player_color,
            )
            .select_from(summaries_tbl.join(games_tbl, summaries_tbl.c.game_id == games_tbl.c.id))
            .where(
                summaries_tbl.c.id > last_summary_id,
                games_tbl.c.time_class != "daily",
                games_tbl.c.ply_count >= 1,
            )
            .order_by(summaries_tbl.c.id.asc())
            .limit(_BACKFILL_BATCH_SIZE)
        ).fetchall()
        if not summary_rows:
            break

        last_summary_id = summary_rows[-1][0]
        color_by_game: dict[int, str] = {}
        summary_id_by_game: dict[int, int] = {}
        for summary_id, game_id, player_color in summary_rows:
            color_by_game[game_id] = player_color
            summary_id_by_game[game_id] = summary_id

        game_ids = list(color_by_game.keys())
        ply_rows = conn.execute(
            sa.select(
                plies_tbl.c.game_id,
                plies_tbl.c.side_to_move,
                plies_tbl.c.is_time_trouble,
                plies_tbl.c.classification,
                plies_tbl.c.win_prob_loss,
            ).where(
                plies_tbl.c.game_id.in_(game_ids),
                plies_tbl.c.is_time_trouble.is_not(None),
                plies_tbl.c.win_prob_loss.is_not(None),
            )
        ).fetchall()

        # Accumulate per-game TT & normal-clock totals strictly for linked player's moves
        acc: dict[int, list[float]] = {}
        # layout: [tt_moves, tt_blunders, tt_mistakes, tt_acc_sum,
        #          norm_moves, norm_blunders, norm_mistakes, norm_acc_sum]
        for game_id, side_to_move, is_tt, classification, wp_loss in ply_rows:
            if side_to_move != color_by_game.get(game_id):
                continue
            bucket = acc.get(game_id)
            if bucket is None:
                bucket = [0, 0, 0, 0.0, 0, 0, 0, 0.0]
                acc[game_id] = bucket
            move_acc = move_accuracy_from_loss(float(wp_loss))
            if is_tt:
                bucket[0] += 1
                if classification == "blunder":
                    bucket[1] += 1
                elif classification == "mistake":
                    bucket[2] += 1
                bucket[3] += move_acc
            else:
                bucket[4] += 1
                if classification == "blunder":
                    bucket[5] += 1
                elif classification == "mistake":
                    bucket[6] += 1
                bucket[7] += move_acc

        updates: list[dict[str, object]] = []
        for game_id, bucket in acc.items():
            updates.append(
                {
                    "b_summary_id": summary_id_by_game[game_id],
                    "b_tt_moves": int(bucket[0]),
                    "b_tt_blunders": int(bucket[1]),
                    "b_tt_mistakes": int(bucket[2]),
                    "b_tt_acc": float(bucket[3]),
                    "b_norm_moves": int(bucket[4]),
                    "b_norm_blunders": int(bucket[5]),
                    "b_norm_mistakes": int(bucket[6]),
                    "b_norm_acc": float(bucket[7]),
                }
            )

        if updates:
            conn.execute(
                summaries_tbl.update()
                .where(summaries_tbl.c.id == sa.bindparam("b_summary_id"))
                .values(
                    time_trouble_moves_count=sa.bindparam("b_tt_moves"),
                    tt_blunder_count=sa.bindparam("b_tt_blunders"),
                    tt_mistake_count=sa.bindparam("b_tt_mistakes"),
                    tt_accuracy_sum=sa.bindparam("b_tt_acc"),
                    normal_clock_moves_count=sa.bindparam("b_norm_moves"),
                    normal_clock_blunder_count=sa.bindparam("b_norm_blunders"),
                    normal_clock_mistake_count=sa.bindparam("b_norm_mistakes"),
                    normal_clock_accuracy_sum=sa.bindparam("b_norm_acc"),
                ),
                updates,
            )


def upgrade() -> None:
    op.add_column(
        "games",
        sa.Column(
            "opening_family_key",
            sa.String(length=96),
            nullable=False,
            server_default=UNCLASSIFIED_KEY,
        ),
    )

    conn = op.get_bind()
    _backfill_opening_family_keys(conn)

    op.create_index(
        "ix_games_user_opening_family",
        "games",
        ["user_id", "opening_family_key"],
    )
    op.create_index(
        "ix_games_user_rated_played_at_id_desc",
        "games",
        ["user_id", "rated", sa.text("played_at DESC"), sa.text("id DESC")],
    )

    with op.batch_alter_table("game_analysis_summaries") as batch_op:
        batch_op.add_column(sa.Column("tt_blunder_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("tt_mistake_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("tt_accuracy_sum", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("normal_clock_moves_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("normal_clock_blunder_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("normal_clock_mistake_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("normal_clock_accuracy_sum", sa.Float(), nullable=True))

        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_tt_blunder_count",
            "tt_blunder_count IS NULL OR tt_blunder_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_tt_mistake_count",
            "tt_mistake_count IS NULL OR tt_mistake_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_tt_accuracy_sum",
            "tt_accuracy_sum IS NULL OR tt_accuracy_sum >= 0.0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_normal_clock_moves_count",
            "normal_clock_moves_count IS NULL OR normal_clock_moves_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_normal_clock_blunder_count",
            "normal_clock_blunder_count IS NULL OR normal_clock_blunder_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_normal_clock_mistake_count",
            "normal_clock_mistake_count IS NULL OR normal_clock_mistake_count >= 0",
        )
        batch_op.create_check_constraint(
            "ck_game_analysis_summaries_normal_clock_accuracy_sum",
            "normal_clock_accuracy_sum IS NULL OR normal_clock_accuracy_sum >= 0.0",
        )

    _backfill_time_trouble_rollups(conn)


def downgrade() -> None:
    with op.batch_alter_table("game_analysis_summaries") as batch_op:
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_normal_clock_accuracy_sum", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_normal_clock_mistake_count", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_normal_clock_blunder_count", type_="check"
        )
        batch_op.drop_constraint(
            "ck_game_analysis_summaries_normal_clock_moves_count", type_="check"
        )
        batch_op.drop_constraint("ck_game_analysis_summaries_tt_accuracy_sum", type_="check")
        batch_op.drop_constraint("ck_game_analysis_summaries_tt_mistake_count", type_="check")
        batch_op.drop_constraint("ck_game_analysis_summaries_tt_blunder_count", type_="check")

        batch_op.drop_column("normal_clock_accuracy_sum")
        batch_op.drop_column("normal_clock_mistake_count")
        batch_op.drop_column("normal_clock_blunder_count")
        batch_op.drop_column("normal_clock_moves_count")
        batch_op.drop_column("tt_accuracy_sum")
        batch_op.drop_column("tt_mistake_count")
        batch_op.drop_column("tt_blunder_count")

    op.drop_index("ix_games_user_rated_played_at_id_desc", table_name="games")
    op.drop_index("ix_games_user_opening_family", table_name="games")
    op.drop_column("games", "opening_family_key")
