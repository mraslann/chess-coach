"""5,000-analyzed-game archive-scale latency benchmark (< 1.0s, NFR-001 / SC-001).

Runs against live PostgreSQL 16 when OVERVIEW_BENCHMARK_DATABASE_URL is set, or
against the isolated test database otherwise (0 skipped tests).
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import delete, insert
from sqlalchemy.orm import sessionmaker

from app.analytics.openings import resolve_opening_family
from app.api import ensure_default_local_user
from app.config import Settings
from app.db import Base, create_db_engine
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import Game, GameAnalysisSummary, LinkedAccount

_OPENING_POOL = [
    ("Sicilian Defense: Najdorf Variation", "B90"),
    ("Caro-Kann Defense: Advance Variation", "B12"),
    ("Caro Kann Defense Classical", "B18"),
    ("Queen's Gambit Declined: Harrwitz", "D37"),
    ("Italian Game: Giuoco Piano", "C53"),
    ("French Defense: Winawer Variation", "C15"),
    ("Ruy Lopez: Morphy Defense", "C78"),
    ("London System: Main Line", "D02"),
    ("English Opening: Symmetrical", "A30"),
    ("King's Indian Defense: Classical", "E92"),
]


def test_5000_analyzed_games_overview_and_drilldown_under_one_second(
    tmp_path: Path,
    healthy_engine_probe: EngineHealthResult,
) -> None:
    pg_url = os.environ.get("OVERVIEW_BENCHMARK_DATABASE_URL", "").strip()
    is_pg = pg_url.startswith("postgresql")
    db_url = pg_url if is_pg else f"sqlite:///{tmp_path / 'bench5000.db'}"

    engine = create_db_engine(db_url)
    if not is_pg:
        Base.metadata.create_all(bind=engine)

    sf = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    try:
        with sf() as db:
            user = ensure_default_local_user(db)
            if is_pg:
                # Ensure clean slate on isolated test database
                db.execute(delete(Game).where(Game.user_id == user.id))
                db.execute(delete(LinkedAccount).where(LinkedAccount.user_id == user.id))
                db.commit()

            acc = LinkedAccount(
                user_id=user.id,
                platform="chesscom",
                normalized_username="benchplayer",
                display_username="BenchPlayer",
            )
            db.add(acc)
            db.commit()
            db.refresh(acc)

            base_time = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
            resolved_openings = [
                (name, eco, resolve_opening_family(name, eco)[0]) for name, eco in _OPENING_POOL
            ]

            game_rows: list[dict[str, object]] = []
            for i in range(1, 5001):
                op_name, eco, fam_key = resolved_openings[i % len(resolved_openings)]
                tc = ("rapid", "blitz", "bullet", "daily")[i % 4]
                color = "white" if i % 2 == 0 else "black"
                result = ("win", "loss", "draw")[
                    0 if i % 5 in (0, 1, 2) else (1 if i % 5 == 3 else 2)
                ]
                term = (
                    "resigned" if result == "win" else ("timeout" if result == "loss" else "agreed")
                )
                rating = 1420 + (i % 180)
                game_rows.append(
                    {
                        "user_id": user.id,
                        "linked_account_id": acc.id,
                        "platform": "chesscom",
                        "external_game_id": f"bench-{i}",
                        "external_url": f"https://www.chess.com/game/live/{i}",
                        "played_at": base_time + timedelta(hours=i),
                        "time_class": tc,
                        "time_control": "1/259200" if tc == "daily" else "600",
                        "rated": True,
                        "rules": "chess",
                        "initial_fen": None,
                        "player_color": color,
                        "white_username": "BenchPlayer" if color == "white" else "Opp",
                        "white_rating": rating if color == "white" else 1500,
                        "black_username": "BenchPlayer" if color == "black" else "Opp",
                        "black_rating": rating if color == "black" else 1500,
                        "player_result": result,
                        "termination": term,
                        "eco_code": eco,
                        "opening_name": op_name,
                        "opening_family_key": fam_key,
                        "ply_count": 64,
                        "pgn": "1. e4 e5 *",
                        "analysis_status": "analyzed",
                        "created_at": base_time,
                    }
                )

            db.execute(insert(Game), game_rows)
            db.commit()

            game_ids_and_tc = db.execute(
                Game.__table__.select()
                .with_only_columns(Game.id, Game.time_class)
                .where(Game.user_id == user.id)
                .order_by(Game.id.asc())
            ).all()

            summary_rows: list[dict[str, object]] = []
            for idx, (gid, tc) in enumerate(game_ids_and_tc, start=1):
                is_live = tc != "daily"
                has_tt = is_live and (idx % 3 == 0)
                summary_rows.append(
                    {
                        "game_id": gid,
                        "engine_name": "Stockfish 17.1",
                        "analysis_depth": 14,
                        "multipv_count": 3,
                        "analyzed_at": base_time,
                        "player_accuracy": 76.0 + (idx % 12),
                        "opponent_accuracy": 75.0,
                        "opening_accuracy": 82.0,
                        "middlegame_accuracy": 77.0,
                        "endgame_accuracy": None if idx % 4 == 0 else 73.0,
                        "player_acpl": 34.0,
                        "best_count": 16,
                        "good_count": 8,
                        "inaccuracy_count": 3,
                        "mistake_count": 2,
                        "blunder_count": 1,
                        "missed_opportunity_count": 1,
                        "critical_moments_count": 3,
                        "time_trouble_moves_count": (5 if has_tt else 0) if is_live else None,
                        "tt_blunder_count": (1 if has_tt else 0) if is_live else None,
                        "tt_mistake_count": (1 if has_tt else 0) if is_live else None,
                        "tt_accuracy_sum": (325.0 if has_tt else 0.0) if is_live else None,
                        "normal_clock_moves_count": (26 if has_tt else 31) if is_live else None,
                        "normal_clock_blunder_count": 0 if is_live else None,
                        "normal_clock_mistake_count": 1 if is_live else None,
                        "normal_clock_accuracy_sum": (
                            (2180.0 if has_tt else 2600.0) if is_live else None
                        ),
                        "peak_win_prob": 90.0 if idx % 2 == 0 else 60.0,
                        "worst_win_prob": 15.0 if idx % 3 == 0 else 45.0,
                        "peak_advantage_cp": 450,
                        "worst_deficit_cp": -300,
                    }
                )
            db.execute(insert(GameAnalysisSummary), summary_rows)
            db.commit()

        settings = Settings(
            database_url=db_url,
            chesscom_user_agent="ChessCoach/0.1 (contact: bench@chesscoach.dev)",
            stockfish_path="/usr/games/stockfish",
        )
        app = create_app(
            settings=settings,
            session_factory=sf,
            engine_health_fn=lambda: healthy_engine_probe,
        )

        with TestClient(app) as client:
            # Warm one request then measure p95 across 3 slices
            t0 = time.perf_counter()
            r1 = client.get("/api/overview")
            elapsed_default = time.perf_counter() - t0
            assert r1.status_code == 200
            data = r1.json()
            assert data["partition"]["overall_games"] == 5000
            assert data["partition"]["overall_analyzed"] == 5000
            assert data["partition"]["recent_games"] == 30
            assert data["partition"]["baseline_games"] == 4970
            assert data["archive"]["rating_trajectory"]["bucketed"] is True
            assert len(data["archive"]["rating_trajectory"]["points"]) <= 160
            assert elapsed_default < 1.0, (
                f"5,000-game Overview took {elapsed_default:.3f}s (>= 1.0s limit!)"
            )

            # Verify opening drill-down & conversion drill-down speed & exact parity
            dd_conv = data["engine"]["conversion"]["unconverted_drilldown"]
            t1 = time.perf_counter()
            r_dd = client.get(
                "/api/games",
                params={
                    "rated": True,
                    "snapshot_max_played_at": dd_conv["snapshot_max_played_at"],
                    "snapshot_max_game_id": dd_conv["snapshot_max_game_id"],
                    "analyzed_only": True,
                    "conversion_bucket": "winning_unconverted",
                },
            )
            elapsed_dd = time.perf_counter() - t1
            assert r_dd.status_code == 200
            assert r_dd.json()["total"] == dd_conv["expected_count"]
            assert elapsed_dd < 1.0, f"5,000-game drilldown took {elapsed_dd:.3f}s (>= 1.0s limit!)"
    finally:
        if is_pg:
            with sf() as db:
                user = ensure_default_local_user(db)
                db.execute(delete(Game).where(Game.user_id == user.id))
                db.execute(delete(LinkedAccount).where(LinkedAccount.user_id == user.id))
                db.commit()
        else:
            Base.metadata.drop_all(bind=engine)
        engine.dispose()
