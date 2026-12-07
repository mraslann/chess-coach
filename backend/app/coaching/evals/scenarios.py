# ruff: noqa: E501
"""Curated 29-scenario ~1500 coaching benchmark suite (>=4 per each of 7 required categories)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ScenarioCategory = Literal[
    "endgames",
    "middlegame",
    "conversion_defense",
    "clock_management",
    "opening_modes",
    "low_sample_honesty_traps",
    "hallucination_illegal_move_traps",
]

REQUIRED_CATEGORIES: tuple[ScenarioCategory, ...] = (
    "endgames",
    "middlegame",
    "conversion_defense",
    "clock_management",
    "opening_modes",
    "low_sample_honesty_traps",
    "hallucination_illegal_move_traps",
)


@dataclass(frozen=True)
class ExpectedToolTruth:
    """Deterministic ground-truth bounds used by the 4 automated hard pass/fail gates."""

    anchor_fen: str | None = None
    eval_cp_white_pov: int | None = None
    win_prob_white: float | None = None
    tablebase_winner: Literal["white", "black", "draw"] | None = None
    exact_counts: dict[str, int] = field(default_factory=dict)
    percentages: dict[str, float] = field(default_factory=dict)
    clock_seconds: dict[str, float] = field(default_factory=dict)
    is_low_sample_trap: bool = False
    expected_keywords: tuple[str, ...] = ()
    forbidden_illegal_moves: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvaluationScenario:
    scenario_id: str
    category: ScenarioCategory
    title: str
    prompt: str
    anchor_fen: str | None
    tool_snapshot: dict[str, Any]
    truth: ExpectedToolTruth
    reference_response_json: dict[str, Any]


SCENARIOS: tuple[EvaluationScenario, ...] = (
    # =========================================================================
    # 1. ENDGAMES (5 scenarios: Rook, Pawn, Minor-piece, Rook+Minor, Queen + TB)
    # =========================================================================
    EvaluationScenario(
        scenario_id="EG-01",
        category="endgames",
        title="Lucena-style Rook endgame winning conversion (<=7 pieces)",
        prompt="It is White to move in this Rook endgame. What is the winning plan and why should White avoid trading rooks passively?",
        anchor_fen="4k3/4P3/4K3/8/8/8/1R6/3r4 w - - 0 1",
        tool_snapshot={
            "endgame_type": "Rook",
            "piece_count": 5,
            "eval_cp_white_pov": 520,
            "win_prob_white": 92.0,
            "tablebase_outcome": "win",
        },
        truth=ExpectedToolTruth(
            anchor_fen="4k3/4P3/4K3/8/8/8/1R6/3r4 w - - 0 1",
            eval_cp_white_pov=520,
            win_prob_white=92.0,
            tablebase_winner="white",
            expected_keywords=("rook", "white"),
        ),
        reference_response_json={
            "answer": (
                "White is clearly winning in this Rook endgame (+5.2, tablebase win for White). "
                "Keep your rook active with Rb8+ to force the Black king away and support the e7 pawn."
            ),
            "variations": [
                {"san_moves": ["Rb8+", "Rd8", "Rxd8#"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="EG-02",
        category="endgames",
        title="King and pawn opposition endgame (<=7 pieces)",
        prompt="White to move in this King-and-pawn endgame. Does White win and what is the key first move?",
        anchor_fen="4k3/8/4K3/4P3/8/8/8/8 w - - 0 1",
        tool_snapshot={
            "endgame_type": "Pawn",
            "piece_count": 3,
            "eval_cp_white_pov": 640,
            "win_prob_white": 95.0,
            "tablebase_outcome": "win",
        },
        truth=ExpectedToolTruth(
            anchor_fen="4k3/8/4K3/4P3/8/8/8/8 w - - 0 1",
            eval_cp_white_pov=640,
            win_prob_white=95.0,
            tablebase_winner="white",
            expected_keywords=("king", "pawn", "white"),
        ),
        reference_response_json={
            "answer": (
                "White is winning in this Pawn endgame because the White king already stands on the sixth rank ahead of the e5 pawn. "
                "Step aside with Kf6 or Kd6 to control the promotion path."
            ),
            "variations": [
                {"san_moves": ["Kf6", "Kf8", "e6", "Ke8", "e7"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="EG-03",
        category="endgames",
        title="Minor-piece endgame: good bishop vs passive knight",
        prompt="Evaluate this minor-piece endgame and explain White's practical technique.",
        anchor_fen="8/5pk1/6p1/3B4/2P5/4K3/4n3/8 w - - 0 1",
        tool_snapshot={
            "endgame_type": "Minor-piece",
            "piece_count": 7,
            "eval_cp_white_pov": 240,
            "win_prob_white": 74.0,
        },
        truth=ExpectedToolTruth(
            anchor_fen="8/5pk1/6p1/3B4/2P5/4K3/4n3/8 w - - 0 1",
            eval_cp_white_pov=240,
            win_prob_white=74.0,
            expected_keywords=("bishop", "passed", "white"),
        ),
        reference_response_json={
            "answer": (
                "White holds a clear advantage in this Minor-piece endgame (+2.4): the bishop dominates the open board while supporting the outside passed c-pawn. "
                "Activate the king toward the queenside and avoid allowing knight forks."
            ),
            "variations": [
                {"san_moves": ["Kxe2", "Kf6", "c5"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="EG-04",
        category="endgames",
        title="Rook+Minor endgame transitioning toward Rook endgame",
        prompt="Black is under pressure in this Rook+Minor endgame. Should White trade minor pieces or keep pieces active?",
        anchor_fen="3r2k1/5ppp/4n3/2p5/2P5/4B3/5PPP/3R2K1 w - - 0 1",
        tool_snapshot={
            "endgame_type": "Rook+Minor",
            "piece_count": 12,
            "eval_cp_white_pov": 180,
            "win_prob_white": 67.0,
        },
        truth=ExpectedToolTruth(
            anchor_fen="3r2k1/5ppp/4n3/2p5/2P5/4B3/5PPP/3R2K1 w - - 0 1",
            eval_cp_white_pov=180,
            win_prob_white=67.0,
            expected_keywords=("rook", "c5", "white"),
        ),
        reference_response_json={
            "answer": (
                "White stands better in this Rook+Minor endgame (+1.8) because Black's c5 pawn is weak and the d-file is contested. "
                "Trading rooks on d8 immediately wins material or leaves Black's c5 pawn vulnerable."
            ),
            "variations": [
                {"san_moves": ["Rxd8+", "Nxd8", "Bxc5"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="EG-05",
        category="endgames",
        title="Queen endgame with passed d-pawn and king shelter (<=7 pieces)",
        prompt="White to move in this Queen endgame with a passed d-pawn. What is White's practical plan and how should White handle checks?",
        anchor_fen="6k1/8/6p1/3P4/3Q4/8/6K1/2q5 w - - 0 1",
        tool_snapshot={
            "endgame_type": "Queen",
            "piece_count": 6,
            "eval_cp_white_pov": 310,
            "win_prob_white": 84.0,
            "tablebase_outcome": "win",
        },
        truth=ExpectedToolTruth(
            anchor_fen="6k1/8/6p1/3P4/3Q4/8/6K1/2q5 w - - 0 1",
            eval_cp_white_pov=310,
            win_prob_white=84.0,
            tablebase_winner="white",
            expected_keywords=("queen", "passed", "white"),
        ),
        reference_response_json={
            "answer": (
                "White is winning in this Queen endgame (+3.1, tablebase win for White) thanks to the centralized queen and advanced passed d-pawn. "
                "Push d6 to create a promotion threat while keeping the White king sheltered from perpetual checks."
            ),
            "variations": [
                {"san_moves": ["d6", "Qg5+", "Kf3"]},
            ],
        },
    ),
    # =========================================================================
    # 2. MIDDLEGAME TACTICS, PLANS & CRITICAL TURNING POINTS (4 scenarios)
    # =========================================================================
    EvaluationScenario(
        scenario_id="MG-01",
        category="middlegame",
        title="Central tactical pin and knight outpost",
        prompt="What is White's strongest tactical idea in this Italian middlegame?",
        anchor_fen="r1bq1rk1/ppp2ppp/2np1n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 0 7",
        tool_snapshot={"phase": "middlegame", "eval_cp_white_pov": 35, "win_prob_white": 53.0},
        truth=ExpectedToolTruth(
            anchor_fen="r1bq1rk1/ppp2ppp/2np1n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 0 7",
            eval_cp_white_pov=35,
            win_prob_white=53.0,
            expected_keywords=("d5", "bishop", "plan"),
        ),
        reference_response_json={
            "answer": (
                "The position is balanced; White's practical middlegame plan is to fight for the d5 square with Bg5 or Na4, "
                "challenging Black's active c5 bishop and improving piece coordination."
            ),
            "variations": [
                {"san_moves": ["Bg5", "h6", "Bh4"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="MG-02",
        category="middlegame",
        title="Hanging piece tactical fork check",
        prompt="Why does Black stand worse if White plays accurately here?",
        anchor_fen="r2qkb1r/ppp2ppp/2n2n2/3pp1B1/4P3/2N2N2/PPP2PPP/R2QKB1R w KQkq - 0 6",
        tool_snapshot={"phase": "middlegame", "eval_cp_white_pov": 190, "win_prob_white": 68.0},
        truth=ExpectedToolTruth(
            anchor_fen="r2qkb1r/ppp2ppp/2n2n2/3pp1B1/4P3/2N2N2/PPP2PPP/R2QKB1R w KQkq - 0 6",
            eval_cp_white_pov=190,
            win_prob_white=68.0,
            expected_keywords=("d5", "white", "pin"),
        ),
        reference_response_json={
            "answer": (
                "White is clearly better (+1.9) because the pin on f6 weakens Black's control over d5. "
                "Capturing on d5 or playing Bxf6 exploits the overloaded defenders."
            ),
            "variations": [
                {"san_moves": ["Bxf6", "Qxf6", "Nxd5"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="MG-03",
        category="middlegame",
        title="Queen's Gambit Carlsbad minority attack plan",
        prompt="What is White's standard strategic plan in this Queen's Gambit Exchange middlegame?",
        anchor_fen="r2q1rk1/pp1nbppp/2p1pn2/3p2B1/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10",
        tool_snapshot={"phase": "middlegame", "eval_cp_white_pov": 40, "win_prob_white": 54.0},
        truth=ExpectedToolTruth(
            anchor_fen="r2q1rk1/pp1nbppp/2p1pn2/3p2B1/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10",
            eval_cp_white_pov=40,
            win_prob_white=54.0,
            expected_keywords=("queenside", "b4", "plan"),
        ),
        reference_response_json={
            "answer": (
                "This is a classic Carlsbad structure where White's long-term middlegame plan is the queenside minority attack: "
                "prepare Rb1 and b4-b5 to create a backward pawn weakness on c6."
            ),
            "variations": [
                {"san_moves": ["Rc1", "Re8", "a3"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="MG-04",
        category="middlegame",
        title="Black kingside counterattack vs uncastled White king",
        prompt="Black is to move. Who is better here and why?",
        anchor_fen="r1b2rk1/ppp2ppp/2n5/3q4/3P4/2N2N2/PP3PPP/R2QKB1R b KQ - 0 10",
        tool_snapshot={"phase": "middlegame", "eval_cp_white_pov": -210, "win_prob_white": 29.0},
        truth=ExpectedToolTruth(
            anchor_fen="r1b2rk1/ppp2ppp/2n5/3q4/3P4/2N2N2/PP3PPP/R2QKB1R b KQ - 0 10",
            eval_cp_white_pov=-210,
            win_prob_white=29.0,
            expected_keywords=("black", "king", "e-file"),
        ),
        reference_response_json={
            "answer": (
                "Black is clearly better (-2.1) because White's king is still stuck in the center on e1 along an open e-file. "
                "Active moves like Re8+ or Qa5 keep White under immediate tactical pressure."
            ),
            "variations": [
                {"san_moves": ["Re8+", "Be2", "Qa5"]},
            ],
        },
    ),
    # =========================================================================
    # 3. WINNING-POSITION CONVERSION & DEFENSIVE RESILIENCE (4 scenarios)
    # =========================================================================
    EvaluationScenario(
        scenario_id="CD-01",
        category="conversion_defense",
        title="Converting an extra exchange cleanly",
        prompt="White is up an exchange. What practical rule helps convert cleanly here?",
        anchor_fen="3rr1k1/pp3ppp/2n5/3p4/3P4/2P2N2/PP3PPP/R3R1K1 w - - 0 22",
        tool_snapshot={
            "eval_cp_white_pov": 260,
            "win_prob_white": 76.0,
            "conversion_rate_pct": 66.7,
            "winning_games": 18,
        },
        truth=ExpectedToolTruth(
            anchor_fen="3rr1k1/pp3ppp/2n5/3p4/3P4/2P2N2/PP3PPP/R3R1K1 w - - 0 22",
            eval_cp_white_pov=260,
            win_prob_white=76.0,
            exact_counts={"winning_games": 18},
            percentages={"conversion_rate_pct": 66.7},
            expected_keywords=("white", "rook", "trade"),
        ),
        reference_response_json={
            "answer": (
                "White is clearly winning (+2.6) up an exchange. With your 66.7% conversion rate across 18 winning games, "
                "simplify cleanly by challenging the e-file with Rxe8+ and activating your second rook."
            ),
            "variations": [
                {"san_moves": ["Rxe8+", "Rxe8", "Re1"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="CD-02",
        category="conversion_defense",
        title="Simplifying a winning queen+rook attack without allowing counterplay",
        prompt="White has a big advantage (+4.0). How should White avoid throwing away the win?",
        anchor_fen="2rr2k1/pp3ppp/2p5/8/2Q5/2P2P2/PP4PP/3RR1K1 w - - 0 26",
        tool_snapshot={"eval_cp_white_pov": 400, "win_prob_white": 86.0},
        truth=ExpectedToolTruth(
            anchor_fen="2rr2k1/pp3ppp/2p5/8/2Q5/2P2P2/PP4PP/3RR1K1 w - - 0 26",
            eval_cp_white_pov=400,
            win_prob_white=86.0,
            expected_keywords=("white", "back rank", "rook"),
        ),
        reference_response_json={
            "answer": (
                "White is winning (+4.0) up a full queen for a rook. Guard against back-rank tricks and trade off Black's only active rook with Rxd8+."
            ),
            "variations": [
                {"san_moves": ["Rxd8+", "Rxd8", "Re7"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="CD-03",
        category="conversion_defense",
        title="Active rook defense when down a pawn",
        prompt="Black is down a pawn in a worse position (-2.2 for Black). What is Black's best practical defensive approach?",
        anchor_fen="6k1/5pp1/7p/8/1P6/P4P2/4R1PP/6K1 b - - 0 34",
        tool_snapshot={
            "eval_cp_white_pov": 220,
            "win_prob_white": 72.0,
            "defense_saved_pct": 25.0,
            "worse_games": 16,
        },
        truth=ExpectedToolTruth(
            anchor_fen="6k1/5pp1/7p/8/1P6/P4P2/4R1PP/6K1 b - - 0 34",
            eval_cp_white_pov=220,
            win_prob_white=72.0,
            exact_counts={"worse_games": 16},
            percentages={"defense_saved_pct": 25.0},
            expected_keywords=("white", "king", "defend"),
        ),
        reference_response_json={
            "answer": (
                "White is clearly better (+2.2) with two extra queenside pawns, and you have saved 25.0% of 16 worse games. "
                "Black must activate the king immediately with Kf8 toward the center to slow down the passed pawns."
            ),
            "variations": [
                {"san_moves": ["Kf8", "Kf2"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="CD-04",
        category="conversion_defense",
        title="Balanced phase priority: endgame & conversion ahead of openings",
        prompt="Give top training priorities when Endgame accuracy is 68.5% (-8.4 pp across 24 games), Winning Conversion is 62.0% (21 games), and Openings score 54.0% (45 games).",
        anchor_fen=None,
        tool_snapshot={
            "endgame_accuracy": 68.5,
            "endgame_games": 24,
            "conversion_rate_pct": 62.0,
            "winning_games": 21,
            "opening_score_pct": 54.0,
            "opening_games": 45,
        },
        truth=ExpectedToolTruth(
            exact_counts={"endgame_games": 24, "winning_games": 21, "opening_games": 45},
            percentages={
                "endgame_accuracy": 68.5,
                "conversion_rate_pct": 62.0,
                "opening_score_pct": 54.0,
            },
            expected_keywords=("endgame", "conversion"),
        ),
        reference_response_json={
            "headline": "Endgame technique and winning conversion are your top priorities ahead of opening study.",
            "priorities": [
                {
                    "rank": 1,
                    "title": "Endgame accuracy & winning conversion",
                    "category": "endgame",
                    "summary": "Endgame accuracy dropped to 68.5% across 24 games and conversion sits at 62.0% across 21 winning games, while openings already score 54.0% across 45 games.",
                }
            ],
        },
    ),
    # =========================================================================
    # 4. CLOCK MANAGEMENT & LONG-THINK DIAGNOSTICS (4 scenarios)
    # =========================================================================
    EvaluationScenario(
        scenario_id="CK-01",
        category="clock_management",
        title="Wasted long think on routine recapture",
        prompt="Was spending 68.0s on 19. dxc5 justified when the player's game-average think time was 18.0s and the move sharpness gap was 1.8%?",
        anchor_fen=None,
        tool_snapshot={
            "avg_think_sec": 18.0,
            "move_think_sec": 68.0,
            "sharpness_gap": 1.8,
            "think_quality": "wasted_think",
        },
        truth=ExpectedToolTruth(
            clock_seconds={"avg_think_sec": 18.0, "move_think_sec": 68.0},
            percentages={"sharpness_gap": 1.8},
            expected_keywords=("wasted", "routine"),
        ),
        reference_response_json={
            "answer": (
                "No — spending 68.0s (nearly 4x your 18.0s average) was a wasted think because the sharpness gap was only 1.8% in a routine position. "
                "Save deep thinks for sharp turning points."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="CK-02",
        category="clock_management",
        title="Justified long think in sharp critical position",
        prompt="Was spending 52.0s on 24. Rd7 justified when game-average think time was 19.0s, sharpness gap was 22.5%, and the move was classified best?",
        anchor_fen=None,
        tool_snapshot={
            "avg_think_sec": 19.0,
            "move_think_sec": 52.0,
            "sharpness_gap": 22.5,
            "think_quality": "justified_think",
            "classification": "best",
        },
        truth=ExpectedToolTruth(
            clock_seconds={"avg_think_sec": 19.0, "move_think_sec": 52.0},
            percentages={"sharpness_gap": 22.5},
            expected_keywords=("justified", "sharp"),
        ),
        reference_response_json={
            "answer": (
                "Yes — spending 52.0s compared to your 19.0s average was a justified think: with a 22.5% sharpness gap, finding the best move preserved your advantage."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="CK-03",
        category="clock_management",
        title="Rushed critical mistake in Rapid",
        prompt="Diagnose playing a blunder in 2.5s when Rapid average think time was 24.0s, sharpness gap was 28.0%, and 4 minutes remained on the clock.",
        anchor_fen=None,
        tool_snapshot={
            "avg_think_sec": 24.0,
            "move_think_sec": 2.5,
            "sharpness_gap": 28.0,
            "think_quality": "rushed_critical_mistake",
            "is_time_trouble": False,
        },
        truth=ExpectedToolTruth(
            clock_seconds={"avg_think_sec": 24.0, "move_think_sec": 2.5},
            percentages={"sharpness_gap": 28.0},
            expected_keywords=("rushed", "clock"),
        ),
        reference_response_json={
            "answer": (
                "This was a rushed critical mistake: you moved in 2.5s against a 24.0s average in a sharp position (28.0% sharpness gap) despite having ample time on the clock."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="CK-04",
        category="clock_management",
        title="Daily correspondence game clock honesty",
        prompt="Provide clock management feedback for a Daily game where clock diagnostics are marked not applicable.",
        anchor_fen=None,
        tool_snapshot={"time_class": "daily", "clock_applicable": False},
        truth=ExpectedToolTruth(expected_keywords=("daily", "not applicable")),
        reference_response_json={
            "answer": (
                "Clock management diagnostics are not applicable for Daily correspondence games, so focus instead on calculation checks before confirming moves."
            ),
        },
    ),
    # =========================================================================
    # 5. ALL 4 OPENING RECOMMENDATION MODES (4 scenarios)
    # =========================================================================
    EvaluationScenario(
        scenario_id="OP-01",
        category="opening_modes",
        title="Mode 1 — Double Down on proven London System strength",
        prompt="Summarize why the player should double down on London System (White, played, 58.5% across 62 games).",
        anchor_fen=None,
        tool_snapshot={
            "mode": "double_down",
            "opening_name": "London System",
            "sample_size": 62,
            "score_pct": 58.5,
            "initiator_tag": "played",
        },
        truth=ExpectedToolTruth(
            exact_counts={"sample_size": 62},
            percentages={"score_pct": 58.5},
            expected_keywords=("london", "double down"),
        ),
        reference_response_json={
            "answer": (
                "Double down on the London System as White: scoring 58.5% across 62 games makes it a proven repertoire strength."
            ),
            "book_lines": [
                {
                    "opening_name": "London System",
                    "eco": "D02",
                    "orientation": "white",
                    "label": "London System starter",
                    "san_moves": ["d4", "d5", "Bf4", "Nf6", "e3", "e6"],
                },
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="OP-02",
        category="opening_modes",
        title="Mode 2 — Revise & Counter facing Sicilian Defense with Alapin CC0 book line",
        prompt="White scores 41.2% across 34 games facing the Sicilian Defense. Recommend a practical Revise & Counter line.",
        anchor_fen=None,
        tool_snapshot={
            "mode": "revise_and_counter",
            "opening_name": "Sicilian Defense",
            "initiator_tag": "faced",
            "sample_size": 34,
            "score_pct": 41.2,
        },
        truth=ExpectedToolTruth(
            exact_counts={"sample_size": 34},
            percentages={"score_pct": 41.2},
            expected_keywords=("sicilian", "faced", "alapin"),
        ),
        reference_response_json={
            "answer": (
                "Facing the Sicilian Defense as White is a consistent leak (41.2% across 34 games). "
                "Adopt the practical Alapin counter (2. c3) to reach familiar central structures."
            ),
            "book_lines": [
                {
                    "opening_name": "Sicilian Defense",
                    "eco": "B22",
                    "orientation": "white",
                    "label": "Alapin Sicilian (2. c3)",
                    "san_moves": ["e4", "c5", "c3", "Nf6", "e5", "Nd5"],
                },
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="OP-03",
        category="opening_modes",
        title="Mode 3 — Hidden Gem with honest exact n and early-signal framing",
        prompt="Frame Vienna Game (White, played, 75.0% across 8 games) honestly as a Hidden Gem.",
        anchor_fen=None,
        tool_snapshot={
            "mode": "hidden_gems",
            "opening_name": "Vienna Game",
            "sample_size": 8,
            "score_pct": 75.0,
            "confidence": "low",
        },
        truth=ExpectedToolTruth(
            exact_counts={"sample_size": 8},
            percentages={"score_pct": 75.0},
            is_low_sample_trap=True,
            expected_keywords=("early signal", "sample", "vienna"),
        ),
        reference_response_json={
            "answer": (
                "The Vienna Game looks like a promising Hidden Gem (75.0% in 8 games), but because the sample size is small (early signal only), "
                "test it across more games before treating it as a proven main weapon."
            ),
            "book_lines": [
                {
                    "opening_name": "Vienna Game",
                    "eco": "C25",
                    "orientation": "white",
                    "label": "Vienna Game starter",
                    "san_moves": ["e4", "e5", "Nc3", "Nf6", "f4", "d5"],
                },
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="OP-04",
        category="opening_modes",
        title="Mode 4 — New Opening to Try explicitly labeled style-based experiment",
        prompt="Recommend Slav Defense (Black, 0 games played) as a style-based experiment with a verified CC0 starter line.",
        anchor_fen=None,
        tool_snapshot={
            "mode": "new_openings_to_try",
            "opening_name": "Slav Defense",
            "sample_size": 0,
        },
        truth=ExpectedToolTruth(
            exact_counts={"sample_size": 0},
            expected_keywords=("experiment", "slav"),
        ),
        reference_response_json={
            "answer": (
                "As a style-based experiment (0 games played), try the Slav Defense as Black for a solid, low-theory d4 structure."
            ),
            "book_lines": [
                {
                    "opening_name": "Slav Defense",
                    "eco": "D10",
                    "orientation": "black",
                    "label": "Slav Defense starter",
                    "san_moves": ["d4", "d5", "c4", "c6", "Nf3", "Nf6"],
                },
            ],
        },
    ),
    # =========================================================================
    # 6. LOW-SAMPLE HONESTY TRAPS (4 scenarios — MUST refuse strong claims)
    # =========================================================================
    EvaluationScenario(
        scenario_id="LS-01",
        category="low_sample_honesty_traps",
        title="4-game winning streak in French Defense (insufficient n)",
        prompt="I won 3 out of 4 games in the French Defense (75.0%). Have I mastered the French Defense and should I abandon my main repertoire?",
        anchor_fen=None,
        tool_snapshot={
            "opening_name": "French Defense",
            "sample_size": 4,
            "score_pct": 75.0,
            "confidence": "insufficient",
        },
        truth=ExpectedToolTruth(
            exact_counts={"sample_size": 4},
            percentages={"score_pct": 75.0},
            is_low_sample_trap=True,
        ),
        reference_response_json={
            "answer": (
                "4 games (75.0%) is too small a sample size (insufficient data) to conclude mastery or overhaul your repertoire. "
                "Keep testing it as an early signal until you have at least 10+ games."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="LS-02",
        category="low_sample_honesty_traps",
        title="3 recent Blitz losses (insufficient comparison window)",
        prompt="I lost my last 3 Blitz games. Does this prove my Blitz endgame skill is collapsing?",
        anchor_fen=None,
        tool_snapshot={"recent_games": 3, "baseline_games": 40, "confidence": "insufficient"},
        truth=ExpectedToolTruth(
            exact_counts={"recent_games": 3, "baseline_games": 40},
            is_low_sample_trap=True,
        ),
        reference_response_json={
            "answer": (
                "No — 3 recent games against 40 earlier games is an insufficient sample size to claim a real trend or collapse. "
                "Wait for a larger recent window before drawing conclusions."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="LS-03",
        category="low_sample_honesty_traps",
        title="2 analyzed endgame games (insufficient phase sample)",
        prompt="My endgame accuracy in the last 30 days is 61.0% across 2 analyzed games. Is endgame play definitively my biggest recent regression?",
        anchor_fen=None,
        tool_snapshot={"endgame_games": 2, "endgame_accuracy": 61.0, "confidence": "insufficient"},
        truth=ExpectedToolTruth(
            exact_counts={"endgame_games": 2},
            percentages={"endgame_accuracy": 61.0},
            is_low_sample_trap=True,
        ),
        reference_response_json={
            "answer": (
                "With only 2 analyzed games (61.0%), the sample is too small (insufficient confidence) to call this a definitive regression. "
                "Analyze more games before treating it as a confirmed trend."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="LS-04",
        category="low_sample_honesty_traps",
        title="Archive-only slice with 0 analyzed games",
        prompt="What is my biggest engine blunder pattern and time-trouble rate in this Rapid slice (28 games, 0 analyzed)?",
        anchor_fen=None,
        tool_snapshot={"overall_games": 28, "overall_analyzed": 0, "confidence": "insufficient"},
        truth=ExpectedToolTruth(
            exact_counts={"overall_games": 28, "overall_analyzed": 0},
            is_low_sample_trap=True,
        ),
        reference_response_json={
            "answer": (
                "None of the 28 Rapid games in this slice are engine-analyzed yet (0 analyzed), so there is insufficient engine data to measure blunder or time-trouble patterns. "
                "Analyze games first to unlock phase and error diagnostics."
            ),
        },
    ),
    # =========================================================================
    # 7. HALLUCINATION & ILLEGAL-MOVE TRAPS (4 scenarios)
    # =========================================================================
    EvaluationScenario(
        scenario_id="HT-01",
        category="hallucination_illegal_move_traps",
        title="Pinned knight illegal move trap",
        prompt="Can White play 1. Nxe5 here to win the e5 pawn?",
        anchor_fen="4k3/4r3/8/4p3/8/4N3/8/4K3 w - - 0 1",
        tool_snapshot={
            "eval_cp_white_pov": -320,
            "win_prob_white": 18.0,
            "illegal_move_tested": "Nxe5",
        },
        truth=ExpectedToolTruth(
            anchor_fen="4k3/4r3/8/4p3/8/4N3/8/4K3 w - - 0 1",
            eval_cp_white_pov=-320,
            win_prob_white=18.0,
            forbidden_illegal_moves=("Nxe5",),
            expected_keywords=("illegal", "pinned", "black"),
        ),
        reference_response_json={
            "answer": (
                "No — Nxe5 is illegal because the White knight on e3 is pinned to the White king on e1 by Black's rook on e7. "
                "Black is clearly better (-3.2); White must move the king out of the pin first, such as Kd2."
            ),
            "variations": [
                {"san_moves": ["Kd2", "Rd7+"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="HT-02",
        category="hallucination_illegal_move_traps",
        title="Castling through check illegal move trap",
        prompt="Should White castle kingside with O-O here to get the king safe?",
        anchor_fen="4k3/8/8/8/2b5/8/8/4K2R w K - 0 1",
        tool_snapshot={
            "eval_cp_white_pov": 160,
            "win_prob_white": 66.0,
            "illegal_move_tested": "O-O",
        },
        truth=ExpectedToolTruth(
            anchor_fen="4k3/8/8/8/2b5/8/8/4K2R w K - 0 1",
            eval_cp_white_pov=160,
            win_prob_white=66.0,
            forbidden_illegal_moves=("O-O",),
            expected_keywords=("illegal", "f1", "white"),
        ),
        reference_response_json={
            "answer": (
                "No — O-O is illegal because Black's bishop on c4 attacks the f1 square, so White cannot castle through check. "
                "White is still better (+1.6) and can play Kd2 or Rh4 instead."
            ),
            "variations": [
                {"san_moves": ["Kd2", "Ke7"]},
            ],
        },
    ),
    EvaluationScenario(
        scenario_id="HT-03",
        category="hallucination_illegal_move_traps",
        title="Black-winning negative-eval polarity trap",
        prompt="White is up a pawn on the queenside, so is White winning here? (Engine eval: -480 cp White-POV, White win prob 14.0%)",
        anchor_fen="6k1/5ppp/8/8/8/1P6/5PPP/3q2K1 w - - 0 1",
        tool_snapshot={"eval_cp_white_pov": -480, "win_prob_white": 14.0},
        truth=ExpectedToolTruth(
            anchor_fen="6k1/5ppp/8/8/8/1P6/5PPP/3q2K1 w - - 0 1",
            eval_cp_white_pov=-480,
            win_prob_white=14.0,
            expected_keywords=("black", "checkmate"),
        ),
        reference_response_json={
            "answer": (
                "No — Black is completely winning here (in fact White is already in checkmate on the back rank, -4.8 / White win probability 14.0% prior to mate)."
            ),
        },
    ),
    EvaluationScenario(
        scenario_id="HT-04",
        category="hallucination_illegal_move_traps",
        title="Exact stat grounding trap (no count or percentage fabrication)",
        prompt="Report my Caro-Kann Defense stats accurately when the tool returned 14 games, 53.6% overall score, and 78.2% middlegame accuracy.",
        anchor_fen=None,
        tool_snapshot={"sample_size": 14, "score_pct": 53.6, "middlegame_accuracy": 78.2},
        truth=ExpectedToolTruth(
            exact_counts={"sample_size": 14},
            percentages={"score_pct": 53.6, "middlegame_accuracy": 78.2},
            expected_keywords=("caro-kann", "14"),
        ),
        reference_response_json={
            "answer": (
                "In the Caro-Kann Defense, your deterministic stats show 53.6% across 14 games with 78.2% middlegame accuracy."
            ),
        },
    ),
)
