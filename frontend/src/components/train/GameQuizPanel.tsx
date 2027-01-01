import { AlertCircle, CheckCircle2, XCircle } from "lucide-react";
import type { GameQuizItem, MoveGradeResponse, GamePly } from "../../api/types";

interface GameQuizPanelProps {
  items: GameQuizItem[];
  currentIndex: number;
  priorPlies: GamePly[];
  grade: MoveGradeResponse | null;
  gradingBusy: boolean;
  gradeError: string | null;
  hintShown: boolean;
  awaitingRetryReset?: boolean;
  finished: boolean;
  fixedOnFirstTryCount: number;
  fixedTotalCount: number;
  missedIndices: number[];
  onResetToTryAgain?: () => void;
  onRequestHint: () => void;
  onRevealAnswer: () => void;
  onAcceptPlayable: () => void;
  onRetryPlayable: () => void;
  onNextMistake: () => void;
  onRetryMissed: () => void;
  onStartSparring?: () => void;
  onAskCoach?: () => void;
  onExitQuiz: () => void;
}

export function GameQuizPanel({
  items,
  currentIndex,
  priorPlies,
  grade,
  gradingBusy,
  gradeError,
  hintShown,
  awaitingRetryReset = false,
  finished,
  fixedOnFirstTryCount,
  fixedTotalCount,
  missedIndices,
  onResetToTryAgain,
  onRequestHint,
  onRevealAnswer,
  onAcceptPlayable,
  onRetryPlayable,
  onNextMistake,
  onRetryMissed,
  onStartSparring,
  onAskCoach,
  onExitQuiz,
}: GameQuizPanelProps) {
  const item = items[currentIndex] ?? null;

  if (finished || !item) {
    return (
      <div className="flex-1 flex flex-col justify-between gap-4 py-2">
        <div className="space-y-3">
          <div className="rounded-[5px] border border-[#2A3F32] bg-[#151C18] p-4 space-y-1.5">
            <h3 className="text-[15px] font-bold text-[#68A27E]">
              Quiz complete
            </h3>
            <p className="text-[13px] text-[#EFECE6] tabular">
              Fixed {fixedTotalCount} of {items.length} mistakes (
              {fixedOnFirstTryCount} on your first try).
            </p>
            <p className="text-[12.5px] text-[#9A948A]">
              Return to the full game to review variations or retry any mistakes you missed.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {missedIndices.length > 0 && (
              <button
                type="button"
                onClick={onRetryMissed}
                className="px-3.5 py-2 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12.5px] font-semibold cursor-pointer"
              >
                Retry missed ({missedIndices.length})
              </button>
            )}
            <button
              type="button"
              onClick={onExitQuiz}
              className="px-3.5 py-2 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12.5px] font-semibold text-[#EFECE6] cursor-pointer"
            >
              Back to game
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Last 3 full moves strictly BEFORE the active mistake (zero spoilers!)
  const recentMoves = priorPlies.slice(-6);
  const recentPairs: Array<{ moveNum: number; white?: string; black?: string }> = [];
  for (const p of recentMoves) {
    const moveNum = Math.ceil(p.ply_number / 2);
    const last = recentPairs[recentPairs.length - 1];
    if (!last || last.moveNum !== moveNum) {
      recentPairs.push({
        moveNum,
        white: p.side_to_move === "white" ? p.san : undefined,
        black: p.side_to_move === "black" ? p.san : undefined,
      });
    } else if (p.side_to_move === "white") {
      last.white = p.san;
    } else {
      last.black = p.san;
    }
  }

  const lastPair = recentPairs[recentPairs.length - 1];
  const mergeBlackTurnRow =
    item.side_to_move === "black" &&
    lastPair !== undefined &&
    lastPair.moveNum === item.move_number &&
    lastPair.black === undefined;
  const completedPairs = mergeBlackTurnRow
    ? recentPairs.slice(0, -1)
    : recentPairs;

  const isResolved = Boolean(grade?.resolved);
  const isPlayablePending = Boolean(grade && !grade.resolved && grade.verdict === "playable");
  const isFirstMiss = Boolean(grade && !grade.resolved && grade.verdict === "missed");

  return (
    <div className="flex-1 flex flex-col gap-3.5 overflow-y-auto pr-0.5">
      <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#23201C]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-[12px] font-semibold text-[#C89B54] tabular">
            Mistake {currentIndex + 1} of {items.length}
          </span>
          <span className="text-[12px] text-[#7D776E] truncate">
            · Move {item.move_number} ({item.side_to_move === "white" ? "White" : "Black"})
          </span>
        </div>
        <button
          type="button"
          onClick={onExitQuiz}
          className="text-[12px] font-semibold text-[#8E887E] hover:text-[#EFECE6] cursor-pointer"
        >
          Exit quiz
        </button>
      </div>

      {/* Truncated recent context hiding the mistake and all future moves */}
      <div className="rounded-[5px] border border-[#23201C] bg-[#121110] px-3 py-2 space-y-1 text-[12px] tabular">
        {completedPairs.map((pair) => (
          <div key={pair.moveNum} className="grid grid-cols-[28px_1fr_1fr] text-[#C7C1B8]">
            <span className="text-[#68635B]">{pair.moveNum}.</span>
            <span>{pair.white ?? "…"}</span>
            <span>{pair.black ?? ""}</span>
          </div>
        ))}
        <div className="grid grid-cols-[28px_1fr_1fr]">
          <span className="text-[#68635B]">{item.move_number}.</span>
          {item.side_to_move === "white" ? (
            <>
              <span className="text-[#C89B54] font-semibold">Your turn…</span>
              <span className="text-[#68635B]">Future moves hidden</span>
            </>
          ) : (
            <>
              <span className="text-[#C7C1B8]">
                {mergeBlackTurnRow ? (lastPair?.white ?? "…") : "…"}
              </span>
              <span className="text-[#C89B54] font-semibold">Your turn…</span>
            </>
          )}
        </div>
      </div>

      {gradeError && (
        <div
          role="alert"
          className="rounded-[5px] border border-[#422929] bg-[#1E1616] px-3 py-2 text-[12.5px] text-[#E39A9A]"
        >
          {gradeError}
        </div>
      )}

      {/* Unsolved initial prompt */}
      {!grade && (
        <div className="space-y-3">
          <div>
            <h3 className="text-[14.5px] font-bold text-[#EFECE6]">
              Find a stronger move for {item.side_to_move === "white" ? "White" : "Black"}
            </h3>
            <p className="mt-1 text-[12.5px] text-[#9A948A] leading-relaxed">
              Engine bars, move labels, and later moves are hidden. Play your fix directly on the board — any genuinely strong move passes.
            </p>
          </div>
          {hintShown && (
            <div className="rounded-[5px] border border-[#3D3323] bg-[#1D1A15] px-3 py-2.5 space-y-1">
              <p className="text-[12px] font-bold text-[#C89B54]">
                Hint · Look at the piece on {item.hint_origin_square}
              </p>
              <p className="text-[12px] text-[#C7C1B8] leading-snug">
                {item.theme_cue}
              </p>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            {!hintShown && (
              <button
                type="button"
                disabled={gradingBusy}
                onClick={onRequestHint}
                className="px-3 py-1.5 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12px] font-semibold text-[#EFECE6] cursor-pointer disabled:opacity-50"
              >
                Hint (piece)
              </button>
            )}
            <button
              type="button"
              disabled={gradingBusy}
              onClick={onRevealAnswer}
              className="px-3 py-1.5 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12px] font-semibold text-[#EFECE6] cursor-pointer disabled:opacity-50"
            >
              Reveal answer
            </button>
          </div>
        </div>
      )}

      {/* 1st Miss: Prominent Crimson Verdict Banner + held piece so player can evaluate why it fails */}
      {isFirstMiss && grade && (
        <div className="space-y-3">
          <div
            role="status"
            data-quiz-verdict-banner="desktop"
            className="hidden lg:flex items-start gap-2.5 rounded-[6px] border-l-[3px] border border-[#4E2929] border-l-[#CA6C6C] bg-[#221414] px-3.5 py-3"
          >
            <XCircle className="w-4 h-4 text-[#CA6C6C] shrink-0 mt-0.5" aria-hidden="true" />
            <div className="min-w-0 space-y-1">
              <p className="text-[13.5px] font-bold text-[#F5D0D0] leading-snug">
                {grade.feedback_title}
              </p>
              <p className="text-[12.5px] text-[#E6CBCB] leading-relaxed">
                {grade.nudge ?? grade.feedback_body}
              </p>
              {awaitingRetryReset && (
                <p className="text-[11.5px] text-[#B89B9B]">
                  {grade.refutation_move_san
                    ? `Red arrow shows the reply (${grade.refutation_move_san}).`
                    : "Your move is held on the board so you can check what it allows."}
                </p>
              )}
            </div>
          </div>
          {hintShown && (
            <p className="text-[12px] text-[#C89B54]">
              Piece highlighted on {item.hint_origin_square}.
            </p>
          )}
          <div className="flex flex-wrap items-center gap-3">
            {awaitingRetryReset && onResetToTryAgain && (
              <button
                type="button"
                disabled={gradingBusy}
                onClick={onResetToTryAgain}
                className="px-3 py-1.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12px] font-semibold cursor-pointer"
              >
                Reset &amp; try again
              </button>
            )}
            {!hintShown && (
              <button
                type="button"
                disabled={gradingBusy}
                onClick={onRequestHint}
                className="px-3 py-1.5 rounded-[4px] border border-[#2F2B25] hover:border-[#494339] text-[12px] font-medium text-[#EFECE6] cursor-pointer"
              >
                Hint (piece)
              </button>
            )}
            <button
              type="button"
              disabled={gradingBusy}
              onClick={onRevealAnswer}
              className="text-[12px] font-medium text-[#BDB7AD] hover:text-[#EFECE6] cursor-pointer"
            >
              Reveal answer
            </button>
          </div>
        </div>
      )}

      {/* Playable (4-8% tolerance) choice */}
      {isPlayablePending && grade && (
        <div className="space-y-3">
          <div
            role="status"
            data-quiz-verdict-banner="desktop"
            className="hidden lg:flex items-start gap-2.5 rounded-[6px] border-l-[3px] border border-[#453822] border-l-[#C89B54] bg-[#1E1A13] px-3.5 py-3"
          >
            <AlertCircle className="w-4 h-4 text-[#C89B54] shrink-0 mt-0.5" aria-hidden="true" />
            <div className="min-w-0 space-y-1">
              <p className="text-[13.5px] font-bold text-[#F1DFBA] leading-snug">
                {grade.feedback_title}
              </p>
              <p className="text-[12.5px] text-[#DED3BC] leading-relaxed">
                {grade.feedback_body}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={gradingBusy}
              onClick={onRetryPlayable}
              className="px-3 py-1.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12px] font-semibold cursor-pointer"
            >
              Try for sharper
            </button>
            <button
              type="button"
              disabled={gradingBusy}
              onClick={onAcceptPlayable}
              className="px-3 py-1.5 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12px] font-semibold text-[#EFECE6] cursor-pointer"
            >
              Accept &amp; see best
            </button>
          </div>
        </div>
      )}

      {/* Resolved state (Solved / Accepted Playable / Revealed / 2nd Miss) */}
      {isResolved && grade && (
        <div className="space-y-3">
          <div
            role="status"
            data-quiz-verdict-banner="desktop"
            className={`hidden lg:flex items-start gap-2.5 rounded-[6px] border-l-[3px] border px-3.5 py-3 ${
              grade.verdict === "solved"
                ? "border-[#2C4636] border-l-[#68A27E] bg-[#141D17]"
                : grade.verdict === "playable"
                  ? "border-[#453822] border-l-[#C89B54] bg-[#1E1A13]"
                  : "border-[#4E2929] border-l-[#CA6C6C] bg-[#221414]"
            }`}
          >
            {grade.verdict === "solved" ? (
              <CheckCircle2 className="w-4 h-4 text-[#68A27E] shrink-0 mt-0.5" aria-hidden="true" />
            ) : grade.verdict === "playable" ? (
              <AlertCircle className="w-4 h-4 text-[#C89B54] shrink-0 mt-0.5" aria-hidden="true" />
            ) : (
              <XCircle className="w-4 h-4 text-[#CA6C6C] shrink-0 mt-0.5" aria-hidden="true" />
            )}
            <div className="min-w-0 space-y-1">
              <p
                className={`text-[13.5px] font-bold leading-snug ${
                  grade.verdict === "solved"
                    ? "text-[#E2F2E8]"
                    : grade.verdict === "playable"
                      ? "text-[#F1DFBA]"
                      : "text-[#F5D0D0]"
                }`}
              >
                {grade.feedback_title}
              </p>
              <p className="text-[12.5px] text-[#D8D3CA] leading-relaxed">
                {grade.feedback_body}
              </p>
              {grade.played_game_san && grade.best_move_san && (
                <p className="text-[11.5px] text-[#9A948A] pt-0.5">
                  Game move: {grade.played_game_san} · Best: {grade.best_move_san}
                </p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onNextMistake}
              className="px-3.5 py-1.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5A963] text-[#141311] text-[12px] font-semibold cursor-pointer"
            >
              {currentIndex + 1 < items.length
                ? `Next mistake (${currentIndex + 2} of ${items.length})`
                : "Finish quiz"}
            </button>
            {grade.sparring_start_fen && onStartSparring && (
              <button
                type="button"
                onClick={onStartSparring}
                className="px-3 py-1.5 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[12px] font-semibold text-[#EFECE6] cursor-pointer"
              >
                Play it out
              </button>
            )}
            {onAskCoach && (
              <button
                type="button"
                onClick={onAskCoach}
                className="px-2.5 py-1.5 rounded-[4px] text-[12px] font-semibold text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1D1B18] cursor-pointer"
              >
                Ask coach
              </button>
            )}
          </div>
        </div>
      )}

      {gradingBusy && (
        <p className="text-[12px] text-[#8E887E]">Checking move with local engine…</p>
      )}
    </div>
  );
}
