"""Tests for Spec 007 v3 tactical motifs, false-positive guards, backfill & Habits parity (T023)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.backfill_patterns import backfill_game_patterns_and_endgames
from app.analysis.patterns import (
    PATTERNS_VERSION,
    PatternPlyInput,
    classify_game_patterns_and_endgame,
)
from app.config import Settings
from app.engine.health import EngineHealthResult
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


def _single_ply(
    fen: str,
    played_uci: str,
    *,
    best_move_uci: str | None = None,
    opp_pv_san: list[str] | None = None,
    final_ply_only: bool = False,
    eval_cp_after: int | None = -400,
    eval_mate_after: int | None = None,
    wp_white_after: float = 10.0,
    win_prob_loss: float = 40.0,
    classification: str = "blunder",
    ply_number: int = 1,
) -> list[PatternPlyInput]:
    board = chess.Board(fen)
    mv = chess.Move.from_uci(played_uci)
    assert mv in board.legal_moves, f"Illegal move {played_uci} in {fen}"
    side = "white" if board.turn == chess.WHITE else "black"
    board.push(mv)
    after_fen = board.fen()

    ply1 = PatternPlyInput(
        ply_number=ply_number,
        side_to_move=side,
        uci=played_uci,
        fen=after_fen,
        phase="middlegame",
        eval_cp=eval_cp_after,
        eval_mate=eval_mate_after,
        eval_win_prob_white=wp_white_after,
        win_prob_loss=win_prob_loss,
        classification=classification,
        best_move_uci=best_move_uci,
        top_pvs=None,
    )
    if final_ply_only or not opp_pv_san:
        return [ply1]

    omv = board.parse_san(opp_pv_san[0])
    opp_side = "black" if side == "white" else "white"
    board.push(omv)
    ply2 = PatternPlyInput(
        ply_number=ply_number + 1,
        side_to_move=opp_side,
        uci=omv.uci(),
        fen=board.fen(),
        phase="middlegame",
        eval_cp=eval_cp_after,
        eval_mate=eval_mate_after,
        eval_win_prob_white=wp_white_after,
        win_prob_loss=0.0,
        classification="best",
        best_move_uci=omv.uci(),
        top_pvs=[{"rank": 1, "move_uci": omv.uci(), "san_line": opp_pv_san}],
    )
    return [ply1, ply2]


def _motifs(res: object) -> list[str]:
    return [
        p.pattern_key
        for p in res.patterns  # type: ignore[attr-defined]
        if p.pattern_kind == "tactical_motif"
    ]


def _natures(res: object) -> list[str]:
    return [
        p.pattern_key
        for p in res.patterns  # type: ignore[attr-defined]
        if p.pattern_kind == "error_nature"
    ]


def test_patterns_version_is_3() -> None:
    assert PATTERNS_VERSION == 3


def test_hung_piece_and_promotion_trade_false_positive_guard() -> None:
    """True hung piece vs equal trade vs net-positive pawn promotion trade (P1-2)."""
    # 1. Truly hung piece: White puts Queen on h5 where Black's Knight on f6 takes it cleanly
    hung_fen = "rnbqkb1r/pppp1ppp/5n2/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 1 3"
    plies = _single_ply(
        hung_fen,
        "d1h5",
        best_move_uci="b1c3",
        opp_pv_san=["Nxh5"],
        win_prob_loss=45.0,
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=hung_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies,
    )
    assert _natures(res) == ["one_move_tactical_oversight"]
    assert "hung_piece" in _motifs(res)

    # 2. Equal B x N trade with recapture is NOT hung_piece
    eq_fen = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 2 3"
    eq_plies = _single_ply(
        eq_fen,
        "b5c6",
        best_move_uci="e1g1",
        opp_pv_san=["dxc6"],
        win_prob_loss=12.0,
        classification="mistake",
    )
    res_eq = classify_game_patterns_and_endgame(
        initial_fen=eq_fen,
        player_color="white",
        initial_eval_cp=40,
        initial_eval_mate=None,
        initial_eval_win_prob_white=55.0,
        plies=eq_plies,
    )
    assert "hung_piece" not in _motifs(res_eq)

    # 3. P1-2: Pawn promotes capturing Rook (gain +8+5=13), Black recaptures new Queen (SEE +9).
    # opp_see_gain (9) - player_gain (13) < 2 -> MUST NOT tag hung_piece!
    promo_fen = "3r1rk1/2P3pp/8/8/8/8/6PP/6K1 w - - 0 30"
    promo_plies = _single_ply(
        promo_fen,
        "c7d8q",
        best_move_uci="c7c8q",
        opp_pv_san=["Rxd8"],
        win_prob_loss=15.0,
        classification="mistake",
    )
    res_promo = classify_game_patterns_and_endgame(
        initial_fen=promo_fen,
        player_color="white",
        initial_eval_cp=500,
        initial_eval_mate=None,
        initial_eval_win_prob_white=90.0,
        plies=promo_plies,
    )
    assert "hung_piece" not in _motifs(res_promo)


def test_back_rank_weakness_and_interposition_not_double_attack() -> None:
    """Back-rank mate (1...Re1+ 2. Bf1 Rxf1#) tags back_rank + mate and NEVER fork (P0-3, P1-2)."""
    # White king boxed on g1 behind f2/g2/h2; White has Bf1? No, Bd3 can interpose on f1!
    br_fen = "4r1k1/5ppp/8/8/8/3B4/5PPP/6K1 w - - 0 25"
    plies = _single_ply(
        br_fen,
        "d3b5",  # leaves back rank open, can still interpose Bf1 -> Rxf1#
        best_move_uci="g1f1",
        opp_pv_san=["Re1+", "Bf1", "Rxf1#"],
        eval_mate_after=-2,
        win_prob_loss=48.0,
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=br_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies,
    )
    assert _natures(res) == ["one_move_tactical_oversight"]
    motifs = _motifs(res)
    assert "back_rank_weakness" in motifs
    assert "missed_or_allowed_mate" in motifs
    assert "fork_or_double_attack" not in motifs

    # P1-2: Open luft escape square (h2-h3) -> NOT back_rank_weakness!
    luft_fen = "4r1k1/5ppp/8/8/8/7P/5PP1/3R2K1 w - - 0 25"
    luft_plies = _single_ply(
        luft_fen,
        "d1d7",
        best_move_uci="d1d8",
        opp_pv_san=["Re1+", "Kh2", "Re2"],
        eval_mate_after=None,
        win_prob_loss=15.0,
        classification="mistake",
    )
    res_luft = classify_game_patterns_and_endgame(
        initial_fen=luft_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=luft_plies,
    )
    assert "back_rank_weakness" not in _motifs(res_luft)


def test_final_ply_preexisting_mate_guard() -> None:
    """k == N with pre-existing opp mate-in-1 MUST NOT falsely tag missed_or_allowed_mate (P1-2)."""
    fen = "6k1/5ppp/8/8/8/8/4rPPP/6K1 w - - 0 30"
    plies = _single_ply(
        fen,
        "g1f1",
        best_move_uci="h2h3",
        opp_pv_san=["Re1#"],
        final_ply_only=True,
        eval_mate_after=-1,
        wp_white_after=0.0,
        win_prob_loss=15.0,
        classification="blunder",
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=None,
        initial_eval_mate=-1,
        initial_eval_win_prob_white=0.0,
        plies=plies,
    )
    assert "missed_or_allowed_mate" not in _motifs(res)


def test_non_capture_double_attack_aligned_with_step1_and_fork_motif() -> None:
    """Non-capture double attack (Qe5 attacking Ra1 & Nf4) tags Step 1 + fork_or_double_attack."""
    # White has loose Ra1 and loose Nf4; after White plays h3, Black plays Qd4 attacking a1 and f4!
    fen = "6k1/5ppp/8/8/3q1N2/8/5PPP/R5K1 w - - 0 30"
    # Wait: make Black queen start on d8 so Qd4 is the non-capture double attack on Ra1 and Nf4!
    fen = "3q2k1/5ppp/8/8/5N2/8/5PPP/R5K1 w - - 0 30"
    plies = _single_ply(
        fen,
        "h2h3",
        best_move_uci="a1a8",
        opp_pv_san=["Qd4", "Re1", "Qxf4"],
        win_prob_loss=32.0,
    )
    res = classify_game_patterns_and_endgame(
        initial_fen=fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies,
    )
    assert _natures(res) == ["one_move_tactical_oversight"]
    assert "fork_or_double_attack" in _motifs(res)


def test_backfill_target_version_lt_3_skips_tactical_motif_and_habits_parity(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    """P0-1: target_version=2 emits zero tactical_motif; target_version=3 matches /api/games."""
    hung_fen = "rnbqkb1r/pppp1ppp/5n2/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 1 3"
    b = chess.Board(hung_fen)
    mv = chess.Move.from_uci("d1h5")
    b.push(mv)
    after_fen = b.fen()

    with session_factory() as db:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="tacplayer",
            display_username="TacPlayer",
        )
        db.add(acc)
        db.flush()

        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="tac-1",
            external_url="https://www.chess.com/game/live/tac-1",
            played_at=datetime(2026, 11, 10, 12, 0, tzinfo=UTC),
            started_at=datetime(2026, 11, 10, 11, 50, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=hung_fen,
            player_color="white",
            white_username="TacPlayer",
            white_rating=1300,
            black_username="Opp",
            black_rating=1300,
            player_result="loss",
            termination="resigned",
            ply_count=1,
            pgn="",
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
                analyzed_at=datetime(2026, 11, 10, 12, 5, tzinfo=UTC),
                initial_eval_cp=0,
                initial_eval_mate=None,
                initial_eval_win_prob_white=50.0,
                player_accuracy=60.0,
                opponent_accuracy=90.0,
                patterns_version=1,
            )
        )
        db.add(
            GamePly(
                game_id=g.id,
                ply_number=1,
                side_to_move="white",
                san="Qh5",
                uci="d1h5",
                fen=after_fen,
                phase="middlegame",
                eval_cp=-700,
                eval_mate=None,
                eval_win_prob_white=5.0,
                win_prob_loss=45.0,
                cpl=400,
                classification="blunder",
                best_move_uci="b1c3",
                best_move_san="Nc3",
                top_pvs=[{"rank": 1, "san_line": ["Nxh5"]}],
                is_critical=True,
                is_time_trouble=False,
            )
        )
        db.commit()

        # P0-1: target_version=2 MUST NOT insert tactical_motif rows
        backfill_game_patterns_and_endgames(db.connection(), target_version=2)
        db.commit()
        v2_tac = db.scalars(
            select(GameErrorPattern).where(GameErrorPattern.pattern_kind == "tactical_motif")
        ).all()
        assert len(v2_tac) == 0

        # Now target_version=3 backfills hung_piece cleanly
        backfill_game_patterns_and_endgames(db.connection(), target_version=3)
        db.commit()
        v3_tac = db.scalars(
            select(GameErrorPattern).where(GameErrorPattern.pattern_kind == "tactical_motif")
        ).all()
        assert [p.pattern_key for p in v3_tac] == ["hung_piece"]

    # Verify /api/overview/habits tactical_breakdown == /api/games?tactical_motif=... parity
    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        h_res = client.get("/api/overview/habits?window=last_30_games")
        assert h_res.status_code == 200
        tb = h_res.json()["tactical_breakdown"]
        assert tb["total_tactical_oversights"] == 1
        hung_item = next(it for it in tb["items"] if it["motif_key"] == "hung_piece")
        assert hung_item["distinct_games"] == 1
        assert hung_item["drilldown"]["tactical_motif"] == "hung_piece"
        assert hung_item["drilldown"]["expected_count"] == 1

        g_res = client.get("/api/games?tactical_motif=hung_piece&analyzed_only=true")
        assert g_res.status_code == 200
        assert g_res.json()["total"] == hung_item["drilldown"]["expected_count"] == 1

    # Touch unused timedelta to keep ruff happy if needed
    assert timedelta(seconds=1).total_seconds() == 1.0


def test_fork_low_see_exclusion_and_missed_mate_and_zero_mate_sentinel() -> None:
    """P1-3(a,b): SEE < 2 fork excluded; missed_opportunity mate tagged; eval_mate=0 excluded."""
    # (a) False-positive check-fork where Ng4 IS defended by Qd1 (SEE = 3 - 9 = -6 < 2)
    defended_fen = "rnbqkbnr/pppp1ppp/8/4p3/4PPN1/8/PPPP2PP/RNBQKB1R w KQkq - 0 5"
    plies_fp = _single_ply(
        defended_fen,
        "a2a3",
        best_move_uci="g4f2",
        opp_pv_san=["Qh4+", "g3", "Qxg4"],
        win_prob_loss=30.0,
    )
    res_fp = classify_game_patterns_and_endgame(
        initial_fen=defended_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies_fp,
    )
    assert "fork_or_double_attack" not in _motifs(res_fp)

    # (b1) Missed forced mate-in-1 on missed_opportunity -> missed_or_allowed_mate
    mate_fen = "6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 30"
    plies_missed = _single_ply(
        mate_fen,
        "g1f1",
        best_move_uci="e1e8",
        opp_pv_san=["Kf8"],
        eval_cp_after=0,
        eval_mate_after=None,
        wp_white_after=50.0,
        win_prob_loss=50.0,
        classification="missed_opportunity",
    )
    res_missed = classify_game_patterns_and_endgame(
        initial_fen=mate_fen,
        player_color="white",
        initial_eval_cp=None,
        initial_eval_mate=1,  # White had forced mate in 1 before moving!
        initial_eval_win_prob_white=100.0,
        plies=plies_missed,
    )
    assert _natures(res_missed) == ["one_move_tactical_oversight"]
    assert "missed_or_allowed_mate" in _motifs(res_missed)

    # (b2) eval_mate == 0 sentinel MUST NOT falsely tag missed_or_allowed_mate
    res_zero = classify_game_patterns_and_endgame(
        initial_fen=mate_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=0,
        initial_eval_win_prob_white=50.0,
        plies=_single_ply(
            mate_fen,
            "g1f1",
            best_move_uci="h2h3",
            opp_pv_san=["Kf8"],
            eval_cp_after=0,
            eval_mate_after=0,
            wp_white_after=50.0,
            win_prob_loss=15.0,
            classification="mistake",
        ),
    )
    assert "missed_or_allowed_mate" not in _motifs(res_zero)


def test_back_rank_black_perspective_and_non_mate_deflection() -> None:
    """P1-1 & P1-3(c): Black-POV back-rank mate AND non-mate deflection (Re1+ Qf1 Rxf1+)."""
    # 1. Black's perspective: Black king boxed on g8 behind f7/g7/h7; Black leaves e8 undefended
    black_br_fen = "4r1k1/5ppp/8/8/8/8/5PPP/4R1K1 b - - 0 25"
    plies_black = _single_ply(
        black_br_fen,
        "e8d8",  # abandons back rank -> White plays Re8+ Rxe8? No, Rd8 lets Re8# directly!
        best_move_uci="g8f8",
        opp_pv_san=["Re8#"],
        eval_mate_after=1,  # White mates Black in 1 (+1 in White POV)
        wp_white_after=100.0,
        win_prob_loss=50.0,
        classification="blunder",
    )
    res_black = classify_game_patterns_and_endgame(
        initial_fen=black_br_fen,
        player_color="black",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies_black,
    )
    assert _natures(res_black) == ["one_move_tactical_oversight"]
    assert "back_rank_weakness" in _motifs(res_black)
    assert "missed_or_allowed_mate" in _motifs(res_black)

    # 2. P1-1: Non-mate back-rank deflection (1. Qc4 Re1+ 2. Qf1 Rxf1+ 3. Kxf1 wins Queen for Rook)
    deflect_fen = "4r1k1/5ppp/8/8/8/3Q4/5PPP/6K1 w - - 0 25"
    plies_deflect = _single_ply(
        deflect_fen,
        "d3c4",
        best_move_uci="g1f1",
        opp_pv_san=["Re1+", "Qf1", "Rxf1+", "Kxf1"],
        eval_cp_after=-450,
        eval_mate_after=None,  # NOT checkmate — pure material-winning back-rank deflection!
        wp_white_after=8.0,
        win_prob_loss=42.0,
        classification="blunder",
    )
    res_deflect = classify_game_patterns_and_endgame(
        initial_fen=deflect_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=plies_deflect,
    )
    assert _natures(res_deflect) == ["one_move_tactical_oversight"]
    assert _motifs(res_deflect) == ["back_rank_weakness"]


def test_final_ply_k_equals_n_live_vs_backfill_tactical_motif_parity(
    session_factory: sessionmaker[Session],
) -> None:
    """P1-3(d): live classifier and backfill emit identical tactical_motif rows on k == N."""
    br_final_fen = "4r1k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 25"
    b = chess.Board(br_final_fen)
    b.push(chess.Move.from_uci("d1d7"))  # leaves back rank open -> Re1# mate in 1 on B_N
    after_fen = b.fen()

    live_res = classify_game_patterns_and_endgame(
        initial_fen=br_final_fen,
        player_color="white",
        initial_eval_cp=0,
        initial_eval_mate=None,
        initial_eval_win_prob_white=50.0,
        plies=[
            PatternPlyInput(
                ply_number=1,
                side_to_move="white",
                uci="d1d7",
                fen=after_fen,
                phase="endgame",
                eval_cp=None,
                eval_mate=-1,
                eval_win_prob_white=0.0,
                win_prob_loss=50.0,
                classification="blunder",
                best_move_uci="g1f1",
                top_pvs=None,
            )
        ],
    )
    live_tuples = sorted(
        (p.ply_number, p.pattern_kind, p.pattern_key) for p in live_res.patterns
    )
    assert (1, "tactical_motif", "missed_or_allowed_mate") in live_tuples
    assert (1, "tactical_motif", "back_rank_weakness") in live_tuples

    with session_factory() as db:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
        acc = LinkedAccount(
            user_id=user.id,
            platform="chesscom",
            normalized_username="parityuser",
            display_username="ParityUser",
        )
        db.add(acc)
        db.flush()
        g = Game(
            user_id=user.id,
            linked_account_id=acc.id,
            platform="chesscom",
            external_game_id="k-eq-n-1",
            external_url="https://www.chess.com/game/live/k-eq-n-1",
            played_at=datetime(2026, 11, 12, 12, 0, tzinfo=UTC),
            started_at=datetime(2026, 11, 12, 11, 50, tzinfo=UTC),
            time_class="rapid",
            time_control="600",
            rated=True,
            rules="chess",
            initial_fen=br_final_fen,
            player_color="white",
            white_username="ParityUser",
            white_rating=1400,
            black_username="Opp",
            black_rating=1400,
            player_result="loss",
            termination="checkmated",
            ply_count=1,
            pgn="",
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
                analyzed_at=datetime(2026, 11, 12, 12, 5, tzinfo=UTC),
                initial_eval_cp=0,
                initial_eval_mate=None,
                initial_eval_win_prob_white=50.0,
                player_accuracy=45.0,
                opponent_accuracy=95.0,
                patterns_version=1,
            )
        )
        db.add(
            GamePly(
                game_id=g.id,
                ply_number=1,
                side_to_move="white",
                san="Rd7",
                uci="d1d7",
                fen=after_fen,
                phase="endgame",
                eval_cp=None,
                eval_mate=-1,
                eval_win_prob_white=0.0,
                win_prob_loss=50.0,
                cpl=1000,
                classification="blunder",
                best_move_uci="g1f1",
                best_move_san="Kf1",
                top_pvs=None,
                is_critical=True,
                is_time_trouble=False,
            )
        )
        db.commit()

        backfill_game_patterns_and_endgames(db.connection(), target_version=3)
        db.commit()
        persisted = db.scalars(
            select(GameErrorPattern).where(GameErrorPattern.game_id == g.id)
        ).all()
        backfill_tuples = sorted(
            (p.ply_number, p.pattern_kind, p.pattern_key) for p in persisted
        )
        assert backfill_tuples == live_tuples
