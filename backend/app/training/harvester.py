"""Zero-Stockfish drill & Game Quiz extractor with SAVEPOINT idempotency (Spec 008)."""

from __future__ import annotations

import threading
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import chess
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.analysis.patterns import SEVERE_ERROR_CLASSIFICATIONS
from app.analysis.scoring import mover_had_forced_mate, win_prob_for_side
from app.analytics.endgame_playbook import STRATEGIC_MOTIF_CATALOG
from app.analytics.openings import UNCLASSIFIED_KEY
from app.analytics.partitioning import ensure_utc
from app.models import (
    Game,
    GameAnalysisSummary,
    GameErrorPattern,
    GamePly,
    TrainingDrill,
    utc_now,
)
from app.schemas import GameQuizItemRead, GameQuizResponse
from app.training.themes import (
    TrainingCategory,
    escape_like,
    resolve_ply_themes,
    resolve_theme_info,
    theme_tag_like_pattern,
)

DRILLS_HARVESTER_VERSION = 1
MIN_MISTAKE_WP_LOSS = 10.0
MAX_QUIZ_ITEMS_PER_GAME = 8
MAX_QUIZ_FALLBACK_ITEMS = 3
MAX_DRILLS_PER_GAME = 3
DEFAULT_BATCH_HARVEST_LIMIT = 60
TARGETED_BATCH_HARVEST_LIMIT = 40
MIN_TARGETED_DRILLS_THRESHOLD = 10

_TACTICAL_MULTI_MOVE_THEMES = frozenset(
    {
        "missed_or_allowed_mate",
        "back_rank_weakness",
        "fork_or_double_attack",
        "hung_piece",
    }
)
_CATEGORY_TO_PATTERN_KIND: dict[str, str] = {
    "tactics": "tactical_motif",
    "strategic": "strategic_motif",
}


@dataclass(frozen=True)
class ExtractedMistakeCandidate:
    ply_number: int
    move_number: int
    fen_before: str
    side_to_move: Literal["white", "black"]
    last_move_uci: str | None
    last_move_san: str | None
    played_uci: str
    played_san: str
    best_move_uci: str
    best_move_san: str
    best_line_san: list[str]
    best_line_uci: list[str]
    top_pvs: list[dict[str, Any]]
    refutation_uci: str | None
    eval_cp_before: int | None
    eval_mate_before: int | None
    win_prob_white_before: float
    win_prob_loss: float
    classification: Literal["blunder", "mistake", "missed_opportunity"]
    phase: Literal["opening", "middlegame", "endgame"]
    is_multi_move: bool
    category: TrainingCategory
    primary_theme: str
    secondary_themes: list[str]
    theme_tags: str
    is_garbage_time: bool
    has_concrete_theme: bool


def _fullmove_from_fen(fen: str, ply_number: int) -> int:
    parts = fen.strip().split()
    if len(parts) >= 6:
        try:
            num = int(parts[5])
            if num >= 1:
                return num
        except ValueError:
            pass
    return max(1, (ply_number + 1) // 2)


def _extract_forced_two_move_sequence(
    *,
    board_before: chess.Board,
    top_pvs: list[dict[str, Any]] | None,
    primary_theme: str,
    eval_mate_before: int | None,
    side_to_move: str,
) -> tuple[bool, list[str], list[str]]:
    """Deterministically detect a forced 2-move sequence from persisted `top_pvs[0].san_line`."""
    if not top_pvs or not isinstance(top_pvs[0], dict):
        return False, [], []
    raw_san_line = top_pvs[0].get("san_line")
    if not isinstance(raw_san_line, list) or not raw_san_line:
        return False, [], []

    sandbox = board_before.copy(stack=False)
    validated_san: list[str] = []
    validated_uci: list[str] = []
    parsed_moves: list[chess.Move] = []
    for raw_tok in raw_san_line[:6]:
        if not isinstance(raw_tok, str) or not raw_tok.strip():
            break
        try:
            mv = sandbox.parse_san(raw_tok.strip())
        except ValueError:
            break
        if mv not in sandbox.legal_moves:
            break
        validated_san.append(sandbox.san(mv))
        validated_uci.append(mv.uci())
        parsed_moves.append(mv)
        sandbox.push(mv)

    if len(parsed_moves) < 3:
        return False, validated_san, validated_uci[:4]

    had_mate_in_2 = (
        mover_had_forced_mate(eval_mate_before, side_to_move)
        and eval_mate_before is not None
        and abs(eval_mate_before) == 2
    )
    if primary_theme not in _TACTICAL_MULTI_MOVE_THEMES and not had_mate_in_2:
        return False, validated_san, validated_uci[:4]

    # Verify the sequence is genuinely forcing on move 1 -> opp 1 -> move 2
    b0 = board_before.copy(stack=False)
    m1, opp1, m2 = parsed_moves[0], parsed_moves[1], parsed_moves[2]
    m1_is_capture = b0.is_capture(m1)
    b0.push(m1)
    m1_gives_check = b0.is_check()
    opp_legal_count = b0.legal_moves.count()
    opp1_is_capture = b0.is_capture(opp1)
    b0.push(opp1)
    m2_is_capture = b0.is_capture(m2)
    b0.push(m2)
    m2_gives_check = b0.is_check()
    m2_is_mate = b0.is_checkmate()

    is_forcing_step1 = m1_gives_check or (
        m1_is_capture and (opp_legal_count <= 4 or opp1_is_capture)
    )
    is_forcing_step2 = m2_is_mate or m2_gives_check or m2_is_capture
    is_multi = bool(had_mate_in_2 or (is_forcing_step1 and is_forcing_step2))
    return is_multi, validated_san, validated_uci[:4]


def _extract_candidates(
    *,
    game: Game,
    plies: list[GamePly],
    patterns: list[GameErrorPattern],
    summary: GameAnalysisSummary | None,
) -> list[ExtractedMistakeCandidate]:
    """Deterministically extract all severe player mistake candidates from persisted game rows."""
    ordered_plies = sorted(plies, key=lambda p: p.ply_number)
    if not ordered_plies:
        return []

    player_color: Literal["white", "black"] = "white" if game.player_color == "white" else "black"
    patterns_by_ply: dict[int, list[GameErrorPattern]] = defaultdict(list)
    for pat in patterns:
        patterns_by_ply[int(pat.ply_number)].append(pat)

    endgame_entry_type = summary.endgame_entry_type if summary is not None else None
    opening_family_key = game.opening_family_key

    candidates: list[ExtractedMistakeCandidate] = []
    for idx, ply in enumerate(ordered_plies):
        if ply.side_to_move != player_color:
            continue
        if ply.classification not in SEVERE_ERROR_CLASSIFICATIONS:
            continue
        if ply.win_prob_loss is None or float(ply.win_prob_loss) < MIN_MISTAKE_WP_LOSS:
            continue
        if not ply.best_move_uci or ply.best_move_uci == ply.uci:
            continue

        if idx == 0:
            fen_before = (game.initial_fen or chess.STARTING_FEN).strip()
            last_move_uci = None
            last_move_san = None
            eval_cp_before = summary.initial_eval_cp if summary is not None else None
            eval_mate_before = summary.initial_eval_mate if summary is not None else None
            wp_white_before = (
                float(summary.initial_eval_win_prob_white)
                if summary is not None and summary.initial_eval_win_prob_white is not None
                else 50.0
            )
        else:
            prev_ply = ordered_plies[idx - 1]
            fen_before = prev_ply.fen.strip()
            last_move_uci = prev_ply.uci
            last_move_san = prev_ply.san
            eval_cp_before = prev_ply.eval_cp
            eval_mate_before = prev_ply.eval_mate
            wp_white_before = (
                float(prev_ply.eval_win_prob_white)
                if prev_ply.eval_win_prob_white is not None
                else 50.0
            )

        try:
            board_before = chess.Board(fen_before)
            best_mv = chess.Move.from_uci(ply.best_move_uci)
            played_mv = chess.Move.from_uci(ply.uci)
        except ValueError:
            continue
        if not board_before.is_valid():
            continue
        if board_before.legal_moves.count() <= 1:
            continue
        if best_mv not in board_before.legal_moves or played_mv not in board_before.legal_moves:
            continue

        best_move_san = ply.best_move_san or board_before.san(best_mv)
        played_san = ply.san or board_before.san(played_mv)

        wp_white_after = (
            float(ply.eval_win_prob_white) if ply.eval_win_prob_white is not None else 50.0
        )
        wp_mover_before = win_prob_for_side(wp_white_before, player_color)
        wp_mover_after = win_prob_for_side(wp_white_after, player_color)

        had_mate_before = mover_had_forced_mate(eval_mate_before, player_color)
        has_mate_after = mover_had_forced_mate(ply.eval_mate, player_color)
        missed_forced_mate = had_mate_before and not has_mate_after

        is_garbage = not missed_forced_mate and (
            (wp_mover_before >= 94.0 and wp_mover_after >= 90.0) or wp_mover_before <= 6.0
        )

        # Opponent's immediate punishing reply after the blunder (if available)
        refutation_uci: str | None = None
        if idx + 1 < len(ordered_plies):
            next_ply = ordered_plies[idx + 1]
            cand_ref = next_ply.best_move_uci or next_ply.uci
            if cand_ref:
                try:
                    b_after_blunder = board_before.copy(stack=False)
                    b_after_blunder.push(played_mv)
                    ref_mv = chess.Move.from_uci(cand_ref)
                    if ref_mv in b_after_blunder.legal_moves:
                        refutation_uci = cand_ref
                except ValueError:
                    refutation_uci = None

        ply_pats = patterns_by_ply.get(ply.ply_number, [])
        tactical_motifs = [p.pattern_key for p in ply_pats if p.pattern_kind == "tactical_motif"]
        strategic_motifs = [p.pattern_key for p in ply_pats if p.pattern_kind == "strategic_motif"]
        error_natures = [p.pattern_key for p in ply_pats if p.pattern_kind == "error_nature"]

        phase_str: Literal["opening", "middlegame", "endgame"] = (
            ply.phase if ply.phase in ("opening", "middlegame", "endgame") else "middlegame"
        )  # type: ignore[assignment]
        category, primary_theme, secondary_themes, theme_tags = resolve_ply_themes(
            phase=phase_str,
            tactical_motifs=tactical_motifs,
            strategic_motifs=strategic_motifs,
            error_natures=error_natures,
            endgame_entry_type=endgame_entry_type,
            opening_family_key=opening_family_key,
        )

        top_pvs = list(ply.top_pvs) if isinstance(ply.top_pvs, list) else []
        is_multi_move, best_line_san, best_line_uci = _extract_forced_two_move_sequence(
            board_before=board_before,
            top_pvs=top_pvs,
            primary_theme=primary_theme,
            eval_mate_before=eval_mate_before,
            side_to_move=player_color,
        )
        if not best_line_san:
            best_line_san = [best_move_san]
        if not best_line_uci:
            best_line_uci = [ply.best_move_uci]

        has_concrete_theme = bool(
            tactical_motifs
            or strategic_motifs
            or (phase_str == "endgame" and float(ply.win_prob_loss) >= 12.0)
            or (
                phase_str == "opening" and ply.ply_number <= 20 and float(ply.win_prob_loss) >= 12.0
            )
        )

        classification: Literal["blunder", "mistake", "missed_opportunity"] = ply.classification  # type: ignore[assignment]
        candidates.append(
            ExtractedMistakeCandidate(
                ply_number=ply.ply_number,
                move_number=_fullmove_from_fen(fen_before, ply.ply_number),
                fen_before=board_before.fen(),
                side_to_move=player_color,
                last_move_uci=last_move_uci,
                last_move_san=last_move_san,
                played_uci=ply.uci,
                played_san=played_san,
                best_move_uci=ply.best_move_uci,
                best_move_san=best_move_san,
                best_line_san=best_line_san,
                best_line_uci=best_line_uci,
                top_pvs=top_pvs,
                refutation_uci=refutation_uci,
                eval_cp_before=eval_cp_before,
                eval_mate_before=eval_mate_before,
                win_prob_white_before=wp_white_before,
                win_prob_loss=float(ply.win_prob_loss),
                classification=classification,
                phase=phase_str,
                is_multi_move=is_multi_move,
                category=category,
                primary_theme=primary_theme,
                secondary_themes=secondary_themes,
                theme_tags=theme_tags,
                is_garbage_time=is_garbage,
                has_concrete_theme=has_concrete_theme,
            )
        )

    return candidates


def extract_game_quiz_items(
    *,
    game: Game,
    plies: list[GamePly],
    patterns: list[GameErrorPattern],
    summary: GameAnalysisSummary | None,
) -> GameQuizResponse:
    """Build spoiler-safe chronological Game Quiz items (FR-002)."""
    all_candidates = _extract_candidates(
        game=game,
        plies=plies,
        patterns=patterns,
        summary=summary,
    )
    non_garbage = [c for c in all_candidates if not c.is_garbage_time]
    if non_garbage:
        top_selected = sorted(
            non_garbage,
            key=lambda c: (-c.win_prob_loss, c.ply_number),
        )[:MAX_QUIZ_ITEMS_PER_GAME]
    else:
        top_selected = sorted(
            all_candidates,
            key=lambda c: (-c.win_prob_loss, c.ply_number),
        )[:MAX_QUIZ_FALLBACK_ITEMS]

    chronological = sorted(top_selected, key=lambda c: c.ply_number)
    opponent_username = game.black_username if game.player_color == "white" else game.white_username
    player_color: Literal["white", "black"] = "white" if game.player_color == "white" else "black"

    items: list[GameQuizItemRead] = []
    for idx, cand in enumerate(chronological, start=1):
        t_info = resolve_theme_info(cand.primary_theme)
        items.append(
            GameQuizItemRead(
                index=idx,
                ply_number=cand.ply_number,
                move_number=cand.move_number,
                fen_before=cand.fen_before,
                side_to_move=cand.side_to_move,
                last_move_uci=cand.last_move_uci,
                last_move_san=cand.last_move_san,
                phase=cand.phase,
                classification_hint=cand.classification,
                theme_key=cand.primary_theme,
                theme_label=t_info.label,
                theme_cue=t_info.cue,
                hint_origin_square=cand.best_move_uci[:2],
            )
        )

    return GameQuizResponse(
        game_id=game.id,
        player_color=player_color,
        opponent_username=opponent_username,
        opening_name=game.opening_name,
        total_items=len(items),
        items=items,
    )


def harvest_drills_for_game(
    db: Session,
    game: Game,
    *,
    plies: list[GamePly] | None = None,
    patterns: list[GameErrorPattern] | None = None,
    summary: GameAnalysisSummary | None = None,
    existing_drills: list[TrainingDrill] | None = None,
    known_active_fen_best: set[tuple[str, str]] | None = None,
    now: datetime | None = None,
) -> int:
    """Zero-Stockfish harvester for one analyzed game (FR-005, P0-5, P1-3).

    Consumes already-loaded ORM collections when called from `commit_game_analysis()`
    so there are zero mid-transaction re-queries. Returns number of newly inserted drills.
    """
    resolved_summary = summary if summary is not None else game.analysis_summary
    if resolved_summary is None:
        return 0

    resolved_plies = plies if plies is not None else list(game.plies)
    resolved_patterns = patterns if patterns is not None else list(game.error_patterns)
    resolved_existing = (
        existing_drills if existing_drills is not None else list(game.training_drills)
    )
    now_utc = ensure_utc(now or utc_now())

    all_candidates = _extract_candidates(
        game=game,
        plies=resolved_plies,
        patterns=resolved_patterns,
        summary=resolved_summary,
    )
    non_garbage = [c for c in all_candidates if not c.is_garbage_time]
    ranked = sorted(
        non_garbage,
        key=lambda c: (0 if c.has_concrete_theme else 1, -c.win_prob_loss, c.ply_number),
    )[:MAX_DRILLS_PER_GAME]

    existing_by_ply = {d.ply_number: d for d in resolved_existing}
    kept_plies = {c.ply_number for c in ranked}

    # Reconcile stale drills on re-analysis: delete untouched 'new', suspend practiced ones
    for ply_num, old_drill in list(existing_by_ply.items()):
        if ply_num not in kept_plies:
            if old_drill.status == "new" and int(old_drill.attempts_count or 0) == 0:
                if existing_drills is not None and old_drill in game.training_drills:
                    game.training_drills.remove(old_drill)
                else:
                    db.delete(old_drill)
            elif old_drill.status != "suspended":
                old_drill.status = "suspended"
                old_drill.updated_at = now_utc

    opponent_username = game.black_username if game.player_color == "white" else game.white_username
    played_at_utc = ensure_utc(game.played_at)

    # Check existing active (fen_before, best_move_uci) keys for dedup (P0-5, P0-3 no_autoflush)
    if known_active_fen_best is None:
        candidate_fens = [c.fen_before for c in ranked if c.ply_number not in existing_by_ply]
        if candidate_fens:
            with db.no_autoflush:
                existing_pairs = db.execute(
                    select(TrainingDrill.fen_before, TrainingDrill.best_move_uci).where(
                        TrainingDrill.user_id == game.user_id,
                        TrainingDrill.status != "suspended",
                        TrainingDrill.fen_before.in_(candidate_fens),
                    )
                ).all()
            active_fen_best: set[tuple[str, str]] = {
                (str(r.fen_before), str(r.best_move_uci)) for r in existing_pairs
            }
        else:
            active_fen_best = set()
    else:
        active_fen_best = known_active_fen_best

    inserted = 0
    for cand in ranked:
        existing = existing_by_ply.get(cand.ply_number)
        if existing is not None:
            # Refresh engine snapshot while preserving all SM-2 state & provenance
            existing.fen_before = cand.fen_before
            existing.side_to_move = cand.side_to_move
            existing.last_move_uci = cand.last_move_uci
            existing.last_move_san = cand.last_move_san
            existing.played_uci = cand.played_uci
            existing.played_san = cand.played_san
            existing.best_move_uci = cand.best_move_uci
            existing.best_move_san = cand.best_move_san
            existing.best_line_san = cand.best_line_san
            existing.best_line_uci = cand.best_line_uci
            existing.top_pvs_json = cand.top_pvs
            existing.refutation_uci = cand.refutation_uci
            existing.eval_cp_before = cand.eval_cp_before
            existing.eval_mate_before = cand.eval_mate_before
            existing.win_prob_white_before = cand.win_prob_white_before
            existing.win_prob_loss = cand.win_prob_loss
            existing.classification = cand.classification
            existing.phase = cand.phase
            existing.is_multi_move = cand.is_multi_move
            existing.category = cand.category
            existing.primary_theme = cand.primary_theme
            existing.secondary_themes = cand.secondary_themes
            existing.theme_tags = cand.theme_tags
            existing.updated_at = now_utc
            continue

        dedup_key = (cand.fen_before, cand.best_move_uci)
        if dedup_key in active_fen_best:
            # P0-5: skip duplicate, keeping ALL 5 provenance fields intact on the original card
            continue

        active_fen_best.add(dedup_key)
        drill = TrainingDrill(
            user_id=game.user_id,
            linked_account_id=game.linked_account_id,
            game_id=game.id,
            ply_number=cand.ply_number,
            fen_before=cand.fen_before,
            side_to_move=cand.side_to_move,
            last_move_uci=cand.last_move_uci,
            last_move_san=cand.last_move_san,
            played_uci=cand.played_uci,
            played_san=cand.played_san,
            best_move_uci=cand.best_move_uci,
            best_move_san=cand.best_move_san,
            best_line_san=cand.best_line_san,
            best_line_uci=cand.best_line_uci,
            top_pvs_json=cand.top_pvs,
            refutation_uci=cand.refutation_uci,
            eval_cp_before=cand.eval_cp_before,
            eval_mate_before=cand.eval_mate_before,
            win_prob_white_before=cand.win_prob_white_before,
            win_prob_loss=cand.win_prob_loss,
            classification=cand.classification,
            phase=cand.phase,
            is_multi_move=cand.is_multi_move,
            category=cand.category,
            primary_theme=cand.primary_theme,
            secondary_themes=cand.secondary_themes,
            theme_tags=cand.theme_tags,
            game_played_at=played_at_utc,
            opponent_username=opponent_username,
            opening_family_key=game.opening_family_key,
            status="new",
            due_at=now_utc,
            interval_days=0,
            ease_factor=2.5,
            repetitions=0,
            attempts_count=0,
            clean_solves_count=0,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(drill)
        inserted += 1

    resolved_summary.drills_harvested_version = DRILLS_HARVESTER_VERSION
    return inserted


def _find_unharvested_game_ids(
    db: Session,
    *,
    user_id: int,
    category: str = "all",
    theme: str | None = None,
    limit: int = DEFAULT_BATCH_HARVEST_LIMIT,
) -> list[int]:
    """Indexed lookup of newest unharvested analyzed game IDs (theme/category-aware)."""
    stmt = (
        select(Game.id)
        .select_from(Game)
        .join(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
            Game.ply_count >= 1,
            or_(
                GameAnalysisSummary.drills_harvested_version.is_(None),
                GameAnalysisSummary.drills_harvested_version < DRILLS_HARVESTER_VERSION,
            ),
        )
    )

    if theme:
        cleaned = theme.strip()
        if cleaned.startswith("endgame:"):
            eg_type = cleaned.split(":", 1)[1]
            stmt = stmt.where(GameAnalysisSummary.endgame_entry_type == eg_type)
        elif cleaned.startswith("opening:"):
            fam = cleaned.split(":", 1)[1]
            stmt = stmt.where(Game.opening_family_key == fam)
        else:
            stmt = stmt.where(
                exists(
                    select(1).where(
                        GameErrorPattern.game_id == Game.id,
                        GameErrorPattern.pattern_key == cleaned,
                    )
                )
            )
    elif category == "endgames":
        stmt = stmt.where(
            GameAnalysisSummary.endgame_entry_type.is_not(None),
            GameAnalysisSummary.endgame_entry_type != "Non-endgame",
        )
    elif category == "openings":
        stmt = stmt.where(
            Game.opening_family_key.is_not(None),
            Game.opening_family_key != UNCLASSIFIED_KEY,
        )
    elif category in _CATEGORY_TO_PATTERN_KIND:
        pkind = _CATEGORY_TO_PATTERN_KIND[category]
        stmt = stmt.where(
            exists(
                select(1).where(
                    GameErrorPattern.game_id == Game.id,
                    GameErrorPattern.pattern_kind == pkind,
                )
            )
        )

    rows = db.scalars(stmt.order_by(Game.played_at.desc(), Game.id.desc()).limit(limit)).all()
    return [int(gid) for gid in rows]


def _count_existing_matching_drills(
    db: Session,
    *,
    user_id: int,
    category: str = "all",
    theme: str | None = None,
) -> int:
    stmt = select(TrainingDrill.id).where(
        TrainingDrill.user_id == user_id,
        TrainingDrill.status != "suspended",
    )
    if theme:
        pat = theme_tag_like_pattern(theme)
        stmt = stmt.where(TrainingDrill.theme_tags.like(pat, escape="\\"))
    elif category == "endgames":
        eg_pat = f"%|{escape_like('endgame:')}%|%"
        stmt = stmt.where(
            or_(
                TrainingDrill.category == "endgames",
                TrainingDrill.theme_tags.like(eg_pat, escape="\\"),
            )
        )
    elif category == "openings":
        op_pat = f"%|{escape_like('opening:')}%|%"
        stmt = stmt.where(
            or_(
                TrainingDrill.category == "openings",
                TrainingDrill.theme_tags.like(op_pat, escape="\\"),
            )
        )
    elif category == "strategic":
        strat_clauses = [TrainingDrill.category == "strategic"]
        for skey in STRATEGIC_MOTIF_CATALOG:
            strat_clauses.append(
                TrainingDrill.theme_tags.like(theme_tag_like_pattern(skey), escape="\\")
            )
        stmt = stmt.where(or_(*strat_clauses))
    elif category == "tactics":
        stmt = stmt.where(TrainingDrill.category == "tactics")

    return len(db.scalars(stmt.limit(MIN_TARGETED_DRILLS_THRESHOLD)).all())


_HARVEST_WATERMARK_LOCK = threading.Lock()
_HARVEST_DONE_KEYS: OrderedDict[tuple[object, ...], bool] = OrderedDict()
_MAX_HARVEST_KEYS = 256


def _harvest_watermark_key(
    db: Session,
    *,
    user_id: int,
    category: str,
    theme: str | None,
) -> tuple[object, ...]:
    bind = db.get_bind()
    analyzed_row = db.execute(
        select(
            func.count(Game.id),
            func.coalesce(func.max(Game.id), 0),
        ).where(
            Game.user_id == user_id,
            Game.analysis_status == "analyzed",
        )
    ).one()
    return (
        id(bind) if bind is not None else 0,
        user_id,
        int(analyzed_row[0] or 0),
        int(analyzed_row[1] or 0),
        category,
        theme or "",
    )


def ensure_recent_drills_harvested(
    db: Session,
    *,
    user_id: int,
    category: str = "all",
    theme: str | None = None,
) -> int:
    """Idempotent bounded on-demand harvester with SAVEPOINT concurrency safety (P0-5, P1-4)."""
    wm_key = _harvest_watermark_key(db, user_id=user_id, category=category, theme=theme)
    with _HARVEST_WATERMARK_LOCK:
        if wm_key in _HARVEST_DONE_KEYS:
            _HARVEST_DONE_KEYS.move_to_end(wm_key)
            return 0

    is_targeted = bool(theme) or category != "all"
    if is_targeted:
        existing_count = _count_existing_matching_drills(
            db, user_id=user_id, category=category, theme=theme
        )
        if existing_count >= MIN_TARGETED_DRILLS_THRESHOLD:
            with _HARVEST_WATERMARK_LOCK:
                _HARVEST_DONE_KEYS[wm_key] = True
                while len(_HARVEST_DONE_KEYS) > _MAX_HARVEST_KEYS:
                    _HARVEST_DONE_KEYS.popitem(last=False)
            return 0
        target_ids = _find_unharvested_game_ids(
            db,
            user_id=user_id,
            category=category,
            theme=theme,
            limit=TARGETED_BATCH_HARVEST_LIMIT,
        )
    else:
        target_ids = _find_unharvested_game_ids(
            db,
            user_id=user_id,
            category="all",
            theme=None,
            limit=DEFAULT_BATCH_HARVEST_LIMIT,
        )

    if not target_ids:
        with _HARVEST_WATERMARK_LOCK:
            _HARVEST_DONE_KEYS[wm_key] = True
            while len(_HARVEST_DONE_KEYS) > _MAX_HARVEST_KEYS:
                _HARVEST_DONE_KEYS.popitem(last=False)
        return 0

    games = db.scalars(
        select(Game)
        .options(
            selectinload(Game.plies),
            selectinload(Game.analysis_summary),
            selectinload(Game.error_patterns),
            selectinload(Game.training_drills),
        )
        .where(Game.id.in_(target_ids))
        .order_by(Game.played_at.desc(), Game.id.desc())
    ).all()

    total_inserted = 0
    for game in games:
        try:
            with db.begin_nested():
                total_inserted += harvest_drills_for_game(
                    db,
                    game,
                    plies=list(game.plies),
                    patterns=list(game.error_patterns),
                    summary=game.analysis_summary,
                    existing_drills=list(game.training_drills),
                )
        except IntegrityError:
            # Concurrent GET /api/training/queue (StrictMode / dual tab) won the insert race.
            continue

    db.commit()
    with _HARVEST_WATERMARK_LOCK:
        _HARVEST_DONE_KEYS[wm_key] = True
        while len(_HARVEST_DONE_KEYS) > _MAX_HARVEST_KEYS:
            _HARVEST_DONE_KEYS.popitem(last=False)
    return total_inserted
