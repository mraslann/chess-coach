"""Tests for Spec 007 rating-band auto-calibration, override & prompt calibration (T009)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.coaching.prompts import (
    build_base_coach_rules,
    build_game_qa_prompt,
    build_overview_brief_prompt,
    build_study_qa_prompt,
)
from app.coaching.rating_profile import (
    classify_rating_band,
    resolve_active_coaching_band_fast,
    resolve_coaching_level_profile,
)
from app.config import Settings
from app.engine.health import EngineHealthResult
from app.main import create_app
from app.models import (
    DEFAULT_LOCAL_USER_NAME,
    DEFAULT_LOCAL_USER_SLUG,
    AnalysisSettings,
    Game,
    LinkedAccount,
    User,
)


def _seed_user_and_account(db: Session) -> tuple[User, LinkedAccount]:
    user = db.scalar(select(User).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
    if user is None:
        user = User(slug=DEFAULT_LOCAL_USER_SLUG, display_name=DEFAULT_LOCAL_USER_NAME)
        db.add(user)
        db.flush()
    acc = LinkedAccount(
        user_id=user.id,
        platform="chesscom",
        normalized_username="bandtester",
        display_username="BandTester",
    )
    db.add(acc)
    db.commit()
    db.refresh(user)
    db.refresh(acc)
    return user, acc


def _add_game(
    db: Session,
    *,
    user_id: int,
    account_id: int,
    ext_id: str,
    played_at: datetime,
    time_class: str = "rapid",
    rated: bool = True,
    player_color: str = "white",
    player_rating: int | None = 1500,
) -> Game:
    g = Game(
        user_id=user_id,
        linked_account_id=account_id,
        platform="chesscom",
        external_game_id=ext_id,
        external_url=f"https://www.chess.com/game/live/{ext_id}",
        played_at=played_at,
        time_class=time_class,
        time_control="600",
        rated=rated,
        rules="chess",
        player_color=player_color,
        white_username="BandTester" if player_color == "white" else "Opp",
        white_rating=player_rating if player_color == "white" else 1500,
        black_username="Opp" if player_color == "white" else "BandTester",
        black_rating=1500 if player_color == "white" else player_rating,
        player_result="win",
        termination="resigned",
        ply_count=24,
        pgn="[Event \"Test\"]\n\n1. e4 e5 1-0",
        analysis_status="pending",
    )
    db.add(g)
    return g


def test_band_boundaries_exact() -> None:
    assert classify_rating_band(400) == "beginner"
    assert classify_rating_band(899) == "beginner"
    assert classify_rating_band(900) == "improver"
    assert classify_rating_band(1399) == "improver"
    assert classify_rating_band(1400) == "club"
    assert classify_rating_band(1799) == "club"
    assert classify_rating_band(1800) == "advanced"
    assert classify_rating_band(2400) == "advanced"


def test_rating_profile_prefilters_positive_ratings_before_limit_30(db_session: Session) -> None:
    """SQL must filter player_rating > 0 BEFORE LIMIT 30 (P1-7)."""
    user, acc = _seed_user_and_account(db_session)
    base = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)

    # 10 older games with real rating 1620 (club)
    for i in range(10):
        _add_game(
            db_session,
            user_id=user.id,
            account_id=acc.id,
            ext_id=f"rated-{i}",
            played_at=base + timedelta(hours=i),
            time_class="rapid",
            rated=True,
            player_color="white" if i % 2 == 0 else "black",
            player_rating=1620,
        )
    # 35 NEWER rated games with null or 0 rating (must NOT crowd out the LIMIT 30 window!)
    for i in range(35):
        _add_game(
            db_session,
            user_id=user.id,
            account_id=acc.id,
            ext_id=f"null-{i}",
            played_at=base + timedelta(days=5, hours=i),
            time_class="rapid",
            rated=True,
            player_color="white",
            player_rating=None if i % 2 == 0 else 0,
        )
    db_session.commit()

    profile = resolve_coaching_level_profile(db_session, user.id)
    assert profile.active_band == "club"
    assert profile.detected_rating == 1620
    assert profile.rating_source == "live_pool"
    assert profile.source_time_class == "rapid"
    assert profile.sample_games == 10


def test_rating_profile_tie_break_median_rounding_and_fallbacks(db_session: Session) -> None:
    user, acc = _seed_user_and_account(db_session)
    base = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)

    # Unrated default when archive is empty
    empty_profile = resolve_coaching_level_profile(db_session, user.id)
    assert empty_profile.active_band == "improver"
    assert empty_profile.detected_rating is None
    assert empty_profile.rating_source == "unrated_default"

    # Daily-only fallback
    _add_game(
        db_session,
        user_id=user.id,
        account_id=acc.id,
        ext_id="daily-1",
        played_at=base,
        time_class="daily",
        rated=True,
        player_rating=1120,
    )
    db_session.commit()
    daily_profile = resolve_coaching_level_profile(db_session, user.id)
    assert daily_profile.active_band == "improver"
    assert daily_profile.detected_rating == 1120
    assert daily_profile.rating_source == "daily_fallback"
    assert daily_profile.source_time_class == "daily"

    # Tie between rapid (2 games: 899, 900 -> median 899.5 -> round to 900 -> improver)
    # and blitz (2 games: 1900, 1920): rapid MUST win tie-break (rapid > blitz > bullet)
    _add_game(
        db_session,
        user_id=user.id,
        account_id=acc.id,
        ext_id="rapid-1",
        played_at=base + timedelta(hours=1),
        time_class="rapid",
        rated=True,
        player_rating=899,
    )
    _add_game(
        db_session,
        user_id=user.id,
        account_id=acc.id,
        ext_id="rapid-2",
        played_at=base + timedelta(hours=2),
        time_class="rapid",
        rated=True,
        player_rating=900,
    )
    _add_game(
        db_session,
        user_id=user.id,
        account_id=acc.id,
        ext_id="blitz-1",
        played_at=base + timedelta(hours=3),
        time_class="blitz",
        rated=True,
        player_rating=1900,
    )
    _add_game(
        db_session,
        user_id=user.id,
        account_id=acc.id,
        ext_id="blitz-2",
        played_at=base + timedelta(hours=4),
        time_class="blitz",
        rated=True,
        player_rating=1920,
    )
    db_session.commit()

    tied = resolve_coaching_level_profile(db_session, user.id)
    assert tied.source_time_class == "rapid"
    assert tied.detected_rating == 900
    assert tied.active_band == "improver"
    assert tied.sample_games == 2


def test_settings_coaching_level_override_api_and_fast_short_circuit(
    valid_settings: Settings,
    session_factory: sessionmaker[Session],
    healthy_engine_probe: EngineHealthResult,
) -> None:
    with session_factory() as db:
        user, acc = _seed_user_and_account(db)
        _add_game(
            db,
            user_id=user.id,
            account_id=acc.id,
            ext_id="adv-1",
            played_at=datetime(2026, 11, 5, 12, 0, tzinfo=UTC),
            time_class="rapid",
            rated=True,
            player_rating=1950,
        )
        db.commit()

    app = create_app(
        settings=valid_settings,
        session_factory=session_factory,
        engine_health_fn=lambda: healthy_engine_probe,
    )
    with TestClient(app) as client:
        # Auto mode detects Advanced (1950)
        p1 = client.get("/api/study/profile")
        assert p1.status_code == 200
        d1 = p1.json()
        assert d1["coaching_level"] == "auto"
        assert d1["active_band"] == "advanced"
        assert d1["is_override"] is False
        assert d1["detected_rating"] == 1950

        # Manual override to beginner via PATCH /api/analysis/settings
        patch_res = client.patch("/api/analysis/settings", json={"coaching_level": "beginner"})
        assert patch_res.status_code == 200
        ps = patch_res.json()
        assert ps["coaching_level"] == "beginner"
        assert ps["active_coaching_band"] == "beginner"

        # GET /api/study/profile reflects override while preserving detected_rating
        p2 = client.get("/api/study/profile")
        assert p2.status_code == 200
        d2 = p2.json()
        assert d2["coaching_level"] == "beginner"
        assert d2["active_band"] == "beginner"
        assert d2["is_override"] is True
        assert d2["detected_rating"] == 1950

        # Invalid value rejected by Pydantic with 422
        bad_patch = client.patch("/api/analysis/settings", json={"coaching_level": "grandmaster"})
        assert bad_patch.status_code == 422

    # P2-3: fast lookup short-circuits compute_coaching_level_profile when manually overridden
    with session_factory() as db:
        user_id = db.scalar(select(User.id).where(User.slug == DEFAULT_LOCAL_USER_SLUG))
        assert user_id is not None
        settings_row = db.scalar(select(AnalysisSettings).where(AnalysisSettings.id == 1))
        assert settings_row is not None and settings_row.coaching_level == "beginner"
        with patch(
            "app.coaching.rating_profile.detect_player_rating_band",
            side_effect=AssertionError("should short-circuit on manual override"),
        ):
            lvl, band = resolve_active_coaching_band_fast(
                db, user_id, persisted_level=settings_row.coaching_level
            )
            assert lvl == "beginner"
            assert band == "beginner"


def test_prompts_adapt_to_all_four_rating_bands() -> None:
    beginner = build_base_coach_rules("beginner")
    improver = build_base_coach_rules("improver")
    club = build_base_coach_rules("club")
    advanced = build_base_coach_rules("advanced")

    assert "Beginner (<900" in beginner
    assert "~1500 Elo" not in beginner
    assert "Improver (900" in improver
    assert "Club (~1400" in club
    assert "Advanced (1800+" in advanced
    assert "~1500 Elo" not in advanced

    # All specialized builders embed the band calibration
    assert "Beginner (<900" in build_game_qa_prompt("beginner")
    assert "Advanced (1800+" in build_overview_brief_prompt("advanced")
    study_prompt = build_study_qa_prompt("improver")
    assert "Improver (900" in study_prompt
    assert "STUDY_POSITION_CONTEXT" in study_prompt
