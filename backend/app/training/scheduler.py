"""Pure deterministic SM-2 spaced-repetition scheduler & queue ranker (Spec 008)."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from app.analytics.partitioning import ensure_utc
from app.models import TrainingDrill

DrillOutcomeKind = Literal["solved", "playable", "hinted", "failed", "revealed"]
DrillStatusKind = Literal["new", "learning", "review", "mastered", "suspended"]

MIN_EASE_FACTOR = 1.3
MAX_EASE_FACTOR = 2.8
MAX_INTERVAL_DAYS = 90

_CLEAN_SOLVE_LADDER = (1, 4, 14)


@dataclass(frozen=True)
class ScheduleUpdate:
    status: DrillStatusKind
    interval_days: int
    ease_factor: float
    repetitions: int
    due_at: datetime
    last_result: DrillOutcomeKind
    requeue_in_session: bool
    is_clean_solve: bool


def compute_sm2_update(
    *,
    current_interval_days: int,
    current_ease_factor: float,
    current_repetitions: int,
    outcome: DrillOutcomeKind,
    now: datetime,
) -> ScheduleUpdate:
    """Compute transparent deterministic SM-2 transition (FR-006)."""
    now_utc = ensure_utc(now)
    ef = max(MIN_EASE_FACTOR, min(MAX_EASE_FACTOR, float(current_ease_factor)))
    rep = max(0, int(current_repetitions))
    iv = max(0, int(current_interval_days))

    if outcome == "solved":
        next_rep = rep + 1
        next_ef = round(min(MAX_EASE_FACTOR, ef + 0.10), 2)
        if next_rep <= len(_CLEAN_SOLVE_LADDER):
            next_iv = _CLEAN_SOLVE_LADDER[next_rep - 1]
        else:
            next_iv = min(MAX_INTERVAL_DAYS, max(30, round(iv * next_ef)))

        if next_rep == 1:
            next_status: DrillStatusKind = "learning"
        elif next_rep == 2:
            next_status = "review"
        else:
            next_status = "mastered"

        return ScheduleUpdate(
            status=next_status,
            interval_days=next_iv,
            ease_factor=next_ef,
            repetitions=next_rep,
            due_at=now_utc + timedelta(days=next_iv),
            last_result="solved",
            requeue_in_session=False,
            is_clean_solve=True,
        )

    if outcome in ("hinted", "playable"):
        next_rep = max(1, rep)
        next_ef = round(max(MIN_EASE_FACTOR, ef - 0.15), 2)
        return ScheduleUpdate(
            status="learning",
            interval_days=1,
            ease_factor=next_ef,
            repetitions=next_rep,
            due_at=now_utc + timedelta(days=1),
            last_result=outcome,
            requeue_in_session=False,
            is_clean_solve=False,
        )

    # failed or revealed
    next_ef = round(max(MIN_EASE_FACTOR, ef - 0.25), 2)
    return ScheduleUpdate(
        status="learning",
        interval_days=1,
        ease_factor=next_ef,
        repetitions=0,
        due_at=now_utc + timedelta(days=1),
        last_result=outcome,
        requeue_in_session=True,
        is_clean_solve=False,
    )


def apply_schedule_to_drill(
    drill: TrainingDrill,
    *,
    outcome: DrillOutcomeKind,
    now: datetime,
) -> ScheduleUpdate:
    """Mutate a TrainingDrill ORM row in place using compute_sm2_update()."""
    now_utc = ensure_utc(now)
    upd = compute_sm2_update(
        current_interval_days=drill.interval_days,
        current_ease_factor=drill.ease_factor,
        current_repetitions=drill.repetitions,
        outcome=outcome,
        now=now_utc,
    )
    drill.status = upd.status
    drill.interval_days = upd.interval_days
    drill.ease_factor = upd.ease_factor
    drill.repetitions = upd.repetitions
    drill.due_at = upd.due_at
    drill.last_result = upd.last_result
    drill.last_practiced_at = now_utc
    drill.attempts_count = int(drill.attempts_count or 0) + 1
    if upd.is_clean_solve:
        drill.clean_solves_count = int(drill.clean_solves_count or 0) + 1
    drill.updated_at = now_utc
    return upd


def is_drill_actionable(drill: Any, now: datetime) -> bool:
    """Return True iff drill counts toward `due_count` (new OR due learning/review/mastered)."""
    if drill.status == "suspended":
        return False
    if drill.status == "new":
        return True
    return ensure_utc(drill.due_at) <= ensure_utc(now)


def is_drill_review_due(drill: Any, now: datetime) -> bool:
    """Return True iff drill is a strictly due spaced-repetition review (`status != 'new'`)."""
    if drill.status in ("new", "suspended"):
        return False
    return ensure_utc(drill.due_at) <= ensure_utc(now)


def priority_reason_for_drill(
    drill: Any,
    *,
    now: datetime,
    recent_game_ids: set[int],
    active_recent_themes: set[str],
) -> str:
    """Return a concise, plain-English queue priority label."""
    now_utc = ensure_utc(now)
    if drill.status in ("learning", "review") and ensure_utc(drill.due_at) <= now_utc:
        return "Due for review"
    if drill.status == "mastered" and ensure_utc(drill.due_at) <= now_utc:
        return "Retention check"
    if drill.status == "new":
        if drill.game_id in recent_game_ids and drill.primary_theme in active_recent_themes:
            return "Active recent habit"
        if drill.game_id in recent_game_ids:
            return "From recent game"
        return "New mistake drill"
    return "Practice ahead"


def rank_drills_for_queue[DrillLikeT: Any](
    drills: Sequence[DrillLikeT],
    *,
    now: datetime,
    recent_game_ids: set[int],
    active_recent_themes: set[str],
) -> list[DrillLikeT]:
    """Deterministic priority ordering (FR-006):
    0: Overdue/due learning & review (due_at ASC)
    1: New from last 50 analyzed games with active leak (newest week first, loss DESC)
    2: New from last 50 analyzed games (newest week first, loss DESC)
    3: Older new drills (newest week first, loss DESC)
    4: Due mastered retention checks (due_at ASC)
    5: Upcoming (practice ahead) cards (due_at ASC)
    """
    now_utc = ensure_utc(now)
    now_ts = now_utc.timestamp()

    def _recency_week_bucket(played_ts: float) -> int:
        age_sec = max(0.0, now_ts - played_ts)
        return int(age_sec // (7 * 86400))

    def sort_key(d: Any) -> tuple[int, float, float, float, int]:
        due_ts = ensure_utc(d.due_at).timestamp()
        played_ts = ensure_utc(d.game_played_at).timestamp()
        loss = float(d.win_prob_loss or 0.0)
        if d.status in ("learning", "review") and due_ts <= now_ts:
            return (0, due_ts, -loss, -played_ts, d.id)
        if d.status == "new":
            in_recent = d.game_id in recent_game_ids
            is_hot = d.primary_theme in active_recent_themes
            week_bucket = _recency_week_bucket(played_ts)
            if in_recent and is_hot:
                return (1, float(week_bucket), -loss, -played_ts, d.id)
            if in_recent:
                return (2, float(week_bucket), -loss, -played_ts, d.id)
            return (3, float(week_bucket), -loss, -played_ts, d.id)
        if d.status == "mastered" and due_ts <= now_ts:
            return (4, due_ts, -loss, -played_ts, d.id)
        return (5, due_ts, -loss, -played_ts, d.id)

    return sorted(drills, key=sort_key)


def _spread_adjacent_games[DrillLikeT: Any](deck: list[DrillLikeT]) -> list[DrillLikeT]:
    """Separate adjacent drills from the same game where possible."""
    for i in range(1, len(deck)):
        if deck[i].game_id == deck[i - 1].game_id:
            for j in range(i + 1, len(deck)):
                if deck[j].game_id != deck[i - 1].game_id:
                    deck[i], deck[j] = deck[j], deck[i]
                    break
    return deck


def select_balanced_filtered_drills[DrillLikeT: Any](
    drills: Sequence[DrillLikeT],
    *,
    limit: int,
    now: datetime,
    recent_game_ids: set[int],
    active_recent_themes: set[str],
    rng: random.Random | None = None,
) -> list[DrillLikeT]:
    """Select a fresh, balanced session deck for filtered category/theme queues.

    Prevents overdue older drills from pinning permanently to the top of filtered tabs
    or theme views by capping due reviews to ~20% of the deck (when fresh drills exist)
    and sampling fresh drills from the top recency-prioritized window.
    """
    if not drills or limit <= 0:
        return []

    gen = rng if rng is not None else random.Random()
    ranked = rank_drills_for_queue(
        drills,
        now=now,
        recent_game_ids=recent_game_ids,
        active_recent_themes=active_recent_themes,
    )
    if len(ranked) <= 1:
        return list(ranked[:limit])

    due_reviews = [d for d in ranked if is_drill_review_due(d, now)]
    fresh_drills = [d for d in ranked if not is_drill_review_due(d, now)]

    chosen: list[DrillLikeT] = []
    chosen_ids: set[int] = set()

    # Cap overdue reviews (~20% of session) when fresh drills are available so new games surface
    if due_reviews:
        if fresh_drills:
            review_cap = min(len(due_reviews), max(2, limit // 5))
        else:
            review_cap = min(len(due_reviews), limit)
        review_pool = list(due_reviews[: max(review_cap * 3, 12)])
        gen.shuffle(review_pool)
        for d in review_pool[:review_cap]:
            chosen.append(d)
            chosen_ids.add(int(d.id))

    remaining_slots = limit - len(chosen)
    if remaining_slots > 0 and fresh_drills:
        # Sample from top recency-first priority window so newest games dominate while staying fresh
        window_size = min(len(fresh_drills), max(remaining_slots * 2, 20))
        fresh_window = list(fresh_drills[:window_size])
        gen.shuffle(fresh_window)
        for d in fresh_window[:remaining_slots]:
            chosen.append(d)
            chosen_ids.add(int(d.id))

    # Top up from remaining overdue reviews if fresh drills didn't fill the deck
    if len(chosen) < limit:
        leftover = [d for d in ranked if int(d.id) not in chosen_ids]
        for d in leftover[: limit - len(chosen)]:
            chosen.append(d)
            chosen_ids.add(int(d.id))

    gen.shuffle(chosen)
    return _spread_adjacent_games(chosen)[:limit]


def _drill_belongs_to_bucket(drill: Any, bucket: str) -> bool:
    tags = str(getattr(drill, "theme_tags", "") or "")
    cat = str(getattr(drill, "category", "") or "")
    if bucket == "endgames":
        return cat == "endgames" or "|endgame:" in tags
    if bucket == "openings":
        return cat == "openings" or "|opening:" in tags
    if bucket == "strategic":
        return cat == "strategic"
    return cat == "tactics"


def select_varied_all_due_drills[DrillLikeT: Any](
    drills: Sequence[DrillLikeT],
    *,
    limit: int,
    now: datetime,
    recent_game_ids: set[int],
    active_recent_themes: set[str],
    rng: random.Random | None = None,
) -> list[DrillLikeT]:
    """Select a phase-balanced, randomized session deck for unfiltered `All due`.

    Preserves spaced-repetition review priority while sampling across Tactics, Strategic
    Leaks, Endgames, and Openings from each bucket's top priority pool so every session
    feels varied instead of serving 25 tactics in strict severity sequence.
    """
    if not drills or limit <= 0:
        return []

    gen = rng if rng is not None else random.Random()
    ranked = rank_drills_for_queue(
        drills,
        now=now,
        recent_game_ids=recent_game_ids,
        active_recent_themes=active_recent_themes,
    )
    if len(ranked) <= 1:
        return list(ranked[:limit])

    chosen: list[DrillLikeT] = []
    chosen_ids: set[int] = set()

    # 1. Keep overdue spaced-repetition reviews (balanced ~20% cap when fresh drills exist)
    due_reviews = [d for d in ranked if is_drill_review_due(d, now)]
    has_fresh = any(not is_drill_review_due(d, now) for d in ranked)
    if due_reviews:
        review_cap = (
            min(len(due_reviews), max(2, limit // 5))
            if has_fresh
            else min(len(due_reviews), limit)
        )
        review_pool = list(due_reviews[: max(review_cap * 3, 12)])
        gen.shuffle(review_pool)
        for d in review_pool[:review_cap]:
            chosen.append(d)
            chosen_ids.add(int(d.id))

    remaining_slots = limit - len(chosen)
    if remaining_slots <= 0:
        return chosen[:limit]

    # 2. Sample across all 4 categories with balanced weights (~40% tactics, 20% each others)
    bucket_weights: tuple[tuple[str, float], ...] = (
        ("tactics", 0.40),
        ("strategic", 0.20),
        ("endgames", 0.20),
        ("openings", 0.20),
    )
    remaining_ranked = [d for d in ranked if int(d.id) not in chosen_ids]
    bucket_pools: dict[str, list[DrillLikeT]] = {
        b: [d for d in remaining_ranked if _drill_belongs_to_bucket(d, b)]
        for b, _ in bucket_weights
    }

    # Pick weighted random draws from each bucket's top priority window
    mixed_picks: list[DrillLikeT] = []
    for bucket, weight in bucket_weights:
        target = max(1, round(remaining_slots * weight))
        avail = [d for d in bucket_pools[bucket] if int(d.id) not in chosen_ids]
        if not avail:
            continue
        # Sample from top priority window (favors recent & serious mistakes while staying fresh!)
        window_size = min(len(avail), max(target * 4, 24))
        window = list(avail[:window_size])
        gen.shuffle(window)
        take = min(target, len(window), limit - len(chosen) - len(mixed_picks))
        for d in window[:take]:
            mixed_picks.append(d)
            chosen_ids.add(int(d.id))

    # 3. Fill any leftover slots from top unpicked pool (randomized)
    leftover = limit - len(chosen) - len(mixed_picks)
    if leftover > 0:
        rest = [d for d in remaining_ranked if int(d.id) not in chosen_ids]
        window = list(rest[: max(leftover * 4, 24)])
        gen.shuffle(window)
        for d in window[:leftover]:
            mixed_picks.append(d)
            chosen_ids.add(int(d.id))

    # Combine & shuffle while separating adjacent drills from the same game where possible
    deck = chosen + mixed_picks
    gen.shuffle(deck)
    return _spread_adjacent_games(deck)[:limit]
