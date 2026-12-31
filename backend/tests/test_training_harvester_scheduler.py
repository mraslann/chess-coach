"""Unit & DB tests for Spec 008 drill harvesting, deduplication, SAVEPOINT safety & SM-2."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.pipeline import (
    AnalyzedPlyResult,
    GameAnalysisOutput,
    commit_game_analysis,
)
from app.analysis.scoring import ScoredPlyInput, aggregate_game_summary
from app.models import (
    AnalysisJob,
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    GamePly,
    LinkedAccount,
    TrainingDrill,
    User,
)
from app.training.harvester import (
    DRILLS_HARVESTER_VERSION,
    ensure_recent_drills_harvested,
    extract_game_quiz_items,
    harvest_drills_for_game,
)
from app.training.scheduler import (
    apply_schedule_to_drill,
    compute_sm2_update,
    is_drill_actionable,
    is_drill_review_due,
    rank_drills_for_queue,
)
from app.training.themes import escape_like, format_theme_tags, parse_theme_tags


def _seed_user_and_account(db: Session) -> tuple[User, LinkedAccount]:
    user = User(slug="local", display_name="Local Player")
    db.add(user)
    db.flush()
    acct = LinkedAccount(
        user_id=user.id,
        platform="chess.com",
        normalized_username="tester",
        display_username="Tester",
    )
    db.add(acct)
    db.flush()
    return user, acct


def _seed_analyzed_game(
    db: Session,
    *,
    user_id: int,
    account_id: int,
    ext_id: str,
    played_at: datetime,
    moves_san: list[str],
    blunder_ply: int,
    best_move_san: str,
    best_line_san: list[str] | None = None,
    wp_before_white: float = 58.0,
    wp_after_white: float = 28.0,
    eval_mate_before: int | None = None,
    phase: str = "middlegame",
    endgame_type: str = "Non-endgame",
    opening_name: str = "London System",
    patterns: list[tuple[int, str, str]] | None = None,
    initial_fen: str | None = None,
) -> Game:
    game = Game(
        user_id=user_id,
        linked_account_id=account_id,
        platform="chess.com",
        external_game_id=ext_id,
        external_url=f"https://www.chess.com/game/live/{ext_id}",
        played_at=played_at,
        time_class="rapid",
        time_control="600",
        rated=True,
        rules="chess",
        initial_fen=initial_fen,
        player_color="white",
        white_username="Tester",
        white_rating=1510,
        black_username="Opponent15",
        black_rating=1505,
        player_result="loss",
        termination="resigned",
        eco_code="D02",
        opening_name=opening_name,
        ply_count=len(moves_san),
        pgn="1. d4 d5",
        analysis_status="analyzed",
    )
    db.add(game)
    db.flush()

    summary = GameAnalysisSummary(
        game_id=game.id,
        engine_name="Stockfish 17.1",
        analysis_depth=14,
        multipv_count=3,
        analyzed_at=played_at,
        initial_eval_cp=20,
        initial_eval_mate=eval_mate_before if blunder_ply == 1 else None,
        initial_eval_win_prob_white=wp_before_white if blunder_ply == 1 else 52.0,
        player_accuracy=76.5,
        opening_accuracy=82.0,
        endgame_accuracy=71.0 if endgame_type != "Non-endgame" else None,
        endgame_entry_type=endgame_type,
        endgame_final_type=endgame_type,
        patterns_version=3,
    )
    db.add(summary)

    board = chess.Board(initial_fen) if initial_fen else chess.Board()
    for ply_num, san in enumerate(moves_san, start=1):
        side = "white" if board.turn == chess.WHITE else "black"
        mv = board.parse_san(san)
        best_uci = mv.uci()
        best_san = san
        top_pvs = [
            {
                "rank": 1,
                "move_uci": best_uci,
                "move_san": best_san,
                "san_line": [best_san],
                "eval_cp": 20,
                "eval_mate": None,
                "eval_win_prob_white": 52.0,
            }
        ]
        wp_loss = 0.0
        classification = "best"
        eval_wp = 52.0
        eval_mate = None

        if ply_num == blunder_ply - 1:
            eval_wp = wp_before_white
            eval_mate = eval_mate_before
        elif ply_num == blunder_ply:
            best_mv = board.parse_san(best_move_san)
            best_uci = best_mv.uci()
            best_san = board.san(best_mv)
            san_line = best_line_san if best_line_san else [best_san]
            top_pvs = [
                {
                    "rank": 1,
                    "move_uci": best_uci,
                    "move_san": best_san,
                    "san_line": san_line,
                    "eval_cp": None if eval_mate_before is not None else 110,
                    "eval_mate": eval_mate_before,
                    "eval_win_prob_white": wp_before_white,
                }
            ]
            wp_loss = max(0.0, wp_before_white - wp_after_white)
            classification = "blunder" if wp_loss >= 20.0 else "mistake"
            eval_wp = wp_after_white

        board.push(mv)
        db.add(
            GamePly(
                game_id=game.id,
                ply_number=ply_num,
                side_to_move=side,
                san=san,
                uci=mv.uci(),
                fen=board.fen(),
                eval_cp=0,
                eval_mate=eval_mate,
                eval_win_prob_white=eval_wp,
                win_prob_loss=wp_loss,
                cpl=int(wp_loss * 5),
                best_move_uci=best_uci,
                best_move_san=best_san,
                top_pvs=top_pvs,
                phase=phase,
                classification=classification,
                is_critical=wp_loss >= 15.0,
            )
        )

    for p_ply, p_kind, p_key in patterns or []:
        db.add(
            GameErrorPattern(
                user_id=user_id,
                linked_account_id=account_id,
                game_id=game.id,
                ply_number=p_ply,
                pattern_kind=p_kind,
                pattern_key=p_key,
                phase=phase,
                win_prob_loss=30.0,
                classification="blunder",
            )
        )
    db.flush()
    return game


def test_theme_tags_escaping_and_parsing() -> None:
    assert escape_like("hung_piece%\\") == "hung\\_piece\\%\\\\"
    tags = format_theme_tags("hung_piece", ["endgame:Rook", "hung_piece"])
    assert tags == "|hung_piece|endgame:Rook|"
    assert parse_theme_tags(tags) == ["hung_piece", "endgame:Rook"]


def test_harvest_dedup_preserves_original_provenance_and_multi_theme(db_session: Session) -> None:
    user, acct = _seed_user_and_account(db_session)
    t1 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)

    # Game 1: blunder on ply 3 (1. e4 e5 2. Qh5?? instead of Nf3)
    g1 = _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="g1",
        played_at=t1,
        moves_san=["e4", "e5", "Qh5", "Nc6"],
        blunder_ply=3,
        best_move_san="Nf3",
        phase="endgame",
        endgame_type="Rook",
        patterns=[(3, "tactical_motif", "hung_piece")],
    )
    # Game 2: exact same fen_before + best_move_uci (duplicate position)
    g2 = _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="g2",
        played_at=t2,
        moves_san=["e4", "e5", "Qh5", "Nc6"],
        blunder_ply=3,
        best_move_san="Nf3",
        phase="endgame",
        endgame_type="Rook",
        patterns=[(3, "tactical_motif", "hung_piece")],
    )
    db_session.commit()

    inserted_1 = harvest_drills_for_game(db_session, g1)
    db_session.commit()
    assert inserted_1 == 1

    inserted_2 = harvest_drills_for_game(db_session, g2)
    db_session.commit()
    assert inserted_2 == 0

    drills = db_session.scalars(select(TrainingDrill)).all()
    assert len(drills) == 1
    d = drills[0]
    # P0-5: original provenance strictly preserved on dedup
    assert d.game_id == g1.id
    assert d.ply_number == 3
    assert d.game_played_at == t1
    # P0-1: multi-theme tags include BOTH hung_piece and endgame:Rook
    assert d.primary_theme == "hung_piece"
    assert "|hung_piece|" in d.theme_tags
    assert "|endgame:Rook|" in d.theme_tags
    assert g1.analysis_summary is not None
    assert g1.analysis_summary.drills_harvested_version == DRILLS_HARVESTER_VERSION
    assert g2.analysis_summary is not None
    assert g2.analysis_summary.drills_harvested_version == DRILLS_HARVESTER_VERSION


def test_harvest_detects_forced_two_move_tactical_sequence(db_session: Session) -> None:
    user, acct = _seed_user_and_account(db_session)
    # Back-rank mate in 2: doubled rooks on e1/e2 (Re8+ Rxe8 Rxe8#)
    mate2_fen = "3r2k1/5ppp/8/8/8/8/4RPPP/4R1K1 w - - 0 25"
    g = _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="mate2",
        played_at=datetime(2026, 12, 10, tzinfo=UTC),
        initial_fen=mate2_fen,
        moves_san=["h3", "Kf8"],
        blunder_ply=1,
        best_move_san="Re8+",
        best_line_san=["Re8+", "Rxe8", "Rxe8#"],
        wp_before_white=100.0,
        wp_after_white=50.0,
        eval_mate_before=2,
        phase="middlegame",
        patterns=[(1, "tactical_motif", "missed_or_allowed_mate")],
    )
    db_session.commit()

    assert harvest_drills_for_game(db_session, g) == 1
    db_session.commit()

    drill = db_session.scalar(select(TrainingDrill).where(TrainingDrill.game_id == g.id))
    assert drill is not None
    assert drill.is_multi_move is True
    assert drill.best_line_uci == ["e2e8", "d8e8", "e1e8"]


def test_quiz_extractor_garbage_time_filter_and_zero_spoiler_fields(db_session: Session) -> None:
    user, acct = _seed_user_and_account(db_session)
    # Already dead-lost before move (wp_before = 3.0) -> filtered as garbage time,
    # triggering top-3 fallback when no non-garbage mistakes exist!
    g = _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="garbage",
        played_at=datetime(2026, 12, 10, tzinfo=UTC),
        moves_san=["e4", "e5", "Qh5", "Nc6"],
        blunder_ply=3,
        best_move_san="Nf3",
        wp_before_white=3.0,
        wp_after_white=0.0,
    )
    # Force win_prob_loss >= 10 on ply 3 to test garbage-time fallback
    ply3 = next(p for p in g.plies if p.ply_number == 3)
    ply3.win_prob_loss = 15.0
    ply3.classification = "mistake"
    db_session.commit()

    quiz = extract_game_quiz_items(
        game=g,
        plies=list(g.plies),
        patterns=list(g.error_patterns),
        summary=g.analysis_summary,
    )
    assert quiz.total_items == 1
    item = quiz.items[0]
    assert item.ply_number == 3
    assert item.hint_origin_square == "g1"  # Nf3 starts on g1
    # Strict zero-spoiler schema check
    dumped = item.model_dump()
    assert "best_move_uci" not in dumped
    assert "best_move_san" not in dumped
    assert "history_uci_to_pre_move" not in dumped
    assert "is_multi_move" not in dumped


def test_ensure_recent_drills_harvested_is_idempotent_on_repeated_calls(
    db_session: Session,
) -> None:
    user, acct = _seed_user_and_account(db_session)
    _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="idem1",
        played_at=datetime(2026, 12, 10, tzinfo=UTC),
        moves_san=["d4", "d5", "Qd3", "Nf6"],
        blunder_ply=3,
        best_move_san="Bf4",
        phase="opening",
    )
    db_session.commit()

    first = ensure_recent_drills_harvested(db_session, user_id=user.id)
    second = ensure_recent_drills_harvested(db_session, user_id=user.id)
    assert first == 1
    assert second == 0


def test_sm2_schedule_progression_and_actionable_due_count(db_session: Session) -> None:
    now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)

    # Clean solve ladder: 1d -> 3d -> 7d -> 14d (mastered) -> 30d+
    u1 = compute_sm2_update(
        current_interval_days=0,
        current_ease_factor=2.5,
        current_repetitions=0,
        outcome="solved",
        now=now,
    )
    assert (u1.interval_days, u1.status, u1.repetitions) == (1, "learning", 1)

    u2 = compute_sm2_update(
        current_interval_days=u1.interval_days,
        current_ease_factor=u1.ease_factor,
        current_repetitions=u1.repetitions,
        outcome="solved",
        now=now,
    )
    assert (u2.interval_days, u2.status, u2.repetitions) == (4, "review", 2)

    u3 = compute_sm2_update(
        current_interval_days=u2.interval_days,
        current_ease_factor=u2.ease_factor,
        current_repetitions=u2.repetitions,
        outcome="solved",
        now=now,
    )
    assert (u3.interval_days, u3.status, u3.repetitions) == (14, "mastered", 3)

    u4 = compute_sm2_update(
        current_interval_days=u3.interval_days,
        current_ease_factor=u3.ease_factor,
        current_repetitions=u3.repetitions,
        outcome="solved",
        now=now,
    )
    assert u4.interval_days >= 30 and u4.status == "mastered"

    # Hinted / playable -> 1d learning, does not reset mastery repetitions to 0
    uh = compute_sm2_update(
        current_interval_days=7,
        current_ease_factor=2.5,
        current_repetitions=3,
        outcome="hinted",
        now=now,
    )
    assert (uh.interval_days, uh.status, uh.repetitions, uh.requeue_in_session) == (
        1,
        "learning",
        3,
        False,
    )

    # Failed / revealed -> rep=0, 1d learning, requeue_in_session=True
    uf = compute_sm2_update(
        current_interval_days=7,
        current_ease_factor=2.5,
        current_repetitions=3,
        outcome="failed",
        now=now,
    )
    assert (uf.interval_days, uf.status, uf.repetitions, uf.requeue_in_session) == (
        1,
        "learning",
        0,
        True,
    )

    # Verify actionable due_count vs review_due_count + queue ordering
    user, acct = _seed_user_and_account(db_session)
    g = _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="sched1",
        played_at=now - timedelta(days=2),
        moves_san=["e4", "e5", "Qh5", "Nc6"],
        blunder_ply=3,
        best_move_san="Nf3",
    )
    db_session.commit()
    harvest_drills_for_game(db_session, g, now=now)
    db_session.commit()

    drill = db_session.scalar(select(TrainingDrill))
    assert drill is not None
    assert is_drill_actionable(drill, now) is True
    assert is_drill_review_due(drill, now) is False  # new != review due

    apply_schedule_to_drill(drill, outcome="solved", now=now)
    assert is_drill_actionable(drill, now) is False  # scheduled tomorrow
    assert is_drill_actionable(drill, now + timedelta(days=2)) is True
    assert is_drill_review_due(drill, now + timedelta(days=2)) is True
    ranked = rank_drills_for_queue(
        [drill],
        now=now + timedelta(days=2),
        recent_game_ids={g.id},
        active_recent_themes=set(),
    )
    assert [d.id for d in ranked] == [drill.id]


def test_commit_game_analysis_reanalysis_reconciles_drills_cleanly(db_session: Session) -> None:
    """P0-3 regression: re-analyzing a game removes stale untouched drills, suspends practiced
    stale drills, and inserts new drills cleanly inside the unlink-safety block without autoflush
    errors."""
    user, acct = _seed_user_and_account(db_session)
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    g = _seed_analyzed_game(
        db_session,
        user_id=user.id,
        account_id=acct.id,
        ext_id="reanalyze-1",
        played_at=now,
        moves_san=["e4", "e5", "Qh5", "Nc6"],
        blunder_ply=3,
        best_move_san="Nf3",
        wp_before_white=54.0,
        wp_after_white=30.0,
    )
    db_session.commit()

    # Seed two stale pre-existing drills on plies 1 (untouched new) and 5 (practiced learning)
    stale_untouched = TrainingDrill(
        user_id=user.id,
        linked_account_id=acct.id,
        game_id=g.id,
        ply_number=1,
        fen_before=chess.Board().fen(),
        side_to_move="white",
        played_uci="e2e4",
        played_san="e4",
        best_move_uci="d2d4",
        best_move_san="d4",
        win_prob_white_before=52.0,
        win_prob_loss=15.0,
        classification="mistake",
        phase="opening",
        is_multi_move=False,
        category="openings",
        primary_theme="opening:italian-game",
        secondary_themes=[],
        theme_tags="|opening:italian-game|",
        game_played_at=now,
        opponent_username="Opp",
        status="new",
        due_at=now,
        attempts_count=0,
    )
    stale_practiced = TrainingDrill(
        user_id=user.id,
        linked_account_id=acct.id,
        game_id=g.id,
        ply_number=5,
        fen_before=chess.Board().fen(),
        side_to_move="white",
        played_uci="a2a3",
        played_san="a3",
        best_move_uci="g1f3",
        best_move_san="Nf3",
        win_prob_white_before=52.0,
        win_prob_loss=15.0,
        classification="mistake",
        phase="middlegame",
        is_multi_move=False,
        category="tactics",
        primary_theme="hung_piece",
        secondary_themes=[],
        theme_tags="|hung_piece|",
        game_played_at=now,
        opponent_username="Opp",
        status="learning",
        due_at=now,
        attempts_count=2,
    )
    job = AnalysisJob(
        user_id=user.id,
        game_id=g.id,
        priority=10,
        depth_preset="standard",
        target_depth=12,
        status="running",
        attempts=1,
    )
    db_session.add_all([stale_untouched, stale_practiced, job])
    db_session.commit()

    # Build a fresh analysis output where ply 3 is the sole blunder
    b = chess.Board()
    analyzed_plies: list[AnalyzedPlyResult] = []
    scored_inputs: list[ScoredPlyInput] = []
    for idx, san in enumerate(["e4", "e5", "Qh5", "Nc6"], start=1):
        side = "white" if b.turn == chess.WHITE else "black"
        mv = b.parse_san(san)
        b.push(mv)
        is_blunder = idx == 3
        phase = "middlegame" if is_blunder else "opening"
        cls = "blunder" if is_blunder else "best"
        wp_white = 30.0 if is_blunder else 54.0
        wp_loss = 24.0 if is_blunder else 0.0
        cpl = 240 if is_blunder else 0
        analyzed_plies.append(
            AnalyzedPlyResult(
                ply_number=idx,
                eval_cp=-220 if is_blunder else 25,
                eval_mate=None,
                eval_win_prob_white=wp_white,
                win_prob_loss=wp_loss,
                cpl=cpl,
                best_move_uci="g1f3" if is_blunder else mv.uci(),
                best_move_san="Nf3" if is_blunder else san,
                top_pvs=[],
                phase=phase,  # type: ignore[arg-type]
                classification=cls,  # type: ignore[arg-type]
                is_critical=is_blunder,
                is_time_trouble=False,
            )
        )
        scored_inputs.append(
            ScoredPlyInput(
                side_to_move=side,
                phase=phase,  # type: ignore[arg-type]
                classification=cls,  # type: ignore[arg-type]
                eval_cp=-220 if is_blunder else 25,
                eval_mate=None,
                eval_win_prob_white=wp_white,
                win_prob_loss=wp_loss,
                cpl=cpl,
                is_critical=is_blunder,
                is_time_trouble=False,
            )
        )

    summary = aggregate_game_summary(
        player_color="white",
        time_class="rapid",
        engine_name="Stockfish 17.1",
        analysis_depth=12,
        multipv_count=3,
        initial_eval_cp=25,
        initial_eval_mate=None,
        initial_eval_win_prob_white=54.0,
        plies=scored_inputs,
    )
    output = GameAnalysisOutput(summary=summary, plies=analyzed_plies, patterns=())

    ok = commit_game_analysis(db_session, game_id=g.id, job_id=job.id, output=output)
    assert ok is True

    drills = db_session.scalars(
        select(TrainingDrill)
        .where(TrainingDrill.game_id == g.id)
        .order_by(TrainingDrill.ply_number)
    ).all()
    by_ply = {d.ply_number: d for d in drills}
    assert 1 not in by_ply  # untouched stale drill removed cleanly
    assert 3 in by_ply and by_ply[3].status == "new"  # new drill harvested
    assert 5 in by_ply and by_ply[5].status == "suspended"  # practiced stale drill suspended


def test_select_varied_all_due_drills_mixes_phases_and_randomizes() -> None:
    """All due selection balances across tactics/strategic/endgames/openings and shuffles."""
    import random
    from dataclasses import dataclass

    from app.training.scheduler import select_varied_all_due_drills

    @dataclass
    class _FakeDrill:
        id: int
        game_id: int
        status: str
        due_at: datetime
        primary_theme: str
        theme_tags: str
        category: str
        win_prob_loss: float
        game_played_at: datetime

    now = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
    pool: list[_FakeDrill] = []
    did = 1
    # 30 severe tactics, 15 strategic, 15 endgames, 15 openings
    for i in range(30):
        pool.append(
            _FakeDrill(
                id=did,
                game_id=100 + did,
                status="new",
                due_at=now,
                primary_theme="hung_piece",
                theme_tags="|hung_piece|",
                category="tactics",
                win_prob_loss=45.0 - i * 0.2,
                game_played_at=now - timedelta(hours=i),
            )
        )
        did += 1
    for i in range(15):
        pool.append(
            _FakeDrill(
                id=did,
                game_id=100 + did,
                status="new",
                due_at=now,
                primary_theme="weakened_castled_king",
                theme_tags="|weakened_castled_king|",
                category="strategic",
                win_prob_loss=20.0 - i * 0.2,
                game_played_at=now - timedelta(hours=i),
            )
        )
        did += 1
    for i in range(15):
        pool.append(
            _FakeDrill(
                id=did,
                game_id=100 + did,
                status="new",
                due_at=now,
                primary_theme="endgame:Rook",
                theme_tags="|endgame:Rook|",
                category="endgames",
                win_prob_loss=18.0 - i * 0.2,
                game_played_at=now - timedelta(hours=i),
            )
        )
        did += 1
    for i in range(15):
        pool.append(
            _FakeDrill(
                id=did,
                game_id=100 + did,
                status="new",
                due_at=now,
                primary_theme="opening:caro-kann-defense",
                theme_tags="|opening:caro-kann-defense|",
                category="openings",
                win_prob_loss=15.0 - i * 0.2,
                game_played_at=now - timedelta(hours=i),
            )
        )
        did += 1

    # Add 2 overdue learning reviews that MUST be included
    for rev_i in range(2):
        pool.append(
            _FakeDrill(
                id=did,
                game_id=500 + rev_i,
                status="learning",
                due_at=now - timedelta(hours=2),
                primary_theme="fork_or_double_attack",
                theme_tags="|fork_or_double_attack|",
                category="tactics",
                win_prob_loss=22.0,
                game_played_at=now - timedelta(days=2),
            )
        )
        did += 1

    deck_a = select_varied_all_due_drills(
        pool,
        limit=20,
        now=now,
        recent_game_ids={d.game_id for d in pool},
        active_recent_themes={"hung_piece"},
        rng=random.Random(101),
    )
    deck_b = select_varied_all_due_drills(
        pool,
        limit=20,
        now=now,
        recent_game_ids={d.game_id for d in pool},
        active_recent_themes={"hung_piece"},
        rng=random.Random(202),
    )

    assert len(deck_a) == 20
    # Every category represented in the mixed deck (not 20 tactics in a row!)
    cats_a = {d.category for d in deck_a}
    assert cats_a == {"tactics", "strategic", "endgames", "openings"}
    # Both overdue learning reviews preserved
    assert sum(1 for d in deck_a if d.status == "learning") == 2
    # Different seeds produce genuinely different drill sequences
    assert [d.id for d in deck_a] != [d.id for d in deck_b]


def test_rank_and_filtered_selection_prioritize_recent_games_and_cap_overdue() -> None:
    """Recent week's games beat older blunders, and filtered tabs cap overdue reviews & shuffle."""
    import random
    from dataclasses import dataclass

    from app.training.scheduler import select_balanced_filtered_drills

    @dataclass
    class _FakeDrill:
        id: int
        game_id: int
        status: str
        due_at: datetime
        primary_theme: str
        theme_tags: str
        category: str
        win_prob_loss: float
        game_played_at: datetime

    now = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
    recent_new = _FakeDrill(
        id=1,
        game_id=1001,
        status="new",
        due_at=now,
        primary_theme="hung_piece",
        theme_tags="|hung_piece|",
        category="tactics",
        win_prob_loss=30.0,
        game_played_at=now - timedelta(days=1),
    )
    older_big_blunder = _FakeDrill(
        id=2,
        game_id=1002,
        status="new",
        due_at=now,
        primary_theme="hung_piece",
        theme_tags="|hung_piece|",
        category="tactics",
        win_prob_loss=85.0,
        game_played_at=now - timedelta(days=20),
    )
    ranked_new = rank_drills_for_queue(
        [older_big_blunder, recent_new],
        now=now,
        recent_game_ids={1001, 1002},
        active_recent_themes={"hung_piece"},
    )
    # This week's mistake surfaces ahead of a 20-day-old blunder even if older loss was larger
    assert [d.id for d in ranked_new] == [1, 2]

    # Filtered queue with 10 overdue reviews + 20 fresh drills caps reviews at ~20% (<= 4 of 20)
    pool: list[_FakeDrill] = []
    for i in range(10):
        pool.append(
            _FakeDrill(
                id=100 + i,
                game_id=2000 + i,
                status="learning",
                due_at=now - timedelta(days=5 - i * 0.2),
                primary_theme="hung_piece",
                theme_tags="|hung_piece|",
                category="tactics",
                win_prob_loss=40.0,
                game_played_at=now - timedelta(days=18),
            )
        )
    for i in range(20):
        pool.append(
            _FakeDrill(
                id=200 + i,
                game_id=3000 + i,
                status="new",
                due_at=now,
                primary_theme="hung_piece",
                theme_tags="|hung_piece|",
                category="tactics",
                win_prob_loss=28.0 + i * 0.5,
                game_played_at=now - timedelta(hours=i * 6),
            )
        )

    deck_1 = select_balanced_filtered_drills(
        pool,
        limit=20,
        now=now,
        recent_game_ids={d.game_id for d in pool},
        active_recent_themes={"hung_piece"},
        rng=random.Random(11),
    )
    deck_2 = select_balanced_filtered_drills(
        pool,
        limit=20,
        now=now,
        recent_game_ids={d.game_id for d in pool},
        active_recent_themes={"hung_piece"},
        rng=random.Random(22),
    )
    assert len(deck_1) == 20
    assert sum(1 for d in deck_1 if d.status == "learning") == 4
    assert sum(1 for d in deck_1 if d.status == "new") == 16
    assert [d.id for d in deck_1] != [d.id for d in deck_2]
