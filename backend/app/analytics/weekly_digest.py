"""Deterministic Weekly Coaching Digest builder & email renderer (Spec 013)."""

from __future__ import annotations

import html
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.endgame_playbook import (
    STRATEGIC_MOTIF_CATALOG,
    TACTICAL_MOTIF_CATALOG,
)
from app.analytics.openings import display_name_for_family_key
from app.analytics.partitioning import ensure_utc
from app.models import Game, GameAnalysisSummary, GameErrorPattern, TrainingDrill, utc_now
from app.notifications.email import EmailPayload
from app.schemas import (
    WeeklyDigestNotableGame,
    WeeklyDigestOpeningHighlight,
    WeeklyDigestPlatformRatingDelta,
    WeeklyDigestResponse,
)

PLATFORM_DISPLAY: dict[str, str] = {
    "chesscom": "Chess.com",
    "lichess": "Lichess",
    "pgn": "Uploaded PGN",
}

TIME_CLASS_ORDER = ("rapid", "blitz", "bullet", "daily")
PLATFORM_ORDER = ("chesscom", "lichess", "pgn")


def _platform_label(platform: str) -> str:
    return PLATFORM_DISPLAY.get(platform, platform.title())


def _motif_label(kind: str, key: str) -> str:
    if kind == "strategic_motif" and key in STRATEGIC_MOTIF_CATALOG:
        return STRATEGIC_MOTIF_CATALOG[key].title
    if kind == "tactical_motif" and key in TACTICAL_MOTIF_CATALOG:
        return TACTICAL_MOTIF_CATALOG[key].title
    return key.replace("_", " ").capitalize()


def build_weekly_digest(
    db: Session,
    *,
    user_id: int,
    now: datetime | None = None,
) -> WeeklyDigestResponse:
    """Compute a deterministic 7-day progress brief vs. the prior 7 days (zero LLM calls)."""
    period_end = ensure_utc(now or utc_now())
    period_start = period_end - timedelta(days=7)
    prior_start = period_end - timedelta(days=14)

    rows = db.execute(
        select(
            Game.id,
            Game.platform,
            Game.played_at,
            Game.time_class,
            Game.rated,
            Game.player_color,
            Game.white_username,
            Game.black_username,
            Game.white_rating,
            Game.black_rating,
            Game.player_result,
            Game.termination,
            Game.ply_count,
            Game.opening_name,
            Game.opening_family_key,
            Game.analysis_status,
            GameAnalysisSummary.player_accuracy,
            GameAnalysisSummary.blunder_count,
        )
        .select_from(Game)
        .outerjoin(GameAnalysisSummary, GameAnalysisSummary.game_id == Game.id)
        .where(
            Game.user_id == user_id,
            Game.played_at >= prior_start,
            Game.played_at <= period_end,
        )
        .order_by(Game.played_at.asc(), Game.id.asc())
    ).all()

    current_rows = [r for r in rows if ensure_utc(r.played_at) >= period_start]
    prior_rows = [r for r in rows if ensure_utc(r.played_at) < period_start]

    games_played = len(current_rows)
    prior_week_games = len(prior_rows)

    wins = sum(1 for r in current_rows if r.player_result == "win")
    losses = sum(1 for r in current_rows if r.player_result == "loss")
    draws = games_played - wins - losses
    score_pct = (
        round(((wins + 0.5 * draws) / games_played) * 100.0, 1) if games_played > 0 else None
    )

    games_by_platform_raw: dict[str, int] = defaultdict(int)
    for r in current_rows:
        games_by_platform_raw[str(r.platform)] += 1
    games_by_platform = {
        p: games_by_platform_raw[p] for p in PLATFORM_ORDER if games_by_platform_raw.get(p, 0) > 0
    }

    # Per-platform, per-time-class rated rating deltas (never mix platforms!)
    rated_by_pool: dict[tuple[str, str], list[tuple[datetime, int]]] = defaultdict(list)
    for r in current_rows:
        if not r.rated or r.platform not in ("chesscom", "lichess"):
            continue
        p_rating = r.white_rating if r.player_color == "white" else r.black_rating
        if p_rating is None:
            continue
        rated_by_pool[(str(r.platform), str(r.time_class))].append(
            (ensure_utc(r.played_at), int(p_rating))
        )

    rating_deltas: list[WeeklyDigestPlatformRatingDelta] = []
    for (plat, tc), points in sorted(
        rated_by_pool.items(),
        key=lambda kv: (
            PLATFORM_ORDER.index(kv[0][0]) if kv[0][0] in PLATFORM_ORDER else 99,
            -len(kv[1]),
            TIME_CLASS_ORDER.index(kv[0][1]) if kv[0][1] in TIME_CLASS_ORDER else 99,
        ),
    ):
        latest_rating = points[-1][1]
        # Look up the last rated game in this exact (platform, time_class) before period_start
        prev_row = db.execute(
            select(Game.player_color, Game.white_rating, Game.black_rating)
            .where(
                Game.user_id == user_id,
                Game.platform == plat,
                Game.time_class == tc,
                Game.rated.is_(True),
                Game.played_at < period_start,
            )
            .order_by(Game.played_at.desc(), Game.id.desc())
            .limit(1)
        ).first()
        baseline_rating: int | None = None
        if prev_row is not None:
            raw_prev = (
                prev_row.white_rating
                if prev_row.player_color == "white"
                else prev_row.black_rating
            )
            if raw_prev is not None:
                baseline_rating = int(raw_prev)
        if baseline_rating is None and len(points) >= 2:
            baseline_rating = points[0][1]

        rating_deltas.append(
            WeeklyDigestPlatformRatingDelta(
                platform=plat,
                time_class=tc,
                games_played=len(points),
                current_rating=latest_rating,
                delta=(latest_rating - baseline_rating) if baseline_rating is not None else None,
            )
        )

    # Engine accuracy & blunders
    cur_accs = [
        float(r.player_accuracy)
        for r in current_rows
        if r.analysis_status == "analyzed" and r.player_accuracy is not None
    ]
    prior_accs = [
        float(r.player_accuracy)
        for r in prior_rows
        if r.analysis_status == "analyzed" and r.player_accuracy is not None
    ]
    analyzed_games = len(cur_accs)
    avg_accuracy = round(sum(cur_accs) / analyzed_games, 1) if analyzed_games > 0 else None
    prior_avg_accuracy = round(sum(prior_accs) / len(prior_accs), 1) if prior_accs else None
    accuracy_delta = (
        round(avg_accuracy - prior_avg_accuracy, 1)
        if avg_accuracy is not None and prior_avg_accuracy is not None
        else None
    )
    blunder_vals = [
        int(r.blunder_count)
        for r in current_rows
        if r.analysis_status == "analyzed" and r.blunder_count is not None
    ]
    blunders_per_game = (
        round(sum(blunder_vals) / len(blunder_vals), 2) if blunder_vals else None
    )

    # Opening highlights (min 2 games in the last 7 days)
    opening_buckets: dict[tuple[str, Literal["white", "black"]], list[object]] = defaultdict(list)
    for r in current_rows:
        fkey = str(r.opening_family_key or "unclassified")
        if fkey == "unclassified":
            continue
        col: Literal["white", "black"] = "white" if r.player_color == "white" else "black"
        opening_buckets[(fkey, col)].append(r)

    opening_highlights: list[WeeklyDigestOpeningHighlight] = []
    for (fkey, col), grp in opening_buckets.items():
        if len(grp) < 2:
            continue
        w = sum(1 for r in grp if r.player_result == "win")  # type: ignore[attr-defined]
        l_cnt = sum(1 for r in grp if r.player_result == "loss")  # type: ignore[attr-defined]
        d = len(grp) - w - l_cnt
        sc = round(((w + 0.5 * d) / len(grp)) * 100.0, 1)
        opening_highlights.append(
            WeeklyDigestOpeningHighlight(
                family_key=fkey,
                display_name=display_name_for_family_key(fkey),
                color=col,
                games=len(grp),
                wins=w,
                draws=d,
                losses=l_cnt,
                score_pct=sc,
            )
        )

    best_opening: WeeklyDigestOpeningHighlight | None = None
    toughest_opening: WeeklyDigestOpeningHighlight | None = None
    if opening_highlights:
        best_opening = max(opening_highlights, key=lambda o: (o.score_pct, o.games))
        weak_candidates = [o for o in opening_highlights if o.score_pct < 50.0]
        if weak_candidates:
            toughest_opening = min(weak_candidates, key=lambda o: (o.score_pct, -o.games))

    # Top recurring motif from analyzed games this week
    motif_rows = db.execute(
        select(
            GameErrorPattern.pattern_kind,
            GameErrorPattern.pattern_key,
            func.count(func.distinct(GameErrorPattern.game_id)).label("distinct_games"),
            func.sum(GameErrorPattern.win_prob_loss).label("total_loss"),
        )
        .select_from(GameErrorPattern)
        .join(Game, GameErrorPattern.game_id == Game.id)
        .where(
            GameErrorPattern.user_id == user_id,
            GameErrorPattern.pattern_kind.in_(("strategic_motif", "tactical_motif")),
            Game.played_at >= period_start,
            Game.played_at <= period_end,
            Game.analysis_status == "analyzed",
        )
        .group_by(GameErrorPattern.pattern_kind, GameErrorPattern.pattern_key)
        .order_by(func.sum(GameErrorPattern.win_prob_loss).desc())
        .limit(1)
    ).first()

    # Due drills & drills mastered this week
    due_drills_count = int(
        db.scalar(
            select(func.count(TrainingDrill.id)).where(
                TrainingDrill.user_id == user_id,
                TrainingDrill.status.in_(("new", "learning", "review")),
                TrainingDrill.due_at <= period_end,
            )
        )
        or 0
    )
    mastered_this_week_count = int(
        db.scalar(
            select(func.count(TrainingDrill.id)).where(
                TrainingDrill.user_id == user_id,
                TrainingDrill.status == "mastered",
                TrainingDrill.updated_at >= period_start,
                TrainingDrill.updated_at <= period_end,
            )
        )
        or 0
    )

    # Compose deterministic bright spot & top focus sentences
    bright_spot: str | None = None
    if accuracy_delta is not None and accuracy_delta >= 1.5:
        bright_spot = (
            f"Average accuracy rose +{accuracy_delta:.1f}% vs. last week "
            f"({avg_accuracy:.1f}% across {analyzed_games} analyzed games)."
        )
    elif best_opening is not None and best_opening.score_pct >= 55.0:
        bright_spot = (
            f"Strong results in the {best_opening.display_name} as {best_opening.color.title()}: "
            f"{best_opening.score_pct:.0f}% across {best_opening.games} games."
        )
    elif mastered_this_week_count > 0:
        bright_spot = (
            f"Mastered {mastered_this_week_count} mistake "
            f"{'drill' if mastered_this_week_count == 1 else 'drills'} this week."
        )
    elif wins > 0 and score_pct is not None and score_pct >= 50.0:
        bright_spot = f"Positive week overall: {score_pct:.0f}% score ({wins}W–{draws}D–{losses}L)."

    top_focus: str | None = None
    top_focus_theme_key: str | None = None
    if motif_rows is not None and int(motif_rows.distinct_games) >= 2:
        label = _motif_label(str(motif_rows.pattern_kind), str(motif_rows.pattern_key))
        g_cnt = int(motif_rows.distinct_games)
        top_focus = f"{label} — showed up in {g_cnt} analyzed games this week."
        top_focus_theme_key = str(motif_rows.pattern_key)
    elif toughest_opening is not None:
        top_focus = (
            f"Review the {toughest_opening.display_name} as {toughest_opening.color.title()} "
            f"({toughest_opening.score_pct:.0f}% across {toughest_opening.games} games)."
        )
    elif due_drills_count > 0:
        top_focus = (
            f"You have {due_drills_count} due mistake "
            f"{'drill' if due_drills_count == 1 else 'drills'} ready for a quick warm-up."
        )

    # Notable game: require real chess substance (>=12 full moves / 24 plies, non-abandoned)
    # scored by accuracy + game depth + opponent strength + clean finish (never a 2-move game!)
    notable_game: WeeklyDigestNotableGame | None = None
    if current_rows:
        def _notable_score(row: object) -> tuple[float, datetime]:
            ply_c = int(row.ply_count or 0)  # type: ignore[attr-defined]
            move_c = (ply_c + 1) // 2
            acc = float(row.player_accuracy) if row.player_accuracy is not None else 70.0  # type: ignore[attr-defined]
            term = str(row.termination or "").strip().lower()  # type: ignore[attr-defined]
            col_r = str(row.player_color)  # type: ignore[attr-defined]
            p_rat = row.white_rating if col_r == "white" else row.black_rating  # type: ignore[attr-defined]
            o_rat = row.black_rating if col_r == "white" else row.white_rating  # type: ignore[attr-defined]
            blunders = int(row.blunder_count) if row.blunder_count is not None else 1  # type: ignore[attr-defined]

            # Reward substantive length (up to 40 moves) and clean accuracy
            depth_bonus = min(move_c, 40) * 0.35
            mate_bonus = 3.0 if "mate" in term else 0.0
            rating_bonus = 0.0
            if p_rat is not None and o_rat is not None:
                rating_bonus = max(-4.0, min(8.0, (int(o_rat) - int(p_rat)) / 25.0))
            blunder_penalty = min(blunders, 4) * 2.5
            score = acc + depth_bonus + mate_bonus + rating_bonus - blunder_penalty
            return (score, ensure_utc(row.played_at))  # type: ignore[attr-defined]

        def _is_non_abandoned(row: object) -> bool:
            return str(row.termination or "").strip().lower() != "abandoned"  # type: ignore[attr-defined]

        substantial_wins = [
            r
            for r in current_rows
            if r.player_result == "win"
            and int(r.ply_count or 0) >= 24
            and _is_non_abandoned(r)
        ]
        if substantial_wins:
            analyzed_sub = [
                r
                for r in substantial_wins
                if r.analysis_status == "analyzed" and r.player_accuracy is not None
            ]
            pool = analyzed_sub if analyzed_sub else substantial_wins
            chosen = max(pool, key=_notable_score)
        else:
            # Fall back to longest non-abandoned win (>=12 plies), then longest game this week
            decent_wins = [
                r
                for r in current_rows
                if r.player_result == "win"
                and int(r.ply_count or 0) >= 12
                and _is_non_abandoned(r)
            ]
            if decent_wins:
                chosen = max(decent_wins, key=_notable_score)
            else:
                non_trivial = [r for r in current_rows if int(r.ply_count or 0) >= 12]
                pool = non_trivial if non_trivial else current_rows
                chosen = max(
                    pool,
                    key=lambda r: (int(r.ply_count or 0), ensure_utc(r.played_at)),
                )

        col_c: Literal["white", "black"] = "white" if chosen.player_color == "white" else "black"
        opp_name = str(chosen.black_username) if col_c == "white" else str(chosen.white_username)
        opp_rating = chosen.black_rating if col_c == "white" else chosen.white_rating
        move_count = (int(chosen.ply_count or 0) + 1) // 2
        notable_game = WeeklyDigestNotableGame(
            game_id=int(chosen.id),
            platform=str(chosen.platform),
            played_at=ensure_utc(chosen.played_at),
            opponent_username=opp_name,
            opponent_rating=int(opp_rating) if opp_rating is not None else None,
            player_color=col_c,
            player_result=(
                "win"
                if chosen.player_result == "win"
                else ("loss" if chosen.player_result == "loss" else "draw")
            ),
            opening_name=str(chosen.opening_name) if chosen.opening_name else None,
            move_count=move_count if move_count > 0 else None,
            player_accuracy=(
                round(float(chosen.player_accuracy), 1)
                if chosen.player_accuracy is not None
                else None
            ),
        )

    return WeeklyDigestResponse(
        period_start=period_start,
        period_end=period_end,
        games_played=games_played,
        prior_week_games=prior_week_games,
        wins=wins,
        draws=draws,
        losses=losses,
        score_pct=score_pct,
        games_by_platform=games_by_platform,
        rating_deltas=rating_deltas,
        analyzed_games=analyzed_games,
        avg_accuracy=avg_accuracy,
        prior_avg_accuracy=prior_avg_accuracy,
        accuracy_delta=accuracy_delta,
        blunders_per_game=blunders_per_game,
        bright_spot=bright_spot,
        top_focus=top_focus,
        top_focus_theme_key=top_focus_theme_key,
        best_opening=best_opening,
        toughest_opening=toughest_opening,
        due_drills_count=due_drills_count,
        mastered_this_week_count=mastered_this_week_count,
        notable_game=notable_game,
    )


def render_weekly_digest_email(
    digest: WeeklyDigestResponse,
    *,
    to_email: str,
    display_name: str,
    app_url: str,
) -> EmailPayload:
    """Render clean plain-text + Warm Study Room HTML weekly coaching digest email."""
    safe_base = app_url.rstrip("/")
    train_url = f"{safe_base}/?tab=train"
    subject = (
        f"Chess Study Room Weekly Brief — {digest.games_played} "
        f"{'game' if digest.games_played == 1 else 'games'} this week"
        if digest.games_played > 0
        else "Chess Study Room Weekly Brief — Ready for a quick warm-up"
    )

    lines: list[str] = [
        f"Hi {display_name},",
        "",
        "Here is your 7-day Chess Study Room summary:",
        "",
    ]
    if digest.games_played > 0:
        score_txt = f" ({digest.score_pct:.1f}%)" if digest.score_pct is not None else ""
        lines.append(
            f"- Games played: {digest.games_played} ({digest.wins}W–{digest.draws}D–"
            f"{digest.losses}L{score_txt})"
        )
        if digest.avg_accuracy is not None:
            delta_txt = (
                f" ({digest.accuracy_delta:+.1f}% vs prior week)"
                if digest.accuracy_delta is not None
                else ""
            )
            lines.append(
                f"- Avg Stockfish accuracy: {digest.avg_accuracy:.1f}%{delta_txt}"
            )
        for rd in digest.rating_deltas[:3]:
            d_txt = f" ({rd.delta:+d})" if rd.delta is not None else ""
            lines.append(
                f"- {_platform_label(rd.platform)} {rd.time_class.title()}: "
                f"{rd.current_rating}{d_txt}"
            )
    else:
        lines.append("- No games recorded in the last 7 days.")

    if digest.bright_spot:
        lines.extend(["", f"Bright spot: {digest.bright_spot}"])
    if digest.top_focus:
        lines.extend(["", f"Focus next week: {digest.top_focus}"])
    if digest.due_drills_count > 0:
        lines.extend(
            [
                "",
                f"Due mistake drills: {digest.due_drills_count} ready -> {train_url}",
            ]
        )
    lines.extend(
        [
            "",
            f"Open Chess Study Room: {safe_base}",
            "You can turn off weekly digest emails anytime in Account Settings.",
        ]
    )

    esc_name = html.escape(display_name)
    esc_base = html.escape(safe_base)
    esc_train = html.escape(train_url)

    rating_html = "".join(
        "<li style='margin:4px 0;color:#D6D1C7;'><strong>"
        f"{html.escape(_platform_label(rd.platform))} "
        f"{html.escape(rd.time_class.title())}:</strong> {rd.current_rating}"
        + (
            f" <span style='color:{'#68A27E' if rd.delta >= 0 else '#CA6C6C'};'>"
            f"({rd.delta:+d})</span>"
            if rd.delta is not None
            else ""
        )
        + "</li>"
        for rd in digest.rating_deltas[:4]
    )

    stats_html = (
        f"<p style='margin:0 0 12px;color:#EFECE6;font-size:15px;'>"
        f"<strong>{digest.games_played}</strong> {'game' if digest.games_played == 1 else 'games'} "
        f"({digest.wins}W–{digest.draws}D–{digest.losses}L"
        + (f", {digest.score_pct:.1f}%" if digest.score_pct is not None else "")
        + ")"
        + (
            f" · Avg accuracy <strong>{digest.avg_accuracy:.1f}%</strong>"
            if digest.avg_accuracy is not None
            else ""
        )
        + "</p>"
        if digest.games_played > 0
        else "<p style='margin:0 0 12px;color:#9A948A;font-size:14px;'>"
        "No games recorded in the last 7 days.</p>"
    )

    html_body = (
        "<div style='background:#121110;color:#EFECE6;"
        "font-family:system-ui,-apple-system,sans-serif;"
        "padding:24px;max-width:560px;margin:0 auto;border-radius:8px;border:1px solid #2B2823;'>"
        "<h2 style='margin:0 0 6px;color:#EFECE6;font-size:20px;'>"
        "Chess Study Room Weekly Brief</h2>"
        f"<p style='margin:0 0 18px;color:#8E887E;font-size:13px;'>Hi {esc_name}, here is your "
        "7-day progress snapshot.</p>"
        f"{stats_html}"
        + (
            f"<ul style='margin:0 0 16px;padding-left:18px;font-size:13.5px;'>{rating_html}</ul>"
            if rating_html
            else ""
        )
        + (
            f"<div style='padding:10px 12px;margin-bottom:10px;background:#1A1916;"
            f"border-left:3px solid #68A27E;border-radius:4px;font-size:13.5px;'>"
            f"<strong>Bright spot:</strong> {html.escape(digest.bright_spot)}</div>"
            if digest.bright_spot
            else ""
        )
        + (
            f"<div style='padding:10px 12px;margin-bottom:14px;background:#1A1916;"
            f"border-left:3px solid #C89B54;border-radius:4px;font-size:13.5px;'>"
            f"<strong>Focus next week:</strong> {html.escape(digest.top_focus)}</div>"
            if digest.top_focus
            else ""
        )
        + "<div style='margin-top:18px;'>"
        + (
            f"<a href='{esc_train}' style='display:inline-block;background:#C89B54;color:#121110;"
            f"text-decoration:none;font-weight:700;font-size:13px;padding:9px 14px;"
            f"border-radius:4px;margin-right:8px;'>"
            f"Practice {digest.due_drills_count} due "
            f"{'drill' if digest.due_drills_count == 1 else 'drills'}</a>"
            if digest.due_drills_count > 0
            else ""
        )
        + f"<a href='{esc_base}' style='display:inline-block;background:#211F1B;color:#EFECE6;"
        f"text-decoration:none;font-weight:600;font-size:13px;padding:9px 14px;"
        f"border-radius:4px;border:1px solid #322E28;'>Open Chess Study Room</a>"
        "</div>"
        "<p style='margin:20px 0 0;color:#6F6A62;font-size:11.5px;'>"
        "Manage or disable weekly digest emails anytime in Account Settings.</p>"
        "</div>"
    )

    return EmailPayload(
        to=to_email,
        subject=subject,
        text_body="\n".join(lines),
        html_body=html_body,
    )
