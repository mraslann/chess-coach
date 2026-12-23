import { useEffect, useRef, useState } from "react";
import {
  askOverviewCoach,
  generateOverviewCoachBrief,
  getErrorMessage,
  getOverviewCoachBrief,
  isAbortError,
} from "../../api/client";
import type {
  CoachingThreadRead,
  CoachNavigationAction,
  CoachStatusResponse,
  GameDrilldownDescriptor,
  OverviewCoachBriefRead,
  OverviewFilterSlice,
  PlayerColor,
  RepertoireRecommendationItem,
  VerifiedBookLineAttachment,
  WindowPartitionSummary,
} from "../../api/types";
import { formatNumber, formatWindowLabel } from "../../utils/format";
import { CoachSetupPrompt } from "./CoachSetupPrompt";
import { OpeningBookPreviewModal } from "./OpeningBookPreviewModal";

interface OverviewCoachBriefProps {
  filters: OverviewFilterSlice;
  partition: WindowPartitionSummary;
  coachStatus: CoachStatusResponse | null;
  analysisBusy: boolean;
  onAnalyzeLatest50: () => Promise<void>;
  onDrilldown: (descriptor: GameDrilldownDescriptor) => void;
  onOpenOpeningGuide?: (familyKey: string, color: PlayerColor) => void;
  onNavigateCoachAction?: (action: CoachNavigationAction) => void;
}

function canonicalSliceKey(filters: OverviewFilterSlice): string {
  return `${filters.time_class}|${filters.color}|${filters.rated}|${filters.window}`;
}

function formatSliceSummary(
  filters: OverviewFilterSlice,
  partition: WindowPartitionSummary
): string {
  const tc =
    filters.time_class === "all"
      ? "All speeds"
      : filters.time_class.charAt(0).toUpperCase() + filters.time_class.slice(1);
  const col =
    filters.color === "both"
      ? "Both colors"
      : filters.color === "white"
        ? "White"
        : "Black";
  const rated = filters.rated === "rated_only" ? "Rated only" : "All games";
  const win = formatWindowLabel(filters.window);
  return `${tc} · ${col} · ${rated} · ${win} vs. ${formatNumber(
    partition.baseline_games
  )} prior`;
}

function formatShortUpdatedDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export function OverviewCoachBrief({
  filters,
  partition,
  coachStatus,
  analysisBusy,
  onAnalyzeLatest50,
  onDrilldown,
  onOpenOpeningGuide,
  onNavigateCoachAction,
}: OverviewCoachBriefProps) {
  const sliceKey = canonicalSliceKey(filters);
  const configured = Boolean(coachStatus?.configured);

  const [brief, setBrief] = useState<OverviewCoachBriefRead | null>(null);
  const [threads, setThreads] = useState<CoachingThreadRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [qaInput, setQaInput] = useState("");
  const [qaBusy, setQaBusy] = useState(false);
  const [qaError, setQaError] = useState<string | null>(null);
  const [previewBookLine, setPreviewBookLine] =
    useState<VerifiedBookLineAttachment | null>(null);

  const activeSliceRef = useRef<string>(sliceKey);
  activeSliceRef.current = sliceKey;
  const briefAbortRef = useRef<AbortController | null>(null);
  const qaAbortRef = useRef<AbortController | null>(null);

  const loadedSliceRef = useRef<string | null>(null);

  useEffect(() => {
    const targetSlice = sliceKey;
    const isSameSlice = loadedSliceRef.current === targetSlice;
    briefAbortRef.current?.abort();
    qaAbortRef.current?.abort();
    if (!isSameSlice) {
      setBrief(null);
      setThreads([]);
      setError(null);
      setGenerating(false);
      setQaError(null);
      setQaBusy(false);
    }

    if (!configured) {
      loadedSliceRef.current = targetSlice;
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    if (!isSameSlice) {
      setLoading(true);
    }
    getOverviewCoachBrief(filters, controller.signal)
      .then((res) => {
        if (activeSliceRef.current !== targetSlice) return;
        loadedSliceRef.current = targetSlice;
        setBrief(res.brief);
        setThreads(res.threads);
      })
      .catch((err: unknown) => {
        if (isAbortError(err) || activeSliceRef.current !== targetSlice) return;
        if (!isSameSlice) {
          setError(getErrorMessage(err, "Couldn't load the Coach brief."));
        }
      })
      .finally(() => {
        if (activeSliceRef.current === targetSlice) {
          setLoading(false);
        }
      });

    return () => controller.abort();
    // Re-check staleness silently when new games or analyses land for the active slice.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sliceKey, configured, partition.overall_games, partition.overall_analyzed]);

  async function handleGenerateBrief(forceRefresh = false) {
    const targetSlice = sliceKey;
    briefAbortRef.current?.abort();
    const controller = new AbortController();
    briefAbortRef.current = controller;
    setGenerating(true);
    setError(null);
    try {
      const created = await generateOverviewCoachBrief(
        filters,
        { force_refresh: forceRefresh },
        controller.signal
      );
      if (activeSliceRef.current !== targetSlice) return;
      setBrief(created);
    } catch (err: unknown) {
      if (isAbortError(err) || activeSliceRef.current !== targetSlice) return;
      setError(
        getErrorMessage(err, "Couldn't generate the Coach brief.")
      );
    } finally {
      if (activeSliceRef.current === targetSlice) {
        setGenerating(false);
      }
    }
  }

  async function submitOverviewQuestion(rawQuestion?: string) {
    const q = (rawQuestion ?? qaInput).trim();
    if (!q || qaBusy) return;

    const targetSlice = sliceKey;
    qaAbortRef.current?.abort();
    const controller = new AbortController();
    qaAbortRef.current = controller;
    setQaBusy(true);
    setQaError(null);

    try {
      const res = await askOverviewCoach(
        filters,
        {
          thread_id: threads[0]?.id ?? null,
          question: q,
        },
        controller.signal
      );
      if (activeSliceRef.current !== targetSlice) return;
      setQaInput("");
      setThreads((prev) => {
        const others = prev.filter((t) => t.id !== res.thread.id);
        return [res.thread, ...others];
      });
    } catch (err: unknown) {
      if (isAbortError(err) || activeSliceRef.current !== targetSlice) return;
      setQaError(getErrorMessage(err, "Couldn't get a reply from the coach."));
    } finally {
      if (activeSliceRef.current === targetSlice) {
        setQaBusy(false);
      }
    }
  }

  function handleAskOverview(e: React.FormEvent) {
    e.preventDefault();
    void submitOverviewQuestion();
  }

  if (!configured) {
    return (
      <section aria-label="Coach brief" className="pt-7">
        <CoachSetupPrompt
          title="Coach brief"
          setupHint={coachStatus?.setup_hint}
        />
      </section>
    );
  }

  const activeThread = threads[0] ?? null;

  function renderRepertoireBucket(
    title: string,
    accentClass: string,
    emptyText: string,
    items: RepertoireRecommendationItem[]
  ) {
    return (
      <div className="border-t border-[#23201C] pt-3 space-y-2.5">
        <div className="flex justify-between items-baseline gap-2">
          <span className="font-semibold text-[#EFECE6]">{title}</span>
          {items[0] && (
            <span className={`text-xs tabular ${accentClass}`}>
              {items[0].badge_label}
            </span>
          )}
        </div>
        {items.length === 0 ? (
          <p className="text-xs text-[#78726A] leading-relaxed">{emptyText}</p>
        ) : (
          <div className="space-y-3">
            {items.map((item, idx) => (
              <div
                key={`${item.mode}-${item.family_key ?? item.opening_name}-${item.color}-${idx}`}
                className="space-y-1.5"
              >
                <p className="text-[#9A948A] leading-relaxed">
                  <strong className="text-[#EFECE6] font-medium">
                    {item.opening_name} (
                    {item.color === "white" ? "White" : "Black"}
                    {item.initiator_tag ? ` · ${item.initiator_tag}` : ""}
                    {item.sample_size !== null ? ` · ${item.sample_size} games` : ""}
                    ):
                  </strong>{" "}
                  {item.rationale}
                </p>
                <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
                  {item.family_key && onOpenOpeningGuide && (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenOpeningGuide(item.family_key!, item.color)
                      }
                      className="text-[12px] px-2.5 py-1 rounded-[4px] border border-[#C89B54]/50 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[#EFECE6] transition-colors cursor-pointer"
                    >
                      Study guide
                    </button>
                  )}
                  {item.book_lines.map((bl, bIdx) => (
                    <button
                      key={`bl-${idx}-${bIdx}`}
                      type="button"
                      onClick={() => {
                        if (item.family_key && onOpenOpeningGuide) {
                          onOpenOpeningGuide(item.family_key, item.color);
                        } else {
                          setPreviewBookLine(bl);
                        }
                      }}
                      className="text-[12px] px-2.5 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular transition-colors cursor-pointer"
                    >
                      Preview {bl.san_moves.slice(0, 6).join(" ")}
                    </button>
                  ))}
                  {item.drilldown && (
                    <button
                      type="button"
                      onClick={() => onDrilldown(item.drilldown!)}
                      className="text-xs text-[#C89B54] hover:underline tabular cursor-pointer"
                    >
                      Open {formatNumber(item.drilldown.expected_count)} games
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <section
      aria-label="Coach brief"
      data-overview-coach-brief="true"
      className="pt-7"
    >
      <div className="border border-[#26231F] bg-[#161513] rounded-[6px] p-5 sm:p-6 space-y-6">
        <div className="flex flex-wrap items-baseline justify-between gap-3 pb-4 border-b border-[#23201C]">
          <div className="min-w-0">
            <h2 className="text-[16px] font-semibold text-[#EFECE6]">
              Coach brief
            </h2>
            <p className="text-xs text-[#8E887E] mt-0.5 tabular">
              {formatSliceSummary(filters, partition)}
              {brief
                ? ` · Updated ${formatShortUpdatedDate(brief.updated_at)} · ${brief.model_name}`
                : ""}
            </p>
          </div>
          {brief ? (
            <button
              type="button"
              disabled={generating}
              onClick={() => void handleGenerateBrief(true)}
              className="text-[12px] px-2.5 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] disabled:opacity-50 cursor-pointer"
            >
              {generating ? "Refreshing…" : "Refresh brief"}
            </button>
          ) : (
            <button
              type="button"
              disabled={generating || partition.overall_games === 0}
              onClick={() => void handleGenerateBrief(false)}
              className="px-3.5 py-1.5 rounded-[5px] border border-[#C89B54]/50 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-[12.5px] font-medium text-[#EFECE6] disabled:opacity-45 cursor-pointer"
            >
              {generating ? "Generating brief…" : "Generate Coach brief"}
            </button>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="px-3 py-2 rounded-[5px] bg-[#181614] border border-[#2F2724] text-xs text-[#CA6C6C] flex items-center justify-between gap-2"
          >
            <span>{error}</span>
            <button
              type="button"
              onClick={() => void handleGenerateBrief(Boolean(brief))}
              className="shrink-0 font-medium text-[#EFECE6] hover:text-[#C89B54] cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}

        {partition.overall_analyzed === 0 && (
          <div className="px-3.5 py-2.5 rounded-[5px] bg-[#1A1916] border border-[#3B3327] flex flex-wrap items-center justify-between gap-2 text-xs text-[#BDB7AD]">
            <span>
              None of the {formatNumber(partition.overall_games)} matching games
              are engine-analyzed yet. Phase, conversion, and clock coaching
              unlock after analysis; archive-only opening coaching is available
              now.
            </span>
            <button
              type="button"
              disabled={analysisBusy}
              onClick={() => void onAnalyzeLatest50()}
              className="shrink-0 px-2.5 py-1 rounded-[4px] border border-[#C89B54]/45 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[#EFECE6] font-medium disabled:opacity-50 cursor-pointer"
            >
              Analyze latest 50
            </button>
          </div>
        )}

        {loading ? (
          <p className="text-xs text-[#8E887E]">Loading Coach brief…</p>
        ) : !brief ? (
          <p className="text-[13px] text-[#9A948A] leading-relaxed">
            Generate an on-demand coaching synthesis for this slice — ranking
            your highest-leverage leaks across endgames, middlegames,
            conversion, clock management, and 4-mode opening recommendations
            with verified drill-downs.
          </p>
        ) : (
          <>
            {brief.is_stale && (
              <div className="px-3.5 py-2.5 rounded-[5px] bg-[#1A1916] border border-[#3B3327] flex flex-wrap items-center justify-between gap-2.5 text-xs text-[#C89B54]">
                <span>
                  {brief.stale_reasons && brief.stale_reasons.length > 0
                    ? `${brief.stale_reasons.join(" · ")} since this brief was generated.`
                    : "Newer games or Stockfish analyses arrived since this brief was generated."}
                </span>
                <button
                  type="button"
                  disabled={generating}
                  onClick={() => void handleGenerateBrief(true)}
                  className="shrink-0 px-2.5 py-1 rounded-[4px] border border-[#C89B54]/50 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-[#EFECE6] font-medium disabled:opacity-50 transition-colors cursor-pointer"
                >
                  {generating ? "Refreshing…" : "Refresh now"}
                </button>
              </div>
            )}

            <div className="space-y-1.5">
              <p className="text-[13.5px] text-[#EFECE6] leading-relaxed">
                {brief.brief.headline}
              </p>
              {brief.brief.coverage_note && (
                <p className="text-xs text-[#8E887E]">
                  {brief.brief.coverage_note}
                </p>
              )}
            </div>

            {/* Balanced Phase Priorities */}
            {brief.brief.priorities.length > 0 && (
              <div className="space-y-2.5">
                <h3 className="text-[13.5px] font-semibold text-[#D5D0C7]">
                  Top priorities by evidence
                </h3>
                <div className="divide-y divide-[#201E1A] text-[13px]">
                  {brief.brief.priorities.map((p) => (
                    <div
                      key={`${p.rank}-${p.title}`}
                      className="py-3 flex flex-wrap items-baseline justify-between gap-3"
                    >
                      <div className="max-w-[68ch]">
                        <span className="font-semibold text-[#EFECE6] tabular">
                          {p.rank}. {p.title}
                        </span>
                        {p.metric_badge && (
                          <span className="text-xs text-[#C89B54] ml-2 tabular">
                            {p.metric_badge}
                          </span>
                        )}
                        <p className="text-[#9A948A] mt-1 leading-relaxed">
                          {p.summary}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2.5 shrink-0">
                        {p.navigation_action && onNavigateCoachAction && (
                          <button
                            type="button"
                            onClick={() =>
                              onNavigateCoachAction(p.navigation_action!)
                            }
                            className="text-[12px] px-2.5 py-1 rounded-[4px] border border-[#C89B54]/50 bg-[#C89B54]/10 hover:bg-[#C89B54]/18 text-[#EFECE6] transition-colors cursor-pointer"
                          >
                            {p.navigation_action.label} →
                          </button>
                        )}
                        {p.drilldown && (
                          <button
                            type="button"
                            onClick={() => onDrilldown(p.drilldown!)}
                            className="text-xs text-[#C89B54] hover:underline shrink-0 tabular cursor-pointer"
                          >
                            Inspect {formatNumber(p.drilldown.expected_count)}{" "}
                            games
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 4 Honestly Labeled Opening Recommendation Modes */}
            <div className="pt-4 border-t border-[#23201C] space-y-4">
              <h3 className="text-[13.5px] font-semibold text-[#D5D0C7]">
                Repertoire recommendations
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-[13px]">
                {renderRepertoireBucket(
                  "Double down",
                  "text-[#68A27E]",
                  "No high-volume openings (10+ games) met the Double Down strength threshold in this slice.",
                  brief.brief.repertoire.double_down
                )}
                {renderRepertoireBucket(
                  "Revise & counter",
                  "text-[#CA6C6C]",
                  "No recurring high-volume opening leaks were flagged in this slice.",
                  brief.brief.repertoire.revise_and_counter
                )}
                {renderRepertoireBucket(
                  "Hidden gem",
                  "text-[#C89B54]",
                  "No 3–9 game openings qualified as an early-signal Hidden Gem in this slice.",
                  brief.brief.repertoire.hidden_gems
                )}
                {renderRepertoireBucket(
                  "New opening to try",
                  "text-[#8E887E]",
                  "No unplayed style-matched opening experiments are pending for this filter.",
                  brief.brief.repertoire.new_openings_to_try
                )}
              </div>
            </div>

            {/* Optional Follow-Up Q&A */}
            <div className="pt-4 border-t border-[#23201C] space-y-3">
              <h3 className="text-[13px] font-semibold text-[#D5D0C7]">
                Follow-up questions on this slice
              </h3>
              {activeThread && activeThread.messages.length > 0 && (
                <div className="space-y-3 text-[13px] max-h-[260px] overflow-y-auto pr-1">
                  {activeThread.messages.map((m) =>
                    m.role === "user" ? (
                      <div
                        key={m.id}
                        className="bg-[#1A1916] border border-[#272420] rounded-[5px] px-3 py-2 text-[#EFECE6]"
                      >
                        <span className="block text-[11px] text-[#78726A] mb-0.5">
                          You
                        </span>
                        <p>{m.content}</p>
                      </div>
                    ) : (
                      <div key={m.id} className="space-y-1.5 text-[#C7C1B8]">
                        <span className="block text-[11px] text-[#8E887E]">
                          Coach · grounded in Overview stats
                        </span>
                        <p className="whitespace-pre-line">{m.content}</p>
                        {(m.attachments.book_lines.length > 0 ||
                          m.attachments.drilldowns.length > 0 ||
                          (m.attachments.navigation_actions?.length ?? 0) >
                            0) && (
                          <div className="flex flex-wrap items-center gap-2 pt-0.5">
                            {(m.attachments.navigation_actions ?? []).map(
                              (nav, idx) =>
                                onNavigateCoachAction ? (
                                  <button
                                    key={`onav-${m.id}-${idx}`}
                                    type="button"
                                    onClick={() => onNavigateCoachAction(nav)}
                                    className="text-[12px] px-2.5 py-1 rounded-[4px] border border-[#C89B54]/50 bg-[#C89B54]/10 hover:bg-[#C89B54]/20 text-[#EFECE6] transition-colors cursor-pointer"
                                  >
                                    {nav.label} →
                                  </button>
                                ) : null
                            )}
                            {m.attachments.book_lines.map((bl, idx) => (
                              <button
                                key={`obl-${m.id}-${idx}`}
                                type="button"
                                onClick={() => setPreviewBookLine(bl)}
                                className="text-[12px] px-2 py-1 rounded-[4px] border border-[#2A2722] bg-[#171614] hover:border-[#C89B54] text-[#D5D0C7] hover:text-[#EFECE6] tabular cursor-pointer"
                              >
                                Preview {bl.san_moves.slice(0, 6).join(" ")}
                              </button>
                            ))}
                            {m.attachments.drilldowns.map((dd, idx) => (
                              <button
                                key={`odd-${m.id}-${idx}`}
                                type="button"
                                onClick={() => onDrilldown(dd)}
                                className="text-xs text-[#C89B54] hover:underline tabular cursor-pointer"
                              >
                                Inspect {formatNumber(dd.expected_count)} games
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )
                  )}
                </div>
              )}

              {qaError && (
                <div
                  role="alert"
                  className="px-3 py-2 rounded-[5px] bg-[#181614] border border-[#2F2724] text-xs text-[#CA6C6C] flex items-center justify-between gap-2"
                >
                  <span>{qaError}</span>
                  <button
                    type="button"
                    disabled={qaBusy || !qaInput.trim()}
                    onClick={() => void submitOverviewQuestion()}
                    className="shrink-0 font-medium text-[#EFECE6] hover:text-[#C89B54] disabled:opacity-40 cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              )}

              <form onSubmit={handleAskOverview} className="flex items-center gap-2">
                <input
                  type="text"
                  aria-label="Ask coach about your Overview trends"
                  data-overview-qa-input="true"
                  value={qaInput}
                  onChange={(e) => setQaInput(e.target.value)}
                  placeholder="Ask a follow-up about your trends or openings…"
                  className="flex-1 min-w-0 bg-[#171614] border border-[#2B2823] focus:border-[#C89B54] focus:outline-none rounded-[5px] px-3 py-2 text-[13px] text-[#EFECE6] placeholder-[#6F6961]"
                />
                <button
                  type="submit"
                  disabled={qaBusy || !qaInput.trim()}
                  className="px-3.5 py-2 rounded-[5px] border border-[#C89B54]/50 bg-[#C89B54]/12 hover:bg-[#C89B54]/20 text-[13px] font-medium text-[#EFECE6] disabled:opacity-40 cursor-pointer shrink-0"
                >
                  {qaBusy ? "Asking…" : "Ask"}
                </button>
              </form>
            </div>
          </>
        )}
      </div>

      <OpeningBookPreviewModal
        bookLine={previewBookLine}
        onClose={() => setPreviewBookLine(null)}
      />
    </section>
  );
}
