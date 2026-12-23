"""Deterministic pre-delivery verification gate for SAN lines, citations & drill-downs (FR-009)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import chess

from app.coaching.clock_diagnostics import format_human_move_label
from app.coaching.opening_book import get_opening_book_catalog
from app.coaching.study_catalog import get_study_guide_catalog
from app.engine.interactive_evaluator import PositionValidationError, build_validated_board
from app.schemas import (
    CoachingMessageAttachments,
    CoachNavigationAction,
    GameDrilldownDescriptor,
    VerificationAuditSummary,
    VerifiedBookLineAttachment,
    VerifiedMoveCitation,
    VerifiedVariationAttachment,
)
from app.training.themes import resolve_theme_info


@dataclass
class VerificationCounter:
    lines_verified: int = 0
    lines_stripped: int = 0
    citations_verified: int = 0
    citations_stripped: int = 0
    drilldowns_verified: int = 0
    drilldowns_stripped: int = 0
    stripped_reasons: list[str] = field(default_factory=list)

    def to_summary(self) -> VerificationAuditSummary:
        return VerificationAuditSummary(
            lines_verified=self.lines_verified,
            lines_stripped=self.lines_stripped,
            citations_verified=self.citations_verified,
            citations_stripped=self.citations_stripped,
            drilldowns_verified=self.drilldowns_verified,
            drilldowns_stripped=self.drilldowns_stripped,
        )


def verify_san_line_from_board(
    board: chess.Board,
    raw_moves: list[str],
    *,
    max_moves: int = 16,
) -> tuple[bool, list[str], str | None]:
    """Replay every move in `raw_moves` from `board`; return `(is_legal, canonical_san, error)`."""
    if not raw_moves:
        return False, [], "Empty move sequence."
    work = board.copy(stack=False)
    canonical: list[str] = []
    for idx, raw in enumerate(raw_moves[:max_moves], start=1):
        token = str(raw or "").strip()
        if not token:
            return False, [], f"Empty move token at step {idx}."
        parsed: chess.Move | None = None
        try:
            parsed = work.parse_san(token)
        except ValueError:
            try:
                uci_mv = chess.Move.from_uci(token.lower())
                if uci_mv in work.legal_moves:
                    parsed = uci_mv
            except ValueError:
                parsed = None
        if parsed is None or parsed not in work.legal_moves:
            return False, [], f"Illegal move '{token}' at step {idx}."
        canonical.append(work.san(parsed))
        work.push(parsed)
    return True, canonical, None


def board_at_game_anchor(
    *,
    initial_fen: str | None,
    game_plies: list[object],
    anchor_ply: int,
    anchor_variation_uci: list[str] | None = None,
) -> chess.Board | None:
    """Reconstruct exact board at `(anchor_ply, anchor_variation_uci)` cleanly."""
    if anchor_ply < 0 or anchor_ply > len(game_plies):
        return None
    base_uci = [str(getattr(p, "uci", "")) for p in game_plies[:anchor_ply]]
    extra_uci = [str(m) for m in (anchor_variation_uci or [])]
    try:
        return build_validated_board(initial_fen, base_uci + extra_uci)
    except PositionValidationError:
        return None


def verify_move_citation(
    *,
    raw_ply: Any,
    initial_fen: str | None,
    game_plies: list[object],
    counter: VerificationCounter,
) -> VerifiedMoveCitation | None:
    """Validate `0 <= ply <= N` and attach human label (`Start`, `24. Nf3`, `24… Qxd5`)."""
    try:
        ply = int(raw_ply)
    except (TypeError, ValueError):
        counter.citations_stripped += 1
        counter.stripped_reasons.append(f"Non-integer move citation: {raw_ply!r}")
        return None

    if ply < 0 or ply > len(game_plies):
        counter.citations_stripped += 1
        counter.stripped_reasons.append(f"Out-of-range ply {ply} (game length {len(game_plies)}).")
        return None

    if ply == 0:
        label = "Start"
    else:
        ply_obj = game_plies[ply - 1]
        pre_fen = (
            getattr(game_plies[ply - 2], "fen", None)
            if ply >= 2
            else (initial_fen or chess.STARTING_FEN)
        )
        label = format_human_move_label(
            ply_number=ply,
            san=str(getattr(ply_obj, "san", "")),
            side_to_move=str(getattr(ply_obj, "side_to_move", "")),
            initial_fen=initial_fen,
            pre_move_fen=pre_fen,
        )
    counter.citations_verified += 1
    return VerifiedMoveCitation(ply=ply, label=label)


def verify_variation_attachment(
    *,
    raw_item: dict[str, Any],
    initial_fen: str | None,
    game_plies: list[object],
    default_anchor_ply: int,
    default_variation_uci: list[str] | None,
    counter: VerificationCounter,
) -> VerifiedVariationAttachment | None:
    """Verify a clickable SAN variation attachment strictly against its anchor board."""
    raw_anchor_ply = raw_item.get("anchor_ply", default_anchor_ply)
    try:
        anchor_ply = int(raw_anchor_ply)
    except (TypeError, ValueError):
        counter.lines_stripped += 1
        counter.stripped_reasons.append(f"Invalid variation anchor_ply: {raw_anchor_ply!r}")
        return None

    raw_anchor_var = raw_item.get("anchor_variation_uci")
    anchor_var_uci = (
        [str(m).strip().lower() for m in raw_anchor_var if str(m).strip()]
        if isinstance(raw_anchor_var, list)
        else list(default_variation_uci or [])
    )

    raw_moves = raw_item.get("san_moves") or raw_item.get("moves") or []
    if isinstance(raw_moves, str):
        raw_moves = [
            tok for tok in raw_moves.split() if tok and not tok.endswith(".") and "..." not in tok
        ]
    if not isinstance(raw_moves, list) or not raw_moves:
        counter.lines_stripped += 1
        counter.stripped_reasons.append("Empty san_moves in variation attachment.")
        return None

    board = board_at_game_anchor(
        initial_fen=initial_fen,
        game_plies=game_plies,
        anchor_ply=anchor_ply,
        anchor_variation_uci=anchor_var_uci,
    )
    if board is None:
        counter.lines_stripped += 1
        counter.stripped_reasons.append(f"Invalid anchor board for variation at ply {anchor_ply}.")
        return None

    is_legal, canonical_san, err = verify_san_line_from_board(board, [str(m) for m in raw_moves])
    if not is_legal:
        counter.lines_stripped += 1
        counter.stripped_reasons.append(f"Illegal variation at ply {anchor_ply}: {err}")
        return None

    # Format clean human-readable preview label starting with fullmove number
    start_fullmove = board.fullmove_number
    turn_is_white = board.turn == chess.WHITE
    tokens: list[str] = []
    cur_move = start_fullmove
    cur_white = turn_is_white
    for i, san in enumerate(canonical_san[:6]):
        if cur_white:
            tokens.append(f"{cur_move}. {san}")
        elif i == 0:
            tokens.append(f"{cur_move}… {san}")
        else:
            tokens.append(san)
            cur_move += 1
        if cur_white:
            cur_white = False
        else:
            cur_white = True
            if i == 0:
                cur_move += 1
    formatted_preview = " ".join(tokens)

    counter.lines_verified += 1
    return VerifiedVariationAttachment(
        label=formatted_preview,
        anchor_ply=anchor_ply,
        anchor_variation_uci=anchor_var_uci,
        san_moves=canonical_san,
    )


def verify_study_variation_attachment(
    *,
    raw_item: dict[str, Any],
    anchor_board: chess.Board,
    anchor_variation_uci: list[str] | None,
    counter: VerificationCounter,
) -> VerifiedVariationAttachment | None:
    """Verify a Study Coach continuation SAN line strictly against `anchor_board` (Spec 007)."""
    raw_moves = raw_item.get("san_moves") or raw_item.get("moves") or []
    if isinstance(raw_moves, str):
        raw_moves = [
            tok for tok in raw_moves.split() if tok and not tok.endswith(".") and "..." not in tok
        ]
    if not isinstance(raw_moves, list) or not raw_moves:
        counter.lines_stripped += 1
        counter.stripped_reasons.append("Empty san_moves in study variation attachment.")
        return None

    is_legal, canonical_san, err = verify_san_line_from_board(
        anchor_board, [str(m) for m in raw_moves]
    )
    if not is_legal:
        counter.lines_stripped += 1
        counter.stripped_reasons.append(f"Illegal study variation: {err}")
        return None

    start_fullmove = anchor_board.fullmove_number
    turn_is_white = anchor_board.turn == chess.WHITE
    tokens: list[str] = []
    cur_move = start_fullmove
    cur_white = turn_is_white
    for i, san in enumerate(canonical_san[:6]):
        if cur_white:
            tokens.append(f"{cur_move}. {san}")
        elif i == 0:
            tokens.append(f"{cur_move}… {san}")
        else:
            tokens.append(san)
            cur_move += 1
        if cur_white:
            cur_white = False
        else:
            cur_white = True
            if i == 0:
                cur_move += 1
    formatted_preview = " ".join(tokens)

    counter.lines_verified += 1
    return VerifiedVariationAttachment(
        label=formatted_preview,
        anchor_ply=0,
        anchor_variation_uci=list(anchor_variation_uci or []),
        san_moves=canonical_san,
        anchor_fen=anchor_board.fen(),
    )


def verify_book_line_attachment(
    *,
    raw_item: dict[str, Any],
    default_orientation: Literal["white", "black"] = "white",
    counter: VerificationCounter,
) -> VerifiedBookLineAttachment | None:
    """Verify an opening starter/counter SAN line strictly from standard starting position."""
    raw_moves = raw_item.get("san_moves") or []
    if isinstance(raw_moves, str):
        raw_moves = [
            tok for tok in raw_moves.split() if tok and not tok.endswith(".") and "..." not in tok
        ]
    if not isinstance(raw_moves, list) or not raw_moves:
        counter.lines_stripped += 1
        counter.stripped_reasons.append("Empty book line san_moves.")
        return None

    is_legal, canonical_san, err = verify_san_line_from_board(
        chess.Board(), [str(m) for m in raw_moves]
    )
    if not is_legal:
        counter.lines_stripped += 1
        counter.stripped_reasons.append(f"Illegal opening book line: {err}")
        return None

    orientation_raw = str(raw_item.get("orientation") or default_orientation).lower()
    orientation: Literal["white", "black"] = "black" if orientation_raw == "black" else "white"

    # Format crisp preview sequence
    tokens: list[str] = []
    for idx, san in enumerate(canonical_san[:8]):
        if idx % 2 == 0:
            tokens.append(f"{(idx // 2) + 1}. {san}")
        else:
            tokens.append(san)
    preview_label = str(raw_item.get("label") or "").strip() or " ".join(tokens)
    opening_name = str(raw_item.get("opening_name") or "Opening line").strip()
    eco = str(raw_item.get("eco") or "").strip() or None

    raw_ideas = raw_item.get("ideas") or []
    ideas = [str(x).strip() for x in raw_ideas if str(x).strip()][:3]
    pitfall = str(raw_item.get("pitfall") or "").strip() or None
    if not ideas or not pitfall:
        matches = get_opening_book_catalog().lookup_by_query(opening_name)
        if matches:
            entry = matches[0]
            if not ideas:
                ideas = list(entry.ideas[:3])
            if not pitfall and entry.pitfall:
                pitfall = entry.pitfall

    counter.lines_verified += 1
    return VerifiedBookLineAttachment(
        opening_name=opening_name,
        eco=eco,
        orientation=orientation,
        label=preview_label,
        san_moves=canonical_san,
        ideas=ideas,
        pitfall=pitfall,
    )


def match_verified_drilldown(
    *,
    raw_drilldown: Any,
    allowed_drilldowns: list[GameDrilldownDescriptor],
    counter: VerificationCounter,
) -> GameDrilldownDescriptor | None:
    """Verify a model-referenced drilldown strictly against deterministic snapshot descriptors."""
    if raw_drilldown is None:
        return None
    if not allowed_drilldowns:
        counter.drilldowns_stripped += 1
        counter.stripped_reasons.append(
            "Drilldown requested without valid Overview snapshot whitelist."
        )
        return None

    # Match by label, opening_family, phase, conversion/defense bucket, time_trouble, or Habits keys
    if isinstance(raw_drilldown, str):
        needle = raw_drilldown.strip().lower()
        for desc in allowed_drilldowns:
            if (
                desc.label.lower() == needle
                or (desc.opening_family and desc.opening_family.lower() == needle)
                or (desc.strategic_motif and desc.strategic_motif.lower() == needle)
                or (desc.tactical_motif and desc.tactical_motif.lower() == needle)
                or (desc.error_nature and desc.error_nature.lower() == needle)
                or (
                    desc.endgame_type
                    and desc.endgame_conversion_bucket is None
                    and desc.endgame_type.lower() == needle
                )
                or (desc.tilt_bucket and desc.tilt_bucket.lower() == needle)
                or (desc.session_bucket and desc.session_bucket.lower() == needle)
            ):
                counter.drilldowns_verified += 1
                return desc
        counter.drilldowns_stripped += 1
        counter.stripped_reasons.append(f"Unmatched drilldown string: {raw_drilldown!r}")
        return None

    if isinstance(raw_drilldown, dict):
        label = str(raw_drilldown.get("label") or "").strip().lower()
        opening_family = str(raw_drilldown.get("opening_family") or "").strip().lower()
        color = str(raw_drilldown.get("color") or "").strip().lower()
        phase_present = str(raw_drilldown.get("phase_present") or "").strip().lower()
        conv = str(raw_drilldown.get("conversion_bucket") or "").strip().lower()
        defn = str(raw_drilldown.get("defense_bucket") or "").strip().lower()
        tt_only = bool(raw_drilldown.get("time_trouble_only", False))
        strategic_motif = str(raw_drilldown.get("strategic_motif") or "").strip().lower()
        tactical_motif = str(raw_drilldown.get("tactical_motif") or "").strip().lower()
        error_nature = str(raw_drilldown.get("error_nature") or "").strip().lower()
        endgame_type = str(raw_drilldown.get("endgame_type") or "").strip().lower()
        endgame_conv = str(raw_drilldown.get("endgame_conversion_bucket") or "").strip().lower()
        tilt_bucket = str(raw_drilldown.get("tilt_bucket") or "").strip().lower()
        session_bucket = str(raw_drilldown.get("session_bucket") or "").strip().lower()

        for desc in allowed_drilldowns:
            if label and desc.label.lower() == label:
                counter.drilldowns_verified += 1
                return desc
            if (
                strategic_motif
                and desc.strategic_motif
                and desc.strategic_motif.lower() == strategic_motif
            ):
                counter.drilldowns_verified += 1
                return desc
            if (
                tactical_motif
                and desc.tactical_motif
                and desc.tactical_motif.lower() == tactical_motif
            ):
                counter.drilldowns_verified += 1
                return desc
            if (
                error_nature
                and desc.error_nature
                and desc.error_nature.lower() == error_nature
            ):
                counter.drilldowns_verified += 1
                return desc
            # P1-2: strict non-colliding (endgame_type, endgame_conversion_bucket) pair match
            if (
                endgame_type
                and desc.endgame_type
                and desc.endgame_type.lower() == endgame_type
                and (desc.endgame_conversion_bucket or "").lower() == endgame_conv
            ):
                counter.drilldowns_verified += 1
                return desc
            if (
                tilt_bucket
                and desc.tilt_bucket
                and desc.tilt_bucket.lower() == tilt_bucket
            ):
                counter.drilldowns_verified += 1
                return desc
            if (
                session_bucket
                and desc.session_bucket
                and desc.session_bucket.lower() == session_bucket
            ):
                counter.drilldowns_verified += 1
                return desc
            if (
                opening_family
                and desc.opening_family
                and desc.opening_family.lower() == opening_family
                and (not color or desc.color == color)
            ):
                counter.drilldowns_verified += 1
                return desc
            if conv and desc.conversion_bucket == conv:
                counter.drilldowns_verified += 1
                return desc
            if defn and desc.defense_bucket == defn:
                counter.drilldowns_verified += 1
                return desc
            if tt_only and desc.time_trouble_only:
                counter.drilldowns_verified += 1
                return desc
            if phase_present and desc.phase_present == phase_present:
                counter.drilldowns_verified += 1
                return desc

    counter.drilldowns_stripped += 1
    counter.stripped_reasons.append(f"Unmatched drilldown descriptor: {raw_drilldown!r}")
    return None


_VALID_OVERVIEW_SECTIONS = frozenset({"summary", "openings", "performance", "habits", "coach"})


def verify_navigation_action(
    *,
    raw_item: Any,
    allowed_drilldowns: list[GameDrilldownDescriptor] | None = None,
    counter: VerificationCounter | None = None,
) -> CoachNavigationAction | None:
    """Strictly validate an LLM-proposed in-app navigation target against real routes/catalogs."""
    if not isinstance(raw_item, dict):
        return None
    kind = str(raw_item.get("kind") or "").strip().lower()
    raw_label = str(raw_item.get("label") or "").strip()[:80]

    if kind == "study_guide":
        slug = str(raw_item.get("study_slug") or "").strip().lower()
        guide = get_study_guide_catalog().get_by_slug(slug)
        if guide is None:
            return None
        return CoachNavigationAction(
            kind="study_guide",
            label=raw_label or f"Study · {guide.title}",
            study_slug=guide.slug,
        )

    if kind == "opening_guide":
        fam = str(raw_item.get("opening_family_key") or "").strip().lower()
        color = str(raw_item.get("color") or "white").strip().lower()
        if color not in {"white", "black"}:
            color = "white"
        entry = get_opening_book_catalog().get_by_family_key(fam)
        if entry is None:
            return None
        return CoachNavigationAction(
            kind="opening_guide",
            label=raw_label or f"Study · {entry.name}",
            opening_family_key=entry.family_key,
            color="white" if color == "white" else "black",
        )

    if kind == "train_theme":
        theme_key = str(raw_item.get("theme_key") or "all").strip().lower()
        if theme_key == "all" or not theme_key:
            return CoachNavigationAction(
                kind="train_theme",
                label=raw_label or "Open Train queue",
                theme_key="all",
            )
        info = resolve_theme_info(theme_key)
        # Only accept recognized motifs/categories (resolve_theme_info falls back to title-case)
        if not info.theme_key:
            return None
        return CoachNavigationAction(
            kind="train_theme",
            label=raw_label or f"Train · {info.label}",
            theme_key=info.theme_key,
        )

    if kind == "repertoire_tree":
        color = str(raw_item.get("color") or "white").strip().lower()
        if color not in {"white", "black"}:
            color = "white"
        raw_moves = raw_item.get("moves_uci") or []
        valid_moves: list[str] = []
        if isinstance(raw_moves, list):
            board = chess.Board()
            for tok in raw_moves[:16]:
                uci = str(tok or "").strip().lower()
                try:
                    mv = chess.Move.from_uci(uci)
                    if mv in board.legal_moves:
                        board.push(mv)
                        valid_moves.append(uci)
                    else:
                        break
                except ValueError:
                    break
        return CoachNavigationAction(
            kind="repertoire_tree",
            label=raw_label or f"Open {color.title()} Repertoire Tree",
            color="white" if color == "white" else "black",
            moves_uci=valid_moves,
        )

    if kind == "overview_section":
        section = str(raw_item.get("overview_section") or "").strip().lower()
        if section not in _VALID_OVERVIEW_SECTIONS:
            return None
        return CoachNavigationAction(
            kind="overview_section",
            label=raw_label or f"Open Overview · {section.title()}",
            overview_section=section,  # type: ignore[arg-type]
        )

    if kind == "analyze":
        return CoachNavigationAction(
            kind="analyze",
            label=raw_label or "Open Analyze studio",
        )

    if kind == "games_drilldown":
        dd = match_verified_drilldown(
            raw_drilldown=raw_item.get("drilldown"),
            allowed_drilldowns=allowed_drilldowns or [],
            counter=counter or VerificationCounter(),
        )
        if dd is None:
            return None
        return CoachNavigationAction(
            kind="games_drilldown",
            label=raw_label or f"Review {dd.expected_count} games",
            drilldown=dd,
        )

    return None


def verify_qa_attachments(
    *,
    raw_attachments: dict[str, Any],
    initial_fen: str | None,
    game_plies: list[object],
    default_anchor_ply: int,
    default_variation_uci: list[str] | None,
    allowed_drilldowns: list[GameDrilldownDescriptor] | None = None,
) -> tuple[CoachingMessageAttachments, VerificationCounter]:
    """Validate all structured attachments on a Game or Overview Q&A response."""
    counter = VerificationCounter()
    verified_vars: list[VerifiedVariationAttachment] = []
    verified_cites: list[VerifiedMoveCitation] = []
    verified_books: list[VerifiedBookLineAttachment] = []
    verified_dds: list[GameDrilldownDescriptor] = []
    verified_navs: list[CoachNavigationAction] = []

    for item in raw_attachments.get("variations") or []:
        if isinstance(item, dict):
            v = verify_variation_attachment(
                raw_item=item,
                initial_fen=initial_fen,
                game_plies=game_plies,
                default_anchor_ply=default_anchor_ply,
                default_variation_uci=default_variation_uci,
                counter=counter,
            )
            if v is not None:
                verified_vars.append(v)

    for item in raw_attachments.get("move_citations") or []:
        raw_ply = item.get("ply") if isinstance(item, dict) else item
        c = verify_move_citation(
            raw_ply=raw_ply,
            initial_fen=initial_fen,
            game_plies=game_plies,
            counter=counter,
        )
        if c is not None:
            verified_cites.append(c)

    for item in raw_attachments.get("book_lines") or []:
        if isinstance(item, dict):
            b = verify_book_line_attachment(raw_item=item, counter=counter)
            if b is not None:
                verified_books.append(b)

    for item in raw_attachments.get("drilldowns") or []:
        dd = match_verified_drilldown(
            raw_drilldown=item,
            allowed_drilldowns=allowed_drilldowns or [],
            counter=counter,
        )
        if dd is not None:
            verified_dds.append(dd)

    seen_nav: set[tuple[str, str]] = set()
    for item in raw_attachments.get("navigation_actions") or []:
        nav = verify_navigation_action(
            raw_item=item,
            allowed_drilldowns=allowed_drilldowns,
            counter=counter,
        )
        if nav is not None:
            key = (
                nav.kind,
                nav.study_slug
                or nav.theme_key
                or nav.opening_family_key
                or nav.overview_section
                or nav.label,
            )
            if key not in seen_nav:
                seen_nav.add(key)
                verified_navs.append(nav)

    return (
        CoachingMessageAttachments(
            variations=verified_vars[:4],
            move_citations=verified_cites[:6],
            book_lines=verified_books[:4],
            drilldowns=verified_dds[:4],
            navigation_actions=verified_navs[:3],
        ),
        counter,
    )
