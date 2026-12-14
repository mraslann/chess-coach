"""Core-table-isolated, idempotent, zero-Stockfish backfill for Spec 006 (P0-3, P1-4).

Operates strictly via SQLAlchemy Core `sa.table(...)` definitions on `sa.Connection`
(zero live ORM model imports) so Alembic migration `0005` remains immune to future ORM
changes and executes 0 Stockfish searches.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from app.analysis.patterns import (
    ERROR_CLASSIFICATIONS,
    PATTERNS_VERSION,
    PatternPlyInput,
    classify_game_patterns_and_endgame,
)
from app.ingestion.pgn_parser import extract_pgn_started_at

logger = logging.getLogger(__name__)

STARTED_AT_BATCH_SIZE = 1000
PATTERNS_BATCH_SIZE = 200
TOP_PVS_PAIR_CHUNK_SIZE = 250


def _coerce_utc_datetime(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=UTC) if raw.tzinfo is None else raw.astimezone(UTC)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
        except ValueError:
            return None
    return None


def backfill_started_at(
    conn: sa.Connection,
    *,
    batch_size: int = STARTED_AT_BATCH_SIZE,
) -> int:
    """Populate `games.started_at` on existing live games via fast 1024-char PGN prefix regex."""
    games_tbl = sa.table(
        "games",
        sa.column("id", sa.Integer),
        sa.column("time_class", sa.String),
        sa.column("played_at", sa.DateTime(timezone=True)),
        sa.column("started_at", sa.DateTime(timezone=True)),
        sa.column("pgn", sa.Text),
    )

    updated_total = 0
    last_id = 0
    while True:
        rows = conn.execute(
            sa.select(
                games_tbl.c.id,
                games_tbl.c.time_class,
                games_tbl.c.played_at,
                sa.func.substr(games_tbl.c.pgn, 1, 1024).label("pgn_prefix"),
            )
            .where(
                games_tbl.c.id > last_id,
                games_tbl.c.time_class != "daily",
                games_tbl.c.started_at.is_(None),
            )
            .order_by(games_tbl.c.id.asc())
            .limit(batch_size)
        ).fetchall()
        if not rows:
            break

        updates: list[dict[str, object]] = []
        for game_id, time_class, raw_played_at, pgn_prefix in rows:
            last_id = int(game_id)
            played_utc = _coerce_utc_datetime(raw_played_at)
            if played_utc is None:
                continue
            started_utc = extract_pgn_started_at(
                str(pgn_prefix) if pgn_prefix else None,
                played_utc,
                time_class=str(time_class),
            )
            if started_utc is not None:
                updates.append({"b_id": last_id, "b_started_at": started_utc})

        if updates:
            conn.execute(
                games_tbl.update()
                .where(games_tbl.c.id == sa.bindparam("b_id"))
                .values(started_at=sa.bindparam("b_started_at")),
                updates,
            )
            updated_total += len(updates)

    return updated_total


def backfill_game_patterns_and_endgames(
    conn: sa.Connection,
    *,
    target_version: int = PATTERNS_VERSION,
    batch_size: int = PATTERNS_BATCH_SIZE,
    pair_chunk_size: int = TOP_PVS_PAIR_CHUNK_SIZE,
) -> tuple[int, int]:
    """Idempotently backfill Spec 006 endgame rollups & error patterns with 2-step `top_pvs` fetch.

    Returns `(games_backfilled, pattern_rows_inserted)`. Executes ZERO Stockfish calls.
    """
    games_tbl = sa.table(
        "games",
        sa.column("id", sa.Integer),
        sa.column("user_id", sa.Integer),
        sa.column("linked_account_id", sa.Integer),
        sa.column("initial_fen", sa.String),
        sa.column("player_color", sa.String),
        sa.column("ply_count", sa.Integer),
        sa.column("analysis_status", sa.String),
    )
    summaries_tbl = sa.table(
        "game_analysis_summaries",
        sa.column("id", sa.Integer),
        sa.column("game_id", sa.Integer),
        sa.column("initial_eval_cp", sa.Integer),
        sa.column("initial_eval_mate", sa.Integer),
        sa.column("initial_eval_win_prob_white", sa.Float),
        sa.column("endgame_entry_type", sa.String),
        sa.column("endgame_final_type", sa.String),
        sa.column("endgame_entry_ply", sa.Integer),
        sa.column("endgame_peak_wp", sa.Float),
        sa.column("endgame_worst_wp", sa.Float),
        sa.column("tactical_oversight_count", sa.Integer),
        sa.column("positional_leak_count", sa.Integer),
        sa.column("calculation_error_count", sa.Integer),
        sa.column("patterns_version", sa.Integer),
    )
    plies_tbl = sa.table(
        "game_plies",
        sa.column("game_id", sa.Integer),
        sa.column("ply_number", sa.Integer),
        sa.column("side_to_move", sa.String),
        sa.column("uci", sa.String),
        sa.column("fen", sa.String),
        sa.column("eval_cp", sa.Integer),
        sa.column("eval_mate", sa.Integer),
        sa.column("eval_win_prob_white", sa.Float),
        sa.column("win_prob_loss", sa.Float),
        sa.column("best_move_uci", sa.String),
        sa.column("phase", sa.String),
        sa.column("classification", sa.String),
        sa.column("top_pvs", sa.JSON),
    )
    existing_pattern_cols = {
        col["name"] for col in sa.inspect(conn).get_columns("game_error_patterns")
    }
    has_classification_col = "classification" in existing_pattern_cols

    pattern_table_cols: list[sa.Column[Any]] = [
        sa.column("user_id", sa.Integer),
        sa.column("linked_account_id", sa.Integer),
        sa.column("game_id", sa.Integer),
        sa.column("ply_number", sa.Integer),
        sa.column("pattern_kind", sa.String),
        sa.column("pattern_key", sa.String),
        sa.column("phase", sa.String),
        sa.column("win_prob_loss", sa.Float),
    ]
    if has_classification_col:
        pattern_table_cols.append(sa.column("classification", sa.String))
    patterns_tbl = sa.table("game_error_patterns", *pattern_table_cols)

    games_backfilled = 0
    patterns_inserted = 0
    last_summary_id = 0

    while True:
        summary_rows = conn.execute(
            sa.select(
                summaries_tbl.c.id,
                summaries_tbl.c.game_id,
                summaries_tbl.c.initial_eval_cp,
                summaries_tbl.c.initial_eval_mate,
                summaries_tbl.c.initial_eval_win_prob_white,
                games_tbl.c.user_id,
                games_tbl.c.linked_account_id,
                games_tbl.c.initial_fen,
                games_tbl.c.player_color,
                games_tbl.c.ply_count,
            )
            .select_from(
                summaries_tbl.join(games_tbl, summaries_tbl.c.game_id == games_tbl.c.id)
            )
            .where(
                summaries_tbl.c.id > last_summary_id,
                games_tbl.c.analysis_status == "analyzed",
                sa.or_(
                    summaries_tbl.c.patterns_version.is_(None),
                    summaries_tbl.c.patterns_version < target_version,
                ),
            )
            .order_by(summaries_tbl.c.id.asc())
            .limit(batch_size)
        ).fetchall()

        if not summary_rows:
            break

        last_summary_id = int(summary_rows[-1][0])

        meta_by_game: dict[int, dict[str, Any]] = {}
        non_empty_game_ids: list[int] = []
        summary_updates: list[dict[str, object]] = []

        for (
            summary_id,
            game_id,
            init_cp,
            init_mate,
            init_wp,
            user_id,
            linked_account_id,
            initial_fen,
            player_color,
            ply_count,
        ) in summary_rows:
            gid = int(game_id)
            sid = int(summary_id)
            if int(ply_count or 0) == 0:
                summary_updates.append(
                    {
                        "b_summary_id": sid,
                        "b_entry_type": "Non-endgame",
                        "b_final_type": "Non-endgame",
                        "b_entry_ply": None,
                        "b_peak_wp": None,
                        "b_worst_wp": None,
                        "b_tact": 0,
                        "b_pos": 0,
                        "b_calc": 0,
                        "b_ver": target_version,
                    }
                )
                games_backfilled += 1
                continue

            non_empty_game_ids.append(gid)
            meta_by_game[gid] = {
                "summary_id": sid,
                "user_id": int(user_id),
                "linked_account_id": int(linked_account_id),
                "initial_fen": initial_fen,
                "player_color": str(player_color),
                "initial_eval_cp": init_cp,
                "initial_eval_mate": init_mate,
                "initial_eval_win_prob_white": init_wp,
            }

        pattern_inserts: list[dict[str, object]] = []

        if non_empty_game_ids:
            # Step 1 (P1-4): lightweight scalar ply fetch (NO top_pvs JSON!)
            scalar_rows = conn.execute(
                sa.select(
                    plies_tbl.c.game_id,
                    plies_tbl.c.ply_number,
                    plies_tbl.c.side_to_move,
                    plies_tbl.c.uci,
                    plies_tbl.c.fen,
                    plies_tbl.c.eval_cp,
                    plies_tbl.c.eval_mate,
                    plies_tbl.c.eval_win_prob_white,
                    plies_tbl.c.win_prob_loss,
                    plies_tbl.c.best_move_uci,
                    plies_tbl.c.phase,
                    plies_tbl.c.classification,
                )
                .where(plies_tbl.c.game_id.in_(non_empty_game_ids))
                .order_by(plies_tbl.c.game_id.asc(), plies_tbl.c.ply_number.asc())
            ).fetchall()

            plies_by_game: dict[int, list[Any]] = defaultdict(list)
            for row in scalar_rows:
                plies_by_game[int(row[0])].append(row)

            # Identify strictly needed (game_id, ply_number) pairs: error plies k & successors k+1
            needed_pairs_set: set[tuple[int, int]] = set()
            for gid, g_plies in plies_by_game.items():
                player_color = meta_by_game[gid]["player_color"]
                ply_nums = [int(p[1]) for p in g_plies]
                max_ply_num = ply_nums[-1] if ply_nums else 0
                for p in g_plies:
                    p_num = int(p[1])
                    side = str(p[2])
                    cls = p[11]
                    if side == player_color and cls in ERROR_CLASSIFICATIONS:
                        needed_pairs_set.add((gid, p_num))
                        if p_num + 1 <= max_ply_num:
                            needed_pairs_set.add((gid, p_num + 1))

            # Step 2 (P1-4): selective top_pvs fetch chunked at <= 250 pairs/chunk
            top_pvs_by_pair: dict[tuple[int, int], list[dict[str, Any]] | None] = {}
            needed_pairs = sorted(needed_pairs_set)
            for start in range(0, len(needed_pairs), pair_chunk_size):
                chunk = needed_pairs[start : start + pair_chunk_size]
                pv_rows = conn.execute(
                    sa.select(
                        plies_tbl.c.game_id,
                        plies_tbl.c.ply_number,
                        plies_tbl.c.top_pvs,
                    ).where(
                        sa.tuple_(plies_tbl.c.game_id, plies_tbl.c.ply_number).in_(chunk)
                    )
                ).fetchall()
                for pv_gid, pv_ply_num, pv_json in pv_rows:
                    top_pvs_by_pair[(int(pv_gid), int(pv_ply_num))] = pv_json

            # Run pure classifier identically to live pipeline
            for gid in non_empty_game_ids:
                meta = meta_by_game[gid]
                raw_plies = plies_by_game.get(gid, [])
                ply_inputs = [
                    PatternPlyInput(
                        ply_number=int(p[1]),
                        side_to_move=str(p[2]),
                        uci=str(p[3]),
                        fen=str(p[4]),
                        eval_cp=p[5],
                        eval_mate=p[6],
                        eval_win_prob_white=p[7],
                        win_prob_loss=p[8],
                        best_move_uci=p[9],
                        phase=p[10],
                        classification=p[11],
                        top_pvs=top_pvs_by_pair.get((gid, int(p[1]))),
                    )
                    for p in raw_plies
                ]

                classified = classify_game_patterns_and_endgame(
                    initial_fen=meta["initial_fen"],
                    player_color=meta["player_color"],
                    initial_eval_cp=meta["initial_eval_cp"],
                    initial_eval_mate=meta["initial_eval_mate"],
                    initial_eval_win_prob_white=meta["initial_eval_win_prob_white"],
                    plies=ply_inputs,
                )

                summary_updates.append(
                    {
                        "b_summary_id": meta["summary_id"],
                        "b_entry_type": classified.endgame_entry_type,
                        "b_final_type": classified.endgame_final_type,
                        "b_entry_ply": classified.endgame_entry_ply,
                        "b_peak_wp": classified.endgame_peak_wp,
                        "b_worst_wp": classified.endgame_worst_wp,
                        "b_tact": classified.tactical_oversight_count,
                        "b_pos": classified.positional_leak_count,
                        "b_calc": classified.calculation_error_count,
                        "b_ver": target_version,
                    }
                )
                for pat in classified.patterns:
                    # P0-1: skip Spec 007 tactical_motif rows when invoked by earlier migrations
                    # (0005/0006 with target_version < 3) before 0007 widens the check constraint.
                    if target_version < 3 and pat.pattern_kind == "tactical_motif":
                        continue
                    row_payload: dict[str, object] = {
                        "user_id": meta["user_id"],
                        "linked_account_id": meta["linked_account_id"],
                        "game_id": gid,
                        "ply_number": pat.ply_number,
                        "pattern_kind": pat.pattern_kind,
                        "pattern_key": pat.pattern_key,
                        "phase": pat.phase,
                        "win_prob_loss": pat.win_prob_loss,
                    }
                    if has_classification_col:
                        row_payload["classification"] = pat.classification
                    pattern_inserts.append(row_payload)
                games_backfilled += 1

            # Replace any prior patterns for this batch (idempotent across version upgrades)
            conn.execute(
                patterns_tbl.delete().where(patterns_tbl.c.game_id.in_(non_empty_game_ids))
            )
            if pattern_inserts:
                conn.execute(patterns_tbl.insert(), pattern_inserts)
                patterns_inserted += len(pattern_inserts)

        if summary_updates:
            conn.execute(
                summaries_tbl.update()
                .where(summaries_tbl.c.id == sa.bindparam("b_summary_id"))
                .values(
                    endgame_entry_type=sa.bindparam("b_entry_type"),
                    endgame_final_type=sa.bindparam("b_final_type"),
                    endgame_entry_ply=sa.bindparam("b_entry_ply"),
                    endgame_peak_wp=sa.bindparam("b_peak_wp"),
                    endgame_worst_wp=sa.bindparam("b_worst_wp"),
                    tactical_oversight_count=sa.bindparam("b_tact"),
                    positional_leak_count=sa.bindparam("b_pos"),
                    calculation_error_count=sa.bindparam("b_calc"),
                    patterns_version=sa.bindparam("b_ver"),
                ),
                summary_updates,
            )

    return games_backfilled, patterns_inserted


def main() -> None:
    """Standalone idempotent CLI (`python -m app.analysis.backfill_patterns`)."""
    from app.db import get_engine

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    engine = get_engine()
    with engine.begin() as conn:
        started_count = backfill_started_at(conn)
        games_count, patterns_count = backfill_game_patterns_and_endgames(conn)
    logger.info(
        "Spec 006 backfill complete: started_at=%s games=%s patterns=%s",
        started_count,
        games_count,
        patterns_count,
    )


if __name__ == "__main__":
    main()
