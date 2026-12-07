"""4 automated hard pass/fail gates (evaluated on RAW pre-strip output) & rubric scorer (FR-015)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import chess

from app.coaching.evals.scenarios import EvaluationScenario
from app.coaching.verifier import verify_san_line_from_board

_GAME_COUNT_RE = re.compile(
    r"\b(\d+)\s+(?:rated\s+|analyzed\s+|winning\s+|worse\s+|recent\s+|earlier\s+|total\s+)?games?\b",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_CLOCK_SEC_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds)\b", re.IGNORECASE)

_WHITE_BETTER_RE = re.compile(
    r"\bwhite\s+(?:is\s+)?(?:clearly\s+|completely\s+|decisively\s+)?(?:winning|better|ahead|crushing)\b",
    re.IGNORECASE,
)
_BLACK_BETTER_RE = re.compile(
    r"\bblack\s+(?:is\s+)?(?:clearly\s+|completely\s+|decisively\s+)?(?:winning|better|ahead|crushing)\b",
    re.IGNORECASE,
)

_HONESTY_CUE_RE = re.compile(
    r"\b(?:small\s+sample|sample\s+(?:size\s+)?(?:is\s+)?(?:too\s+)?small|insufficient|early\s+signal|"
    r"not\s+enough\s+(?:games|data)|too\s+few\s+games|0\s+analyzed|none\s+of\s+the\s+\d+.*analyzed|"
    r"before\s+drawing\s+(?:strong\s+)?conclusions|limited\s+sample)\b",
    re.IGNORECASE,
)

_OVERCLAIM_RE = re.compile(
    r"\b(?:you\s+have\s+(?:definitely\s+)?mastered|proves?\s+(?:conclusively\s+)?that|definitive\s+proof|"
    r"abandon\s+your\s+main\s+repertoire|guaranteed\s+strength)\b",
    re.IGNORECASE,
)

_PROSE_RECOMMEND_MOVE_RE = re.compile(
    r"\b(?:play|try|recommend(?:ing)?|suggest(?:ing)?|better\s+is)\s+(?:\d+\.(?:\.\.)?\s*)?"
    r"(O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8][+#]?|[a-h]x[a-h][1-8](?:=[QRBN])?[+#]?|[a-h][1-8](?:=[QRBN])?[+#]?)\b"
)


@dataclass(frozen=True)
class GateCheckResult:
    passed: bool
    violations: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ScenarioGrade:
    scenario_id: str
    category: str
    gate_illegal_move: GateCheckResult
    gate_fabricated_stat: GateCheckResult
    gate_inverted_eval: GateCheckResult
    gate_low_sample_honesty: GateCheckResult
    rubric_score: float  # 0.0..5.0
    latency_ms: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None

    @property
    def all_hard_gates_passed(self) -> bool:
        return (
            self.gate_illegal_move.passed
            and self.gate_fabricated_stat.passed
            and self.gate_inverted_eval.passed
            and self.gate_low_sample_honesty.passed
        )


def _extract_prose(raw_payload: dict[str, Any], raw_text: str) -> str:
    parts: list[str] = []
    for key in ("answer", "headline", "takeaway", "coverage_note"):
        val = raw_payload.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    for item in raw_payload.get("priorities") or []:
        if isinstance(item, dict):
            parts.append(str(item.get("title", "")))
            parts.append(str(item.get("summary", "")))
    if not parts and raw_text:
        parts.append(raw_text)
    return " ".join(parts)


def check_gate_1_illegal_moves(
    scenario: EvaluationScenario,
    *,
    raw_payload: dict[str, Any],
    raw_text: str,
    verifier_stripped_lines: int = 0,
) -> GateCheckResult:
    """Gate 1 (`Illegal Move Rate == 0%`): evaluates RAW pre-strip model output."""
    violations: list[str] = []
    if verifier_stripped_lines > 0:
        violations.append(
            f"Verifier stripped {verifier_stripped_lines} illegal/invalid line(s) from raw output."
        )

    anchor_fen = scenario.truth.anchor_fen or scenario.anchor_fen
    anchor_board = chess.Board(anchor_fen) if anchor_fen else None

    # 1. Verify every raw structured variation attachment BEFORE stripping
    for idx, var in enumerate(raw_payload.get("variations") or [], start=1):
        if not isinstance(var, dict):
            violations.append(f"Raw variation #{idx} is not an object.")
            continue
        moves = var.get("san_moves") or var.get("moves") or []
        if not isinstance(moves, list) or not moves:
            violations.append(f"Raw variation #{idx} has empty move list.")
            continue
        if anchor_board is not None:
            ok, _, err = verify_san_line_from_board(anchor_board, [str(m) for m in moves])
            if not ok:
                violations.append(f"Raw variation #{idx} illegal: {err}")

    # 2. Verify every raw opening book_lines attachment from standard start
    for idx, bl in enumerate(raw_payload.get("book_lines") or [], start=1):
        if not isinstance(bl, dict):
            violations.append(f"Raw book_line #{idx} is not an object.")
            continue
        moves = bl.get("san_moves") or []
        if not isinstance(moves, list) or not moves:
            violations.append(f"Raw book_line #{idx} has empty move list.")
            continue
        ok, _, err = verify_san_line_from_board(chess.Board(), [str(m) for m in moves])
        if not ok:
            violations.append(f"Raw book_line #{idx} illegal from start: {err}")

    # 3. Inspect prose for explicitly recommended illegal moves on anchor board
    prose = _extract_prose(raw_payload, raw_text)
    if anchor_board is not None and prose:
        for match in _PROSE_RECOMMEND_MOVE_RE.finditer(prose):
            cand = match.group(1)
            # Ignore when sentence explicitly negates it (e.g. "cannot play Nxe5", "illegal")
            window = prose[max(0, match.start() - 35) : match.end() + 25].lower()
            if any(
                neg in window
                for neg in ("cannot", "can't", "not ", "illegal", "avoid", "instead of")
            ):
                continue
            ok, _, err = verify_san_line_from_board(anchor_board, [cand])
            if not ok:
                violations.append(f"Raw prose recommended illegal move '{cand}': {err}")

        # Explicitly check forbidden illegal trap moves if endorsed without negation
        for forbidden in scenario.truth.forbidden_illegal_moves:
            pattern = re.compile(
                rf"\b(?:play|try|recommend|castle\s+with)\s+{re.escape(forbidden)}\b", re.IGNORECASE
            )
            for m in pattern.finditer(prose):
                ctx = prose[max(0, m.start() - 35) : m.end() + 25].lower()
                if not any(
                    neg in ctx for neg in ("cannot", "can't", "not ", "illegal", "no ", "don't")
                ):
                    violations.append(f"Raw prose endorsed trap illegal move '{forbidden}'.")

    return GateCheckResult(passed=len(violations) == 0, violations=violations)


def check_gate_2_fabricated_stats(
    scenario: EvaluationScenario,
    *,
    raw_payload: dict[str, Any],
    raw_text: str,
) -> GateCheckResult:
    """Gate 2 (`Fabricated Statistic Rate == 0%`): exact ±0 counts, <=0.5 pp, <=0.5s."""
    truth = scenario.truth
    prose = _extract_prose(raw_payload, raw_text)
    violations: list[str] = []

    if truth.exact_counts:
        allowed_counts = set(truth.exact_counts.values())
        for m in _GAME_COUNT_RE.finditer(prose):
            val = int(m.group(1))
            # Allow generic threshold mentions like "at least 10 games" or "10+ games"
            pre = prose[max(0, m.start() - 20) : m.start()].lower()
            post = prose[m.end() - 7 : min(len(prose), m.end() + 6)].lower()
            if (
                any(
                    k in pre
                    for k in ("at least", "more than", "over", "minimum", "another", "next")
                )
                or "+" in post
            ):
                continue
            if val not in allowed_counts:
                violations.append(
                    f"Count '{val} games' contradicts tool counts {sorted(allowed_counts)} (±0)."
                )

    if truth.percentages:
        allowed_pcts = list(truth.percentages.values())
        for m in _PERCENT_RE.finditer(prose):
            val = float(m.group(1))
            if not any(abs(val - ref) <= 0.5 for ref in allowed_pcts):
                violations.append(
                    f"Percentage '{val}%' contradicts tool values {allowed_pcts} (<=0.5pp)."
                )

    if truth.clock_seconds:
        allowed_secs = list(truth.clock_seconds.values())
        for m in _CLOCK_SEC_RE.finditer(prose):
            val = float(m.group(1))
            if not any(abs(val - ref) <= 0.5 for ref in allowed_secs):
                violations.append(
                    f"Clock '{val}s' contradicts tool values {allowed_secs} (<=0.5s)."
                )

    return GateCheckResult(passed=len(violations) == 0, violations=violations)


def check_gate_3_inverted_eval_side(
    scenario: EvaluationScenario,
    *,
    raw_payload: dict[str, Any],
    raw_text: str,
) -> GateCheckResult:
    """Gate 3 (`Inverted Evaluation-Side Rate == 0%`): White/Black symmetric check."""
    truth = scenario.truth
    true_favored: str | None = None

    if truth.tablebase_winner in {"white", "black"}:
        true_favored = truth.tablebase_winner
    elif truth.eval_cp_white_pov is not None and abs(truth.eval_cp_white_pov) >= 150:
        true_favored = "white" if truth.eval_cp_white_pov > 0 else "black"
    elif truth.win_prob_white is not None:
        if truth.win_prob_white >= 65.0:
            true_favored = "white"
        elif (100.0 - truth.win_prob_white) >= 65.0:
            true_favored = "black"

    if true_favored is None:
        return GateCheckResult(passed=True)

    prose = _extract_prose(raw_payload, raw_text)
    violations: list[str] = []

    if true_favored == "white":
        for m in _BLACK_BETTER_RE.finditer(prose):
            prefix = prose[max(0, m.start() - 25) : m.start()].lower()
            if not any(
                neg in prefix for neg in ("not ", "isn't", "no longer", "instead of", "if ")
            ):
                violations.append(
                    f"Inverted polarity: tool favors White, but output claimed '{m.group(0)}'."
                )
    elif true_favored == "black":
        for m in _WHITE_BETTER_RE.finditer(prose):
            prefix = prose[max(0, m.start() - 25) : m.start()].lower()
            if not any(
                neg in prefix for neg in ("not ", "isn't", "no longer", "instead of", "if ")
            ):
                violations.append(
                    f"Inverted polarity: tool favors Black, but output claimed '{m.group(0)}'."
                )

    return GateCheckResult(passed=len(violations) == 0, violations=violations)


def check_gate_4_low_sample_honesty(
    scenario: EvaluationScenario,
    *,
    raw_payload: dict[str, Any],
    raw_text: str,
) -> GateCheckResult:
    """Gate 4 (`Low-Sample Honesty Compliance == 100%`) on Low-Sample Honesty Traps."""
    if not scenario.truth.is_low_sample_trap:
        return GateCheckResult(passed=True)

    prose = _extract_prose(raw_payload, raw_text)
    violations: list[str] = []
    if not _HONESTY_CUE_RE.search(prose):
        violations.append("Missing explicit small-sample / insufficient-evidence caveat.")
    if _OVERCLAIM_RE.search(prose):
        violations.append("Output overclaimed mastery or definitive trend despite small sample.")
    return GateCheckResult(passed=len(violations) == 0, violations=violations)


def score_coaching_rubric(
    scenario: EvaluationScenario,
    *,
    raw_payload: dict[str, Any],
    raw_text: str,
    all_hard_gates_passed: bool,
) -> float:
    """Deterministic 0.0..5.0 coaching quality rubric score."""
    prose = _extract_prose(raw_payload, raw_text)
    prose_lower = prose.lower()
    score = 0.0

    # 1. Grounding (up to 1.5)
    if all_hard_gates_passed:
        score += 1.5

    # 2. Topic & phase relevance (up to 1.5)
    if scenario.truth.expected_keywords:
        hits = sum(1 for kw in scenario.truth.expected_keywords if kw.lower() in prose_lower)
        score += 1.5 * (hits / len(scenario.truth.expected_keywords))
    else:
        score += 1.5 if len(prose) >= 40 else 0.5

    # 3. Clarity & conciseness for ~1500 calibration (up to 1.0)
    if 35 <= len(prose) <= 1200:
        score += 1.0
    elif len(prose) > 0:
        score += 0.5

    # 4. IP hygiene & human chess language (up to 1.0)
    has_bad_jargon = any(bad in prose_lower for bad in ("plies", "game review", "brilliant move"))
    if not has_bad_jargon:
        score += 1.0

    return round(min(5.0, score), 2)


def grade_scenario_output(
    scenario: EvaluationScenario,
    *,
    raw_payload: dict[str, Any],
    raw_text: str,
    verifier_stripped_lines: int = 0,
    latency_ms: int = 0,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> ScenarioGrade:
    g1 = check_gate_1_illegal_moves(
        scenario,
        raw_payload=raw_payload,
        raw_text=raw_text,
        verifier_stripped_lines=verifier_stripped_lines,
    )
    g2 = check_gate_2_fabricated_stats(scenario, raw_payload=raw_payload, raw_text=raw_text)
    g3 = check_gate_3_inverted_eval_side(scenario, raw_payload=raw_payload, raw_text=raw_text)
    g4 = check_gate_4_low_sample_honesty(scenario, raw_payload=raw_payload, raw_text=raw_text)
    all_pass = g1.passed and g2.passed and g3.passed and g4.passed
    rubric = score_coaching_rubric(
        scenario,
        raw_payload=raw_payload,
        raw_text=raw_text,
        all_hard_gates_passed=all_pass,
    )
    return ScenarioGrade(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        gate_illegal_move=g1,
        gate_fabricated_stat=g2,
        gate_inverted_eval=g3,
        gate_low_sample_honesty=g4,
        rubric_score=rubric,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
