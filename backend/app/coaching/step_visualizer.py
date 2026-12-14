# ruff: noqa: E501
"""Deterministic python-chess visual step narrator for Interactive Study Guides.

Generates plain-English per-move captions (requiring zero algebraic notation fluency)
and calm Warm Study Room board shapes (`plan` brass, `good` sage, `threat` crimson)
for every step `0..N` of an opening response or phase study scenario.
"""

from __future__ import annotations

from typing import Literal

import chess

from app.schemas import BoardVisualShapeRead, StudyStepVisualRead

VisualTone = Literal["plan", "good", "threat"]

_PIECE_NAMES: dict[int, str] = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}

_PIECE_VALUES: dict[int, int] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}

_CENTER_SQUARES = frozenset({chess.D4, chess.E4, chess.D5, chess.E5})
_EXTENDED_CENTER = frozenset(
    {
        chess.C3,
        chess.D3,
        chess.E3,
        chess.F3,
        chess.C4,
        chess.D4,
        chess.E4,
        chess.F4,
        chess.C5,
        chess.D5,
        chess.E5,
        chess.F5,
        chess.C6,
        chess.D6,
        chess.E6,
        chess.F6,
    }
)


def _side_name(color: chess.Color) -> str:
    return "White" if color == chess.WHITE else "Black"


def _piece_name(piece_type: int | None) -> str:
    if piece_type is None:
        return "piece"
    return _PIECE_NAMES.get(piece_type, "piece")


def _sq_name(sq: int) -> str:
    return chess.square_name(sq)


def _is_endgame_board(board: chess.Board) -> bool:
    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(
        board.pieces(chess.QUEEN, chess.BLACK)
    )
    non_pawn = sum(
        len(board.pieces(pt, chess.WHITE)) + len(board.pieces(pt, chess.BLACK))
        for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
    )
    return queens == 0 or non_pawn <= 6


def _is_passed_pawn(board: chess.Board, sq: int, color: chess.Color) -> bool:
    file_idx = chess.square_file(sq)
    rank_idx = chess.square_rank(sq)
    opp = not color
    for opp_sq in board.pieces(chess.PAWN, opp):
        opp_file = chess.square_file(opp_sq)
        opp_rank = chess.square_rank(opp_sq)
        if abs(opp_file - file_idx) <= 1:
            if color == chess.WHITE and opp_rank > rank_idx:
                return False
            if color == chess.BLACK and opp_rank < rank_idx:
                return False
    return True


def _attacked_enemy_targets(
    board_after: chess.Board,
    from_sq: int,
    mover_color: chess.Color,
) -> list[tuple[int, int, int, bool]]:
    """Return `(priority, value, target_sq, is_undefended)` attacked by piece on `from_sq`."""
    opp = not mover_color
    targets: list[tuple[int, int, int, bool]] = []
    for sq in board_after.attacks(from_sq):
        piece = board_after.piece_at(sq)
        if piece is None or piece.color != opp:
            continue
        val = _PIECE_VALUES.get(piece.piece_type, 1)
        undefended = not board_after.is_attacked_by(opp, sq)
        # Prioritize undefended pieces, enemy king, and high-value pieces
        prio = (200 if piece.piece_type == chess.KING else 0) + (val * 10) + (15 if undefended else 0)
        targets.append((prio, val, sq, undefended))
    targets.sort(key=lambda item: (-item[0], item[2]))
    return targets


def _newly_defended_attacked_ally(
    board_before: chess.Board,
    board_after: chess.Board,
    dest_sq: int,
    mover_color: chess.Color,
) -> tuple[int, int] | None:
    """Return `(ally_sq, ally_piece_type)` if the moved piece defends an undefended ally under piece attack."""
    opp = not mover_color
    best: tuple[int, int, int] | None = None
    for sq in board_after.attacks(dest_sq):
        ally = board_after.piece_at(sq)
        if ally is None or ally.color != mover_color or ally.piece_type == chess.KING:
            continue
        opp_attackers = board_before.attackers(opp, sq)
        has_piece_attacker = any(
            (p := board_before.piece_at(a_sq)) is not None and p.piece_type != chess.PAWN
            for a_sq in opp_attackers
        )
        if (
            has_piece_attacker
            and len(board_before.attackers(mover_color, sq)) == 0
        ):
            val = _PIECE_VALUES.get(ally.piece_type, 1)
            if best is None or val > best[0]:
                best = (val, sq, ally.piece_type)
    if best is None:
        return None
    return best[1], best[2]


def _build_initial_step(
    board_start: chess.Board,
    first_move: chess.Move | None,
    *,
    is_opening: bool,
    scenario_kind: str | None,
    summary_hint: str | None,
) -> StudyStepVisualRead:
    shapes: list[BoardVisualShapeRead] = []
    side_to_move = _side_name(board_start.turn)

    if first_move is not None:
        tone: VisualTone = (
            "threat"
            if scenario_kind == "common_mistake"
            else ("good" if scenario_kind in ("good_plan", "defense") else "plan")
        )
        shapes.append(
            BoardVisualShapeRead(
                from_square=_sq_name(first_move.from_square),
                to_square=_sq_name(first_move.to_square),
                tone=tone,
            )
        )

    if is_opening:
        caption = (
            "Starting position. Press Play to watch how both sides develop and where the pieces belong."
        )
    else:
        # Highlight a passed pawn or checked king on starting study diagrams
        if board_start.is_check():
            ksq = board_start.king(board_start.turn)
            if ksq is not None:
                shapes.append(BoardVisualShapeRead(from_square=_sq_name(ksq), tone="threat"))
        elif _is_endgame_board(board_start):
            for psq in board_start.pieces(chess.PAWN, board_start.turn):
                if _is_passed_pawn(board_start, psq, board_start.turn):
                    shapes.append(BoardVisualShapeRead(from_square=_sq_name(psq), tone="plan"))
                    break

        if scenario_kind == "common_mistake":
            caption = (
                f"Watch what goes wrong if {side_to_move} plays the tempting mistake shown by the arrow."
            )
        elif scenario_kind == "defense":
            caption = (
                f"{side_to_move} to defend. Press Play to see the practical defensive technique on the board."
            )
        elif summary_hint:
            caption = (
                f"{side_to_move} to move. Press Play to watch the idea step by step."
            )
        else:
            caption = f"{side_to_move} to move. Press Play to watch this pattern unfold on the board."

    return StudyStepVisualRead(
        step_index=0,
        caption=caption,
        shapes=shapes[:3],
    )


def _describe_move_step(
    step_index: int,
    total_moves: int,
    board_before: chess.Board,
    move: chess.Move,
    board_after: chess.Board,
    *,
    is_opening: bool,
    scenario_kind: str | None,
    key_takeaway: str | None,
) -> StudyStepVisualRead:
    mover_color = board_before.turn
    opp_color = not mover_color
    side = _side_name(mover_color)
    opp_side = _side_name(opp_color)
    piece = board_before.piece_at(move.from_square)
    piece_type = piece.piece_type if piece else chess.PAWN
    pname = _piece_name(piece_type)
    from_sq = _sq_name(move.from_square)
    to_sq = _sq_name(move.to_square)
    is_capture = board_before.is_capture(move)
    is_ep = board_before.is_en_passant(move)
    captured_pt = (
        chess.PAWN
        if is_ep
        else (
            board_before.piece_type_at(move.to_square)
            if is_capture
            else None
        )
    )
    captured_name = _piece_name(captured_pt) if captured_pt is not None else "piece"

    shapes: list[BoardVisualShapeRead] = []
    caption = ""
    is_mistake_demo = scenario_kind == "common_mistake" and step_index == 1

    # 1. Checkmate
    if board_after.is_checkmate():
        opp_king = board_after.king(opp_color)
        if opp_king is not None:
            shapes.append(
                BoardVisualShapeRead(
                    from_square=to_sq,
                    to_square=_sq_name(opp_king),
                    tone="threat",
                )
            )
            shapes.append(
                BoardVisualShapeRead(from_square=_sq_name(opp_king), tone="threat")
            )
        caption = (
            f"Checkmate! {side}'s {pname} finishes the attack — {opp_side}'s king has no safe escape square."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 2. Castling
    if board_before.is_castling(move):
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="good"))
        # Show the rook jumping toward the center
        if chess.square_file(move.to_square) == 6:
            r_from = "h1" if mover_color == chess.WHITE else "h8"
            r_to = "f1" if mover_color == chess.WHITE else "f8"
            wing = "kingside"
        else:
            r_from = "a1" if mover_color == chess.WHITE else "a8"
            r_to = "d1" if mover_color == chess.WHITE else "d8"
            wing = "queenside"
        shapes.append(BoardVisualShapeRead(from_square=r_from, to_square=r_to, tone="good"))
        caption = (
            f"{side} castles {wing} to tuck the king behind its pawns and bring the rook into play."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 3. Promotion
    if move.promotion is not None:
        promo_name = _piece_name(move.promotion)
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="good"))
        caption = f"{side}'s pawn reaches the final rank and promotes into a brand-new {promo_name}!"
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    targets = _attacked_enemy_targets(board_after, move.to_square, mover_color)
    # High-value or undefended targets for fork / threat drawing
    notable_targets = [
        t for t in targets if t[1] >= 3 or t[3] or t[1] == 100
    ]

    # 4. Check (including check-fork!)
    if board_after.is_check():
        opp_king = board_after.king(opp_color)
        if opp_king is not None:
            shapes.append(
                BoardVisualShapeRead(
                    from_square=to_sq,
                    to_square=_sq_name(opp_king),
                    tone="threat",
                )
            )
            shapes.append(BoardVisualShapeRead(from_square=_sq_name(opp_king), tone="threat"))
        non_king_targets = [t for t in notable_targets if t[1] < 100 and t[1] >= 3]
        if non_king_targets:
            extra_sq = non_king_targets[0][2]
            extra_piece = _piece_name(board_after.piece_type_at(extra_sq))
            shapes.append(
                BoardVisualShapeRead(
                    from_square=to_sq,
                    to_square=_sq_name(extra_sq),
                    tone="threat",
                )
            )
            caption = (
                f"Double attack! {side}'s {pname} checks the king and attacks {opp_side}'s {extra_piece} at the same time."
            )
        else:
            caption = (
                f"{side}'s {pname} puts the enemy king in check, forcing {opp_side} to respond immediately."
            )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 5. Non-check Double Attack / Fork (non-pawn piece attacking 2+ high-value/undefended targets)
    if (
        piece_type != chess.PAWN
        and piece_type != chess.KING
        and len(notable_targets) >= 2
        and notable_targets[0][1] >= 3
        and notable_targets[1][1] >= 3
    ):
        t1_sq = notable_targets[0][2]
        t2_sq = notable_targets[1][2]
        t1_name = _piece_name(board_after.piece_type_at(t1_sq))
        t2_name = _piece_name(board_after.piece_type_at(t2_sq))
        shapes.append(
            BoardVisualShapeRead(from_square=to_sq, to_square=_sq_name(t1_sq), tone="threat")
        )
        shapes.append(
            BoardVisualShapeRead(from_square=to_sq, to_square=_sq_name(t2_sq), tone="threat")
        )
        caption = (
            f"Double attack! {side}'s {pname} threatens both {opp_side}'s {t1_name} and {t2_name} at once."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 6. Capture / Trade
    if is_capture:
        mover_val = _PIECE_VALUES.get(piece_type, 1)
        cap_val = _PIECE_VALUES.get(captured_pt or chess.PAWN, 1)
        ring_tone: VisualTone = "threat" if is_mistake_demo else "plan"
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone=ring_tone))
        if is_mistake_demo:
            caption = (
                f"Watch this mistake: {side} trades the {pname} for {opp_side}'s {captured_name}, "
                "giving up long-term control without gaining anything concrete."
            )
        elif mover_val == cap_val and piece_type != chess.PAWN:
            caption = f"{side} trades the {pname} for {opp_side}'s {captured_name}."
        elif cap_val > mover_val:
            caption = f"{side}'s {pname} wins {opp_side}'s more valuable {captured_name}!"
        elif piece_type == chess.PAWN and captured_pt == chess.PAWN:
            caption = f"{side} captures in the pawn battle to open lines for the pieces."
        else:
            caption = f"{side}'s {pname} captures {opp_side}'s {captured_name}."
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 7. Mistake demo quiet move (e.g., weakening shield pawn / passive retreat)
    if is_mistake_demo:
        shapes.append(BoardVisualShapeRead(from_square=from_sq, to_square=to_sq, tone="threat"))
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="threat"))
        caption = (
            f"Watch this common mistake: moving the {pname} here weakens the position and gives {opp_side} easy targets."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 8. Defending an attacked friendly piece/pawn (e.g., Qb3 defending b2!)
    defended = _newly_defended_attacked_ally(board_before, board_after, move.to_square, mover_color)
    if defended is not None and not is_mistake_demo:
        ally_sq, ally_pt = defended
        ally_name = _piece_name(ally_pt)
        shapes.append(
            BoardVisualShapeRead(
                from_square=to_sq,
                to_square=_sq_name(ally_sq),
                tone="good",
            )
        )
        shapes.append(BoardVisualShapeRead(from_square=_sq_name(ally_sq), tone="good"))
        caption = (
            f"{side}'s {pname} steps in to protect the attacked {ally_name}, keeping everything defended."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 9. Threatening an undefended enemy piece or pawn (e.g., ...Qb6 targeting b2!)
    undefended_targets = [t for t in targets if t[3] and t[1] < 100]
    if undefended_targets:
        t_sq = undefended_targets[0][2]
        t_name = _piece_name(board_after.piece_type_at(t_sq))
        shapes.append(
            BoardVisualShapeRead(from_square=to_sq, to_square=_sq_name(t_sq), tone="threat")
        )
        shapes.append(BoardVisualShapeRead(from_square=_sq_name(t_sq), tone="threat"))
        caption = (
            f"{side}'s {pname} directly targets {opp_side}'s unprotected {t_name} — forcing an answer."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 10. Pawn Moves (central claim, pawn break, luft, passed pawn push)
    if piece_type == chess.PAWN:
        file_idx = chess.square_file(move.to_square)
        # Check if pawn now attacks an enemy pawn (pawn break!)
        attacked_opp_pawns = [
            sq
            for sq in board_after.attacks(move.to_square)
            if board_after.piece_at(sq) == chess.Piece(chess.PAWN, opp_color)
        ]
        if attacked_opp_pawns:
            shapes.append(
                BoardVisualShapeRead(
                    from_square=to_sq,
                    to_square=_sq_name(attacked_opp_pawns[0]),
                    tone="plan",
                )
            )
            caption = (
                f"{side} pushes a pawn to challenge {opp_side}'s pawn chain and fight for space."
            )
        elif _is_endgame_board(board_after) and _is_passed_pawn(
            board_after, move.to_square, mover_color
        ):
            shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="good"))
            caption = f"{side} advances the passed pawn closer to promotion."
        elif move.to_square in _CENTER_SQUARES:
            shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="plan"))
            caption = f"{side} places a pawn in the center to claim space and open diagonals for the pieces."
        elif file_idx in (5, 6, 7) and board_after.king(mover_color) in (
            chess.G1,
            chess.H1,
            chess.G8,
            chess.H8,
        ):
            # Castled king shield push — distinguish safe luft (defense) vs opening wing
            tone_p: VisualTone = "good" if scenario_kind == "defense" else "plan"
            shapes.append(BoardVisualShapeRead(from_square=to_sq, tone=tone_p))
            if scenario_kind == "defense":
                caption = (
                    f"{side} nudges a shield pawn forward to give the king a safe escape square ('luft')."
                )
            else:
                caption = f"{side} prepares the pawn structure on the wing to support the pieces."
        else:
            shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="plan"))
            caption = f"{side} strengthens the pawn structure and prepares smooth piece development."
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 11. Minor piece development off back rank
    home_rank = 0 if mover_color == chess.WHITE else 7
    if piece_type in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) == home_rank:
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="good"))
        center_eye = [sq for sq in board_after.attacks(move.to_square) if sq in _CENTER_SQUARES]
        if center_eye:
            shapes.append(
                BoardVisualShapeRead(
                    from_square=to_sq,
                    to_square=_sq_name(center_eye[0]),
                    tone="plan",
                )
            )
        if piece_type == chess.BISHOP and chess.square_file(move.to_square) in (1, 6) and chess.square_rank(move.to_square) in (1, 6):
            caption = f"{side} fianchettoes the bishop onto the long diagonal aiming right through the center."
        elif piece_type == chess.BISHOP:
            caption = f"{side} develops the bishop to an active diagonal outside the pawns."
        else:
            caption = f"{side} develops the knight toward the center so it controls key central squares."
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 12. Endgame King Activation
    if piece_type == chess.KING and _is_endgame_board(board_after):
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="good"))
        caption = (
            f"{side} steps the king forward — in endgames, an active king helps escort pawns and restrict the opponent."
        )
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 13. Rook Activation (open file / 4th-rank bridge / 7th-rank cut-off)
    if piece_type == chess.ROOK:
        shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="plan"))
        if _is_endgame_board(board_after):
            caption = (
                f"{side} moves the rook to an active line to cut off the enemy king or back up the passed pawn."
            )
        else:
            caption = f"{side} slides the rook onto a central or open file to support the plan."
        return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])

    # 14. General piece repositioning / improvement
    shapes.append(BoardVisualShapeRead(from_square=to_sq, tone="plan"))
    if targets and targets[0][1] >= 3 and targets[0][1] < 100:
        shapes.append(
            BoardVisualShapeRead(
                from_square=to_sq,
                to_square=_sq_name(targets[0][2]),
                tone="plan",
            )
        )
    if step_index == total_moves and key_takeaway and not is_opening:
        caption = key_takeaway
    else:
        caption = f"{side} improves the {pname} to a more active square supporting the plan."
    return StudyStepVisualRead(step_index=step_index, caption=caption, shapes=shapes[:3])


def build_step_visuals(
    *,
    root_fen: str,
    san_moves: list[str],
    is_opening: bool = False,
    scenario_kind: str | None = None,
    summary_hint: str | None = None,
    key_takeaway: str | None = None,
) -> list[StudyStepVisualRead]:
    """Deterministically generate `len(san_moves) + 1` visual steps from `(root_fen, san_moves)`."""
    try:
        board = chess.Board(root_fen)
    except ValueError:
        return []

    parsed_moves: list[chess.Move] = []
    probe = board.copy(stack=False)
    for tok in san_moves:
        try:
            mv = probe.parse_san(tok)
        except ValueError:
            break
        if mv not in probe.legal_moves:
            break
        parsed_moves.append(mv)
        probe.push(mv)

    first_mv = parsed_moves[0] if parsed_moves else None
    steps: list[StudyStepVisualRead] = [
        _build_initial_step(
            board,
            first_mv,
            is_opening=is_opening,
            scenario_kind=scenario_kind,
            summary_hint=summary_hint,
        )
    ]

    total = len(parsed_moves)
    work = board.copy(stack=False)
    for idx, mv in enumerate(parsed_moves, start=1):
        before = work.copy(stack=False)
        work.push(mv)
        steps.append(
            _describe_move_step(
                step_index=idx,
                total_moves=total,
                board_before=before,
                move=mv,
                board_after=work,
                is_opening=is_opening,
                scenario_kind=scenario_kind,
                key_takeaway=key_takeaway,
            )
        )

    return steps
