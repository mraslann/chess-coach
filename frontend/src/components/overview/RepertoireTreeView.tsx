import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chess } from "chess.js";
import {
  AlertTriangle,
  ArrowLeft,
  Loader2,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import {
  getErrorMessage,
  getRepertoireTree,
  isAbortError,
} from "../../api/client";
import type {
  OverviewFilterSlice,
  PlayerColor,
  RepertoireHistoryStep,
  RepertoireLeakItem,
  RepertoireRecencyFilter,
  RepertoireTreeResponse,
} from "../../api/types";
import {
  formatNumber,
  formatPct,
  formatPlatformLabel,
  formatShortLocalDate,
  STANDARD_START_FEN,
} from "../../utils/format";
import {
  applyMove,
  getBoardLegalityState,
  uciToSquares,
} from "../../workbench/chessRules";
import { ChessBoard } from "../board/ChessBoard";

interface RepertoireTreeViewProps {
  color: PlayerColor;
  overviewFilters: OverviewFilterSlice;
  initialMovesUci?: string[];
  onOpenGameAtPly?: (gameId: number, ply: number) => void;
}

const RECENCY_OPTIONS: { value: RepertoireRecencyFilter; label: string }[] = [
  { value: "all", label: "All time" },
  { value: "last_90_days", label: "Last 90 days" },
  { value: "last_30_days", label: "Last 30 days" },
];

function formatEvalPawns(cp: number | null): {
  text: string;
  colorClass: string;
} {
  if (cp === null) return { text: "—", colorClass: "text-[#68635B]" };
  const pawns = cp / 100;
  const sign = pawns > 0.05 ? "+" : pawns < -0.05 ? "−" : "";
  const formatted = `${sign}${Math.abs(pawns).toFixed(1)}`;
  if (pawns >= 0.4) return { text: formatted, colorClass: "text-[#68A27E]" };
  if (pawns <= -0.6) return { text: formatted, colorClass: "text-[#CA6C6C]" };
  return { text: formatted, colorClass: "text-[#B6B0A6]" };
}

function formatMovePathLabel(pathSan: string[]): string {
  const parts: string[] = [];
  for (let i = 0; i < pathSan.length; i += 2) {
    const moveNum = Math.floor(i / 2) + 1;
    const w = pathSan[i];
    const b = pathSan[i + 1];
    parts.push(b ? `${moveNum}. ${w} ${b}` : `${moveNum}. ${w}`);
  }
  return parts.join(" ");
}

function replayLocalPath(movesUci: string[]): {
  fen: string;
  history: RepertoireHistoryStep[];
  turn: PlayerColor;
} {
  const chess = new Chess(STANDARD_START_FEN);
  const history: RepertoireHistoryStep[] = [];
  for (let i = 0; i < movesUci.length; i += 1) {
    const raw = movesUci[i].trim().toLowerCase();
    if (raw.length < 4) break;
    try {
      const moved = chess.move({
        from: raw.slice(0, 2),
        to: raw.slice(2, 4),
        promotion: raw.length >= 5 ? raw.slice(4, 5) : undefined,
      });
      if (!moved) break;
      history.push({ ply: i + 1, san: moved.san, uci: raw });
    } catch {
      break;
    }
  }
  return {
    fen: chess.fen(),
    history,
    turn: chess.turn() === "w" ? "white" : "black",
  };
}

export function RepertoireTreeView({
  color,
  overviewFilters,
  initialMovesUci = [],
  onOpenGameAtPly,
}: RepertoireTreeViewProps) {
  const [movesUci, setMovesUci] = useState<string[]>(initialMovesUci);
  const [recency, setRecency] = useState<RepertoireRecencyFilter>("all");
  const [flipped, setFlipped] = useState(false);
  const [data, setData] = useState<RepertoireTreeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryNonce, setRetryNonce] = useState(0);
  const responseCacheRef = useRef<Map<string, RepertoireTreeResponse>>(new Map());

  // Sync if caller switches opening side or passes a fresh initial line
  const initialKey = initialMovesUci.join(",");
  useEffect(() => {
    setMovesUci(initialKey ? initialKey.split(",") : []);
  }, [color, initialKey]);

  const sliceCachePrefix = [
    color,
    overviewFilters.platform ?? "all",
    overviewFilters.time_class,
    overviewFilters.rated,
    recency,
  ].join("|");

  // Clear client-side position cache if any slice filter changes
  useEffect(() => {
    responseCacheRef.current.clear();
  }, [sliceCachePrefix]);

  const movesKey = movesUci.join(",");
  const fullCacheKey = `${sliceCachePrefix}|${movesKey}`;

  useEffect(() => {
    const cached = responseCacheRef.current.get(fullCacheKey);
    if (cached && retryNonce === 0) {
      setData(cached);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);
    getRepertoireTree({
      color,
      moves_uci: movesKey ? movesKey.split(",") : [],
      platform: overviewFilters.platform ?? "all",
      time_class: overviewFilters.time_class,
      rated: overviewFilters.rated,
      recency,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) return;
        responseCacheRef.current.set(fullCacheKey, res);
        setData(res);
      })
      .catch((err) => {
        if (isAbortError(err) || controller.signal.aborted) return;
        setError(getErrorMessage(err, "Couldn't load your opening tree."));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [
    color,
    fullCacheKey,
    movesKey,
    overviewFilters.platform,
    overviewFilters.time_class,
    overviewFilters.rated,
    recency,
    retryNonce,
  ]);

  // Compute current board FEN & breadcrumbs synchronously (0ms UI lag on move click or drag!)
  const localReplay = useMemo(() => replayLocalPath(movesUci), [movesUci]);
  const currentFen = localReplay.fen;
  const legality = useMemo(
    () => getBoardLegalityState(currentFen, []),
    [currentFen]
  );

  const lastMove = useMemo(() => {
    if (movesUci.length === 0) return undefined;
    return uciToSquares(movesUci[movesUci.length - 1]) ?? undefined;
  }, [movesUci]);

  const orientation: PlayerColor = flipped
    ? color === "white"
      ? "black"
      : "white"
    : color;

  const handleBoardMove = useCallback(
    (from: string, to: string) => {
      if (movesUci.length >= 24) return;
      const applied =
        applyMove(currentFen, [], from, to) ??
        applyMove(currentFen, [], from, to, "q");
      if (!applied) return;
      setMovesUci((prev) => [...prev, applied.uci]);
    },
    [currentFen, movesUci.length]
  );

  function handleJumpToLeak(leak: RepertoireLeakItem) {
    setMovesUci(leak.path_uci);
  }

  const pos = data?.position ?? null;
  const moves = data?.moves ?? [];
  const leaks = data?.recurring_leaks ?? [];
  const sampleGames = data?.sample_games ?? [];

  return (
    <div className="space-y-6">
      {/* Compact toolbar: move breadcrumb + recency filter */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          aria-label="Opening move path"
          className="flex flex-wrap items-center gap-1 text-xs min-w-0"
        >
          <button
            type="button"
            onClick={() => setMovesUci([])}
            className={`px-2 py-1 rounded-[4px] transition-colors cursor-pointer ${
              movesUci.length === 0
                ? "bg-[#24211C] text-[#EFECE6] font-semibold"
                : "text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#1B1A17]"
            }`}
          >
            Start
          </button>
          {localReplay.history.map((step, idx) => {
            const moveNum = Math.floor((step.ply - 1) / 2) + 1;
            const label =
              step.ply % 2 === 1
                ? `${moveNum}. ${step.san}`
                : `${moveNum}... ${step.san}`;
            const isLast = idx === localReplay.history.length - 1;
            return (
              <span key={`${step.ply}:${step.uci}`} className="inline-flex items-center gap-1">
                <span className="text-[#524D46]" aria-hidden="true">
                  /
                </span>
                <button
                  type="button"
                  onClick={() => setMovesUci(movesUci.slice(0, idx + 1))}
                  className={`px-1.5 py-0.5 rounded-[3px] tabular transition-colors cursor-pointer ${
                    isLast
                      ? "bg-[#24211C] text-[#EFECE6] font-semibold"
                      : "text-[#9A948A] hover:text-[#EFECE6] hover:bg-[#1B1A17]"
                  }`}
                >
                  {label}
                </button>
              </span>
            );
          })}
          {loading && (
            <Loader2
              className="w-3.5 h-3.5 ml-1 text-[#C89B54] motion-safe:animate-spin"
              aria-hidden="true"
            />
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <label htmlFor="repertoire-recency" className="sr-only">
            Repertoire time range
          </label>
          <select
            id="repertoire-recency"
            aria-label="Repertoire time range"
            value={recency}
            onChange={(e) =>
              setRecency(e.target.value as RepertoireRecencyFilter)
            }
            className="bg-transparent border border-[#272420] hover:border-[#3D3932] hover:bg-[#181614] rounded-[5px] py-[4px] pl-[10px] pr-6 text-xs text-[#D5D0C7] transition-colors cursor-pointer"
          >
            {RECENCY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="px-3.5 py-2.5 rounded-[5px] border border-[#3E2626] bg-[#1F1515] flex items-center justify-between gap-2 text-xs text-[#E39A9A]"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetryNonce((n) => n + 1)}
            className="font-semibold text-[#EFECE6] hover:text-[#C89B54] inline-flex items-center gap-1 cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* Main 2-column Explorer: Interactive Board Left | Moves + Leaks + Sample Games Right */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-7 items-start">
        {/* Left: Interactive Repertoire Board */}
        <div className="lg:col-span-5 space-y-3">
          <div className="w-full max-w-[440px] mx-auto aspect-square border border-[#342F28] overflow-hidden shadow-[0_12px_36px_rgba(0,0,0,0.4)]">
            <ChessBoard
              fen={currentFen}
              orientation={orientation}
              lastMove={lastMove}
              turnColor={legality.turnColor}
              dests={legality.dests}
              inCheck={legality.inCheck}
              viewOnly={movesUci.length >= 24 || legality.isTerminal}
              gameKey={`rep-${color}`}
              onMove={handleBoardMove}
            />
          </div>

          <div className="max-w-[440px] mx-auto flex items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={movesUci.length === 0}
                onClick={() => setMovesUci((prev) => prev.slice(0, -1))}
                className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#EFECE6] font-semibold inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
              >
                <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Back</span>
              </button>
              <button
                type="button"
                disabled={movesUci.length === 0}
                onClick={() => setMovesUci([])}
                className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#B6B0A6] hover:text-[#EFECE6] inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" aria-hidden="true" />
                <span>Reset</span>
              </button>
            </div>
            <button
              type="button"
              onClick={() => setFlipped((f) => !f)}
              className="h-7 px-2.5 rounded-[4px] bg-[#1D1B18] hover:bg-[#26231F] border border-[#2D2A24] text-[#9A948A] hover:text-[#EFECE6] cursor-pointer"
            >
              Flip board
            </button>
          </div>

          {/* Position summary footer */}
          {pos && (
            <div className="max-w-[440px] mx-auto px-3 py-2.5 rounded-[5px] border border-[#23201C] bg-[#151412] flex items-center justify-between gap-2 text-xs">
              <div className="min-w-0">
                <div className="font-semibold text-[#EFECE6] truncate">
                  {pos.opening_name ||
                    (pos.ply === 0 ? "Starting position" : "Custom move sequence")}
                  {pos.eco_code && (
                    <span className="ml-1.5 text-[#78726A] font-normal tabular">
                      {pos.eco_code}
                    </span>
                  )}
                </div>
                <div className="text-[11.5px] text-[#8E887E] mt-0.5 tabular">
                  {formatNumber(pos.games_reaching_position)}{" "}
                  {pos.games_reaching_position === 1 ? "game" : "games"} here ·{" "}
                  {pos.is_player_turn ? "Your move" : "Opponent's move"}
                </div>
              </div>
              {pos.score_pct !== null && (
                <div className="text-right tabular shrink-0">
                  <div className="font-semibold text-[#EFECE6]">
                    {formatPct(pos.score_pct, 0)}
                  </div>
                  <div className="text-[11px] text-[#78726A]">
                    {pos.wins}W {pos.draws}D {pos.losses}L
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right: Played Moves Table + Recurring Leaks + Sample Games */}
        <div className="lg:col-span-7 space-y-6 min-w-0">
          {/* Moves from current position */}
          <div>
            <div className="flex items-baseline justify-between gap-2 mb-2.5">
              <h3 className="text-[14px] font-semibold text-[#EFECE6]">
                {pos?.is_player_turn
                  ? "Moves you played here"
                  : "Opponent replies you faced"}
              </h3>
              <span className="text-[11.5px] text-[#78726A]">
                Click a move or drag on the board
              </span>
            </div>

            {moves.length === 0 ? (
              <div className="p-5 rounded-[5px] border border-[#23201C] bg-[#151412] text-xs text-[#8E887E]">
                {loading
                  ? "Loading move tree…"
                  : "No games in this filter reached a continuation from this position."}
              </div>
            ) : (
              <div className="overflow-x-auto border border-[#23201C] rounded-[5px] bg-[#151412]">
                <table className="w-full text-left border-collapse text-[13px]">
                  <thead>
                    <tr className="text-[11.5px] text-[#78726A] border-b border-[#23201C]">
                      <th className="py-2 pl-3 pr-2 font-normal">Move</th>
                      <th className="py-2 pr-3 font-normal text-right">Games</th>
                      <th className="py-2 pr-3 font-normal w-[96px] hidden sm:table-cell">
                        W / D / L
                      </th>
                      <th className="py-2 pr-3 font-normal text-right">Score</th>
                      <th className="py-2 pr-3 font-normal text-right">Avg eval</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1E1C19]">
                    {moves.map((m) => {
                      const total = Math.max(1, m.games);
                      const wPct = (m.wins / total) * 100;
                      const dPct = (m.draws / total) * 100;
                      const lPct = (m.losses / total) * 100;
                      const ev = formatEvalPawns(m.avg_eval_cp_player);
                      return (
                        <tr
                          key={m.uci}
                          onClick={() => {
                            if (movesUci.length < 24) {
                              setMovesUci((prev) => [...prev, m.uci]);
                            }
                          }}
                          className="hover:bg-[#1D1B18] transition-colors cursor-pointer"
                        >
                          <td className="py-2.5 pl-3 pr-2">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-semibold text-[#EFECE6] tabular">
                                {m.san}
                              </span>
                              {m.is_leak && (
                                <span
                                  title={
                                    m.best_move_san
                                      ? `Recurring opening leak — engine prefers ${m.best_move_san}`
                                      : "Recurring opening leak"
                                  }
                                  className="px-1.5 py-0.5 rounded-[3px] bg-[#2D1B1B] border border-[#5B2E2E] text-[10.5px] font-semibold text-[#E39A9A]"
                                >
                                  Leak
                                  {m.best_move_san ? ` · try ${m.best_move_san}` : ""}
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="py-2.5 pr-3 text-right tabular text-[#B6B0A6]">
                            <span>{formatNumber(m.games)}</span>
                            <span className="text-[11px] text-[#6F6961] ml-1">
                              ({Math.round(m.share_pct)}%)
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 hidden sm:table-cell">
                            <div
                              className="h-[4px] w-[84px] rounded-full overflow-hidden flex bg-[#23201C]"
                              title={`${m.wins}W ${m.draws}D ${m.losses}L`}
                            >
                              {wPct > 0 && (
                                <div
                                  className="bg-[#68A27E]/85"
                                  style={{ width: `${wPct}%` }}
                                />
                              )}
                              {dPct > 0 && (
                                <div
                                  className="bg-[#6A655D]"
                                  style={{ width: `${dPct}%` }}
                                />
                              )}
                              {lPct > 0 && (
                                <div
                                  className="bg-[#CA6C6C]/80"
                                  style={{ width: `${lPct}%` }}
                                />
                              )}
                            </div>
                          </td>
                          <td className="py-2.5 pr-3 text-right tabular font-medium text-[#EFECE6]">
                            {formatPct(m.score_pct, 0)}
                          </td>
                          <td
                            className={`py-2.5 pr-3 text-right tabular font-medium ${ev.colorClass}`}
                          >
                            {ev.text}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Recurring Opening Leaks Scanner */}
          {leaks.length > 0 && (
            <div className="space-y-2.5">
              <div className="flex items-center gap-2">
                <AlertTriangle
                  className="w-3.5 h-3.5 text-[#C89B54]"
                  aria-hidden="true"
                />
                <h3 className="text-[13.5px] font-semibold text-[#EFECE6]">
                  Top recurring opening leaks ({color === "white" ? "White" : "Black"})
                </h3>
              </div>
              <div className="space-y-2">
                {leaks.map((leak, idx) => (
                  <button
                    key={`${leak.ply_number}:${leak.played_uci}:${idx}`}
                    type="button"
                    onClick={() => handleJumpToLeak(leak)}
                    className="w-full text-left px-3.5 py-2.5 rounded-[5px] border border-[#2B251F] hover:border-[#C89B54]/60 bg-[#161513] hover:bg-[#1B1916] transition-colors flex items-center justify-between gap-3 cursor-pointer"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-[#EFECE6] truncate">
                        You play{" "}
                        <span className="text-[#E39A9A]">{leak.played_san}</span>
                        {leak.recommended_san && (
                          <>
                            {" "}
                            · engine prefers{" "}
                            <span className="text-[#68A27E]">
                              {leak.recommended_san}
                            </span>
                          </>
                        )}
                      </div>
                      <div className="mt-0.5 text-[11.5px] text-[#8E887E] truncate">
                        {leak.path_san.length > 0
                          ? `After ${formatMovePathLabel(leak.path_san)}`
                          : "Move 1"}
                        {leak.opening_name ? ` · ${leak.opening_name}` : ""}
                      </div>
                    </div>
                    <div className="text-right tabular shrink-0 text-[11.5px]">
                      <div className="font-semibold text-[#E39A9A]">
                        −{leak.avg_win_prob_loss.toFixed(1)}% wp
                      </div>
                      <div className="text-[#78726A]">
                        {leak.games} games · {Math.round(leak.score_pct)}%
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Sample Games reaching this position */}
          {sampleGames.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-[13.5px] font-semibold text-[#EFECE6]">
                Recent games reaching this position
              </h3>
              <div className="divide-y divide-[#1E1C19] border border-[#23201C] rounded-[5px] bg-[#151412]">
                {sampleGames.map((g) => (
                  <button
                    key={g.game_id}
                    type="button"
                    onClick={() => onOpenGameAtPly?.(g.game_id, g.ply_at_position)}
                    className="w-full text-left px-3.5 py-2 hover:bg-[#1D1B18] transition-colors flex items-center justify-between gap-2 text-xs cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`font-bold w-3 shrink-0 ${
                          g.player_result === "win"
                            ? "text-[#68A27E]"
                            : g.player_result === "loss"
                              ? "text-[#CA6C6C]"
                              : "text-[#8E887E]"
                        }`}
                      >
                        {g.player_result === "win"
                          ? "W"
                          : g.player_result === "loss"
                            ? "L"
                            : "D"}
                      </span>
                      <span className="font-medium text-[#EFECE6] truncate">
                        vs. {g.opponent_username}
                        {g.opponent_rating ? ` (${g.opponent_rating})` : ""}
                      </span>
                      {g.platform !== "chesscom" && (
                        <span className="text-[11px] text-[#7D776E] shrink-0">
                          · {formatPlatformLabel(g.platform)}
                        </span>
                      )}
                    </div>
                    <span className="text-[#78726A] tabular shrink-0">
                      {formatShortLocalDate(g.played_at)}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
