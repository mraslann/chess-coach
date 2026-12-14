"""API, backfill, 100% drill-down parity, cascade-delete & 5,441-game scale tests (T014)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.backfill_patterns import (
    backfill_game_patterns_and_endgames,
    backfill_started_at,
)
from app.analysis.patterns import PATTERNS_VERSION
from app.main import create_app
from app.models import (
    DEFAULT_LOCAL_USER_NAME,
    DEFAULT_LOCAL_USER_SLUG,
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    GamePly,
    LinkedAccount,
    User,
)


def _seed_user_and_account(db: Session) -> tuple[User, LinkedAccount]:
    user = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if user is None:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
    acc = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="tester",
        display_username="Tester",
    )
    db.add(acc)
    db.commit()
    db.refresh(user)
    db.refresh(acc)
    return user, acc


def _add_analyzed_game(
    db: Session,
    *,
    user_id: int,
    account_id: int,
    ext_id: str,
    played_at: datetime,
    started_at: datetime | None = None,
    time_class: str = "rapid",
    color: str = "white",
    result: str = "loss",
    rated: bool = True,
    rating: int = 1500,
    player_accuracy: float | None = 78.0,
    endgame_entry_type: str = "Rook",
    endgame_final_type: str = "Rook",
    endgame_entry_ply: int | None = 20,
    endgame_accuracy: float | None = 72.0,
    endgame_peak_wp: float | None = 60.0,
    endgame_worst_wp: float | None = 30.0,
    patterns: list[tuple[int, str, str, str, float]] | None = None,
) -> Game:
    g = Game(
        user_id=user_id,
        linked_account_id=account_id,
        platform="chesscom",
        external_game_id=ext_id,
        external_url=f"https://www.chess.com/game/live/{ext_id}",
        started_at=started_at,
        played_at=played_at,
        time_class=time_class,
        time_control="600",
        rated=rated,
        rules="chess",
        player_color=color,
        white_username="Tester" if color == "white" else "Opp",
        white_rating=rating if color == "white" else 1500,
        black_username="Opp" if color == "white" else "Tester",
        black_rating=1500 if color == "white" else rating,
        player_result=result,
        termination="resigned",
        ply_count=30,
        pgn='[Event "Live"]\n\n1. e4 e5 *',
        analysis_status="analyzed",
    )
    db.add(g)
    db.flush()

    tact = sum(
        1
        for _, k, pk, _, _ in (patterns or [])
        if k == "error_nature" and pk == "one_move_tactical_oversight"
    )
    pos = sum(
        1
        for _, k, pk, _, _ in (patterns or [])
        if k == "error_nature" and pk == "quiet_positional_leak"
    )
    calc = sum(
        1
        for _, k, pk, _, _ in (patterns or [])
        if k == "error_nature" and pk == "deeper_calculation_error"
    )

    db.add(
        GameAnalysisSummary(
            game_id=g.id,
            engine_name="Stockfish 17.1",
            analysis_depth=14,
            multipv_count=3,
            player_accuracy=player_accuracy,
            endgame_accuracy=endgame_accuracy,
            endgame_entry_type=endgame_entry_type,
            endgame_final_type=endgame_final_type,
            endgame_entry_ply=endgame_entry_ply,
            endgame_peak_wp=endgame_peak_wp,
            endgame_worst_wp=endgame_worst_wp,
            tactical_oversight_count=tact,
            positional_leak_count=pos,
            calculation_error_count=calc,
            patterns_version=PATTERNS_VERSION,
        )
    )
    for ply_num, p_kind, p_key, phase, wpl in patterns or []:
        db.add(
            GameErrorPattern(
                user_id=user_id,
                linked_account_id=account_id,
                game_id=g.id,
                ply_number=ply_num,
                pattern_kind=p_kind,
                pattern_key=p_key,
                phase=phase,
                win_prob_loss=wpl,
            )
        )
    return g


def _drilldown_to_query_params(dd: dict) -> dict[str, str]:
    params: dict[str, str] = {"page": "1", "page_size": "1"}
    for key in (
        "time_class",
        "color",
        "result",
        "snapshot_max_played_at",
        "snapshot_max_game_id",
        "window_min_played_at",
        "window_min_game_id",
        "window_before_played_at",
        "window_before_game_id",
        "played_from",
        "played_before",
        "opening_family",
        "termination_category",
        "phase_present",
        "conversion_bucket",
        "defense_bucket",
        "error_nature",
        "strategic_motif",
        "endgame_type",
        "endgame_conversion_bucket",
        "tilt_bucket",
        "session_bucket",
    ):
        val = dd.get(key)
        if val is not None:
            params[key] = str(val)
    if dd.get("rated") is not None:
        params["rated"] = "true" if dd["rated"] else "false"
    if dd.get("analyzed_only"):
        params["analyzed_only"] = "true"
    if dd.get("has_player_moves"):
        params["has_player_moves"] = "true"
    if dd.get("time_trouble_only"):
        params["time_trouble_only"] = "true"
    return params


def test_habits_endpoint_recurrence_guard_largest_remainder_and_100pct_parity(
    valid_settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe,
) -> None:
    """Verify recurrence >=3 suppression, 100.0% share sum, and 100% GET /api/games count parity."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        base = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

        # Create 32 live games in 4 sessions (8 games each) so tilt, non-tilt, 1-3 & 6+ all >= 10!
        for i in range(32):
            sess_num = i // 8
            idx_in_sess = i % 8
            start_ts = base + timedelta(hours=sess_num * 4, minutes=idx_in_sess * 15)
            end_ts = start_ts + timedelta(minutes=12)

            pats: list[tuple[int, str, str, str, float]] = [
                (11, "error_nature", "one_move_tactical_oversight", "middlegame", 18.0),
                (15, "error_nature", "quiet_positional_leak", "middlegame", 8.0),
                (19, "error_nature", "deeper_calculation_error", "middlegame", 22.0),
            ]
            # Recurring motif in 4 games (>= 3 -> MUST appear as 'low' confidence)
            if i < 4:
                pats.append(
                    (15, "strategic_motif", "gave_up_bishop_pair_open", "middlegame", 8.0)
                )
            # One-off motif in only 2 games (< 3 -> MUST be suppressed!)
            if i in (0, 1):
                pats.append((17, "strategic_motif", "weakened_castled_king", "middlegame", 9.0))

            _add_analyzed_game(
                db,
                user_id=user.id,
                account_id=acc.id,
                ext_id=f"g-{i}",
                started_at=start_ts,
                played_at=end_ts,
                color="white" if i % 2 == 0 else "black",
                result="loss" if idx_in_sess < 5 else "win",
                rating=1500 - i * 4,
                endgame_entry_type="Rook" if i < 14 else "Pawn",
                endgame_peak_wp=90.0 if i < 10 else 60.0,
                endgame_worst_wp=15.0 if i >= 14 else 40.0,
                patterns=pats,
            )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    client = TestClient(app)

    resp = client.get(
        "/api/overview/habits?time_class=all&color=both&rated=rated_only&window=last_30_games"
    )
    assert resp.status_code == 200
    data = resp.json()

    # 1. Largest-remainder rounding strictly sums to 100.0%
    shares = [item["share_pct"] for item in data["tactical_vs_positional"]["items"]]
    assert round(sum(shares), 1) == 100.0

    # 2. Strict recurrence guard (>= 3 games surfaced, 2-game motif suppressed!)
    leaks = data["strategic_leaks"]["items"]
    assert len(leaks) == 1
    assert leaks[0]["motif_key"] == "gave_up_bishop_pair_open"
    assert leaks[0]["distinct_games"] == 4
    assert leaks[0]["confidence"] == "low"
    assert data["strategic_leaks"]["below_threshold_count"] == 1

    # 3. Endgame Playbook totals match 100%
    assert data["endgame_playbook"]["total_endgame_games"] == 32
    rook_row = next(r for r in data["endgame_playbook"]["items"] if r["endgame_type"] == "Rook")
    assert rook_row["games_reached"] == 14
    assert rook_row["winning_games"] == 10
    assert rook_row["winning_conversion_status"] == "ok"
    assert len(rook_row["golden_rules"]) >= 3

    # 4. Tilt & Session Fatigue eligibility (both >= 10 games!)
    tf = data["tilt_and_fatigue"]
    assert tf["status"] == "ok"
    assert tf["tilt"]["score_status"] == "ok"
    assert tf["session_fatigue"]["score_status"] == "ok"

    # 5. 100% COUNT PARITY across EVERY SINGLE drill-down descriptor against GET /api/games!
    all_drilldowns = [
        *(item["drilldown"] for item in data["tactical_vs_positional"]["items"]),
        *(item["drilldown"] for item in data["strategic_leaks"]["items"]),
        *(item["drilldown"] for item in data["endgame_playbook"]["items"]),
        *(item["unconverted_drilldown"] for item in data["endgame_playbook"]["items"]),
        tf["tilt"]["drilldown"],
        tf["tilt"]["comparison_drilldown"],
        tf["session_fatigue"]["drilldown"],
        tf["session_fatigue"]["comparison_drilldown"],
    ]
    for dd in all_drilldowns:
        g_resp = client.get("/api/games", params=_drilldown_to_query_params(dd))
        assert g_resp.status_code == 200
        assert g_resp.json()["total"] == dd["expected_count"], f"Parity mismatch on {dd['label']}"

    # 6. Check Daily time_class returns not_applicable cleanly
    daily_resp = client.get("/api/overview/habits?time_class=daily")
    assert daily_resp.status_code == 200
    assert daily_resp.json()["tilt_and_fatigue"]["status"] == "not_applicable"

    # 7. Check GET /api/games/{game_id} returns error_patterns and extended summary
    first_games = client.get(
        "/api/games?strategic_motif=gave_up_bishop_pair_open&page_size=5"
    ).json()
    assert first_games["total"] == 4
    detail_resp = client.get(f"/api/games/{first_games['items'][0]['id']}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["analysis_summary"]["endgame_entry_type"] == "Rook"
    assert any(p["pattern_key"] == "gave_up_bishop_pair_open" for p in detail["error_patterns"])


def test_core_backfill_zero_stockfish_and_cascade_delete(
    db_engine,
    session_factory: sessionmaker[Session],
) -> None:
    """Core-table 2-step backfill populates started_at + patterns; delete leaves 0 orphans."""
    fen_open = "r1bq1rk1/ppp2ppp/2n2n2/1B2p3/4P3/2N2N2/PPP2PPP/R1BQ1RK1 w - - 0 8"
    import chess

    b0 = chess.Board(fen_open)
    b1 = b0.copy(stack=False)
    b1.push_uci("b5c6")
    b2 = b1.copy(stack=False)
    b2.push_uci("b7c6")

    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="bf-1",
            external_url="https://www.chess.com/game/live/bf-1",
            started_at=None,  # to be backfilled from PGN header prefix!
            played_at=datetime(2026, 12, 1, 14, 15, 0, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=fen_open,
            player_color="white",
            white_username="Tester",
            black_username="Opp",
            player_result="loss",
            termination="resigned",
            ply_count=2,
            pgn='[UTCDate "2026.12.01"]\n[StartTime "14:00:00"]\n\n1. Bxc6 bxc6 *',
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
                initial_eval_cp=40,
                initial_eval_win_prob_white=54.0,
                player_accuracy=82.0,
                patterns_version=None,
            )
        )
        db.add_all(
            [
                GamePly(
                    game_id=g.id,
                    ply_number=1,
                    side_to_move="white",
                    san="Bxc6",
                    uci="b5c6",
                    fen=b1.fen(),
                    eval_cp=-120,
                    eval_win_prob_white=42.0,
                    win_prob_loss=12.0,
                    best_move_uci="f1e1",
                    top_pvs=[{"rank": 1, "san_line": ["Re1", "Re8"]}],
                    phase="middlegame",
                    classification="mistake",
                ),
                GamePly(
                    game_id=g.id,
                    ply_number=2,
                    side_to_move="black",
                    san="bxc6",
                    uci="b7c6",
                    fen=b2.fen(),
                    eval_cp=-30,
                    eval_win_prob_white=46.5,
                    win_prob_loss=0.0,
                    best_move_uci="b7c6",
                    top_pvs=[{"rank": 1, "san_line": ["bxc6", "Nxe5"]}],
                    phase="middlegame",
                    classification="best",
                ),
            ]
        )
        db.commit()
        gid = g.id
        acc_id = acc.id

    with db_engine.begin() as conn:
        started_updated = backfill_started_at(conn)
        games_bf, pats_bf = backfill_game_patterns_and_endgames(conn)
        assert started_updated == 1
        assert games_bf == 1
        assert pats_bf == 2  # 1 error_nature + 1 strategic_motif

        # Re-running is 100% idempotent
        assert backfill_started_at(conn) == 0
        assert backfill_game_patterns_and_endgames(conn) == (0, 0)

    with session_factory() as db:
        refreshed = db.get(Game, gid)
        assert refreshed is not None
        assert refreshed.started_at == datetime(2026, 12, 1, 14, 0, 0, tzinfo=UTC)
        assert refreshed.analysis_summary is not None
        assert refreshed.analysis_summary.patterns_version == PATTERNS_VERSION
        assert refreshed.analysis_summary.positional_leak_count == 1
        assert refreshed.analysis_summary.endgame_entry_type == "Non-endgame"

        # Account delete cascades cleanly with 0 orphans in game_error_patterns
        account = db.get(LinkedAccount, acc_id)
        assert account is not None
        db.delete(account)
        db.commit()
        orphan_count = db.scalar(select(func.count(GameErrorPattern.id)))
        assert orphan_count == 0


def test_scale_5441_games_under_1s_and_zero_bind_overflow(
    valid_settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe,
) -> None:
    """NFR-001 & P0-4: 5,441 live games (500 analyzed) run < 1.0s with zero IN (...) overflow."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        base = datetime(2025, 1, 1, 8, 0, 0, tzinfo=UTC)

        games_bulk: list[dict] = []
        for i in range(5441):
            # Sessions of 8 games every 6 hours -> ~680 sessions, > 1,000 tilt games!
            sess_idx = i // 8
            in_sess = i % 8
            start_ts = base + timedelta(hours=sess_idx * 6, minutes=in_sess * 10)
            end_ts = start_ts + timedelta(minutes=8)
            games_bulk.append(
                {
                    "user_id": user.id,
                    "linked_account_id": acc.id,
                    "platform": "chesscom",
                    "external_game_id": f"scale-{i}",
                    "external_url": f"https://www.chess.com/game/live/scale-{i}",
                    "started_at": start_ts,
                    "played_at": end_ts,
                    "time_class": "blitz",
                    "time_control": "180+2",
                    "rated": True,
                    "rules": "chess",
                    "player_color": "white" if i % 2 == 0 else "black",
                    "white_username": "Tester",
                    "white_rating": 1500 + (i % 40),
                    "black_username": "Opp",
                    "black_rating": 1500,
                    "player_result": "loss" if in_sess < 5 else "win",
                    "termination": "resigned",
                    "opening_family_key": "italian-game",
                    "ply_count": 40,
                    "pgn": "1. e4 e5 *",
                    "analysis_status": "analyzed" if i >= 4941 else "pending",
                }
            )
        db.execute(Game.__table__.insert(), games_bulk)
        db.flush()

        analyzed_ids = list(
            db.scalars(
                select(Game.id).where(Game.analysis_status == "analyzed").order_by(Game.id.asc())
            ).all()
        )
        assert len(analyzed_ids) == 500

        summaries_bulk = [
            {
                "game_id": gid,
                "engine_name": "Stockfish 17.1",
                "analysis_depth": 14,
                "multipv_count": 3,
                "player_accuracy": 79.5,
                "endgame_accuracy": 74.0,
                "endgame_entry_type": "Rook" if idx % 2 == 0 else "Minor-piece",
                "endgame_final_type": "Rook" if idx % 2 == 0 else "Minor-piece",
                "endgame_entry_ply": 28,
                "endgame_peak_wp": 88.0 if idx % 3 == 0 else 60.0,
                "endgame_worst_wp": 18.0 if idx % 4 == 0 else 45.0,
                "tactical_oversight_count": 2,
                "positional_leak_count": 2,
                "calculation_error_count": 1,
                "patterns_version": PATTERNS_VERSION,
            }
            for idx, gid in enumerate(analyzed_ids)
        ]
        db.execute(GameAnalysisSummary.__table__.insert(), summaries_bulk)

        patterns_bulk: list[dict] = []
        for idx, gid in enumerate(analyzed_ids):
            patterns_bulk.append(
                {
                    "user_id": user.id,
                    "linked_account_id": acc.id,
                    "game_id": gid,
                    "ply_number": 15,
                    "pattern_kind": "error_nature",
                    "pattern_key": "one_move_tactical_oversight",
                    "phase": "middlegame",
                    "win_prob_loss": 16.0,
                }
            )
            patterns_bulk.append(
                {
                    "user_id": user.id,
                    "linked_account_id": acc.id,
                    "game_id": gid,
                    "ply_number": 21,
                    "pattern_kind": "error_nature",
                    "pattern_key": "quiet_positional_leak",
                    "phase": "middlegame",
                    "win_prob_loss": 8.0,
                }
            )
            if idx % 10 == 0:
                patterns_bulk.append(
                    {
                        "user_id": user.id,
                        "linked_account_id": acc.id,
                        "game_id": gid,
                        "ply_number": 21,
                        "pattern_kind": "strategic_motif",
                        "pattern_key": "gave_up_bishop_pair_open",
                        "phase": "middlegame",
                        "win_prob_loss": 8.0,
                    }
                )
        db.execute(GameErrorPattern.__table__.insert(), patterns_bulk)
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    client = TestClient(app)

    t0 = time.perf_counter()
    resp = client.get("/api/overview/habits")
    elapsed_sec = time.perf_counter() - t0
    assert resp.status_code == 200
    assert elapsed_sec < 1.0, f"Habits endpoint took {elapsed_sec:.3f}s (budget < 1.0s)"

    data = resp.json()
    assert data["partition"]["overall_games"] == 5441
    assert data["partition"]["overall_analyzed"] == 500
    tilt_dd = data["tilt_and_fatigue"]["tilt"]["drilldown"]
    assert tilt_dd["expected_count"] > 1500

    # P0-4: GET /api/games?tilt_bucket=... with > 1,500 matching live games succeeds cleanly!
    t1 = time.perf_counter()
    g_resp = client.get("/api/games", params=_drilldown_to_query_params(tilt_dd))
    g_elapsed = time.perf_counter() - t1
    assert g_resp.status_code == 200
    assert g_resp.json()["total"] == tilt_dd["expected_count"]
    assert g_elapsed < 1.0


def test_reanalysis_commit_overlapping_and_changed_error_patterns(
    session_factory: sessionmaker[Session],
) -> None:
    """P0-1 regression: re-analyzing the same game with overlapping + changed patterns
    must never trigger IntegrityError on uq_game_error_patterns_game_ply_kind_key."""
    from dataclasses import replace

    from app.analysis.patterns import DetectedPatternRow
    from app.analysis.pipeline import (
        AnalyzedPlyResult,
        GameAnalysisOutput,
        commit_game_analysis,
    )
    from app.analysis.scoring import GameSummaryMetrics
    from app.models import AnalysisJob

    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="reanalyze-overlap-1",
            external_url="https://www.chess.com/game/live/reanalyze-overlap-1",
            played_at=datetime(2026, 4, 5, 12, 0, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            player_color="white",
            white_username="Tester",
            white_rating=1500,
            black_username="Opp",
            black_rating=1500,
            player_result="loss",
            termination="resigned",
            ply_count=1,
            pgn="1. e4 *",
            analysis_status="queued",
        )
        db.add(g)
        db.flush()
        db.add(
            GamePly(
                game_id=g.id,
                ply_number=1,
                side_to_move="white",
                san="e4",
                uci="e2e4",
                fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            )
        )
        job1 = AnalysisJob(
            user_id=user.id,
            game_id=g.id,
            status="running",
            priority=10,
            depth_preset="standard",
            target_depth=12,
        )
        db.add(job1)
        db.commit()
        gid, job1_id = g.id, job1.id

    base_summary = GameSummaryMetrics(
        engine_name="Stockfish 16",
        analysis_depth=12,
        multipv_count=3,
        initial_eval_cp=20,
        initial_eval_mate=None,
        initial_eval_win_prob_white=52.0,
        player_accuracy=75.0,
        opponent_accuracy=80.0,
        opening_accuracy=75.0,
        middlegame_accuracy=None,
        endgame_accuracy=None,
        player_acpl=40.0,
        best_count=0,
        good_count=0,
        inaccuracy_count=0,
        mistake_count=1,
        blunder_count=0,
        missed_opportunity_count=0,
        critical_moments_count=1,
        time_trouble_moves_count=0,
        tt_blunder_count=0,
        tt_mistake_count=0,
        tt_accuracy_sum=0.0,
        normal_clock_moves_count=1,
        normal_clock_blunder_count=0,
        normal_clock_mistake_count=1,
        normal_clock_accuracy_sum=75.0,
        peak_win_prob=52.0,
        worst_win_prob=40.0,
        peak_advantage_cp=20,
        worst_deficit_cp=-100,
        endgame_entry_type="Non-endgame",
        endgame_final_type="Non-endgame",
        endgame_entry_ply=None,
        endgame_peak_wp=None,
        endgame_worst_wp=None,
        tactical_oversight_count=0,
        positional_leak_count=1,
        calculation_error_count=0,
        patterns_version=1,
    )
    ply_res = AnalyzedPlyResult(
        ply_number=1,
        eval_cp=-100,
        eval_mate=None,
        eval_win_prob_white=40.0,
        win_prob_loss=12.0,
        cpl=120,
        best_move_uci="d2d4",
        best_move_san="d4",
        top_pvs=[],
        phase="opening",
        classification="mistake",
        is_critical=True,
        is_time_trouble=False,
    )

    out1 = GameAnalysisOutput(
        summary=base_summary,
        plies=[ply_res],
        patterns=(
            # Overlapping key (will stay in pass 2 with updated win_prob_loss)
            DetectedPatternRow(
                ply_number=1,
                pattern_kind="error_nature",
                pattern_key="quiet_positional_leak",
                phase="opening",
                win_prob_loss=12.0,
            ),
            # Stale key (will be removed in pass 2)
            DetectedPatternRow(
                ply_number=1,
                pattern_kind="strategic_motif",
                pattern_key="delayed_development_or_castling",
                phase="opening",
                win_prob_loss=12.0,
            ),
        ),
    )

    with session_factory() as db:
        assert commit_game_analysis(db, game_id=gid, job_id=job1_id, output=out1) is True

    # Enqueue & commit a deeper re-analysis with overlapping + changed + removed patterns
    with session_factory() as db:
        g_row = db.get(Game, gid)
        assert g_row is not None
        job2 = AnalysisJob(
            user_id=g_row.user_id,
            game_id=gid,
            status="running",
            priority=20,
            depth_preset="deep",
            target_depth=18,
        )
        db.add(job2)
        db.commit()
        job2_id = job2.id

    out2 = GameAnalysisOutput(
        summary=replace(base_summary, analysis_depth=18),
        plies=[replace(ply_res, win_prob_loss=15.5)],
        patterns=(
            # Same (ply_number, pattern_kind, pattern_key) with updated win_prob_loss & phase
            DetectedPatternRow(
                ply_number=1,
                pattern_kind="error_nature",
                pattern_key="quiet_positional_leak",
                phase="middlegame",
                win_prob_loss=15.5,
            ),
            # Brand-new strategic motif replacing the stale one
            DetectedPatternRow(
                ply_number=1,
                pattern_kind="strategic_motif",
                pattern_key="gave_up_bishop_pair_open",
                phase="middlegame",
                win_prob_loss=15.5,
            ),
        ),
    )

    with session_factory() as db:
        assert commit_game_analysis(db, game_id=gid, job_id=job2_id, output=out2) is True

    with session_factory() as db:
        rows = db.scalars(
            select(GameErrorPattern)
            .where(GameErrorPattern.game_id == gid)
            .order_by(GameErrorPattern.pattern_kind, GameErrorPattern.pattern_key)
        ).all()
        actual_rows = [
            (r.ply_number, r.pattern_kind, r.pattern_key, r.phase, r.win_prob_loss)
            for r in rows
        ]
        assert actual_rows == [
            (1, "error_nature", "quiet_positional_leak", "middlegame", 15.5),
            (1, "strategic_motif", "gave_up_bishop_pair_open", "middlegame", 15.5),
        ]


def test_live_analyze_snapshot_vs_core_backfill_bit_for_bit_parity(
    session_factory: sessionmaker[Session],
) -> None:
    """P0-1 / P1-1 regression: live analyze_game_snapshot() + commit_game_analysis() must match
    Core backfill_game_patterns_and_endgames() bit-for-bit, including final ply k == N."""
    import chess

    from app.analysis.pipeline import (
        GameAnalysisSnapshot,
        PlySnapshot,
        analyze_game_snapshot,
        commit_game_analysis,
    )
    from app.engine.uci_analyzer import PositionEvaluation, PvLine
    from app.models import AnalysisJob

    # Open board: ply 1 White plays Bxe5 (loses bishop pair on open board -> quiet_positional_leak
    # + gave_up_bishop_pair_open); ply 2 Black plays dxe5; ply 3 (k == N final ply) White hangs
    # a rook on e1 / plays blunder leaving a mate-in-1 or hanging piece.
    fen0 = "r1bq1rk1/pp3ppp/2pp1n2/4n3/8/1P3N2/PBPPQPPP/R3KB1R w KQ - 0 10"
    b = chess.Board(fen0)
    moves_uci = ["b2e5", "d6e5", "e2e3"]
    ply_tuples: list[tuple[int, str, str, str, str]] = []
    for idx, uci in enumerate(moves_uci, start=1):
        side = "white" if b.turn == chess.WHITE else "black"
        mv = chess.Move.from_uci(uci)
        san = b.san(mv)
        b.push(mv)
        ply_tuples.append((idx, side, san, uci, b.fen()))

    class _ScriptedAnalyzer:
        engine_name = "Stockfish Scripted"
        cached_engine_name = "Stockfish Scripted"

        def evaluate_position(
            self,
            board: chess.Board,
            *,
            depth: int,
            multipv: int,
            timeout_sec: float,
            game: object | None = None,
        ) -> PositionEvaluation:
            del depth, multipv, timeout_sec, game
            key = " ".join(board.fen().split()[:4])
            # B_0: White slightly better, best move is O-O-O (quiet)
            if key == " ".join(fen0.split()[:4]):
                return PositionEvaluation(
                    eval_cp=30,
                    eval_mate=None,
                    eval_win_prob_white=54.0,
                    top_pvs=[
                        PvLine(
                            rank=1,
                            move_uci="e1c1",
                            move_san="O-O-O",
                            san_line=["O-O-O", "Re8"],
                            eval_cp=30,
                            eval_mate=None,
                            eval_win_prob_white=54.0,
                        )
                    ],
                )
            # B_1 (after Bxe5): White dropped to -90 (wp=40%), Black's best is dxe5
            if key == " ".join(ply_tuples[0][4].split()[:4]):
                return PositionEvaluation(
                    eval_cp=-90,
                    eval_mate=None,
                    eval_win_prob_white=40.0,
                    top_pvs=[
                        PvLine(
                            rank=1,
                            move_uci="d6e5",
                            move_san="dxe5",
                            san_line=["dxe5", "Qe3"],
                            eval_cp=-90,
                            eval_mate=None,
                            eval_win_prob_white=40.0,
                        )
                    ],
                )
            # B_2 (after dxe5): still -90, White's best is O-O-O
            if key == " ".join(ply_tuples[1][4].split()[:4]):
                return PositionEvaluation(
                    eval_cp=-90,
                    eval_mate=None,
                    eval_win_prob_white=40.0,
                    top_pvs=[
                        PvLine(
                            rank=1,
                            move_uci="e1c1",
                            move_san="O-O-O",
                            san_line=["O-O-O", "Re8"],
                            eval_cp=-90,
                            eval_mate=None,
                            eval_win_prob_white=40.0,
                        )
                    ],
                )
            # B_3 (k == N final ply after Qe3): White blundered (-400, wp=15%), even with non-empty
            # engine PV on B_N (which is NOT persisted!), live pipeline MUST ignore B_N.top_pvs!
            return PositionEvaluation(
                eval_cp=-400,
                eval_mate=None,
                eval_win_prob_white=15.0,
                top_pvs=[
                    PvLine(
                        rank=1,
                        move_uci="f6g4",
                        move_san="Ng4",
                        san_line=["Ng4", "Qc5"],
                        eval_cp=-400,
                        eval_mate=None,
                        eval_win_prob_white=15.0,
                    )
                ],
            )

        def close(self) -> None:
            return None

    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="parity-game-1",
            external_url="https://www.chess.com/game/live/parity-game-1",
            played_at=datetime(2026, 4, 6, 12, 0, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=fen0,
            player_color="white",
            white_username="Tester",
            white_rating=1500,
            black_username="Opp",
            black_rating=1500,
            player_result="loss",
            termination="resigned",
            ply_count=len(ply_tuples),
            pgn="10. Bxe5 dxe5 11. Qe3 *",
            analysis_status="queued",
        )
        db.add(g)
        db.flush()
        for pnum, side, san, uci, fen in ply_tuples:
            db.add(
                GamePly(
                    game_id=g.id,
                    ply_number=pnum,
                    side_to_move=side,
                    san=san,
                    uci=uci,
                    fen=fen,
                )
            )
        job = AnalysisJob(
            user_id=user.id,
            game_id=g.id,
            status="running",
            priority=10,
            depth_preset="standard",
            target_depth=12,
        )
        db.add(job)
        db.commit()
        gid, job_id, uid = g.id, job.id, user.id

    snap = GameAnalysisSnapshot(
        game_id=gid,
        job_id=job_id,
        user_id=uid,
        initial_fen=fen0,
        player_color="white",
        time_class="rapid",
        time_control="600",
        target_depth=12,
        depth_preset="standard",
        plies=tuple(
            PlySnapshot(
                ply_number=pnum,
                side_to_move=side,
                san=san,
                uci=uci,
                clock_remaining_sec=None,
                time_spent_sec=None,
            )
            for pnum, side, san, uci, _fen in ply_tuples
        ),
    )

    live_out = analyze_game_snapshot(
        snap, analyzer=_ScriptedAnalyzer(), multipv=3, timeout_sec=5.0
    )
    with session_factory() as db:
        assert commit_game_analysis(db, game_id=gid, job_id=job_id, output=live_out) is True

    def _snapshot_persisted(
        db_session: Session,
    ) -> tuple[tuple[object, ...], list[tuple[object, ...]]]:
        summary = db_session.scalar(
            select(GameAnalysisSummary).where(GameAnalysisSummary.game_id == gid)
        )
        assert summary is not None
        summary_vals = (
            summary.endgame_entry_type,
            summary.endgame_final_type,
            summary.endgame_entry_ply,
            summary.endgame_peak_wp,
            summary.endgame_worst_wp,
            summary.tactical_oversight_count,
            summary.positional_leak_count,
            summary.calculation_error_count,
            summary.patterns_version,
        )
        pat_rows = db_session.scalars(
            select(GameErrorPattern)
            .where(GameErrorPattern.game_id == gid)
            .order_by(
                GameErrorPattern.ply_number,
                GameErrorPattern.pattern_kind,
                GameErrorPattern.pattern_key,
            )
        ).all()
        pat_vals = [
            (r.ply_number, r.pattern_kind, r.pattern_key, r.phase, r.win_prob_loss)
            for r in pat_rows
        ]
        return summary_vals, pat_vals

    with session_factory() as db:
        live_summary_vals, live_pat_vals = _snapshot_persisted(db)
        assert any(p[2] == "gave_up_bishop_pair_open" for p in live_pat_vals)
        assert any(p[0] == 3 and p[1] == "error_nature" for p in live_pat_vals)

        # Wipe Spec 006 columns & patterns, then re-compute purely via Core backfill
        summary = db.scalar(
            select(GameAnalysisSummary).where(GameAnalysisSummary.game_id == gid)
        )
        assert summary is not None
        summary.endgame_entry_type = None
        summary.endgame_final_type = None
        summary.endgame_entry_ply = None
        summary.endgame_peak_wp = None
        summary.endgame_worst_wp = None
        summary.tactical_oversight_count = None
        summary.positional_leak_count = None
        summary.calculation_error_count = None
        summary.patterns_version = None
        db.execute(
            GameErrorPattern.__table__.delete().where(GameErrorPattern.game_id == gid)
        )
        db.commit()

        conn = db.connection()
        games_done, _rows_ins = backfill_game_patterns_and_endgames(conn)
        assert games_done == 1
        db.commit()

    with session_factory() as db:
        backfill_summary_vals, backfill_pat_vals = _snapshot_persisted(db)

    assert backfill_summary_vals == live_summary_vals
    assert backfill_pat_vals == live_pat_vals


def test_strategic_leaks_ranked_by_total_impact_with_severity_counts(
    valid_settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe,
) -> None:
    """Higher total win-chance impact ranks above higher raw game count, with severity counts."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        base = datetime(2026, 4, 1, 12, 0, tzinfo=UTC)
        game_ids: list[int] = []
        for idx in range(5):
            g = Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"impact-rank-{idx}",
                external_url=f"https://www.chess.com/game/live/impact-rank-{idx}",
                played_at=base + timedelta(hours=idx * 2),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="Tester",
                white_rating=1500,
                black_username=f"Opp{idx}",
                black_rating=1500,
                player_result="loss",
                termination="resigned",
                ply_count=30,
                pgn="1. e4 e5 *",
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
                    player_accuracy=74.0,
                    patterns_version=PATTERNS_VERSION,
                )
            )
            game_ids.append(g.id)

        # Leak A: 5 games, all mild 11% mistakes -> total_win_prob_loss = 55.0
        for gid in game_ids:
            db.add(
                GameErrorPattern(
                    user_id=user.id,
                    linked_account_id=acc.id,
                    game_id=gid,
                    ply_number=9,
                    pattern_kind="strategic_motif",
                    pattern_key="delayed_development_or_castling",
                    phase="opening",
                    win_prob_loss=11.0,
                    classification="mistake",
                )
            )

        # Leak B: only 4 games, but 2 blunders (30% each) + 1 missed win (20%) + 1 mistake (12%)
        # -> total_win_prob_loss = 92.0 (MUST rank #1 above Leak A!)
        leak_b_specs = [
            (game_ids[0], 30.0, "blunder"),
            (game_ids[1], 30.0, "blunder"),
            (game_ids[2], 20.0, "missed_opportunity"),
            (game_ids[3], 12.0, "mistake"),
        ]
        for gid, wpl, cls in leak_b_specs:
            db.add(
                GameErrorPattern(
                    user_id=user.id,
                    linked_account_id=acc.id,
                    game_id=gid,
                    ply_number=19,
                    pattern_kind="strategic_motif",
                    pattern_key="weakened_castled_king",
                    phase="middlegame",
                    win_prob_loss=wpl,
                    classification=cls,
                )
            )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    client = TestClient(app)
    resp = client.get("/api/overview/habits")
    assert resp.status_code == 200
    items = resp.json()["strategic_leaks"]["items"]
    assert [it["motif_key"] for it in items] == [
        "weakened_castled_king",
        "delayed_development_or_castling",
    ]
    top = items[0]
    assert top["distinct_games"] == 4
    assert top["total_win_prob_loss"] == 92.0
    assert top["blunder_count"] == 2
    assert top["mistake_count"] == 1
    assert top["missed_opportunity_count"] == 1
    second = items[1]
    assert second["distinct_games"] == 5
    assert second["total_win_prob_loss"] == 55.0
    assert second["blunder_count"] == 0
    assert second["mistake_count"] == 5
    assert second["missed_opportunity_count"] == 0


def test_habits_recent_vs_baseline_rate_comparison_and_recent_drilldown_parity(
    valid_settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe,
) -> None:
    """Habits expose guarded recent-vs-prior rates and 100% parity recent drilldowns."""
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        base = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)

        # 40 baseline games + 30 recent games = 70 analyzed games total
        for idx in range(70):
            is_recent = idx >= 40
            g = Game(
                user_id=user.id,
                linked_account_id=acc.id,
                platform="chesscom",
                external_game_id=f"trend-g-{idx}",
                external_url=f"https://www.chess.com/game/live/trend-g-{idx}",
                played_at=base + timedelta(hours=idx * 4),
                time_class="rapid",
                time_control="600",
                rated=True,
                rules="chess",
                player_color="white",
                white_username="Tester",
                white_rating=1500,
                black_username=f"Opp{idx}",
                black_rating=1500,
                player_result="win" if idx % 2 == 0 else "loss",
                termination="resigned",
                ply_count=30,
                pgn="1. e4 e5 *",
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
                    player_accuracy=76.0,
                    patterns_version=PATTERNS_VERSION,
                )
            )
            # weakened_castled_king: 20/40 (50%) in baseline -> 0/30 (0%) in recent (cured!)
            if not is_recent and idx < 20:
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=19,
                        pattern_kind="strategic_motif",
                        pattern_key="weakened_castled_king",
                        phase="middlegame",
                        win_prob_loss=18.0,
                        classification="mistake",
                    )
                )
            # gave_up_bishop_pair_open: 2/40 (5%) in baseline -> 6/30 (20%) in recent (rising!)
            if (not is_recent and idx < 2) or (is_recent and (idx - 40) < 6):
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=21,
                        pattern_kind="strategic_motif",
                        pattern_key="gave_up_bishop_pair_open",
                        phase="middlegame",
                        win_prob_loss=16.0,
                        classification="mistake",
                    )
                )
            # hung_piece tactical motif: 4/40 (10%) in baseline -> 12/30 (40%) in recent
            if (not is_recent and idx < 4) or (is_recent and (idx - 40) < 12):
                db.add(
                    GameErrorPattern(
                        user_id=user.id,
                        linked_account_id=acc.id,
                        game_id=g.id,
                        ply_number=15,
                        pattern_kind="tactical_motif",
                        pattern_key="hung_piece",
                        phase="middlegame",
                        win_prob_loss=24.0,
                        classification="blunder",
                    )
                )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    client = TestClient(app)
    resp = client.get("/api/overview/habits?window=last_30_games")
    assert resp.status_code == 200
    body = resp.json()

    leaks = {it["motif_key"]: it for it in body["strategic_leaks"]["items"]}
    king = leaks["weakened_castled_king"]
    assert king["recent_games"] == 0
    assert king["baseline_games"] == 20
    assert king["rate_comparison"]["status"] == "ok"
    assert king["rate_comparison"]["recent"] == 0.0
    assert king["rate_comparison"]["baseline"] == 50.0
    assert king["rate_comparison"]["delta"] == -50.0
    assert king["recent_drilldown"] is None

    bishop = leaks["gave_up_bishop_pair_open"]
    assert bishop["recent_games"] == 6
    assert bishop["rate_comparison"]["status"] == "ok"
    assert bishop["rate_comparison"]["recent"] == 20.0
    assert bishop["rate_comparison"]["baseline"] == 5.0
    assert bishop["rate_comparison"]["delta"] == 15.0
    assert bishop["recent_drilldown"] is not None
    assert bishop["recent_drilldown"]["expected_count"] == 6

    # Verify 100% count parity on recent_drilldown against /api/games
    dd = bishop["recent_drilldown"]
    games_resp = client.get(
        "/api/games",
        params={
            "strategic_motif": dd["strategic_motif"],
            "analyzed_only": "true",
            "window_slice": dd["window_slice"],
            "snapshot_max_played_at": dd["snapshot_max_played_at"],
            "snapshot_max_game_id": dd["snapshot_max_game_id"],
            "window_min_played_at": dd["window_min_played_at"],
            "window_min_game_id": dd["window_min_game_id"],
            "rated": "true",
        },
    )
    assert games_resp.status_code == 200
    assert games_resp.json()["total"] == 6

    tactical = {it["motif_key"]: it for it in body["tactical_breakdown"]["items"]}
    hung = tactical["hung_piece"]
    assert hung["recent_games"] == 12
    assert hung["rate_comparison"]["status"] == "ok"
    assert hung["rate_comparison"]["recent"] == 40.0
    assert hung["rate_comparison"]["baseline"] == 10.0
    assert hung["rate_comparison"]["delta"] == 30.0
    assert hung["recent_drilldown"]["expected_count"] == 12
