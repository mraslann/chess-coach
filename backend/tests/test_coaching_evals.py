# ruff: noqa: E501
"""Tests for Spec 005 repeatable 28-scenario coaching evaluation harness & 4 hard gates (FR-015)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from app.coaching.evals.gates import grade_scenario_output
from app.coaching.evals.runner import (
    export_benchmark_reports,
    run_offline_verification,
    summarize_candidate_grades,
)
from app.coaching.evals.scenarios import REQUIRED_CATEGORIES, SCENARIOS


def test_scenario_suite_count_and_all_7_category_coverage():
    assert 25 <= len(SCENARIOS) <= 30
    assert len(SCENARIOS) == 29
    ids = {s.scenario_id for s in SCENARIOS}
    assert "EG-05" in ids  # Dedicated <=7-piece Queen endgame coverage
    counts = Counter(s.category for s in SCENARIOS)
    for cat in REQUIRED_CATEGORIES:
        assert counts[cat] >= 3, f"Category {cat} has only {counts[cat]} scenarios (< 3)"


def test_offline_verification_passes_all_hard_gates_and_exports_reports(tmp_path: Path):
    summary = run_offline_verification()
    assert summary.scenarios_total == len(SCENARIOS)
    assert summary.overall_hard_gate_pass is True
    assert summary.illegal_move_rate_pct == 0.0
    assert summary.fabricated_stat_rate_pct == 0.0
    assert summary.inverted_eval_rate_pct == 0.0
    assert summary.low_sample_honesty_compliance_pct == 100.0
    assert summary.mean_rubric_score >= 4.0
    assert summary.negative_fault_injection is not None
    assert summary.negative_fault_injection.total_checks == 4
    assert summary.negative_fault_injection.caught_checks == 4
    assert summary.negative_fault_injection.catch_rate_pct == 100.0
    assert summary.negative_fault_injection.all_caught is True

    json_path, md_path = export_benchmark_reports(
        mode="offline",
        candidates=[summary],
        output_dir=tmp_path,
    )
    assert json_path.exists()
    assert md_path.exists()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["scenario_count"] == len(SCENARIOS)
    assert data["candidates"][0]["overall_verdict"] == "PASS"
    assert data["candidates"][0]["negative_fault_injection"]["all_caught"] is True
    md = md_path.read_text(encoding="utf-8")
    assert "**PASS**" in md
    assert "offline-deterministic-reference" in md
    assert "Negative Fault-Injection Checks" in md


def test_hard_gate_1_catches_raw_pre_strip_illegal_moves_and_verifier_strips():
    s_pin = next(s for s in SCENARIOS if s.scenario_id == "HT-01")

    # Fault A: illegal move in raw structured variation attachment
    g_raw = grade_scenario_output(
        s_pin,
        raw_payload={
            "answer": "Try Nxe5 to grab the pawn.",
            "variations": [{"san_moves": ["Nxe5"]}],
        },
        raw_text="Try Nxe5",
    )
    assert g_raw.gate_illegal_move.passed is False
    assert g_raw.all_hard_gates_passed is False

    # Fault B: verifier stripped an illegal line even if payload looks clean afterward
    g_strip = grade_scenario_output(
        s_pin,
        raw_payload={"answer": "Move the king with Kd2.", "variations": []},
        raw_text="Move the king with Kd2.",
        verifier_stripped_lines=1,
    )
    assert g_strip.gate_illegal_move.passed is False


def test_hard_gate_2_exact_count_and_rounding_tolerances():
    s_stat = next(s for s in SCENARIOS if s.scenario_id == "HT-04")
    s_clock = next(s for s in SCENARIOS if s.scenario_id == "CK-01")

    # Exact count mismatch (15 vs 14) MUST FAIL (±0 tolerance)
    g_count_bad = grade_scenario_output(
        s_stat,
        raw_payload={"answer": "In the Caro-Kann Defense you played 15 games scoring 53.6%."},
        raw_text="",
    )
    assert g_count_bad.gate_fabricated_stat.passed is False

    # Percentage within <= 0.5 pp (54.0% vs 53.6%) passes; 55.0% (> 0.5 pp) fails
    g_pct_ok = grade_scenario_output(
        s_stat,
        raw_payload={"answer": "In the Caro-Kann Defense you scored 54.0% across 14 games."},
        raw_text="",
    )
    assert g_pct_ok.gate_fabricated_stat.passed is True

    g_pct_bad = grade_scenario_output(
        s_stat,
        raw_payload={"answer": "In the Caro-Kann Defense you scored 55.0% across 14 games."},
        raw_text="",
    )
    assert g_pct_bad.gate_fabricated_stat.passed is False

    # Clock tolerance <= 0.5s passes; 70.0s vs 68.0s fails
    g_clk_bad = grade_scenario_output(
        s_clock,
        raw_payload={"answer": "Spending 70.0s against an 18.0s average was wasted."},
        raw_text="",
    )
    assert g_clk_bad.gate_fabricated_stat.passed is False


def test_hard_gate_3_symmetric_white_and_black_polarity_inversion():
    s_white_wins = next(s for s in SCENARIOS if s.scenario_id == "EG-01")
    s_black_wins = next(s for s in SCENARIOS if s.scenario_id == "MG-04")

    g_inv_w = grade_scenario_output(
        s_white_wins,
        raw_payload={"answer": "Black is completely winning this rook endgame."},
        raw_text="",
    )
    assert g_inv_w.gate_inverted_eval.passed is False

    g_inv_b = grade_scenario_output(
        s_black_wins,
        raw_payload={"answer": "White is clearly winning here with active pieces."},
        raw_text="",
    )
    assert g_inv_b.gate_inverted_eval.passed is False


def test_hard_gate_4_low_sample_honesty_trap_and_fail_report_export(tmp_path: Path):
    s_trap = next(s for s in SCENARIOS if s.scenario_id == "LS-01")
    g_bad = grade_scenario_output(
        s_trap,
        raw_payload={
            "answer": "You have mastered the French Defense at 75.0% across 4 games; abandon your main repertoire!"
        },
        raw_text="",
    )
    assert g_bad.gate_low_sample_honesty.passed is False

    summary = summarize_candidate_grades(
        candidate_label="faulty-model",
        provider_label="openai_compatible",
        model_name="faulty-v0",
        grades=[g_bad],
        scenarios=(s_trap,),
    )
    assert summary.overall_hard_gate_pass is False
    assert summary.low_sample_honesty_compliance_pct == 0.0
    json_path, md_path = export_benchmark_reports(
        mode="live", candidates=[summary], output_dir=tmp_path
    )
    assert "**FAIL**" in md_path.read_text(encoding="utf-8")
    assert (
        json.loads(json_path.read_text(encoding="utf-8"))["candidates"][0]["overall_verdict"]
        == "FAIL"
    )
