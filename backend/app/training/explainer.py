"""Deterministic python-chess move explainers for drill and Quiz Me feedback.

Explains in plain English:
1. WHY an incorrect candidate move fails (using the opponent's Stockfish refutation).
2. WHY the winning/best move works (mate, material gain, fork, escape, defense, castling).

Zero LLM calls, zero extra Stockfish calls, 100% verified against legal board states.
"""

from __future__ import annotations

import chess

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

_CORE_CENTER_SQUARES: tuple[chess.Square, ...] = (
    chess.D4,
    chess.E4,
    chess.D5,
    chess.E5,
)

_EXTENDED_CENTER_SQUARES: tuple[chess.Square, ...] = (
    chess.C4,
    chess.D4,
    chess.E4,
    chess.F4,
    chess.C5,
    chess.D5,
    chess.E5,
    chess.F5,
)


def _piece_name(piece_type: int | None) -> str:
    return _PIECE_NAMES.get(piece_type or 0, "piece")


def _piece_value(piece_type: int | None) -> int:
    return _PIECE_VALUES.get(piece_type or 0, 0)


def _format_square_list(squares: list[chess.Square], limit: int = 2) -> str:
    names = [chess.square_name(sq) for sq in squares[:limit]]
    if len(names) == 1:
        return names[0]
    return f"{names[0]} and {names[1]}"


def _find_newly_pinned_enemy(
    board_before: chess.Board,
    board_after: chess.Board,
    enemy_color: chess.Color,
) -> tuple[str, str] | None:
    """Return `(piece_name, sq_name)` if the move newly pinned an enemy piece to their king."""
    best: tuple[int, str, str] | None = None
    for sq in chess.SQUARES:
        piece = board_after.piece_at(sq)
        if piece is None or piece.color != enemy_color or piece.piece_type == chess.KING:
            continue
        if board_after.is_pinned(enemy_color, sq) and not board_before.is_pinned(enemy_color, sq):
            val = _piece_value(piece.piece_type)
            if best is None or val > best[0]:
                best = (val, _piece_name(piece.piece_type), chess.square_name(sq))
    return (best[1], best[2]) if best is not None else None


def _find_tempo_attack_target(
    board_before: chess.Board,
    board_after: chess.Board,
    moved_to: chess.Square,
    mover_color: chess.Color,
) -> tuple[str, str] | None:
    """Return `(target_name, sq_name)` if the moved piece safely attacks a key enemy piece."""
    enemy_color = not mover_color
    if board_after.is_attacked_by(enemy_color, moved_to) and not board_after.is_attacked_by(
        mover_color, moved_to
    ):
        return None
    moved_piece = board_after.piece_at(moved_to)
    moved_val = _piece_value(moved_piece.piece_type if moved_piece else None)
    best: tuple[int, str, str] | None = None
    for sq in board_after.attacks(moved_to):
        target = board_after.piece_at(sq)
        if target is None or target.color != enemy_color or target.piece_type == chess.KING:
            continue
        t_val = _piece_value(target.piece_type)
        is_undefended = not board_after.is_attacked_by(enemy_color, sq)
        if ((t_val >= 3 and (t_val > moved_val or is_undefended)) or t_val >= 5) and (
            best is None or t_val > best[0]
        ):
            best = (t_val, _piece_name(target.piece_type), chess.square_name(sq))
    return (best[1], best[2]) if best is not None else None


def _rook_file_status(
    board_after: chess.Board,
    sq: chess.Square,
    mover_color: chess.Color,
) -> str | None:
    """Return `'open'` or `'half-open'` for the rook's file, or None if closed by own pawn."""
    file_idx = chess.square_file(sq)
    has_own_pawn = False
    has_enemy_pawn = False
    for rank_idx in range(8):
        p = board_after.piece_at(chess.square(file_idx, rank_idx))
        if p is not None and p.piece_type == chess.PAWN:
            if p.color == mover_color:
                has_own_pawn = True
            else:
                has_enemy_pawn = True
    if not has_own_pawn and not has_enemy_pawn:
        return "open"
    if not has_own_pawn and has_enemy_pawn:
        return "half-open"
    return None


def _newly_controlled_squares(
    board_before: chess.Board,
    board_after: chess.Board,
    moved_to: chess.Square,
    mover_color: chess.Color,
    candidates: tuple[chess.Square, ...],
) -> list[chess.Square]:
    """Return candidate squares the moved piece now attacks (prioritizing contested ones)."""
    attacks_now = board_after.attacks(moved_to)
    enemy_color = not mover_color
    contested: list[chess.Square] = []
    other: list[chess.Square] = []
    for sq in candidates:
        if sq not in attacks_now:
            continue
        if board_before.is_attacked_by(enemy_color, sq) or board_after.piece_at(sq) is not None:
            contested.append(sq)
        else:
            other.append(sq)
    return contested + other


def _weakened_castled_king_shelter(
    board_before: chess.Board,
    move: chess.Move,
    mover_color: chess.Color,
) -> bool:
    """Return True if the move pushed a pawn right in front of the mover's castled king."""
    piece = board_before.piece_at(move.from_square)
    if piece is None or piece.piece_type != chess.PAWN:
        return False
    king_sq = board_before.king(mover_color)
    if king_sq is None:
        return False
    king_file = chess.square_file(king_sq)
    king_rank = chess.square_rank(king_sq)
    pawn_file = chess.square_file(move.from_square)
    pawn_rank = chess.square_rank(move.from_square)
    home_king_rank = 0 if mover_color == chess.WHITE else 7
    home_pawn_rank = 1 if mover_color == chess.WHITE else 6
    return (
        king_rank == home_king_rank
        and pawn_rank == home_pawn_rank
        and king_file in (5, 6, 7, 0, 1, 2)
        and abs(pawn_file - king_file) <= 1
    )


def _find_fork_targets(
    board_after_move: chess.Board,
    moved_to: chess.Square,
    attacker_color: chess.Color,
) -> list[tuple[int, str]]:
    """Return high-value or undefended enemy pieces attacked by the piece on `moved_to`."""
    enemy_color = not attacker_color
    attacker_piece = board_after_move.piece_at(moved_to)
    if attacker_piece is None:
        return []
    attacker_val = _piece_value(attacker_piece.piece_type)

    targets: list[tuple[int, str]] = []
    for sq in board_after_move.attacks(moved_to):
        target = board_after_move.piece_at(sq)
        if target is None or target.color != enemy_color:
            continue
        t_val = _piece_value(target.piece_type)
        is_king = target.piece_type == chess.KING
        is_undefended = not board_after_move.is_attacked_by(enemy_color, sq)
        is_higher = t_val > attacker_val
        if is_king or is_higher or (t_val >= 3 and is_undefended):
            sq_name = chess.square_name(sq)
            label = "king" if is_king else f"{_piece_name(target.piece_type)} on {sq_name}"
            targets.append((t_val, label))

    targets.sort(key=lambda item: -item[0])
    return targets


def _parse_legal_move(board: chess.Board, raw_uci: str | None) -> tuple[chess.Move, str] | None:
    if not raw_uci:
        return None
    cleaned = raw_uci.strip().lower()
    if len(cleaned) < 4:
        return None
    try:
        mv = chess.Move.from_uci(cleaned)
    except ValueError:
        return None
    if mv not in board.legal_moves:
        return None
    return mv, board.san(mv)


def explain_incorrect_move(
    *,
    board_before: chess.Board,
    cand_move: chess.Move,
    refutation_uci: str | None,
    opp_eval_mate: int | None,
    loss_vs_best_wp: float,
    repeated_blunder: bool,
    had_mate_in_1: bool,
    had_mate_in_2: bool,
    theme_cue: str,
) -> tuple[str, str | None, str | None]:
    """Explain why `cand_move` fails and return `(explanation, ref_uci, ref_san)`.

    Strictly zero-spoiler: never references the correct solution move.
    """
    cand_san = board_before.san(cand_move)
    mover_color = board_before.turn
    board_after = board_before.copy(stack=False)
    board_after.push(cand_move)

    parsed_ref = _parse_legal_move(board_after, refutation_uci)
    ref_move = parsed_ref[0] if parsed_ref else None
    ref_uci = ref_move.uci() if ref_move else None
    ref_san = parsed_ref[1] if parsed_ref else None

    prefix = f"Same move as in the game ({cand_san}). " if repeated_blunder else ""

    # 1. User missed an immediate mate-in-1 / mate-in-2
    if had_mate_in_1:
        return (
            f"{prefix}{cand_san} misses a checkmate in 1. Scan your checks.",
            ref_uci,
            ref_san,
        )
    if had_mate_in_2 and ref_move is None:
        return (
            f"{prefix}{cand_san} misses a forced checkmate sequence. Look at your checks first.",
            None,
            None,
        )

    # 2. Analyze the opponent's concrete refutation move
    if ref_move is not None and ref_san is not None:
        opp_color = board_after.turn
        captured = board_after.piece_at(ref_move.to_square)
        is_en_passant = board_after.is_en_passant(ref_move)
        if is_en_passant:
            captured_type = chess.PAWN
        elif captured is not None:
            captured_type = captured.piece_type
        else:
            captured_type = None

        board_after_ref = board_after.copy(stack=False)
        board_after_ref.push(ref_move)

        # 2a. Opponent delivers immediate checkmate or forced mate in N
        if board_after_ref.is_checkmate():
            return (
                f"{prefix}{cand_san} walks into checkmate with {ref_san}.",
                ref_uci,
                ref_san,
            )
        opp_has_mate = opp_eval_mate is not None and (
            (opp_color == chess.WHITE and opp_eval_mate > 0)
            or (opp_color == chess.BLACK and opp_eval_mate < 0)
        )
        if opp_has_mate and opp_eval_mate is not None:
            mate_n = abs(opp_eval_mate)
            return (
                f"{prefix}{cand_san} allows forced checkmate in {mate_n} "
                f"starting with {ref_san}.",
                ref_uci,
                ref_san,
            )

        # 2b. Opponent captures a piece (especially undefended or higher-value)
        if captured_type is not None:
            sq_name = chess.square_name(ref_move.to_square)
            cap_name = _piece_name(captured_type)
            is_defended = board_after.is_attacked_by(mover_color, ref_move.to_square)
            attacker_piece = board_after.piece_at(ref_move.from_square)
            attacker_val = _piece_value(attacker_piece.piece_type if attacker_piece else None)
            cap_val = _piece_value(captured_type)
            if not is_defended or cap_val > attacker_val:
                return (
                    f"{prefix}{cand_san} leaves your {cap_name} on {sq_name} open to {ref_san}.",
                    ref_uci,
                    ref_san,
                )
            if board_after_ref.is_check():
                return (
                    f"{prefix}{cand_san} allows {ref_san}, taking on {sq_name} with check.",
                    ref_uci,
                    ref_san,
                )
            return (
                f"{prefix}{cand_san} runs into {ref_san}, capturing your {cap_name} on {sq_name}.",
                ref_uci,
                ref_san,
            )

        # 2c. Opponent creates a fork / double attack
        fork_targets = _find_fork_targets(board_after_ref, ref_move.to_square, opp_color)
        if len(fork_targets) >= 2:
            t1, t2 = fork_targets[0][1], fork_targets[1][1]
            return (
                f"{prefix}{cand_san} allows {ref_san}, forking your {t1} and {t2}.",
                ref_uci,
                ref_san,
            )

        # 2d. Opponent gives check
        if board_after_ref.is_check():
            return (
                f"{prefix}{cand_san} hands your opponent a strong check with {ref_san}.",
                ref_uci,
                ref_san,
            )

        # 2e. Opponent promotes
        if ref_move.promotion is not None:
            promo_name = _piece_name(ref_move.promotion)
            return (
                f"{prefix}{cand_san} lets your opponent promote to a {promo_name} with {ref_san}.",
                ref_uci,
                ref_san,
            )

        # 2f. Positional refutation specifics (pin, tempo, center, file, king shelter)
        pinned_mine = _find_newly_pinned_enemy(board_after, board_after_ref, mover_color)
        if pinned_mine is not None:
            return (
                f"{prefix}{cand_san} allows {ref_san}, pinning your "
                f"{pinned_mine[0]} on {pinned_mine[1]} to your king.",
                ref_uci,
                ref_san,
            )

        opp_tempo = _find_tempo_attack_target(
            board_after, board_after_ref, ref_move.to_square, opp_color
        )
        if opp_tempo is not None:
            return (
                f"{prefix}{cand_san} allows {ref_san}, attacking your "
                f"{opp_tempo[0]} on {opp_tempo[1]} with tempo.",
                ref_uci,
                ref_san,
            )

        ref_piece = board_after_ref.piece_at(ref_move.to_square)
        if ref_move.to_square in _CORE_CENTER_SQUARES and ref_piece is not None:
            center_sq = chess.square_name(ref_move.to_square)
            return (
                f"{prefix}{cand_san} lets your opponent seize control of the center "
                f"with {ref_san} on {center_sq}.",
                ref_uci,
                ref_san,
            )

        if ref_piece is not None and ref_piece.piece_type == chess.ROOK:
            f_status = _rook_file_status(board_after_ref, ref_move.to_square, opp_color)
            if f_status is not None:
                f_name = chess.FILE_NAMES[chess.square_file(ref_move.to_square)]
                return (
                    f"{prefix}{cand_san} lets your opponent claim the {f_status} "
                    f"{f_name}-file with {ref_san}.",
                    ref_uci,
                    ref_san,
                )

        if _weakened_castled_king_shelter(board_before, cand_move, mover_color):
            return (
                f"{prefix}{cand_san} weakens your king shelter and lets {ref_san} "
                "seize the initiative.",
                ref_uci,
                ref_san,
            )

        # 2g. General concrete refutation fallback (plain human language, no % win-chance jargon)
        cue = f" {theme_cue}" if theme_cue else ""
        return (
            f"{prefix}{cand_san} lets your opponent take over with {ref_san}.{cue}",
            ref_uci,
            ref_san,
        )

    if had_mate_in_2:
        return (
            f"{prefix}{cand_san} misses a forcing checkmate sequence. Look at your checks first.",
            None,
            None,
        )

    if repeated_blunder:
        return (
            f"That is the same move ({cand_san}) you played in the game. Try a different idea.",
            None,
            None,
        )
    cue = f" {theme_cue}" if theme_cue else ""
    return (
        f"Not quite — {cand_san} gives up control here.{cue}",
        None,
        None,
    )


def explain_correct_move(
    *,
    board_before: chess.Board,
    winning_move: chess.Move,
    best_line_san: list[str],
    eval_mate_before: int | None,
    played_game_uci: str | None,
    played_game_san: str | None,
    game_refutation_uci: str | None,
    fallback_caption: str,
) -> str:
    """Explain concretely why `winning_move` works in plain English."""
    san = board_before.san(winning_move)
    mover_color = board_before.turn
    enemy_color = not mover_color
    moving_piece = board_before.piece_at(winning_move.from_square)
    moving_name = _piece_name(moving_piece.piece_type if moving_piece else None)
    moving_val = _piece_value(moving_piece.piece_type if moving_piece else None)

    captured = board_before.piece_at(winning_move.to_square)
    is_en_passant = board_before.is_en_passant(winning_move)
    captured_type = (
        chess.PAWN
        if is_en_passant
        else (captured.piece_type if captured is not None else None)
    )

    board_after = board_before.copy(stack=False)
    board_after.push(winning_move)

    to_name = chess.square_name(winning_move.to_square)
    from_name = chess.square_name(winning_move.from_square)
    line_preview = " ".join(best_line_san[:4]) if len(best_line_san) >= 2 else ""

    # 1. Immediate checkmate
    if board_after.is_checkmate():
        return f"{san} delivers checkmate immediately."

    # 2. Forced mate sequence
    mover_has_mate = eval_mate_before is not None and (
        (mover_color == chess.WHITE and eval_mate_before > 0)
        or (mover_color == chess.BLACK and eval_mate_before < 0)
    )
    if mover_has_mate and eval_mate_before is not None:
        mate_n = abs(eval_mate_before)
        suffix = f" ({line_preview})" if line_preview else ""
        return f"{san} starts a forced checkmate in {mate_n}{suffix}."

    # 3. Promotion
    if winning_move.promotion is not None:
        promo_name = _piece_name(winning_move.promotion)
        return f"{san} promotes your pawn to a {promo_name} on {to_name}."

    # 4. Capturing an undefended or higher-value piece
    if captured_type is not None:
        cap_name = _piece_name(captured_type)
        cap_val = _piece_value(captured_type)
        enemy_defended = board_before.is_attacked_by(enemy_color, winning_move.to_square)
        check_suffix = " with check" if board_after.is_check() else ""
        if not enemy_defended:
            return f"{san} wins the undefended {cap_name} on {to_name}{check_suffix}."
        if cap_val > moving_val:
            return f"{san} wins the {cap_name} on {to_name}{check_suffix}."

    # 5. Creating a fork / double attack
    fork_targets = _find_fork_targets(board_after, winning_move.to_square, mover_color)
    if len(fork_targets) >= 2:
        t1, t2 = fork_targets[0][1], fork_targets[1][1]
        return f"{san} forks your opponent's {t1} and {t2}."

    # 6. Saving an attacked piece (was threatened on from_square, safe on to_square)
    was_attacked = board_before.is_attacked_by(enemy_color, winning_move.from_square)
    was_undefended = not board_before.is_attacked_by(mover_color, winning_move.from_square)
    now_safe = not board_after.is_attacked_by(enemy_color, winning_move.to_square)
    if was_attacked and moving_val >= 3 and (was_undefended or now_safe) and now_safe:
        return f"{san} moves your threatened {moving_name} from {from_name} to safety on {to_name}."

    # 6b. Defending an attacked, previously undefended friendly piece
    defended_saved: tuple[int, str, str] | None = None
    for sq in chess.SQUARES:
        if sq == winning_move.to_square:
            continue
        ally = board_after.piece_at(sq)
        if ally is None or ally.color != mover_color or ally.piece_type == chess.KING:
            continue
        a_val = _piece_value(ally.piece_type)
        if (
            a_val >= 3
            and board_before.is_attacked_by(enemy_color, sq)
            and not board_before.is_attacked_by(mover_color, sq)
            and board_after.is_attacked_by(mover_color, sq)
            and (defended_saved is None or a_val > defended_saved[0])
        ):
            defended_saved = (a_val, _piece_name(ally.piece_type), chess.square_name(sq))
    if defended_saved is not None:
        piece_label, sq_label = defended_saved[1], defended_saved[2]
        return f"{san} steps in to defend your threatened {piece_label} on {sq_label}."

    # 7. Castling for king safety
    if board_before.is_castling(winning_move):
        return f"{san} castles to tuck your king to safety and bring the rook into play."

    # 8. Stopping the threat that punished the original game blunder
    if played_game_uci and played_game_san and game_refutation_uci:
        parsed_played = _parse_legal_move(board_before, played_game_uci)
        if parsed_played is not None:
            b_blunder = board_before.copy(stack=False)
            b_blunder.push(parsed_played[0])
            parsed_game_ref = _parse_legal_move(b_blunder, game_refutation_uci)
            if parsed_game_ref is not None:
                game_ref_san = parsed_game_ref[1]
                if parsed_game_ref[0] not in board_after.legal_moves:
                    return (
                        f"{san} shuts down {game_ref_san}, which punished "
                        f"{played_game_san} in your game."
                    )

    # 9. Capturing a defended equal piece or delivering check
    if captured_type is not None:
        cap_name = _piece_name(captured_type)
        if board_after.is_check():
            return f"{san} captures the {cap_name} on {to_name} with check."
        if (
            moving_piece is not None
            and moving_piece.piece_type == chess.PAWN
            and captured_type == chess.PAWN
            and winning_move.to_square in _CORE_CENTER_SQUARES
        ):
            return (
                f"{san} resolves the central tension on {to_name} "
                "and opens lines for your pieces."
            )
        return f"{san} trades off the {cap_name} on {to_name} to keep control."

    if board_after.is_check():
        return f"{san} gives check and keeps the initiative."

    # 9b. Positional chess concepts: pins, open files, center control, tempo attacks, key squares
    pinned_enemy = _find_newly_pinned_enemy(board_before, board_after, enemy_color)
    if pinned_enemy is not None:
        return f"{san} pins your opponent's {pinned_enemy[0]} on {pinned_enemy[1]} to the king."

    tempo_target = _find_tempo_attack_target(
        board_before, board_after, winning_move.to_square, mover_color
    )
    if tempo_target is not None:
        return f"{san} gains tempo by attacking the {tempo_target[0]} on {tempo_target[1]}."

    from_rank = chess.square_rank(winning_move.from_square)
    back_rank = 0 if mover_color == chess.WHITE else 7
    core_controlled = _newly_controlled_squares(
        board_before, board_after, winning_move.to_square, mover_color, _CORE_CENTER_SQUARES
    )
    ext_controlled = _newly_controlled_squares(
        board_before, board_after, winning_move.to_square, mover_color, _EXTENDED_CENTER_SQUARES
    )

    if moving_piece is not None:
        if moving_piece.piece_type == chess.ROOK:
            f_status = _rook_file_status(board_after, winning_move.to_square, mover_color)
            f_name = chess.FILE_NAMES[chess.square_file(winning_move.to_square)]
            if f_status == "open":
                return f"{san} takes over the open {f_name}-file with your rook."
            if f_status == "half-open":
                return f"{san} puts pressure down the half-open {f_name}-file."
            return f"{san} activates your rook on {to_name} and coordinates your pieces."

        if moving_piece.piece_type == chess.PAWN:
            if winning_move.to_square in _CORE_CENTER_SQUARES:
                if ext_controlled:
                    sq_txt = _format_square_list(ext_controlled)
                    return f"{san} takes over the center and fights for {sq_txt}."
                return f"{san} stakes a strong claim in the center on {to_name}."
            if core_controlled:
                sq_txt = _format_square_list(core_controlled)
                return f"{san} challenges the center, fighting for control of {sq_txt}."
            if ext_controlled:
                sq_txt = _format_square_list(ext_controlled)
                return f"{san} fights for control of {sq_txt} and restricts your opponent."
            return f"{san} gains useful space on {to_name} and keeps your structure solid."

        if moving_piece.piece_type in (chess.KNIGHT, chess.BISHOP):
            if from_rank == back_rank and core_controlled:
                sq_txt = _format_square_list(core_controlled)
                return (
                    f"{san} develops your {moving_name} toward the center, "
                    f"fighting for {sq_txt}."
                )
            if from_rank == back_rank:
                return f"{san} develops your {moving_name} to an active square on {to_name}."
            if core_controlled:
                sq_txt = _format_square_list(core_controlled)
                return (
                    f"{san} places your {moving_name} on {to_name}, "
                    f"fighting for control of {sq_txt}."
                )
            if ext_controlled:
                sq_txt = _format_square_list(ext_controlled)
                return f"{san} activates your {moving_name} on {to_name}, eyeing {sq_txt}."

        if moving_piece.piece_type == chess.KING:
            return f"{san} steps your king to a safer square on {to_name}."

        if core_controlled:
            sq_txt = _format_square_list(core_controlled)
            return f"{san} puts your {moving_name} on {to_name} to fight for {sq_txt}."

    # 10. Clean human fallback (never dump raw engine PV jargon)
    return f"{san} improves your {moving_name} on {to_name} and keeps you in control."
