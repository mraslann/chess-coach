import { useState, type ChangeEvent, type FormEvent } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Loader2, Upload, X } from "lucide-react";
import { getErrorMessage, importPgn } from "../api/client";
import type { ImportPgnResponse, TimeClass } from "../api/types";

const MAX_CLIENT_PGN_BYTES = 512 * 1024;

interface UploadPgnModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaultPlayerHint?: string | null;
  onImported: (result: ImportPgnResponse) => void;
  onOpenGame?: (gameId: number) => void;
}

export function UploadPgnModal({
  open,
  onOpenChange,
  defaultPlayerHint = null,
  onImported,
  onOpenGame,
}: UploadPgnModalProps) {
  const [pgnText, setPgnText] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [sideMode, setSideMode] = useState<"auto" | "white" | "black">("auto");
  const [playerName, setPlayerName] = useState("");
  const [defaultTimeClass, setDefaultTimeClass] = useState<TimeClass>("rapid");
  const [rated, setRated] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportPgnResponse | null>(null);

  function resetForm() {
    setPgnText("");
    setFileName(null);
    setSideMode("auto");
    setPlayerName("");
    setDefaultTimeClass("rapid");
    setRated(false);
    setError(null);
    setResult(null);
  }

  async function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (file.size > MAX_CLIENT_PGN_BYTES) {
      setError("PGN file exceeds the 512 KB limit. Split it into smaller batches.");
      event.target.value = "";
      return;
    }
    try {
      const text = await file.text();
      setPgnText(text);
      setFileName(file.name);
      setError(null);
      setResult(null);
    } catch {
      setError("Could not read that PGN file.");
    } finally {
      event.target.value = "";
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = pgnText.trim();
    if (!trimmed) {
      setError("Paste a PGN or choose a .pgn file to import.");
      return;
    }
    if (new TextEncoder().encode(trimmed).length > MAX_CLIENT_PGN_BYTES) {
      setError("PGN upload exceeds the 512 KB limit. Split it into smaller batches.");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const response = await importPgn({
        pgn: trimmed,
        player_side_mode: sideMode,
        player_name: sideMode === "auto" ? playerName.trim() || null : null,
        default_time_class: defaultTimeClass,
        rated,
      });
      setResult(response);
      if (response.imported_count > 0) {
        onImported(response);
      }
    } catch (err) {
      setError(getErrorMessage(err, "Could not import PGN games."));
    } finally {
      setSubmitting(false);
    }
  }

  const latestImportedId =
    result && result.imported_game_ids.length > 0
      ? result.imported_game_ids[0]
      : null;

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (submitting) return;
        onOpenChange(nextOpen);
        if (!nextOpen) {
          resetForm();
        }
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#0A0908]/75" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-[520px] max-h-[calc(100dvh-2rem)] overflow-y-auto -translate-x-1/2 -translate-y-1/2 bg-[#1A1916] border border-[#322E28] rounded-[6px] p-5 text-[#EFECE6] shadow-2xl">
          <div className="flex items-start justify-between gap-3">
            <div>
              <Dialog.Title className="text-[16px] font-bold tracking-[-0.015em] text-[#EFECE6]">
                Upload PGN or OTB games
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-xs text-[#8E887E] leading-relaxed">
                Paste moves or upload a <code className="text-[#C9C3B8]">.pgn</code>{" "}
                file (up to 50 games / 512 KB). Standard games are queued for Stockfish
                analysis automatically.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                disabled={submitting}
                aria-label="Close PGN upload dialog"
                className="p-1 rounded-[4px] text-[#8E887E] hover:text-[#EFECE6] hover:bg-[#22201C] transition-colors disabled:opacity-50"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>

          <form onSubmit={handleSubmit} noValidate className="mt-4 space-y-3.5">
            {/* File picker + PGN textarea */}
            <div>
              <div className="flex items-center justify-between gap-2 mb-1.5">
                <label
                  htmlFor="upload-pgn-textarea"
                  className="text-xs font-semibold text-[#B6B0A6]"
                >
                  PGN text
                </label>
                <label className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-[11.5px] font-semibold text-[#EFECE6] cursor-pointer transition-colors">
                  <Upload className="w-3 h-3 text-[#C89B54]" aria-hidden="true" />
                  <span>{fileName ? `Loaded: ${fileName}` : "Choose .pgn file"}</span>
                  <input
                    type="file"
                    accept=".pgn,.txt,text/plain"
                    disabled={submitting}
                    onChange={(e) => {
                      void handleFileChange(e);
                    }}
                    className="sr-only"
                  />
                </label>
              </div>
              <textarea
                id="upload-pgn-textarea"
                rows={7}
                value={pgnText}
                onChange={(e) => {
                  setPgnText(e.target.value);
                  if (error) setError(null);
                  if (result) setResult(null);
                }}
                disabled={submitting}
                spellCheck={false}
                placeholder={`[Event "Club Rapid"]\n[White "You"]\n[Black "Opponent"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0`}
                className="w-full p-2.5 bg-[#131210] border border-[#322E28] focus:border-[#C89B54] rounded-[4px] text-xs font-mono text-[#EFECE6] placeholder-[#5B564E] focus:outline-none resize-y disabled:opacity-60"
              />
            </div>

            {/* Player side selector */}
            <div className="space-y-2">
              <span className="block text-xs font-semibold text-[#B6B0A6]">
                Your side
              </span>
              <div
                role="radiogroup"
                aria-label="Your side in uploaded PGN"
                className="grid grid-cols-3 gap-1.5"
              >
                {(
                  [
                    ["auto", "Auto-detect"],
                    ["white", "White"],
                    ["black", "Black"],
                  ] as const
                ).map(([value, label]) => {
                  const active = sideMode === value;
                  return (
                    <button
                      key={value}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      disabled={submitting}
                      onClick={() => setSideMode(value)}
                      className={`h-8 rounded-[4px] border text-xs font-semibold transition-colors cursor-pointer ${
                        active
                          ? "border-[#C89B54] bg-[#241E15] text-[#EFECE6]"
                          : "border-[#2C2924] bg-[#141311] text-[#9A948A] hover:text-[#EFECE6]"
                      }`}
                    >
                      {label}
                    </button>
                  );
                })}
              </div>

              {sideMode === "auto" && (
                <div>
                  <label
                    htmlFor="upload-pgn-player-name"
                    className="block text-[11px] text-[#8E887E] mb-1"
                  >
                    Optional player name in PGN headers
                    {defaultPlayerHint ? ` (automatically checks ${defaultPlayerHint})` : ""}
                  </label>
                  <input
                    id="upload-pgn-player-name"
                    type="text"
                    value={playerName}
                    onChange={(e) => setPlayerName(e.target.value)}
                    disabled={submitting}
                    placeholder="e.g. your tournament name if different"
                    className="w-full h-8 px-2.5 bg-[#131210] border border-[#2C2924] focus:border-[#C89B54] rounded-[4px] text-xs text-[#EFECE6] placeholder-[#5E5952] focus:outline-none"
                  />
                </div>
              )}
            </div>

            {/* Default speed & rated flag */}
            <div className="grid grid-cols-2 gap-3 pt-0.5">
              <div>
                <label
                  htmlFor="upload-pgn-speed"
                  className="block text-[11px] font-semibold text-[#8E887E] mb-1"
                >
                  Fallback speed (if untimed)
                </label>
                <select
                  id="upload-pgn-speed"
                  value={defaultTimeClass}
                  onChange={(e) =>
                    setDefaultTimeClass(e.target.value as TimeClass)
                  }
                  disabled={submitting}
                  className="w-full h-8 px-2 bg-[#131210] border border-[#2C2924] focus:border-[#C89B54] rounded-[4px] text-xs text-[#EFECE6] focus:outline-none"
                >
                  <option value="rapid">Rapid / Classical</option>
                  <option value="blitz">Blitz</option>
                  <option value="bullet">Bullet</option>
                  <option value="daily">Daily</option>
                </select>
              </div>
              <div className="flex items-end pb-1.5">
                <label className="inline-flex items-center gap-2 text-xs text-[#C9C3B8] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={rated}
                    onChange={(e) => setRated(e.target.checked)}
                    disabled={submitting}
                    className="accent-[#C89B54] rounded-[2px]"
                  />
                  <span>Mark as rated</span>
                </label>
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-[4px] border border-[#3E2626] bg-[#1F1515] px-3 py-2 text-xs text-[#E39A9A] leading-relaxed"
              >
                {error}
              </div>
            )}

            {result && (
              <div
                role="status"
                aria-live="polite"
                className="rounded-[4px] border border-[#343028] bg-[#151412] px-3 py-2.5 text-xs space-y-1.5"
              >
                <p className="font-semibold text-[#EFECE6]">
                  Imported {result.imported_count}{" "}
                  {result.imported_count === 1 ? "game" : "games"}
                  {result.duplicate_count > 0
                    ? ` · ${result.duplicate_count} duplicate${result.duplicate_count === 1 ? "" : "s"} skipped`
                    : ""}
                  {result.skipped_variant_count > 0
                    ? ` · ${result.skipped_variant_count} variant${result.skipped_variant_count === 1 ? "" : "s"} skipped`
                    : ""}
                </p>
                {result.enqueued_count > 0 && (
                  <p className="text-[#8E887E]">
                    Queued {result.enqueued_count}{" "}
                    {result.enqueued_count === 1 ? "game" : "games"} for Stockfish
                    analysis.
                  </p>
                )}
                {result.errors.length > 0 && (
                  <ul className="list-disc pl-4 text-[#E39A9A] space-y-0.5">
                    {result.errors.slice(0, 5).map((msg, i) => (
                      <li key={i}>{msg}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            <div className="pt-1 flex items-center justify-end gap-2">
              {latestImportedId !== null && onOpenGame && (
                <button
                  type="button"
                  onClick={() => {
                    onOpenChange(false);
                    onOpenGame(latestImportedId);
                  }}
                  className="h-8 px-3 rounded-[4px] bg-[#241E15] hover:bg-[#2F271B] border border-[#C89B54]/60 text-xs font-semibold text-[#EFECE6] transition-colors cursor-pointer"
                >
                  Open latest game
                </button>
              )}
              <Dialog.Close asChild>
                <button
                  type="button"
                  disabled={submitting}
                  className="h-8 px-3 rounded-[4px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] text-xs font-semibold text-[#EFECE6] transition-colors disabled:opacity-50"
                >
                  {result ? "Done" : "Cancel"}
                </button>
              </Dialog.Close>
              <button
                type="submit"
                disabled={submitting}
                className="h-8 px-3.5 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold inline-flex items-center gap-1.5 transition-colors disabled:opacity-60 cursor-pointer"
              >
                {submitting ? (
                  <>
                    <Loader2
                      className="w-3.5 h-3.5 motion-safe:animate-spin"
                      aria-hidden="true"
                    />
                    <span>Importing…</span>
                  </>
                ) : (
                  <span>Import PGN</span>
                )}
              </button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
