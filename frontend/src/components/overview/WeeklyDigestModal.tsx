import { useEffect, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { ArrowRight, Loader2, RefreshCw, X } from "lucide-react";
import { getErrorMessage, getWeeklyDigest, isAbortError } from "../../api/client";
import type { AuthMode, WeeklyDigestResponse } from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatPlatformLabel,
  formatShortLocalDate,
  formatTimeClass,
} from "../../utils/format";

interface WeeklyDigestModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  authMode?: AuthMode;
  onOpenGame?: (gameId: number) => void;
  onStartTraining?: (themeKey?: string | null) => void;
  onOpenAccountSettings?: () => void;
}

function formatSignedInt(value: number | null): {
  text: string;
  colorClass: string;
} {
  if (value === null) return { text: "—", colorClass: "text-[#78726A]" };
  if (value > 0) return { text: `+${value}`, colorClass: "text-[#68A27E]" };
  if (value < 0) return { text: `−${Math.abs(value)}`, colorClass: "text-[#CA6C6C]" };
  return { text: "0", colorClass: "text-[#9A948A]" };
}

export function WeeklyDigestModal({
  open,
  onOpenChange,
  authMode = "local",
  onOpenGame,
  onStartTraining,
  onOpenAccountSettings,
}: WeeklyDigestModalProps) {
  const [data, setData] = useState<WeeklyDigestResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryNonce, setRetryNonce] = useState(0);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    getWeeklyDigest(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setData(res);
      })
      .catch((err) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setError(getErrorMessage(err, "Couldn't load your weekly brief."));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [open, retryNonce]);

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#0A0908]/75" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(520px,calc(100vw-2rem))] max-h-[88dvh] overflow-y-auto -translate-x-1/2 -translate-y-1/2 rounded-[6px] border border-[#2D2A24] bg-[#161513] p-6 text-[#EFECE6] shadow-2xl">
          {/* Clean editorial header */}
          <div className="flex items-start justify-between gap-4 pb-4 border-b border-[#23201C]">
            <div>
              <Dialog.Title className="text-[18px] font-semibold tracking-[-0.02em] text-[#EFECE6]">
                Weekly Brief
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs text-[#8E887E] tabular">
                {data
                  ? `${formatShortLocalDate(data.period_start)} – ${formatShortLocalDate(data.period_end)}`
                  : "Last 7 days"}
              </Dialog.Description>
            </div>
            <Dialog.Close
              aria-label="Close weekly brief"
              className="p-1 rounded-[4px] text-[#7D776E] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Dialog.Close>
          </div>

          {loading && !data ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-[#8E887E]">
              <Loader2 className="w-4 h-4 motion-safe:animate-spin text-[#C89B54]" />
              <span>Loading…</span>
            </div>
          ) : error ? (
            <div className="py-10 text-center space-y-3">
              <p className="text-xs text-[#CA6C6C]">{error}</p>
              <button
                type="button"
                onClick={() => setRetryNonce((n) => n + 1)}
                className="h-8 px-3 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-xs font-semibold text-[#EFECE6] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Try again</span>
              </button>
            </div>
          ) : data ? (
            <div className="divide-y divide-[#23201C]">
              {/* Section 1: Scoreline, accuracy & per-platform ratings (borderless ledger) */}
              <div className="py-4 space-y-3.5">
                {data.games_played === 0 ? (
                  <div>
                    <p className="text-[14px] font-medium text-[#EFECE6]">
                      No games played in the last 7 days.
                    </p>
                    <p className="mt-1 text-xs text-[#8E887E] leading-relaxed">
                      {data.due_drills_count > 0
                        ? `${formatNumber(data.due_drills_count)} mistake ${data.due_drills_count === 1 ? "drill is" : "drills are"} waiting in Train if you want a quick session.`
                        : "Play a few games or upload an OTB PGN to start tracking this week."}
                    </p>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
                    <div>
                      <div className="flex items-baseline gap-2.5 tabular">
                        <span className="text-[28px] font-bold tracking-[-0.03em] text-[#EFECE6] leading-none">
                          {formatNumber(data.games_played)}
                        </span>
                        <span className="text-[13px] text-[#9A948A]">
                          {data.games_played === 1 ? "game" : "games"}
                        </span>
                        {data.score_pct !== null && (
                          <span className="text-[13px] font-semibold text-[#EFECE6]">
                            {formatPct(data.score_pct, 0)}
                          </span>
                        )}
                      </div>
                      <p className="mt-1.5 text-xs text-[#8E887E] tabular">
                        {data.wins}W – {data.draws}D – {data.losses}L
                        {data.prior_week_games > 0
                          ? ` · vs. ${formatNumber(data.prior_week_games)} last week`
                          : ""}
                      </p>
                    </div>

                    {data.avg_accuracy !== null && (
                      <div className="sm:text-right">
                        <div className="flex items-baseline sm:justify-end gap-1.5 tabular">
                          <span className="text-[20px] font-semibold text-[#EFECE6] leading-none">
                            {data.avg_accuracy.toFixed(1)}%
                          </span>
                          {data.accuracy_delta !== null && (
                            <span
                              className={`text-xs font-semibold ${
                                data.accuracy_delta >= 0
                                  ? "text-[#68A27E]"
                                  : "text-[#CA6C6C]"
                              }`}
                            >
                              {data.accuracy_delta >= 0 ? "+" : "−"}
                              {Math.abs(data.accuracy_delta).toFixed(1)}%
                            </span>
                          )}
                        </div>
                        <p className="mt-1.5 text-xs text-[#8E887E] tabular">
                          Accuracy ({formatNumber(data.analyzed_games)} analyzed
                          {data.blunders_per_game !== null
                            ? ` · ${data.blunders_per_game.toFixed(1)} blunders/g`
                            : ""}
                          )
                        </p>
                      </div>
                    )}
                  </div>
                )}

                {/* Inline rating lines per platform (zero boxed chips) */}
                {data.rating_deltas.length > 0 && (
                  <div className="pt-1 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs tabular">
                    {data.rating_deltas.map((rd) => {
                      const signed = formatSignedInt(rd.delta);
                      return (
                        <span
                          key={`${rd.platform}:${rd.time_class}`}
                          className="inline-flex items-baseline gap-1.5"
                        >
                          <span className="text-[#8E887E]">
                            {formatPlatformLabel(rd.platform)}{" "}
                            {formatTimeClass(rd.time_class)}
                          </span>
                          <span className="font-semibold text-[#EFECE6]">
                            {formatNumber(rd.current_rating)}
                          </span>
                          <span className={`font-semibold ${signed.colorClass}`}>
                            {signed.text}
                          </span>
                        </span>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Section 2: Plain editorial notes (no colored border boxes) */}
              {(data.bright_spot || data.top_focus) && (
                <div className="py-4 space-y-3">
                  {data.bright_spot && (
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#7D776E]">
                        Bright spot
                      </div>
                      <p className="mt-1 text-[13px] leading-relaxed text-[#D6D1C7]">
                        {data.bright_spot}
                      </p>
                    </div>
                  )}
                  {data.top_focus && (
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#7D776E]">
                        Focus next week
                      </div>
                      <p className="mt-1 text-[13px] leading-relaxed text-[#D6D1C7]">
                        {data.top_focus}
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* Section 3: Notable game (single clean clickable row) */}
              {data.notable_game && (
                <div className="py-3.5">
                  <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#7D776E] mb-1.5">
                    Notable game
                  </div>
                  <button
                    type="button"
                    disabled={!onOpenGame}
                    onClick={() => {
                      if (!onOpenGame) return;
                      onOpenChange(false);
                      onOpenGame(data.notable_game!.game_id);
                    }}
                    className="w-full -mx-2 px-2 py-1.5 rounded-[4px] hover:bg-[#1E1C19] transition-colors flex items-center justify-between gap-3 text-left cursor-pointer disabled:cursor-default"
                  >
                    <div className="min-w-0">
                      <div className="text-[13px] font-medium text-[#EFECE6] truncate">
                        vs. {data.notable_game.opponent_username}
                        {data.notable_game.opponent_rating
                          ? ` (${data.notable_game.opponent_rating})`
                          : ""}
                        {data.notable_game.opening_name
                          ? ` · ${data.notable_game.opening_name}`
                          : ""}
                      </div>
                      <div className="mt-0.5 text-xs text-[#8E887E] tabular">
                        {data.notable_game.player_result === "win"
                          ? "Win"
                          : data.notable_game.player_result === "loss"
                            ? "Loss"
                            : "Draw"}{" "}
                        as {data.notable_game.player_color}
                        {data.notable_game.move_count
                          ? ` · ${data.notable_game.move_count} moves`
                          : ""}
                        {data.notable_game.player_accuracy !== null
                          ? ` · ${data.notable_game.player_accuracy.toFixed(1)}% accuracy`
                          : ""}
                      </div>
                    </div>
                    {onOpenGame && (
                      <ArrowRight
                        className="w-3.5 h-3.5 text-[#7D776E] shrink-0"
                        aria-hidden="true"
                      />
                    )}
                  </button>
                </div>
              )}

              {/* Section 4: Training count + subtle actions */}
              <div className="pt-4 flex flex-wrap items-center justify-between gap-3">
                <div className="text-xs text-[#8E887E] tabular">
                  {data.mastered_this_week_count > 0
                    ? `${formatNumber(data.mastered_this_week_count)} mastered this week`
                    : data.due_drills_count > 0
                      ? `${formatNumber(data.due_drills_count)} due ${data.due_drills_count === 1 ? "drill" : "drills"}`
                      : null}
                  {authMode === "multiuser" && onOpenAccountSettings && (
                    <>
                      {(data.mastered_this_week_count > 0 ||
                        data.due_drills_count > 0) && (
                        <span className="mx-1.5 text-[#4E4A44]">·</span>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          onOpenChange(false);
                          onOpenAccountSettings();
                        }}
                        className="text-[#8E887E] hover:text-[#C89B54] transition-colors cursor-pointer"
                      >
                        Email settings
                      </button>
                    </>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  {data.due_drills_count > 0 && onStartTraining && (
                    <button
                      type="button"
                      onClick={() => {
                        onOpenChange(false);
                        onStartTraining(data.top_focus_theme_key);
                      }}
                      className="h-8 px-3 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold transition-colors cursor-pointer"
                    >
                      Practice {formatNumber(data.due_drills_count)} due{" "}
                      {data.due_drills_count === 1 ? "drill" : "drills"}
                    </button>
                  )}
                  <Dialog.Close asChild>
                    <button
                      type="button"
                      className="h-8 px-3 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-xs font-semibold text-[#EFECE6] cursor-pointer"
                    >
                      Close
                    </button>
                  </Dialog.Close>
                </div>
              </div>
            </div>
          ) : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
