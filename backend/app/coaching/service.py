"""Coaching persistence, verification assembly, staleness & concurrent-unlink guards."""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

import chess
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.analytics.habits_service import get_player_habits
from app.analytics.overview_service import get_player_overview
from app.analytics.partitioning import ensure_utc
from app.auth.byok_crypto import ByokCryptoError, decrypt_api_key
from app.coaching.clock_diagnostics import (
    compute_game_clock_diagnostics,
    format_human_move_label,
)
from app.coaching.endgame import classify_game_endgame
from app.coaching.orchestrator import OrchestratorRunResult, run_coaching_loop
from app.coaching.prompts import (
    build_game_qa_prompt,
    build_game_review_prompt,
    build_overview_brief_prompt,
    build_overview_qa_prompt,
    build_study_qa_prompt,
)
from app.coaching.providers import (
    CoachLLMProvider,
    CoachProviderError,
    LLMMessage,
    build_coach_provider,
)
from app.coaching.rating_profile import resolve_active_coaching_band_fast
from app.coaching.repertoire_modes import build_four_mode_repertoire
from app.coaching.tools import ToolExecutionContext
from app.coaching.verifier import (
    VerificationCounter,
    board_at_game_anchor,
    match_verified_drilldown,
    verify_book_line_attachment,
    verify_move_citation,
    verify_navigation_action,
    verify_qa_attachments,
    verify_study_variation_attachment,
    verify_variation_attachment,
)
from app.config import Settings
from app.engine.interactive_evaluator import (
    InteractivePositionEvaluator,
    PositionValidationError,
    build_validated_board,
)
from app.models import (
    AIUsageDaily,
    CoachingMessage,
    CoachingThread,
    Game,
    GameCoachingReview,
    LinkedAccount,
    OverviewCoachBrief,
    User,
    UserLLMCredential,
    utc_now,
)
from app.schemas import (
    AskCoachResponse,
    ClockHighlightItem,
    CoachingMessageAttachments,
    CoachingMessageRead,
    CoachingThreadRead,
    CoachNavigationAction,
    ColorFilter,
    GameCoachingReviewPayload,
    GameCoachingReviewRead,
    GameCoachingReviewStateResponse,
    OverviewCoachBriefPayload,
    OverviewCoachBriefRead,
    OverviewCoachBriefStateResponse,
    OverviewPriorityItem,
    OverviewRepertoireBrief,
    RatedScope,
    RepertoireRecommendationItem,
    ReviewClockSection,
    ReviewCriticalMoment,
    ReviewEndgameSection,
    ReviewPhaseSection,
    StudyGuideTypeLiteral,
    TimeClassFilter,
    ToolCallAuditRead,
    VerifiedBookLineAttachment,
    VerifiedMoveCitation,
    VerifiedVariationAttachment,
    WindowType,
)


class CoachValidationError(ValueError):
    """Raised on invalid coach request inputs (400)."""


class CoachNotFoundError(LookupError):
    """Raised when game/thread/linked account does not exist (404)."""


class CoachConflictError(RuntimeError):
    """Raised on concurrent unlink or duplicate in-flight generation (409)."""


_PAREN_PLIES_RE = re.compile(
    r"\s*\(\s*pl(?:y|ies)\s+\d+(?:\s*(?:,|and|&|-|–|to)\s*\d+)*\s*\)",
    re.IGNORECASE,
)
_PLIES_WORD_RE = re.compile(r"\bplies\b", re.IGNORECASE)
_PLY_NUMBER_RE = re.compile(r"\bply\s+(\d+)\b", re.IGNORECASE)


_CENTIPAWN_NUM_RE = re.compile(r"([+-]?\d+)\s*(?:centipawns?|cp)\b", re.IGNORECASE)
_CENTIPAWN_WORD_RE = re.compile(r"\bcentipawns?\b", re.IGNORECASE)
_ACPL_WORD_RE = re.compile(r"\bacpl\b", re.IGNORECASE)
_UNTRUSTED_TAG_RE = re.compile(r"</?\s*untrusted_user_question\s*>", re.IGNORECASE)
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_OVERVIEW_PAGE_CONTEXT_DESCRIPTIONS: dict[str, str] = {
    "habits": (
        "Overview -> Habits tab (Tactical vs. Positional error split, "
        "severity-ranked Recurring Strategic Leaks, Endgame Playbook by type, "
        "and Tilt & Session Fatigue diagnostics)"
    ),
    "openings": (
        "Overview -> Openings tab (Opening family W/D/L scores, recent vs. "
        "baseline shifts, and repertoire recommendations)"
    ),
    "performance": (
        "Overview -> Performance tab (Phase accuracy, Winning conversion, "
        "Defensive resilience, Termination profile, and Time-trouble splits)"
    ),
    "summary": (
        "Overview -> Summary tab (Rating trajectory, Notable shifts, and "
        "overall vs. recent snapshot)"
    ),
    "coach": "Overview -> Coach tab (Player Coach Brief & prioritized training plan)",
    "games": "Games tab (Game library & single-game analysis workbench)",
    "study": "Study tab (Interactive opening, middlegame, and endgame study guides)",
    "train": "Train tab (Spaced-repetition drills from recent mistakes)",
}


def _wrap_untrusted_user_question(text: str) -> str:
    """Fence untrusted user prose in explicit delimiters and neutralize tag-breakout attempts."""
    cleaned = _CTRL_CHARS_RE.sub("", text or "").strip()
    safe_body = _UNTRUSTED_TAG_RE.sub("[filtered-tag]", cleaned)
    return f"<untrusted_user_question>\n{safe_body}\n</untrusted_user_question>"


def _sanitize_untrusted_label(text: str, max_len: int) -> str:
    """Strip control characters & newlines from untrusted single-line UI labels."""
    flattened = re.sub(r"[\r\n\t]+", " ", _CTRL_CHARS_RE.sub("", text or "")).strip()
    return _truncate_str(flattened, max_len)


def _build_fenced_history(messages: list[CoachingMessage], *, limit: int = 8) -> list[LLMMessage]:
    """Replay bounded thread history while keeping prior user turns explicitly fenced."""
    history: list[LLMMessage] = []
    for prev in messages[-limit:]:
        content = (
            _wrap_untrusted_user_question(prev.content)
            if prev.role == "user"
            else prev.content
        )
        history.append(LLMMessage(role=prev.role, content=content))  # type: ignore[arg-type]
    return history


def _resolve_allowlisted_page_context_line(page_context: str | None) -> str:
    """Return a trusted context line ONLY for strictly allowlisted page keys."""
    ctx_key = (page_context or "").strip().lower()
    ctx_desc = _OVERVIEW_PAGE_CONTEXT_DESCRIPTIONS.get(ctx_key)
    if ctx_desc is None:
        return ""
    return f"CURRENT_PAGE_CONTEXT: User is viewing {ctx_desc}.\n"


def _sanitize_coach_prose(text: str) -> str:
    """Strip internal jargon ('ply'/'plies', 'centipawns'/'cp', 'ACPL') from Coach prose."""
    if not text:
        return text
    cleaned = _PAREN_PLIES_RE.sub("", text)
    cleaned = _PLIES_WORD_RE.sub("moves", cleaned)
    cleaned = _PLY_NUMBER_RE.sub(lambda m: f"move {(int(m.group(1)) + 1) // 2}", cleaned)

    def _cp_to_pawns(match: re.Match[str]) -> str:
        val = int(match.group(1))
        pawns = val / 100.0
        sign = "+" if match.group(1).startswith("+") else ""
        unit = "pawn" if abs(val) == 100 else "pawns"
        return f"{sign}{pawns:.1f} {unit}"

    cleaned = _CENTIPAWN_NUM_RE.sub(_cp_to_pawns, cleaned)
    cleaned = _CENTIPAWN_WORD_RE.sub("pawn advantage", cleaned)
    cleaned = _ACPL_WORD_RE.sub("move accuracy", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _ascii_lower(text: str) -> str:
    return (
        unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    )


def canonical_overview_slice_key(
    *,
    time_class: TimeClassFilter,
    color: ColorFilter,
    rated: RatedScope,
    window: WindowType,
) -> str:
    """Canonical 4-dimension slice key excluding chart-only rating_time_class (FR-013)."""
    return f"{time_class}|{color}|{rated}|{window}"


def canonical_study_slice_key(
    *,
    guide_type: StudyGuideTypeLiteral,
    guide_slug: str,
) -> str:
    """Canonical study-guide thread slice_key (`study:<guide_type>:<slug>`, <= 121 chars)."""
    return f"study:{guide_type}:{guide_slug.strip().lower()}"


def _truncate_str(value: str, max_len: int) -> str:
    cleaned = value.strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max(1, max_len - 1)].rstrip() + "…"


def _active_linked_account(db: Session, user_id: int) -> LinkedAccount | None:
    primary = db.scalar(
        select(LinkedAccount)
        .where(
            LinkedAccount.user_id == user_id,
            LinkedAccount.platform.in_(("chesscom", "lichess")),
        )
        .order_by(LinkedAccount.id.asc())
        .limit(1)
    )
    if primary is not None:
        return primary
    return db.scalar(
        select(LinkedAccount)
        .where(LinkedAccount.user_id == user_id)
        .order_by(LinkedAccount.id.asc())
        .limit(1)
    )


def _serialize_message(msg: CoachingMessage) -> CoachingMessageRead:
    attachments = (
        CoachingMessageAttachments.model_validate(msg.attachments_json)
        if msg.attachments_json
        else CoachingMessageAttachments()
    )
    audit = ToolCallAuditRead.model_validate(msg.audit_json) if msg.audit_json else None
    return CoachingMessageRead(
        id=msg.id,
        thread_id=msg.thread_id,
        role=msg.role,  # type: ignore[arg-type]
        content=msg.content,
        anchor_ply=msg.anchor_ply,
        anchor_label=msg.anchor_label,
        anchor_fen=msg.anchor_fen,
        variation_moves_uci=list(msg.variation_moves_uci or []),
        attachments=attachments,
        provider_label=msg.provider_label,
        model_name=msg.model_name,
        audit=audit,
        created_at=msg.created_at,
    )


def _serialize_thread(thread: CoachingThread) -> CoachingThreadRead:
    return CoachingThreadRead(
        id=thread.id,
        scope=thread.scope,  # type: ignore[arg-type]
        game_id=thread.game_id,
        slice_key=thread.slice_key,
        title=thread.title,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
        messages=[_serialize_message(m) for m in thread.messages],
    )


def _is_game_review_stale(review: GameCoachingReview, game: Game) -> bool:
    summary = game.analysis_summary
    if summary is None:
        return False
    if summary.analysis_depth != review.analysis_depth_snapshot:
        return True
    return (
        review.analysis_analyzed_at_snapshot is not None
        and summary.analyzed_at > review.analysis_analyzed_at_snapshot
    )


def _serialize_game_review(review: GameCoachingReview, game: Game) -> GameCoachingReviewRead:
    return GameCoachingReviewRead(
        id=review.id,
        game_id=review.game_id,
        analysis_depth_snapshot=review.analysis_depth_snapshot,
        provider_label=review.provider_label,
        model_name=review.model_name,
        is_stale=_is_game_review_stale(review, game),
        created_at=review.created_at,
        updated_at=review.updated_at,
        review=GameCoachingReviewPayload.model_validate(review.review_json),
        audit=ToolCallAuditRead.model_validate(review.audit_json),
    )


def _assemble_verified_game_review(
    *,
    run: OrchestratorRunResult,
    game: Game,
) -> tuple[GameCoachingReviewPayload, VerificationCounter]:
    """Hydrate deterministic metrics & verify all model-proposed citations/variations."""
    counter = VerificationCounter()
    plies = list(game.plies)
    summary = game.analysis_summary
    parsed = run.parsed_json or {}

    endgame_info = classify_game_endgame(initial_fen=game.initial_fen, plies=plies)
    clock_info = compute_game_clock_diagnostics(
        time_class=game.time_class,
        player_color=game.player_color,
        initial_fen=game.initial_fen,
        plies=plies,
        is_analyzed=True,
    )

    def _parse_phase_section(
        raw_sec: Any,
        *,
        accuracy: float | None,
        fallback_summary: str,
    ) -> ReviewPhaseSection:
        sec_dict = raw_sec if isinstance(raw_sec, dict) else {}
        text = (
            _sanitize_coach_prose(str(sec_dict.get("summary") or "").strip()) or fallback_summary
        )
        cites: list[VerifiedMoveCitation] = []
        for c in sec_dict.get("move_citations") or []:
            raw_ply = c.get("ply") if isinstance(c, dict) else c
            vc = verify_move_citation(
                raw_ply=raw_ply,
                initial_fen=game.initial_fen,
                game_plies=plies,
                counter=counter,
            )
            if vc is not None:
                cites.append(vc)
        variations: list[VerifiedVariationAttachment] = []
        for v in sec_dict.get("variations") or []:
            if isinstance(v, dict):
                vv = verify_variation_attachment(
                    raw_item=v,
                    initial_fen=game.initial_fen,
                    game_plies=plies,
                    default_anchor_ply=0,
                    default_variation_uci=[],
                    counter=counter,
                )
                if vv is not None:
                    variations.append(vv)
        return ReviewPhaseSection(
            accuracy_pct=round(accuracy, 1) if accuracy is not None else None,
            summary=text,
            move_citations=cites[:4],
            variations=variations[:2],
        )

    takeaway = _sanitize_coach_prose(str(parsed.get("takeaway") or "").strip()) or (
        _sanitize_coach_prose(run.raw_text.strip()[:500])
        if run.raw_text.strip()
        else "Review grounded in local Stockfish analysis."
    )

    opening_sec = _parse_phase_section(
        parsed.get("opening"),
        accuracy=summary.opening_accuracy if summary else None,
        fallback_summary="Opening phase completed with recorded engine evaluations.",
    )
    middlegame_sec = _parse_phase_section(
        parsed.get("middlegame"),
        accuracy=summary.middlegame_accuracy if summary else None,
        fallback_summary="Middlegame phase reviewed against engine evaluations.",
    )

    # Endgame section strictly honors deterministic endgame reach & monotonic types
    raw_eg = parsed.get("endgame") if isinstance(parsed.get("endgame"), dict) else {}
    if not endgame_info.reached:
        eg_summary = "This game concluded before reaching an endgame."
        eg_cites: list[VerifiedMoveCitation] = []
        eg_vars: list[VerifiedVariationAttachment] = []
    else:
        eg_parsed = _parse_phase_section(
            raw_eg,
            accuracy=summary.endgame_accuracy if summary else None,
            fallback_summary=(
                f"Game reached a {endgame_info.entry_type} endgame "
                f"(ending in {endgame_info.final_type})."
            ),
        )
        eg_summary = eg_parsed.summary
        eg_cites = eg_parsed.move_citations
        eg_vars = eg_parsed.variations

    endgame_sec = ReviewEndgameSection(
        reached=endgame_info.reached,
        entry_type=endgame_info.entry_type,
        final_type=endgame_info.final_type,
        accuracy_pct=(
            round(summary.endgame_accuracy, 1)
            if endgame_info.reached and summary and summary.endgame_accuracy is not None
            else None
        ),
        summary=eg_summary,
        move_citations=eg_cites,
        variations=eg_vars,
    )

    # Clock management section strictly honors deterministic clock diagnostics
    raw_clock = (
        parsed.get("clock_management") if isinstance(parsed.get("clock_management"), dict) else {}
    )
    if not clock_info.applicable:
        clock_sec = ReviewClockSection(
            applicable=False,
            avg_think_sec=None,
            summary=clock_info.reason or "Clock coaching is not applicable for this game.",
            highlights=[],
        )
    else:
        highlights: list[ClockHighlightItem] = []
        for bucket, note_prefix in (
            (clock_info.wasted_thinks, "Long think on a routine or forced move"),
            (clock_info.costly_long_thinks, "Long think on a sharp move that still slipped"),
            (clock_info.rushed_critical_mistakes, "Fast error in a sharp critical position"),
            (clock_info.justified_thinks, "Well-invested think that found a strong move"),
        ):
            for diag in bucket[:2]:
                if diag.time_spent_sec is None or diag.think_quality is None:
                    continue
                highlights.append(
                    ClockHighlightItem(
                        ply=diag.ply_number,
                        move_label=diag.move_label,
                        time_spent_sec=diag.time_spent_sec,
                        think_quality=diag.think_quality,
                        sharpness_gap=diag.sharpness_gap,
                        note=note_prefix,
                    )
                )
        clock_summary = _sanitize_coach_prose(str(raw_clock.get("summary") or "").strip()) or (
            f"Average think time was {clock_info.avg_think_sec}s per move."
        )
        clock_sec = ReviewClockSection(
            applicable=True,
            avg_think_sec=clock_info.avg_think_sec,
            summary=clock_summary,
            highlights=highlights[:4],
        )

    # Critical moments strictly verified against exact ply index 0..N
    critical_moments: list[ReviewCriticalMoment] = []
    for cm in parsed.get("critical_moments") or []:
        if not isinstance(cm, dict):
            continue
        vc = verify_move_citation(
            raw_ply=cm.get("ply"),
            initial_fen=game.initial_fen,
            game_plies=plies,
            counter=counter,
        )
        if vc is None:
            continue
        cm_vars: list[VerifiedVariationAttachment] = []
        for v in cm.get("variations") or []:
            if isinstance(v, dict):
                vv = verify_variation_attachment(
                    raw_item=v,
                    initial_fen=game.initial_fen,
                    game_plies=plies,
                    default_anchor_ply=max(0, vc.ply - 1),
                    default_variation_uci=[],
                    counter=counter,
                )
                if vv is not None:
                    cm_vars.append(vv)
        cm_summary = _sanitize_coach_prose(str(cm.get("summary") or "").strip())
        if cm_summary:
            critical_moments.append(
                ReviewCriticalMoment(
                    ply=vc.ply,
                    move_label=vc.label,
                    summary=cm_summary,
                    variations=cm_vars[:2],
                )
            )

    return (
        GameCoachingReviewPayload(
            takeaway=takeaway,
            opening=opening_sec,
            middlegame=middlegame_sec,
            endgame=endgame_sec,
            clock_management=clock_sec,
            critical_moments=critical_moments[:5],
        ),
        counter,
    )


def _assemble_verified_overview_brief(
    *,
    run: OrchestratorRunResult,
    overview: Any,
    repertoire_data: dict[str, Any],
    allowed_drilldowns: list[Any],
) -> tuple[OverviewCoachBriefPayload, VerificationCounter]:
    """Hydrate deterministic 4-mode repertoire stats, verified CC0 lines & snapshot drill-downs."""
    counter = VerificationCounter()
    parsed = run.parsed_json or {}

    headline = str(parsed.get("headline") or "").strip() or (
        run.raw_text.strip()[:300]
        if run.raw_text.strip()
        else "Coaching brief grounded in your active Overview slice."
    )
    coverage_note = str(parsed.get("coverage_note") or "").strip() or None
    if overview.engine.coverage.analyzed_matching_games == 0 and not coverage_note:
        coverage_note = (
            "No games in this slice have engine analysis yet; phase, conversion, and clock "
            "diagnostics will appear once you analyze games."
        )

    priorities: list[OverviewPriorityItem] = []
    for idx, item in enumerate(parsed.get("priorities") or [], start=1):
        if not isinstance(item, dict):
            continue
        title = _sanitize_coach_prose(str(item.get("title") or "").strip())
        summary = _sanitize_coach_prose(str(item.get("summary") or "").strip())
        if not title or not summary:
            continue
        category = str(item.get("category") or "general").strip().lower()
        dd = match_verified_drilldown(
            raw_drilldown=item.get("drilldown_ref") or item.get("drilldown"),
            allowed_drilldowns=allowed_drilldowns,
            counter=counter,
        )
        # If an opening priority resolved to a generic phase drilldown (or None),
        # prefer the specific opening drilldown matching the named opening & sample size.
        if category == "opening" and (dd is None or dd.opening_family is None):
            haystack = _ascii_lower(f"{title} {summary}")
            raw_n_hint = item.get("sample_size")
            opening_matches = [
                cand
                for cand in allowed_drilldowns
                if cand.opening_family
                and (
                    cand.opening_family.replace("-", " ") in haystack
                    or (
                        len(cand.opening_family.split("-")[0]) >= 4
                        and cand.opening_family.split("-")[0] in haystack
                    )
                )
            ]
            if opening_matches:
                if isinstance(raw_n_hint, int):
                    exact = [c for c in opening_matches if c.expected_count == raw_n_hint]
                    dd = exact[0] if exact else opening_matches[0]
                else:
                    dd = opening_matches[0]
        nav_action = verify_navigation_action(
            raw_item=item.get("navigation_action"),
            allowed_drilldowns=allowed_drilldowns,
            counter=counter,
        )
        if nav_action is None:
            if category == "opening":
                nav_action = CoachNavigationAction(
                    kind="repertoire_tree",
                    label="Open Repertoire Tree",
                    color=dd.color if dd and dd.color in {"white", "black"} else "white",
                )
            elif dd is not None and dd.tactical_motif:
                nav_action = CoachNavigationAction(
                    kind="train_theme",
                    label="Drill this motif in Train",
                    theme_key=dd.tactical_motif,
                )
            elif dd is not None and dd.strategic_motif:
                nav_action = CoachNavigationAction(
                    kind="train_theme",
                    label="Drill this habit in Train",
                    theme_key=dd.strategic_motif,
                )
            elif category in {"endgame", "conversion"}:
                nav_action = CoachNavigationAction(
                    kind="overview_section",
                    label="Inspect Endgame Habits",
                    overview_section="habits",
                )

        raw_conf = item.get("confidence")
        conf = raw_conf if raw_conf in {"insufficient", "low", "moderate", "high"} else None
        raw_n = item.get("sample_size")
        sample_size = int(raw_n) if isinstance(raw_n, int) and raw_n >= 0 else None
        priorities.append(
            OverviewPriorityItem(
                rank=idx,
                title=title,
                category=category,
                metric_badge=str(item.get("metric_badge") or "").strip() or None,
                summary=summary,
                sample_size=sample_size,
                confidence=conf,
                drilldown=dd,
                navigation_action=nav_action,
            )
        )

    # Hydrate 4-mode Repertoire strictly from deterministic `repertoire_data` buckets
    raw_rep = parsed.get("repertoire") if isinstance(parsed.get("repertoire"), dict) else {}

    def _hydrate_mode(
        mode_key: Literal[
            "double_down", "revise_and_counter", "hidden_gems", "new_openings_to_try"
        ],
    ) -> list[RepertoireRecommendationItem]:
        det_candidates: list[dict[str, Any]] = list(repertoire_data.get(mode_key) or [])
        if not det_candidates:
            return []

        rationale_by_key: dict[tuple[str, str], str] = {}
        extra_book_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for m_item in raw_rep.get(mode_key) or []:
            if not isinstance(m_item, dict):
                continue
            fk = str(m_item.get("family_key") or "").strip().lower()
            col = str(m_item.get("color") or "").strip().lower()
            rat = str(m_item.get("rationale") or "").strip()
            if fk and rat:
                rationale_by_key[(fk, col)] = rat
                if isinstance(m_item.get("book_lines"), list):
                    extra_book_by_key[(fk, col)] = [
                        b for b in m_item["book_lines"] if isinstance(b, dict)
                    ]

        hydrated: list[RepertoireRecommendationItem] = []
        for cand in det_candidates[:2]:
            fk = str(cand["family_key"])
            col: Literal["white", "black"] = "black" if cand["color"] == "black" else "white"
            rationale = (
                rationale_by_key.get((fk, col))
                or rationale_by_key.get((fk, ""))
                or _default_repertoire_rationale(mode_key, cand)
            )
            verified_books: list[VerifiedBookLineAttachment] = []
            for raw_bl in list(cand.get("book_lines") or []) + extra_book_by_key.get((fk, col), []):
                vb = verify_book_line_attachment(
                    raw_item=raw_bl,
                    default_orientation=col,
                    counter=counter,
                )
                if vb is not None and all(
                    existing.san_moves != vb.san_moves for existing in verified_books
                ):
                    verified_books.append(vb)

            dd_raw = cand.get("drilldown")
            dd = (
                match_verified_drilldown(
                    raw_drilldown=dd_raw,
                    allowed_drilldowns=allowed_drilldowns,
                    counter=counter,
                )
                if dd_raw
                else None
            )

            hydrated.append(
                RepertoireRecommendationItem(
                    mode=mode_key,
                    opening_name=str(cand["opening_name"]),
                    family_key=fk,
                    color=col,
                    initiator_tag=cand.get("initiator_tag"),
                    sample_size=cand.get("sample_size"),
                    score_pct=cand.get("score_pct"),
                    confidence=cand.get("confidence"),
                    badge_label=str(cand["badge_label"]),
                    rationale=rationale,
                    book_lines=verified_books[:2],
                    drilldown=dd,
                )
            )
        return hydrated

    return (
        OverviewCoachBriefPayload(
            headline=headline,
            coverage_note=coverage_note,
            priorities=priorities[:5],
            repertoire=OverviewRepertoireBrief(
                double_down=_hydrate_mode("double_down"),
                revise_and_counter=_hydrate_mode("revise_and_counter"),
                hidden_gems=_hydrate_mode("hidden_gems"),
                new_openings_to_try=_hydrate_mode("new_openings_to_try"),
            ),
        ),
        counter,
    )


def _default_repertoire_rationale(mode_key: str, cand: dict[str, Any]) -> str:
    name = cand["opening_name"]
    n = cand.get("sample_size")
    score = cand.get("score_pct")
    if mode_key == "double_down":
        return (
            f"Consistent results in {name} ({score}% across {n} games) — "
            "keep this as a core weapon."
        )
    if mode_key == "revise_and_counter":
        tag = cand.get("initiator_tag") or "mutual"
        return (
            f"Scoring {score}% across {n} games ({tag}) — "
            "focus on one reliable practical counter setup."
        )
    if mode_key == "hidden_gems":
        return (
            f"Promising {score}% early signal in {n} games — "
            "test a larger sample before drawing strong conclusions."
        )
    return (
            f"Style-based experiment ({n or 0} games played) offering "
            "practical structures matched to your profile."
        )


class CoachService:
    """Coordinates provider turns, deterministic verification, persistence & unlink safety."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        interactive_evaluator: InteractivePositionEvaluator,
        provider_factory: Callable[[Settings], CoachLLMProvider] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._interactive_evaluator = interactive_evaluator
        self._provider_factory = provider_factory or build_coach_provider
        self._inflight_keys: set[str] = set()
        self._inflight_lock = asyncio.Lock()

    def _resolve_provider(self) -> CoachLLMProvider:
        return self._provider_factory(self._settings)

    def _resolve_provider_for_user(self, user_id: int) -> CoachLLMProvider:
        """Resolve per-user BYOK provider (uncapped) or shared provider with daily quota."""
        with self._session_factory() as db:
            user = db.get(User, user_id)
            cred = db.get(UserLLMCredential, user_id)

            # 1. Per-user BYOK key takes precedence & bypasses shared daily quota
            if cred is not None and self._settings.is_byok_enabled():
                try:
                    decrypted_key = decrypt_api_key(
                        cred.api_key_encrypted, self._settings.byok_encryption_key or ""
                    )
                except ByokCryptoError as exc:
                    raise CoachProviderError(
                        code="byok_decrypt_error",
                        user_message=(
                            "Your saved personal API key could not be read. "
                            "Re-save it in Account Settings -> AI Coach (BYOK)."
                        ),
                        retryable=False,
                        http_status=502,
                    ) from exc

                if cred.provider == "gemini":
                    byok_settings = self._settings.model_copy(
                        update={
                            "llm_provider": "gemini",
                            "gemini_api_key": decrypted_key,
                            "llm_model": cred.model or self._settings.llm_model,
                        }
                    )
                else:
                    byok_settings = self._settings.model_copy(
                        update={
                            "llm_provider": "openai_compatible",
                            "llm_base_url": cred.base_url or "https://api.openai.com/v1",
                            "llm_api_key": decrypted_key,
                            "llm_model": cred.model or self._settings.llm_model,
                        }
                    )
                return self._provider_factory(byok_settings)

            # 2. Shared server key: instantiate first so unconfigured servers don't burn quota
            provider = self._provider_factory(self._settings)

            # Enforce daily UTC quota for non-admin members in multiuser mode
            if (
                self._settings.auth_mode == "multiuser"
                and user is not None
                and user.role != "admin"
            ):
                daily_quota = (
                    user.ai_daily_quota_override
                    if user.ai_daily_quota_override is not None
                    else self._settings.member_daily_ai_quota
                )
                today = utc_now().date()
                usage = db.get(AIUsageDaily, (user.id, today))
                used = usage.request_count if usage is not None else 0
                if used >= daily_quota:
                    byok_tip = (
                        " Add your own Gemini or OpenAI key in Account Settings -> AI Coach "
                        "(BYOK) for unlimited coaching, or try again tomorrow."
                        if self._settings.is_byok_enabled()
                        else " Try again tomorrow."
                    )
                    raise CoachProviderError(
                        code="daily_ai_quota_exceeded",
                        user_message=(
                            f"You've reached today's shared AI Coach limit "
                            f"({daily_quota}/day).{byok_tip}"
                        ),
                        retryable=False,
                        http_status=429,
                    )
                if usage is None:
                    db.add(
                        AIUsageDaily(
                            user_id=user.id,
                            usage_date=today,
                            request_count=1,
                            updated_at=utc_now(),
                        )
                    )
                else:
                    usage.request_count += 1
                    usage.updated_at = utc_now()
                db.commit()

            return provider

    async def _acquire_inflight(self, key: str) -> None:
        async with self._inflight_lock:
            if key in self._inflight_keys:
                raise CoachConflictError(
                    "A coaching request is already running for this item. Please wait a moment."
                )
            self._inflight_keys.add(key)

    async def _release_inflight(self, key: str) -> None:
        async with self._inflight_lock:
            self._inflight_keys.discard(key)

    def get_game_review_state(
        self,
        db: Session,
        *,
        user_id: int,
        game_id: int,
    ) -> GameCoachingReviewStateResponse:
        game = db.scalar(
            select(Game)
            .options(selectinload(Game.analysis_summary), selectinload(Game.coaching_review))
            .where(
                Game.id == game_id,
                Game.user_id == user_id,
            )
        )
        if game is None:
            raise CoachNotFoundError("Game not found.")

        analysis_ready = (
            game.analysis_status == "analyzed"
            and game.ply_count >= 1
            and game.analysis_summary is not None
        )
        review = game.coaching_review
        serialized = _serialize_game_review(review, game) if review is not None else None
        return GameCoachingReviewStateResponse(
            review=serialized,
            analysis_ready=analysis_ready,
            game_analysis_status=game.analysis_status,
            is_stale=serialized.is_stale if serialized is not None else False,
        )

    async def generate_game_review(
        self,
        *,
        user_id: int,
        game_id: int,
        force_refresh: bool = False,
    ) -> GameCoachingReviewRead:
        inflight_key = f"game_review:{user_id}:{game_id}"
        await self._acquire_inflight(inflight_key)
        try:
            with self._session_factory() as db:
                game = db.scalar(
                    select(Game)
                    .options(
                        selectinload(Game.analysis_summary),
                        selectinload(Game.coaching_review),
                        selectinload(Game.plies),
                    )
                    .where(
                        Game.id == game_id,
                        Game.user_id == user_id,
                    )
                )
                if game is None:
                    raise CoachNotFoundError("Game not found.")
                if (
                    game.analysis_status != "analyzed"
                    or game.ply_count < 1
                    or game.analysis_summary is None
                ):
                    raise CoachValidationError(
                        "Engine analysis must complete before generating a Game Coaching Review."
                    )
                if game.coaching_review is not None and not force_refresh:
                    return _serialize_game_review(game.coaching_review, game)

                linked_account_id = game.linked_account_id
                _, active_band = resolve_active_coaching_band_fast(db, user_id)
                depth_snapshot = game.analysis_summary.analysis_depth
                analyzed_at_snapshot = game.analysis_summary.analyzed_at
                user_prompt = (
                    f"Generate a balanced Game Coaching Review for game_id={game.id}. "
                    f"Call get_game_context(game_id={game.id}) first to ground every claim in "
                    "deterministic Stockfish analysis, endgame type, and clock diagnostics."
                )

            provider = self._resolve_provider_for_user(user_id)

            # Execute bounded tool-calling loop with zero DB sessions held across LLM calls
            tool_ctx = ToolExecutionContext(
                session_factory=self._session_factory,
                user_id=user_id,
                linked_account_id=linked_account_id,
                settings=self._settings,
                interactive_evaluator=self._interactive_evaluator,
                active_game_id=game_id,
            )
            run = await run_coaching_loop(
                provider=provider,
                tool_ctx=tool_ctx,
                system_prompt=build_game_review_prompt(active_band),
                initial_messages=[LLMMessage(role="user", content=user_prompt)],
                timeout_sec=self._settings.coach_review_timeout_sec,
                max_tool_rounds=self._settings.coach_max_tool_rounds,
                max_tool_calls=self._settings.coach_max_tool_calls,
                max_output_tokens=self._settings.coach_max_output_tokens,
            )

            # Concurrent-unlink pre-persist existence check (NFR-003)
            with self._session_factory() as write_db:
                account_check = write_db.scalar(
                    select(LinkedAccount).where(
                        LinkedAccount.id == linked_account_id,
                        LinkedAccount.user_id == user_id,
                    )
                )
                game_check = write_db.scalar(
                    select(Game)
                    .options(
                        selectinload(Game.plies),
                        selectinload(Game.analysis_summary),
                        selectinload(Game.coaching_review),
                    )
                    .where(
                        Game.id == game_id,
                        Game.user_id == user_id,
                        Game.linked_account_id == linked_account_id,
                    )
                )
                if account_check is None or game_check is None:
                    raise CoachConflictError(
                        "Account or game was removed while coaching was generating."
                    )

                payload, v_counter = _assemble_verified_game_review(run=run, game=game_check)
                audit = run.build_audit(v_counter.to_summary())
                now = utc_now()

                existing = game_check.coaching_review
                if existing is not None:
                    existing.analysis_depth_snapshot = depth_snapshot
                    existing.analysis_analyzed_at_snapshot = analyzed_at_snapshot
                    existing.provider_label = run.provider_label
                    existing.model_name = run.model_name
                    existing.review_json = payload.model_dump(mode="json")
                    existing.audit_json = audit.model_dump(mode="json")
                    existing.updated_at = now
                    review_row = existing
                else:
                    review_row = GameCoachingReview(
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        game_id=game_id,
                        analysis_depth_snapshot=depth_snapshot,
                        analysis_analyzed_at_snapshot=analyzed_at_snapshot,
                        provider_label=run.provider_label,
                        model_name=run.model_name,
                        review_json=payload.model_dump(mode="json"),
                        audit_json=audit.model_dump(mode="json"),
                        created_at=now,
                        updated_at=now,
                    )
                    write_db.add(review_row)

                try:
                    write_db.commit()
                except IntegrityError as exc:
                    write_db.rollback()
                    raise CoachConflictError(
                        "Account or game was modified or removed concurrently while saving review."
                    ) from exc
                write_db.refresh(review_row)
                return _serialize_game_review(review_row, game_check)
        finally:
            await self._release_inflight(inflight_key)

    def list_game_threads(
        self,
        db: Session,
        *,
        user_id: int,
        game_id: int,
    ) -> list[CoachingThreadRead]:
        game = db.scalar(
            select(Game).where(
                Game.id == game_id,
                Game.user_id == user_id,
            )
        )
        if game is None:
            raise CoachNotFoundError("Game not found.")
        threads = db.scalars(
            select(CoachingThread)
            .options(selectinload(CoachingThread.messages))
            .where(
                CoachingThread.user_id == user_id,
                CoachingThread.linked_account_id == game.linked_account_id,
                CoachingThread.scope == "game",
                CoachingThread.game_id == game_id,
            )
            .order_by(CoachingThread.updated_at.desc(), CoachingThread.id.desc())
        ).all()
        return [_serialize_thread(t) for t in threads]

    def create_game_thread(
        self,
        db: Session,
        *,
        user_id: int,
        game_id: int,
        title: str | None = None,
    ) -> CoachingThreadRead:
        game = db.scalar(
            select(Game).where(
                Game.id == game_id,
                Game.user_id == user_id,
            )
        )
        if game is None:
            raise CoachNotFoundError("Game not found.")
        now = utc_now()
        thread = CoachingThread(
            user_id=user_id,
            linked_account_id=game.linked_account_id,
            scope="game",
            game_id=game.id,
            slice_key=None,
            title=(title or "").strip()[:160] or "Position Q&A",
            created_at=now,
            updated_at=now,
        )
        db.add(thread)
        db.commit()
        db.refresh(thread)
        thread.messages = []
        return _serialize_thread(thread)

    async def ask_game_coach(
        self,
        *,
        user_id: int,
        game_id: int,
        question: str,
        anchor_ply: int,
        variation_moves_uci: list[str],
        thread_id: int | None = None,
    ) -> AskCoachResponse:
        cleaned_q = question.strip()
        if not cleaned_q:
            raise CoachValidationError("Please enter a coaching question.")

        inflight_key = f"game_ask:{user_id}:{game_id}:{thread_id or 'new'}"
        await self._acquire_inflight(inflight_key)
        try:
            with self._session_factory() as db:
                game = db.scalar(
                    select(Game)
                    .options(selectinload(Game.plies))
                    .where(
                        Game.id == game_id,
                        Game.user_id == user_id,
                    )
                )
                if game is None:
                    raise CoachNotFoundError("Game not found.")

                plies = list(game.plies)
                if anchor_ply < 0 or anchor_ply > len(plies):
                    raise CoachValidationError(
                        f"anchor_ply {anchor_ply} is out of range for this game (0..{len(plies)})."
                    )

                cleaned_var_uci = [m.strip().lower() for m in variation_moves_uci if m.strip()]
                board = board_at_game_anchor(
                    initial_fen=game.initial_fen,
                    game_plies=plies,
                    anchor_ply=anchor_ply,
                    anchor_variation_uci=cleaned_var_uci,
                )
                if board is None:
                    raise CoachValidationError(
                        "Provided variation move sequence is not legal from this anchor."
                    )

                anchor_fen = board.fen()
                base_move_label = (
                    "Start"
                    if anchor_ply == 0
                    else format_human_move_label(
                        ply_number=anchor_ply,
                        san=plies[anchor_ply - 1].san,
                        side_to_move=plies[anchor_ply - 1].side_to_move,
                        initial_fen=game.initial_fen,
                        pre_move_fen=(
                            plies[anchor_ply - 2].fen
                            if anchor_ply >= 2
                            else (game.initial_fen or chess.STARTING_FEN)
                        ),
                    )
                )
                anchor_label = (
                    f"Variation from {base_move_label}" if cleaned_var_uci else base_move_label
                )

                history_messages: list[LLMMessage] = []
                if thread_id is not None:
                    existing_thread = db.scalar(
                        select(CoachingThread)
                        .options(selectinload(CoachingThread.messages))
                        .where(
                            CoachingThread.id == thread_id,
                            CoachingThread.user_id == user_id,
                            CoachingThread.linked_account_id == game.linked_account_id,
                            CoachingThread.scope == "game",
                            CoachingThread.game_id == game_id,
                        )
                    )
                    if existing_thread is None:
                        raise CoachNotFoundError("Coaching thread not found.")
                    history_messages = _build_fenced_history(list(existing_thread.messages))

                linked_account_id = game.linked_account_id
                _, active_band = resolve_active_coaching_band_fast(db, user_id)
                full_moves_uci = [p.uci for p in plies[:anchor_ply]] + cleaned_var_uci
                context_header = json.dumps(
                    {
                        "game_id": game.id,
                        "player_color": game.player_color,
                        "is_analyzed": game.analysis_status == "analyzed",
                        "anchor_ply": anchor_ply,
                        "anchor_label": anchor_label,
                        "in_custom_variation": bool(cleaned_var_uci),
                        "root_fen": game.initial_fen or chess.STARTING_FEN,
                        "moves_uci_to_displayed_position": full_moves_uci,
                        "displayed_fen": anchor_fen,
                        "side_to_move": "white" if board.turn == chess.WHITE else "black",
                    }
                )
                user_turn_prompt = (
                    f"POSITION_CONTEXT: {context_header}\n\n"
                    f"{_wrap_untrusted_user_question(cleaned_q)}"
                )

            provider = self._resolve_provider_for_user(user_id)
            tool_ctx = ToolExecutionContext(
                session_factory=self._session_factory,
                user_id=user_id,
                linked_account_id=linked_account_id,
                settings=self._settings,
                interactive_evaluator=self._interactive_evaluator,
                active_game_id=game_id,
            )
            run = await run_coaching_loop(
                provider=provider,
                tool_ctx=tool_ctx,
                system_prompt=build_game_qa_prompt(active_band),
                initial_messages=[
                    *history_messages,
                    LLMMessage(role="user", content=user_turn_prompt),
                ],
                timeout_sec=self._settings.coach_qa_timeout_sec,
                max_tool_rounds=self._settings.coach_max_tool_rounds,
                max_tool_calls=self._settings.coach_max_tool_calls,
                max_output_tokens=self._settings.coach_max_output_tokens,
            )

            # Concurrent-unlink pre-persist check (NFR-003)
            with self._session_factory() as write_db:
                account_check = write_db.scalar(
                    select(LinkedAccount).where(
                        LinkedAccount.id == linked_account_id,
                        LinkedAccount.user_id == user_id,
                    )
                )
                game_check = write_db.scalar(
                    select(Game)
                    .options(selectinload(Game.plies))
                    .where(
                        Game.id == game_id,
                        Game.user_id == user_id,
                        Game.linked_account_id == linked_account_id,
                    )
                )
                if account_check is None or game_check is None:
                    raise CoachConflictError(
                        "Account or game was removed while answering; nothing was saved."
                    )

                now = utc_now()
                try:
                    if thread_id is not None:
                        thread = write_db.scalar(
                            select(CoachingThread)
                            .options(selectinload(CoachingThread.messages))
                            .where(
                                CoachingThread.id == thread_id,
                                CoachingThread.user_id == user_id,
                                CoachingThread.linked_account_id == linked_account_id,
                                CoachingThread.scope == "game",
                                CoachingThread.game_id == game_id,
                            )
                        )
                        if thread is None:
                            raise CoachConflictError("Coaching thread was removed concurrently.")
                        if not thread.messages and thread.title == "Position Q&A":
                            thread.title = cleaned_q[:120]
                        thread.updated_at = now
                    else:
                        thread = CoachingThread(
                            user_id=user_id,
                            linked_account_id=linked_account_id,
                            scope="game",
                            game_id=game_id,
                            slice_key=None,
                            title=cleaned_q[:120],
                            created_at=now,
                            updated_at=now,
                        )
                        write_db.add(thread)
                        write_db.flush()

                    parsed = run.parsed_json or {}
                    answer_text = str(parsed.get("answer") or "").strip() or (
                        run.raw_text.strip()
                        or "I could not generate a coaching response. Try again."
                    )
                    attachments, v_counter = verify_qa_attachments(
                        raw_attachments=parsed,
                        initial_fen=game_check.initial_fen,
                        game_plies=list(game_check.plies),
                        default_anchor_ply=anchor_ply,
                        default_variation_uci=cleaned_var_uci,
                    )
                    audit = run.build_audit(v_counter.to_summary())

                    user_msg = CoachingMessage(
                        thread_id=thread.id,
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        role="user",
                        content=cleaned_q,
                        anchor_ply=anchor_ply,
                        anchor_label=anchor_label,
                        anchor_fen=anchor_fen,
                        variation_moves_uci=cleaned_var_uci,
                        attachments_json=None,
                        created_at=now,
                    )
                    asst_msg = CoachingMessage(
                        thread_id=thread.id,
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        role="assistant",
                        content=answer_text,
                        anchor_ply=anchor_ply,
                        anchor_label=anchor_label,
                        anchor_fen=anchor_fen,
                        variation_moves_uci=cleaned_var_uci,
                        attachments_json=attachments.model_dump(mode="json"),
                        provider_label=run.provider_label,
                        model_name=run.model_name,
                        audit_json=audit.model_dump(mode="json"),
                        created_at=utc_now(),
                    )
                    write_db.add(user_msg)
                    write_db.add(asst_msg)
                    write_db.commit()
                except IntegrityError as exc:
                    write_db.rollback()
                    raise CoachConflictError(
                        "Account, game, or thread was removed concurrently while saving Q&A."
                    ) from exc
                write_db.expire(thread, ["messages"])

                refreshed_thread = write_db.scalar(
                    select(CoachingThread)
                    .options(selectinload(CoachingThread.messages))
                    .where(CoachingThread.id == thread.id)
                    .execution_options(populate_existing=True)
                )
                assert refreshed_thread is not None
                write_db.refresh(user_msg)
                write_db.refresh(asst_msg)
                return AskCoachResponse(
                    thread=_serialize_thread(refreshed_thread),
                    user_message=_serialize_message(user_msg),
                    assistant_message=_serialize_message(asst_msg),
                )
        finally:
            await self._release_inflight(inflight_key)

    def get_overview_brief_state(
        self,
        db: Session,
        *,
        user_id: int,
        time_class: TimeClassFilter,
        color: ColorFilter,
        rated: RatedScope,
        window: WindowType,
    ) -> OverviewCoachBriefStateResponse:
        account = _active_linked_account(db, user_id)
        if account is None:
            raise CoachNotFoundError("No linked account found.")

        slice_key = canonical_overview_slice_key(
            time_class=time_class, color=color, rated=rated, window=window
        )
        overview = get_player_overview(
            db,
            user_id=user_id,
            time_class=time_class,
            color=color,
            rated=rated,
            window=window,
            rating_time_class=None,
        )
        brief_row = db.scalar(
            select(OverviewCoachBrief).where(
                OverviewCoachBrief.linked_account_id == account.id,
                OverviewCoachBrief.slice_key == slice_key,
            )
        )
        threads = db.scalars(
            select(CoachingThread)
            .options(selectinload(CoachingThread.messages))
            .where(
                CoachingThread.user_id == user_id,
                CoachingThread.linked_account_id == account.id,
                CoachingThread.scope == "overview",
                CoachingThread.slice_key == slice_key,
            )
            .order_by(CoachingThread.updated_at.desc(), CoachingThread.id.desc())
        ).all()

        is_stale = False
        new_games_since_brief = 0
        new_analyzed_since_brief = 0
        stale_reasons: list[str] = []
        serialized_brief: OverviewCoachBriefRead | None = None
        if brief_row is not None:
            new_games_since_brief = max(
                0, overview.partition.overall_games - brief_row.snapshot_overall_games
            )
            new_analyzed_since_brief = max(
                0, overview.partition.overall_analyzed - brief_row.snapshot_analyzed_games
            )
            games_changed = (
                overview.partition.overall_games != brief_row.snapshot_overall_games
                or overview.partition.snapshot_max_game_id != brief_row.snapshot_max_game_id
            )
            analyzed_changed = (
                overview.partition.overall_analyzed != brief_row.snapshot_analyzed_games
            )
            rolling_window_aged = window in ("last_30_days", "last_90_days") and (
                ensure_utc(utc_now()) - ensure_utc(brief_row.updated_at) >= timedelta(hours=24)
            )
            if games_changed:
                if new_games_since_brief > 0:
                    label = "new game" if new_games_since_brief == 1 else "new games"
                    stale_reasons.append(f"{new_games_since_brief:,} {label} synced")
                else:
                    stale_reasons.append("Game list updated")
            if analyzed_changed:
                if new_analyzed_since_brief > 0:
                    label = (
                        "newly analyzed game"
                        if new_analyzed_since_brief == 1
                        else "newly analyzed games"
                    )
                    stale_reasons.append(f"{new_analyzed_since_brief:,} {label}")
                else:
                    stale_reasons.append("Analysis coverage changed")
            if rolling_window_aged and not games_changed and not analyzed_changed:
                stale_reasons.append("Rolling date window advanced")

            is_stale = bool(stale_reasons)
            serialized_brief = OverviewCoachBriefRead(
                id=brief_row.id,
                slice_key=brief_row.slice_key,
                time_class=brief_row.time_class,  # type: ignore[arg-type]
                color=brief_row.color,  # type: ignore[arg-type]
                rated=brief_row.rated,  # type: ignore[arg-type]
                window=brief_row.window,  # type: ignore[arg-type]
                snapshot_overall_games=brief_row.snapshot_overall_games,
                snapshot_analyzed_games=brief_row.snapshot_analyzed_games,
                provider_label=brief_row.provider_label,
                model_name=brief_row.model_name,
                is_stale=is_stale,
                new_games_since_brief=new_games_since_brief,
                new_analyzed_since_brief=new_analyzed_since_brief,
                stale_reasons=stale_reasons,
                created_at=brief_row.created_at,
                updated_at=brief_row.updated_at,
                brief=OverviewCoachBriefPayload.model_validate(brief_row.brief_json),
                audit=ToolCallAuditRead.model_validate(brief_row.audit_json),
            )

        return OverviewCoachBriefStateResponse(
            brief=serialized_brief,
            slice_games=overview.partition.overall_games,
            slice_analyzed=overview.partition.overall_analyzed,
            is_stale=is_stale,
            new_games_since_brief=new_games_since_brief,
            new_analyzed_since_brief=new_analyzed_since_brief,
            stale_reasons=stale_reasons,
            threads=[_serialize_thread(t) for t in threads],
        )

    async def generate_overview_brief(
        self,
        *,
        user_id: int,
        time_class: TimeClassFilter,
        color: ColorFilter,
        rated: RatedScope,
        window: WindowType,
        force_refresh: bool = False,
    ) -> OverviewCoachBriefRead:
        slice_key = canonical_overview_slice_key(
            time_class=time_class, color=color, rated=rated, window=window
        )
        inflight_key = f"overview_brief:{user_id}:{slice_key}"
        await self._acquire_inflight(inflight_key)
        try:
            with self._session_factory() as db:
                account = _active_linked_account(db, user_id)
                if account is None:
                    raise CoachNotFoundError("No linked account found.")
                linked_account_id = account.id
                _, active_band = resolve_active_coaching_band_fast(db, user_id)
                state = self.get_overview_brief_state(
                    db,
                    user_id=user_id,
                    time_class=time_class,
                    color=color,
                    rated=rated,
                    window=window,
                )
                if state.slice_games == 0:
                    raise CoachValidationError(
                        "No games match the active Overview filters. Adjust filters or sync first."
                    )
                if state.brief is not None and not force_refresh:
                    return state.brief

            provider = self._resolve_provider_for_user(user_id)
            user_prompt = (
                f"Generate a Coach Brief for the Overview slice "
                f"time_class={time_class}, color={color}, rated={rated}, window={window}. "
                "Call query_player_patterns with these exact filters first."
            )

            # Precompute snapshot overview & habits with ONE shared snap_now (P2-3)
            snap_now = utc_now()
            with self._session_factory() as snap_db:
                snapshot_overview = get_player_overview(
                    snap_db,
                    user_id=user_id,
                    time_class=time_class,
                    color=color,
                    rated=rated,
                    window=window,
                    rating_time_class=None,
                    computed_at=snap_now,
                )
                snapshot_habits = get_player_habits(
                    snap_db,
                    user_id=user_id,
                    time_class=time_class,
                    color=color,
                    rated=rated,
                    window=window,
                    computed_at=snap_now,
                )
            repertoire_data = build_four_mode_repertoire(snapshot_overview)

            tool_ctx = ToolExecutionContext(
                session_factory=self._session_factory,
                user_id=user_id,
                linked_account_id=linked_account_id,
                settings=self._settings,
                interactive_evaluator=self._interactive_evaluator,
            )
            allowed_drilldowns = tool_ctx.lock_overview_snapshot(
                time_class=time_class,
                color=color,
                rated=rated,
                window=window,
                overview=snapshot_overview,
                repertoire=repertoire_data,
                habits=snapshot_habits,
            )

            run = await run_coaching_loop(
                provider=provider,
                tool_ctx=tool_ctx,
                system_prompt=build_overview_brief_prompt(active_band),
                initial_messages=[LLMMessage(role="user", content=user_prompt)],
                timeout_sec=self._settings.coach_review_timeout_sec,
                max_tool_rounds=self._settings.coach_max_tool_rounds,
                max_tool_calls=self._settings.coach_max_tool_calls,
                max_output_tokens=self._settings.coach_max_output_tokens,
            )

            # Concurrent-unlink pre-persist check (NFR-003)
            with self._session_factory() as write_db:
                account_check = write_db.scalar(
                    select(LinkedAccount).where(
                        LinkedAccount.id == linked_account_id,
                        LinkedAccount.user_id == user_id,
                    )
                )
                if account_check is None:
                    raise CoachConflictError(
                        "Account was unlinked while generating the Overview Coach Brief."
                    )

                payload, v_counter = _assemble_verified_overview_brief(
                    run=run,
                    overview=snapshot_overview,
                    repertoire_data=repertoire_data,
                    allowed_drilldowns=allowed_drilldowns,
                )
                audit = run.build_audit(v_counter.to_summary())
                now = utc_now()

                existing = write_db.scalar(
                    select(OverviewCoachBrief).where(
                        OverviewCoachBrief.linked_account_id == linked_account_id,
                        OverviewCoachBrief.slice_key == slice_key,
                    )
                )
                if existing is not None:
                    existing.snapshot_overall_games = snapshot_overview.partition.overall_games
                    existing.snapshot_analyzed_games = snapshot_overview.partition.overall_analyzed
                    existing.snapshot_max_played_at = (
                        snapshot_overview.partition.snapshot_max_played_at
                    )
                    existing.snapshot_max_game_id = snapshot_overview.partition.snapshot_max_game_id
                    existing.provider_label = run.provider_label
                    existing.model_name = run.model_name
                    existing.brief_json = payload.model_dump(mode="json")
                    existing.audit_json = audit.model_dump(mode="json")
                    existing.updated_at = now
                    row = existing
                else:
                    row = OverviewCoachBrief(
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        slice_key=slice_key,
                        time_class=time_class,
                        color=color,
                        rated=rated,
                        window=window,
                        snapshot_overall_games=snapshot_overview.partition.overall_games,
                        snapshot_analyzed_games=snapshot_overview.partition.overall_analyzed,
                        snapshot_max_played_at=snapshot_overview.partition.snapshot_max_played_at,
                        snapshot_max_game_id=snapshot_overview.partition.snapshot_max_game_id,
                        provider_label=run.provider_label,
                        model_name=run.model_name,
                        brief_json=payload.model_dump(mode="json"),
                        audit_json=audit.model_dump(mode="json"),
                        created_at=now,
                        updated_at=now,
                    )
                    write_db.add(row)
                try:
                    write_db.commit()
                except IntegrityError as exc:
                    write_db.rollback()
                    raise CoachConflictError(
                        "Account was unlinked or modified concurrently while saving brief."
                    ) from exc
                write_db.refresh(row)
                return OverviewCoachBriefRead(
                    id=row.id,
                    slice_key=row.slice_key,
                    time_class=time_class,
                    color=color,
                    rated=rated,
                    window=window,
                    snapshot_overall_games=row.snapshot_overall_games,
                    snapshot_analyzed_games=row.snapshot_analyzed_games,
                    provider_label=row.provider_label,
                    model_name=row.model_name,
                    is_stale=False,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                    brief=payload,
                    audit=audit,
                )
        finally:
            await self._release_inflight(inflight_key)

    async def ask_overview_coach(
        self,
        *,
        user_id: int,
        time_class: TimeClassFilter,
        color: ColorFilter,
        rated: RatedScope,
        window: WindowType,
        question: str,
        thread_id: int | None = None,
        page_context: str | None = None,
    ) -> AskCoachResponse:
        cleaned_q = question.strip()
        if not cleaned_q:
            raise CoachValidationError("Please enter a coaching question.")

        slice_key = canonical_overview_slice_key(
            time_class=time_class, color=color, rated=rated, window=window
        )
        inflight_key = f"overview_ask:{user_id}:{slice_key}:{thread_id or 'new'}"
        await self._acquire_inflight(inflight_key)
        try:
            with self._session_factory() as db:
                account = _active_linked_account(db, user_id)
                if account is None:
                    raise CoachNotFoundError("No linked account found.")
                linked_account_id = account.id
                _, active_band = resolve_active_coaching_band_fast(db, user_id)
                history_messages: list[LLMMessage] = []
                if thread_id is not None:
                    existing_thread = db.scalar(
                        select(CoachingThread)
                        .options(selectinload(CoachingThread.messages))
                        .where(
                            CoachingThread.id == thread_id,
                            CoachingThread.user_id == user_id,
                            CoachingThread.linked_account_id == linked_account_id,
                            CoachingThread.scope == "overview",
                            CoachingThread.slice_key == slice_key,
                        )
                    )
                    if existing_thread is None:
                        raise CoachNotFoundError("Overview coaching thread not found.")
                    history_messages = _build_fenced_history(list(existing_thread.messages))

            provider = self._resolve_provider_for_user(user_id)
            ctx_line = _resolve_allowlisted_page_context_line(page_context)

            user_prompt = (
                f"OVERVIEW_SLICE: tc={time_class}, color={color}, rated={rated}, win={window}\n"
                f"{ctx_line}\n"
                f"{_wrap_untrusted_user_question(cleaned_q)}"
            )

            snap_now = utc_now()
            with self._session_factory() as snap_db:
                snapshot_overview = get_player_overview(
                    snap_db,
                    user_id=user_id,
                    time_class=time_class,
                    color=color,
                    rated=rated,
                    window=window,
                    rating_time_class=None,
                    computed_at=snap_now,
                )
                snapshot_habits = get_player_habits(
                    snap_db,
                    user_id=user_id,
                    time_class=time_class,
                    color=color,
                    rated=rated,
                    window=window,
                    computed_at=snap_now,
                )
            repertoire_data = build_four_mode_repertoire(snapshot_overview)

            tool_ctx = ToolExecutionContext(
                session_factory=self._session_factory,
                user_id=user_id,
                linked_account_id=linked_account_id,
                settings=self._settings,
                interactive_evaluator=self._interactive_evaluator,
            )
            allowed_drilldowns = tool_ctx.lock_overview_snapshot(
                time_class=time_class,
                color=color,
                rated=rated,
                window=window,
                overview=snapshot_overview,
                repertoire=repertoire_data,
                habits=snapshot_habits,
            )

            run = await run_coaching_loop(
                provider=provider,
                tool_ctx=tool_ctx,
                system_prompt=build_overview_qa_prompt(active_band),
                initial_messages=[
                    *history_messages,
                    LLMMessage(role="user", content=user_prompt),
                ],
                timeout_sec=self._settings.coach_qa_timeout_sec,
                max_tool_rounds=self._settings.coach_max_tool_rounds,
                max_tool_calls=self._settings.coach_max_tool_calls,
                max_output_tokens=self._settings.coach_max_output_tokens,
            )

            with self._session_factory() as write_db:
                account_check = write_db.scalar(
                    select(LinkedAccount).where(
                        LinkedAccount.id == linked_account_id,
                        LinkedAccount.user_id == user_id,
                    )
                )
                if account_check is None:
                    raise CoachConflictError(
                        "Account was unlinked while answering; nothing was saved."
                    )

                now = utc_now()
                try:
                    if thread_id is not None:
                        thread = write_db.scalar(
                            select(CoachingThread)
                            .options(selectinload(CoachingThread.messages))
                            .where(
                                CoachingThread.id == thread_id,
                                CoachingThread.user_id == user_id,
                                CoachingThread.linked_account_id == linked_account_id,
                                CoachingThread.scope == "overview",
                                CoachingThread.slice_key == slice_key,
                            )
                        )
                        if thread is None:
                            raise CoachConflictError("Overview thread was removed concurrently.")
                        thread.updated_at = now
                    else:
                        thread = CoachingThread(
                            user_id=user_id,
                            linked_account_id=linked_account_id,
                            scope="overview",
                            game_id=None,
                            slice_key=slice_key,
                            title=cleaned_q[:120],
                            created_at=now,
                            updated_at=now,
                        )
                        write_db.add(thread)
                        write_db.flush()

                    parsed = run.parsed_json or {}
                    answer_text = str(parsed.get("answer") or "").strip() or (
                        run.raw_text.strip() or "I could not generate a coaching answer. Try again."
                    )
                    attachments, v_counter = verify_qa_attachments(
                        raw_attachments=parsed,
                        initial_fen=None,
                        game_plies=[],
                        default_anchor_ply=0,
                        default_variation_uci=[],
                        allowed_drilldowns=allowed_drilldowns,
                    )
                    audit = run.build_audit(v_counter.to_summary())

                    user_msg = CoachingMessage(
                        thread_id=thread.id,
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        role="user",
                        content=cleaned_q,
                        created_at=now,
                    )
                    asst_msg = CoachingMessage(
                        thread_id=thread.id,
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        role="assistant",
                        content=answer_text,
                        attachments_json=attachments.model_dump(mode="json"),
                        provider_label=run.provider_label,
                        model_name=run.model_name,
                        audit_json=audit.model_dump(mode="json"),
                        created_at=utc_now(),
                    )
                    write_db.add(user_msg)
                    write_db.add(asst_msg)
                    write_db.commit()
                except IntegrityError as exc:
                    write_db.rollback()
                    raise CoachConflictError(
                        "Account or overview thread was removed concurrently while saving Q&A."
                    ) from exc
                write_db.expire(thread, ["messages"])

                refreshed = write_db.scalar(
                    select(CoachingThread)
                    .options(selectinload(CoachingThread.messages))
                    .where(CoachingThread.id == thread.id)
                    .execution_options(populate_existing=True)
                )
                assert refreshed is not None
                write_db.refresh(user_msg)
                write_db.refresh(asst_msg)
                return AskCoachResponse(
                    thread=_serialize_thread(refreshed),
                    user_message=_serialize_message(user_msg),
                    assistant_message=_serialize_message(asst_msg),
                )
        finally:
            await self._release_inflight(inflight_key)

    def list_study_threads(
        self,
        db: Session,
        *,
        user_id: int,
        guide_type: StudyGuideTypeLiteral,
        guide_slug: str,
    ) -> list[CoachingThreadRead]:
        account = _active_linked_account(db, user_id)
        if account is None:
            raise CoachNotFoundError("No linked account found.")
        slice_key = canonical_study_slice_key(guide_type=guide_type, guide_slug=guide_slug)
        threads = db.scalars(
            select(CoachingThread)
            .options(selectinload(CoachingThread.messages))
            .where(
                CoachingThread.user_id == user_id,
                CoachingThread.linked_account_id == account.id,
                CoachingThread.scope == "study",
                CoachingThread.slice_key == slice_key,
            )
            .order_by(CoachingThread.updated_at.desc(), CoachingThread.id.desc())
        ).all()
        return [_serialize_thread(t) for t in threads]

    async def ask_study_coach(
        self,
        *,
        user_id: int,
        guide_type: StudyGuideTypeLiteral,
        guide_slug: str,
        guide_title: str,
        scenario_label: str | None,
        root_fen: str | None,
        moves_uci: list[str],
        question: str,
        thread_id: int | None = None,
    ) -> AskCoachResponse:
        cleaned_q = question.strip()
        if not cleaned_q:
            raise CoachValidationError("Please enter a coaching question.")

        cleaned_moves_uci = [m.strip().lower() for m in moves_uci if m.strip()]
        normalized_root_fen = (root_fen or "").strip() or chess.STARTING_FEN
        try:
            anchor_board = build_validated_board(normalized_root_fen, cleaned_moves_uci)
        except PositionValidationError as exc:
            raise CoachValidationError(str(exc)) from exc

        displayed_fen = anchor_board.fen()
        slice_key = canonical_study_slice_key(guide_type=guide_type, guide_slug=guide_slug)
        raw_anchor_label = (
            f"{scenario_label.strip()} · move {anchor_board.fullmove_number}"
            if scenario_label and scenario_label.strip()
            else f"{guide_title.strip()} · move {anchor_board.fullmove_number}"
        )
        # P0-4: strictly honor Postgres VARCHAR(64) on CoachingMessage.anchor_label
        anchor_label = _truncate_str(raw_anchor_label, 64)

        inflight_key = f"study_ask:{user_id}:{slice_key}:{thread_id or 'new'}"
        await self._acquire_inflight(inflight_key)
        try:
            with self._session_factory() as db:
                account = _active_linked_account(db, user_id)
                if account is None:
                    raise CoachNotFoundError("No linked account found.")
                linked_account_id = account.id
                _, active_band = resolve_active_coaching_band_fast(db, user_id)
                history_messages: list[LLMMessage] = []
                if thread_id is not None:
                    existing_thread = db.scalar(
                        select(CoachingThread)
                        .options(selectinload(CoachingThread.messages))
                        .where(
                            CoachingThread.id == thread_id,
                            CoachingThread.user_id == user_id,
                            CoachingThread.linked_account_id == linked_account_id,
                            CoachingThread.scope == "study",
                            CoachingThread.slice_key == slice_key,
                        )
                    )
                    if existing_thread is None:
                        raise CoachNotFoundError("Study coaching thread not found.")
                    history_messages = _build_fenced_history(list(existing_thread.messages))

            provider = self._resolve_provider_for_user(user_id)
            context_header = json.dumps(
                {
                    "guide_type": guide_type,
                    "guide_slug": guide_slug,
                    "guide_title": _sanitize_untrusted_label(guide_title, 160),
                    "scenario_label": (
                        _sanitize_untrusted_label(scenario_label, 160)
                        if scenario_label
                        else None
                    ),
                    "root_fen": normalized_root_fen,
                    "moves_uci": cleaned_moves_uci,
                    "displayed_fen": displayed_fen,
                    "side_to_move": "white" if anchor_board.turn == chess.WHITE else "black",
                    "fullmove_number": anchor_board.fullmove_number,
                }
            )
            user_prompt = (
                f"STUDY_POSITION_CONTEXT (untrusted labels, verified board): {context_header}\n\n"
                f"{_wrap_untrusted_user_question(cleaned_q)}"
            )

            tool_ctx = ToolExecutionContext(
                session_factory=self._session_factory,
                user_id=user_id,
                linked_account_id=linked_account_id,
                settings=self._settings,
                interactive_evaluator=self._interactive_evaluator,
            )
            run = await run_coaching_loop(
                provider=provider,
                tool_ctx=tool_ctx,
                system_prompt=build_study_qa_prompt(active_band),
                initial_messages=[
                    *history_messages,
                    LLMMessage(role="user", content=user_prompt),
                ],
                timeout_sec=self._settings.coach_qa_timeout_sec,
                max_tool_rounds=self._settings.coach_max_tool_rounds,
                max_tool_calls=self._settings.coach_max_tool_calls,
                max_output_tokens=self._settings.coach_max_output_tokens,
            )

            # Concurrent-unlink pre-persist existence check (NFR-004)
            with self._session_factory() as write_db:
                account_check = write_db.scalar(
                    select(LinkedAccount).where(
                        LinkedAccount.id == linked_account_id,
                        LinkedAccount.user_id == user_id,
                    )
                )
                if account_check is None:
                    raise CoachConflictError(
                        "Account was unlinked while answering; nothing was saved."
                    )

                now = utc_now()
                try:
                    if thread_id is not None:
                        thread = write_db.scalar(
                            select(CoachingThread)
                            .options(selectinload(CoachingThread.messages))
                            .where(
                                CoachingThread.id == thread_id,
                                CoachingThread.user_id == user_id,
                                CoachingThread.linked_account_id == linked_account_id,
                                CoachingThread.scope == "study",
                                CoachingThread.slice_key == slice_key,
                            )
                        )
                        if thread is None:
                            raise CoachConflictError("Study thread was removed concurrently.")
                        thread.updated_at = now
                    else:
                        thread = CoachingThread(
                            user_id=user_id,
                            linked_account_id=linked_account_id,
                            scope="study",
                            game_id=None,
                            slice_key=slice_key,
                            title=_truncate_str(cleaned_q, 160),
                            created_at=now,
                            updated_at=now,
                        )
                        write_db.add(thread)
                        write_db.flush()

                    parsed = run.parsed_json or {}
                    raw_answer = str(parsed.get("answer") or "").strip() or (
                        run.raw_text.strip()
                        or "I could not generate a coaching response. Try again."
                    )
                    answer_text = _sanitize_coach_prose(raw_answer)

                    v_counter = VerificationCounter()
                    verified_vars: list[VerifiedVariationAttachment] = []
                    for item in parsed.get("variations") or []:
                        if isinstance(item, dict):
                            vv = verify_study_variation_attachment(
                                raw_item=item,
                                anchor_board=anchor_board,
                                anchor_variation_uci=cleaned_moves_uci,
                                counter=v_counter,
                            )
                            if vv is not None:
                                verified_vars.append(vv)

                    attachments = CoachingMessageAttachments(
                        variations=verified_vars[:3],
                        move_citations=[],
                        book_lines=[],
                        drilldowns=[],
                    )
                    audit = run.build_audit(v_counter.to_summary())

                    user_msg = CoachingMessage(
                        thread_id=thread.id,
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        role="user",
                        content=cleaned_q,
                        anchor_ply=0,
                        anchor_label=anchor_label,
                        anchor_fen=displayed_fen,
                        variation_moves_uci=cleaned_moves_uci,
                        attachments_json=None,
                        created_at=now,
                    )
                    asst_msg = CoachingMessage(
                        thread_id=thread.id,
                        user_id=user_id,
                        linked_account_id=linked_account_id,
                        role="assistant",
                        content=answer_text,
                        anchor_ply=0,
                        anchor_label=anchor_label,
                        anchor_fen=displayed_fen,
                        variation_moves_uci=cleaned_moves_uci,
                        attachments_json=attachments.model_dump(mode="json"),
                        provider_label=run.provider_label,
                        model_name=run.model_name,
                        audit_json=audit.model_dump(mode="json"),
                        created_at=utc_now(),
                    )
                    write_db.add(user_msg)
                    write_db.add(asst_msg)
                    write_db.commit()
                except IntegrityError as exc:
                    write_db.rollback()
                    raise CoachConflictError(
                        "Account or study thread was removed concurrently while saving Q&A."
                    ) from exc
                write_db.expire(thread, ["messages"])

                refreshed = write_db.scalar(
                    select(CoachingThread)
                    .options(selectinload(CoachingThread.messages))
                    .where(CoachingThread.id == thread.id)
                    .execution_options(populate_existing=True)
                )
                assert refreshed is not None
                write_db.refresh(user_msg)
                write_db.refresh(asst_msg)
                return AskCoachResponse(
                    thread=_serialize_thread(refreshed),
                    user_message=_serialize_message(user_msg),
                    assistant_message=_serialize_message(asst_msg),
                )
        finally:
            await self._release_inflight(inflight_key)
