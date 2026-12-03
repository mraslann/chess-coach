import { useEffect, useState } from "react";
import * as Popover from "@radix-ui/react-popover";

interface AnalyzeGamePopoverProps {
  triggerLabel: string;
  triggerVariant?: "button" | "link";
  engineName: string;
  defaultDepth: number;
  currentDepth?: number | null;
  minDepth: number;
  maxDepth: number;
  disabled?: boolean;
  onConfirm: (targetDepth: number, saveAsDefault: boolean) => Promise<void>;
}

function getDepthHintLabel(depth: number): string {
  if (depth <= 13) return "Fast";
  if (depth <= 16) return "Balanced";
  if (depth <= 20) return "Deep";
  return "Maximum";
}

function clampDepth(value: number, minDepth: number, maxDepth: number): number {
  return Math.max(minDepth, Math.min(maxDepth, Math.round(value)));
}

export function AnalyzeGamePopover({
  triggerLabel,
  triggerVariant = "button",
  engineName,
  defaultDepth,
  currentDepth = null,
  minDepth,
  maxDepth,
  disabled = false,
  onConfirm,
}: AnalyzeGamePopoverProps) {
  const [open, setOpen] = useState(false);

  const suggestedInitialDepth =
    currentDepth !== null && currentDepth > 0
      ? clampDepth(
          defaultDepth > currentDepth
            ? defaultDepth
            : Math.max(currentDepth + 4, 20),
          minDepth,
          maxDepth
        )
      : clampDepth(defaultDepth, minDepth, maxDepth);

  const [selectedDepth, setSelectedDepth] = useState(suggestedInitialDepth);
  const [saveAsDefault, setSaveAsDefault] = useState(false);

  useEffect(() => {
    if (open) {
      setSelectedDepth(suggestedInitialDepth);
      setSaveAsDefault(false);
    }
  }, [open, suggestedInitialDepth]);

  const triggerClass =
    triggerVariant === "link"
      ? "text-[11px] font-semibold text-[#C89B54] hover:text-[#E2BD7C] transition-colors disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap"
      : "h-6 px-2 rounded-[3px] bg-[#211F1B] hover:bg-[#2A2722] border border-[#322E28] hover:border-[#C89B54]/60 text-[11px] font-semibold text-[#EFECE6] transition-colors disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap";

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button type="button" disabled={disabled} className={triggerClass}>
          {triggerLabel}
        </button>
      </Popover.Trigger>

      <Popover.Portal>
        <Popover.Content
          side="bottom"
          align="end"
          sideOffset={8}
          className="z-50 w-[264px] max-w-[calc(100vw-1.5rem)] bg-[#1B1A17] border border-[#332F29] rounded-[6px] p-3.5 shadow-2xl space-y-3.5 text-[#EFECE6]"
        >
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-xs font-bold text-[#EFECE6]">
              Analyze game
            </span>
            {currentDepth !== null && currentDepth > 0 && (
              <span className="text-[11px] text-[#7D776E] tabular">
                Currently D{currentDepth}
              </span>
            )}
          </div>

          {/* Local Engine selector (ready for future multi-engine UCI selection) */}
          <div className="space-y-1">
            <label
              htmlFor="analyze-engine-select"
              className="block text-[11px] font-semibold text-[#8E887E]"
            >
              Engine
            </label>
            <select
              id="analyze-engine-select"
              value={engineName}
              onChange={() => {}}
              aria-label="Local chess engine"
              className="w-full h-7 bg-[#141311] border border-[#2C2924] rounded-[4px] px-2 text-xs text-[#EFECE6] focus:outline-none focus:border-[#C89B54]"
            >
              <option value={engineName}>{engineName}</option>
            </select>
          </div>

          {/* Configurable depth slider */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2 text-[11.5px]">
              <label
                htmlFor="analyze-depth-slider"
                className="font-semibold text-[#8E887E]"
              >
                Depth
              </label>
              <span className="font-semibold text-[#EFECE6] tabular">
                Depth {selectedDepth} ·{" "}
                <span className="text-[#C89B54]">
                  {getDepthHintLabel(selectedDepth)}
                </span>
              </span>
            </div>
            <input
              id="analyze-depth-slider"
              type="range"
              min={minDepth}
              max={maxDepth}
              step={1}
              value={selectedDepth}
              aria-label="Analysis depth"
              aria-valuetext={`Depth ${selectedDepth}, ${getDepthHintLabel(selectedDepth)}`}
              onChange={(e) => setSelectedDepth(Number(e.target.value))}
              className="w-full h-1.5 rounded-full bg-[#272420] accent-[#C89B54] cursor-pointer"
            />
            <div className="flex items-center justify-between text-[10px] text-[#68635B] tabular select-none">
              <span>{minDepth} (Fast)</span>
              <span>{maxDepth} (Max)</span>
            </div>
          </div>

          {selectedDepth !== defaultDepth && (
            <label className="flex items-center gap-2 text-[11.5px] text-[#9A948A] hover:text-[#EFECE6] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={saveAsDefault}
                onChange={(e) => setSaveAsDefault(e.target.checked)}
                className="w-3.5 h-3.5 rounded-[2px] accent-[#C89B54] bg-[#141311] border border-[#332F29]"
              />
              <span>Save Depth {selectedDepth} as default</span>
            </label>
          )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#272420]">
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="h-7 px-2.5 rounded-[4px] bg-[#25231F] hover:bg-[#2F2C27] text-xs font-semibold text-[#D6D1C7] transition-colors"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={() => {
                setOpen(false);
                void onConfirm(selectedDepth, saveAsDefault);
              }}
              className="h-7 px-3 rounded-[4px] bg-[#C89B54] hover:bg-[#D5AA64] text-[#121110] text-xs font-bold transition-colors disabled:opacity-50"
            >
              Run analysis
            </button>
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
