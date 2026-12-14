/**
 * Pure deterministic 8-rule Overview-to-Move deep-link target selector (FR-013).
 *
 * Scans recorded moves 1..N using canonical player-perspective win probability:
 *   player_win_prob = eval_win_prob_white (White) | 100.0 - eval_win_prob_white (Black).
 */

import type {
  GameDetail,
  GameDrilldownDescriptor,
  GamePly,
  MovePhase,
  PlayerColor,
} from "../api/types";
import { buildMovePairRows } from "../utils/format";

export type DeepLinkReasonCode =
  | "strategic_motif"
  | "tactical_motif"
  | "error_nature"
  | "endgame_type_slip"
  | "endgame_type_entry"
  | "winning_slip"
  | "winning_breakthrough"
  | "defense_drop"
  | "defense_low_point"
  | "time_trouble_blunder"
  | "time_trouble_mistake"
  | "time_trouble_critical"
  | "time_trouble_move"
  | "phase_turning_point"
  | "opening_turning_point"
  | "critical_moment"
  | "fallback_final";

const STRATEGIC_MOTIF_HINTS: Record<string, string> = {
  gave_up_bishop_pair_open: "Gave up bishop pair in open position",
  weakened_castled_king: "Weakened castled king shield",
  traded_down_when_behind: "Traded down while behind",
  avoided_simplification_when_ahead: "Missed winning simplification",
  bad_endgame_transition: "Bad endgame transition",
  delayed_development_or_castling: "Delayed development or castling",
};

const TACTICAL_MOTIF_HINTS: Record<string, string> = {
  missed_or_allowed_mate: "Checkmate in 1–2 oversight",
  back_rank_weakness: "Back-rank weakness",
  hung_piece: "Undefended piece",
  fork_or_double_attack: "Fork or double attack",
};

const ERROR_NATURE_HINTS: Record<string, string> = {
  one_move_tactical_oversight: "One-move tactical oversight",
  quiet_positional_leak: "Quiet positional leak",
  deeper_calculation_error: "Deeper calculation error",
};

export interface DeepLinkTarget {
  targetPly: number;
  reasonCode: DeepLinkReasonCode;
  contextHint: string | null;
}

const WINNING_THRESHOLD = 85.0;
const WORSE_THRESHOLD = 20.0;

export function playerWinProb(
  evalWinProbWhite: number | null | undefined,
  playerColor: PlayerColor
): number | null {
  if (
    evalWinProbWhite === null ||
    evalWinProbWhite === undefined ||
    !Number.isFinite(evalWinProbWhite)
  ) {
    return null;
  }
  const raw =
    playerColor === "white" ? evalWinProbWhite : 100.0 - evalWinProbWhite;
  return Math.max(0, Math.min(100, raw));
}

function buildMoveNumberMap(detail: GameDetail): Map<number, number> {
  const rows = buildMovePairRows(detail.plies, detail.initial_fen);
  const map = new Map<number, number>();
  for (const row of rows) {
    if (row.white) map.set(row.white.ply_number, row.moveNumber);
    if (row.black) map.set(row.black.ply_number, row.moveNumber);
  }
  return map;
}

function formatMoveHint(
  ply: GamePly,
  moveNumberMap: Map<number, number>,
  reasonLabel: string
): string {
  const moveNum =
    moveNumberMap.get(ply.ply_number) ??
    Math.max(1, Math.ceil(ply.ply_number / 2));
  return `Move ${moveNum} — ${reasonLabel}`;
}

function maxWinProbLossPly(candidates: GamePly[]): GamePly | null {
  let best: GamePly | null = null;
  let bestLoss = -1;
  for (const ply of candidates) {
    const loss =
      ply.win_prob_loss !== null &&
      ply.win_prob_loss !== undefined &&
      Number.isFinite(ply.win_prob_loss)
        ? ply.win_prob_loss
        : 0;
    if (best === null || loss > bestLoss) {
      best = ply;
      bestLoss = loss;
    }
    // Strictly '>' preserves earliest-move tie-break because candidates are ordered 1..N.
  }
  return best;
}

function phaseLabel(phase: MovePhase): string {
  if (phase === "opening") return "Opening";
  if (phase === "middlegame") return "Middlegame";
  return "Endgame";
}

function fallbackFinal(detail: GameDetail): DeepLinkTarget {
  return {
    targetPly: detail.plies.length,
    reasonCode: "fallback_final",
    contextHint: null,
  };
}

function resolveUnconvertedWinning(
  detail: GameDetail,
  moveNumbers: Map<number, number>
): DeepLinkTarget | null {
  const plies = detail.plies;
  const firstWinIdx = plies.findIndex((p) => {
    const wp = playerWinProb(p.eval_win_prob_white, detail.player_color);
    return wp !== null && wp >= WINNING_THRESHOLD;
  });
  if (firstWinIdx < 0) return null;

  // Rule 1 primary: earliest linked-player move at or after first >=85% where post-move <85% and win_prob_loss >=10
  for (let i = firstWinIdx; i < plies.length; i += 1) {
    const p = plies[i];
    if (p.side_to_move !== detail.player_color) continue;
    const wp = playerWinProb(p.eval_win_prob_white, detail.player_color);
    const loss = p.win_prob_loss ?? 0;
    if (wp !== null && wp < WINNING_THRESHOLD && loss >= 10.0) {
      return {
        targetPly: p.ply_number,
        reasonCode: "winning_slip",
        contextHint: formatMoveHint(
          p,
          moveNumbers,
          "Winning advantage slipped"
        ),
      };
    }
  }

  // Rule 1 fallback 1: linked-player move at or after first >=85% with largest win_prob_loss (earliest tie-break)
  const playerMovesAfter = plies
    .slice(firstWinIdx)
    .filter((p) => p.side_to_move === detail.player_color);
  const worstAfter = maxWinProbLossPly(playerMovesAfter);
  if (worstAfter) {
    return {
      targetPly: worstAfter.ply_number,
      reasonCode: "winning_slip",
      contextHint: formatMoveHint(
        worstAfter,
        moveNumbers,
        "Winning advantage slipped"
      ),
    };
  }

  // Rule 1 fallback 2: earliest move reaching >= 85%
  const peakPly = plies[firstWinIdx];
  return {
    targetPly: peakPly.ply_number,
    reasonCode: "winning_breakthrough",
    contextHint: formatMoveHint(
      peakPly,
      moveNumbers,
      "Peak winning position"
    ),
  };
}

export function resolveDeepLinkTarget(
  detail: GameDetail,
  drilldown: GameDrilldownDescriptor | null | undefined
): DeepLinkTarget {
  const plies = detail.plies;
  const hasAnalysis =
    detail.analysis_status === "analyzed" || Boolean(detail.analysis_summary);
  if (!drilldown || !hasAnalysis || plies.length === 0) {
    return fallbackFinal(detail);
  }

  const moveNumbers = buildMoveNumberMap(detail);
  const playerColor = detail.player_color;
  const errorPatterns = detail.error_patterns ?? [];

  // Rule 0a (Spec 006): Strategic motif drill-down -> highest win_prob_loss matching motif ply
  if (drilldown.strategic_motif) {
    const matchingPlyNums = new Set(
      errorPatterns
        .filter(
          (p) =>
            p.pattern_kind === "strategic_motif" &&
            p.pattern_key === drilldown.strategic_motif
        )
        .map((p) => p.ply_number)
    );
    const matchingPlies = plies.filter(
      (p) => p.side_to_move === playerColor && matchingPlyNums.has(p.ply_number)
    );
    const chosen = maxWinProbLossPly(matchingPlies);
    if (chosen) {
      const hintLabel =
        STRATEGIC_MOTIF_HINTS[drilldown.strategic_motif] ?? "Strategic leak";
      return {
        targetPly: chosen.ply_number,
        reasonCode: "strategic_motif",
        contextHint: formatMoveHint(chosen, moveNumbers, hintLabel),
      };
    }
  }

  // Rule 0b-tactical (Spec 007): Tactical motif drill-down -> highest win_prob_loss matching tactical_motif ply
  if (drilldown.tactical_motif) {
    const matchingPlyNums = new Set(
      errorPatterns
        .filter(
          (p) =>
            p.pattern_kind === "tactical_motif" &&
            p.pattern_key === drilldown.tactical_motif
        )
        .map((p) => p.ply_number)
    );
    const matchingPlies = plies.filter(
      (p) => p.side_to_move === playerColor && matchingPlyNums.has(p.ply_number)
    );
    const chosen = maxWinProbLossPly(matchingPlies);
    if (chosen) {
      const hintLabel =
        TACTICAL_MOTIF_HINTS[drilldown.tactical_motif] ?? "Tactical oversight";
      return {
        targetPly: chosen.ply_number,
        reasonCode: "tactical_motif",
        contextHint: formatMoveHint(chosen, moveNumbers, hintLabel),
      };
    }
  }

  // Rule 0b (Spec 006): Error nature drill-down -> highest win_prob_loss matching error_nature ply
  if (drilldown.error_nature) {
    const matchingPlyNums = new Set(
      errorPatterns
        .filter(
          (p) =>
            p.pattern_kind === "error_nature" &&
            p.pattern_key === drilldown.error_nature
        )
        .map((p) => p.ply_number)
    );
    const matchingPlies = plies.filter(
      (p) => p.side_to_move === playerColor && matchingPlyNums.has(p.ply_number)
    );
    const chosen = maxWinProbLossPly(matchingPlies);
    if (chosen) {
      const hintLabel =
        ERROR_NATURE_HINTS[drilldown.error_nature] ?? "Key error";
      return {
        targetPly: chosen.ply_number,
        reasonCode: "error_nature",
        contextHint: formatMoveHint(chosen, moveNumbers, hintLabel),
      };
    }
  }

  // Rule 0c (Spec 006): Endgame Playbook drill-down (general OR winning_unconverted, P1-3)
  if (drilldown.endgame_type) {
    const egLabel = drilldown.endgame_type;
    const summaryEntryPly = detail.analysis_summary?.endgame_entry_ply ?? null;
    let firstEndgameIdx =
      summaryEntryPly !== null
        ? plies.findIndex((p) => p.ply_number >= summaryEntryPly)
        : plies.findIndex((p) => p.phase === "endgame");
    if (firstEndgameIdx < 0) {
      firstEndgameIdx = plies.findIndex((p) => p.phase === "endgame");
    }

    if (firstEndgameIdx >= 0) {
      const egPlies = plies.slice(firstEndgameIdx);
      const playerEgPlies = egPlies.filter((p) => p.side_to_move === playerColor);

      if (drilldown.endgame_conversion_bucket === "winning_unconverted") {
        // P1-3: include pre-move entry board B_{k-1} WP as initial >= 85% candidate
        const entryWpWhite =
          firstEndgameIdx === 0
            ? detail.analysis_summary?.initial_eval_win_prob_white
            : plies[firstEndgameIdx - 1]?.eval_win_prob_white;
        const entryPlayerWp = playerWinProb(entryWpWhite, playerColor);
        let sawWinning = entryPlayerWp !== null && entryPlayerWp >= WINNING_THRESHOLD;

        for (const p of egPlies) {
          const wp = playerWinProb(p.eval_win_prob_white, playerColor);
          if (sawWinning && p.side_to_move === playerColor) {
            const loss = p.win_prob_loss ?? 0;
            if (wp !== null && wp < WINNING_THRESHOLD && loss >= 10.0) {
              return {
                targetPly: p.ply_number,
                reasonCode: "endgame_type_slip",
                contextHint: formatMoveHint(
                  p,
                  moveNumbers,
                  `${egLabel} endgame advantage slipped`
                ),
              };
            }
          }
          if (wp !== null && wp >= WINNING_THRESHOLD) {
            sawWinning = true;
          }
        }
      }

      const worstEgError = maxWinProbLossPly(
        playerEgPlies.filter((p) => (p.win_prob_loss ?? 0) >= 5.0)
      );
      if (worstEgError) {
        return {
          targetPly: worstEgError.ply_number,
          reasonCode: "endgame_type_slip",
          contextHint: formatMoveHint(
            worstEgError,
            moveNumbers,
            `${egLabel} endgame turning point`
          ),
        };
      }

      const entryPly = egPlies[0];
      return {
        targetPly: entryPly.ply_number,
        reasonCode: "endgame_type_entry",
        contextHint: formatMoveHint(
          entryPly,
          moveNumbers,
          `Entered ${egLabel} endgame`
        ),
      };
    }
  }

  // Rule 1: Unconverted winning games
  if (drilldown.conversion_bucket === "winning_unconverted") {
    return resolveUnconvertedWinning(detail, moveNumbers) ?? fallbackFinal(detail);
  }

  // Rule 2: Converted or all winning games
  if (
    drilldown.conversion_bucket === "winning_converted" ||
    drilldown.conversion_bucket === "winning_all"
  ) {
    if (
      drilldown.conversion_bucket === "winning_all" &&
      (detail.player_result === "draw" || detail.player_result === "loss")
    ) {
      return (
        resolveUnconvertedWinning(detail, moveNumbers) ?? fallbackFinal(detail)
      );
    }
    const firstWin = plies.find((p) => {
      const wp = playerWinProb(p.eval_win_prob_white, playerColor);
      return wp !== null && wp >= WINNING_THRESHOLD;
    });
    if (firstWin) {
      return {
        targetPly: firstWin.ply_number,
        reasonCode: "winning_breakthrough",
        contextHint: formatMoveHint(
          firstWin,
          moveNumbers,
          "Reached winning advantage"
        ),
      };
    }
    return fallbackFinal(detail);
  }

  // Rule 3: Defensive resilience
  if (
    drilldown.defense_bucket === "worse_lost" ||
    drilldown.defense_bucket === "worse_saved" ||
    drilldown.defense_bucket === "worse_all"
  ) {
    const isLostBranch =
      drilldown.defense_bucket === "worse_lost" ||
      (drilldown.defense_bucket === "worse_all" &&
        detail.player_result === "loss");

    if (isLostBranch) {
      const firstDrop = plies.find((p) => {
        const wp = playerWinProb(p.eval_win_prob_white, playerColor);
        return wp !== null && wp <= WORSE_THRESHOLD;
      });
      if (firstDrop) {
        return {
          targetPly: firstDrop.ply_number,
          reasonCode: "defense_drop",
          contextHint: formatMoveHint(
            firstDrop,
            moveNumbers,
            "Fell into a losing position"
          ),
        };
      }
      return fallbackFinal(detail);
    }

    // worse_saved OR worse_all on win/draw -> earliest move achieving min player_win_prob (<= 20%)
    let minPly: GamePly | null = null;
    let minWp = Number.POSITIVE_INFINITY;
    for (const p of plies) {
      const wp = playerWinProb(p.eval_win_prob_white, playerColor);
      if (wp !== null && wp <= WORSE_THRESHOLD && wp < minWp) {
        minWp = wp;
        minPly = p;
      }
    }
    if (minPly) {
      return {
        targetPly: minPly.ply_number,
        reasonCode: "defense_low_point",
        contextHint: formatMoveHint(
          minPly,
          moveNumbers,
          "Defensive low point"
        ),
      };
    }
    return fallbackFinal(detail);
  }

  // Rule 4: Time trouble
  if (drilldown.time_trouble_only) {
    const ttPlayerPlies = plies.filter(
      (p) => p.side_to_move === playerColor && p.is_time_trouble === true
    );
    const ttBlunder = ttPlayerPlies.find((p) => p.classification === "blunder");
    if (ttBlunder) {
      return {
        targetPly: ttBlunder.ply_number,
        reasonCode: "time_trouble_blunder",
        contextHint: formatMoveHint(
          ttBlunder,
          moveNumbers,
          "First low-clock blunder"
        ),
      };
    }
    const ttMistake = ttPlayerPlies.find((p) => p.classification === "mistake");
    if (ttMistake) {
      return {
        targetPly: ttMistake.ply_number,
        reasonCode: "time_trouble_mistake",
        contextHint: formatMoveHint(
          ttMistake,
          moveNumbers,
          "First low-clock mistake"
        ),
      };
    }
    const ttCritical = ttPlayerPlies.find((p) => p.is_critical === true);
    if (ttCritical) {
      return {
        targetPly: ttCritical.ply_number,
        reasonCode: "time_trouble_critical",
        contextHint: formatMoveHint(
          ttCritical,
          moveNumbers,
          "Low-clock critical moment"
        ),
      };
    }
    if (ttPlayerPlies.length > 0) {
      return {
        targetPly: ttPlayerPlies[0].ply_number,
        reasonCode: "time_trouble_move",
        contextHint: formatMoveHint(
          ttPlayerPlies[0],
          moveNumbers,
          "First low-clock move"
        ),
      };
    }
    return fallbackFinal(detail);
  }

  // Rule 5: Targeted phase
  if (drilldown.phase_present) {
    const targetPhase = drilldown.phase_present;
    const phasePlies = plies.filter((p) => p.phase === targetPhase);
    if (phasePlies.length === 0) return fallbackFinal(detail);

    const playerPhasePlies = phasePlies.filter(
      (p) => p.side_to_move === playerColor
    );
    const criticalPlayerPhase = playerPhasePlies.filter(
      (p) => p.is_critical === true
    );
    const chosen =
      maxWinProbLossPly(criticalPlayerPhase) ??
      maxWinProbLossPly(playerPhasePlies) ??
      phasePlies[0];

    return {
      targetPly: chosen.ply_number,
      reasonCode: "phase_turning_point",
      contextHint: formatMoveHint(
        chosen,
        moveNumbers,
        `${phaseLabel(targetPhase)} turning point`
      ),
    };
  }

  // Rule 6: Opening family (strictly BEFORE general analyzed Rule 7 so opening_family + analyzed_only is never shadowed)
  if (drilldown.opening_family) {
    const openingPlies = plies.filter((p) => p.phase === "opening");
    if (openingPlies.length === 0) {
      return fallbackFinal(detail);
    }
    const playerOpeningPlies = openingPlies.filter(
      (p) => p.side_to_move === playerColor
    );
    const firstOpeningCritical = playerOpeningPlies.find(
      (p) => p.is_critical === true
    );
    if (firstOpeningCritical) {
      return {
        targetPly: firstOpeningCritical.ply_number,
        reasonCode: "opening_turning_point",
        contextHint: formatMoveHint(
          firstOpeningCritical,
          moveNumbers,
          "Opening critical moment"
        ),
      };
    }
    const firstOpeningError = playerOpeningPlies.find(
      (p) => (p.win_prob_loss ?? 0) >= 10.0
    );
    if (firstOpeningError) {
      return {
        targetPly: firstOpeningError.ply_number,
        reasonCode: "opening_turning_point",
        contextHint: formatMoveHint(
          firstOpeningError,
          moveNumbers,
          "Opening turning point"
        ),
      };
    }
    const lastOpening = openingPlies[openingPlies.length - 1];
    return {
      targetPly: lastOpening.ply_number,
      reasonCode: "opening_turning_point",
      contextHint: formatMoveHint(
        lastOpening,
        moveNumbers,
        "End of opening phase"
      ),
    };
  }

  // Rule 7: Error / Accuracy / Tilt / Session / General analyzed drill-down (P1-3)
  if (
    drilldown.has_player_moves ||
    drilldown.analyzed_only ||
    Boolean(drilldown.tilt_bucket) ||
    Boolean(drilldown.session_bucket)
  ) {
    const playerPlies = plies.filter((p) => p.side_to_move === playerColor);
    const firstPlayerCritical = playerPlies.find((p) => p.is_critical === true);
    if (firstPlayerCritical) {
      return {
        targetPly: firstPlayerCritical.ply_number,
        reasonCode: "critical_moment",
        contextHint: formatMoveHint(
          firstPlayerCritical,
          moveNumbers,
          "First critical moment"
        ),
      };
    }
    const firstAnyCritical = plies.find((p) => p.is_critical === true);
    if (firstAnyCritical) {
      return {
        targetPly: firstAnyCritical.ply_number,
        reasonCode: "critical_moment",
        contextHint: formatMoveHint(
          firstAnyCritical,
          moveNumbers,
          "First critical moment"
        ),
      };
    }
    const worstPlayerMove = maxWinProbLossPly(playerPlies);
    if (worstPlayerMove) {
      return {
        targetPly: worstPlayerMove.ply_number,
        reasonCode: "critical_moment",
        contextHint: formatMoveHint(
          worstPlayerMove,
          moveNumbers,
          "Largest evaluation swing"
        ),
      };
    }
    return fallbackFinal(detail);
  }

  // Rule 8: Fallback
  return fallbackFinal(detail);
}
