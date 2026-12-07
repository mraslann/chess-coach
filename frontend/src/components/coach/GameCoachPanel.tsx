import { useEffect, useRef, useState } from "react";
import {
  askGameCoach,
  createGameCoachThread,
  generateGameCoachReview,
  getErrorMessage,
  getGameCoachReview,
  isAbortError,
  listGameCoachThreads,
} from "../../api/client";
import type {
  CoachingThreadRead,
  CoachStatusResponse,
  GameCoachingReviewRead,
  GameDetail,
  GameListItem,
  VerifiedVariationAttachment,
} from "../../api/types";
import { CoachSetupPrompt } from "./CoachSetupPrompt";

export type CoachSubTab = "review" | "ask";

interface GameCoachPanelProps {
  game: GameListItem;
  detail: GameDetail | null;
  coachStatus: CoachStatusResponse | null;
  subTab: CoachSubTab;
  onSubTabChange: (next: CoachSubTab) => void;
  activeMainLinePly: number;
  inVariation: boolean;
  activeVariationBranchUci: string[];
  anchorLabel: string;
  canAskClockPrompt: boolean;
  analysisActionLoading: boolean;
  onRequestAnalyze: (gameId: number) => Promise<void>;
  onJumpToPly: (ply: number) => void;
  onPreviewVariation: (variation: VerifiedVariationAttachment) => void;
}

function formatEndgameHeading(
  entryType: string,
  finalType: string,
  reached: boolean
): string {
  if (!reached) return "Endgame";
  if (entryType === finalType) {
    return `Endgame · ${entryType}`;
  }
  return `Endgame · ${entryType} → ${finalType}`;
}

function formatAccClass(acc: number | null): string {
  if (acc === null) return "text-[#8E887E]";
  if (acc >= 85) return "text-[#68A27E]";
  if (acc < 75) return "text-[#CA6C6C]";
  return "text-[#C89B54]";
}

export function GameCoachPanel({
  game,
  detail,
  coachStatus,
  subTab,
  onSubTabChange,
  activeMainLinePly,
  inVariation,
  activeVariationBranchUci,
  anchorLabel,
  canAskClockPrompt,
  analysisActionLoading,
  onRequestAnalyze,
  onJumpToPly,
  onPreviewVariation,
}: GameCoachPanelProps) {
  const [review, setReview] = useState<GameCoachingReviewRead | null>(null);
  const [analysisReady, setAnalysisReady] = useState<boolean>(
    game.analysis_status === "analyzed" && game.ply_count >= 1
  );
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewGenerating, setReviewGenerating] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const [threads, setThreads] = useState<CoachingThreadRead[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<number | null>(null);
  const [threadsLoading, setThreadsLoading] = useState(false);
  const [questionDraft, setQuestionDraft] = useState("");
  const [lastFailedQuestion, setLastFailedQuestion] = useState<string | null>(
    null
  );
  const [askBusy, setAskBusy] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);

  const activeGameIdRef = useRef<number>(game.id);
  activeGameIdRef.current = game.id;

  const reviewAbortRef = useRef<AbortController | null>(null);
  const askAbortRef = useRef<AbortController | null>(null);
  const prevAnalysisKeyRef = useRef<string>(
    `${game.id}|${game.analysis_status}|${detail?.analysis_depth ?? ""}`
  );

  const configured = Boolean(coachStatus?.configured);

  // Load persisted review & threads whenever active game or AI configuration changes
  useEffect(() => {
    const targetGameId = game.id;
    reviewAbortRef.current?.abort();
    askAbortRef.current?.abort();
    setReview(null);
    setReviewError(null);
    setReviewGenerating(false);
    setThreads([]);
    setActiveThreadId(null);
    setAskError(null);
    setLastFailedQuestion(null);
    setAskBusy(false);

    if (!configured) {
      setReviewLoading(false);
      setThreadsLoading(false);
      return;
    }

    const controller = new AbortController();
    setReviewLoading(true);
    setThreadsLoading(true);

    Promise.all([
      getGameCoachReview(targetGameId, controller.signal),
      listGameCoachThreads(targetGameId, controller.signal),
    ])
      .then(([revState, threadList]) => {
        if (activeGameIdRef.current !== targetGameId) return;
        setReview(revState.review);
        setAnalysisReady(revState.analysis_ready);
        setThreads(threadList.threads);
        setActiveThreadId(threadList.threads[0]?.id ?? null);
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || activeGameIdRef.current !== targetGameId) return;
        setReviewError(getErrorMessage(err, "Couldn't load the coaching review."));
      })
      .finally(() => {
        if (activeGameIdRef.current === targetGameId) {
          setReviewLoading(false);
          setThreadsLoading(false);
        }
      });

    return () => controller.abort();
  }, [game.id, configured]);

  // Refresh review staleness/readiness when background re-analysis completes
  // without aborting an in-flight Q&A turn or wiping loaded threads
  useEffect(() => {
    const nextKey = `${game.id}|${game.analysis_status}|${detail?.analysis_depth ?? ""}`;
    const prevKey = prevAnalysisKeyRef.current;
    prevAnalysisKeyRef.current = nextKey;
    if (!configured || !prevKey.startsWith(`${game.id}|`) || prevKey === nextKey) {
      return;
    }
    const targetGameId = game.id;
    const controller = new AbortController();
    getGameCoachReview(targetGameId, controller.signal)
      .then((revState) => {
        if (activeGameIdRef.current !== targetGameId) return;
        setReview(revState.review);
        setAnalysisReady(revState.analysis_ready);
      })
      .catch(() => {
        // Non-blocking background refresh
      });
    return () => controller.abort();
  }, [game.id, game.analysis_status, detail?.analysis_depth, configured]);

  async function handleGenerateReview(forceRefresh = false) {
    const targetGameId = game.id;
    reviewAbortRef.current?.abort();
    const controller = new AbortController();
    reviewAbortRef.current = controller;
    setReviewGenerating(true);
    setReviewError(null);
    try {
      const generated = await generateGameCoachReview(
        targetGameId,
        { force_refresh: forceRefresh },
        controller.signal
      );
      if (activeGameIdRef.current !== targetGameId) return;
      setReview(generated);
    } catch (err: unknown) {
      if (isAbortError(err) || activeGameIdRef.current !== targetGameId) return;
      setReviewError(
        getErrorMessage(err, "Couldn't generate the coaching review.")
      );
    } finally {
      if (activeGameIdRef.current === targetGameId) {
        setReviewGenerating(false);
      }
    }
  }

  async function handleNewThread() {
    const targetGameId = game.id;
    setAskError(null);
    try {
      const created = await createGameCoachThread(targetGameId);
      if (activeGameIdRef.current !== targetGameId) return;
      setThreads((prev) => [created, ...prev]);
      setActiveThreadId(created.id);
    } catch (err: unknown) {
      if (activeGameIdRef.current !== targetGameId) return;
      setAskError(getErrorMessage(err, "Could not start a new coaching thread."));
    }
  }

  async function handleSubmitQuestion(rawQuestion?: string) {
    const q = (rawQuestion ?? questionDraft).trim();
    if (!q || askBusy) return;

    const targetGameId = game.id;
    askAbortRef.current?.abort();
    const controller = new AbortController();
    askAbortRef.current = controller;

    setAskBusy(true);
    setAskError(null);
    try {
      const response = await askGameCoach(
        targetGameId,
        {
          thread_id: activeThreadId,
          question: q,
          anchor_ply: activeMainLinePly,
          variation_moves_uci: inVariation ? activeVariationBranchUci : [],
        },
        controller.signal
      );
      if (activeGameIdRef.current !== targetGameId) return;
      setQuestionDraft("");
      setLastFailedQuestion(null);
      setActiveThreadId(response.thread.id);
      setThreads((prev) => {
        const others = prev.filter((t) => t.id !== response.thread.id);
        return [response.thread, ...others];
      });
    } catch (err: unknown) {
      if (isAbortError(err) || activeGameIdRef.current !== targetGameId) return;
      // Preserve draft & failed prompt so clicking Retry works for both typed and quick prompts
      setLastFailedQuestion(q);
      setAskError(
        getErrorMessage(err, "Couldn't get a reply from the coach.")
      );
    } finally {
      if (activeGameIdRef.current === targetGameId) {
        setAskBusy(false);
      }
    }
  }

  if (!configured) {
    return (
      <div className="flex-1 overflow-y-auto pt-2 pr-1">
        <CoachSetupPrompt
          title="AI Coach"
          setupHint={coachStatus?.setup_hint}
          compact
        />
      </div>
    );
  }

  const activeThread =
    threads.find((t) => t.id === activeThreadId) ?? threads[0] ?? null;

  return (
    <div
      data-game-coach-panel="true"
      className="flex-1 min-h-0 flex flex-col text-[13px] leading-relaxed"
    >
      {subTab === "review" ? (
        <div
          data-coach-review-pane="true"
          className="flex-1 min-h-[220px] max-h-[420px] lg:max-h-none lg:min-h-0 overflow-y-auto space-y-4 pr-1"
        >
          {reviewError && (
            <div
              role="alert"
              className="px-3 py-2 rounded-[5px] bg-[#181614] border border-[#2F2724] text-xs text-[#CA6C6C] flex items-center justify-between gap-2"
            >
              <span>{reviewError}</span>
              <button
                type="button"
                onClick={() => void handleGenerateReview(Boolean(review))}
                className="shrink-0 font-medium text-[#EFECE6] hover:text-[#C89B54] cursor-pointer"
              >
                Retry
              </button>
            </div>
          )}

          {reviewLoading ? (
            <div className="py-6 text-xs text-[#8E887E]">
              Loading coaching review…
            </div>
          ) : !analysisReady ? (
            <div className="py-4 space-y-3 border-t border-[#1E1C19]">
              <p className="text-[#C7C1B8]">
                {game.analysis_status === "queued" ||
                game.analysis_status === "running"
                  ? "Stockfish analysis is currently running for this game. Once analysis finishes, you can generate a full Game Coaching Review."
                  : game.ply_count === 0
                    ? "This game has no recorded moves to review."
                    : "Engine analysis is required before generating a full Game Coaching Review so every tactical and endgame note is grounded in Stockfish truth."}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                {(game.analysis_status === "pending" ||
                  game.analysis_status === "failed") &&
                  game.ply_count > 0 && (
                    <button
                      type="button"
                      disabled={analysisActionLoading}
                      onClick={() => void onRequestAnalyze(game.id)}
                      className="px-3 py-1.5 rounded-[5px] border border-[#C89B54]/50 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-xs font-medium text-[#EFECE6] disabled:opacity-50 cursor-pointer"
                    >
                      Analyze game
                    </button>
                  )}
                <button
                  type="button"
                  onClick={() => onSubTabChange("ask")}
                  className="px-3 py-1.5 rounded-[5px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-xs text-[#D5D0C7] hover:text-[#EFECE6] cursor-pointer"
                >
                  Ask about this position
                </button>
              </div>
            </div>
          ) : !review ? (
            <div className="py-4 space-y-3">
              <p className="text-[#C7C1B8]">
                Generate a balanced coaching review covering your opening,
                middlegame, endgame technique, clock discipline, and critical
                turning points.
              </p>
              <button
                type="button"
                disabled={reviewGenerating}
                onClick={() => void handleGenerateReview(false)}
                className="px-3.5 py-2 rounded-[5px] border border-[#C89B54]/50 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-xs font-medium text-[#EFECE6] disabled:opacity-50 cursor-pointer"
              >
                {reviewGenerating
                  ? "Generating coaching review…"
                  : "Generate coaching review"}
              </button>
            </div>
          ) : (
            <>
              <div className="flex items-baseline justify-between gap-2 text-[11.5px] text-[#78726A] pb-2 border-b border-[#1E1C19]">
                <span className="tabular truncate">
                  Grounded in Stockfish · Depth {review.analysis_depth_snapshot}{" "}
                  · {review.model_name}
                </span>
                <button
                  type="button"
                  disabled={reviewGenerating}
                  onClick={() => void handleGenerateReview(true)}
                  className="text-[#9A948A] hover:text-[#EFECE6] disabled:opacity-50 shrink-0 cursor-pointer"
                >
                  {reviewGenerating ? "Refreshing…" : "Refresh"}
                </button>
              </div>

              {review.is_stale && (
                <div className="px-2.5 py-1.5 rounded-[4px] bg-[#1A1916] border border-[#3B3327] text-[11.5px] text-[#C89B54]">
                  Newer Stockfish analysis is available. Click Refresh to update
                  this review.
                </div>
              )}

              {/* Takeaway */}
              <div>
                <h2 className="text-[13px] font-semibold text-[#EFECE6] mb-1">
                  Takeaway
                </h2>
                <p className="text-[#C7C1B8]">{review.review.takeaway}</p>
              </div>

              {/* Dedicated Endgame Section */}
              <div className="pt-3 border-t border-[#1E1C19]">
                <div className="flex items-baseline justify-between gap-2 mb-1">
                  <h2 className="text-[13px] font-semibold text-[#EFECE6]">
                    {formatEndgameHeading(
                      review.review.endgame.entry_type,
                      review.review.endgame.final_type,
                      review.review.endgame.reached
                    )}
                  </h2>
                  {review.review.endgame.accuracy_pct !== null && (
                    <span
                      className={`text-[11.5px] tabular ${formatAccClass(
                        review.review.endgame.accuracy_pct
                      )}`}
                    >
                      {review.review.endgame.accuracy_pct.toFixed(1)}% accuracy
                    </span>
                  )}
                </div>
                <p className="text-[#C7C1B8]">
                  {review.review.endgame.summary}
                </p>
                {(review.review.endgame.move_citations.length > 0 ||
                  review.review.endgame.variations.length > 0) && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {review.review.endgame.move_citations.map((c) => (
                      <button
                        key={`eg-c-${c.ply}`}
                        type="button"
                        onClick={() => onJumpToPly(c.ply)}
                        className="text-xs font-semibold text-[#C89B54] hover:underline tabular cursor-pointer"
                      >
                        {c.label}
                      </button>
                    ))}
                    {review.review.endgame.variations.map((v, idx) => (
                      <button
                        key={`eg-v-${idx}-${v.label}`}
                        type="button"
                        onClick={() => onPreviewVariation(v)}
                        className="text-[12px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular transition-colors cursor-pointer"
                      >
                        Preview {v.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Clock Management ("Justified vs. Wasted Think") */}
              <div className="pt-3 border-t border-[#1E1C19]">
                <div className="flex items-baseline justify-between gap-2 mb-1">
                  <h2 className="text-[13px] font-semibold text-[#EFECE6]">
                    Clock management
                  </h2>
                  {review.review.clock_management.applicable &&
                    review.review.clock_management.avg_think_sec !== null && (
                      <span className="text-[11.5px] text-[#8E887E] tabular">
                        Avg {review.review.clock_management.avg_think_sec}s /
                        move
                      </span>
                    )}
                </div>
                <p className="text-[#C7C1B8]">
                  {review.review.clock_management.summary}
                </p>
                {review.review.clock_management.highlights.length > 0 && (
                  <div className="mt-2 space-y-1">
                    {review.review.clock_management.highlights.map((h) => (
                      <div
                        key={`clk-${h.ply}`}
                        className="text-[12px] text-[#9A948A] flex flex-wrap items-baseline gap-1.5 tabular"
                      >
                        <button
                          type="button"
                          onClick={() => onJumpToPly(h.ply)}
                          className="text-[#C89B54] font-semibold hover:underline cursor-pointer"
                        >
                          {h.move_label}
                        </button>
                        <span>
                          ({h.time_spent_sec}s) · {h.note}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Key Critical Moments */}
              {review.review.critical_moments.length > 0 && (
                <div className="pt-3 border-t border-[#1E1C19] space-y-2.5">
                  <h2 className="text-[13px] font-semibold text-[#EFECE6]">
                    Key moments
                  </h2>
                  {review.review.critical_moments.map((cm, idx) => (
                    <div
                      key={`cm-${cm.ply}-${idx}`}
                      className="space-y-1.5 text-[12.5px]"
                    >
                      <div className="flex items-baseline gap-2">
                        <button
                          type="button"
                          onClick={() => onJumpToPly(cm.ply)}
                          className="text-[#C89B54] font-semibold hover:underline tabular shrink-0 cursor-pointer"
                        >
                          {cm.move_label}
                        </button>
                        <p className="text-[#C7C1B8]">{cm.summary}</p>
                      </div>
                      {cm.variations.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {cm.variations.map((v, vIdx) => (
                            <button
                              key={`cmv-${cm.ply}-${vIdx}`}
                              type="button"
                              onClick={() => onPreviewVariation(v)}
                              className="text-[12px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular transition-colors cursor-pointer"
                            >
                              Preview {v.label}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Middlegame & Opening (Proportionate & Concise) */}
              <div className="pt-3 border-t border-[#1E1C19]">
                <div className="flex items-baseline justify-between gap-2 mb-1">
                  <h2 className="text-[13px] font-semibold text-[#EFECE6]">
                    Middlegame
                  </h2>
                  {review.review.middlegame.accuracy_pct !== null && (
                    <span
                      className={`text-[11.5px] tabular ${formatAccClass(
                        review.review.middlegame.accuracy_pct
                      )}`}
                    >
                      {review.review.middlegame.accuracy_pct.toFixed(1)}%
                      accuracy
                    </span>
                  )}
                </div>
                <p className="text-[#C7C1B8]">
                  {review.review.middlegame.summary}
                </p>
                {(review.review.middlegame.move_citations.length > 0 ||
                  review.review.middlegame.variations.length > 0) && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    {review.review.middlegame.move_citations.map((c) => (
                      <button
                        key={`mg-c-${c.ply}`}
                        type="button"
                        onClick={() => onJumpToPly(c.ply)}
                        className="text-xs font-semibold text-[#C89B54] hover:underline tabular cursor-pointer"
                      >
                        {c.label}
                      </button>
                    ))}
                    {review.review.middlegame.variations.map((v, idx) => (
                      <button
                        key={`mg-v-${idx}-${v.label}`}
                        type="button"
                        onClick={() => onPreviewVariation(v)}
                        className="text-[12px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular transition-colors cursor-pointer"
                      >
                        Preview {v.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="pt-3 border-t border-[#1E1C19]">
                <div className="flex items-baseline justify-between gap-2 mb-1">
                  <h2 className="text-[13px] font-semibold text-[#EFECE6]">
                    Opening
                  </h2>
                  {review.review.opening.accuracy_pct !== null && (
                    <span
                      className={`text-[11.5px] tabular ${formatAccClass(
                        review.review.opening.accuracy_pct
                      )}`}
                    >
                      {review.review.opening.accuracy_pct.toFixed(1)}% accuracy
                    </span>
                  )}
                </div>
                <p className="text-[#C7C1B8]">
                  {review.review.opening.summary}
                </p>
                {(review.review.opening.move_citations.length > 0 ||
                  review.review.opening.variations.length > 0) && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    {review.review.opening.move_citations.map((c) => (
                      <button
                        key={`op-c-${c.ply}`}
                        type="button"
                        onClick={() => onJumpToPly(c.ply)}
                        className="text-xs font-semibold text-[#C89B54] hover:underline tabular cursor-pointer"
                      >
                        {c.label}
                      </button>
                    ))}
                    {review.review.opening.variations.map((v, idx) => (
                      <button
                        key={`op-v-${idx}-${v.label}`}
                        type="button"
                        onClick={() => onPreviewVariation(v)}
                        className="text-[12px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular transition-colors cursor-pointer"
                      >
                        Preview {v.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      ) : (
        /* Interactive Move & Variation Q&A Sub-tab */
        <div
          data-coach-qa-pane="true"
          className="flex-1 min-h-[260px] max-h-[460px] lg:max-h-none lg:min-h-0 flex flex-col"
        >
          <div className="flex items-center justify-between gap-2 text-[11.5px] text-[#78726A] pb-2 border-b border-[#1E1C19]">
            <span className="truncate tabular">
              Anchored to{" "}
              <strong className="text-[#D5D0C7] font-medium">
                {anchorLabel}
              </strong>
            </span>
            <div className="flex items-center gap-2 shrink-0">
              {threads.length > 1 && (
                <select
                  aria-label="Coaching thread history"
                  value={activeThread?.id ?? ""}
                  onChange={(e) => setActiveThreadId(Number(e.target.value))}
                  className="bg-[#171614] border border-[#272420] rounded-[4px] px-1.5 py-0.5 text-[11px] text-[#D5D0C7] max-w-[115px]"
                >
                  {threads.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>
                  ))}
                </select>
              )}
              <button
                type="button"
                onClick={() => void handleNewThread()}
                className="text-[#9A948A] hover:text-[#EFECE6] cursor-pointer"
              >
                New thread
              </button>
            </div>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto py-3 space-y-3.5 pr-1">
            {threadsLoading ? (
              <p className="text-xs text-[#8E887E]">Loading conversation…</p>
            ) : !activeThread || activeThread.messages.length === 0 ? (
              <p className="text-xs text-[#8E887E] leading-relaxed">
                Ask anything about the currently displayed board position or any
                custom side variation. Every recommended line is verified legal
                against Stockfish.
              </p>
            ) : (
              activeThread.messages.map((msg) =>
                msg.role === "user" ? (
                  <div
                    key={msg.id}
                    className="bg-[#1A1916] border border-[#272420] rounded-[5px] px-3 py-2 text-[#EFECE6]"
                  >
                    <span className="block text-[11px] text-[#78726A] mb-0.5 tabular">
                      You{msg.anchor_label ? ` · ${msg.anchor_label}` : ""}
                    </span>
                    <p>{msg.content}</p>
                  </div>
                ) : (
                  <div key={msg.id} className="space-y-2 text-[#C7C1B8]">
                    <span className="block text-[11px] text-[#8E887E]">
                      Coach · verified with Stockfish
                      {msg.model_name ? ` · ${msg.model_name}` : ""}
                    </span>
                    <p className="whitespace-pre-line">{msg.content}</p>
                    {(msg.attachments.move_citations.length > 0 ||
                      msg.attachments.variations.length > 0) && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        {msg.attachments.move_citations.map((c) => (
                          <button
                            key={`mc-${msg.id}-${c.ply}`}
                            type="button"
                            onClick={() => onJumpToPly(c.ply)}
                            className="text-xs font-semibold text-[#C89B54] hover:underline tabular cursor-pointer"
                          >
                            {c.label}
                          </button>
                        ))}
                        {msg.attachments.variations.map((v, idx) => (
                          <button
                            key={`var-${msg.id}-${idx}`}
                            type="button"
                            onClick={() => onPreviewVariation(v)}
                            className="text-[12px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular transition-colors cursor-pointer"
                          >
                            Preview {v.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )
              )
            )}
            {askBusy && (
              <p className="text-xs text-[#C89B54]" aria-live="polite">
                Consulting Stockfish and preparing explanation…
              </p>
            )}
          </div>

          {askError && (
            <div
              role="alert"
              className="mb-2 px-3 py-2 rounded-[5px] bg-[#181614] border border-[#2F2724] text-xs text-[#CA6C6C] flex items-center justify-between gap-2"
            >
              <span>{askError}</span>
              <button
                type="button"
                onClick={() =>
                  void handleSubmitQuestion(lastFailedQuestion ?? undefined)
                }
                className="shrink-0 font-medium text-[#EFECE6] hover:text-[#C89B54] cursor-pointer"
              >
                Retry
              </button>
            </div>
          )}

          {/* Quick prompts & clean composer */}
          <div className="pt-2.5 border-t border-[#23201C] space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {[
                { label: "Explain this move", text: "Explain this move" },
                {
                  label: "Evaluate position",
                  text: "How should I evaluate this position? Walk through king safety, imbalances, piece activity, and pawn structure.",
                },
                { label: "What's the plan?", text: "What's the plan here?" },
              ].map((qp) => (
                <button
                  key={qp.label}
                  type="button"
                  disabled={askBusy}
                  onClick={() => void handleSubmitQuestion(qp.text)}
                  className="text-[11.5px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] disabled:opacity-45 transition-colors cursor-pointer"
                >
                  {qp.label}
                </button>
              ))}
              {activeMainLinePly <= 24 && (
                <button
                  type="button"
                  disabled={askBusy}
                  onClick={() =>
                    void handleSubmitQuestion(
                      "What are the core strategic ideas and goals of this opening, and why are these moves played?"
                    )
                  }
                  className="text-[11.5px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] disabled:opacity-45 transition-colors cursor-pointer"
                >
                  Opening ideas?
                </button>
              )}
              {canAskClockPrompt && (
                <button
                  type="button"
                  disabled={askBusy}
                  onClick={() =>
                    void handleSubmitQuestion("Was my clock use justified?")
                  }
                  className="text-[11.5px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] disabled:opacity-45 transition-colors cursor-pointer"
                >
                  Clock use?
                </button>
              )}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSubmitQuestion();
              }}
              className="flex items-center gap-2"
            >
              <input
                type="text"
                aria-label="Ask coach about this position"
                data-coach-qa-input="true"
                value={questionDraft}
                onChange={(e) => setQuestionDraft(e.target.value)}
                placeholder="Ask about this position or variation…"
                className="flex-1 min-w-0 bg-[#171614] border border-[#2B2823] focus:border-[#C89B54] focus:outline-none rounded-[5px] px-3 py-2 text-[13px] text-[#EFECE6] placeholder-[#6F6961]"
              />
              <button
                type="submit"
                disabled={askBusy || !questionDraft.trim()}
                className="px-3.5 py-2 rounded-[5px] border border-[#C89B54]/50 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-[13px] font-medium text-[#EFECE6] disabled:opacity-40 cursor-pointer shrink-0"
              >
                Ask
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
