"""PostgreSQL 16 reversibility & ON DELETE CASCADE verification for migration 0008 (Spec 008).

Set `TEST_POSTGRES_URL` (e.g. an ephemeral throwaway Postgres 16 container) to execute.
Gracefully skipped during default SQLite pytest runs so local/CI never requires a live Postgres.
"""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.models import TrainingAttempt, TrainingDrill

_PG_URL = os.environ.get("TEST_POSTGRES_URL", "").strip()
_BACKEND_DIR = Path(__file__).resolve().parents[1]


def _run_alembic(db_url: str, *args: str) -> None:
    env = dict(os.environ)
    env["DATABASE_URL"] = db_url
    subprocess.run(
        ["alembic", *args],
        cwd=str(_BACKEND_DIR),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.mark.skipif(not _PG_URL, reason="TEST_POSTGRES_URL not set; skipping Postgres 16 test.")
def test_migration_0008_reversibility_and_cascade_on_postgres16() -> None:
    engine = create_engine(_PG_URL)
    try:
        _run_alembic(_PG_URL, "upgrade", "0007_study_guides_tactics")

        with engine.begin() as conn:
            uid = conn.execute(
                text(
                    "INSERT INTO users (slug, display_name, created_at) "
                    "VALUES ('pg16-0008', 'PG16', NOW()) RETURNING id"
                )
            ).scalar_one()
            aid = conn.execute(
                text(
                    "INSERT INTO linked_accounts "
                    "(user_id, platform, normalized_username, display_username, "
                    "created_at, updated_at) "
                    "VALUES (:uid, 'chesscom', 'pg16user', 'Pg16User', NOW(), NOW()) RETURNING id"
                ),
                {"uid": uid},
            ).scalar_one()
            gid = conn.execute(
                text(
                    "INSERT INTO games (user_id, linked_account_id, platform, external_game_id, "
                    "external_url, played_at, time_class, time_control, rated, rules, "
                    "player_color, white_username, black_username, player_result, termination, "
                    "opening_family_key, ply_count, pgn, analysis_status, created_at) "
                    "VALUES (:uid, :aid, 'chesscom', 'pg16-g1', "
                    "'https://chess.com/game/pg16', NOW(), 'rapid', '600', true, 'chess', "
                    "'white', 'Pg16User', 'Opp', 'loss', 'resigned', 'italian-game', 20, "
                    "'1. e4 e5 *', 'analyzed', NOW()) RETURNING id"
                ),
                {"uid": uid, "aid": aid},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO game_analysis_summaries (game_id, engine_name, analysis_depth, "
                    "multipv_count, analyzed_at, best_count, good_count, inaccuracy_count, "
                    "mistake_count, blunder_count, missed_opportunity_count, "
                    "critical_moments_count, patterns_version) "
                    "VALUES (:gid, 'Stockfish 17.1', 14, 3, NOW(), 0, 0, 0, 0, 1, 0, 1, 3)"
                ),
                {"gid": gid},
            )

        _run_alembic(_PG_URL, "upgrade", "0008_mistake_drills_loop")

        with engine.begin() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver == "0008_mistake_drills_loop"
            assert len(ver) <= 32
            dhv = conn.execute(
                text(
                    "SELECT drills_harvested_version FROM game_analysis_summaries "
                    "WHERE game_id = :g"
                ),
                {"g": gid},
            ).scalar_one()
            assert dhv is None

        now = datetime.now(UTC)
        with Session(engine) as db:
            drill = TrainingDrill(
                user_id=uid,
                linked_account_id=aid,
                game_id=gid,
                ply_number=19,
                fen_before="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 1",
                side_to_move="white",
                played_uci="a2a3",
                played_san="a3",
                best_move_uci="d2d4",
                best_move_san="d4",
                best_line_uci=["d2d4"],
                best_line_san=["d4"],
                win_prob_white_before=52.0,
                win_prob_loss=24.5,
                classification="blunder",
                phase="endgame",
                is_multi_move=False,
                category="tactics",
                primary_theme="hung_piece",
                secondary_themes=["endgame:Rook"],
                theme_tags="|hung_piece|endgame:Rook|",
                opponent_username="Opp",
                game_played_at=now,
                status="new",
                due_at=now,
            )
            db.add(drill)
            db.flush()
            db.add(
                TrainingAttempt(
                    drill_id=drill.id,
                    user_id=uid,
                    linked_account_id=aid,
                    mode="sparring",
                    primary_theme="hung_piece",
                    theme_tags="|hung_piece|endgame:Rook|",
                    candidate_uci="d2d4",
                    verdict="sparring_converted",
                    hints_used=0,
                    win_prob_loss_vs_best=1.2,
                    sparring_moves_count=5,
                    attempted_at=now,
                )
            )
            db.commit()

        with engine.begin() as conn:
            conn.execute(text("DELETE FROM linked_accounts WHERE id = :aid"), {"aid": aid})
            assert conn.execute(text("SELECT count(*) FROM games")).scalar_one() == 0
            assert conn.execute(text("SELECT count(*) FROM training_drills")).scalar_one() == 0
            assert conn.execute(text("SELECT count(*) FROM training_attempts")).scalar_one() == 0

        _run_alembic(_PG_URL, "downgrade", "0007_study_guides_tactics")
        with engine.begin() as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            }
            assert "training_drills" not in tables
            assert "training_attempts" not in tables
            cols = {
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'game_analysis_summaries'"
                    )
                )
            }
            assert "drills_harvested_version" not in cols

        _run_alembic(_PG_URL, "upgrade", "0008_mistake_drills_loop")
        with engine.begin() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver == "0008_mistake_drills_loop"
    finally:
        engine.dispose()
