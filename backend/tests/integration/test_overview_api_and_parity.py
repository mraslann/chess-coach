"""Integration tests for GET /api/overview and 100% GET /api/games drill-down parity (SC-003)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api import ensure_default_local_user
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import Game, GameAnalysisSummary, LinkedAccount


def _drilldown_to_query_params(dd: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"page": 1, "page_size": 100}
    mapping = {
        "time_class": "time_class",
        "color": "color",
        "rated": "rated",
        "snapshot_max_played_at": "snapshot_max_played_at",
        "snapshot_max_game_id": "snapshot_max_game_id",
        "window_min_played_at": "window_min_played_at",
        "window_min_game_id": "window_min_game_id",
        "window_before_played_at": "window_before_played_at",
        "window_before_game_id": "window_before_game_id",
        "played_from": "played_from",
        "played_before": "played_before",
        "opening_family": "opening_family",
        "result": "result",
        "termination_category": "termination_category",
        "analyzed_only": "analyzed_only",
        "has_player_moves": "has_player_moves",
        "phase_present": "phase_present",
        "conversion_bucket": "conversion_bucket",
        "defense_bucket": "defense_bucket",
        "time_trouble_only": "time_trouble_only",
    }
    for src, dst in mapping.items():
        val = dd.get(src)
        if val is None or val is False:
            continue
        params[dst] = val
    return params


def _collect_all_drilldowns(overview: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    collected: list[tuple[str, dict[str, Any]]] = []
    for idx, sig in enumerate(overview["key_signals"]):
        collected.append((f"key_signal[{idx}]:{sig['signal_id']}", sig["drilldown"]))

    arch = overview["archive"]
    collected.append(("archive.record.recent", arch["record"]["recent_drilldown"]))
    collected.append(("archive.record.overall", arch["record"]["overall_drilldown"]))
    for item in arch["color_breakdown"]:
        collected.append((f"archive.color:{item['color']}", item["drilldown"]))
    for item in arch["time_control_breakdown"]:
        collected.append((f"archive.tc:{item['time_class']}", item["drilldown"]))
    for group in ("win_categories", "loss_categories", "draw_categories"):
        for item in arch["terminations"][group]:
            collected.append((f"archive.term.{group}:{item['category']}", item["drilldown"]))
    for side in ("white", "black"):
        for item in arch["openings"][side]:
            collected.append((f"archive.opening.{side}:{item['family_key']}", item["drilldown"]))

    eng = overview["engine"]
    collected.append(("engine.overall_accuracy", eng["overall_accuracy_drilldown"]))
    for phase in ("opening", "middlegame", "endgame"):
        collected.append((f"engine.phase:{phase}", eng["phases"][phase]["drilldown"]))
    collected.append(("engine.errors", eng["errors"]["drilldown"]))
    for key in ("converted_drilldown", "unconverted_drilldown", "all_drilldown"):
        collected.append((f"engine.conversion.{key}", eng["conversion"][key]))
    for key in ("saved_drilldown", "lost_drilldown", "all_drilldown"):
        collected.append((f"engine.defense.{key}", eng["defense"][key]))
    collected.append(("engine.time_management", eng["time_management"]["drilldown"]))
    return collected


def _seed_rich_archive(db: Session) -> tuple[int, int]:
    """Seed a rich multi-slice fixture covering every Spec 003 edge case."""
    user = ensure_default_local_user(db)
    acc = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="tester",
        display_username="Tester",
    )
    db.add(acc)
    db.flush()

    now = datetime.now(UTC).replace(microsecond=0)
    tied_ts = now - timedelta(days=5)

    # Create 95 games across rapid, blitz, daily, unrated, 0-ply, 1-ply opponent-only,
    # tied timestamps, wild swinging games, punctuation/URL openings, and time trouble.
    for i in range(1, 96):
        is_recent_band = i > 65  # newest 30 games (i = 66..95)
        # Put 10 games with identical timestamps right across the 30-game boundary (i = 62..71)
        if 62 <= i <= 71:
            played_at = tied_ts
        elif is_recent_band:
            played_at = now - timedelta(days=4) + timedelta(minutes=i)
        else:
            played_at = now - timedelta(days=120 - i)

        rated = i not in (5, 15, 75)  # 3 unrated games
        if i % 10 == 0:
            time_class = "daily"
            tc_str = "1/259200"
        elif i % 3 == 0:
            time_class = "blitz"
            tc_str = "180+2"
        else:
            time_class = "rapid"
            tc_str = "600"

        color = "white" if i % 2 == 0 else "black"

        # Distinct opening names including URL-slug vs PGN header variants & missing metadata
        if color == "black":
            if i % 6 == 1:
                opening_name = "Caro-Kann Defense: Advance Variation"
                eco_code = "B12"
            elif i % 6 == 3:
                opening_name = "Caro Kann Defense Advance Variation"
                eco_code = "B12"
            else:
                opening_name = None
                eco_code = None
        else:
            if i % 4 == 0:
                opening_name = "Queen's Gambit Declined: Harrwitz"
                eco_code = "D37"
            elif i % 4 == 2:
                opening_name = "Queens Gambit Declined Harrwitz"
                eco_code = "D37"
            else:
                opening_name = "Italian Game: Giuoco Piano"
                eco_code = "C53"

        # Craft clear regression in recent accuracy/endgame/conversion + timeout losses
        if is_recent_band:
            player_result = "loss" if i % 3 != 0 else "win"
            if i % 9 == 0:
                player_result = "draw"
            termination = (
                "timeout"
                if player_result == "loss"
                else ("checkmated" if player_result == "win" else "repetition")
            )
            rating = 1520 + (i - 65)
        else:
            player_result = "win" if i % 3 != 0 else "loss"
            if i % 11 == 0:
                player_result = "draw"
            termination = (
                "resigned"
                if player_result == "win"
                else ("checkmated" if player_result == "loss" else "agreed")
            )
            rating = 1450 + (i % 40)

        # Edge cases: i==20 is 0-ply; i==80 is 1-ply opponent-only (player_accuracy is None)
        ply_count = 0 if i == 20 else (1 if i == 80 else 60)
        analyzed = i not in (1, 2, 3, 4)

        game = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id=f"ext-{i}",
            external_url=f"https://www.chess.com/game/live/{i}",
            played_at=played_at,
            time_class=time_class,
            time_control=tc_str,
            rated=rated,
            rules="chess",
            player_color=color,
            white_username="Tester" if color == "white" else f"Opp{i}",
            white_rating=rating if color == "white" else 1500,
            black_username="Tester" if color == "black" else f"Opp{i}",
            black_rating=rating if color == "black" else 1500,
            player_result=player_result,
            termination=termination,
            eco_code=eco_code,
            opening_name=opening_name,
            ply_count=ply_count,
            pgn="1. e4 e5 *",
            analysis_status="analyzed" if analyzed else "pending",
        )
        db.add(game)
        db.flush()

        if analyzed:
            if ply_count == 0:
                summary = GameAnalysisSummary(
                    game_id=game.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=0,
                    multipv_count=3,
                )
            elif i == 80:
                # 1-ply opponent-only analyzed game: player_accuracy IS NULL, 0 player moves
                summary = GameAnalysisSummary(
                    game_id=game.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=None,
                    opponent_accuracy=95.0,
                    player_acpl=None,
                    peak_win_prob=50.0,
                    worst_win_prob=50.0,
                )
            else:
                # Wild swinging game at i==50: qualifies for BOTH conversion & defense
                if i == 50:
                    peak_wp, worst_wp = 92.0, 12.0
                elif i % 2 == 0:
                    peak_wp, worst_wp = 89.0, 42.0
                else:
                    peak_wp, worst_wp = 55.0, 14.0

                is_live = time_class != "daily"
                has_tt = is_live and (i % 2 == 1)
                acc_val = 74.0 if is_recent_band else 82.0
                endgame_val = None if i % 5 == 0 else (68.0 if is_recent_band else 80.0)

                summary = GameAnalysisSummary(
                    game_id=game.id,
                    engine_name="Stockfish 17.1",
                    analysis_depth=14,
                    multipv_count=3,
                    player_accuracy=acc_val,
                    opponent_accuracy=78.0,
                    opening_accuracy=84.0,
                    middlegame_accuracy=78.0 if not is_recent_band else 73.0,
                    endgame_accuracy=endgame_val,
                    player_acpl=48.0 if is_recent_band else 28.0,
                    best_count=15,
                    good_count=8,
                    inaccuracy_count=3,
                    mistake_count=3 if is_recent_band else 1,
                    blunder_count=2 if is_recent_band else 0,
                    missed_opportunity_count=1,
                    critical_moments_count=4,
                    time_trouble_moves_count=(6 if has_tt else 0) if is_live else None,
                    tt_blunder_count=(2 if has_tt else 0) if is_live else None,
                    tt_mistake_count=(1 if has_tt else 0) if is_live else None,
                    tt_accuracy_sum=(6 * 64.0 if has_tt else 0.0) if is_live else None,
                    normal_clock_moves_count=(24 if has_tt else 30) if is_live else None,
                    normal_clock_blunder_count=0 if is_live else None,
                    normal_clock_mistake_count=1 if is_live else None,
                    normal_clock_accuracy_sum=(
                        (24 * 84.0 if has_tt else 30 * 84.0) if is_live else None
                    ),
                    peak_win_prob=peak_wp,
                    worst_win_prob=worst_wp,
                    peak_advantage_cp=500,
                    worst_deficit_cp=-400,
                )
            db.add(summary)

    db.commit()
    return user.id, acc.id


def test_overview_contract_disjoint_and_100pct_drilldown_parity_across_slices(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        user_id, acc_id = _seed_rich_archive(db)

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )

    with TestClient(app) as client:
        slices = [
            {
                "time_class": "all",
                "color": "both",
                "rated": "rated_only",
                "window": "last_30_games",
            },
            {"time_class": "all", "color": "both", "rated": "all", "window": "last_50_games"},
            {
                "time_class": "rapid",
                "color": "black",
                "rated": "rated_only",
                "window": "last_30_days",
            },
            {
                "time_class": "blitz",
                "color": "white",
                "rated": "rated_only",
                "window": "last_90_days",
            },
            {
                "time_class": "daily",
                "color": "both",
                "rated": "rated_only",
                "window": "last_30_games",
            },
        ]

        # Keep first snapshot to verify post-snapshot newly inserted games NEVER break parity
        first_snapshot: dict[str, Any] | None = None

        for query in slices:
            resp = client.get("/api/overview", params=query)
            assert resp.status_code == 200, resp.text
            ov = resp.json()
            if first_snapshot is None:
                first_snapshot = ov

            part = ov["partition"]
            # Disjoint invariant: recent + baseline == overall
            assert part["recent_games"] + part["baseline_games"] == part["overall_games"]
            assert part["recent_analyzed"] + part["baseline_analyzed"] == part["overall_analyzed"]

            # Daily slice must mark time management not_applicable
            if query["time_class"] == "daily":
                assert ov["engine"]["time_management"]["status"] == "not_applicable"
                assert ov["engine"]["time_management"]["overall"]["clocked_analyzed_games"] == 0
                assert ov["engine"]["time_management"]["overall"]["tt_moves"] == 0
            else:
                # Rating trajectory must plot a single time class, never mixed
                traj = ov["archive"]["rating_trajectory"]
                assert traj["active_time_class"] in ("rapid", "blitz", "bullet", "daily")

            # Check Caro-Kann PGN & URL slug consolidated into one family!
            if query["time_class"] == "all" and query["color"] == "both":
                black_openings = {o["family_key"]: o for o in ov["archive"]["openings"]["black"]}
                assert "caro-kann-defense" in black_openings
                assert "unclassified" in black_openings
                white_openings = {o["family_key"]: o for o in ov["archive"]["openings"]["white"]}
                assert "queens-gambit-declined" in white_openings

                # 1-ply opponent-only game (i==80) must be excluded from player_move eligible count
                cov = ov["engine"]["coverage"]
                assert (
                    cov["eligible_player_move_games_overall"] == cov["analyzed_matching_games"] - 1
                )

            # Verify 100% EXACT count parity for EVERY drilldown descriptor on Overview!
            for label, dd in _collect_all_drilldowns(ov):
                games_resp = client.get("/api/games", params=_drilldown_to_query_params(dd))
                assert games_resp.status_code == 200, f"{label}: {games_resp.text}"
                actual_total = games_resp.json()["total"]
                assert actual_total == dd["expected_count"], (
                    f"Parity mismatch for {label} under {query}: "
                    f"overview expected {dd['expected_count']}, /api/games returned {actual_total}"
                )

        # Now insert 3 brand-new games AFTER the first snapshot was taken
        assert first_snapshot is not None
        with session_factory() as db:
            future_ts = datetime.now(UTC) + timedelta(minutes=5)
            for j in range(1, 4):
                g = Game(
                    user_id=user_id,
                    linked_account_id=acc_id,
                    platform="chesscom",
                    external_game_id=f"post-snapshot-{j}",
                    external_url=f"https://www.chess.com/game/live/999{j}",
                    played_at=future_ts + timedelta(seconds=j),
                    time_class="rapid",
                    time_control="600",
                    rated=True,
                    rules="chess",
                    player_color="black",
                    white_username="FutureOpp",
                    white_rating=1600,
                    black_username="Tester",
                    black_rating=1580,
                    player_result="loss",
                    termination="timeout",
                    eco_code="B12",
                    opening_name="Caro-Kann Defense: Classical",
                    ply_count=40,
                    pgn="1. e4 c6 *",
                    analysis_status="analyzed",
                )
                db.add(g)
                db.flush()
                db.add(
                    GameAnalysisSummary(
                        game_id=g.id,
                        engine_name="Stockfish 17.1",
                        analysis_depth=14,
                        multipv_count=3,
                        player_accuracy=70.0,
                        endgame_accuracy=65.0,
                        player_acpl=50.0,
                        best_count=10,
                        good_count=5,
                        blunder_count=3,
                        time_trouble_moves_count=5,
                        tt_blunder_count=2,
                        tt_mistake_count=1,
                        tt_accuracy_sum=300.0,
                        normal_clock_moves_count=15,
                        normal_clock_blunder_count=0,
                        normal_clock_mistake_count=0,
                        normal_clock_accuracy_sum=1200.0,
                        peak_win_prob=90.0,
                        worst_win_prob=10.0,
                    )
                )
            db.commit()

        # Re-verify ALL drilldowns from the OLD snapshot STILL match with 100% exact parity!
        for label, dd in _collect_all_drilldowns(first_snapshot):
            games_resp = client.get("/api/games", params=_drilldown_to_query_params(dd))
            assert games_resp.status_code == 200
            assert games_resp.json()["total"] == dd["expected_count"], (
                f"Snapshot ceiling leaked post-snapshot games for {label}!"
            )


def test_overview_low_coverage_zero_analyzed_and_unrated_fallback(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        user = ensure_default_local_user(db)
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="newbie",
            display_username="Newbie",
        )
        db.add(acc)
        db.flush()
        now = datetime.now(UTC)
        # Only 5 unrated games, 0 rated games, 0 analyzed games
        for i in range(1, 6):
            db.add(
                Game(
                    user_id=user.id,
                    linked_account_id=acc.id,
                    platform="chesscom",
                    external_game_id=f"unrated-{i}",
                    external_url=f"https://www.chess.com/game/live/u{i}",
                    played_at=now - timedelta(days=i),
                    time_class="rapid",
                    time_control="600",
                    rated=False,
                    rules="chess",
                    player_color="white",
                    white_username="Newbie",
                    white_rating=None,
                    black_username="Bot",
                    black_rating=1500,
                    player_result="win",
                    termination="checkmated",
                    eco_code="C50",
                    opening_name="Italian Game",
                    ply_count=30,
                    pgn="1. e4 e5 *",
                    analysis_status="pending",
                )
            )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        # Default rated_only returns 0 matches, surfaces unrated_games_in_slice=5
        r_rated = client.get("/api/overview")
        assert r_rated.status_code == 200
        d_rated = r_rated.json()
        assert d_rated["partition"]["overall_games"] == 0
        assert d_rated["partition"]["total_archive_games"] == 5
        assert d_rated["partition"]["unrated_games_in_slice"] == 5
        assert d_rated["key_signals"] == []

        # Switching to rated=all shows all 5 games immediately (0 analyzed & 0 low-N signals)
        r_all = client.get("/api/overview", params={"rated": "all"})
        assert r_all.status_code == 200
        d_all = r_all.json()
        assert d_all["partition"]["overall_games"] == 5
        assert d_all["partition"]["overall_analyzed"] == 0
        assert d_all["engine"]["coverage"]["has_sufficient_comparison_coverage"] is False
        assert d_all["archive"]["record"]["score_comparison"]["confidence"] == "insufficient"
        assert d_all["key_signals"] == []


def test_termination_edge_categories_and_baseline_window_slice_parity(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    """Verify other/abandonment/timevsinsufficient/50move & baseline window_slice parity."""
    with session_factory() as db:
        user = ensure_default_local_user(db)
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="termcheck",
            display_username="TermCheck",
        )
        db.add(acc)
        db.flush()

        now = datetime.now(UTC).replace(microsecond=0)
        specs = [
            ("win", "abandoned"),
            ("loss", "lose"),
            ("loss", "unknown"),
            ("draw", "timevsinsufficient"),
            ("draw", "insufficient"),
            ("draw", "50move"),
            ("draw", "unknown"),
        ]
        # Seed 40 games so Last 30 games splits 30 Recent / 10 Baseline,
        # and Last 30 days splits cleanly across calendar cutoff.
        for i in range(1, 41):
            res, term = specs[i % len(specs)]
            played_at = now - timedelta(days=2 * i)
            db.add(
                Game(
                    user_id=user.id,
                    linked_account_id=acc.id,
                    platform="chesscom",
                    external_game_id=f"term-{i}",
                    external_url=f"https://www.chess.com/game/live/t{i}",
                    played_at=played_at,
                    time_class="rapid",
                    time_control="600",
                    rated=True,
                    rules="chess",
                    player_color="white",
                    white_username="TermCheck",
                    white_rating=1500,
                    black_username="Opp",
                    black_rating=1500,
                    player_result=res,
                    termination=term,
                    eco_code="C50",
                    opening_name="Italian Game",
                    ply_count=20,
                    pgn="1. e4 e5 *",
                    analysis_status="pending",
                )
            )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        for window in ("last_30_games", "last_30_days"):
            ov = client.get("/api/overview", params={"window": window}).json()
            part = ov["partition"]

            # Verify all termination categories (other, abandonment, insufficient_material)
            for label, dd in _collect_all_drilldowns(ov):
                resp = client.get("/api/games", params=_drilldown_to_query_params(dd))
                assert resp.status_code == 200
                assert resp.json()["total"] == dd["expected_count"], (
                    f"{label} under {window}"
                )

            # Explicit baseline window_slice parity check (count-based & calendar-based)
            baseline_params: dict[str, Any] = {
                "rated": True,
                "snapshot_max_played_at": part["snapshot_max_played_at"],
                "snapshot_max_game_id": part["snapshot_max_game_id"],
            }
            if window == "last_30_games":
                baseline_params["window_before_played_at"] = part["recent_min_played_at"]
                baseline_params["window_before_game_id"] = part["recent_min_game_id"]
            else:
                baseline_params["played_before"] = part["cutoff_played_at"]

            r_base = client.get("/api/games", params=baseline_params)
            assert r_base.status_code == 200
            assert r_base.json()["total"] == part["baseline_games"]

        # Unscoped termination_category="other" (no result param) matches both decisive & draw other
        r_other = client.get("/api/games", params={"termination_category": "other"})
        assert r_other.status_code == 200
        assert r_other.json()["total"] > 0


def test_migration_0003_backfill_helpers_directly(
    session_factory: sessionmaker[Session],
) -> None:
    """Directly verify migration 0003 backfill helpers compute exact keys and TT rollups."""
    import importlib.util
    from pathlib import Path

    from sqlalchemy import text

    from app.analysis.scoring import move_accuracy_from_loss
    from app.models import GamePly

    mig_path = (
        Path(__file__).resolve().parents[2]
        / "alembic"
        / "versions"
        / "0003_player_overview_trends.py"
    )
    spec = importlib.util.spec_from_file_location("mig0003", mig_path)
    assert spec is not None and spec.loader is not None
    mig0003 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig0003)

    with session_factory() as db:
        user = ensure_default_local_user(db)
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="backfilluser",
            display_username="BackfillUser",
        )
        db.add(acc)
        db.flush()

        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="bf-1",
            external_url="https://www.chess.com/game/live/bf1",
            played_at=datetime.now(UTC),
            time_class="blitz",
            time_control="180+2",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="BackfillUser",
            white_rating=1500,
            black_username="Opp",
            black_rating=1500,
            player_result="win",
            termination="resigned",
            eco_code="A28",
            opening_name="English Opening: Four Knights System",
            ply_count=2,
            pgn="1. c4 e5 *",
            analysis_status="analyzed",
        )
        db.add(g)
        db.flush()
        db.add_all(
            [
                GamePly(
                    game_id=g.id,
                    ply_number=1,
                    side_to_move="white",
                    san="c4",
                    uci="c2c4",
                    fen="f1",
                    win_prob_loss=22.0,
                    classification="blunder",
                    is_time_trouble=True,
                ),
                GamePly(
                    game_id=g.id,
                    ply_number=2,
                    side_to_move="black",
                    san="e5",
                    uci="e7e5",
                    fen="f2",
                    win_prob_loss=0.0,
                    classification="best",
                    is_time_trouble=False,
                ),
            ]
        )
        db.add(
            GameAnalysisSummary(
                game_id=g.id,
                engine_name="Stockfish 17.1",
                analysis_depth=14,
                multipv_count=3,
                player_accuracy=40.0,
                time_trouble_moves_count=1,
            )
        )
        db.commit()

        # Simulate pre-0003 state via raw SQL (bypassing ORM listener)
        conn = db.connection()
        conn.execute(
            text("UPDATE games SET opening_family_key = 'unclassified' WHERE id = :gid"),
            {"gid": g.id},
        )
        conn.execute(
            text(
                "UPDATE game_analysis_summaries SET tt_blunder_count = NULL, "
                "tt_accuracy_sum = NULL, normal_clock_moves_count = NULL WHERE game_id = :gid"
            ),
            {"gid": g.id},
        )
        mig0003._backfill_opening_family_keys(conn)
        mig0003._backfill_time_trouble_rollups(conn)
        db.commit()

        row = db.execute(
            text(
                "SELECT g.opening_family_key, s.time_trouble_moves_count, s.tt_blunder_count, "
                "s.tt_accuracy_sum, s.normal_clock_moves_count "
                "FROM games g JOIN game_analysis_summaries s ON s.game_id = g.id WHERE g.id = :gid"
            ),
            {"gid": g.id},
        ).one()
        assert row[0] == "english-opening"
        assert row[1] == 1
        assert row[2] == 1
        assert abs(row[3] - move_accuracy_from_loss(22.0)) < 1e-6
        assert row[4] == 0
