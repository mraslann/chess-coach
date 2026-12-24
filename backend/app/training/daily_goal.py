"""Daily drill goal constants and local-timezone day-boundary helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.partitioning import ensure_utc
from app.models import TrainingAttempt

# Calm, achievable daily drill target (intentional default without a settings screen).
DEFAULT_DAILY_DRILL_GOAL = 10


def resolve_local_day_bounds(
    now_utc: datetime,
    *,
    tz: str | None = None,
    tz_offset_minutes: int | None = None,
) -> tuple[datetime, datetime, str]:
    """Return `(day_start_utc, day_end_utc, local_date_iso)` for the user's local calendar day.

    Prefers an IANA timezone name (`tz`, e.g. 'Africa/Cairo') so DST transitions are exact;
    falls back to `tz_offset_minutes` using JS `Date.prototype.getTimezoneOffset()` sign
    convention (`UTC - local`, e.g. UTC+2 -> -120, UTC-5 -> +300); defaults to UTC.
    """
    now = ensure_utc(now_utc)
    zone: ZoneInfo | timezone = UTC

    cleaned_tz = (tz or "").strip()
    if cleaned_tz:
        try:
            zone = ZoneInfo(cleaned_tz)
        except ZoneInfoNotFoundError:
            zone = UTC

    if zone is UTC and tz_offset_minutes is not None:
        clamped = max(-840, min(840, int(tz_offset_minutes)))
        zone = timezone(timedelta(minutes=-clamped))

    local_now = now.astimezone(zone)
    local_date = local_now.date()
    next_date = local_date + timedelta(days=1)

    start_local = datetime(local_date.year, local_date.month, local_date.day, tzinfo=zone)
    end_local = datetime(next_date.year, next_date.month, next_date.day, tzinfo=zone)
    return start_local.astimezone(UTC), end_local.astimezone(UTC), local_date.isoformat()


def compute_daily_goal_target(
    practiced_today_count: int,
    total_due_count: int,
    daily_goal: int = DEFAULT_DAILY_DRILL_GOAL,
) -> int:
    """Scale today's target down cleanly when fewer than `daily_goal` drills are available."""
    available_today = max(0, int(practiced_today_count)) + max(0, int(total_due_count))
    if available_today <= 0:
        return 0
    return min(daily_goal, available_today)


def count_distinct_drills_practiced_today(
    db: Session,
    *,
    user_id: int,
    now_utc: datetime,
    tz: str | None = None,
    tz_offset_minutes: int | None = None,
) -> tuple[int, list[int]]:
    """Count distinct `drill_id` rows attempted today in the user's local timezone."""
    day_start_utc, day_end_utc, _ = resolve_local_day_bounds(
        now_utc, tz=tz, tz_offset_minutes=tz_offset_minutes
    )
    rows = db.execute(
        select(TrainingAttempt.drill_id, TrainingAttempt.attempted_at).where(
            TrainingAttempt.user_id == user_id,
            TrainingAttempt.mode == "drill",
            TrainingAttempt.drill_id.is_not(None),
        )
    ).all()
    distinct_ids = sorted(
        {
            int(r.drill_id)
            for r in rows
            if r.drill_id is not None and day_start_utc <= ensure_utc(r.attempted_at) < day_end_utc
        }
    )
    return len(distinct_ids), distinct_ids
