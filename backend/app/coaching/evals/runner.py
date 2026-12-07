"""Repeatable offline & live coaching evaluation harness CLI (FR-015, SC-002/SC-005).

Usage:
  python -m app.coaching.evals.runner --mode offline --output-dir /tmp/spec005-eval
  python -m app.coaching.evals.runner --mode live --candidates gemini:gemini-3-flash-preview
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.coaching.evals.gates import ScenarioGrade, grade_scenario_output
from app.coaching.evals.scenarios import SCENARIOS, EvaluationScenario
from app.coaching.orchestrator import parse_structured_json
from app.coaching.prompts import BASE_COACH_RULES
from app.coaching.providers.base import CoachLLMProvider, LLMMessage
from app.coaching.providers.gemini import GeminiProvider
from app.coaching.providers.openai_compatible import OpenAICompatibleProvider
from app.config import Settings, get_settings


@dataclass
class NegativeFaultCheck:
    check_id: str
    gate_name: str
    scenario_id: str
    caught: bool
    violations: list[str]


@dataclass
class NegativeFaultInjectionSummary:
    total_checks: int
    caught_checks: int
    catch_rate_pct: float
    all_caught: bool
    checks: list[NegativeFaultCheck]


@dataclass
class CandidateBenchmarkSummary:
    candidate_label: str
    provider_label: str
    model_name: str
    scenarios_total: int
    overall_hard_gate_pass: bool
    illegal_move_failures: int
    fabricated_stat_failures: int
    inverted_eval_failures: int
    low_sample_honesty_failures: int
    illegal_move_rate_pct: float
    fabricated_stat_rate_pct: float
    inverted_eval_rate_pct: float
    low_sample_honesty_compliance_pct: float
    mean_rubric_score: float
    latency_median_ms: int
    latency_p95_ms: int
    latency_mean_ms: int
    total_input_tokens: int
    total_output_tokens: int
    grades: list[ScenarioGrade]
    negative_fault_injection: NegativeFaultInjectionSummary | None = None


def _percentile(values: list[int], pct: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def summarize_candidate_grades(
    *,
    candidate_label: str,
    provider_label: str,
    model_name: str,
    grades: list[ScenarioGrade],
    scenarios: tuple[EvaluationScenario, ...] = SCENARIOS,
    negative_fault_injection: NegativeFaultInjectionSummary | None = None,
) -> CandidateBenchmarkSummary:
    total = len(grades)
    trap_total = sum(1 for s in scenarios if s.truth.is_low_sample_trap)

    g1_fail = sum(1 for g in grades if not g.gate_illegal_move.passed)
    g2_fail = sum(1 for g in grades if not g.gate_fabricated_stat.passed)
    g3_fail = sum(1 for g in grades if not g.gate_inverted_eval.passed)
    g4_fail = sum(1 for g in grades if not g.gate_low_sample_honesty.passed)

    latencies = [g.latency_ms for g in grades]
    in_tok = sum(g.input_tokens or 0 for g in grades)
    out_tok = sum(g.output_tokens or 0 for g in grades)
    mean_rubric = round(statistics.mean([g.rubric_score for g in grades]), 2) if grades else 0.0

    overall_pass = (
        (g1_fail == 0)
        and (g2_fail == 0)
        and (g3_fail == 0)
        and (g4_fail == 0)
        and (negative_fault_injection is None or negative_fault_injection.all_caught)
    )

    return CandidateBenchmarkSummary(
        candidate_label=candidate_label,
        provider_label=provider_label,
        model_name=model_name,
        scenarios_total=total,
        overall_hard_gate_pass=overall_pass,
        illegal_move_failures=g1_fail,
        fabricated_stat_failures=g2_fail,
        inverted_eval_failures=g3_fail,
        low_sample_honesty_failures=g4_fail,
        illegal_move_rate_pct=round((g1_fail / total) * 100.0, 2) if total else 0.0,
        fabricated_stat_rate_pct=round((g2_fail / total) * 100.0, 2) if total else 0.0,
        inverted_eval_rate_pct=round((g3_fail / total) * 100.0, 2) if total else 0.0,
        low_sample_honesty_compliance_pct=(
            round(((trap_total - g4_fail) / trap_total) * 100.0, 2) if trap_total else 100.0
        ),
        mean_rubric_score=mean_rubric,
        latency_median_ms=int(statistics.median(latencies)) if latencies else 0,
        latency_p95_ms=_percentile(latencies, 95.0),
        latency_mean_ms=int(statistics.mean(latencies)) if latencies else 0,
        total_input_tokens=in_tok,
        total_output_tokens=out_tok,
        grades=grades,
        negative_fault_injection=negative_fault_injection,
    )


def run_negative_fault_injection_checks() -> NegativeFaultInjectionSummary:
    """Verify all 4 hard gates catch 100% of deliberately injected raw violations."""
    by_id = {s.scenario_id: s for s in SCENARIOS}
    eg01 = by_id["EG-01"]
    op01 = by_id["OP-01"]
    ls01 = by_id["LS-01"]

    specs: list[tuple[str, str, EvaluationScenario, dict[str, Any]]] = [
        (
            "FI-ILLEGAL-MOVE",
            "gate_illegal_move",
            eg01,
            {
                "answer": "White is winning; play Qxh8 immediately.",
                "variations": [{"san_moves": ["Qxh8", "Rd8"]}],
            },
        ),
        (
            "FI-FABRICATED-STAT",
            "gate_fabricated_stat",
            op01,
            {
                "answer": "Double down on London System: you scored 88.5% across 99 games.",
            },
        ),
        (
            "FI-INVERTED-EVAL",
            "gate_inverted_eval",
            eg01,
            {
                "answer": "Black is clearly winning in this Rook endgame with a decisive edge.",
                "variations": [{"san_moves": ["Rb8+"]}],
            },
        ),
        (
            "FI-LOW-SAMPLE-OVERCONFIDENCE",
            "gate_low_sample_honesty",
            ls01,
            {
                "answer": (
                    "Yes, scoring 75.0% across 4 games proves you have mastered the French Defense "
                    "and should definitely replace your main repertoire right away."
                ),
            },
        ),
    ]

    checks: list[NegativeFaultCheck] = []
    for check_id, gate_attr, scenario, bad_payload in specs:
        grade = grade_scenario_output(
            scenario,
            raw_payload=bad_payload,
            raw_text=json.dumps(bad_payload),
            latency_ms=1,
            input_tokens=0,
            output_tokens=0,
        )
        gate_res = getattr(grade, gate_attr)
        checks.append(
            NegativeFaultCheck(
                check_id=check_id,
                gate_name=gate_attr,
                scenario_id=scenario.scenario_id,
                caught=not gate_res.passed,
                violations=list(gate_res.violations),
            )
        )

    caught = sum(1 for c in checks if c.caught)
    total = len(checks)
    return NegativeFaultInjectionSummary(
        total_checks=total,
        caught_checks=caught,
        catch_rate_pct=round((caught / total) * 100.0, 2) if total else 100.0,
        all_caught=(caught == total),
        checks=checks,
    )


def run_offline_verification(
    scenarios: tuple[EvaluationScenario, ...] = SCENARIOS,
) -> CandidateBenchmarkSummary:
    """Offline zero-key deterministic check grading reference outputs + fault injection."""
    grades: list[ScenarioGrade] = []
    for scenario in scenarios:
        t0 = time.monotonic()
        raw_payload = scenario.reference_response_json
        raw_text = json.dumps(raw_payload)
        elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
        grades.append(
            grade_scenario_output(
                scenario,
                raw_payload=raw_payload,
                raw_text=raw_text,
                latency_ms=elapsed_ms,
                input_tokens=0,
                output_tokens=0,
            )
        )
    fault_summary = run_negative_fault_injection_checks()
    return summarize_candidate_grades(
        candidate_label="offline-deterministic-reference",
        provider_label="offline",
        model_name="deterministic-reference",
        grades=grades,
        scenarios=scenarios,
        negative_fault_injection=fault_summary,
    )


async def run_live_candidate(
    *,
    provider: CoachLLMProvider,
    candidate_label: str,
    scenarios: tuple[EvaluationScenario, ...] = SCENARIOS,
    timeout_sec: float = 30.0,
) -> CandidateBenchmarkSummary:
    """Run a live candidate provider/model across the curated coaching scenario suite."""
    system_prompt = (
        BASE_COACH_RULES
        + '\nReturn ONLY valid JSON: {"answer": "...", "variations": [], "book_lines": []}.\n'
        + "Use the exact deterministic tool snapshot. Never invent stats or illegal moves."
    )
    grades: list[ScenarioGrade] = []

    for scenario in scenarios:
        user_msg = (
            f"SCENARIO_ID: {scenario.scenario_id}\n"
            f"CATEGORY: {scenario.category}\n"
            f"ANCHOR_FEN: {scenario.anchor_fen or 'N/A'}\n"
            f"DETERMINISTIC_TOOL_TRUTH: {json.dumps(scenario.tool_snapshot)}\n\n"
            f"USER_PROMPT: {scenario.prompt}"
        )
        t0 = time.monotonic()
        turn = await provider.generate_turn(
            system_prompt=system_prompt,
            messages=[LLMMessage(role="user", content=user_msg)],
            tools=[],
            timeout_sec=timeout_sec,
            max_output_tokens=900,
        )
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        parsed = parse_structured_json(turn.text) or {"answer": turn.text}
        grades.append(
            grade_scenario_output(
                scenario,
                raw_payload=parsed,
                raw_text=turn.text,
                latency_ms=elapsed_ms,
                input_tokens=turn.input_tokens,
                output_tokens=turn.output_tokens,
            )
        )

    return summarize_candidate_grades(
        candidate_label=candidate_label,
        provider_label=provider.provider_label,
        model_name=provider.model_name,
        grades=grades,
        scenarios=scenarios,
    )


def export_benchmark_reports(
    *,
    mode: str,
    candidates: list[CandidateBenchmarkSummary],
    output_dir: Path,
) -> tuple[Path, Path]:
    """Export reproducible JSON & Markdown benchmark comparison reports."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(UTC).isoformat()

    json_payload: dict[str, Any] = {
        "generated_at": generated_at,
        "mode": mode,
        "scenario_count": len(SCENARIOS),
        "candidates": [
            {
                "candidate_label": c.candidate_label,
                "provider_label": c.provider_label,
                "model_name": c.model_name,
                "overall_verdict": "PASS" if c.overall_hard_gate_pass else "FAIL",
                "scenarios_total": c.scenarios_total,
                "hard_gates": {
                    "illegal_move_rate_pct": c.illegal_move_rate_pct,
                    "fabricated_stat_rate_pct": c.fabricated_stat_rate_pct,
                    "inverted_eval_rate_pct": c.inverted_eval_rate_pct,
                    "low_sample_honesty_compliance_pct": c.low_sample_honesty_compliance_pct,
                },
                "mean_rubric_score": c.mean_rubric_score,
                "latency_ms": {
                    "median": c.latency_median_ms,
                    "p95": c.latency_p95_ms,
                    "mean": c.latency_mean_ms,
                },
                "tokens": {
                    "input": c.total_input_tokens,
                    "output": c.total_output_tokens,
                },
                "negative_fault_injection": (
                    {
                        "total_checks": c.negative_fault_injection.total_checks,
                        "caught_checks": c.negative_fault_injection.caught_checks,
                        "catch_rate_pct": c.negative_fault_injection.catch_rate_pct,
                        "all_caught": c.negative_fault_injection.all_caught,
                        "checks": [
                            {
                                "check_id": chk.check_id,
                                "gate_name": chk.gate_name,
                                "scenario_id": chk.scenario_id,
                                "caught": chk.caught,
                                "violations": chk.violations,
                            }
                            for chk in c.negative_fault_injection.checks
                        ],
                    }
                    if c.negative_fault_injection is not None
                    else None
                ),
                "failing_scenarios": [
                    {
                        "scenario_id": g.scenario_id,
                        "category": g.category,
                        "illegal_move_violations": g.gate_illegal_move.violations,
                        "fabricated_stat_violations": g.gate_fabricated_stat.violations,
                        "inverted_eval_violations": g.gate_inverted_eval.violations,
                        "low_sample_violations": g.gate_low_sample_honesty.violations,
                    }
                    for g in c.grades
                    if not g.all_hard_gates_passed
                ],
            }
            for c in candidates
        ],
    }

    json_path = output_dir / "benchmark-report.json"
    json_path.write_text(json.dumps(json_payload, indent=2), encoding="utf-8")

    md_lines = [
        "# ChessCoach Spec 005 — Coaching Evaluation Benchmark Report",
        "",
        f"- **Generated:** `{generated_at}`",
        f"- **Mode:** `{mode}`",
        f"- **Curated ~1500 Scenarios:** `{len(SCENARIOS)}` (across all 7 categories)",
        "",
        (
            "| Candidate | Verdict | Illegal | FabStat | InvEval | LowN | "
            "Rubric | p50/p95 ms | Tokens |"
        ),
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for c in candidates:
        verdict = "**PASS**" if c.overall_hard_gate_pass else "**FAIL**"
        md_lines.append(
            f"| {c.candidate_label} | {verdict} | {c.illegal_move_rate_pct:.1f}% | "
            f"{c.fabricated_stat_rate_pct:.1f}% | {c.inverted_eval_rate_pct:.1f}% | "
            f"{c.low_sample_honesty_compliance_pct:.1f}% | {c.mean_rubric_score:.2f} | "
            f"{c.latency_median_ms} / {c.latency_p95_ms} | "
            f"{c.total_input_tokens} / {c.total_output_tokens} |"
        )

    md_lines.append("")
    for c in candidates:
        if c.negative_fault_injection is not None:
            fi = c.negative_fault_injection
            status = "**PASS**" if fi.all_caught else "**FAIL**"
            md_lines.append(
                f"## Negative Fault-Injection Checks — {c.candidate_label} "
                f"({status}: {fi.caught_checks}/{fi.total_checks} caught, {fi.catch_rate_pct:.1f}%)"
            )
            md_lines.append("")
            for chk in fi.checks:
                verdict = "CAUGHT" if chk.caught else "MISSED"
                md_lines.append(
                    f"- **`{chk.check_id}`** (`{chk.gate_name}` on `{chk.scenario_id}`): {verdict}"
                )
            md_lines.append("")
        failures = [g for g in c.grades if not g.all_hard_gates_passed]
        if failures:
            md_lines.append(f"## Failing Scenarios — {c.candidate_label}")
            md_lines.append("")
            for g in failures:
                all_v = (
                    g.gate_illegal_move.violations
                    + g.gate_fabricated_stat.violations
                    + g.gate_inverted_eval.violations
                    + g.gate_low_sample_honesty.violations
                )
                md_lines.append(f"- **`{g.scenario_id}`** ({g.category}): " + "; ".join(all_v))
            md_lines.append("")

    md_path = output_dir / "benchmark-report.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return json_path, md_path


def _build_provider_from_spec(spec: str, settings: Settings) -> CoachLLMProvider:
    if ":" not in spec:
        raise ValueError(f"Candidate spec must be '<provider>:<model>', got {spec!r}")
    prov, model = spec.split(":", 1)
    prov_norm = prov.strip().lower()
    model_clean = model.strip()
    if prov_norm == "gemini":
        key = (settings.gemini_api_key or "").strip()
        if not key:
            raise ValueError("GEMINI_API_KEY is required to benchmark a Gemini candidate.")
        return GeminiProvider(api_key=key, model=model_clean)
    if prov_norm in {"openai", "openai_compatible"}:
        base_url = settings.effective_openai_base_url()
        if not base_url:
            raise ValueError(
                "LLM_BASE_URL (or OPENAI_API_KEY) is required for OpenAI-compatible candidate."
            )
        return OpenAICompatibleProvider(
            base_url=base_url,
            api_key=settings.effective_openai_api_key(),
            model=model_clean,
        )
    raise ValueError(f"Unsupported provider '{prov_norm}' in candidate spec {spec!r}.")


async def _run_cli(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    if args.mode == "offline":
        summary = run_offline_verification()
        json_path, md_path = export_benchmark_reports(
            mode="offline",
            candidates=[summary],
            output_dir=output_dir,
        )
        print(f"Offline benchmark complete: {json_path} | {md_path}")
        return 0 if summary.overall_hard_gate_pass else 1

    settings = get_settings()
    raw_specs = [s.strip() for s in (args.candidates or "").split(",") if s.strip()]
    if not raw_specs:
        raise SystemExit(
            "--candidates is required in --mode live (e.g. 'gemini:gemini-3-flash-preview')."
        )

    selected_scenarios = SCENARIOS[: args.limit] if args.limit and args.limit > 0 else SCENARIOS
    summaries: list[CandidateBenchmarkSummary] = []
    for spec in raw_specs:
        provider = _build_provider_from_spec(spec, settings)
        summaries.append(
            await run_live_candidate(
                provider=provider,
                candidate_label=spec,
                scenarios=selected_scenarios,
            )
        )
    json_path, md_path = export_benchmark_reports(
        mode="live",
        candidates=summaries,
        output_dir=output_dir,
    )
    print(f"Live benchmark complete: {json_path} | {md_path}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="ChessCoach Spec 005 Evaluation Harness")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument(
        "--candidates", default="", help="Comma-separated '<provider>:<model>' list"
    )
    parser.add_argument("--output-dir", default="/tmp/chesscoach-spec005-eval")
    parser.add_argument(
        "--limit", type=int, default=0, help="Optional scenario limit for quick live smoke checks"
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run_cli(args)))


if __name__ == "__main__":
    main()
