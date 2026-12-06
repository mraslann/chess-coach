"""Unit tests for FR-013 Key Signals polarity, materiality, dedup, ranking & nullability."""

from __future__ import annotations

from app.analytics.signals import (
    SignalCandidate,
    evaluate_delta_direction_and_ratio,
    make_chronic_game_candidate,
    make_chronic_tt_penalty_candidate,
    make_delta_candidate,
    select_and_rank_key_signals,
)

_DUMMY_DD = {"label": "Test", "expected_count": 10}


def test_polarity_and_materiality_thresholds() -> None:
    # Higher is better
    assert evaluate_delta_direction_and_ratio("overall_accuracy", 1.99) is None
    assert evaluate_delta_direction_and_ratio("overall_accuracy", 2.0) == ("improvement", 1.0)
    assert evaluate_delta_direction_and_ratio("overall_accuracy", -4.0) == ("regression", 2.0)

    # Lower is better
    assert evaluate_delta_direction_and_ratio("player_acpl", -7.9) is None
    assert evaluate_delta_direction_and_ratio("player_acpl", -16.0) == ("improvement", 2.0)
    assert evaluate_delta_direction_and_ratio("player_acpl", 8.0) == ("regression", 1.0)
    assert evaluate_delta_direction_and_ratio("blunders_per_game", -0.5) == ("improvement", 2.0)
    assert evaluate_delta_direction_and_ratio("timeout_loss_share_pct", 16.0) == ("regression", 2.0)


def test_precision_family_precedence_and_contradiction_suppression() -> None:
    acc = SignalCandidate(
        signal_id="delta:overall_accuracy",
        category="accuracy",
        metric_key="overall_accuracy",
        direction="improvement",
        confidence="moderate",
        effect_ratio=1.5,
        unit="pp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    acpl = SignalCandidate(
        signal_id="delta:player_acpl",
        category="accuracy",
        metric_key="player_acpl",
        direction="improvement",
        confidence="high",  # even with higher rank, overall_accuracy takes precedence!
        effect_ratio=3.0,
        unit="cp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    ranked = select_and_rank_key_signals([acpl, acc], eligible_overall_accuracy_delta=3.0)
    assert [s.metric_key for s in ranked] == ["overall_accuracy"]

    # Contradiction suppression: ACPL claims regression while eligible accuracy rose (+1.2)
    acpl_reg = SignalCandidate(
        signal_id="delta:player_acpl",
        category="accuracy",
        metric_key="player_acpl",
        direction="regression",
        confidence="moderate",
        effect_ratio=2.0,
        unit="cp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    ranked_suppressed = select_and_rank_key_signals([acpl_reg], eligible_overall_accuracy_delta=1.2)
    assert ranked_suppressed == []

    # Opposite direction: ACPL claims improvement while eligible accuracy fell (-1.1)
    acpl_imp = SignalCandidate(
        signal_id="delta:player_acpl",
        category="accuracy",
        metric_key="player_acpl",
        direction="improvement",
        confidence="moderate",
        effect_ratio=2.0,
        unit="cp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    assert select_and_rank_key_signals([acpl_imp], eligible_overall_accuracy_delta=-1.1) == []


def test_time_trouble_delta_suppresses_chronic_time_trouble_penalty() -> None:
    tt_delta = SignalCandidate(
        signal_id="delta:time_trouble_game_rate_pct",
        category="time_management",
        metric_key="time_trouble_game_rate_pct",
        direction="improvement",
        confidence="moderate",
        effect_ratio=1.5,
        unit="pp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    tt_chronic = SignalCandidate(
        signal_id="chronic:time_trouble_penalty",
        category="time_management",
        metric_key="chronic_time_trouble_penalty",
        direction="persistent_pattern",
        confidence="high",
        effect_ratio=3.0,
        unit="pp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    ranked = select_and_rank_key_signals([tt_delta, tt_chronic])
    assert [s.signal_id for s in ranked] == ["delta:time_trouble_game_rate_pct"]


def test_error_family_and_delta_vs_persistent_suppression() -> None:
    bm = SignalCandidate(
        signal_id="delta:blunders_mistakes_per_100",
        category="errors",
        metric_key="blunders_mistakes_per_100",
        direction="regression",
        confidence="low",
        effect_ratio=1.2,
        unit="per_100_moves",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    bpg = SignalCandidate(
        signal_id="delta:blunders_per_game",
        category="errors",
        metric_key="blunders_per_game",
        direction="regression",
        confidence="high",
        effect_ratio=4.0,
        unit="per_game",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    conv_delta = SignalCandidate(
        signal_id="delta:winning_conversion_pct",
        category="conversion",
        metric_key="winning_conversion_pct",
        direction="improvement",
        confidence="moderate",
        effect_ratio=1.5,
        unit="pp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    conv_chronic = SignalCandidate(
        signal_id="chronic:winning_conversion",
        category="conversion",
        metric_key="chronic_low_conversion",
        direction="persistent_pattern",
        confidence="high",
        effect_ratio=2.0,
        unit="%",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    op_delta = SignalCandidate(
        signal_id="delta:opening:black:caro-kann-defense",
        category="opening",
        metric_key="opening_score_pct",
        direction="improvement",
        confidence="low",
        effect_ratio=1.2,
        unit="pp",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
        opening_identity=("black", "caro-kann-defense"),
    )
    op_chronic = SignalCandidate(
        signal_id="chronic:opening:black:caro-kann-defense",
        category="opening",
        metric_key="chronic_weak_opening",
        direction="persistent_pattern",
        confidence="high",
        effect_ratio=2.5,
        unit="%",
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
        opening_identity=("black", "caro-kann-defense"),
    )

    ranked = select_and_rank_key_signals([bm, bpg, conv_delta, conv_chronic, op_delta, op_chronic])
    keys = [s.signal_id for s in ranked]
    assert "delta:blunders_per_game" not in keys
    assert "chronic:winning_conversion" not in keys
    assert "chronic:opening:black:caro-kann-defense" not in keys
    assert keys == [
        "delta:winning_conversion_pct",
        "delta:blunders_mistakes_per_100",
        "delta:opening:black:caro-kann-defense",
    ]


def test_opening_slot_cap_and_total_cap_and_tie_breakers() -> None:
    cands = [
        SignalCandidate(
            signal_id=f"chronic:opening:white:op-{i}",
            category="opening",
            metric_key="chronic_weak_opening",
            direction="persistent_pattern",
            confidence="high",
            effect_ratio=3.0 - i * 0.1,
            unit="%",
            headline="h",
            detail="d",
            drilldown=_DUMMY_DD,
            opening_identity=("white", f"op-{i}"),
        )
        for i in range(4)
    ]
    # Add 5 non-opening signals with identical confidence & effect_ratio to test metric_priority
    for sid, cat, mkey in [
        ("delta:overall_score_pct", "results", "overall_score_pct"),
        ("delta:endgame_accuracy", "phase", "endgame_accuracy"),
        ("delta:middlegame_accuracy", "phase", "middlegame_accuracy"),
        ("delta:opening_accuracy", "phase", "opening_accuracy"),
        ("delta:defensive_save_pct", "defense", "defensive_save_pct"),
    ]:
        cands.append(
            SignalCandidate(
                signal_id=sid,
                category=cat,  # type: ignore[arg-type]
                metric_key=mkey,
                direction="improvement",
                confidence="moderate",
                effect_ratio=2.0,
                unit="pp",
                headline="h",
                detail="d",
                drilldown=_DUMMY_DD,
            )
        )

    ranked = select_and_rank_key_signals(cands)
    assert len(ranked) == 6
    assert sum(1 for s in ranked if s.category == "opening") == 2
    assert [s.signal_id for s in ranked] == [
        "chronic:opening:white:op-0",
        "chronic:opening:white:op-1",
        "delta:endgame_accuracy",
        "delta:middlegame_accuracy",
        "delta:opening_accuracy",
        "delta:defensive_save_pct",
    ]


def test_signal_nullability_contracts() -> None:
    delta = make_delta_candidate(
        signal_id="delta:endgame_accuracy",
        category="phase",
        metric_key="endgame_accuracy",
        confidence="moderate",
        recent_value=72.0,
        baseline_value=77.0,
        overall_value=75.0,
        sample_recent=20,
        sample_baseline=50,
        sample_overall=70,
        unit="pp",
        headline_fn=lambda *_: "h",
        detail_fn=lambda *_: "d",
        drilldown=_DUMMY_DD,
    )
    assert delta is not None
    assert delta.recent_value == 72.0 and delta.baseline_value == 77.0 and delta.delta == -5.0
    assert delta.sample_recent == 20 and delta.sample_baseline == 50
    assert (
        delta.comparison_value is None
        and delta.sample_comparison is None
        and delta.sample_games is None
    )

    chronic_conv = make_chronic_game_candidate(
        signal_id="chronic:winning_conversion",
        category="conversion",
        metric_key="chronic_low_conversion",
        confidence="moderate",
        overall_value=62.5,
        sample_overall=24,
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    assert chronic_conv is not None
    assert chronic_conv.overall_value == 62.5 and chronic_conv.sample_overall == 24
    assert (
        chronic_conv.recent_value is None
        and chronic_conv.baseline_value is None
        and chronic_conv.delta is None
    )
    assert chronic_conv.sample_recent is None and chronic_conv.sample_baseline is None
    assert chronic_conv.comparison_value is None and chronic_conv.sample_comparison is None

    chronic_tt = make_chronic_tt_penalty_candidate(
        confidence="high",
        tt_error_rate=22.0,
        normal_error_rate=10.0,
        tt_moves=180,
        normal_moves=600,
        tt_games=25,
        headline="h",
        detail="d",
        drilldown=_DUMMY_DD,
    )
    assert chronic_tt is not None
    assert chronic_tt.overall_value == 22.0
    assert chronic_tt.comparison_value == 10.0
    assert chronic_tt.delta == 12.0
    assert chronic_tt.sample_overall == 180
    assert chronic_tt.sample_comparison == 600
    assert chronic_tt.sample_games == 25
    assert chronic_tt.recent_value is None and chronic_tt.baseline_value is None
    assert chronic_tt.sample_recent is None and chronic_tt.sample_baseline is None
