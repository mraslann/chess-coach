# ruff: noqa: E501
"""Bundled offline ~1500 Endgame Playbook & plain-language Habits metadata catalog (Spec 006).

Zero external APIs or LLM keys required. Strictly honors Warm Study Room plain-language rules
(zero 'cp', 'pp', or 'plies' jargon; zero Chess.com trademarks).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ReachableEndgameType = Literal["Rook", "Pawn", "Minor-piece", "Rook+Minor", "Queen"]

REACHABLE_ENDGAME_ORDER: tuple[ReachableEndgameType, ...] = (
    "Rook",
    "Pawn",
    "Minor-piece",
    "Rook+Minor",
    "Queen",
)


@dataclass(frozen=True)
class EndgamePlaybookReference:
    """Offline golden practical rules, pitfalls & interactive study slug for an endgame type."""

    endgame_type: ReachableEndgameType
    label: str
    golden_rules: tuple[str, ...]
    typical_pitfalls: tuple[str, ...]
    study_guide_slug: str


@dataclass(frozen=True)
class ErrorNatureMetadata:
    key: str
    label: str
    description: str


@dataclass(frozen=True)
class StrategicMotifMetadata:
    key: str
    title: str
    short_hint: str
    description: str
    coaching_cue: str
    study_guide_slug: str


@dataclass(frozen=True)
class TacticalMotifMetadata:
    key: str
    title: str
    short_hint: str
    description: str
    coaching_cue: str
    study_guide_slug: str


ENDGAME_PLAYBOOK: dict[ReachableEndgameType, EndgamePlaybookReference] = {
    "Rook": EndgamePlaybookReference(
        endgame_type="Rook",
        label="Rook endgames",
        golden_rules=(
            "Keep your rook active — a passive rook tied to defending pawns almost always loses to an active enemy rook.",
            "Place rooks behind passed pawns, both your own and your opponent's.",
            "Cut off the enemy king along a file or rank before pushing your passed pawn.",
            "Activate your king immediately once queens leave the board.",
        ),
        typical_pitfalls=(
            "Defending a weak pawn passively from in front instead of counter-attacking from behind.",
            "Trading rooks into a losing king-and-pawn race without calculating the square of the pawn.",
        ),
        study_guide_slug="endgame-rook",
    ),
    "Pawn": EndgamePlaybookReference(
        endgame_type="Pawn",
        label="Pawn endgames",
        golden_rules=(
            "King activity and opposition decide almost every pawn endgame — march your king toward the center first.",
            "Create an outside passed pawn to deflect the enemy king away from the main pawn cluster.",
            "Count pawn races and the rule of the square before committing to a break or king excursion.",
            "Keep spare pawn moves on the wing in reserve so you win key triangulation battles.",
        ),
        typical_pitfalls=(
            "Pushing pawns before bringing the king in front of them, allowing the defender to blockade.",
            "Spending wing pawn moves early and running out of waiting tempi in opposition.",
        ),
        study_guide_slug="endgame-pawn",
    ),
    "Minor-piece": EndgamePlaybookReference(
        endgame_type="Minor-piece",
        label="Minor-piece endgames",
        golden_rules=(
            "With a bishop, place your pawns on the opposite color squares from your bishop so it stays unrestricted.",
            "With a knight, steer toward pawns on one side of the board and anchor outposts your opponent cannot kick.",
            "Bishops outshine knights when play spans both wings; knights thrive in closed or single-wing structures.",
            "In opposite-colored bishop endings, blockade on the color your bishop controls to hold even down pawns.",
        ),
        typical_pitfalls=(
            "Locking your own pawns onto your bishop's color, turning it into a tall pawn.",
            "Allowing your knight to get stranded on the rim while pawns race on the opposite flank.",
        ),
        study_guide_slug="endgame-minor-piece",
    ),
    "Rook+Minor": EndgamePlaybookReference(
        endgame_type="Rook+Minor",
        label="Rook + Minor endgames",
        golden_rules=(
            "Coordinate your rook and minor piece on the same weakness rather than letting them drift apart.",
            "Before trading the minor pieces, verify whether the resulting pure rook endgame actually favors you.",
            "Use the rook to seize open files and the 7th rank while the minor piece controls key entry squares.",
            "When defending down an exchange, build a fortress with a protected outpost and pawns on the right color.",
        ),
        typical_pitfalls=(
            "Automatically trading off a strong minor piece into a drawn or worse pure rook endgame.",
            "Leaving the minor piece undefended while the rook goes pawn-hunting, inviting forks or skewers.",
        ),
        study_guide_slug="endgame-rook-minor",
    ),
    "Queen": EndgamePlaybookReference(
        endgame_type="Queen",
        label="Queen endgames",
        golden_rules=(
            "Centralize your queen so it supports your passed pawn and shields your king from perpetual checks.",
            "Passed pawns are decisive in queen endings — push yours forward with checks rather than grabbing side pawns.",
            "Create a safe shelter for your king before launching your pawn race so the defender cannot force a perpetual.",
            "When ahead, look for a clean queen trade into a winning pawn endgame once the calculation is forced.",
        ),
        typical_pitfalls=(
            "Leaving your king exposed on open diagonals and letting a lost opponent escape with perpetual check.",
            "Chasing a harmless wing pawn while the opponent promotes with check.",
        ),
        study_guide_slug="endgame-queen",
    ),
}

ERROR_NATURE_ORDER: tuple[str, ...] = (
    "one_move_tactical_oversight",
    "quiet_positional_leak",
    "deeper_calculation_error",
)

ERROR_NATURE_CATALOG: dict[str, ErrorNatureMetadata] = {
    "one_move_tactical_oversight": ErrorNatureMetadata(
        key="one_move_tactical_oversight",
        label="One-move tactical oversights",
        description="Missed immediate opponent checks, captures, or winning threats.",
    ),
    "quiet_positional_leak": ErrorNatureMetadata(
        key="quiet_positional_leak",
        label="Quiet positional leaks",
        description=(
            "Moves that looked equal at a glance but conceded structure, trades, or king safety."
        ),
    ),
    "deeper_calculation_error": ErrorNatureMetadata(
        key="deeper_calculation_error",
        label="Deeper calculation errors",
        description="Multi-move tactical sequences, missed combinations, or traps beyond one move.",
    ),
}

STRATEGIC_MOTIF_CATALOG: dict[str, StrategicMotifMetadata] = {
    "gave_up_bishop_pair_open": StrategicMotifMetadata(
        key="gave_up_bishop_pair_open",
        title="Gave up bishop pair in open positions",
        short_hint="Gave up bishop pair in open position",
        description=(
            "Traded a bishop for a knight on an open or semi-open board while the opponent kept a bishop."
        ),
        coaching_cue=(
            "Keep both bishops in open structures unless the trade wins concrete material "
            "or permanently damages the opponent's pawns."
        ),
        study_guide_slug="bishop-pair-open-positions",
    ),
    "weakened_castled_king": StrategicMotifMetadata(
        key="weakened_castled_king",
        title="Weakened castled king with shield pawn push",
        short_hint="Weakened castled king shield",
        description=(
            "Pushed a pawn in front of your castled king while the opponent still had attacking pieces."
        ),
        coaching_cue=(
            "Leave your castled king's three shield pawns untouched unless you are answering "
            "a concrete back-rank threat or direct attack."
        ),
        study_guide_slug="castled-king-shield-flank-attacks",
    ),
    "traded_down_when_behind": StrategicMotifMetadata(
        key="traded_down_when_behind",
        title="Traded pieces down while behind",
        short_hint="Traded down while behind",
        description=(
            "Initiated an equal piece trade while already at a clear disadvantage, simplifying for your opponent."
        ),
        coaching_cue=(
            "When behind, keep pieces on the board to create counterplay and practical problems "
            "rather than helping your opponent liquidate."
        ),
        study_guide_slug="trade-discipline",
    ),
    "avoided_simplification_when_ahead": StrategicMotifMetadata(
        key="avoided_simplification_when_ahead",
        title="Avoided clean simplification when ahead",
        short_hint="Missed winning simplification",
        description=(
            "Passed up a straightforward equal piece trade when clearly ahead, leaving unnecessary counterplay."
        ),
        coaching_cue=(
            "Once clearly ahead, trade off your opponent's active attackers and steer toward "
            "a low-risk technical conversion."
        ),
        study_guide_slug="trade-discipline",
    ),
    "bad_endgame_transition": StrategicMotifMetadata(
        key="bad_endgame_transition",
        title="Traded into a worse endgame",
        short_hint="Bad endgame transition",
        description=(
            "Entered an equal piece exchange that crossed directly from the middlegame into an unfavorable endgame."
        ),
        coaching_cue=(
            "Pause before trading the last heavy or minor pieces — check pawn structure, king distance, "
            "and piece activity in the resulting endgame first."
        ),
        study_guide_slug="trade-discipline",
    ),
    "delayed_development_or_castling": StrategicMotifMetadata(
        key="delayed_development_or_castling",
        title="Delayed development or castling",
        short_hint="Delayed development or castling",
        description=(
            "Moved the queen, a flank pawn, or an already-developed piece in the opening while still uncastled or undeveloped."
        ),
        coaching_cue=(
            "Finish developing your minor pieces and tuck your king safely away before launching "
            "early queen or flank-pawn sorties."
        ),
        study_guide_slug="weak-squares-outposts",
    ),
}

TACTICAL_MOTIF_ORDER: tuple[str, ...] = (
    "missed_or_allowed_mate",
    "back_rank_weakness",
    "hung_piece",
    "fork_or_double_attack",
)

TACTICAL_MOTIF_CATALOG: dict[str, TacticalMotifMetadata] = {
    "missed_or_allowed_mate": TacticalMotifMetadata(
        key="missed_or_allowed_mate",
        title="Missed or allowed checkmate in 1–2",
        short_hint="Checkmate in 1–2 oversight",
        description=(
            "Allowed an immediate forced checkmate in 1–2 moves or missed a forced mate in 1–2."
        ),
        coaching_cue=(
            "Before playing your move, scan every forcing check your opponent has next — and check "
            "whether your own checks force checkmate."
        ),
        study_guide_slug="queen-helper-ladder-mates",
    ),
    "back_rank_weakness": TacticalMotifMetadata(
        key="back_rank_weakness",
        title="Back-rank mate or strike weakness",
        short_hint="Back-rank weakness",
        description=(
            "Left your king boxed in on its home rank without luft, allowing a rook or queen check."
        ),
        coaching_cue=(
            "Create safe luft (h3/g3 or h6/g6) once heavy pieces eye open files before leaving "
            "your back rank undefended."
        ),
        study_guide_slug="back-rank-mate",
    ),
    "hung_piece": TacticalMotifMetadata(
        key="hung_piece",
        title="Left a piece undefended or missed a free piece",
        short_hint="Undefended piece",
        description=(
            "Placed or left a piece en prise for free, or missed capturing an opponent's hanging piece."
        ),
        coaching_cue=(
            "Run a quick Checks-Captures-Threats scan on your destination square and any piece "
            "your move stops defending."
        ),
        study_guide_slug="checks-captures-threats",
    ),
    "fork_or_double_attack": TacticalMotifMetadata(
        key="fork_or_double_attack",
        title="Forks & double attacks",
        short_hint="Fork or double attack",
        description=(
            "Allowed or missed an immediate 1-move fork or double attack winning material."
        ),
        coaching_cue=(
            "Watch for undefended pieces aligned with your king or another valuable piece on "
            "knight jumps, diagonals, or open lines."
        ),
        study_guide_slug="forks-double-attacks",
    ),
}


def get_endgame_playbook(endgame_type: str | None) -> EndgamePlaybookReference | None:
    if not endgame_type:
        return None
    return ENDGAME_PLAYBOOK.get(endgame_type)  # type: ignore[arg-type]
